"""Ivorypay deposit/payout business logic.

Crediting rule (documented per brief): the user is credited
`settledAmountInCrypto` — the net crypto amount Ivorypay credits to the
business wallet after its fees — for BOTH crypto and fiat/mobile-money
collections. Fiat collections settle into the configured crypto token
(payout wallets disabled), and the authenticated verify response does
not expose the fiat amount, only crypto quantities; crediting the
settled crypto amount keeps the internal ledger backed 1:1 by what the
business actually received. The exact payable fiat amount
(amountInFiat, fee included) is stored as expected_amount for display.

Fulfilment is idempotent: payment row lock + fulfilled flag + unique
ledger reference (IVORYPAY_DEP_<reference>). Duplicate/out-of-order
webhooks and status-endpoint reconciliation all funnel through
reconcile_payment().
"""
import hashlib
import hmac
import json
import logging
import re
import uuid
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from apps.authentication.models import GoalignAccount
from apps.ledger.services import post_ledger_transaction
from apps.wallets.models import WithdrawalRequest

from .client import IvorypayClient, IvorypayError, IvorypayUnavailable
from .models import (
    IvorypayPayment, IvorypayPermanentAddress, IvorypayWebhookEvent,
)

logger = logging.getLogger(__name__)

TERMINAL_STATUSES = {'success', 'failed', 'expired', 'mismatch'}
_STATUS_MAP = {
    'PENDING': 'pending',
    'PROCESSING': 'processing',
    'CONFIRMING': 'processing',
    'SUCCESS': 'success',
    'FAILED': 'failed',
    'EXPIRED': 'expired',
    'MISMATCH': 'mismatch',
    'CANCELLED': 'failed',
    'FIAT_PAYMENT_RECEIVED': 'processing',
    'CRYPTO_PAYMENT_RECEIVED': 'processing',
}


def _decimal(value):
    """Coerce a provider/user amount to Decimal, or None if invalid."""
    if value is None or isinstance(value, bool):
        return None
    try:
        amount = value if isinstance(value, Decimal) else Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    if amount.is_nan() or amount.is_infinite():
        return None
    return amount


def _json_safe(value):
    """Make provider payloads (with Decimals) JSONField-safe."""
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, dict):
        return {k: _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(v) for v in value]
    return value


def payment_payload(payment):
    return {
        'reference': str(payment.reference),
        'direction': payment.direction,
        'method': payment.method,
        'status': payment.status,
        'token': payment.token,
        'network': payment.network,
        'fiat_currency': payment.fiat_currency,
        'requested_amount': str(payment.requested_amount),
        'expected_amount': (
            str(payment.expected_amount)
            if payment.expected_amount is not None else None),
        'settled_amount': (
            str(payment.settled_amount)
            if payment.settled_amount is not None else None),
        'credited_amount': (
            str(payment.credited_amount)
            if payment.credited_amount is not None else None),
        'provider_txid': payment.provider_txid,
        'collection_details': payment.collection_details or {},
        'failure_reason': payment.failure_reason,
        'expires_at': (
            payment.expires_at.isoformat() if payment.expires_at else None),
        'created_at': (
            payment.created_at.isoformat() if payment.created_at else None),
    }


# ----------------------------------------------------------------------
# Deposits
# ----------------------------------------------------------------------

def validate_deposit_request(data):
    """Return (cleaned dict, error message). Allowlist-validated."""
    method = str(data.get('method') or '').strip().lower()
    amount = _decimal(data.get('amount'))
    if amount is None or amount <= 0:
        return None, 'Amount must be a positive number.'

    if method == 'crypto':
        token = str(data.get('token') or data.get('asset') or 'USDT').upper()
        network = str(data.get('network') or '').upper()
        allowed = settings.IVORYPAY_CRYPTO_DEPOSIT_NETWORKS.get(token)
        if not allowed:
            return None, f'Crypto deposits in {token} are not supported.'
        if network not in allowed:
            return None, f'Network {network or "(missing)"} is not supported for {token} deposits.'
        if network == 'BSC_TESTNET' and settings.IVORYPAY_ENVIRONMENT != 'TEST':
            return None, 'BSC_TESTNET is only available in the TEST environment.'
        return {
            'method': 'crypto', 'amount': amount,
            'token': token, 'network': network, 'fiat_currency': None,
            'phone_number': None, 'mobile_money_network': None,
        }, None

    if method in ('fiat', 'mobile_money'):
        currency = str(
            data.get('fiat_currency') or data.get('currency') or '').upper()
        if currency not in settings.IVORYPAY_FIAT_CURRENCIES:
            return None, f'Fiat currency {currency or "(missing)"} is not supported.'
        phone = str(data.get('phone_number') or data.get('phoneNumber') or '').strip()
        if method == 'mobile_money':
            if currency not in settings.IVORYPAY_MOBILE_MONEY_CURRENCIES:
                return None, f'Mobile money is not supported for {currency}.'
            if not re.fullmatch(r'\+\d{8,15}', phone):
                return None, 'A valid mobile money number with country code is required.'
            codes = settings.IVORYPAY_MOBILE_MONEY_CALLING_CODES.get(
                currency, [])
            if codes and not any(
                    phone[1:].startswith(code) for code in codes):
                return None, (
                    f'Phone country does not match {currency} mobile '
                    'money countries.')
        if currency in ('XOF', 'XAF') and amount != amount.to_integral_value():
            return None, f'{currency} amounts must be whole numbers.'
        mm_network = str(
            data.get('mobile_money_network')
            or data.get('mobileMoneyNetwork') or '').upper() or None
        if mm_network:
            if method != 'mobile_money' or currency != 'XOF' or mm_network not in (
                    'WAVE_CIV', 'WAVE_SEN'):
                return None, (
                    'mobileMoneyNetwork must be WAVE_CIV or WAVE_SEN '
                    'for XOF mobile-money collections.')
        return {
            'method': method, 'amount': amount,
            'token': settings.IVORYPAY_SETTLEMENT_TOKEN,
            'network': None, 'fiat_currency': currency,
            'phone_number': phone or None,
            'mobile_money_network': mm_network,
        }, None

    return None, 'Method must be crypto, fiat, or mobile_money.'



