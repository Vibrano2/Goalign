"""Deposit submission + on-chain verification + crediting service.

Security model: a deposit credits ONLY when server-side verification
(``apps.payments.verification``) proves the transaction exists, pays
the address assigned to that user, and has >= 3 confirmations. The
credited amount is the on-chain output amount, never the typed
amount. Admins cannot credit by typing an amount; they can reject a
deposit or trigger re-verification.

Fail-closed everywhere: no address route, no verifier for the
pair, API down, wrong recipient, block-hash-as-txid, or < 3
confirmations all mean no credit.
"""
import os
from datetime import timedelta
from decimal import ROUND_DOWN, Decimal

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.audit.services import record_admin_action
from apps.authentication.models import GoalignAccount
from apps.ledger.services import post_ledger_transaction

from .addresses import (
    deposit_pair_available, get_or_assign_address,
    shared_address_config)
from .models import (
    DepositAddressConfig, ManualDeposit, UserDepositAddress)
from .validation import (
    ASSET_NETWORKS,
    SUPPORTED_ASSETS,
    SUPPORTED_NETWORKS,
    explorer_url,
    normalize_tx_reference,
    pair_supported,
    parse_amount,
    validate_txid,
)
from .verification import (
    REQUIRED_CONFIRMATIONS, auto_detect_supported, scan_address_txs,
    verify_deposit_tx)

__all__ = [
    'ASSET_NETWORKS', 'SUPPORTED_ASSETS', 'SUPPORTED_NETWORKS',
    'ASSET_OPTIONS', 'MANUAL_DEPOSIT_CHANNELS',
    'get_deposit_channels', 'get_all_deposit_channels',
    'serialize_manual_deposit', 'create_manual_deposit',
    'approve_manual_deposit', 'reject_manual_deposit',
    'verify_and_maybe_credit', 'credit_verified_deposit',
    'scan_deposit_addresses',
]

ASSET_OPTIONS = [
    ('BTC', 'Bitcoin (BTC)'),
    ('ETH', 'Ethereum (ETH)'),
    ('SOL', 'Solana (SOL)'),
    ('XRP', 'XRP (XRP)'),
    ('USDC', 'USD Coin (USDC)'),
    ('USDT', 'Tether (USDT)'),
    ('PYUSD', 'PayPal USD (PYUSD)'),
    ('DOGE', 'Dogecoin (DOGE)'),
    ('LINK', 'Chainlink (LINK)'),
    ('ADA', 'Cardano (ADA)'),
    ('LTC', 'Litecoin (LTC)'),
    ('SHIB', 'Shiba Inu (SHIB)'),
]

MAX_PENDING_PER_ACCOUNT = 5
MAX_SUBMISSIONS_PER_HOUR = 10
MAX_PROOF_NOTE_LENGTH = 1000
MAX_ADMIN_NOTE_LENGTH = 1000
_EIGHT_DP = Decimal('0.00000001')


def _grace_hours():
    try:
        return max(1, int(os.environ.get(
            'DEPOSIT_VERIFY_GRACE_HOURS', '72')))
    except ValueError:
        return 72


# No-txid approval is maker-checker only. Single-admin approval
# (the old temporary model) no longer exists in code: there is no
# flag that restores it. DEPOSIT_NO_TXID_MODE=disabled turns the
# no-txid path off entirely; any other value keeps maker-checker.
NO_TXID_CAPS = {
    'BTC': Decimal('1'), 'ETH': Decimal('50'),
    'USDT': Decimal('100000'), 'USDC': Decimal('100000'),
    'PYUSD': Decimal('100000'), 'SOL': Decimal('5000'),
    'BNB': Decimal('500'), 'XRP': Decimal('100000'),
    'DOGE': Decimal('1000000'), 'LTC': Decimal('5000'),
    'ADA': Decimal('500000'), 'TRX': Decimal('1000000'),
    'LINK': Decimal('50000'), 'SHIB': Decimal('1000000000'),
}


def no_txid_mode():
    return os.environ.get(
        'DEPOSIT_NO_TXID_MODE', 'maker_checker').strip().lower()


def no_txid_cap(asset):
    raw = os.environ.get(f'DEPOSIT_NO_TXID_CAP_{asset}')
    if raw:
        try:
            cap = Decimal(raw)
            if cap > 0:
                return cap
        except Exception:
            pass
    return NO_TXID_CAPS.get(asset, Decimal('0'))


