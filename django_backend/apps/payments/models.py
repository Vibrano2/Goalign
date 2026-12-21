"""Ivorypay Business (IVB) payment records.

Unlike the legacy wallet tables (unmanaged, created by the SQL schema),
these tables are Django-managed: `manage.py migrate` creates them.
Foreign keys to GoalignAccount / WithdrawalRequest use
db_constraint=False because those tables are unmanaged and may not exist
yet when migrations run on a fresh install (same pattern as
GoalignProfile.account).
"""
import uuid
from decimal import Decimal

from django.db import models

from apps.authentication.models import GoalignAccount
from apps.wallets.models import WithdrawalRequest


class IvorypayPayment(models.Model):
    """One IVB collection (deposit) or payout (withdrawal leg).

    `reference` is our UUID, generated and saved BEFORE the provider
    call and reused for reconciliation; it is never regenerated for the
    same operation. `fulfilled` flips exactly once, under row lock,
    when the ledger credit / withdrawal completion is applied.
    """

    DIRECTION_DEPOSIT = 'deposit'
    DIRECTION_WITHDRAWAL = 'withdrawal'
    DIRECTIONS = [
        (DIRECTION_DEPOSIT, 'Deposit'),
        (DIRECTION_WITHDRAWAL, 'Withdrawal'),
    ]
    METHODS = [
        ('crypto', 'Crypto'),
        ('fiat', 'Fiat (bank transfer)'),
        ('mobile_money', 'Mobile money'),
        ('permanent_address', 'Permanent crypto address'),
    ]
    STATUSES = [
        ('pending', 'Pending'),
        ('processing', 'Processing'),
        ('success', 'Success'),
        ('failed', 'Failed'),
        ('expired', 'Expired'),
        ('mismatch', 'Mismatch'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    account = models.ForeignKey(
        GoalignAccount, on_delete=models.RESTRICT, db_constraint=False,
        related_name='ivorypay_payments',
    )
    withdrawal = models.ForeignKey(
        WithdrawalRequest, on_delete=models.RESTRICT, db_constraint=False,
        null=True, blank=True, related_name='ivorypay_payments',
    )
    direction = models.CharField(max_length=20, choices=DIRECTIONS)
    method = models.CharField(max_length=30, choices=METHODS)
    reference = models.UUIDField(default=uuid.uuid4, unique=True)
    status = models.CharField(max_length=20, choices=STATUSES, default='pending')
    environment = models.CharField(max_length=10, default='TEST')
    # Token credited (deposit) or debited (payout), e.g. USDT.
    token = models.CharField(max_length=20, default='USDT')
    network = models.CharField(max_length=50, null=True, blank=True)
    fiat_currency = models.CharField(max_length=10, null=True, blank=True)
    # Amount the user asked for, in token units (crypto) or fiat units
    # (fiat/mobile-money deposit). Payouts are always token units.
    requested_amount = models.DecimalField(max_digits=30, decimal_places=8)
    # Exact amount Ivorypay told the payer to send (fee included):
    # amountInCrypto for crypto, amountInFiat for fiat collections.
    expected_amount = models.DecimalField(
        max_digits=30, decimal_places=8, null=True, blank=True)
    received_amount = models.DecimalField(
        max_digits=30, decimal_places=8, null=True, blank=True)
    # Net crypto credited to the business wallet after Ivorypay fees
    # (settledAmountInCrypto). This is what the user is credited.
    settled_amount = models.DecimalField(
        max_digits=30, decimal_places=8, null=True, blank=True)
    credited_amount = models.DecimalField(
        max_digits=30, decimal_places=8, null=True, blank=True)
    provider_txid = models.TextField(null=True, blank=True)
    collection_details = models.JSONField(default=dict, blank=True)
    provider_payload = models.JSONField(default=dict, blank=True)
    failure_reason = models.TextField(null=True, blank=True)
    fulfilled = models.BooleanField(default=False)
    expires_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'ivorypay_payments'
        indexes = [
            models.Index(fields=['account', '-created_at']),
            models.Index(fields=['status']),
        ]

    def __str__(self):
        return f'{self.direction} {self.reference} {self.status}'


class IvorypayWebhookEvent(models.Model):
    """Durable record of every verified webhook delivery.

    Deduplicated on (event, data_hash): identical redeliveries are
    acknowledged without reprocessing; later status updates for the
    same reference have a different hash and are processed.
    """

    id = models.BigAutoField(primary_key=True)
    event = models.CharField(max_length=100)
    reference = models.CharField(max_length=255, null=True, blank=True)
    data_hash = models.CharField(max_length=64)
    payload = models.JSONField(default=dict)
    processed = models.BooleanField(default=False)
    processing_error = models.TextField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'ivorypay_webhook_events'
        unique_together = (('event', 'data_hash'),)
        indexes = [models.Index(fields=['reference'])]


class VipPlan(models.Model):
    """Ivorypay subscription plan created for one VIP level.

    Created lazily on first subscribe and reused. If the configured
    price/currency/interval changes, a new Ivorypay plan replaces this
    row's plan_code for NEW subscribers; existing subscribers remain
    on their original Ivorypay plan.
    """

    id = models.BigAutoField(primary_key=True)
    level = models.PositiveSmallIntegerField()
    plan_code = models.CharField(max_length=64)
    amount = models.DecimalField(max_digits=30, decimal_places=8)
    currency = models.CharField(max_length=10)
    interval = models.CharField(max_length=20, default='MONTHLY')
    environment = models.CharField(max_length=10, default='TEST')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'vip_plans'
        unique_together = (('level', 'environment'),)


class VipSubscription(models.Model):
    """One user's VIP subscription billed through Ivorypay.

    VIP is granted only after an invoice charge is confirmed SUCCESS
    via the authenticated verify read (invoice.create alone is not
    proof of payment). `processed_invoice_keys` holds
    "<reference>:<attemptNumber>" strings already granted, so webhook
    redeliveries never extend the period twice. Cancellation /
    payment failure keep VIP until `current_period_end`; the
    expire_vip_subscriptions command downgrades after that.
    """

    STATUSES = [
        ('pending_approval', 'Pending approval'),
        ('active', 'Active'),
        ('re_approval', 'Re-approval required'),
        ('payment_failed', 'Payment failed'),
        ('cancelled', 'Cancelled'),
        ('expired', 'Expired'),
        ('not_approved', 'Not approved'),
    ]
    # Statuses that block starting another subscription.
    ACTIVE_ISH_STATUSES = (
        'pending_approval', 'active', 're_approval', 'payment_failed')

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    account = models.ForeignKey(
        GoalignAccount, on_delete=models.RESTRICT, db_constraint=False,
        related_name='vip_subscriptions',
    )
    level = models.PositiveSmallIntegerField()
    plan_code = models.CharField(max_length=64)
    # Ivorypay subscription identifiers, learned from webhooks (the
    # create call only returns an approval URL).
    provider_subscription_id = models.CharField(
        max_length=255, null=True, blank=True)
    sub_code = models.CharField(max_length=64, null=True, blank=True)
    status = models.CharField(
        max_length=20, choices=STATUSES, default='pending_approval')
    approval_url = models.TextField(null=True, blank=True)
    current_period_end = models.DateTimeField(null=True, blank=True)
    last_invoice_reference = models.CharField(
        max_length=255, null=True, blank=True)
    processed_invoice_keys = models.JSONField(default=list, blank=True)
    failure_reason = models.TextField(null=True, blank=True)
    provider_payload = models.JSONField(default=dict, blank=True)
    environment = models.CharField(max_length=10, default='TEST')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'vip_subscriptions'
        indexes = [
            models.Index(fields=['account', '-created_at']),
            models.Index(fields=['status']),
            models.Index(fields=['plan_code']),
            models.Index(fields=['sub_code']),
            models.Index(fields=['provider_subscription_id']),
        ]

    def __str__(self):
        return f'VIP{self.level} {self.status} account={self.account_id}'


class IvorypayPermanentAddress(models.Model):
    """Per-customer permanent IVB deposit address (blockchain-accounts)."""

    id = models.BigAutoField(primary_key=True)
    account = models.ForeignKey(
        GoalignAccount, on_delete=models.RESTRICT, db_constraint=False,
        related_name='ivorypay_addresses',
    )
    token = models.CharField(max_length=20)
    network = models.CharField(max_length=50)
    address = models.CharField(max_length=255)
    provider_customer_id = models.CharField(max_length=255, null=True, blank=True)
    environment = models.CharField(max_length=10, default='TEST')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'ivorypay_permanent_addresses'
        unique_together = (('account', 'token', 'network', 'environment'),)
        indexes = [models.Index(fields=['address'])]


class ManualDeposit(models.Model):
    """User-submitted deposit awaiting manual admin verification.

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
    amount = models.DecimalField(max_digits=30, decimal_places=8)
    tx_reference = models.CharField(max_length=255)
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
