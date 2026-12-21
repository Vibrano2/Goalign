import hashlib
import json
import logging
import re

from django.conf import settings
from django.db import IntegrityError, transaction
from django.views.decorators.csrf import csrf_exempt
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.authentication.identity import require_own_account
from apps.authentication.permissions import IsGoalignAdmin

from .client import IvorypayError, IvorypayUnavailable, ivorypay_configured
from .models import IvorypayPayment, IvorypayWebhookEvent
from .services import (
    _json_safe, create_deposit, get_or_create_permanent_address,
    list_payout_banks, quote_fiat_deposit,
    initiate_withdrawal_payout, payment_payload, process_webhook_event,
    refresh_payment_status, resolve_payout_account,
    validate_deposit_request, verify_webhook_signature,
)

from .vip import (
    available_vip_plans, cancel_subscription, current_subscription,
    reapproval_url, subscribe, subscription_payload,
)

logger = logging.getLogger(__name__)


def _not_configured():
    return Response(
        {'error': 'Ivorypay payments are not configured.'},
        status=status.HTTP_503_SERVICE_UNAVAILABLE)


class IvorypayDepositView(APIView):
    """POST /api/wallet/deposit/ivorypay — create an IVB collection."""

    permission_classes = [IsAuthenticated]

    def post(self, request):
        if not ivorypay_configured():
            return _not_configured()
        account, error = require_own_account(
            request, request.data.get('user_id') or request.data.get('userId'))
        if error:
            return error
        cleaned, validation_error = validate_deposit_request(request.data)
        if validation_error:
            return Response(
                {'error': validation_error},
                status=status.HTTP_400_BAD_REQUEST)
        reference = None
        collection_quote = request.data.get('collection_quote') or request.data.get('collectionQuote')
        if cleaned['method'] in ('fiat', 'mobile_money') and (
                collection_quote or request.data.get('reference')):
            import uuid as uuid_module
            try:
                reference = uuid_module.UUID(str(request.data.get('reference')))
            except (ValueError, TypeError, AttributeError):
                return Response(
                    {'error': 'A valid quote reference is required.'},
                    status=status.HTTP_400_BAD_REQUEST)
            if IvorypayPayment.objects.filter(reference=reference).exists():
                return Response(
                    {'error': 'This quote reference was already used; '
                              'request a new quote.'},
                    status=status.HTTP_409_CONFLICT)
        payment, error_message, http_status = create_deposit(
            account, cleaned, reference=reference,
            collection_quote=collection_quote)
        body = {'payment': payment_payload(payment)}
        if error_message:
            body['error'] = error_message
        return Response(body, status=http_status)


class IvorypayDepositQuoteView(APIView):
    """POST /api/wallet/deposit/ivorypay/quote

    Quote-before-debit for fiat/mobile-money deposits: returns the
    principal/fee/total to display plus the collectionQuote approval
    token and the reference to submit on creation.
    """

    permission_classes = [IsAuthenticated]

    def post(self, request):
        if not ivorypay_configured():
            return _not_configured()
        account, error = require_own_account(request)
        if error:
            return error
        cleaned, validation_error = validate_deposit_request(request.data)
        if validation_error:
            return Response(
                {'error': validation_error},
                status=status.HTTP_400_BAD_REQUEST)
        if cleaned['method'] == 'crypto':
            return Response(
                {'error': 'Quotes apply to fiat/mobile-money deposits.'},
                status=status.HTTP_400_BAD_REQUEST)
        reference, quote, error_message, http_status = quote_fiat_deposit(
            account, cleaned)
        if error_message:
            return Response({'error': error_message}, status=http_status)
        return Response({'reference': str(reference), 'quote': quote})


class IvorypayDepositStatusView(APIView):
    """GET /api/wallet/deposit/ivorypay/<reference>

    Own-account status; reconciles against Ivorypay when the payment
    is not yet terminal (covers missed webhooks).
    """

    permission_classes = [IsAuthenticated]

    def get(self, request, reference):
        if not ivorypay_configured():
            return _not_configured()
        account, error = require_own_account(request)
        if error:
            return error
        payment = IvorypayPayment.objects.filter(
            reference=reference, account=account,
            direction='deposit').first()
        if payment is None:
            # Same response for unknown and other users' references.
            return Response(
                {'error': 'Deposit not found.'},
                status=status.HTTP_404_NOT_FOUND)
        if not payment.fulfilled and payment.status not in (
                'failed', 'expired', 'mismatch'):
            try:
                payment = refresh_payment_status(payment)
            except IvorypayError as exc:
                logger.warning(
                    'Deposit status refresh failed for %s: %s',
                    reference, exc)
        return Response({'payment': payment_payload(payment)})