def resolve_deposit_channel(account, asset, network):
    """Channel for one pair: per-user, shared, or unavailable.

    Per-user (xpub/pool) always wins. Shared is the legacy
    platform address with verified paste-txid. Neither means
    Coming soon. Returns a dict with mode/address/auto_detect.
    """
    asset = str(asset).upper()
    network = str(network).upper()
    base = {
        'id': f'{asset}-{network}', 'asset': asset, 'network': network,
        'label': f'{asset} ({network})', 'address': None,
        'destination_tag': None, 'auto_detect': False,
        'is_active': False, 'per_user_address': False,
        'required_confirmations': REQUIRED_CONFIRMATIONS,
    }
    if account is not None and deposit_pair_available(asset, network):
        row = get_or_assign_address(account, asset, network)
        if row is not None:
            auto = auto_detect_supported(asset, network)
            return {**base, 'mode': 'per_user_auto',
                    'address': row.address,
                    'destination_tag': row.destination_tag,
                    'auto_detect': auto, 'is_active': True,
                    'per_user_address': True,
                    'note': ('Your unique deposit address. Send only '
                             f'{asset} on {network} to it; it is '
                             'detected automatically.' if auto else
                             'Your unique deposit address. Send only '
                             f'{asset} on {network} to it, then paste '
                             'the transaction ID below.')}
    shared = shared_address_config(asset, network)
    if shared is not None:
        return {**base, 'mode': 'shared_txid',
                'address': shared.address, 'is_active': True,
                'note': (f'Send only {asset} on {network} to this '
                         'address, then tell us the amount and a '
                         'reference. Admin validates your deposit '
                         'before it appears in your balance.')}
    return {**base, 'mode': 'unavailable',
            'note': f'{asset} ({network}) deposits are not '
                    'available yet.'}


def get_deposit_channels(account=None):
    """Deposit channels for every supported pair, with mode.

    mode is 'per_user_auto' (unique address), 'shared_txid'
    (shared platform address, txid required), or 'unavailable'
    (Coming soon). Without an account no per-user address is
    assigned, so per-user pairs report unavailable unless a
    shared address exists.
    """
    channels = []
    for asset, networks in sorted(ASSET_NETWORKS.items()):
        for network in sorted(networks):
            channels.append(
                resolve_deposit_channel(account, asset, network))
    return channels


def get_all_deposit_channels():
    """Shared-address configs (admin view)."""
    rows = DepositAddressConfig.objects.all().order_by('asset', 'network')
    return [{
        'id': row.id, 'asset': row.asset, 'network': row.network,
        'label': row.label or f'{row.asset} ({row.network})',
        'address': row.address, 'note': row.note,
        'is_active': row.is_active,
    } for row in rows]


MANUAL_DEPOSIT_CHANNELS = []


def serialize_manual_deposit(dep):
    return {
        'id': str(dep.id),
        'account_id': dep.account_id,
        'user_email': getattr(dep.account, 'email', '') if dep.account_id else '',
        'user_name': getattr(dep.account, 'display_name', '') if dep.account_id else '',
        'asset': dep.asset,
        'network': dep.network,
        'amount': str(dep.amount),
        'verified_amount': (
            str(dep.verified_amount) if dep.verified_amount is not None else None),
        'onchain_amount': (
            str(dep.onchain_amount) if dep.onchain_amount is not None else None),
        'output_index': dep.output_index,
        'confirmations': dep.confirmations,
        'required_confirmations': REQUIRED_CONFIRMATIONS,
        'verification_status': dep.verification_status,
        'verification_reason': dep.verification_reason,
        'tx_reference': dep.tx_reference,
        'channel': dep.channel,
        'destination_address': dep.destination_address,
        'destination_tag': dep.destination_tag,
        'explorer_url': (explorer_url(dep.network, dep.tx_reference)
                         if dep.tx_reference and not validate_txid(
                             dep.network, dep.tx_reference) else None),
        'proof_note': dep.proof_note,
        'status': dep.status,
        'admin_note': dep.admin_note,
        'reviewed_by': dep.reviewed_by,
        'reviewed_at': dep.reviewed_at.isoformat() if dep.reviewed_at else None,
        'credited': dep.credited,
        'no_txid_first_approver_email': (
            dep.no_txid_first_approver_email or None),
        'no_txid_first_amount': (
            str(dep.no_txid_first_amount)
            if dep.no_txid_first_amount is not None else None),
        'no_txid_first_at': (
            dep.no_txid_first_at.isoformat()
            if dep.no_txid_first_at else None),
        'created_at': dep.created_at.isoformat() if dep.created_at else None,
    }