def _collection_error_message(exc):
    """Map provider collection errors to clear user-facing messages."""
    if exc.error_code == 'COLLECTION_NOT_APPROVED':
        return (
            'Mobile money approval did not complete in time. Check the '
            'payment status before trying again — do not pay twice.')
    text = str(exc).lower()
    if 'mobile money is not supported' in text:
        return 'Mobile money is not supported for this currency.'
    if 'valid mobile money number' in text or 'invalid phone' in text:
        return 'Enter a valid mobile money number with its country code.'
    if 'network' in text and ('detect' in text or 'unsupported' in text):
        return (
            'Could not detect the mobile money network from this '
            'number. Check the number and try again.')
    return str(exc)



def quote_fiat_deposit(account, cleaned, client=None):
    """Quote-before-debit for fiat/mobile-money collections.

    Generates the payment reference up front (quoteReference must be
    the same UUID later submitted as reference) and returns
    (reference, payment_quote_dict, error_message, http_status).
    The collectionQuote token expires in ~5 minutes; the frontend
    shows principal/fee/total and the user confirms before creation.
    """
    client = client or IvorypayClient()
    reference = uuid.uuid4()
    params = {
        'amount': str(cleaned['amount']),
        'fiatCurrency': cleaned['fiat_currency'],
        'token': cleaned['token'],
        'amountType': 'FIAT',
        'source': 'BUSINESS_API_FIAT_COLLECTION',
        'context': settings.IVORYPAY_ENVIRONMENT,
        'blockchain': (
            'BSC_TESTNET' if settings.IVORYPAY_ENVIRONMENT == 'TEST'
            else 'BSC_MAINNET'),
        'quoteReference': str(reference),
        'businessFeeInFiat': '0',
    }
    if cleaned.get('phone_number'):
        params['phoneNumber'] = cleaned['phone_number']
    if cleaned.get('mobile_money_network'):
        params['mobileMoneyNetwork'] = cleaned['mobile_money_network']
    try:
        data = client.get_collection_quote(params)
    except IvorypayError as exc:
        if exc.error_code == 'COLLECTION_CURRENCY_NOT_ENABLED':
            return None, None, (
                f"{cleaned['fiat_currency']} collections are not "
                'enabled on the Ivorypay account. Enable the currency '
                'for this business/environment in the Ivorypay '
                'dashboard.'), 400
        return None, None, _collection_error_message(exc), 400
    quote = data.get('paymentQuote') or {}
    if not quote.get('collectionQuote'):
        return None, None, (
            'Ivorypay did not return a collection quote.'), 502
    return reference, {
        'currency': quote.get('currency') or cleaned['fiat_currency'],
        'fee_bearer': quote.get('feeBearer'),
        'principal_amount': str(_decimal(quote.get('principalAmount'))),
        'platform_fee': str(_decimal(quote.get('platformFee'))),
        'business_fee': str(_decimal(quote.get('businessFee'))),
        'total_amount': str(_decimal(quote.get('totalAmount'))),
        'merchant_net_amount': str(_decimal(quote.get('merchantNetAmount'))),
        'collection_quote': quote.get('collectionQuote'),
        'expires_at': quote.get('expiresAt'),
    }, None, 200