class IvorypayPermanentAddressView(APIView):
    """GET /api/wallet/deposit-address/ivorypay?coin=USDT&network=BSC_MAINNET"""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not ivorypay_configured():
            return _not_configured()
        account, error = require_own_account(request)
        if error:
            return error
        token = str(request.query_params.get('coin') or 'USDT').upper()
        network = str(request.query_params.get('network') or '').upper()
        allowed = settings.IVORYPAY_CRYPTO_DEPOSIT_NETWORKS.get(token, [])
        if network not in allowed:
            return Response(
                {'error': f'Network {network or "(missing)"} is not '
                          f'supported for {token} deposits.'},
                status=status.HTTP_400_BAD_REQUEST)
        if network == 'BSC_TESTNET' and settings.IVORYPAY_ENVIRONMENT != 'TEST':
            return Response(
                {'error': 'BSC_TESTNET is only available in the TEST environment.'},
                status=status.HTTP_400_BAD_REQUEST)
        record, error_message = get_or_create_permanent_address(
            account, token, network)
        if error_message:
            return Response(
                {'error': error_message},
                status=status.HTTP_502_BAD_GATEWAY)
        return Response({
            'address': record.address,
            'token': record.token,
            'network': record.network,
            'permanent': True,
        })


def _payout_currency_error(currency):
    if currency not in settings.IVORYPAY_BANK_PAYOUT_CURRENCIES:
        return Response(
            {'error': f'Bank payouts are not supported for '
                      f'{currency or "(missing currency)"}.'},
            status=status.HTTP_400_BAD_REQUEST)
    return None


class IvorypayPayoutBanksView(APIView):
    """GET /api/wallet/payout-banks?currency=NGN

    Bank directory for bank-transfer withdrawals, proxied from
    Ivorypay (scoped to the business's active currencies) and
    filtered to the requested payout currency.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not ivorypay_configured():
            return _not_configured()
        account, error = require_own_account(request)
        if error:
            return error
        currency = str(
            request.query_params.get('currency') or '').upper() or None
        if currency:
            error = _payout_currency_error(currency)
            if error:
                return error
        try:
            banks = list_payout_banks(currency)
        except IvorypayUnavailable:
            return Response(
                {'error': 'Bank list is unavailable right now.'},
                status=status.HTTP_502_BAD_GATEWAY)
        except IvorypayError as exc:
            return Response(
                {'error': str(exc)}, status=status.HTTP_502_BAD_GATEWAY)
        return Response({'banks': banks, 'currency': currency})


class IvorypayResolvePayoutAccountView(APIView):
    """POST /api/wallet/payout-account/resolve

    {account_number, bank_code, currency, account_name?} — resolves
    the recipient account holder name so the user can confirm it
    before submitting a bank-transfer withdrawal. The account number
    is forwarded to Ivorypay only; never logged in full.
    """

    permission_classes = [IsAuthenticated]

    def post(self, request):
        if not ivorypay_configured():
            return _not_configured()
        account, error = require_own_account(request)
        if error:
            return error
        currency = str(
            request.data.get('currency')
            or request.data.get('fiat_currency') or '').upper()
        error = _payout_currency_error(currency)
        if error:
            return error
        account_number = re.sub(
            r'[\s-]', '', str(
                request.data.get('account_number')
                or request.data.get('accountNumber') or ''))
        bank_code = str(
            request.data.get('bank_code')
            or request.data.get('bankCode') or '').strip()
        account_name = str(
            request.data.get('account_name')
            or request.data.get('accountName') or '').strip() or None
        if not re.fullmatch(r'\d{5,20}', account_number):
            return Response(
                {'error': 'Enter a valid numeric bank account number.'},
                status=status.HTTP_400_BAD_REQUEST)
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,32}', bank_code):
            return Response(
                {'error': 'Select a bank first.'},
                status=status.HTTP_400_BAD_REQUEST)
        if currency == 'ZAR' and not account_name:
            return Response(
                {'error': 'Account holder name is required for ZAR.'},
                status=status.HTTP_400_BAD_REQUEST)
        try:
            resolved = resolve_payout_account(
                account_number, bank_code, currency,
                account_name=account_name)
        except IvorypayUnavailable:
            return Response(
                {'error': 'Account resolution is unavailable right now.'},
                status=status.HTTP_502_BAD_GATEWAY)
        except IvorypayError as exc:
            # Definite provider rejection (invalid account / bank).
            return Response(
                {'error': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        if not resolved['account_name']:
            return Response(
                {'error': 'Account could not be resolved. Check the '
                          'account number and bank.'},
                status=status.HTTP_400_BAD_REQUEST)
        return Response(resolved)


class AdminPayWithdrawalIvorypayView(APIView):
    """POST /api/admin/withdrawals/<uuid>/pay-ivorypay (admin only)."""

    permission_classes = [IsGoalignAdmin]

    def post(self, request, uuid):
        if not ivorypay_configured():
            return _not_configured()
        payment, error_message, http_status = initiate_withdrawal_payout(uuid)
        if payment is not None and http_status == 200:
            try:
                from apps.audit.services import record_admin_action
                from apps.authentication.models import GoalignAccount
                record_admin_action(
                    request, 'WITHDRAWAL_IVORYPAY_PAYOUT_INITIATED',
                    'WithdrawalRequest', str(uuid),
                    target_account=GoalignAccount.objects.filter(
                        id=payment.account_id).first(),
                    metadata={
                        'source': 'react_admin_api',
                        'reference': str(payment.reference),
                        'amount': str(payment.requested_amount),
                        'asset': payment.token,
                        'method': payment.method,
                    })
            except Exception:
                logger.exception('Failed to audit Ivorypay payout initiation')
        body = {}
        if payment is not None:
            body['payment'] = payment_payload(payment)
        if error_message:
            body['error'] = error_message
        else:
            body['message'] = 'Ivorypay payout initiated; awaiting provider confirmation.'
            body['status'] = 'processing'
        return Response(body, status=http_status)


class IvorypayWebhookView(APIView):
    """POST /api/webhooks/ivorypay — signature-verified, public.

    Verifies HMAC-SHA512 over the raw `data` bytes, persists the event
    durably (deduplicated), processes idempotently, returns 200.
    """

    permission_classes = [AllowAny]
    authentication_classes = []

    @csrf_exempt
    def dispatch(self, request, *args, **kwargs):
        return super().dispatch(request, *args, **kwargs)

    def post(self, request):
        if not ivorypay_configured():
            return _not_configured()
        raw_body = request.body or b''
        signature = request.headers.get('x-ivorypay-signature', '')
        payload = verify_webhook_signature(
            raw_body, signature, settings.IVORYPAY_SECRET_KEY)
        if payload is None:
            return Response(
                {'error': 'Invalid webhook signature.'},
                status=status.HTTP_401_UNAUTHORIZED)
        event_name = str(payload.get('event') or '')
        data = payload.get('data') or {}
        data_hash = hashlib.sha256(
            json.dumps(data, sort_keys=True, default=str).encode('utf-8')
        ).hexdigest()
        try:
            with transaction.atomic():
                event = IvorypayWebhookEvent.objects.create(
                    event=event_name,
                    reference=data.get('reference'),
                    data_hash=data_hash,
                    payload=_json_safe({'event': event_name, 'data': data}),
                )
        except IntegrityError:
            # Identical redelivery. If the first attempt failed to
            # process, re-drive it; otherwise acknowledge only.
            event = IvorypayWebhookEvent.objects.filter(
                event=event_name, data_hash=data_hash).first()
            if event is None or event.processed:
                return Response({'received': True, 'duplicate': True})
        try:
            process_webhook_event(event_name, data)
            event.processed = True
            event.save(update_fields=['processed'])
        except Exception as exc:
            # Persisted for later reconciliation; still 200 so the
            # provider does not hammer retries — the status endpoint
            # and duplicate deliveries can re-drive fulfilment. Mark
            # unprocessed so ops can find it.
            logger.exception('Ivorypay webhook processing failed')
            event.processing_error = str(exc)[:1000]
            event.save(update_fields=['processing_error'])
        return Response({'received': True})


class VipSubscriptionView(APIView):
    """GET /api/vip/subscription — current subscription + plans."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not ivorypay_configured():
            return _not_configured()
        account, error = require_own_account(request)
        if error:
            return error
        return Response({
            'vip_level': account.vip_level,
            'subscription': subscription_payload(
                current_subscription(account)),
            'plans': available_vip_plans(),
            'currency': settings.IVORYPAY_VIP_CURRENCY,
        })