def create_manual_deposit(account, data):
    asset = str(data.get('asset') or 'USDT').strip().upper()
    network = str(data.get('network') or 'TRC20').strip().upper()
    # Pasted txids often carry spaces/newlines; strip them all.
    tx_reference = ''.join(str(data.get('tx_reference') or '').split())
    proof_note = str(data.get('proof_note') or '').strip()

    if asset not in SUPPORTED_ASSETS:
        return None, f'Unsupported asset: {asset}', 400
    if network not in SUPPORTED_NETWORKS:
        return None, f'Unsupported network: {network}', 400
    if not pair_supported(asset, network):
        return None, f'{asset} deposits are not supported on {network}.', 400
    if len(tx_reference) > 255:
        return None, 'Transaction reference is too long.', 400
    if len(proof_note) > MAX_PROOF_NOTE_LENGTH:
        return None, (
            f'Proof note must be at most {MAX_PROOF_NOTE_LENGTH} characters.'), 400
    # Amount is never credited (the on-chain amount is). It is
    # required only for shared-mode admin-review submissions, where
    # it is the user's claimed amount for the admin to check.
    if data.get('amount') in (None, ''):
        amount = Decimal('0')
    else:
        try:
            amount = parse_amount(data.get('amount'), asset)
        except ValueError as exc:
            return None, str(exc), 400

    # Per-user address wins; else shared platform address. Neither
    # configured -> fail closed (Coming soon).
    address_row = None
    if deposit_pair_available(asset, network):
        address_row = get_or_assign_address(account, asset, network)
    if address_row is not None:
        channel = 'per_user'
        destination_address = address_row.address
        destination_tag = address_row.destination_tag
    else:
        shared = shared_address_config(asset, network)
        if shared is None:
            return None, (
                f'{asset} ({network}) deposits are not available '
                'yet.'), 400
        channel = 'shared'
        destination_address = shared.address
        destination_tag = None

    # Shared mode: txid is optional and any format is accepted as a
    # user-supplied note. A well-formed txid takes the existing
    # auto-verify path; anything else goes to admin review and is
    # never credited until an admin verifies a real paying txid.
    txid_well_formed = bool(tx_reference) and not validate_txid(
        network, tx_reference)
    admin_review = channel == 'shared' and not txid_well_formed
    if channel == 'per_user':
        if not tx_reference:
            return None, (
                'Transaction hash or payment reference is required.'), 400
        txid_error = validate_txid(network, tx_reference)
        if txid_error:
            return None, txid_error, 400
    if admin_review and amount <= 0:
        return None, (
            'Enter the amount you sent so admin can validate '
            'your deposit.'), 400

    pending = ManualDeposit.objects.filter(
        account=account, status='pending').count()
    if pending >= MAX_PENDING_PER_ACCOUNT:
        return None, (
            'You already have the maximum number of pending deposits. '
            'Wait for confirmation before submitting another.'), 429
    recent = ManualDeposit.objects.filter(
        account=account,
        created_at__gte=timezone.now() - timedelta(hours=1)).count()
    if recent >= MAX_SUBMISSIONS_PER_HOUR:
        return None, 'Too many deposit submissions. Try again later.', 429

    normalized = (normalize_tx_reference(tx_reference)
                  if txid_well_formed else None)
    if normalized:
        # Exact resubmission by the same user of a live/credited claim.
        if ManualDeposit.objects.filter(
                account=account, network=network,
                tx_reference_normalized=normalized,
                status__in=('pending', 'approved')).exists():
            return None, (
                'This transaction has already been submitted.'), 409
    if admin_review and ManualDeposit.objects.filter(
            account=account, asset=asset, network=network,
            amount=amount, proof_note=proof_note, status='pending',
            verification_status='admin_review').exists():
        return None, (
            'An identical deposit is already pending admin '
            'review.'), 409
    dep = ManualDeposit.objects.create(
        account=account,
        asset=asset,
        network=network,
        amount=amount,
        tx_reference=tx_reference,
        tx_reference_normalized=normalized,
        channel=channel,
        destination_address=destination_address,
        destination_tag=destination_tag,
        proof_note=proof_note,
        status='pending',
        verification_status=(
            'admin_review' if admin_review else 'unverified'),
        verification_reason=(
            'Pending admin review: admin validates this deposit '
            'before it appears in your balance.'
            if admin_review else ''),
    )
    if admin_review:
        return dep, None, 201
    # Immediate verification attempt; the poller keeps retrying
    # transient/unconfirmed deposits. Never credits unverified.
    verify_and_maybe_credit(dep.id)
    dep.refresh_from_db()
    if channel == 'shared' and not dep.credited \
            and dep.verification_status in ('failed', 'unverified') \
            and 'already been claimed' not in \
            (dep.verification_reason or ''):
        # Well-formed but not (yet) verifiable as paying the shared
        # address: hand to admin review instead of dead-ending the
        # user. Admin must still verify a real paying txid.
        ManualDeposit.objects.filter(
            id=dep.id, status='pending', credited=False).update(
            verification_status='admin_review',
            verification_reason=(
                'Pending admin review. '
                + (dep.verification_reason or '')),
            updated_at=timezone.now())
        dep.refresh_from_db()
    return dep, None, 201