def create_deposit(account, cleaned, client=None, reference=None,
                   collection_quote=None):
    """Create the intent row first, then the IVB collection.

    Returns (payment, error_message, http_status_hint).
    """
    client = client or IvorypayClient()
    reference = reference or uuid.uuid4()
    payment = IvorypayPayment.objects.create(
        account=account,
        direction='deposit',
        method=cleaned['method'],
        reference=reference,
        status='pending',
        environment=settings.IVORYPAY_ENVIRONMENT,
        token=cleaned['token'],
        network=cleaned['network'],
        fiat_currency=cleaned['fiat_currency'],
        requested_amount=cleaned['amount'],
    )

    names = (account.display_name or '').strip().split(' ', 1)
    payload = {
        'mode': 'API',
        'amount': cleaned['amount'],
        'email': account.email,
        'firstName': names[0] or 'Goalign',
        'lastName': names[1] if len(names) > 1 else 'User',
        'reference': str(reference),
        'crypto': cleaned['token'],
        'metadata': json.dumps({
            'goalign_account_id': account.id, 'purpose': 'deposit'}),
    }
    if cleaned['method'] == 'crypto':
        payload.update({
            'type': 'CRYPTO',
            'chain': cleaned['network'],
            'baseFiat': settings.IVORYPAY_BASE_FIAT,
        })
    else:
        payload.update({
            'type': 'FIAT',
            'baseFiat': cleaned['fiat_currency'],
        })
        if cleaned['phone_number']:
            payload['phoneNumber'] = cleaned['phone_number']
        if cleaned.get('mobile_money_network'):
            payload['mobileMoneyNetwork'] = cleaned['mobile_money_network']
        if collection_quote:
            # amount stays the principal; the token attests the user
            # approved the quoted total (fee per dashboard setting).
            payload['collectionQuote'] = collection_quote

    try:
        data = client.create_collection(payload)
    except IvorypayUnavailable as exc:
        # Outcome unknown: keep the intent pending under the same
        # reference; reconciliation/webhook will settle it. Never
        # create a second collection for the same deposit.
        payment.failure_reason = f'Provider unreachable: {exc}'
        payment.save(update_fields=['failure_reason', 'updated_at'])
        return payment, str(exc), 502
    except IvorypayError as exc:
        payment.status = 'failed'
        if exc.error_code == 'COLLECTION_CURRENCY_NOT_ENABLED':
            # Collections need an explicit per-business currency grant
            # (TEST and LIVE separately); surface this distinctly so
            # ops enable it in the dashboard instead of debugging code.
            currency = cleaned['fiat_currency'] or settings.IVORYPAY_BASE_FIAT
            message = (
                f'{currency} collections are not enabled on the '
                'Ivorypay account. Enable the currency for this '
                'business/environment in the Ivorypay dashboard.')
            payment.failure_reason = f'{exc.error_code}: {message}'
            payment.save(update_fields=['status', 'failure_reason', 'updated_at'])
            return payment, message, 400
        if exc.error_code in (
                'COLLECTION_QUOTE_EXPIRED', 'COLLECTION_QUOTE_CHANGED'):
            # retrySafe per docs: no debit happened. Frontend must
            # re-quote and get fresh user confirmation.
            message = (
                'The quoted total expired or changed. Review the new '
                'quote and confirm again.')
            payment.failure_reason = f'{exc.error_code}: {message}'
            payment.save(update_fields=['status', 'failure_reason', 'updated_at'])
            return payment, message, 400
        message = _collection_error_message(exc)
        payment.failure_reason = f'{exc.error_code or "ERROR"}: {message}'
        payment.save(update_fields=['status', 'failure_reason', 'updated_at'])
        return payment, message, 400

    payment.collection_details = _json_safe(data.get('collectionDetails') or {})
    payment.provider_payload = _json_safe(data)
    if cleaned['method'] == 'crypto':
        payment.expected_amount = _decimal(data.get('amountInCrypto'))
    else:
        payment.expected_amount = _decimal(data.get('amountInFiat'))
    expires = data.get('expiresAt')
    if expires:
        payment.expires_at = parse_datetime(str(expires))
    payment.save(update_fields=[
        'collection_details', 'provider_payload', 'expected_amount',
        'expires_at', 'updated_at'])
    return payment, None, 201


def get_or_create_permanent_address(account, token, network, client=None):
    """Permanent per-customer deposit address (idempotent at IVB)."""
    existing = IvorypayPermanentAddress.objects.filter(
        account=account, token=token, network=network,
        environment=settings.IVORYPAY_ENVIRONMENT).first()
    if existing:
        return existing, None
    client = client or IvorypayClient()
    names = (account.display_name or '').strip().split(' ', 1)
    try:
        data = client.create_blockchain_account({
            'firstName': names[0] or 'Goalign',
            'lastName': names[1] if len(names) > 1 else 'User',
            'email': account.email,
            'blockchain': network,
            'token': token,
        })
    except IvorypayError as exc:
        return None, str(exc)
    address = data.get('address')
    if not address:
        return None, 'Ivorypay did not return a deposit address.'
    record, _ = IvorypayPermanentAddress.objects.get_or_create(
        account=account, token=token, network=network,
        environment=settings.IVORYPAY_ENVIRONMENT,
        defaults={
            'address': address,
            'provider_customer_id': data.get('customerId'),
        })
    return record, None


# ----------------------------------------------------------------------
# Reconciliation / fulfilment
# ----------------------------------------------------------------------