class VipSubscribeView(APIView):
    """POST /api/vip/subscribe {level} -> {approval_url, subscription}.

    The user completes wallet-allowance approval on Ivorypay's hosted
    page; VIP is granted only after the first charge verifies SUCCESS.
    """

    permission_classes = [IsAuthenticated]

    def post(self, request):
        if not ivorypay_configured():
            return _not_configured()
        account, error = require_own_account(
            request, request.data.get('user_id') or request.data.get('userId'))
        if error:
            return error
        try:
            level = int(request.data.get('level'))
        except (TypeError, ValueError):
            return Response(
                {'error': 'Invalid VIP level.'},
                status=status.HTTP_400_BAD_REQUEST)
        subscription, approval_url, error_message, http_status = subscribe(
            account, level)
        body = {'subscription': subscription_payload(subscription)}
        if approval_url:
            body['approval_url'] = approval_url
        if error_message:
            body['error'] = error_message
        return Response(body, status=http_status)


class VipSubscriptionCancelView(APIView):
    """POST /api/vip/subscription/cancel — VIP until period end."""

    permission_classes = [IsAuthenticated]

    def post(self, request):
        if not ivorypay_configured():
            return _not_configured()
        account, error = require_own_account(request)
        if error:
            return error
        subscription, error_message, http_status = cancel_subscription(
            account)
        body = {'subscription': subscription_payload(subscription)}
        if error_message:
            body['error'] = error_message
        else:
            body['message'] = (
                'Subscription cancelled. VIP stays active until the '
                'end of the current period.')
        return Response(body, status=http_status)


class VipSubscriptionReapprovalView(APIView):
    """GET /api/vip/subscription/re-approval -> {approval_url}."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not ivorypay_configured():
            return _not_configured()
        account, error = require_own_account(request)
        if error:
            return error
        approval_url, error_message, http_status = reapproval_url(account)
        if error_message:
            return Response({'error': error_message}, status=http_status)
        return Response({'approval_url': approval_url})