def _claim_conflict(dep, output_indexes):
    """Another deposit already claims one of these outputs."""
    # Rejected deposits do not burn the output: their claim is
    # cleared on reject, and legacy rejected rows that still carry
    # an output index are excluded here and in the unique
    # constraint, so the real payer can still claim it.
    others = ManualDeposit.objects.filter(
        network=dep.network,
        tx_reference_normalized=dep.tx_reference_normalized,
        output_index__isnull=False).exclude(
        id=dep.id).exclude(status='rejected')
    wanted = set(output_indexes or [])
    for other in others:
        claimed = set(other.output_indexes or [other.output_index])
        if wanted & claimed:
            return other
    return None


def verify_and_maybe_credit(deposit_id):
    """Verify one pending deposit; credit iff fully verified.

    Returns the deposit (refreshed) or None. Idempotent and safe to
    call concurrently: the credit path locks the row and the
    (network, tx, output) unique constraint is the final guard.
    """
    dep = ManualDeposit.objects.filter(id=deposit_id).first()
    if dep is None or dep.status != 'pending' or dep.credited:
        return dep
    if dep.verification_status == 'admin_review':
        # Waiting on an admin to supply/verify the real txid; the
        # poller must not fail or credit it.
        return dep
    result = verify_deposit_tx(
        dep.asset, dep.network, dep.tx_reference,
        dep.destination_address, destination_tag=dep.destination_tag)
    now = timezone.now()

    if result.outcome == 'failed':
        ManualDeposit.objects.filter(
            id=dep.id, status='pending', credited=False).update(
            verification_status='failed',
            verification_reason=result.reason,
            last_checked_at=now, updated_at=now)
        dep.refresh_from_db()
        return dep

    if result.outcome == 'transient':
        # Not found / API down: stay pending inside the grace
        # window, then fail so history stops implying acceptance.
        age = now - dep.created_at if dep.created_at else timedelta(0)
        if age > timedelta(hours=_grace_hours()):
            ManualDeposit.objects.filter(
                id=dep.id, status='pending', credited=False).update(
                verification_status='failed',
                verification_reason=(
                    'Transaction could not be verified on-chain '
                    f'within {_grace_hours()} hours: {result.reason}'),
                last_checked_at=now, updated_at=now)
        else:
            ManualDeposit.objects.filter(
                id=dep.id, status='pending', credited=False).update(
                verification_reason=result.reason,
                last_checked_at=now, updated_at=now)
        dep.refresh_from_db()
        return dep

    # Verified paying this user (amount may be unknown until mined
    # for token/EVM/XRP paths; then it stays pending_confirmation).
    if result.amount is None or result.output_index is None:
        ManualDeposit.objects.filter(
            id=dep.id, status='pending', credited=False).update(
            verification_status='pending_confirmation',
            verification_reason=result.reason,
            confirmations=result.confirmations,
            last_checked_at=now, updated_at=now)
        dep.refresh_from_db()
        return dep

    conflict = _claim_conflict(dep, result.output_indexes)
    if conflict is not None:
        ManualDeposit.objects.filter(
            id=dep.id, status='pending', credited=False).update(
            verification_status='failed',
            verification_reason=(
                'This transaction output has already been claimed.'),
            last_checked_at=now, updated_at=now)
        dep.refresh_from_db()
        return dep

    try:
        with transaction.atomic():
            locked = (ManualDeposit.objects.select_for_update()
                      .get(id=dep.id))
            if locked.status != 'pending' or locked.credited:
                return locked
            locked.onchain_amount = result.amount
            locked.output_index = result.output_index
            locked.output_indexes = result.output_indexes
            locked.confirmations = result.confirmations
            locked.last_checked_at = now
            locked.verification_reason = result.reason
            if result.ready_to_credit:
                locked.verification_status = 'verified'
                locked.verified_at = now
            else:
                locked.verification_status = 'pending_confirmation'
            locked.save(update_fields=[
                'onchain_amount', 'output_index', 'output_indexes',
                'confirmations', 'last_checked_at',
                'verification_reason', 'verification_status',
                'verified_at', 'updated_at'])
            if result.ready_to_credit:
                _credit_locked(locked)
    except IntegrityError:
        # Lost the (network, tx, output) race: another claim won.
        ManualDeposit.objects.filter(
            id=dep.id, status='pending', credited=False).update(
            verification_status='failed',
            verification_reason=(
                'This transaction output has already been claimed.'),
            last_checked_at=now, updated_at=now)
    dep.refresh_from_db()
    return dep