def reconcile_payment(payment, provider_data):
    """Apply a verified provider status to a payment, idempotently.

    provider_data comes from the authenticated verify endpoint (or a
    signature-verified webhook that we then confirm via verify).
    Returns the updated payment.
    """
    with transaction.atomic():
        payment = (
            IvorypayPayment.objects.select_for_update()
            .get(pk=payment.pk))
        if payment.fulfilled:
            return payment

        status = _STATUS_MAP.get(
            str(provider_data.get('status') or '').upper())
        token = str(
            provider_data.get('token') or provider_data.get('crypto') or ''
        ).upper()
        received = _decimal(provider_data.get('receivedAmountInCrypto'))
        expected_crypto = _decimal(provider_data.get('expectedAmountInCrypto'))
        settled = _decimal(provider_data.get('settledAmountInCrypto'))
        tx_hash = provider_data.get('cryptoTransactionHash')

        payment.provider_payload = _json_safe(provider_data)
        if received is not None:
            payment.received_amount = received
        if settled is not None:
            payment.settled_amount = settled
        if tx_hash:
            payment.provider_txid = str(tx_hash)
        if provider_data.get('failureReason'):
            payment.failure_reason = str(provider_data['failureReason'])

        if status is None:
            payment.save()
            return payment

        # A terminal failure after a success must not un-fulfil; the
        # fulfilled check above already returned. Non-terminal updates
        # never downgrade a terminal state.
        if payment.status in TERMINAL_STATUSES and status not in TERMINAL_STATUSES:
            payment.save()
            return payment

        if status != 'success':
            payment.status = status
            payment.save()
            if payment.direction == 'withdrawal' and status in (
                    'failed', 'expired', 'mismatch'):
                _fail_withdrawal_payout(payment)
            return payment

        # SUCCESS: validate before moving money.
        if token and token != payment.token:
            payment.status = 'mismatch'
            payment.failure_reason = (
                f'Token mismatch: expected {payment.token}, got {token}.')
            payment.save()
            logger.warning(
                'Ivorypay payment %s token mismatch', payment.reference)
            return payment

        if payment.direction == 'deposit':
            # Underpayment guard: provider normally reports MISMATCH,
            # but never credit a short payment as if it were whole.
            if (received is not None and expected_crypto is not None
                    and expected_crypto > 0 and received < expected_crypto):
                payment.status = 'mismatch'
                payment.failure_reason = (
                    f'Underpayment: received {received} of '
                    f'{expected_crypto} {payment.token}.')
                payment.save()
                logger.warning(
                    'Ivorypay deposit %s underpaid', payment.reference)
                return payment
            credit_amount, hold_reason = _settlement_credit_amount(
                provider_data, payment, settled)
            if credit_amount is None or credit_amount <= 0:
                # No verifiable crypto credit (missing settled amount,
                # or fiat retained in a payout wallet): stay
                # processing for ops reconciliation; never credit an
                # unbacked valuation.
                payment.status = 'processing'
                payment.failure_reason = hold_reason or (
                    'Provider reported SUCCESS without a settled amount.')
                payment.save()
                logger.warning(
                    'Ivorypay deposit %s held: %s',
                    payment.reference, payment.failure_reason)
                return payment
            _credit_deposit(payment, credit_amount)
        else:
            _complete_withdrawal_payout(payment)

        payment.status = 'success'
        payment.fulfilled = True
        payment.save()
        return payment



def _settlement_credit_amount(provider_data, payment, settled):
    """Amount of `payment.token` actually credited to the business.

    Default (payout wallets disabled): fiat proceeds settle in the
    crypto token and settledAmountInCrypto is the actual credit.
    With payout wallets enabled, `settlementCredit` identifies the
    actual wallet credit separately from its crypto valuation: if it
    shows a fiat-currency credit, the business received fiat, not
    token, so crediting the crypto valuation would create an unbacked
    liability — hold for ops instead. If it shows a token credit, use
    its amount. Shape is not fully documented, so parse defensively.
    Returns (amount_or_None, hold_reason_or_None).
    """
    credit = provider_data.get('settlementCredit')
    if isinstance(credit, dict) and credit:
        currency = str(
            credit.get('currency') or credit.get('token') or '').upper()
        amount = _decimal(
            credit.get('amount')
            if credit.get('amount') is not None
            else credit.get('amountInCrypto'))
        if currency and currency != payment.token:
            return None, (
                f'Fiat settlement retained in {currency} payout wallet; '
                'manual reconciliation required before crediting.')
        if amount is not None:
            return amount, None
    return settled, None


def _credit_deposit(payment, settled):
    account = GoalignAccount.objects.get(id=payment.account_id)
    try:
        with transaction.atomic():
            post_ledger_transaction(
                reference_id=f'IVORYPAY_DEP_{payment.reference}',
                transaction_type='IVORYPAY_DEPOSIT',
                description=(
                    f'Ivorypay {payment.method} deposit '
                    f'{payment.reference}'),
                entries=[
                    {'user': account, 'account_type': 'spot',
                     'asset': payment.token, 'direction': 'credit',
                     'amount': settled},
                    {'user': None, 'account_type': 'system_ivorypay_deposits',
                     'asset': payment.token, 'direction': 'debit',
                     'amount': settled},
                ])
    except IntegrityError:
        # Unique ledger reference already exists: credited by a racing
        # webhook/reconcile. Treat as fulfilled, never double-credit.
        logger.info(
            'Ivorypay deposit %s already credited', payment.reference)
    payment.credited_amount = settled


