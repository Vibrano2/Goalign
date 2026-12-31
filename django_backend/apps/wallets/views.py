import hashlib
import uuid
from decimal import Decimal
import logging
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from django.db import IntegrityError, transaction

from apps.wallets.models import Balance, WithdrawalRequest
from apps.authentication.models import GoalignAccount, MemberProfile
from apps.authentication.member import (
    TransferLimitExceeded, apply_vip_expiry, ensure_member_profile,
    enforce_transfer_limit,
)
from apps.authentication.identity import require_own_account
from apps.authentication.permissions import IsEmailVerifiedForWrite
from apps.authentication.services import ensure_starter_balances, mock_finance_enabled
from apps.authentication.verification import step_up_error
from apps.audit.services import record_admin_action
from apps.ledger.models import LedgerTransaction
from apps.ledger.services import post_ledger_transaction, FinancialError, InsufficientFunds
from apps.payments.validation import (
    SUPPORTED_ASSETS, SUPPORTED_NETWORKS, pair_supported,
    parse_amount, validate_address,
)

logger = logging.getLogger(__name__)


def resolve_goalign_account(user_identifier):
    """Resolve an account by internal ID or legacy_uid.

    Internal/admin use only: request handlers must derive identity from
    the authenticated token via require_own_account(), never from a
    client-supplied identifier. This never auto-provisions an account.
    """
    if not user_identifier:
        return None
    if str(user_identifier).isdigit():
        return GoalignAccount.objects.filter(id=int(user_identifier)).first()
    return GoalignAccount.objects.filter(legacy_uid=str(user_identifier)).first()


class BalancesView(APIView):
    """
    GET /api/wallet/balances/<user_id>
    Returns all balances for a specific user (by internal ID or legacy_uid).
    """
    permission_classes = [IsAuthenticated]

    def get(self, request, user_id):
        account, error = require_own_account(request, user_id)
        if error:
            return error

        # Ensure starter balances exist
        balances = list(Balance.objects.filter(user_id=account.id).order_by('asset'))
        if not balances:
            ensure_starter_balances(account.id)
            balances = list(Balance.objects.filter(user_id=account.id).order_by('asset'))

        data = [
            {
                'asset': b.asset,
                'account_type': b.account_type,
                'total': str(b.total),
                'available': str(b.available),
                'locked': str(b.locked)
            }
            for b in balances
        ]
        return Response({'balances': data}, status=status.HTTP_200_OK)