def _credit_locked(dep):
    """Credit a locked, verified deposit. Caller holds the row lock
    inside a transaction. Credits the on-chain amount floored to
    ledger precision (8dp), never the typed amount."""
    credit_amount = dep.onchain_amount.quantize(
        _EIGHT_DP, rounding=ROUND_DOWN)
    if credit_amount <= 0:
        dep.verification_status = 'failed'
        dep.verification_reason = (
            'On-chain amount is below the minimum creditable unit.')
        dep.save(update_fields=[
            'verification_status', 'verification_reason', 'updated_at'])
        return False
    account = GoalignAccount.objects.get(id=dep.account_id)
    post_ledger_transaction(
        reference_id=f'MANUAL_DEP_{dep.id}',
        transaction_type='MANUAL_DEPOSIT',
        description=(
            f'Verified {dep.asset} ({dep.network}) deposit '
            f'tx={dep.tx_reference} output={dep.output_index}'),
        entries=[
            {'user': account, 'account_type': 'spot',
             'asset': dep.asset, 'direction': 'credit',
             'amount': credit_amount},
            {'user': None, 'account_type': 'system_manual_deposits',
             'asset': dep.asset, 'direction': 'debit',
             'amount': credit_amount},
        ],
    )
    dep.status = 'approved'
    dep.credited = True
    dep.verified_amount = credit_amount
    dep.reviewed_by = 'onchain-verifier'
    dep.reviewed_at = timezone.now()
    dep.save(update_fields=[
        'status', 'credited', 'verified_amount', 'reviewed_by',
        'reviewed_at', 'updated_at'])
    return True


def credit_verified_deposit(deposit_id):
    """Credit iff already verified with enough confirmations."""
    with transaction.atomic():
        dep = (ManualDeposit.objects.select_for_update()
               .filter(id=deposit_id).first())
        if dep is None or dep.status != 'pending' or dep.credited:
            return dep
        if dep.verification_status != 'verified' \
                or dep.confirmations < REQUIRED_CONFIRMATIONS \
                or dep.onchain_amount is None:
            return dep
        _credit_locked(dep)
        return dep