def _complete_withdrawal_payout(payment):
    wd = (
        WithdrawalRequest.objects.select_for_update()
        .filter(id=payment.withdrawal_id).first())
    if not wd or wd.status == 'completed':
        return
    # DB trigger requires provider_txid for 'completed'. Crypto payouts
    # carry the on-chain hash; fiat payouts use the IVB reference as
    # the provider transaction identifier.
    wd.provider_txid = payment.provider_txid or f'ivorypay:{payment.reference}'
    wd.status = 'completed'
    wd.save(update_fields=['status', 'provider_txid', 'updated_at'])


def _fail_withdrawal_payout(payment):
    """Refund a failed payout exactly once (status guard under lock)."""
    if payment.fulfilled:
        return
    wd = (
        WithdrawalRequest.objects.select_for_update()
        .filter(id=payment.withdrawal_id).first())
    if not wd or wd.status != 'processing':
        return
    account = GoalignAccount.objects.filter(id=wd.user_id).first()
    if not account:
        logger.error(
            'Ivorypay payout %s: withdrawal owner missing', payment.reference)
        return
    wd.status = 'failed'
    wd.save(update_fields=['status', 'updated_at'])
    try:
        with transaction.atomic():
            post_ledger_transaction(
                reference_id=f'WD_REFUND_{wd.withdrawal_uuid}',
                transaction_type='WITHDRAWAL_PAYOUT_FAILED_REFUND',
                description=f'Refund for failed Ivorypay payout {payment.reference}',
                entries=[
                    {'user': account, 'account_type': 'spot',
                     'asset': wd.asset, 'direction': 'credit',
                     'amount': wd.amount},
                    {'user': None, 'account_type': 'system_withdrawals',
                     'asset': wd.asset, 'direction': 'debit',
                     'amount': wd.amount},
                ])
    except IntegrityError:
        logger.info(
            'Withdrawal %s already refunded', wd.withdrawal_uuid)
    payment.fulfilled = True
    payment.save(update_fields=['fulfilled', 'updated_at'])


def refresh_payment_status(payment, client=None):
    """Authenticated status read + reconcile (webhook-missed fallback)."""
    client = client or IvorypayClient()
    data = client.verify_transaction(str(payment.reference))
    return reconcile_payment(payment, data)


# ----------------------------------------------------------------------
# Bank payout directory + account resolution (pre-withdrawal checks)
# ----------------------------------------------------------------------

def list_payout_banks(currency=None, client=None):
    """Banks available for fiat payout, optionally filtered by currency.

    Provider list is already scoped to the business's active
    currencies; we additionally drop anything outside the bank-payout
    allowlist and normalize to plain strings for the frontend.
    """
    client = client or IvorypayClient()
    data = client.list_payout_banks()
    if isinstance(data, dict):
        records = data.get('records') or data.get('banks') or []
    elif isinstance(data, list):
        records = data
    else:
        records = []
    allowed = set(settings.IVORYPAY_BANK_PAYOUT_CURRENCIES)
    banks = []
    for record in records:
        if not isinstance(record, dict):
            continue
        bank_currency = str(record.get('currency') or '').upper()
        name = str(record.get('name') or '').strip()
        code = str(record.get('code') or '').strip()
        if not name or not code:
            continue
        if bank_currency and bank_currency not in allowed:
            continue
        if currency and bank_currency != currency:
            continue
        banks.append({
            'name': name,
            'code': code,
            'country': str(record.get('country') or '').upper() or None,
            'currency': bank_currency or currency,
        })
    banks.sort(key=lambda b: b['name'].lower())
    return banks


def resolve_payout_account(account_number, bank_code, currency,
                           account_name=None, client=None):
    """Resolve a bank account holder name before payout.

    Never logs the account number. For ZAR the provider echoes the
    supplied name (not a bank-confirmed match) — callers must not
    present it as verified; see `name_verified` in the result.
    """
    client = client or IvorypayClient()
    payload = {
        'accountNumber': account_number,
        'bankCode': bank_code,
        'currency': currency,
    }
    if account_name:
        payload['accountName'] = account_name
    data = client.resolve_payout_account(payload)
    if not isinstance(data, dict):
        data = {}
    resolved_name = str(data.get('accountName') or '').strip()
    return {
        'account_name': resolved_name or None,
        'bank_code': str(data.get('bankCode') or bank_code),
        'currency': currency,
        'name_verified': currency != 'ZAR' and bool(resolved_name),
    }


# ----------------------------------------------------------------------
# Withdrawal payout initiation (admin)
# ----------------------------------------------------------------------

