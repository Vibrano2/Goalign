"""Manual-deposit records (the only deposit rail).

Unlike the legacy wallet tables (unmanaged, created by the SQL schema),
these tables are Django-managed: `manage.py migrate` creates them.
Foreign keys to GoalignAccount use db_constraint=False because that
table is unmanaged and may not exist yet when migrations run on a
fresh install.

The former provider-payment / VIP-subscription models were removed in
migration 0006 (state only): existing tables are left in place,
orphaned, so historical payment records are not destroyed. See
sql/09-ivorypay-removal.sql for the optional manual cleanup.
"""
import uuid

from django.db import models

from apps.authentication.models import GoalignAccount


class ManualDeposit(models.Model):
    """User-submitted deposit, verified server-side on-chain.

    The user submits a txid; ``apps.payments.verification`` confirms
    the transaction exists, pays the address assigned to that user,
    and extracts the on-chain amount + output index. Credit happens
    only at >= 3 confirmations, only for the on-chain amount (never
    the typed ``amount``), atomically under a row lock, exactly once.
    Admins can reject or trigger re-verification; they can no longer
    credit by typing an amount.

    ``destination_address`` snapshots the user's assigned address at
    submission time, so later rotation cannot rewrite history.
    """

    STATUSES = [
        ('pending', 'Pending'),
        ('approved', 'Approved'),
        ('rejected', 'Rejected'),
    ]
    VERIFICATION_STATUSES = [
        ('unverified', 'Unverified'),
        ('pending_confirmation', 'Pending confirmation'),
        ('verified', 'Verified'),
        ('failed', 'Verification failed'),
        ('admin_review', 'Pending admin review'),
        ('admin_approved', 'Approved by admin (no txid)'),
        ('awaiting_second_approval',
         'No-txid approval awaiting second admin'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    account = models.ForeignKey(
        GoalignAccount, on_delete=models.RESTRICT, db_constraint=False,
        related_name='manual_deposits',
    )
    asset = models.CharField(max_length=20, default='USDT')
    network = models.CharField(max_length=50, default='TRC20')
    # User-claimed (typed) amount. NEVER credited: crediting uses
    # `onchain_amount` extracted from the transaction itself.
    amount = models.DecimalField(max_digits=30, decimal_places=8)
    # Amount actually credited (on-chain amount floored to 8dp, the
    # ledger precision). Null until credited.
    verified_amount = models.DecimalField(
        max_digits=30, decimal_places=8, null=True, blank=True)
    # On-chain amount paid to the user's address, full precision.
    onchain_amount = models.DecimalField(
        max_digits=40, decimal_places=18, null=True, blank=True)
    # Index of the paying output (vout / log index / instruction
    # account index). Null until the tx is seen paying the user.
    output_index = models.IntegerField(null=True, blank=True)
    # All paying output indexes when a tx pays the user more than
    # once (amounts are summed; every index is claim-locked).
    output_indexes = models.JSONField(default=list, blank=True)
    confirmations = models.IntegerField(default=0)
    verification_status = models.CharField(
        max_length=30, choices=VERIFICATION_STATUSES,
        default='unverified')
    verification_reason = models.TextField(blank=True, default='')
    verified_at = models.DateTimeField(null=True, blank=True)
    last_checked_at = models.DateTimeField(null=True, blank=True)
    # User-submitted txid text. In shared mode this may be blank or
    # any format (admin review); it is replaced by the real txid
    # the admin verifies before any credit.
    tx_reference = models.CharField(max_length=255, blank=True, default='')
    # Canonical tx_reference (see validation.normalize_tx_reference).
    # Uniqueness is per (network, tx, output_index) -- see Meta -- so
    # one output can be claimed at most once, while different outputs
    # of the same tx paying different users can each be claimed.
    tx_reference_normalized = models.CharField(
        max_length=255, null=True, blank=True)
    # How the deposit address was resolved: 'per_user' (unique
    # address, auto-detectable) or 'shared' (legacy platform
    # address, paste-txid only; first valid claim wins).
    channel = models.CharField(
        max_length=20,
        choices=[('per_user', 'Per-user address'),
                 ('shared', 'Shared platform address')],
        default='per_user')
    # Deposit address at submission time (user's unique address,
    # or the shared platform address in shared mode).
    destination_address = models.CharField(
        max_length=255, blank=True, default='')
    destination_tag = models.BigIntegerField(null=True, blank=True)
    proof_note = models.TextField(blank=True, default='')
    status = models.CharField(max_length=20, choices=STATUSES, default='pending')
    admin_note = models.TextField(blank=True, default='')
    reviewed_by = models.CharField(max_length=255, blank=True, default='')
    reviewed_at = models.DateTimeField(null=True, blank=True)
    # Maker-checker state for no-txid approvals: the first admin
    # records amount + reason here and nothing credits; a second,
    # distinct admin must approve the same amount to credit.
    no_txid_first_approver_id = models.BigIntegerField(
        null=True, blank=True)
    no_txid_first_approver_email = models.CharField(
        max_length=255, blank=True, default='')
    no_txid_first_amount = models.DecimalField(
        max_digits=30, decimal_places=8, null=True, blank=True)
    no_txid_first_reason = models.TextField(blank=True, default='')
    no_txid_first_at = models.DateTimeField(null=True, blank=True)
    credited = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'manual_deposits'
        indexes = [
            models.Index(fields=['account', '-created_at']),
            models.Index(fields=['status', '-created_at']),
            models.Index(fields=['network', 'tx_reference_normalized']),
        ]
        constraints = [
            # One on-chain output can be claimed at most once, by
            # anyone. Partial: unverified rows (output unknown yet)
            # do not collide; the constraint bites the moment
            # verification assigns an output index.
            models.UniqueConstraint(
                fields=['network', 'tx_reference_normalized',
                        'output_index'],
                # Rejected deposits release their output claim
                # (also cleared on reject), so a rejected row can
                # never burn an output for the real payer.
                condition=(
                    models.Q(output_index__isnull=False)
                    & ~models.Q(status='rejected')),
                name='uniq_deposit_network_tx_output',
            ),
        ]

    def __str__(self):
        return f'manual {self.asset} {self.amount} {self.status}'


class UserDepositAddress(models.Model):
    """Unique deposit address assigned to one user for one pair.

    Derived watch-only from an operator xpub (``source='hd'``,
    derivation index = account id) or claimed from the admin
    provisioned pool (``source='pool'``) for chains without HD
    derivation here (SOL/ADA/XRP). No private key material exists
    in this table or anywhere in the app. Token rows on one network
    intentionally share the user's network address (e.g. ETH and
    USDT-ERC20); the verifier distinguishes by token contract.
    """

    SOURCES = [('hd', 'HD derived (watch-only)'),
               ('pool', 'Admin-provisioned pool')]

    id = models.BigAutoField(primary_key=True)
    account = models.ForeignKey(
        GoalignAccount, on_delete=models.RESTRICT, db_constraint=False,
        related_name='deposit_addresses',
    )
    asset = models.CharField(max_length=20)
    network = models.CharField(max_length=50)
    address = models.CharField(max_length=255)
    destination_tag = models.BigIntegerField(null=True, blank=True)
    source = models.CharField(max_length=10, choices=SOURCES)
    derivation_index = models.BigIntegerField(null=True, blank=True)
    derivation_path = models.CharField(max_length=50, blank=True,
                                       default='')
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'user_deposit_addresses'
        constraints = [
            models.UniqueConstraint(
                fields=['account', 'asset', 'network'],
                name='uniq_user_deposit_address_pair'),
            models.UniqueConstraint(
                fields=['asset', 'network', 'address'],
                name='uniq_deposit_address_per_pair'),
        ]
        indexes = [models.Index(fields=['network', 'address'])]

    def __str__(self):
        return f'{self.asset} ({self.network}) for account {self.account_id}'


class DepositAddressPool(models.Model):
    """Admin-provisioned unique addresses awaiting assignment.

    For chains where watch-only HD derivation is not implemented
    (SOL, ADA, XRP), the operator generates addresses in their own
    wallet, loads them here (address only, never keys), and each is
    assigned to exactly one user. When the pool is empty, deposits
    for that pair fail closed.
    """

    id = models.BigAutoField(primary_key=True)
    asset = models.CharField(max_length=20)
    network = models.CharField(max_length=50)
    address = models.CharField(max_length=255)
    destination_tag = models.BigIntegerField(null=True, blank=True)
    assigned_account = models.ForeignKey(
        GoalignAccount, on_delete=models.RESTRICT, db_constraint=False,
        null=True, blank=True, related_name='pool_deposit_addresses',
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'deposit_address_pool'
        constraints = [
            models.UniqueConstraint(
                fields=['asset', 'network', 'address'],
                name='uniq_pool_address_per_pair'),
        ]
        indexes = [models.Index(
            fields=['asset', 'network', 'assigned_account'])]

    def __str__(self):
        return f'pool {self.asset} ({self.network})'


class DepositAddressConfig(models.Model):
    """Shared platform deposit address (fallback mode).

    Used only when no per-user route (xpub/pool) is configured for
    the pair: the user sends to this address and must paste the
    txid, which is verified on-chain (pays this address, >= 3
    confirmations, on-chain amount, one claim per output). A
    shared address cannot attribute a payment by itself, so it is
    never auto-scanned and the first valid claim of an output
    wins. Per-user addresses always take precedence.
    """

    id = models.BigAutoField(primary_key=True)
    asset = models.CharField(max_length=20)
    network = models.CharField(max_length=50)
    label = models.CharField(max_length=100, blank=True, default='')
    address = models.CharField(max_length=255)
    note = models.TextField(blank=True, default='')
    is_active = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'deposit_address_configs'
        unique_together = (('asset', 'network'),)
        ordering = ['asset', 'network']

    def __str__(self):
        return f'{self.asset} ({self.network})'