def approve_manual_deposit(deposit_id, admin_account, note='',
                           request=None, verified_amount=None,
                           tx_reference=None):
    """Admin validation of a deposit.

    No-txid approval is maker-checker: a first admin records the
    actual received amount and a reason (nothing credits), then a
    second, distinct admin approving the same amount credits it,
    audit-logged with both identities. Single-admin approval no
    longer exists; DEPOSIT_NO_TXID_MODE=disabled removes the path
    entirely and per-asset caps bound the amount. A
    deposit whose verification FAILED (proven not to pay the
    destination, already claimed, ...) can never take the no-txid
    path: the admin must supply a txid that verifies on-chain.
    If a txid IS supplied, the on-chain path is unchanged: it
    must pay the destination address and credits the on-chain
    amount at >= 3 confirmations. Self-approval stays blocked
    and an already-approved deposit can never credit twice.
    With no txid and no admin-review status this remains the
    old re-verify action.
    """
    dep = ManualDeposit.objects.filter(id=deposit_id).first()
    if not dep:
        return None, 'Deposit not found.', 404
    if dep.status != 'pending' or dep.credited:
        return None, f'Deposit is already {dep.status}.', 409
    if admin_account is not None and \
            getattr(admin_account, 'id', None) == dep.account_id:
        return None, 'You cannot approve your own deposit.', 403

    admin_txid = ''.join(str(tx_reference or '').split())
    admin_amount = None
    if verified_amount is not None and str(verified_amount).strip() != '':
        try:
            admin_amount = parse_amount(verified_amount, dep.asset)
        except ValueError as exc:
            return None, str(exc), 400
        if admin_amount <= 0:
            return None, 'Actual received amount must be greater than zero.', 400

    if dep.verification_status == 'failed' and not admin_txid:
        return None, (
            'This deposit failed on-chain verification, so it '
            'cannot be approved without a transaction ID. Supply '
            'the real transaction ID so it can be verified, or '
            'reject the deposit.'), 409
    if dep.verification_status in (
            'admin_review', 'awaiting_second_approval') \
            and not admin_txid:
        # Maker-checker: first admin records amount + reason and
        # nothing credits; a second, distinct admin approving the
        # same amount credits. Single-admin no-txid approval (the
        # old temporary model) is gone and cannot be re-enabled.
        if no_txid_mode() == 'disabled':
            return None, (
                'No-transaction-ID approval is disabled. Supply '
                'the real transaction ID so the deposit can be '
                'verified on-chain, or reject it.'), 409
        if admin_account is None or \
                getattr(admin_account, 'id', None) is None:
            return None, (
                'Your admin account could not be resolved, so '
                'this approval is blocked.'), 403
        if admin_amount is None:
            return None, (
                'Enter the actual amount received in the wallet.'), 400
        credit_amount = admin_amount.quantize(
            _EIGHT_DP, rounding=ROUND_DOWN)
        if credit_amount <= 0:
            return None, (
                'Actual received amount must be greater than zero.'), 400
        reason = str(note or '').strip()
        if len(reason) < 3:
            return None, (
                'Enter a reason for approving without a '
                'transaction ID. Both approving admins must '
                'record one.'), 400
        cap = no_txid_cap(dep.asset)
        if cap <= 0 or credit_amount > cap:
            return None, (
                f'No-transaction-ID approval is capped at {cap} '
                f'{dep.asset}. Supply the transaction ID for '
                f'on-chain verification instead.'), 409
        with transaction.atomic():
            locked = (ManualDeposit.objects.select_for_update()
                      .get(id=dep.id))
            if locked.status != 'pending' or locked.credited:
                return None, f'Deposit is already {locked.status}.', 409
            if getattr(admin_account, 'id', None) == locked.account_id:
                return None, 'You cannot approve your own deposit.', 403
            account = GoalignAccount.objects.get(id=locked.account_id)
            if locked.no_txid_first_approver_id is None:
                # First approval (maker): record only, no credit.
                locked.verification_status = 'awaiting_second_approval'
                locked.verification_reason = (
                    'First no-transaction-ID approval recorded. '
                    'Awaiting a second, different admin.')
                locked.no_txid_first_approver_id = admin_account.id
                locked.no_txid_first_approver_email = (
                    getattr(admin_account, 'email', '') or '')
                locked.no_txid_first_amount = credit_amount
                locked.no_txid_first_reason = reason[
                    :MAX_ADMIN_NOTE_LENGTH]
                locked.no_txid_first_at = timezone.now()
                locked.save(update_fields=[
                    'verification_status', 'verification_reason',
                    'no_txid_first_approver_id',
                    'no_txid_first_approver_email',
                    'no_txid_first_amount', 'no_txid_first_reason',
                    'no_txid_first_at', 'updated_at'])
                if request is not None:
                    record_admin_action(
                        request=request,
                        action='MANUAL_DEPOSIT_NO_TXID_FIRST_APPROVAL',
                        target_type='manual_deposit',
                        target_identifier=str(locked.id),
                        target_account=account,
                        metadata={
                            'admin_id': admin_account.id,
                            'asset': locked.asset,
                            'network': locked.network,
                            'claimed_amount': str(locked.amount),
                            'approved_amount': str(credit_amount),
                            'reason': locked.no_txid_first_reason,
                            'no_txid': True,
                            'credited': False,
                        })
                return locked, None, 202
            # Second approval (checker): must be a different admin
            # approving exactly the recorded amount.
            if locked.no_txid_first_approver_id == admin_account.id:
                return None, (
                    'A second, different admin must approve this '
                    'deposit. The first approver cannot also be '
                    'the second. If only one admin exists, supply '
                    'the transaction ID for on-chain verification '
                    'instead.'), 409
            if locked.no_txid_first_amount != credit_amount:
                return None, (
                    'Second approval amount must match the first '
                    f'approval amount '
                    f'({locked.no_txid_first_amount} {locked.asset}). '
                    'Reject and restart if the amount was wrong.'), 409
            post_ledger_transaction(
                reference_id=f'MANUAL_DEP_{locked.id}',
                transaction_type='MANUAL_DEPOSIT',
                description=(
                    f'Maker-checker approved {locked.asset} '
                    f'({locked.network}) deposit (no txid)'),
                entries=[
                    {'user': account, 'account_type': 'spot',
                     'asset': locked.asset, 'direction': 'credit',
                     'amount': credit_amount},
                    {'user': None,
                     'account_type': 'system_manual_deposits',
                     'asset': locked.asset, 'direction': 'debit',
                     'amount': credit_amount},
                ],
            )
            locked.status = 'approved'
            locked.credited = True
            locked.verified_amount = credit_amount
            locked.verification_status = 'admin_approved'
            locked.verification_reason = (
                'Approved without transaction ID by two '
                'different admins (maker-checker).')
            locked.admin_note = reason[:MAX_ADMIN_NOTE_LENGTH]
            locked.reviewed_by = (
                getattr(admin_account, 'email', '')
                or str(admin_account.id))
            locked.reviewed_at = timezone.now()
            locked.save(update_fields=[
                'status', 'credited', 'verified_amount',
                'verification_status', 'verification_reason',
                'admin_note', 'reviewed_by', 'reviewed_at',
                'updated_at'])
            if request is not None:
                record_admin_action(
                    request=request,
                    action='MANUAL_DEPOSIT_ADMIN_APPROVED_NO_TXID',
                    target_type='manual_deposit',
                    target_identifier=str(locked.id),
                    target_account=account,
                    metadata={
                        'admin_id': admin_account.id,
                        'first_approver_id':
                            locked.no_txid_first_approver_id,
                        'first_approver_email':
                            locked.no_txid_first_approver_email,
                        'first_reason': locked.no_txid_first_reason,
                        'second_reason': reason,
                        'asset': locked.asset,
                        'network': locked.network,
                        'claimed_amount': str(locked.amount),
                        'admin_entered_amount': str(admin_amount),
                        'credited_amount': str(credit_amount),
                        'no_txid': True,
                        'maker_checker': True,
                        'reference': locked.proof_note,
                        'user_submitted_reference': locked.tx_reference,
                    })
            return locked, None, 200
    if admin_txid:
        if admin_amount is None:
            return None, (
                'Enter the actual amount received in the wallet.'), 400
        txid_error = validate_txid(dep.network, admin_txid)
        if txid_error:
            return None, txid_error, 400
        normalized = normalize_tx_reference(admin_txid)
        # Another credited/live claim of the same tx (output-level
        # uniqueness is enforced again at credit time).
        conflict = ManualDeposit.objects.filter(
            network=dep.network, tx_reference_normalized=normalized,
            status='approved').exclude(id=dep.id).exists()
        if conflict:
            return None, (
                'This transaction has already been credited to '
                'another deposit.'), 409
        submitted_reference = dep.tx_reference
        ManualDeposit.objects.filter(
            id=dep.id, status='pending', credited=False).update(
            tx_reference=admin_txid,
            tx_reference_normalized=normalized,
            verification_status='unverified',
            verification_reason='Admin validating on-chain.',
            admin_note=str(note or '').strip()[:MAX_ADMIN_NOTE_LENGTH],
            updated_at=timezone.now())
    else:
        submitted_reference = dep.tx_reference

    dep = verify_and_maybe_credit(deposit_id)
    if dep.credited or dep.verification_status == 'pending_confirmation':
        if request is not None:
            record_admin_action(
                request=request,
                action=('MANUAL_DEPOSIT_ADMIN_VALIDATED_CREDITED'
                        if dep.credited else
                        'MANUAL_DEPOSIT_ADMIN_VALIDATED_PENDING'),
                target_type='manual_deposit',
                target_identifier=str(dep.id),
                target_account=dep.account,
                metadata={
                    'asset': dep.asset, 'network': dep.network,
                    'claimed_amount': str(dep.amount),
                    'admin_entered_amount': (
                        str(admin_amount) if admin_amount is not None
                        else None),
                    'onchain_amount': str(dep.onchain_amount),
                    'credited_amount': (
                        str(dep.verified_amount) if dep.credited
                        else None),
                    'amount_discrepancy': (
                        str(dep.onchain_amount - admin_amount)
                        if admin_amount is not None
                        and dep.onchain_amount is not None else None),
                    'reference': dep.proof_note,
                    'user_submitted_reference': submitted_reference,
                    'tx_reference': dep.tx_reference,
                    'output_index': dep.output_index,
                    'confirmations': dep.confirmations,
                })
        return dep, None, 200
    # Not verifiable as paying: back to admin review (shared mode)
    # so the admin can correct the txid or reject; never credited.
    reason = dep.verification_reason or 'not yet verified on-chain'
    if dep.channel == 'shared':
        ManualDeposit.objects.filter(
            id=dep.id, status='pending', credited=False).update(
            verification_status='admin_review',
            verification_reason=f'Pending admin review. {reason}',
            updated_at=timezone.now())
        dep.refresh_from_db()
    return None, (
        f'Deposit not credited: {reason} '
        f'({dep.confirmations}/{REQUIRED_CONFIRMATIONS} confirmations).'), 409