def _supported_payout_combos(data):
    """Parse supported network-tokens into {(NETWORK, TOKEN), ...}.

    Tolerates the plausible provider shapes: flat [{network, token}],
    grouped [{network, tokens: [...]}] / [{token, networks: [...]}],
    and mappings {NETWORK: [tokens]} / {TOKEN: [networks]}. Returns
    an empty set when nothing recognizable is present.
    """
    combos = set()

    def add(network, token):
        network = str(network or '').strip().upper()
        token = str(token or '').strip().upper()
        if network and token:
            combos.add((network, token))

    def add_group(key, values):
        for value in values or []:
            if isinstance(value, dict):
                add(key, value.get('token') or value.get('symbol')
                    or value.get('currency'))
                add(value.get('network') or value.get('chain'), key)
            else:
                add(key, value)
                add(value, key)

    if isinstance(data, dict):
        records = (data.get('records') or data.get('networks')
                   or data.get('tokens') or data.get('data'))
        if isinstance(records, list):
            data = records
        else:
            for key, values in data.items():
                if isinstance(values, list):
                    add_group(key, values)
            return combos
    if isinstance(data, list):
        for record in data:
            if not isinstance(record, dict):
                continue
            network = record.get('network') or record.get('chain')
            token = (record.get('token') or record.get('symbol')
                     or record.get('currency'))
            add(network, token)
            if network and isinstance(record.get('tokens'), list):
                for value in record['tokens']:
                    add(network, value.get('token') if isinstance(
                        value, dict) else value)
            if token and isinstance(record.get('networks'), list):
                for value in record['networks']:
                    add(value.get('network') if isinstance(
                        value, dict) else value, token)
    return combos


def _crypto_payout_supported(client, asset, network):
    """True/False when the provider list is readable, else None.

    Payout docs omit BSC_MAINNET while collections support it, so the
    live list is the arbiter. A failed/unparseable read returns None:
    callers proceed as before rather than blocking payouts on a flaky
    read (provider rejection remains the definite-failure path).
    """
    try:
        data = client.get_supported_payout_network_tokens()
    except IvorypayError as exc:
        logger.warning(
            'Ivorypay supported-network check failed (%s); '
            'proceeding without it', exc)
        return None
    combos = _supported_payout_combos(data)
    if not combos:
        logger.warning(
            'Ivorypay supported-network list unrecognized; '
            'proceeding without it')
        return None
    return (network, asset) in combos


