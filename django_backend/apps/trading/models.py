from django.db import models
from django.contrib.postgres.fields import ArrayField
from apps.authentication.models import GoalignAccount

class Order(models.Model):
    id = models.AutoField(primary_key=True)
    user = models.ForeignKey(GoalignAccount, on_delete=models.CASCADE, db_column='user_id')
    symbol = models.CharField(max_length=20)
    side = models.CharField(max_length=10) # 'buy' | 'sell'
    type = models.CharField(max_length=20) # 'limit' | 'market'
    price = models.DecimalField(max_digits=30, decimal_places=8)
    amount = models.DecimalField(max_digits=30, decimal_places=8)
    filled = models.DecimalField(max_digits=30, decimal_places=8, default=0)
    status = models.CharField(max_length=20, default='open') # 'open', 'closed', 'canceled'
    client_order_id = models.CharField(max_length=255, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        managed = False
        db_table = 'orders'

    def __str__(self):
        return f"Order #{self.id} {self.side.upper()} {self.amount} {self.symbol} @ {self.price}"


class Trade(models.Model):
    id = models.AutoField(primary_key=True)
    order = models.ForeignKey(Order, on_delete=models.SET_NULL, null=True, blank=True, db_column='order_id')
    user = models.ForeignKey(GoalignAccount, on_delete=models.CASCADE, db_column='user_id')
    symbol = models.CharField(max_length=20)
    side = models.CharField(max_length=10)
    price = models.DecimalField(max_digits=30, decimal_places=8)
    amount = models.DecimalField(max_digits=30, decimal_places=8)
    fee = models.DecimalField(max_digits=30, decimal_places=8, default=0)
    fee_asset = models.CharField(max_length=20)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        managed = False
        db_table = 'trades'

    def __str__(self):
        return f"Trade #{self.id} {self.side.upper()} {self.amount} {self.symbol} @ {self.price}"


class Position(models.Model):
    id = models.AutoField(primary_key=True)
    user = models.ForeignKey(GoalignAccount, on_delete=models.CASCADE, db_column='user_id')
    symbol = models.CharField(max_length=20)
    side = models.CharField(max_length=10) # 'long' | 'short'
    leverage = models.IntegerField()
    margin = models.DecimalField(max_digits=30, decimal_places=8)
    entry_price = models.DecimalField(max_digits=30, decimal_places=8)
    size = models.DecimalField(max_digits=30, decimal_places=8)
    liquidation_price = models.DecimalField(max_digits=30, decimal_places=8)
    status = models.CharField(max_length=20, default='open') # 'open', 'closed', 'liquidated', 'open_paper'
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        managed = False
        db_table = 'positions'

    def __str__(self):
        return f"Position #{self.id} {self.side.upper()} {self.symbol} {self.leverage}x"


class OptionPosition(models.Model):
    id = models.AutoField(primary_key=True)
    user = models.ForeignKey(GoalignAccount, on_delete=models.CASCADE, db_column='user_id')
    symbol = models.CharField(max_length=20)
    type = models.CharField(max_length=10) # 'call' | 'put'
    side = models.CharField(max_length=10) # 'buy' | 'sell'
    strike_price = models.DecimalField(max_digits=30, decimal_places=8)
    premium_paid = models.DecimalField(max_digits=30, decimal_places=8)
    size = models.DecimalField(max_digits=30, decimal_places=8)
    expiry_date = models.DateTimeField()
    status = models.CharField(max_length=20, default='open')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        managed = False
        db_table = 'options_positions'

    def __str__(self):
        return f"Option #{self.id} {self.type.upper()} {self.symbol} Strike:{self.strike_price}"


class P2PAd(models.Model):
    id = models.AutoField(primary_key=True)
    user = models.ForeignKey(GoalignAccount, on_delete=models.CASCADE, db_column='user_id')
    type = models.CharField(max_length=10) # 'buy' | 'sell'
    asset = models.CharField(max_length=20)
    fiat = models.CharField(max_length=10)
    price = models.DecimalField(max_digits=30, decimal_places=8)
    total_amount = models.DecimalField(max_digits=30, decimal_places=8)
    available_amount = models.DecimalField(max_digits=30, decimal_places=8)
    min_limit = models.DecimalField(max_digits=30, decimal_places=8)
    max_limit = models.DecimalField(max_digits=30, decimal_places=8)
    payment_methods = ArrayField(models.CharField(max_length=100), default=list)
    status = models.CharField(max_length=20, default='active')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        managed = False
        db_table = 'p2p_ads'

    def __str__(self):
        return f"P2P Ad #{self.id} {self.type.upper()} {self.asset} for {self.fiat}"


class P2POrder(models.Model):
    id = models.AutoField(primary_key=True)
    ad = models.ForeignKey(P2PAd, on_delete=models.CASCADE, db_column='ad_id')
    buyer = models.ForeignKey(GoalignAccount, on_delete=models.SET_NULL, null=True, related_name='p2p_buys', db_column='buyer_id')
    seller = models.ForeignKey(GoalignAccount, on_delete=models.SET_NULL, null=True, related_name='p2p_sells', db_column='seller_id')
    asset = models.CharField(max_length=20)
    fiat = models.CharField(max_length=10)
    crypto_amount = models.DecimalField(max_digits=30, decimal_places=8)
    fiat_amount = models.DecimalField(max_digits=30, decimal_places=8)
    price = models.DecimalField(max_digits=30, decimal_places=8)
    status = models.CharField(max_length=20, default='pending')
    payment_method = models.CharField(max_length=50)
    # True only when the seller's crypto was actually locked in
    # escrow at order creation (audit M2). Legacy orders created
    # before escrow existed have this False and admin release/refund
    # refuses to pretend escrow moved for them.
    escrow_locked = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        managed = False
        db_table = 'p2p_orders'

    def __str__(self):
        return f"P2P Order #{self.id} {self.crypto_amount} {self.asset} ({self.status})"


class CopyAllocation(models.Model):
    id = models.AutoField(primary_key=True)
    user = models.ForeignKey(GoalignAccount, on_delete=models.CASCADE, db_column='user_id')
    master_name = models.CharField(max_length=100)
    allocated_amount = models.DecimalField(max_digits=30, decimal_places=8)
    current_value = models.DecimalField(max_digits=30, decimal_places=8)
    status = models.CharField(max_length=20, default='active')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        managed = False
        db_table = 'copy_allocations'

    def __str__(self):
        return f"Copy #{self.id} {self.master_name} ({self.status})"


class Stake(models.Model):
    # product_type separates the products that share this table
    # (audit C3): 'earn', 'invest_pledge', 'invest_quantify'. Legacy
    # rows predate the column and have '' -- they redeem through the
    # earn path only, with APY capped at accrual time. apy is always
    # a fraction (0.085 = 8.5%/yr), set server-side from the plan.
    PRODUCT_EARN = 'earn'
    PRODUCT_INVEST_PLEDGE = 'invest_pledge'
    PRODUCT_INVEST_QUANTIFY = 'invest_quantify'

    id = models.AutoField(primary_key=True)
    user = models.ForeignKey(GoalignAccount, on_delete=models.CASCADE, db_column='user_id')
    asset = models.CharField(max_length=20)
    amount = models.DecimalField(max_digits=30, decimal_places=8)
    apy = models.DecimalField(max_digits=10, decimal_places=4)
    status = models.CharField(max_length=20, default='active')
    product_type = models.CharField(max_length=30, blank=True, default='')
    plan_id = models.IntegerField(null=True, blank=True)
    maturity_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    redeemed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        managed = False
        db_table = 'stakes'

    def __str__(self):
        return f"Stake #{self.id} {self.amount} {self.asset} @ {self.apy}%"


class KYCApplication(models.Model):
    id = models.AutoField(primary_key=True)
    user = models.OneToOneField(GoalignAccount, on_delete=models.CASCADE, db_column='user_id')
    full_name = models.CharField(max_length=255)
    date_of_birth = models.DateField()
    address = models.TextField()
    id_type = models.CharField(max_length=50, default='ID Card')
    id_document_base64 = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        managed = False
        db_table = 'kyc_applications'

    def __str__(self):
        return f"KYC for {self.full_name} ({self.user.email})"


class PaperAccount(models.Model):
    """Paper options balance. Completely separate from real ledger,
    balances, deposits, withdrawals and VIP. Paper USDT only."""
    user = models.OneToOneField(
        GoalignAccount, on_delete=models.CASCADE, db_column='user_id',
        db_constraint=False, related_name='paper_options_account')
    balance = models.DecimalField(
        max_digits=30, decimal_places=8, default='100000')
    reset_count = models.IntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'paper_option_accounts'


class PaperOptionPosition(models.Model):
    STATUS_OPEN = 'open'
    STATUS_CLOSED = 'closed'
    STATUS_SETTLED = 'settled'
    STATUS_EXPIRED = 'expired_worthless'
    STATUS_RESET = 'reset'

    account = models.ForeignKey(
        PaperAccount, on_delete=models.CASCADE,
        related_name='positions')
    symbol = models.CharField(max_length=20)
    underlying = models.CharField(max_length=10)
    option_type = models.CharField(max_length=10)  # call | put, long only
    instrument = models.CharField(max_length=100)
    strike = models.DecimalField(max_digits=30, decimal_places=8)
    expiry = models.DateTimeField()
    quantity = models.DecimalField(max_digits=30, decimal_places=8)
    entry_price = models.DecimalField(max_digits=30, decimal_places=8)
    premium = models.DecimalField(max_digits=30, decimal_places=8)
    entry_fee = models.DecimalField(max_digits=30, decimal_places=8)
    status = models.CharField(max_length=20, default=STATUS_OPEN)
    exit_price = models.DecimalField(
        max_digits=30, decimal_places=8, null=True, blank=True)
    exit_fee = models.DecimalField(
        max_digits=30, decimal_places=8, default=0)
    realized_pnl = models.DecimalField(
        max_digits=30, decimal_places=8, null=True, blank=True)
    settlement_underlying_price = models.DecimalField(
        max_digits=30, decimal_places=8, null=True, blank=True)
    source = models.CharField(max_length=20, default='')
    buy_idempotency_key = models.CharField(max_length=128)
    close_idempotency_key = models.CharField(
        max_length=128, null=True, blank=True)
    opened_at = models.DateTimeField(auto_now_add=True)
    closed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = 'paper_option_positions'
        constraints = [
            models.UniqueConstraint(
                fields=['account', 'buy_idempotency_key'],
                name='uniq_paper_buy_idem'),
        ]
        indexes = [
            models.Index(fields=['account', 'status']),
            models.Index(fields=['status', 'expiry']),
        ]


class PaperLedgerEntry(models.Model):
    account = models.ForeignKey(
        PaperAccount, on_delete=models.CASCADE,
        related_name='ledger_entries')
    position = models.ForeignKey(
        PaperOptionPosition, on_delete=models.SET_NULL,
        null=True, blank=True, related_name='ledger_entries')
    entry_type = models.CharField(max_length=30)
    amount = models.DecimalField(max_digits=30, decimal_places=8)
    balance_after = models.DecimalField(max_digits=30, decimal_places=8)
    description = models.CharField(max_length=255)
    idempotency_key = models.CharField(max_length=128, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'paper_option_ledger'
        constraints = [
            models.UniqueConstraint(
                fields=['account', 'entry_type', 'idempotency_key'],
                name='uniq_paper_ledger_idem'),
        ]
        indexes = [models.Index(fields=['account', '-created_at'])]