def reject_manual_deposit(deposit_id, admin_account, note='', request=None):
    note = str(note or '').strip()[:MAX_ADMIN_NOTE_LENGTH]
    with transaction.atomic():
        dep = (
            ManualDeposit.objects.select_for_update()
            .filter(id=deposit_id)
            .first()
        )
        if not dep:
            return None, 'Deposit not found.', 404
        if dep.status != 'pending':
            return None, f'Deposit is already {dep.status}.', 409

        account = GoalignAccount.objects.filter(id=dep.account_id).first()
        dep.status = 'rejected'
        # Un-burn the on-chain output claim so the legitimate
        # payer can still claim this transaction output.
        dep.output_index = None
        dep.output_indexes = []
        dep.admin_note = note
        dep.reviewed_by = getattr(admin_account, 'email', '') or str(
            getattr(admin_account, 'id', 'admin'))
        dep.reviewed_at = timezone.now()
        dep.save(update_fields=[
            'status', 'output_index', 'output_indexes',
            'admin_note', 'reviewed_by', 'reviewed_at', 'updated_at',
        ])
        if request is not None:
            record_admin_action(
                request=request,
                action='MANUAL_DEPOSIT_REJECTED',
                target_type='manual_deposit',
                target_identifier=str(dep.id),
                target_account=account,
                metadata={
                    'asset': dep.asset,
                    'network': dep.network,
                    'claimed_amount': str(dep.amount),
                    'tx_reference': dep.tx_reference,
                    'destination_address': dep.destination_address,
                    'admin_note': dep.admin_note,
                },
            )
    return dep, None, 200