def initiate_withdrawal_payout(withdrawal_uuid, client=None):
    """Start an IVB payout for a pending withdrawal.

    Returns (payment, error_message, http_status_hint). Double-pay
    protection: withdrawal row lock + status must be 'pending' +
    unique payment reference saved before the provider call. A second
    click while processing/completed gets 409 and sends nothing.
    """
    client = client or IvorypayClient()
    with transaction.atomic():
        wd = (
            WithdrawalRequest.objects.select_for_update()
            .filter(withdrawal_uuid=withdrawal_uuid).first())
        if not wd:
            return None, 'Withdrawal request not found', 404
        if wd.status != 'pending':
            return None, f'Withdrawal is already {wd.status}.', 409

        method = (wd.payout_method or 'crypto').lower()
        asset = wd.asset.upper()
        if method == 'crypto':
            network = (wd.network or '').upper()
            allowed = settings.IVORYPAY_CRYPTO_PAYOUT_NETWORKS.get(asset, [])
            if network not in allowed:
                return None, (
                    f'Network {network or "(missing)"} is not an Ivorypay '
                    f'payout network for {asset}. Approve manually with a '
                    'provider txid instead.'), 400
            if not wd.address:
                return None, 'Withdrawal has no destination address.', 400
            payment_method, fiat_currency = 'crypto', None
        elif method in ('bank_transfer', 'mobile_money'):
            if asset not in ('USDT', 'USDC'):
                return None, (
                    'Ivorypay fiat payouts are denominated in USDT/USDC; '
                    f'this withdrawal is {asset}.'), 400
            if not wd.fiat_currency or not wd.account_number:
                return None, (
                    'Withdrawal is missing fiat payout destination '
                    '(currency/account number).'), 400
            if method == 'bank_transfer' and not wd.bank_code:
                return None, 'Bank transfer withdrawal is missing bank code.', 400
            if (method == 'mobile_money' and not wd.bank_code
                    and settings.IVORYPAY_ENVIRONMENT == 'TEST'):
                # Docs: TEST mobile-money payouts require an explicit
                # correspondent (bankCode); LIVE auto-detects.
                return None, (
                    'TEST mobile-money payout requires a correspondent '
                    'bank code on the withdrawal.'), 400
            payment_method = (
                'fiat' if method == 'bank_transfer' else 'mobile_money')
            fiat_currency = wd.fiat_currency.upper()
            network = None
        else:
            return None, f'Unknown payout method {method}.', 400

        account = GoalignAccount.objects.filter(id=wd.user_id).first()
        if not account:
            return None, 'Withdrawal owner not found', 404

        # Crypto: confirm the token/network combo is actually a
        # supported payout route before claiming (payout docs omit
        # BSC_MAINNET, collections include it). Definite unsupported
        # -> 400, withdrawal stays pending, no claim/refund. A failed
        # check (None) proceeds as before.
        if payment_method == 'crypto':
            supported = _crypto_payout_supported(client, asset, network)
            if supported is False:
                return None, (
                    f'Ivorypay does not support {asset} payouts on '
                    f'{network}. Withdrawal left pending; approve '
                    'manually with a provider txid instead.'), 400

        # Pre-payout checks (docs: check balance and quote first).
        # Fees/gas are charged to the business balance on top of the
        # principal (quote totalAmountInCrypto), so the balance must
        # cover the quoted total, not just the withdrawal amount.
        # Any failure here leaves the withdrawal pending and unpaid.
        try:
            if payment_method == 'crypto':
                quote = client.quote_crypto_payout(
                    wd.amount, asset, network, wd.address,
                    settings.IVORYPAY_BASE_FIAT)
            else:
                quote = client.quote_fiat_payout(
                    wd.amount, asset, fiat_currency,
                    'BANK_TRANSFER' if method == 'bank_transfer'
                    else 'MOBILE_MONEY')
            balance_data = client.get_balance(settings.IVORYPAY_BASE_FIAT)
        except IvorypayError as exc:
            return None, f'Pre-payout check failed: {exc}', 502
        required = _decimal(quote.get('totalAmountInCrypto')) or wd.amount
        available = None
        for row in balance_data.get('breakDown') or []:
            if str(row.get('currency') or '').upper() == asset:
                available = _decimal(row.get('balance'))
                break
        if available is None or available < required:
            return None, (
                f'Insufficient Ivorypay business balance: need '
                f'{required} {asset} (incl. fees), have '
                f'{available if available is not None else "unknown"}. '
                'Withdrawal left pending.'), 400

        reference = uuid.uuid4()
        payment = IvorypayPayment.objects.create(
            account=account,
            withdrawal=wd,
            direction='withdrawal',
            method=payment_method,
            reference=reference,
            status='pending',
            environment=settings.IVORYPAY_ENVIRONMENT,
            token=asset,
            network=network,
            fiat_currency=fiat_currency,
            requested_amount=wd.amount,
            provider_payload={'quote': _json_safe(quote)},
        )
        # Claim the withdrawal before calling the provider so a
        # concurrent click/manual approve cannot also pay it.
        wd.status = 'processing'
        wd.save(update_fields=['status', 'updated_at'])

    # Provider call outside the row lock; state is already claimed.
    try:
        if payment_method == 'crypto':
            data = client.create_crypto_payout({
                'network': network,
                'address': wd.address,
                'amount': wd.amount,
                'token': asset,
                'reference': str(reference),
            })
        else:
            payload = {
                'amount': wd.amount,
                'token': asset,
                'fiatCurrency': fiat_currency,
                'payoutMethod': (
                    'BANK_TRANSFER' if method == 'bank_transfer'
                    else 'MOBILE_MONEY'),
                'accountNumber': wd.account_number,
                'reference': str(reference),
            }
            if wd.bank_code:
                payload['bankCode'] = wd.bank_code
            if wd.account_name:
                payload['accountName'] = wd.account_name
            # Bind initiation to the quoted terms when provided.
            if quote.get('payoutTermsVersion') is not None:
                payload['payoutTermsVersion'] = int(
                    quote['payoutTermsVersion'])
            if quote.get('payoutQuoteFingerprint'):
                payload['payoutQuoteFingerprint'] = str(
                    quote['payoutQuoteFingerprint'])
            data = client.create_fiat_payout(payload)
    except IvorypayUnavailable as exc:
        # Unknown outcome: withdrawal stays 'processing' under this
        # reference. Do NOT refund or re-pay; reconcile via webhook /
        # status read. Admin sees the processing state.
        payment.failure_reason = f'Provider unreachable: {exc}'
        payment.save(update_fields=['failure_reason', 'updated_at'])
        return payment, (
            'Ivorypay outcome unknown; withdrawal left processing for '
            'reconciliation. Do not pay again.'), 502
    except IvorypayError as exc:
        # Definitive rejection (e.g. insufficient business balance,
        # invalid destination): no money moved. Fail + refund once.
        payment.status = 'failed'
        payment.failure_reason = str(exc)
        payment.save(update_fields=['status', 'failure_reason', 'updated_at'])
        with transaction.atomic():
            locked = IvorypayPayment.objects.select_for_update().get(
                pk=payment.pk)
            _fail_withdrawal_payout(locked)
        return payment, str(exc), 400

    payment.provider_payload = {
        **(payment.provider_payload or {}),
        'initiation': _json_safe(data),
    }
    payment.status = 'processing'
    payment.save(update_fields=['provider_payload', 'status', 'updated_at'])
    return payment, None, 200


# ----------------------------------------------------------------------
# Webhooks
# ----------------------------------------------------------------------

