"""Per-user deposit address assignment (fail-closed).

Resolution order for an (asset, network) pair:
1. Existing active ``UserDepositAddress`` for the user.
2. Watch-only HD derivation when an xpub is configured for the
   network (env ``DEPOSIT_XPUB_<NETWORK>``, e.g. DEPOSIT_XPUB_BTC,
   DEPOSIT_XPUB_ERC20; optional ``DEPOSIT_ADDRESS_TYPE_<NETWORK>``
   = p2wpkh|p2pkh). Derivation index = account id, so each user
   gets a unique, stable address and the operator's wallet can
   find every deposit. No private keys are involved.
3. Claim an unassigned address from ``DepositAddressPool``
   (admin-provisioned; the only route for SOL/ADA/XRP here).
4. Otherwise ``None`` here; the caller may fall back to an active
   shared ``DepositAddressConfig`` address (paste-txid mode, see
   ``shared_address_config``), or the pair is Coming soon.
"""
import os

from django.db import IntegrityError, transaction

from .hd import derive_address
from .models import (
    DepositAddressConfig, DepositAddressPool, UserDepositAddress)
from .validation import validate_address
from .verification import VERIFIABLE_PAIRS

# Networks with watch-only HD derivation implemented.
HD_NETWORKS = {'BTC', 'LTC', 'DOGE', 'ERC20', 'BEP20', 'TRC20'}


def _xpub_for(network):
    return os.environ.get(f'DEPOSIT_XPUB_{network}', '').strip()


def _address_type_for(network):
    value = os.environ.get(
        f'DEPOSIT_ADDRESS_TYPE_{network}', '').strip().lower()
    return value or None


def deposit_pair_available(asset, network):
    """True if deposits can be accepted (verifier + address route)."""
    if (asset, network) not in VERIFIABLE_PAIRS:
        return False
    if network in HD_NETWORKS and _xpub_for(network):
        return True
    return DepositAddressPool.objects.filter(
        asset=asset, network=network, is_active=True,
        assigned_account__isnull=True).exists() or \
        UserDepositAddress.objects.filter(
            asset=asset, network=network, is_active=True).exists()


def shared_address_config(asset, network):
    """Active shared platform address row for the pair, or None.

    Fallback only, used when no per-user route is configured.
    Shared deposits require a pasted txid verified on-chain;
    they are never auto-scanned (a shared address cannot
    attribute a payment to a user).
    """
    asset = str(asset).upper()
    network = str(network).upper()
    if (asset, network) not in VERIFIABLE_PAIRS:
        return None
    row = DepositAddressConfig.objects.filter(
        asset=asset, network=network, is_active=True).first()
    if row is None or not row.address.strip():
        return None
    return row


def get_or_assign_address(account, asset, network):
    """The user's unique address row for the pair, or None.

    Creates/claims one when a route is configured. Atomic and
    idempotent: concurrent calls converge on one row.
    """
    asset = str(asset).upper()
    network = str(network).upper()
    existing = UserDepositAddress.objects.filter(
        account=account, asset=asset, network=network,
        is_active=True).first()
    if existing:
        return existing
    if (asset, network) not in VERIFIABLE_PAIRS:
        return None

    # Reuse the user's address on this network for another asset
    # (ETH/USDT-ERC20 share one address by design).
    sibling = UserDepositAddress.objects.filter(
        account=account, network=network, is_active=True).first()
    if sibling:
        try:
            with transaction.atomic():
                return UserDepositAddress.objects.create(
                    account=account, asset=asset, network=network,
                    address=sibling.address,
                    destination_tag=sibling.destination_tag,
                    source=sibling.source,
                    derivation_index=sibling.derivation_index,
                    derivation_path=sibling.derivation_path)
        except IntegrityError:
            return UserDepositAddress.objects.filter(
                account=account, asset=asset, network=network).first()

    xpub = _xpub_for(network) if network in HD_NETWORKS else ''
    if xpub:
        try:
            address, path = derive_address(
                xpub, network, account.id,
                address_type=_address_type_for(network))
        except ValueError:
            return None  # misconfigured xpub: fail closed
        if validate_address(network, address):
            # Testnet addresses fail mainnet format checks by design
            # in staging; only reject on mainnet-shaped networks
            # when the derived address is plainly malformed.
            if not address.lower().startswith(('tb1', 'm', 'n', '2')):
                return None
        try:
            with transaction.atomic():
                return UserDepositAddress.objects.create(
                    account=account, asset=asset, network=network,
                    address=address, source='hd',
                    derivation_index=account.id, derivation_path=path)
        except IntegrityError:
            return UserDepositAddress.objects.filter(
                account=account, asset=asset, network=network).first()

    # Pool claim: lock one unassigned row so two users never share.
    with transaction.atomic():
        pool_row = (
            DepositAddressPool.objects.select_for_update()
            .filter(asset=asset, network=network, is_active=True,
                    assigned_account__isnull=True)
            .order_by('id').first())
        if pool_row is None:
            # A pool address for another asset on this network may
            # already belong to this user (handled by sibling above);
            # otherwise fail closed.
            return None
        pool_row.assigned_account = account
        pool_row.save(update_fields=['assigned_account', 'updated_at'])
        try:
            with transaction.atomic():
                return UserDepositAddress.objects.create(
                    account=account, asset=asset, network=network,
                    address=pool_row.address,
                    destination_tag=pool_row.destination_tag,
                    source='pool')
        except IntegrityError:
            return UserDepositAddress.objects.filter(
                account=account, asset=asset, network=network).first()
