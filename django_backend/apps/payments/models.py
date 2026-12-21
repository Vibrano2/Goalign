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
    """User-submitted deposit awaiting manual admin verification.

    There is no on-chain verification integration: the control is
    (a) `tx_reference_normalized` uniqueness, so one on-chain transfer
    can be claimed at most once across all accounts, and (b) the admin
    entering the `verified_amount` they confirmed on an explorer
    (capped at the user-claimed `amount`) before approval credits it.
    `destination_address` snapshots the platform address the user was
    shown, so later address rotation cannot rewrite history.

    When an admin approves, `credited` flips from False -> True exactly
    once under a row lock inside a DB transaction, crediting the user's
    spot balance via the internal ledger.
    """

    STATUSES = [
        ('pending', 'Pending'),
        ('approved', 'Approved'),
        ('rejected', 'Rejected'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    account = models.ForeignKey(
        GoalignAccount, on_delete=models.RESTRICT, db_constraint=False,
        related_name='manual_deposits',
    )
    asset = models.CharField(max_length=20, default='USDT')
    network = models.CharField(max_length=50, default='TRC20')
    # User-claimed amount. Never credited as-is: approval credits
    # `verified_amount`, entered by the reviewing admin.
    amount = models.DecimalField(max_digits=30, decimal_places=8)
    verified_amount = models.DecimalField(
        max_digits=30, decimal_places=8, null=True, blank=True)
    tx_reference = models.CharField(max_length=255)
    # Canonical tx_reference (see validation.normalize_tx_reference);
    # unique so the same transfer cannot be replayed by any account.
    # Nullable only for pre-hardening rows whose reference duplicates
    # an earlier claim (see migration 0005).
    tx_reference_normalized = models.CharField(
        max_length=255, null=True, blank=True, unique=True)
    # Platform deposit address shown to the user at submission time.
    destination_address = models.CharField(
        max_length=255, blank=True, default='')
    proof_note = models.TextField(blank=True, default='')
    status = models.CharField(max_length=20, choices=STATUSES, default='pending')
    admin_note = models.TextField(blank=True, default='')
    reviewed_by = models.CharField(max_length=255, blank=True, default='')
    reviewed_at = models.DateTimeField(null=True, blank=True)
    credited = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'manual_deposits'
        indexes = [
            models.Index(fields=['account', '-created_at']),
            models.Index(fields=['status', '-created_at']),
        ]

    def __str__(self):
        return f'manual {self.asset} {self.amount} {self.status}'


class DepositAddressConfig(models.Model):
    """Admin-managed deposit wallet addresses shown to users."""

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