def verify_webhook_signature(raw_body, signature, secret_key):
    """HMAC-SHA512 hex of the compact JSON `data` value only.

    Uses the docs' raw-bytes approach: locate the top-level `data`
    value in the original body and hash its exact bytes, so number
    formatting/key order can never break verification.
    """
    if not isinstance(signature, str) or not re.fullmatch(
            r'[0-9a-fA-F]{128}', signature or ''):
        return None
    try:
        text = raw_body.decode('utf-8')
        payload = json.loads(text, parse_float=Decimal, parse_int=Decimal)
    except (ValueError, UnicodeDecodeError):
        return None
    if not isinstance(payload, dict) or 'data' not in payload:
        return None

    decoder = json.JSONDecoder()
    try:
        position = text.index('{') + 1
        data_json = None
        seen = set()
        while True:
            while text[position].isspace():
                position += 1
            if text[position] == '}':
                break
            key, position = decoder.raw_decode(text, position)
            if key in seen:
                return None
            seen.add(key)
            while text[position].isspace():
                position += 1
            if text[position] != ':':
                return None
            position += 1
            while text[position].isspace():
                position += 1
            start = position
            _, position = decoder.raw_decode(text, position)
            if key == 'data':
                data_json = text[start:position].encode('utf-8')
            while text[position].isspace():
                position += 1
            if text[position] == '}':
                break
            position += 1
    except (ValueError, IndexError):
        return None
    if data_json is None:
        return None
    expected = hmac.new(
        secret_key.encode('utf-8'), data_json, hashlib.sha512).hexdigest()
    if not hmac.compare_digest(expected, signature.lower()):
        return None
    return payload


def process_webhook_event(event_name, data, client=None):
    """Route a verified webhook to reconciliation. Idempotent.

    The event label is NOT signed, so fulfilment decisions always go
    through the authenticated verify read for known references.
    Permanent-address deposits have no reference we created: they are
    matched by destination address and credited on settled amount,
    deduplicated by provider tx hash.
    """
    if event_name in ('invoice.create', 'invoice.payment_failed'):
        # VIP subscription charge attempt. invoice.create is not proof
        # of payment; the handler verifies before granting VIP.
        from .vip import process_invoice_event
        return process_invoice_event(event_name, data, client=client)
    if event_name.startswith('staticAccountDeposit'):
        # Static virtual accounts are not integrated in this pass
        # (NGN route needs BVN/NIN/CAC identity numbers; no XOF).
        # Acknowledge and ignore safely; never credit from these.
        logger.info(
            'Ivorypay %s ignored (static virtual accounts not '
            'integrated)', event_name)
        return None
    if event_name.startswith('permanentWalletDeposit'):
        # No reference we created; match by destination address even if
        # the payload carries a provider-side reference.
        return _process_permanent_address_deposit(data)
    reference = data.get('reference')
    if reference:
        payment = IvorypayPayment.objects.filter(
            reference=reference).first()
        if payment is None:
            # Subscription charges also surface as collection events
            # with the invoice reference; re-drive the VIP grant from
            # the stored invoice payload (verify still decides).
            from .models import VipSubscription
            from .vip import process_invoice_event
            subscription = VipSubscription.objects.filter(
                last_invoice_reference=str(reference)).first()
            if subscription is not None and subscription.provider_payload:
                return process_invoice_event(
                    'invoice.create', subscription.provider_payload,
                    client=client)
            logger.warning(
                'Ivorypay webhook for unknown reference %s', reference)
            return None
        if payment.fulfilled:
            return payment
        # Confirm with an authenticated status read before moving money.
        try:
            return refresh_payment_status(payment, client=client)
        except IvorypayError:
            # Verify read failed; fall back to the signed webhook data
            # only for non-success states. Success without confirmation
            # waits for reconciliation rather than crediting blind.
            status = str(data.get('status') or '').upper()
            if status == 'SUCCESS':
                logger.warning(
                    'Ivorypay webhook success for %s unconfirmed; '
                    'deferring to reconciliation', reference)
                return payment
            return reconcile_payment(payment, data)

    logger.info('Ivorypay webhook %s ignored (no reference)', event_name)
    return None


def _process_permanent_address_deposit(data):
    status = _STATUS_MAP.get(str(data.get('status') or '').upper())
    address = data.get('address') or ''
    tx_hash = data.get('cryptoTransactionHash')
    settled = _decimal(data.get('settledAmountInCrypto'))
    token = str(data.get('token') or '').upper()
    if status != 'success' or not address or not tx_hash:
        return None
    record = IvorypayPermanentAddress.objects.filter(
        address__iexact=address).first()
    if record is None:
        logger.warning(
            'Permanent-address deposit to unknown address %s', address)
        return None
    if token and token != record.token:
        logger.warning('Permanent-address deposit token mismatch')
        return None
    if settled is None or settled <= 0:
        logger.warning('Permanent-address deposit without settled amount')
        return None
    # Reference derived from the on-chain tx hash: redeliveries map to
    # the same payment row and the same ledger reference.
    reference = uuid.uuid5(uuid.NAMESPACE_URL, f'ivorypay-perm:{tx_hash}')
    payment, _ = IvorypayPayment.objects.get_or_create(
        reference=reference,
        defaults={
            'account_id': record.account_id,
            'direction': 'deposit',
            'method': 'permanent_address',
            'status': 'processing',
            'environment': settings.IVORYPAY_ENVIRONMENT,
            'token': record.token,
            'network': record.network,
            'requested_amount': settled,
        })
    return reconcile_payment(payment, data)