def _ingest_discovered(address_row, txid, stats):
    """Create (or re-check) a deposit for a scanner-discovered txid.

    Idempotent: a tx already known for this account/pair is never
    recreated, so rescanning cannot duplicate or double-credit
    (the (network, tx, output) constraint + row-locked credit are
    the final guards)."""
    normalized = normalize_tx_reference(txid)
    existing = ManualDeposit.objects.filter(
        account_id=address_row.account_id, asset=address_row.asset,
        network=address_row.network,
        tx_reference_normalized=normalized).first()
    if existing is not None:
        stats['already_known'] += 1
        # A deposit that only failed because verification was
        # unreachable past the grace window gets another chance;
        # definitive failures (wrong recipient, claimed, rejected)
        # are left alone.
        if existing.status == 'pending' \
                and existing.verification_status == 'failed' \
                and 'could not be verified' in \
                (existing.verification_reason or ''):
            dep = verify_and_maybe_credit(existing.id)
            if dep is not None and dep.credited:
                stats['credited'] += 1
        return
    dep = ManualDeposit.objects.create(
        account_id=address_row.account_id,
        asset=address_row.asset,
        network=address_row.network,
        amount=Decimal('0'),  # no typed amount; on-chain amount rules
        tx_reference=txid,
        tx_reference_normalized=normalized,
        destination_address=address_row.address,
        destination_tag=address_row.destination_tag,
        proof_note='auto-detected',
        status='pending',
        verification_status='unverified',
    )
    stats['created'] += 1
    dep = verify_and_maybe_credit(dep.id)
    if dep is not None and dep.credited:
        stats['credited'] += 1


def scan_deposit_addresses(limit_addresses=500, tx_limit=25):
    """Scan assigned per-user addresses for incoming deposits.

    Users never submit a txid for auto-detected pairs: candidates
    are discovered here and verified/credited by the existing
    flow (pending until >= 3 confirmations, on-chain amount only,
    fail-closed). Bounded to assigned addresses and recent txs;
    API errors skip that address until the next run. Returns a
    stats dict for the poller command / logs.
    """
    stats = {'addresses_scanned': 0, 'unsupported': 0,
             'transient_errors': 0, 'discovered': 0, 'created': 0,
             'credited': 0, 'already_known': 0}
    rows = (UserDepositAddress.objects
            .filter(is_active=True)
            .order_by('id')[:limit_addresses])
    for row in rows:
        if not auto_detect_supported(row.asset, row.network):
            stats['unsupported'] += 1
            continue
        stats['addresses_scanned'] += 1
        result = scan_address_txs(
            row.asset, row.network, row.address,
            destination_tag=row.destination_tag, limit=tx_limit)
        if result.outcome == 'unsupported':
            stats['unsupported'] += 1
            continue
        if result.outcome != 'ok':
            # API down: no records created, nothing credited,
            # retried next run.
            stats['transient_errors'] += 1
            continue
        stats['discovered'] += len(result.txids)
        for txid in result.txids:
            _ingest_discovered(row, txid, stats)
    return stats