class DepositAddressView(APIView):
    """
    GET /api/wallet/deposit-address[?coin=USDT&network=TRC20]

    Returns deposit channels per asset/network with mode
    (per_user_auto unique address, shared_txid shared platform
    address, or unavailable). With coin+network, also returns
    that address as ``address``. Deposits credit only after
    on-chain verification (>= 3 confirmations).
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        from apps.authentication.identity import require_own_account
        from apps.payments.manual_deposits import get_deposit_channels
        account, error = require_own_account(request)
        if error:
            return error
        channels = get_deposit_channels(account)
        coin = (request.query_params.get('coin')
                or request.query_params.get('asset') or '').strip().upper()
        network = (request.query_params.get('network') or '').strip().upper()
        payload = {
            'manual': True,
            'channels': channels,
            'message': 'Per-user channels are detected automatically; '
                       'shared channels require submitting the '
                       'transaction ID via POST '
                       '/api/wallet/deposit/manual. Credit only '
                       'after on-chain verification '
                       '(3 confirmations).',
        }
        if coin or network:
            match = next(
                (c for c in channels
                 if (not coin or c['asset'].upper() == coin)
                 and (not network or c['network'].upper() == network)),
                None)
            if match is None or match.get('mode') == 'unavailable':
                payload['error'] = (
                    'No deposit channel available for '
                    f'{coin or "any asset"} on {network or "any network"}.')
                return Response(payload, status=status.HTTP_404_NOT_FOUND)
            payload.update({
                'address': match['address'],
                'asset': match['asset'],
                'network': match['network'],
                'channel': match,
            })
        elif not any(c.get('mode') != 'unavailable' for c in channels):
            payload['error'] = 'No manual deposit channels are configured yet.'
            return Response(payload, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        return Response(payload, status=status.HTTP_200_OK)


class DepositView(APIView):
    """
    POST /api/wallet/deposit
    Processes a deposit via the double-entry Ledger system.
    """
    permission_classes = [IsAuthenticated, IsEmailVerifiedForWrite]

    def post(self, request):
        if not mock_finance_enabled():
            return Response(
                {'error': 'Mock deposits are disabled.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        account, error = require_own_account(
            request, request.data.get('user_id') or request.data.get('userId')
        )
        if error:
            return error
        asset = request.data.get('asset')
        amount_val = request.data.get('amount')
        txid = request.data.get('txid') or f"tx_{uuid.uuid4().hex[:12]}"
        account_type = request.data.get('account_type', 'spot')

        if not asset or not amount_val:
            return Response({'error': 'Missing required deposit parameters'}, status=status.HTTP_400_BAD_REQUEST)

        try:
            amount = Decimal(str(amount_val))
            if amount <= 0:
                raise ValueError()
        except Exception:
            return Response({'error': 'Deposit amount must be a positive number'}, status=status.HTTP_400_BAD_REQUEST)

        reference_id = f"deposit_{txid}"

        try:
            post_ledger_transaction(
                reference_id=reference_id,
                transaction_type='MOCK_DEPOSIT',
                description=f'Deposit of {amount} {asset.upper()}',
                entries=[
                    {'user': account, 'account_type': account_type, 'asset': asset, 'direction': 'credit', 'amount': amount},
                    {'user': None, 'account_type': 'system_deposits', 'asset': asset, 'direction': 'debit', 'amount': amount}
                ]
            )
            return Response({'message': 'Deposit successful', 'txid': txid}, status=status.HTTP_200_OK)
        except Exception as e:
            logger.error(f"Deposit ledger error: {e}")
            return Response({'error': str(e)}, status=status.HTTP_400_BAD_REQUEST)


class WithdrawView(APIView):
    """
    POST /api/wallet/withdraw
    Creates a withdrawal request and reserves funds via Ledger.
    """
    permission_classes = [IsAuthenticated, IsEmailVerifiedForWrite]

    def post(self, request):
        # Creating a withdrawal request only locks the caller's own
        # funds pending admin/provider payout; it is not mock finance
        # and must work in production.
        account, error = require_own_account(
            request, request.data.get('user_id') or request.data.get('userId')
        )
        if error:
            return error
        # Step-up gate (audit H1): verified email for everyone, plus a
        # valid TOTP code (totp_code) when 2FA is enabled.
        gate_error = step_up_error(request, account,
                                   require_email_verified=True)
        if gate_error:
            return gate_error
        asset = request.data.get('asset')
        amount_val = request.data.get('amount')
        address = request.data.get('address')
        network = request.data.get('network')
        payout_method = str(
            request.data.get('payout_method')
            or request.data.get('payoutMethod') or 'crypto').lower()
        fiat_currency = request.data.get('fiat_currency') or request.data.get('fiatCurrency')
        account_number = request.data.get('account_number') or request.data.get('accountNumber')
        bank_code = request.data.get('bank_code') or request.data.get('bankCode')
        account_name = request.data.get('account_name') or request.data.get('accountName')
        idempotency_key = request.data.get('idempotencyKey') or str(uuid.uuid4())

        if payout_method not in ('crypto', 'bank_transfer', 'mobile_money'):
            return Response({'error': 'Invalid payout method'}, status=status.HTTP_400_BAD_REQUEST)
        if payout_method in ('bank_transfer', 'mobile_money'):
            # No fiat/mobile-money payout rail exists; accepting
            # these would strand user funds with
            # no recorded fiat amount or rate (audit H7). Fail closed.
            return Response(
                {'error': 'Fiat and mobile-money withdrawals are not '
                          'available. Withdraw to a crypto address instead.',
                 'code': 'payout_method_disabled'},
                status=status.HTTP_503_SERVICE_UNAVAILABLE)
        if not asset or not amount_val:
            return Response({'error': 'Missing required withdrawal parameters'}, status=status.HTTP_400_BAD_REQUEST)
        asset = str(asset).strip().upper()
        network = str(network or '').strip().upper()
        address = str(address or '').strip()
        if asset not in SUPPORTED_ASSETS:
            return Response({'error': f'Unsupported asset: {asset}'}, status=status.HTTP_400_BAD_REQUEST)
        if not network or network not in SUPPORTED_NETWORKS:
            return Response({'error': f'Unsupported network: {network}'}, status=status.HTTP_400_BAD_REQUEST)
        if not pair_supported(asset, network):
            return Response({'error': f'{asset} withdrawals are not supported on {network}.'}, status=status.HTTP_400_BAD_REQUEST)
        address_error = validate_address(network, address)
        if address_error:
            return Response({'error': address_error}, status=status.HTTP_400_BAD_REQUEST)

        try:
            amount = parse_amount(amount_val, asset)
        except ValueError as exc:
            return Response({'error': str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        # Check existing withdrawal with this idempotency key; the
        # same key with a different payload is a client bug, not a
        # replay, and must not silently return the first request.
        existing = WithdrawalRequest.objects.filter(user_id=account.id, idempotency_key=idempotency_key).first()
        if existing:
            if (existing.asset != asset or existing.amount != amount
                    or (existing.address or '') != address
                    or (existing.network or '') != network):
                return Response(
                    {'error': 'Idempotency key already used with a '
                              'different withdrawal.'},
                    status=status.HTTP_409_CONFLICT)
            return Response({
                'message': 'Withdrawal request already submitted (idempotent).',
                'withdrawalId': str(existing.withdrawal_uuid),
                'status': existing.status,
                'alreadyProcessed': True
            }, status=status.HTTP_200_OK)

        withdrawal_uuid = uuid.uuid4()
        ledger_ref = f"WD_{withdrawal_uuid}"

        try:
            with transaction.atomic():
                # 1. Create persistent WithdrawalRequest record
                req_obj = WithdrawalRequest.objects.create(
                    withdrawal_uuid=withdrawal_uuid,
                    user_id=account.id,
                    asset=asset,
                    amount=amount,
                    address=address,
                    network=network,
                    payout_method=payout_method,
                    fiat_currency=(fiat_currency or '').upper() or None,
                    account_number=account_number or None,
                    bank_code=bank_code or None,
                    account_name=account_name or None,
                    status='pending',
                    idempotency_key=idempotency_key
                )

                # 2. Deduct available balance and record in double-entry ledger
                post_ledger_transaction(
                    reference_id=ledger_ref,
                    transaction_type='WITHDRAWAL_REQUEST',
                    description=f'Withdrawal request via {payout_method} to {address or account_number}',
                    entries=[
                        {'user': account, 'account_type': 'spot', 'asset': asset, 'direction': 'debit', 'amount': amount},
                        {'user': None, 'account_type': 'system_withdrawals', 'asset': asset, 'direction': 'credit', 'amount': amount}
                    ]
                )

            return Response({
                'message': 'Withdrawal request submitted and is pending approval.',
                'withdrawalId': str(withdrawal_uuid),
                'status': 'pending',
                'deducted': str(amount)
            }, status=status.HTTP_200_OK)

        except InsufficientFunds:
            return Response({'error': f'Insufficient {asset} balance.'}, status=status.HTTP_400_BAD_REQUEST)
        except Exception as e:
            logger.error(f"Withdrawal error: {e}")
            return Response({'error': str(e)}, status=status.HTTP_400_BAD_REQUEST)


class WithdrawalsHistoryView(APIView):
    """
    GET /api/wallet/withdrawals
    Fetch withdrawal requests for the user.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        account, error = require_own_account(request, request.query_params.get('userId'))
        if error:
            return error

        withdrawals = WithdrawalRequest.objects.filter(user_id=account.id).order_by('-created_at')
        data = [
            {
                'withdrawal_uuid': str(w.withdrawal_uuid),
                'asset': w.asset,
                'amount': str(w.amount),
                'address': w.address,
                'network': w.network,
                'payout_method': w.payout_method,
                'fiat_currency': w.fiat_currency,
                'account_number': w.account_number,
                'bank_code': w.bank_code,
                'account_name': w.account_name,
                'status': w.status,
                'provider_txid': w.provider_txid,
                'created_at': w.created_at.isoformat() if w.created_at else None,
                'updated_at': w.updated_at.isoformat() if w.updated_at else None
            }
            for w in withdrawals
        ]
        return Response({'withdrawals': data}, status=status.HTTP_200_OK)


class LinkWeb3View(APIView):
    """
    POST /api/wallet/link-web3
    Links web3 eth and sol addresses.
    """
    permission_classes = [IsAuthenticated, IsEmailVerifiedForWrite]

    def post(self, request):
        account, error = require_own_account(
            request, request.data.get('userId') or request.data.get('user_id')
        )
        if error:
            return error
        eth_address = request.data.get('ethAddress')
        sol_address = request.data.get('solAddress')

        if eth_address:
            account.web3_eth_address = eth_address
        if sol_address:
            account.web3_sol_address = sol_address
        account.save()

        return Response({
            'message': 'Web3 wallets linked successfully',
            'user': {
                'id': account.id,
                'web3_eth_address': account.web3_eth_address,
                'web3_sol_address': account.web3_sol_address
            }
        }, status=status.HTTP_200_OK)


# Internal wallet accounts and assets a user may move between.
# Anything else (system_* ledger accounts, invented assets) is
# rejected instead of minting a balance row under a made-up name.
WALLET_TRANSFER_ACCOUNTS = ('spot', 'futures', 'earn')
WALLET_TRANSFER_ASSETS = frozenset(SUPPORTED_ASSETS)


class WalletTransferView(APIView):
    """
    POST /api/wallet/transfer
    Transfers funds internally between spot, futures, and earn
    wallets. Requires an idempotency key: a retry with the same
    key replays the original transfer instead of moving twice.
    """
    permission_classes = [IsAuthenticated, IsEmailVerifiedForWrite]

    def post(self, request):
        account, error = require_own_account(
            request,
            request.data.get('user_id')
            or request.data.get('userId')
            or request.data.get('legacy_uid'),
        )
        if error:
            return error
        asset = str(
            request.data.get('asset')
            or request.data.get('asset_symbol') or 'USDT'
        ).strip().upper()
        if asset not in WALLET_TRANSFER_ASSETS:
            return Response(
                {'error': f'Unsupported asset: {asset}'},
                status=status.HTTP_400_BAD_REQUEST)
        from_acc = str(
            request.data.get('from_account')
            or request.data.get('source_account') or 'spot'
        ).strip().lower()
        to_acc = str(
            request.data.get('to_account')
            or request.data.get('target_account') or 'futures'
        ).strip().lower()
        if (from_acc not in WALLET_TRANSFER_ACCOUNTS
                or to_acc not in WALLET_TRANSFER_ACCOUNTS):
            return Response(
                {'error': 'Accounts must be one of: '
                          + ', '.join(WALLET_TRANSFER_ACCOUNTS) + '.'},
                status=status.HTTP_400_BAD_REQUEST)
        if from_acc == to_acc:
            return Response(
                {'error': 'From and to accounts must be different.'},
                status=status.HTTP_400_BAD_REQUEST)
        idempotency_key = str(
            request.data.get('idempotency_key')
            or request.data.get('idempotencyKey') or '').strip()
        if not idempotency_key or len(idempotency_key) > 255:
            return Response(
                {'error': 'Missing idempotency key. Reload and '
                          'try again.'},
                status=status.HTTP_400_BAD_REQUEST)
        try:
            # parse_amount: finite, positive, at most 8dp (the
            # ledger precision). No per-asset min/max here: moving
            # a small remainder between own wallets is legitimate.
            amount = parse_amount(request.data.get('amount'))
        except ValueError as exc:
            return Response(
                {'error': str(exc)},
                status=status.HTTP_400_BAD_REQUEST)

        key_hash = hashlib.sha256(
            idempotency_key.encode()).hexdigest()[:32]
        reference_id = f'XFER_{account.id}_{key_hash}'

        def replay_or_conflict():
            existing = LedgerTransaction.objects.filter(
                reference_id=reference_id).first()
            if existing is None:
                return None
            entries = {
                entry.direction: entry
                for entry in existing.ledgerentry_set.all()}
            debit = entries.get('debit')
            credit = entries.get('credit')
            if (debit is not None and credit is not None
                    and debit.user_id == account.id
                    and credit.user_id == account.id
                    and debit.asset == asset
                    and debit.amount == amount
                    and debit.account_type == from_acc
                    and credit.account_type == to_acc):
                return Response({
                    'message': (
                        f'Successfully transferred {amount} {asset} '
                        f'from {from_acc} to {to_acc}'),
                    'reference_id': reference_id,
                    'idempotent_replay': True,
                }, status=status.HTTP_200_OK)
            return Response(
                {'error': 'Idempotency key was already used with '
                          'a different transfer.'},
                status=status.HTTP_409_CONFLICT)

        replay = replay_or_conflict()
        if replay is not None:
            return replay
        # Expired paid VIP falls to VIP0 limits before checking.
        account = apply_vip_expiry(account)
        ensure_member_profile(account)
        try:
            with transaction.atomic():
                # Serialize this account's transfers: the profile row
                # lock makes limit usage re-reads race-safe, and the
                # ledger post below commits in the same transaction.
                MemberProfile.objects.select_for_update().get(
                    account=account)
                enforce_transfer_limit(account, asset, amount)
                post_ledger_transaction(
                    reference_id=reference_id,
                    transaction_type='INTERNAL_ACCOUNT_TRANSFER',
                    description=(
                        f'Transfer {amount} {asset} from {from_acc} '
                        f'to {to_acc}'),
                    entries=[
                        {'user': account, 'account_type': from_acc, 'asset': asset, 'direction': 'debit', 'amount': amount},
                        {'user': account, 'account_type': to_acc, 'asset': asset, 'direction': 'credit', 'amount': amount}
                    ]
                )
                record_admin_action(
                    request, 'WALLET_TRANSFER', 'GoalignAccount',
                    str(account.id), target_account=account,
                    metadata={
                        'source': 'wallet_api',
                        'asset': asset,
                        'amount': str(amount),
                        'from_account': from_acc,
                        'to_account': to_acc,
                        'reference_id': reference_id,
                    },
                )
        except TransferLimitExceeded as exc:
            state = exc.state
            return Response(
                {'error': (
                    'Transfer limit reached. You can still transfer '
                    f"{state['daily_remaining']} USDT today and "
                    f"{state['monthly_remaining']} USDT this month "
                    '(UTC). Upgrade VIP for higher limits.'),
                 'code': 'transfer_limit_exceeded',
                 'daily_remaining': str(state['daily_remaining']),
                 'monthly_remaining': str(state['monthly_remaining']),
                 'daily_limit': str(state['daily_limit']),
                 'monthly_limit': str(state['monthly_limit'])},
                status=status.HTTP_400_BAD_REQUEST)
        except InsufficientFunds:
            return Response(
                {'error': f'Insufficient {asset} available in '
                          f'{from_acc} wallet'},
                status=status.HTTP_400_BAD_REQUEST)
        except IntegrityError:
            replay = replay_or_conflict()
            if replay is not None:
                return replay
            raise
        return Response({
            'message': (
                f'Successfully transferred {amount} {asset} from '
                f'{from_acc} to {to_acc}'),
            'reference_id': reference_id,
        }, status=status.HTTP_200_OK)
