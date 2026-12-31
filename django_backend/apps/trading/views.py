import base64
import binascii
import hashlib
import re
import uuid
from datetime import date
from decimal import Decimal
import logging
from datetime import timedelta
from django.utils import timezone

from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated

from apps.authentication.identity import require_own_account
from apps.authentication.permissions import (
    IsEmailVerified, IsEmailVerifiedForWrite, IsGoalignAdmin,
)
from apps.authentication.member import (
    VIP_PACKAGES, VIP_TAKER_FEES, apply_vip_expiry,
    check_safe_password, ensure_member_profile, mask_email,
    pay_referral_reward, total_rewards_usdt, vip_status_payload,
)
from apps.authentication.models import (
    MemberProfile, ReferralReward, VipActivation,
)
from apps.authentication.services import mock_finance_enabled
from apps.authentication.verification import step_up_error
from apps.payments.validation import parse_amount
from apps.wallets.services import complete_withdrawal, reject_withdrawal
from .products import (
    COPY_MASTERS, EARN_PLANS, EARN_TERMS,
    PLEDGE_RATES, QUANTIFY_PLANS, SPOT_PAIRS, accrued_yield,
    capped_apy, mock_finance_gate, paper_price,
)
from django.db import IntegrityError, transaction
from django.db.models import F, Q

from apps.authentication.models import GoalignAccount
from apps.wallets.models import Balance, WithdrawalRequest
from apps.wallets.views import resolve_goalign_account
from apps.ledger.models import LedgerTransaction
from apps.ledger.services import post_ledger_transaction, lock_funds, consume_locked_funds, unlock_funds, InsufficientFunds
from apps.audit.models import AuditLog
from apps.audit.services import (
    ADMIN_FUND_USER, ADMIN_VIP_CHANGE, KYC_APPLICATION_VIEWED,
    VIP_PURCHASED, kyc_action_name, record_admin_action,
    sanitize_metadata,
)
from rest_framework.throttling import UserRateThrottle
from .models import (
    Order, Trade, Position, OptionPosition,
    P2PAd, P2POrder, CopyAllocation, Stake, KYCApplication
)

logger = logging.getLogger(__name__)

# VIP_TAKER_FEES (levels 0-8) is defined in apps.authentication.member
# alongside the V1-V8 packages and imported above.

def get_live_price(symbol):
    """Paper price for a listed pair, or None if the symbol is not
    listed. There is deliberately no default price: settling an
    invented symbol at a hardcoded price minted withdrawable balance
    (audit C2). Callers must reject unknown symbols."""
    return paper_price(symbol)


def _admin_step_up(request):
    """TOTP step-up for sensitive React-admin actions (audit H7):
    required when the admin account has 2FA enabled. Fails closed
    when the admin identity cannot be resolved to a Goalign
    account: without an account there is no 2FA state to check,
    so a group-only session must not move money."""
    admin_account, _ = require_own_account(request)
    if admin_account is None:
        return Response(
            {'error': 'Your admin account could not be resolved, '
                      'so this action is blocked.',
             'code': 'admin_identity_unresolved'},
            status=status.HTTP_403_FORBIDDEN)
    return step_up_error(request, admin_account,
                             require_totp_enrolled=True)


# ==============================================================================
# SPOT TRADING VIEWS
# ==============================================================================
class TradeOrderView(APIView):
    permission_classes = [IsAuthenticated, IsEmailVerifiedForWrite]

    def post(self, request):
        # Spot settlement is simulated (hardcoded paper prices, no
        # matching engine/reserves): mock/paper mode only. In
        # production this fails closed instead of settling invented
        # or stale-priced trades into withdrawable balance (C2).
        gate = mock_finance_gate('Spot trading')
        if gate:
            return gate
        user_id = request.data.get('user_id') or request.data.get('userId')
        symbol = str(request.data.get('symbol') or '').strip().upper()
        side = str(request.data.get('side') or '').strip().lower()
        order_type = str(request.data.get('type') or 'market').strip().lower()
        price_val = request.data.get('price')
        amount_val = request.data.get('amount')
        idempotency_key = request.data.get('idempotencyKey') or str(uuid.uuid4())

        if symbol not in SPOT_PAIRS:
            return Response(
                {'error': f'Unknown or unlisted symbol: {symbol or "(missing)"}. '
                          f'Listed pairs: {", ".join(sorted(SPOT_PAIRS))}.'},
                status=status.HTTP_400_BAD_REQUEST)
        if side not in ('buy', 'sell'):
            return Response({'error': 'Side must be buy or sell'}, status=status.HTTP_400_BAD_REQUEST)
        if order_type not in ('market', 'limit'):
            return Response({'error': 'Order type must be market or limit'}, status=status.HTTP_400_BAD_REQUEST)
        if amount_val is None:
            return Response({'error': 'Missing required order parameters'}, status=status.HTTP_400_BAD_REQUEST)

        account, error = require_own_account(request, user_id)
        if error:
            return error

        base_asset, quote_asset, market_price = SPOT_PAIRS[symbol]
        try:
            order_amount = parse_amount(amount_val)
            if order_type == 'limit':
                if price_val is None:
                    return Response({'error': 'Limit orders require a price'}, status=status.HTTP_400_BAD_REQUEST)
                order_price = parse_amount(price_val, field='price')
            else:
                order_price = market_price
        except ValueError as exc:
            return Response({'error': str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        # Asset to lock
        asset_to_lock = quote_asset if side == 'buy' else base_asset
        lock_amount = (order_amount * order_price) if side == 'buy' else order_amount

        fee_rate = VIP_TAKER_FEES[max(0, min(account.vip_level, 8))]

        try:
            with transaction.atomic():
                # Idempotent replay: same client_order_id returns the
                # original order instead of locking funds twice.
                existing = Order.objects.filter(
                    user_id=account.id,
                    client_order_id=idempotency_key).first()
                if existing is not None:
                    return Response({
                        'message': 'Order already placed (idempotent).',
                        'orderId': existing.id,
                        'status': existing.status,
                        'alreadyProcessed': True,
                    }, status=status.HTTP_200_OK)

                # 1. Check & Lock funds
                lock_funds(account, asset_to_lock, lock_amount, account_type='spot')

                # 2. Create Order
                order_status = 'closed' if order_type == 'market' else 'open'
                order = Order.objects.create(
                    user=account,
                    symbol=symbol,
                    side=side,
                    type=order_type,
                    price=order_price,
                    amount=order_amount,
                    filled=order_amount if order_type == 'market' else Decimal('0'),
                    status=order_status,
                    client_order_id=idempotency_key
                )

                # 3. If Market Order -> Settle immediately (paper)
                if order_type == 'market':
                    receive_asset = base_asset if side == 'buy' else quote_asset
                    receive_amount = order_amount if side == 'buy' else (order_amount * order_price)
                    fee_amount = receive_amount * fee_rate
                    net_receive = receive_amount - fee_amount

                    # Consume locked funds
                    consume_locked_funds(account, asset_to_lock, lock_amount, account_type='spot')

                    # Settle through double-entry ledger
                    post_ledger_transaction(
                        reference_id=f"TRD_ORDER_{order.id}",
                        transaction_type='SPOT_TRADE_SETTLEMENT',
                        description=f'Settlement for order #{order.id} ({side} {symbol})',
                        entries=[
                            {'user': account, 'account_type': 'spot', 'asset': receive_asset, 'direction': 'credit', 'amount': net_receive},
                            {'user': None, 'account_type': 'system_trading_pool', 'asset': receive_asset, 'direction': 'debit', 'amount': receive_amount},
                            {'user': None, 'account_type': 'system_fees', 'asset': receive_asset, 'direction': 'credit', 'amount': fee_amount},
                            {'user': None, 'account_type': 'system_clearing', 'asset': asset_to_lock, 'direction': 'debit', 'amount': lock_amount},
                            {'user': None, 'account_type': 'system_trading_pool', 'asset': asset_to_lock, 'direction': 'credit', 'amount': lock_amount}
                        ]
                    )

                    # Log Trade
                    Trade.objects.create(
                        order=order,
                        user=account,
                        symbol=symbol,
                        side=side,
                        price=order_price,
                        amount=order_amount,
                        fee=fee_amount,
                        fee_asset=receive_asset
                    )

            return Response({
                'message': 'Order placed successfully',
                'orderId': order.id,
                'status': 'executed' if order_type == 'market' else 'open'
            }, status=status.HTTP_200_OK)

        except InsufficientFunds:
            return Response({'error': f'Insufficient {asset_to_lock} available balance.'}, status=status.HTTP_400_BAD_REQUEST)
        except Exception as e:
            logger.error(f"Order placement error: {e}")
            return Response({'error': str(e)}, status=status.HTTP_400_BAD_REQUEST)

    def get(self, request, user_id=None):
        uid = user_id or request.query_params.get('userId')
        account, error = require_own_account(request, uid)
        if error:
            return error

        orders = Order.objects.filter(user_id=account.id).order_by('-created_at')[:50]
        data = [
            {
                'id': o.id,
                'symbol': o.symbol,
                'side': o.side,
                'type': o.type,
                'price': str(o.price),
                'amount': str(o.amount),
                'filled': str(o.filled),
                'status': o.status,
                'created_at': o.created_at.isoformat() if o.created_at else None
            }
            for o in orders
        ]
        return Response({'orders': data}, status=status.HTTP_200_OK)


class TradeOrderCancelView(APIView):
    """POST /api/trade/order/<id>/cancel -- cancel an open limit order
    and unlock its funds. Available even when mock finance is off so
    locked principal is never trapped (audit M3)."""

    permission_classes = [IsAuthenticated, IsEmailVerifiedForWrite]

    def post(self, request, order_id):
        account, error = require_own_account(
            request, request.data.get('user_id') or request.data.get('userId'))
        if error:
            return error
        try:
            with transaction.atomic():
                order = (
                    Order.objects.select_for_update()
                    .filter(id=order_id, user_id=account.id).first())
                if order is None:
                    return Response({'error': 'Order not found'}, status=status.HTTP_404_NOT_FOUND)
                if order.status != 'open' or order.type != 'limit':
                    return Response(
                        {'error': f'Order is {order.status} and cannot be cancelled.'},
                        status=status.HTTP_409_CONFLICT)
                pair = SPOT_PAIRS.get(order.symbol)
                if pair is None:
                    return Response(
                        {'error': 'Order symbol is no longer listed; '
                                  'contact support to release funds.'},
                        status=status.HTTP_409_CONFLICT)
                base_asset, quote_asset, _ = pair
                if order.side == 'buy':
                    unlock_asset = quote_asset
                    unlock_amount = (order.amount - order.filled) * order.price
                else:
                    unlock_asset = base_asset
                    unlock_amount = order.amount - order.filled
                if unlock_amount > 0:
                    unlock_funds(account, unlock_asset, unlock_amount,
                                 account_type='spot')
                order.status = 'canceled'
                order.save(update_fields=['status', 'updated_at'])
            return Response({
                'message': 'Order cancelled and funds unlocked.',
                'orderId': order.id,
                'status': 'canceled',
            }, status=status.HTTP_200_OK)
        except InsufficientFunds:
            return Response(
                {'error': 'Locked balance is inconsistent; contact support.'},
                status=status.HTTP_409_CONFLICT)


# ==============================================================================
# FUTURES TRADING VIEWS
# ==============================================================================
class FuturesOpenView(APIView):
    permission_classes = [IsAuthenticated, IsEmailVerifiedForWrite]

    def post(self, request):
        gate = mock_finance_gate('Futures trading')
        if gate:
            return gate
        user_id = request.data.get('user_id') or request.data.get('userId')
        symbol = str(request.data.get('symbol') or '').strip().upper()
        side = str(request.data.get('side') or '').strip().lower()
        margin_val = request.data.get('margin')

        if symbol not in SPOT_PAIRS:
            return Response({'error': f'Unknown or unlisted symbol: {symbol or "(missing)"}'}, status=status.HTTP_400_BAD_REQUEST)
        if side not in ('long', 'short'):
            return Response({'error': 'Side must be long or short'}, status=status.HTTP_400_BAD_REQUEST)
        if margin_val is None:
            return Response({'error': 'Missing required parameters'}, status=status.HTTP_400_BAD_REQUEST)

        account, error = require_own_account(request, user_id)
        if error:
            return error

        try:
            leverage = int(request.data.get('leverage', 10))
            margin = parse_amount(margin_val, field='margin')
            if leverage < 1 or leverage > 125:
                raise ValueError('Invalid leverage')
        except (ValueError, TypeError) as exc:
            return Response({'error': str(exc) or 'Invalid margin or leverage'}, status=status.HTTP_400_BAD_REQUEST)

        quote_asset = SPOT_PAIRS[symbol][1]
        entry_price = SPOT_PAIRS[symbol][2]
        size = margin * leverage

        margin_ratio = Decimal('1') / Decimal(str(leverage))
        buffer_val = Decimal('0.005')
        if side == 'long':
            liq_price = entry_price * (Decimal('1') - margin_ratio + buffer_val)
        else:
            liq_price = entry_price * (Decimal('1') + margin_ratio - buffer_val)

        try:
            with transaction.atomic():
                lock_funds(account, quote_asset, margin, account_type='futures')

                pos = Position.objects.create(
                    user=account,
                    symbol=symbol,
                    side=side,
                    leverage=leverage,
                    margin=margin,
                    entry_price=entry_price,
                    size=size,
                    liquidation_price=liq_price,
                    status='open'
                )

            return Response({
                'message': 'Position opened',
                'positionId': pos.id,
                'isPaperTrading': True
            }, status=status.HTTP_200_OK)

        except InsufficientFunds:
            return Response({'error': f'Insufficient {quote_asset} in Futures wallet. Transfer funds to futures.'}, status=status.HTTP_400_BAD_REQUEST)
        except Exception as e:
            return Response({'error': str(e)}, status=status.HTTP_400_BAD_REQUEST)


class FuturesPositionsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, user_id):
        account, error = require_own_account(request, user_id)
        if error:
            return error

        positions = Position.objects.filter(user_id=account.id, status='open').order_by('-created_at')
        data = [
            {
                'id': p.id,
                'symbol': p.symbol,
                'side': p.side,
                'leverage': p.leverage,
                'margin': str(p.margin),
                'entry_price': str(p.entry_price),
                'size': str(p.size),
                'liquidation_price': str(p.liquidation_price),
                'status': p.status,
                'created_at': p.created_at.isoformat() if p.created_at else None
            }
            for p in positions
        ]
        return Response({'positions': data}, status=status.HTTP_200_OK)


class FuturesCloseView(APIView):
    permission_classes = [IsAuthenticated, IsEmailVerifiedForWrite]

    def post(self, request):
        user_id = request.data.get('user_id') or request.data.get('userId')
        pos_id = request.data.get('position_id')

        account, error = require_own_account(request, user_id)
        if error:
            return error

        try:
            with transaction.atomic():
                pos = Position.objects.select_for_update().get(id=pos_id, user_id=account.id, status='open')
                current_price = get_live_price(pos.symbol) or pos.entry_price

                # Simulated PnL settles only in mock/paper mode. In
                # production closing returns the locked margin with
                # no invented profit or loss (audit M3).
                if mock_finance_enabled():
                    if pos.side == 'long':
                        pnl = ((current_price - pos.entry_price) / pos.entry_price) * pos.size
                    else:
                        pnl = ((pos.entry_price - current_price) / pos.entry_price) * pos.size
                else:
                    pnl = Decimal('0')

                pair = SPOT_PAIRS.get(pos.symbol)
                quote_asset = pair[1] if pair else 'USDT'

                # Unlock original margin
                unlock_funds(account, quote_asset, pos.margin, account_type='futures')

                # Apply PnL via Ledger
                if pnl > 0:
                    post_ledger_transaction(
                        reference_id=f"FUT_PNL_{pos.id}",
                        transaction_type='FUTURES_CLOSE_PROFIT',
                        description=f'Futures profit for pos #{pos.id}',
                        entries=[
                            {'user': account, 'account_type': 'futures', 'asset': quote_asset, 'direction': 'credit', 'amount': pnl},
                            {'user': None, 'account_type': 'system_trading_pool', 'asset': quote_asset, 'direction': 'debit', 'amount': pnl}
                        ]
                    )
                elif pnl < 0:
                    loss = abs(pnl)
                    post_ledger_transaction(
                        reference_id=f"FUT_PNL_{pos.id}",
                        transaction_type='FUTURES_CLOSE_LOSS',
                        description=f'Futures loss for pos #{pos.id}',
                        entries=[
                            {'user': account, 'account_type': 'futures', 'asset': quote_asset, 'direction': 'debit', 'amount': min(loss, pos.margin)},
                            {'user': None, 'account_type': 'system_trading_pool', 'asset': quote_asset, 'direction': 'credit', 'amount': min(loss, pos.margin)}
                        ]
                    )

                pos.status = 'closed'
                pos.save()

            return Response({
                'message': 'Position closed successfully',
                'closePrice': str(current_price),
                'pnl': str(pnl)
            }, status=status.HTTP_200_OK)

        except Position.DoesNotExist:
            return Response({'error': 'Position not found or already closed'}, status=status.HTTP_404_NOT_FOUND)
        except Exception as e:
            return Response({'error': str(e)}, status=status.HTTP_400_BAD_REQUEST)


# ==============================================================================
# OPTIONS TRADING VIEWS
# ==============================================================================
class OptionsChainView(APIView):
    """Live BTC/ETH options chain for display (OKX, Deribit
    fallback). Read-only market data; options trading/settlement
    does not exist on Goaling, so OptionsTradeView stays gated."""
    permission_classes = [AllowAny]  # public, read-only market data

    def get(self, request, symbol):
        from .options_chain import (
            OptionsChainUnavailable, SUPPORTED, get_options_chain)
        symbol = symbol.upper()
        if symbol not in SUPPORTED:
            return Response(
                {'error': 'Options chain is available for BTCUSDT '
                          'and ETHUSDT only.'},
                status=status.HTTP_400_BAD_REQUEST)
        try:
            payload = get_options_chain(symbol)
        except OptionsChainUnavailable as exc:
            return Response(
                {'error': str(exc),
                 'code': 'options_chain_unavailable'},
                status=status.HTTP_503_SERVICE_UNAVAILABLE)
        return Response(payload, status=status.HTTP_200_OK)


class OptionsTradeView(APIView):
    permission_classes = [IsAuthenticated, IsEmailVerifiedForWrite]

    def post(self, request):
        # Options debit real balance at a fixed simulated premium
        # with no exercise/expiry settlement: mock mode only (M3).
        gate = mock_finance_gate('Options trading')
        if gate:
            return gate
        user_id = request.data.get('user_id') or request.data.get('userId')
        symbol = str(request.data.get('symbol') or '').strip().upper()
        opt_type = str(request.data.get('type') or 'call').strip().lower()
        strike_price_val = request.data.get('strike_price')
        size_val = request.data.get('size')

        if symbol not in SPOT_PAIRS:
            return Response({'error': f'Unknown or unlisted symbol: {symbol or "(missing)"}'}, status=status.HTTP_400_BAD_REQUEST)
        if opt_type not in ('call', 'put'):
            return Response({'error': 'Option type must be call or put'}, status=status.HTTP_400_BAD_REQUEST)

        account, error = require_own_account(request, user_id)
        if error:
            return error

        try:
            strike_price = parse_amount(strike_price_val, field='strike price')
            size = parse_amount(size_val, field='size')
            premium = Decimal('50.00') * size
        except ValueError as exc:
            return Response({'error': str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        try:
            with transaction.atomic():
                post_ledger_transaction(
                    reference_id=f"OPT_{uuid.uuid4().hex[:12]}",
                    transaction_type='OPTION_BUY_PREMIUM',
                    description=f'Bought {size} {opt_type.upper()} on {symbol} @ strike {strike_price}',
                    entries=[
                        {'user': account, 'account_type': 'spot', 'asset': 'USDT', 'direction': 'debit', 'amount': premium},
                        {'user': None, 'account_type': 'system_fees', 'asset': 'USDT', 'direction': 'credit', 'amount': premium}
                    ]
                )
                pos = OptionPosition.objects.create(
                    user=account,
                    symbol=symbol,
                    type=opt_type,
                    side='buy',
                    strike_price=strike_price,
                    premium_paid=premium,
                    size=size,
                    expiry_date=timezone.now() + timedelta(days=7),
                    status='open'
                )

            return Response({'message': 'Option purchased successfully', 'positionId': pos.id}, status=status.HTTP_200_OK)
        except InsufficientFunds:
            return Response({'error': 'Insufficient USDT balance for option premium'}, status=status.HTTP_400_BAD_REQUEST)
        except Exception as e:
            return Response({'error': str(e)}, status=status.HTTP_400_BAD_REQUEST)


class OptionsPositionsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, user_id):
        account, error = require_own_account(request, user_id)
        if error:
            return error

        positions = OptionPosition.objects.filter(user_id=account.id, status='open').order_by('-created_at')
        data = [
            {
                'id': p.id,
                'symbol': p.symbol,
                'type': p.type,
                'strike_price': str(p.strike_price),
                'premium_paid': str(p.premium_paid),
                'size': str(p.size),
                'expiry_date': p.expiry_date.isoformat() if p.expiry_date else None,
                'status': p.status
            }
            for p in positions
        ]
        return Response({'positions': data}, status=status.HTTP_200_OK)


# ==============================================================================
# P2P MARKETPLACE VIEWS
# ==============================================================================
class P2PSeedView(APIView):
    permission_classes = [IsGoalignAdmin, IsEmailVerified]

    def post(self, request):
        if not mock_finance_enabled():
            return Response({'error': 'Mock seeding is disabled.'}, status=status.HTTP_403_FORBIDDEN)
        if P2PAd.objects.count() > 0:
            return Response({'message': 'P2P ads already exist'}, status=status.HTTP_200_OK)

        merchant = GoalignAccount.objects.first()
        if not merchant:
            return Response({'error': 'No users available for merchant creation'}, status=status.HTTP_400_BAD_REQUEST)

        mock_ads = [
            {'type': 'sell', 'asset': 'USDT', 'fiat': 'USD', 'price': Decimal('1.01'), 'available': Decimal('15000'), 'min': Decimal('100'), 'max': Decimal('5000'), 'methods': ['Bank Transfer', 'Zelle']},
            {'type': 'sell', 'asset': 'USDT', 'fiat': 'USD', 'price': Decimal('1.02'), 'available': Decimal('5000'), 'min': Decimal('50'), 'max': Decimal('2000'), 'methods': ['PayPal', 'Venmo']},
            {'type': 'buy', 'asset': 'USDT', 'fiat': 'USD', 'price': Decimal('0.99'), 'available': Decimal('50000'), 'min': Decimal('500'), 'max': Decimal('20000'), 'methods': ['Bank Transfer', 'Cash App']},
        ]
        with transaction.atomic():
            # Paper-fund the seed merchant so escrow locks on sell
            # ads can actually be satisfied in mock mode.
            if not Balance.objects.filter(
                    user_id=merchant.id, asset='USDT',
                    account_type='spot', available__gte=Decimal('20000')).exists():
                post_ledger_transaction(
                    reference_id=f'P2P_SEED_FUND_{merchant.id}',
                    transaction_type='MOCK_DEPOSIT',
                    description='Paper funding for seeded P2P merchant',
                    entries=[
                        {'user': merchant, 'account_type': 'spot', 'asset': 'USDT', 'direction': 'credit', 'amount': Decimal('100000')},
                        {'user': None, 'account_type': 'system_deposits', 'asset': 'USDT', 'direction': 'debit', 'amount': Decimal('100000')},
                    ],
                )
            for ad_data in mock_ads:
                P2PAd.objects.create(
                    user=merchant,
                    type=ad_data['type'],
                    asset=ad_data['asset'],
                    fiat=ad_data['fiat'],
                    price=ad_data['price'],
                    total_amount=ad_data['available'],
                    available_amount=ad_data['available'],
                    min_limit=ad_data['min'],
                    max_limit=ad_data['max'],
                    payment_methods=ad_data['methods'],
                    status='active'
                )
        return Response({'message': 'P2P mock ads seeded successfully'}, status=status.HTTP_200_OK)


def _serialize_p2p_ad(a):
    return {
        'id': a.id,
        'type': a.type,
        'asset': a.asset,
        'fiat': a.fiat,
        'price': str(a.price),
        'available_amount': str(a.available_amount),
        'min_limit': str(a.min_limit),
        'max_limit': str(a.max_limit),
        'payment_methods': a.payment_methods,
        # Never leak the merchant's email on the public ad list.
        'merchant_name': a.user.display_name or f'Merchant #{a.user_id}',
    }


class P2PAdsView(APIView):
    # GET is public read-only market data; POST (create ad) requires
    # auth + verified email and is mock-gated like order creation.
    permission_classes = [IsEmailVerifiedForWrite]

    def get(self, request):
        ad_type = request.query_params.get('type')
        asset = request.query_params.get('asset')
        fiat = request.query_params.get('fiat')

        qs = P2PAd.objects.filter(status='active').select_related('user').order_by('price')
        if ad_type:
            qs = qs.filter(type=ad_type)
        if asset:
            qs = qs.filter(asset=asset.upper())
        if fiat:
            qs = qs.filter(fiat=fiat.upper())

        return Response({'ads': [_serialize_p2p_ad(a) for a in qs]}, status=status.HTTP_200_OK)

    def post(self, request):
        if not request.user or not request.user.is_authenticated:
            return Response({'error': 'Authentication required.'}, status=status.HTTP_401_UNAUTHORIZED)
        gate = mock_finance_gate('P2P trading')
        if gate:
            return gate
        account, error = require_own_account(
            request, request.data.get('user_id') or request.data.get('userId'))
        if error:
            return error
        ad_type = str(request.data.get('type') or '').strip().lower()
        asset = str(request.data.get('asset') or 'USDT').strip().upper()
        fiat = str(request.data.get('fiat') or 'USD').strip().upper()
        methods = request.data.get('methods') or request.data.get('payment_methods') or []
        if ad_type not in ('buy', 'sell'):
            return Response({'error': 'Ad type must be buy or sell'}, status=status.HTTP_400_BAD_REQUEST)
        if asset not in ('USDT', 'BTC', 'ETH', 'BNB', 'USDC'):
            return Response({'error': f'Unsupported P2P asset: {asset}'}, status=status.HTTP_400_BAD_REQUEST)
        if not isinstance(methods, list) or not methods or len(methods) > 5:
            return Response({'error': 'Provide 1-5 payment methods'}, status=status.HTTP_400_BAD_REQUEST)
        methods = [str(m).strip()[:100] for m in methods if str(m).strip()]
        if not methods:
            return Response({'error': 'Provide 1-5 payment methods'}, status=status.HTTP_400_BAD_REQUEST)
        try:
            price = parse_amount(request.data.get('price'), field='price')
            total = parse_amount(
                request.data.get('available') or request.data.get('total_amount'),
                field='available amount')
            min_limit = parse_amount(
                request.data.get('min') or request.data.get('min_limit'),
                field='minimum limit')
            max_limit = parse_amount(
                request.data.get('max') or request.data.get('max_limit'),
                field='maximum limit')
        except ValueError as exc:
            return Response({'error': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        if min_limit > max_limit:
            return Response({'error': 'Minimum limit cannot exceed maximum limit'}, status=status.HTTP_400_BAD_REQUEST)
        ad = P2PAd.objects.create(
            user=account, type=ad_type, asset=asset, fiat=fiat,
            price=price, total_amount=total, available_amount=total,
            min_limit=min_limit, max_limit=max_limit,
            payment_methods=methods, status='active')
        return Response({'message': 'Ad posted successfully', 'ad': _serialize_p2p_ad(ad)},
                        status=status.HTTP_201_CREATED)


class P2POrderView(APIView):
    """P2P orders with real escrow (audit M2).

    Creation locks the seller's crypto (available -> locked) and
    decrements the ad; admin release consumes the lock and credits
    the buyer, admin refund unlocks back to the seller. Creation is
    additionally mock-gated until a user-facing paid/release/dispute
    flow exists -- today every order needs admin arbitration.
    """

    permission_classes = [IsAuthenticated, IsEmailVerifiedForWrite]

    def post(self, request):
        gate = mock_finance_gate('P2P trading')
        if gate:
            return gate
        user_id = request.data.get('user_id') or request.data.get('userId')
        ad_id = request.data.get('ad_id') or request.data.get('adId')
        crypto_amount_val = (
            request.data.get('crypto_amount')
            if request.data.get('crypto_amount') is not None
            else request.data.get('cryptoAmount'))
        payment_method = str(
            request.data.get('payment_method')
            or request.data.get('paymentMethod')
            or request.data.get('method') or 'Bank Transfer').strip()

        account, error = require_own_account(request, user_id)
        if error:
            return error
        try:
            crypto_amount = parse_amount(crypto_amount_val, field='crypto amount')
        except ValueError as exc:
            return Response({'error': str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        try:
            with transaction.atomic():
                ad = (
                    P2PAd.objects.select_for_update()
                    .filter(id=ad_id, status='active').first())
                if ad is None:
                    return Response({'error': 'Ad not found or inactive'}, status=status.HTTP_404_NOT_FOUND)
                if ad.user_id == account.id:
                    return Response({'error': 'You cannot trade against your own ad.'}, status=status.HTTP_400_BAD_REQUEST)
                fiat_amount = (crypto_amount * ad.price).quantize(Decimal('0.00000001'))
                if fiat_amount < ad.min_limit or fiat_amount > ad.max_limit:
                    return Response(
                        {'error': f'Order value must be between {ad.min_limit} '
                                  f'and {ad.max_limit} {ad.fiat}.'},
                        status=status.HTTP_400_BAD_REQUEST)
                if crypto_amount > ad.available_amount:
                    return Response({'error': 'Amount exceeds the ad available amount.'}, status=status.HTTP_400_BAD_REQUEST)
                if ad.payment_methods and payment_method not in ad.payment_methods:
                    return Response(
                        {'error': f'Payment method must be one of: '
                                  f'{", ".join(ad.payment_methods)}.'},
                        status=status.HTTP_400_BAD_REQUEST)
                buyer = account if ad.type == 'sell' else ad.user
                seller = ad.user if ad.type == 'sell' else account
                # Escrow: lock the seller's crypto before the order
                # exists. InsufficientFunds aborts the whole order.
                lock_funds(seller, ad.asset, crypto_amount, account_type='spot')
                ad.available_amount -= crypto_amount
                ad.save(update_fields=['available_amount', 'updated_at'])
                order = P2POrder.objects.create(
                    ad=ad,
                    buyer=buyer,
                    seller=seller,
                    asset=ad.asset,
                    fiat=ad.fiat,
                    crypto_amount=crypto_amount,
                    fiat_amount=fiat_amount,
                    price=ad.price,
                    status='pending',
                    payment_method=payment_method,
                    escrow_locked=True,
                )
        except InsufficientFunds:
            return Response(
                {'error': 'Seller has insufficient available balance for escrow.'},
                status=status.HTTP_400_BAD_REQUEST)
        return Response({'message': 'P2P Order initiated', 'orderId': order.id, 'status': 'pending'}, status=status.HTTP_200_OK)

    def get(self, request, user_id):
        account, error = require_own_account(request, user_id)
        if error:
            return error

        orders = P2POrder.objects.filter(
            Q(buyer_id=account.id) | Q(seller_id=account.id)
        ).order_by('-created_at')[:50]
        data = [
            {
                'id': o.id,
                'asset': o.asset,
                'fiat': o.fiat,
                'crypto_amount': str(o.crypto_amount),
                'fiat_amount': str(o.fiat_amount),
                'price': str(o.price),
                'status': o.status,
                'payment_method': o.payment_method,
                'escrow_locked': o.escrow_locked,
                'role': 'buyer' if o.buyer_id == account.id else 'seller',
                'created_at': o.created_at.isoformat() if o.created_at else None
            }
            for o in orders
        ]
        return Response({'orders': data}, status=status.HTTP_200_OK)


# ==============================================================================
# COPY TRADING VIEWS
# ==============================================================================
class CopyTradingMastersView(APIView):
    permission_classes = [AllowAny]  # public, read-only market data

    def get(self, request):
        # Hardcoded masters/ROI are simulated marketing data; do not
        # present them as real in production (audit M3).
        gate = mock_finance_gate('Copy trading')
        if gate:
            return gate
        return Response({'masters': COPY_MASTERS}, status=status.HTTP_200_OK)


class CopyTradingAllocationsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, user_id):
        account, error = require_own_account(request, user_id)
        if error:
            return error

        allocs = CopyAllocation.objects.filter(user_id=account.id, status='active')
        data = [
            {
                'id': a.id,
                'master_name': a.master_name,
                'allocated_amount': str(a.allocated_amount),
                'current_value': str(a.current_value),
                'status': a.status
            }
            for a in allocs
        ]
        return Response({'allocations': data}, status=status.HTTP_200_OK)


class CopyTradingCopyView(APIView):
    permission_classes = [IsAuthenticated, IsEmailVerifiedForWrite]

    def post(self, request):
        gate = mock_finance_gate('Copy trading')
        if gate:
            return gate
        user_id = request.data.get('user_id') or request.data.get('userId')
        master_name = str(request.data.get('master_name') or '').strip()
        amount_val = request.data.get('amount')

        if master_name not in {m['name'] for m in COPY_MASTERS}:
            return Response({'error': 'Unknown master trader'}, status=status.HTTP_400_BAD_REQUEST)

        account, error = require_own_account(request, user_id)
        if error:
            return error

        try:
            amount = parse_amount(amount_val)
        except ValueError as exc:
            return Response({'error': str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        try:
            with transaction.atomic():
                lock_funds(account, 'USDT', amount, account_type='spot')
                alloc = CopyAllocation.objects.create(
                    user=account,
                    master_name=master_name,
                    allocated_amount=amount,
                    current_value=amount,
                    status='active'
                )
            return Response({'message': f'Now copying {master_name}', 'allocationId': alloc.id}, status=status.HTTP_200_OK)
        except InsufficientFunds:
            return Response({'error': 'Insufficient USDT in spot balance'}, status=status.HTTP_400_BAD_REQUEST)


class CopyTradingStopView(APIView):
    permission_classes = [IsAuthenticated, IsEmailVerifiedForWrite]

    def post(self, request):
        # Stopping returns locked principal; always available.
        user_id = request.data.get('user_id') or request.data.get('userId')
        alloc_id = request.data.get('allocation_id')

        account, error = require_own_account(request, user_id)
        if error:
            return error

        try:
            with transaction.atomic():
                alloc = CopyAllocation.objects.select_for_update().get(id=alloc_id, user_id=account.id, status='active')
                unlock_funds(account, 'USDT', alloc.allocated_amount, account_type='spot')
                alloc.status = 'stopped'
                alloc.save()
            return Response({'message': 'Stopped copying master trader'}, status=status.HTTP_200_OK)
        except CopyAllocation.DoesNotExist:
            return Response({'error': 'Allocation not found or already stopped'}, status=status.HTTP_404_NOT_FOUND)


# ==============================================================================
# EARN & STAKING VIEWS
# ==============================================================================
def _serialize_stake(stake):
    return {
        'id': stake.id,
        'asset': stake.asset,
        'amount': str(stake.amount),
        'apy': str(capped_apy(stake.apy)),
        'status': stake.status,
        'product_type': stake.product_type,
        'plan_id': stake.plan_id,
        'maturity_at': stake.maturity_at.isoformat() if stake.maturity_at else None,
        'earned': f'{accrued_yield(stake):.8f}' if stake.status == 'active' else '0.00000000',
        'created_at': stake.created_at.isoformat() if stake.created_at else None,
    }


def _redeem_stake(account, stake_id, product_types):
    """Redeem an own active stake of one of ``product_types``.

    Principal always unlocks. Yield (principal x capped APY x
    elapsed, accrual stops at maturity) is credited through the
    double-entry ledger and only in mock/paper mode -- in production
    there is no reserve backing it, so earned is 0 (audit C3/H6).
    Maturity is enforced: locked-term stakes cannot redeem early.
    Returns (response_data, error_response).
    """
    try:
        with transaction.atomic():
            stake = (
                Stake.objects.select_for_update()
                .filter(id=stake_id, user_id=account.id, status='active',
                        product_type__in=product_types)
                .first())
            if stake is None:
                return None, Response(
                    {'error': 'Stake not found, already redeemed, or '
                              'belongs to a different product.'},
                    status=status.HTTP_404_NOT_FOUND)
            now = timezone.now()
            if stake.maturity_at and now < stake.maturity_at:
                return None, Response(
                    {'error': f'Stake is locked until '
                              f'{stake.maturity_at.isoformat()}.',
                     'code': 'stake_locked',
                     'maturity_at': stake.maturity_at.isoformat()},
                    status=status.HTTP_409_CONFLICT)
            principal = Decimal(str(stake.amount))
            earned = accrued_yield(stake, now) if mock_finance_enabled() else Decimal('0')
            unlock_funds(account, stake.asset, principal, account_type='spot')
            if earned > 0:
                post_ledger_transaction(
                    reference_id=f'STAKE_YIELD_{stake.id}',
                    transaction_type='STAKE_YIELD',
                    description=f'Yield for stake #{stake.id} ({stake.product_type or "legacy"})',
                    entries=[
                        {'user': account, 'account_type': 'spot', 'asset': stake.asset, 'direction': 'credit', 'amount': earned},
                        {'user': None, 'account_type': 'system_yield', 'asset': stake.asset, 'direction': 'debit', 'amount': earned},
                    ],
                )
            stake.status = 'redeemed'
            stake.redeemed_at = now
            stake.save(update_fields=['status', 'redeemed_at'])
    except InsufficientFunds:
        return None, Response(
            {'error': 'Locked balance is inconsistent; contact support.'},
            status=status.HTTP_409_CONFLICT)
    return {
        'message': 'Redeemed successfully',
        'principal': str(principal),
        'earned': f'{earned:.8f}',
    }, None


class EarnSubscribeView(APIView):
    permission_classes = [IsAuthenticated, IsEmailVerifiedForWrite]

    def post(self, request):
        gate = mock_finance_gate('Earn')
        if gate:
            return gate
        user_id = request.data.get('user_id') or request.data.get('userId')
        asset = str(request.data.get('asset') or 'USDT').strip().upper()
        amount_val = request.data.get('amount')
        # NOTE: any client-supplied `apy` is ignored. The rate comes
        # from the server-side plan for the asset/term only (C3).
        term_raw = request.data.get('duration_days',
                                    request.data.get('term_days', 0))

        plan = EARN_PLANS.get(asset)
        if plan is None:
            return Response(
                {'error': f'No earn plan for {asset}. '
                          f'Available: {", ".join(sorted(EARN_PLANS))}.'},
                status=status.HTTP_400_BAD_REQUEST)
        try:
            term_days = int(term_raw)
        except (TypeError, ValueError):
            return Response({'error': 'Invalid duration'}, status=status.HTTP_400_BAD_REQUEST)
        if term_days not in EARN_TERMS:
            return Response(
                {'error': f'Duration must be one of: '
                          f'{", ".join(str(d) for d in sorted(EARN_TERMS))} days.'},
                status=status.HTTP_400_BAD_REQUEST)

        account, error = require_own_account(request, user_id)
        if error:
            return error

        try:
            amount = parse_amount(amount_val)
        except ValueError as exc:
            return Response({'error': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        if amount < plan['min']:
            return Response(
                {'error': f"Minimum stake is {plan['min']} {asset}."},
                status=status.HTTP_400_BAD_REQUEST)

        apy = capped_apy(plan['apy'] + EARN_TERMS[term_days])
        maturity_at = (
            timezone.now() + timedelta(days=term_days)) if term_days else None
        try:
            with transaction.atomic():
                lock_funds(account, asset, amount, account_type='spot')
                stake = Stake.objects.create(
                    user=account,
                    asset=asset,
                    amount=amount,
                    apy=apy,
                    status='active',
                    product_type=Stake.PRODUCT_EARN,
                    maturity_at=maturity_at,
                )
            return Response({
                'message': 'Staked successfully',
                'stakeId': stake.id,
                'apy': str(apy),
                'maturity_at': maturity_at.isoformat() if maturity_at else None,
            }, status=status.HTTP_200_OK)
        except InsufficientFunds:
            return Response({'error': f'Insufficient {asset} available in spot wallet'}, status=status.HTTP_400_BAD_REQUEST)


class EarnSubscriptionsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, user_id):
        account, error = require_own_account(request, user_id)
        if error:
            return error

        stakes = Stake.objects.filter(
            user_id=account.id, status='active',
            product_type__in=(Stake.PRODUCT_EARN, '')).order_by('-created_at')
        return Response(
            {'subscriptions': [_serialize_stake(s) for s in stakes]},
            status=status.HTTP_200_OK)


class EarnRedeemView(APIView):
    permission_classes = [IsAuthenticated, IsEmailVerifiedForWrite]

    def post(self, request):
        user_id = request.data.get('user_id') or request.data.get('userId')
        stake_id = request.data.get('stake_id')
        account, error = require_own_account(request, user_id)
        if error:
            return error
        data, error_response = _redeem_stake(
            account, stake_id, (Stake.PRODUCT_EARN, ''))
        if error_response:
            return error_response
        return Response(data, status=status.HTTP_200_OK)


# ==============================================================================
# INVEST / QUANTIFY VIEWS
# ==============================================================================
class InvestQuantifyPlansView(APIView):
    permission_classes = [AllowAny]  # public, read-only market data

    def get(self, request):
        gate = mock_finance_gate('Invest')
        if gate:
            return gate
        return Response({'plans': QUANTIFY_PLANS}, status=status.HTTP_200_OK)


class InvestQuantifyBuyView(APIView):
    permission_classes = [IsAuthenticated, IsEmailVerifiedForWrite]

    def post(self, request):
        gate = mock_finance_gate('Invest')
        if gate:
            return gate
        user_id = request.data.get('user_id') or request.data.get('userId')
        plan_id = request.data.get('planId', request.data.get('plan_id'))
        amount_val = request.data.get('amount')

        if plan_id is None or amount_val is None:
            return Response({'error': 'Missing parameters'}, status=status.HTTP_400_BAD_REQUEST)

        account, error = require_own_account(request, user_id)
        if error:
            return error

        try:
            plan = next((p for p in QUANTIFY_PLANS if p['id'] == int(plan_id)), None)
        except (TypeError, ValueError):
            plan = None
        if not plan:
            return Response({'error': 'Plan not found'}, status=status.HTTP_404_NOT_FOUND)

        try:
            purchase_amount = parse_amount(amount_val)
        except ValueError as exc:
            return Response({'error': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        if purchase_amount < Decimal(str(plan['min'])) or purchase_amount > Decimal(str(plan['max'])):
            return Response({'error': f"Amount must be between {plan['min']} and {plan['max']} USDT"}, status=status.HTTP_400_BAD_REQUEST)

        # Advertised daily rates annualize far above the sane cap;
        # stored APY is capped (see products.QUANTIFY_PLANS note).
        annual_apy = capped_apy(
            (Decimal(str(plan['dailyInterest'])) * Decimal('365')) / Decimal('100'))
        maturity_at = timezone.now() + timedelta(days=plan['days'])

        try:
            with transaction.atomic():
                lock_funds(account, 'USDT', purchase_amount, account_type='spot')
                stake = Stake.objects.create(
                    user=account,
                    asset='USDT',
                    amount=purchase_amount,
                    apy=annual_apy,
                    status='active',
                    product_type=Stake.PRODUCT_INVEST_QUANTIFY,
                    plan_id=plan['id'],
                    maturity_at=maturity_at,
                )
            return Response({
                'message': f"Successfully purchased {plan['title']}",
                'stakeId': stake.id,
                'apy': str(annual_apy),
                'maturity_at': maturity_at.isoformat(),
            }, status=status.HTTP_200_OK)
        except InsufficientFunds:
            return Response({'error': 'Insufficient USDT balance'}, status=status.HTTP_400_BAD_REQUEST)


class InvestPledgesView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, user_id):
        account, error = require_own_account(request, user_id)
        if error:
            return error

        stakes = Stake.objects.filter(
            user_id=account.id, status='active',
            product_type__in=(
                Stake.PRODUCT_INVEST_PLEDGE,
                Stake.PRODUCT_INVEST_QUANTIFY)).order_by('-created_at')
        pledges_data = []
        for s in stakes:
            row = _serialize_stake(s)
            row['user_id'] = s.user_id
            pledges_data.append(row)
        return Response({'pledges': pledges_data}, status=status.HTTP_200_OK)


class InvestPledgeView(APIView):
    permission_classes = [IsAuthenticated, IsEmailVerifiedForWrite]

    def post(self, request):
        gate = mock_finance_gate('Invest')
        if gate:
            return gate
        user_id = request.data.get('user_id') or request.data.get('userId')
        asset = str(request.data.get('asset') or 'USDT').strip().upper()
        amount_val = request.data.get('amount')

        if asset not in PLEDGE_RATES:
            return Response(
                {'error': f'No pledge plan for {asset}. '
                          f'Available: {", ".join(sorted(PLEDGE_RATES))}.'},
                status=status.HTTP_400_BAD_REQUEST)
        if amount_val is None:
            return Response({'error': 'Invalid parameters'}, status=status.HTTP_400_BAD_REQUEST)

        account, error = require_own_account(request, user_id)
        if error:
            return error

        try:
            pledge_amount = parse_amount(amount_val)
        except ValueError as exc:
            return Response({'error': str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        apy = capped_apy(PLEDGE_RATES[asset])

        try:
            with transaction.atomic():
                lock_funds(account, asset, pledge_amount, account_type='spot')
                stake = Stake.objects.create(
                    user=account,
                    asset=asset,
                    amount=pledge_amount,
                    apy=apy,
                    status='active',
                    product_type=Stake.PRODUCT_INVEST_PLEDGE,
                )
            return Response({
                'message': 'Pledged successfully',
                'stakeId': stake.id,
                'apy': str(apy),
            }, status=status.HTTP_200_OK)
        except InsufficientFunds:
            return Response({'error': f'Insufficient {asset} in Spot wallet to pledge'}, status=status.HTTP_400_BAD_REQUEST)


class InvestRedeemView(APIView):
    permission_classes = [IsAuthenticated, IsEmailVerifiedForWrite]

    def post(self, request):
        user_id = request.data.get('user_id') or request.data.get('userId')
        stake_id = request.data.get('stake_id')

        if not stake_id:
            return Response({'error': 'Missing parameters'}, status=status.HTTP_400_BAD_REQUEST)

        account, error = require_own_account(request, user_id)
        if error:
            return error

        # Only invest-product stakes redeem here; an earn stake
        # (or legacy row) cannot be cashed out through invest (C3).
        data, error_response = _redeem_stake(
            account, stake_id,
            (Stake.PRODUCT_INVEST_PLEDGE, Stake.PRODUCT_INVEST_QUANTIFY))
        if error_response:
            return error_response
        return Response(data, status=status.HTTP_200_OK)


# ==============================================================================
# KYC & VIP VIEWS
# ==============================================================================
class KYCStatusView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, user_id):
        account, error = require_own_account(request, user_id)
        if error:
            return error
        return Response({'status': account.kyc_status}, status=status.HTTP_200_OK)


# KYC document: raster image data URL only (no SVG/HTML, which
# would be stored XSS in the admin review), decoded size capped
# at the same 5MB the client enforces, magic bytes must match the
# declared MIME type.
KYC_MAX_DOCUMENT_BYTES = 5 * 1024 * 1024
_KYC_IMAGE_MAGIC = {
    'image/png': (b'\x89PNG\r\n\x1a\n',),
    'image/jpeg': (b'\xff\xd8\xff',),
    'image/gif': (b'GIF87a', b'GIF89a'),
    'image/webp': (b'RIFF',),  # + 'WEBP' at offset 8, checked below
}
_KYC_NAME_RE = re.compile(r"^[^\W\d_]+(?:[ .'-]+[^\W\d_]+)*\.?$", re.UNICODE)
KYC_ID_TYPES = ('Passport', "Driver's License", 'National ID Card',
                'ID Card')


def _validate_kyc_submission(data):
    """Return (cleaned dict, error message). No fake defaults:
    every field must be supplied and plausible."""
    full_name = str(
        data.get('full_name') or data.get('fullName') or '').strip()
    full_name = re.sub(r'\s+', ' ', full_name)
    if (len(full_name) < 3 or len(full_name) > 100
            or not _KYC_NAME_RE.match(full_name)):
        return None, (
            'Enter your full legal name (letters, spaces, hyphens '
            'and apostrophes only).')
    dob_raw = str(
        data.get('date_of_birth') or data.get('dob') or '').strip()
    try:
        dob = date.fromisoformat(dob_raw)
    except ValueError:
        return None, 'Enter a valid date of birth (YYYY-MM-DD).'
    today = date.today()
    age = today.year - dob.year - (
        (today.month, today.day) < (dob.month, dob.day))
    if dob >= today or age < 18 or age > 120:
        return None, (
            'You must be at least 18 years old to complete KYC.')
    address = str(data.get('address') or '').strip()
    if len(address) < 8 or len(address) > 500:
        return None, 'Enter your full residential address.'
    id_type = str(
        data.get('id_type') or data.get('idType') or 'ID Card').strip()
    if id_type not in KYC_ID_TYPES:
        return None, 'Choose a valid ID document type.'
    id_doc = data.get('id_document') or data.get('idDocument')
    if not isinstance(id_doc, str) or not id_doc.startswith('data:'):
        return None, 'Upload a photo of your ID document.'
    header, sep, payload = id_doc.partition(',')
    if not sep or not header.lower().endswith(';base64'):
        return None, 'ID document must be an uploaded image.'
    mime = header[5:-7].strip().lower()
    if mime not in _KYC_IMAGE_MAGIC:
        return None, (
            'ID document must be a PNG, JPEG, GIF or WebP image.')
    try:
        raw = base64.b64decode(payload, validate=True)
    except (binascii.Error, ValueError):
        return None, 'ID document image is corrupted. Re-upload it.'
    if not raw or len(raw) > KYC_MAX_DOCUMENT_BYTES:
        return None, 'ID document image must be at most 5MB.'
    if mime == 'image/webp':
        magic_ok = raw[:4] == b'RIFF' and raw[8:12] == b'WEBP'
    else:
        magic_ok = any(
            raw.startswith(magic) for magic in _KYC_IMAGE_MAGIC[mime])
    if not magic_ok:
        return None, (
            'ID document content does not match its image type.')
    return {
        'full_name': full_name,
        'date_of_birth': dob,
        'address': address,
        'id_type': id_type,
        'id_document_base64': id_doc,
    }, None


class KYCRequestView(APIView):
    permission_classes = [IsAuthenticated, IsEmailVerifiedForWrite]

    def post(self, request):
        user_id = request.data.get('user_id') or request.data.get('userId')
        account, error = require_own_account(request, user_id)
        if error:
            return error
        if account.kyc_status == 'verified':
            return Response(
                {'error': 'Your identity is already verified.'},
                status=status.HTTP_409_CONFLICT)
        cleaned, validation_error = _validate_kyc_submission(
            request.data)
        if validation_error:
            return Response(
                {'error': validation_error},
                status=status.HTTP_400_BAD_REQUEST)

        with transaction.atomic():
            KYCApplication.objects.update_or_create(
                user=account, defaults=cleaned)
            account.kyc_status = 'pending'
            account.save(update_fields=['kyc_status', 'updated_at'])

        return Response({'message': 'KYC submission received and is under review', 'status': 'pending'}, status=status.HTTP_200_OK)


class VipPurchaseThrottle(UserRateThrottle):
    # Reuses the existing per-user credential budget (10/min); safe
    # password guesses are also lockout-counted per account.
    scope = 'two_factor'


class VIPStatusView(APIView):
    """GET /api/vip/status/<user_id>: level, fee, packages, limits,
    expiry, USDT spot balance, safe-password state, referral code
    and Mine stats. Legacy vip_level/taker_fee_rate fields kept."""

    permission_classes = [IsAuthenticated]

    def get(self, request, user_id):
        account, error = require_own_account(request, user_id)
        if error:
            return error
        return Response(vip_status_payload(account),
                        status=status.HTTP_200_OK)


def _activation_payload(activation):
    return {
        'id': activation.id,
        'level': activation.level,
        'price_usdt': str(activation.price_usdt),
        'daily_transfer_limit': str(activation.daily_transfer_limit),
        'monthly_transfer_limit': str(activation.monthly_transfer_limit),
        'validity_days': activation.validity_days,
        'status': activation.status,
        'activated_at': activation.activated_at.isoformat(),
        'expires_at': activation.expires_at.isoformat(),
    }


class VIPUpgradeView(APIView):
    """POST /api/vip/upgrade {target_level, safe_password,
    idempotency_key}. Pays the full package price from the USDT spot
    balance in one atomic ledger debit, sets the VIP level and expiry
    (now + validity days). Buying below the current active level is
    blocked; same/higher replaces the level and resets validity.
    A retry with the same idempotency key returns the original
    activation and never charges twice."""

    permission_classes = [IsAuthenticated, IsEmailVerifiedForWrite]
    throttle_classes = [VipPurchaseThrottle]

    def post(self, request):
        user_id = request.data.get('user_id') or request.data.get('userId')
        account, error = require_own_account(request, user_id)
        if error:
            return error
        try:
            target_level = int(request.data.get(
                'target_level', request.data.get('level')))
        except (TypeError, ValueError):
            return Response({'error': 'Choose a VIP package.'},
                            status=status.HTTP_400_BAD_REQUEST)
        if target_level not in VIP_PACKAGES:
            return Response({'error': 'Choose a VIP package from V1 to V8.'},
                            status=status.HTTP_400_BAD_REQUEST)
        idempotency_key = str(
            request.data.get('idempotency_key')
            or request.data.get('idempotencyKey') or '').strip()
        if not idempotency_key or len(idempotency_key) > 255:
            return Response(
                {'error': 'Missing idempotency key. Reload and try again.'},
                status=status.HTTP_400_BAD_REQUEST)

        account = apply_vip_expiry(account)
        profile = ensure_member_profile(account)

        existing = VipActivation.objects.filter(
            account=account, idempotency_key=idempotency_key).first()
        if existing is not None:
            if existing.level != target_level:
                return Response(
                    {'error': 'This purchase key was already used for a '
                              'different package.'},
                    status=status.HTTP_409_CONFLICT)
            return Response({
                'message': f'VIP{existing.level} is already active.',
                'already_processed': True,
                'activation': _activation_payload(existing),
                **vip_status_payload(account),
            }, status=status.HTTP_200_OK)

        current_level = max(0, min(int(account.vip_level or 0), 8))
        if target_level < current_level:
            return Response(
                {'error': f'You already have VIP{current_level}. '
                          'A lower package cannot replace it while it '
                          'is active.'},
                status=status.HTTP_400_BAD_REQUEST)

        ok, code = check_safe_password(
            profile, request.data.get('safe_password'))
        if not ok:
            messages = {
                'not_set': 'Set your safe password in Profile security '
                           'before buying VIP.',
                'locked': 'Too many wrong safe password attempts. '
                          'Try again in 15 minutes.',
                'invalid': 'Safe password is incorrect. Nothing was charged.',
            }
            return Response(
                {'error': messages[code], 'code': f'safe_password_{code}'},
                status=status.HTTP_403_FORBIDDEN)

        price, daily, monthly, validity = VIP_PACKAGES[target_level]
        now = timezone.now()
        expires_at = now + timedelta(days=validity)
        reference = f'VIP_PURCHASE_{account.id}_{idempotency_key}'[:255]
        try:
            with transaction.atomic():
                # Re-check inside the transaction: a concurrent retry
                # with the same key must not debit twice. The unique
                # (account, idempotency_key) constraint is the backstop.
                existing = (VipActivation.objects.select_for_update()
                            .filter(account=account,
                                    idempotency_key=idempotency_key)
                            .first())
                if existing is not None:
                    return Response({
                        'message': f'VIP{existing.level} is already active.',
                        'already_processed': True,
                        'activation': _activation_payload(existing),
                        **vip_status_payload(account),
                    }, status=status.HTTP_200_OK)
                post_ledger_transaction(
                    reference_id=reference,
                    transaction_type='VIP_PURCHASE',
                    description=f'VIP{target_level} package ({validity} days)',
                    entries=[
                        {'user': account, 'account_type': 'spot',
                         'asset': 'USDT', 'direction': 'debit',
                         'amount': price},
                        {'user': None, 'account_type': 'system_vip',
                         'asset': 'USDT', 'direction': 'credit',
                         'amount': price},
                    ],
                )
                VipActivation.objects.filter(
                    account=account,
                    status=VipActivation.STATUS_ACTIVE).update(
                        status=VipActivation.STATUS_SUPERSEDED)
                activation = VipActivation.objects.create(
                    account=account,
                    level=target_level,
                    price_usdt=price,
                    daily_transfer_limit=daily,
                    monthly_transfer_limit=monthly,
                    validity_days=validity,
                    status=VipActivation.STATUS_ACTIVE,
                    idempotency_key=idempotency_key,
                    ledger_reference=reference,
                    expires_at=expires_at,
                )
                # Referrer earns 10% of the package price, same
                # transaction: activation and reward commit together
                # or not at all. Idempotent per activation.
                pay_referral_reward(activation)
                account.vip_level = target_level
                account.save(update_fields=['vip_level', 'updated_at'])
                profile.vip_source = 'activation'
                profile.vip_expires_at = expires_at
                profile.save(update_fields=[
                    'vip_source', 'vip_expires_at', 'updated_at'])
                record_admin_action(
                    request, VIP_PURCHASED, 'GoalignAccount',
                    str(account.id), target_account=account,
                    metadata={
                        'level': target_level,
                        'price_usdt': str(price),
                        'validity_days': validity,
                        'expires_at': expires_at.isoformat(),
                        'ledger_reference': reference,
                    },
                )
        except InsufficientFunds:
            return Response(
                {'error': f'Insufficient USDT spot balance. VIP'
                          f'{target_level} costs {price} USDT. '
                          'Recharge your wallet first. Nothing was charged.',
                 'code': 'insufficient_usdt'},
                status=status.HTTP_400_BAD_REQUEST)
        return Response({
            'message': f'VIP{target_level} activated until '
                       f'{expires_at.date().isoformat()}.',
            'activation': _activation_payload(activation),
            **vip_status_payload(account),
        }, status=status.HTTP_200_OK)


class VIPRecordsView(APIView):
    """GET /api/vip/records: own activation history, newest first."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        account, error = require_own_account(request)
        if error:
            return error
        account = apply_vip_expiry(account)
        records = VipActivation.objects.filter(account=account)[:100]
        return Response({
            'records': [_activation_payload(r) for r in records],
        }, status=status.HTTP_200_OK)


class VIPTeamView(APIView):
    """GET /api/vip/team: accounts that registered with my code."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        account, error = require_own_account(request)
        if error:
            return error
        profile = ensure_member_profile(account)
        members = (MemberProfile.objects.select_related('account')
                   .filter(referred_by=account)
                   .order_by('-created_at')[:200])
        return Response({
            'referral_code': profile.referral_code,
            'team': [{
                'display_name': m.account.display_name or 'Member',
                'email_masked': mask_email(m.account.email),
                'vip_level': max(0, min(int(m.account.vip_level or 0), 8)),
                'joined_at': m.created_at.isoformat(),
            } for m in members],
        }, status=status.HTTP_200_OK)


class VIPRewardsView(APIView):
    """GET /api/vip/rewards: own referral reward history, newest
    first. Amounts are real ledger-backed payments; reversed rows
    stay visible with their status."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        account, error = require_own_account(request)
        if error:
            return error
        rewards = (ReferralReward.objects
                   .select_related('referred', 'activation')
                   .filter(referrer=account)[:100])
        return Response({
            'total_rewards_usdt': str(total_rewards_usdt(account)),
            'rewards': [{
                'id': r.id,
                'amount_usdt': str(r.amount_usdt),
                'status': r.status,
                'level': r.activation.level,
                'referred_email_masked': mask_email(r.referred.email),
                'created_at': r.created_at.isoformat(),
                'reversed_at': (r.reversed_at.isoformat()
                                if r.reversed_at else None),
            } for r in rewards],
        }, status=status.HTTP_200_OK)


# ==============================================================================
# BACKOFFICE ADMIN APIs
# ==============================================================================
def _admin_page_params(request, default_size=25):
    try:
        page = max(1, int(request.query_params.get('page', 1)))
    except (TypeError, ValueError):
        page = 1
    try:
        page_size = int(request.query_params.get('page_size', default_size))
    except (TypeError, ValueError):
        page_size = default_size
    return page, min(max(1, page_size), 100)


def _paginate(qs, page, page_size):
    total = qs.count()
    offset = (page - 1) * page_size
    return list(qs[offset:offset + page_size]), {
        'count': total,
        'page': page,
        'page_size': page_size,
        'pages': max(1, -(-total // page_size)),
    }


class AdminStatsView(APIView):
    """GET /api/admin/stats — overview counts for the dashboard strip."""

    permission_classes = [IsGoalignAdmin, IsEmailVerified]

    def get(self, request):
        return Response({
            'total_users': GoalignAccount.objects.count(),
            'pending_withdrawals': WithdrawalRequest.objects.filter(status='pending').count(),
            'pending_kyc': GoalignAccount.objects.filter(kyc_status='pending').count(),
            'total_withdrawals': WithdrawalRequest.objects.count(),
        }, status=status.HTTP_200_OK)


class AdminUsersView(APIView):
    """GET /api/admin/users?search=&kyc_status=&sort=newest|oldest&page=&page_size=

    Response keeps the legacy {'users': [...]} shape and adds
    count/page/page_size/pages. Balances are spot-only; the KYC
    application document is NOT inlined here (see
    AdminKycApplicationView) to keep list payloads small.
    """

    permission_classes = [IsGoalignAdmin, IsEmailVerified]

    def get(self, request):
        accounts = GoalignAccount.objects.all()
        search = (request.query_params.get('search') or '').strip()
        if search:
            query = Q(email__icontains=search) | Q(display_name__icontains=search)
            if search.isdigit():
                query |= Q(id=int(search))
            accounts = accounts.filter(query)
        kyc_status = (request.query_params.get('kyc_status') or '').strip()
        if kyc_status:
            if kyc_status not in ('unverified', 'pending', 'verified', 'rejected'):
                return Response({'error': 'Invalid KYC status'}, status=status.HTTP_400_BAD_REQUEST)
            accounts = accounts.filter(kyc_status=kyc_status)
        ordering = 'created_at' if request.query_params.get('sort') == 'oldest' else '-created_at'
        accounts = accounts.order_by(ordering, '-id')

        page, page_size = _admin_page_params(request)
        page_accounts, meta = _paginate(accounts, page, page_size)

        balances = {}
        for b in Balance.objects.filter(
            user_id__in=[a.id for a in page_accounts], account_type='spot'
        ).order_by('asset'):
            balances.setdefault(b.user_id, []).append({
                'asset': b.asset,
                'available': str(b.available),
                'locked': str(b.locked),
                'total': str(b.total),
            })
        kyc_ids = set(KYCApplication.objects.filter(
            user_id__in=[a.id for a in page_accounts]
        ).values_list('user_id', flat=True))

        data = [
            {
                'id': a.id,
                'email': a.email,
                'display_name': a.display_name,
                'vip_level': a.vip_level,
                'is_admin': a.is_admin,
                'kyc_status': a.kyc_status,
                'has_kyc_application': a.id in kyc_ids,
                'balances': balances.get(a.id, []),
                'web3_eth_address': a.web3_eth_address,
                'created_at': a.created_at.isoformat() if a.created_at else None
            }
            for a in page_accounts
        ]
        return Response({'users': data, **meta}, status=status.HTTP_200_OK)


class AdminKycApplicationView(APIView):
    """GET /api/admin/user/<id>/kyc-application

    Full application incl. the base64 ID document, fetched on demand
    when an admin opens the review modal (admin-only)."""

    permission_classes = [IsGoalignAdmin, IsEmailVerified]

    def get(self, request, userId):
        account = resolve_goalign_account(userId)
        if not account:
            return Response({'error': 'User not found'}, status=status.HTTP_404_NOT_FOUND)
        application = KYCApplication.objects.filter(user_id=account.id).first()
        if not application:
            return Response({'kyc_application': None}, status=status.HTTP_200_OK)
        # Log the view (never the document contents) before disclosing
        # the application; if the write fails the document is not sent.
        record_admin_action(
            request, KYC_APPLICATION_VIEWED, 'KYCApplication',
            str(application.id), target_account=account,
            metadata={
                'source': 'react_admin_api',
                'application_id': application.id,
                'id_type': application.id_type,
                'kyc_status': account.kyc_status,
            },
        )
        return Response({'kyc_application': {
            'full_name': application.full_name,
            'date_of_birth': application.date_of_birth.isoformat() if application.date_of_birth else None,
            'address': application.address,
            'id_type': application.id_type,
            'id_document_base64': application.id_document_base64,
            'created_at': application.created_at.isoformat() if application.created_at else None,
        }}, status=status.HTTP_200_OK)


class AdminWithdrawalsView(APIView):
    """GET /api/admin/withdrawals?status=&page=&page_size=

    Legacy {'withdrawals': [...]} shape plus count/page metadata.
    """

    permission_classes = [IsGoalignAdmin, IsEmailVerified]

    def get(self, request):
        wds = WithdrawalRequest.objects.all().order_by('-created_at', '-id')
        status_filter = (request.query_params.get('status') or '').strip()
        if status_filter and status_filter != 'all':
            if status_filter not in ('pending', 'processing', 'completed', 'rejected', 'failed'):
                return Response({'error': 'Invalid status'}, status=status.HTTP_400_BAD_REQUEST)
            wds = wds.filter(status=status_filter)

        page, page_size = _admin_page_params(request)
        page_wds, meta = _paginate(wds, page, page_size)
        owners = {
            a.id: a for a in GoalignAccount.objects.filter(
                id__in=[w.user_id for w in page_wds]
            )
        }
        data = [
            {
                'withdrawal_uuid': str(w.withdrawal_uuid),
                'user_id': w.user_id,
                'email': owners[w.user_id].email if w.user_id in owners else None,
                'display_name': owners[w.user_id].display_name if w.user_id in owners else None,
                'asset': w.asset,
                'amount': str(w.amount),
                'address': w.address,
                'network': w.network,
                'payout_method': getattr(w, 'payout_method', 'crypto'),
                'fiat_currency': getattr(w, 'fiat_currency', None),
                'account_number': getattr(w, 'account_number', None),
                'bank_code': getattr(w, 'bank_code', None),
                'account_name': getattr(w, 'account_name', None),
                'status': w.status,
                'provider_txid': w.provider_txid,
                'created_at': w.created_at.isoformat() if w.created_at else None
            }
            for w in page_wds
        ]
        return Response({'withdrawals': data, **meta}, status=status.HTTP_200_OK)


class AdminWithdrawalActionView(APIView):
    permission_classes = [IsGoalignAdmin, IsEmailVerified]

    def post(self, request, uuid, action):
        if action not in ('approve', 'reject'):
            return Response({'error': 'Invalid action'}, status=status.HTTP_400_BAD_REQUEST)
        gate_error = _admin_step_up(request)
        if gate_error:
            return gate_error

        # Single row-locked path shared with the Django-admin queue
        # (apps.wallets.services): same refund ledger reference,
        # txid format + uniqueness enforced there (audit H7).
        if action == 'approve':
            provider_txid = (
                request.data.get('provider_txid')
                or request.data.get('providerTxid') or '')
            wd, err, http_status = complete_withdrawal(
                uuid, provider_txid, request, source='react_admin_api')
            if err:
                return Response({'error': err}, status=http_status)
            return Response({'message': 'Withdrawal approved', 'status': 'completed'}, status=status.HTTP_200_OK)

        wd, err, http_status = reject_withdrawal(
            uuid, request, source='react_admin_api',
            reason=str(request.data.get('reason') or ''))
        if err:
            return Response({'error': err}, status=http_status)
        return Response({'message': 'Withdrawal rejected and funds refunded to user spot wallet', 'status': 'rejected'}, status=status.HTTP_200_OK)


# Assets the wallet UI supports; admin funding is limited to these,
# with a hard per-action cap per asset (anti-fat-finger / blast
# radius limit for a compromised admin session).
ADMIN_FUND_CAPS = {
    'USDT': Decimal('100000'),
    'BTC': Decimal('1'),
    'ETH': Decimal('50'),
    'SOL': Decimal('5000'),
}
ADMIN_FUND_ASSETS = tuple(ADMIN_FUND_CAPS)


class AdminFundUserView(APIView):
    permission_classes = [IsGoalignAdmin, IsEmailVerified]

    def post(self, request, userId):
        gate_error = _admin_step_up(request)
        if gate_error:
            return gate_error
        admin_account, _ = require_own_account(request)
        account = resolve_goalign_account(userId)
        if not account:
            return Response({'error': 'User not found'}, status=status.HTTP_404_NOT_FOUND)
        if admin_account is not None and admin_account.id == account.id:
            return Response(
                {'error': 'You cannot fund your own account.'},
                status=status.HTTP_403_FORBIDDEN)

        asset = str(request.data.get('asset') or 'USDT').strip().upper()
        if asset not in ADMIN_FUND_CAPS:
            return Response(
                {'error': f"Unsupported asset. Choose one of: {', '.join(ADMIN_FUND_ASSETS)}."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        reason = str(request.data.get('reason') or '').strip()
        if len(reason) < 3 or len(reason) > 500:
            return Response(
                {'error': 'A reason (3-500 characters) is required '
                          'to fund a user.'},
                status=status.HTTP_400_BAD_REQUEST)
        idempotency_key = str(
            request.data.get('idempotency_key')
            or request.data.get('idempotencyKey') or '').strip()
        if not idempotency_key or len(idempotency_key) > 255:
            return Response(
                {'error': 'Missing idempotency key. Reload and '
                          'try again.'},
                status=status.HTTP_400_BAD_REQUEST)
        if request.data.get('amount') in (None, ''):
            return Response(
                {'error': 'Amount is required.'},
                status=status.HTTP_400_BAD_REQUEST)
        try:
            # 8dp / finite / positive; the per-asset cap below is
            # the binding maximum for manual funding.
            amount = parse_amount(request.data.get('amount'))
        except ValueError as exc:
            return Response({'error': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        cap = ADMIN_FUND_CAPS[asset]
        if amount > cap:
            return Response(
                {'error': f'Amount exceeds the manual funding cap '
                          f'of {cap} {asset} per action.'},
                status=status.HTTP_400_BAD_REQUEST)

        # Deterministic ledger reference scoped to the acting admin:
        # a retry/double-submit with the same key replays the
        # original credit instead of minting twice (the unique
        # reference_id constraint is the race backstop).
        key_hash = hashlib.sha256(
            idempotency_key.encode()).hexdigest()[:32]
        reference_id = f'ADMIN_FUND_{admin_account.id}_{key_hash}'

        def replay_or_conflict():
            existing = LedgerTransaction.objects.filter(
                reference_id=reference_id).first()
            if existing is None:
                return None
            credit = existing.ledgerentry_set.filter(
                direction='credit').first()
            audit = AuditLog.objects.filter(
                action=ADMIN_FUND_USER,
                metadata__reference_id=reference_id).first()
            if (credit is not None
                    and credit.user_id == account.id
                    and credit.asset == asset
                    and credit.amount == amount
                    and (audit is None
                         or audit.metadata.get('reason') == reason)):
                return Response({
                    'message': f'Successfully credited {amount} '
                               f'{asset} to user',
                    'reference_id': reference_id,
                    'idempotent_replay': True,
                }, status=status.HTTP_200_OK)
            return Response(
                {'error': 'Idempotency key was already used with '
                          'a different funding request.'},
                status=status.HTTP_409_CONFLICT)

        replay = replay_or_conflict()
        if replay is not None:
            return replay
        try:
            with transaction.atomic():
                post_ledger_transaction(
                    reference_id=reference_id,
                    transaction_type='ADMIN_MANUAL_CREDIT',
                    description=(
                        f'Admin manual funding for {account.email}: '
                        f'{reason}'),
                    entries=[
                        {'user': account, 'account_type': 'spot', 'asset': asset, 'direction': 'credit', 'amount': amount},
                        {'user': None, 'account_type': 'system_deposits', 'asset': asset, 'direction': 'debit', 'amount': amount}
                    ]
                )
                record_admin_action(
                    request, ADMIN_FUND_USER, 'GoalignAccount',
                    str(account.id),
                    target_account=account,
                    metadata={
                        'source': 'react_admin_api',
                        'amount': str(amount),
                        'asset': asset,
                        'account_type': 'spot',
                        'reference_id': reference_id,
                        'reason': reason,
                    },
                )
        except IntegrityError:
            replay = replay_or_conflict()
            if replay is not None:
                return replay
            raise
        return Response({
            'message': f'Successfully credited {amount} {asset} to user',
            'reference_id': reference_id,
        }, status=status.HTTP_200_OK)


class AdminUserUpdateView(APIView):
    permission_classes = [IsGoalignAdmin, IsEmailVerified]

    def post(self, request, userId, field):
        gate_error = _admin_step_up(request)
        if gate_error:
            return gate_error
        account = resolve_goalign_account(userId)
        if not account:
            return Response({'error': 'User not found'}, status=status.HTTP_404_NOT_FOUND)

        if field == 'vip':
            # Accept both 'vip_level' and the legacy frontend key 'level'.
            raw_level = request.data.get('vip_level', request.data.get('level'))
            try:
                vip_level = int(raw_level)
            except (TypeError, ValueError):
                return Response({'error': 'Invalid VIP level'}, status=status.HTTP_400_BAD_REQUEST)
            if not 0 <= vip_level <= 8:
                return Response({'error': 'Invalid VIP level'}, status=status.HTTP_400_BAD_REQUEST)
            previous_level = account.vip_level
            with transaction.atomic():
                account.vip_level = vip_level
                account.save(update_fields=['vip_level', 'updated_at'])
                # Admin-granted VIP has no expiry: clear any paid
                # activation state so expiry never downgrades it.
                member = ensure_member_profile(account)
                if member.vip_source or member.vip_expires_at:
                    VipActivation.objects.filter(
                        account=account,
                        status=VipActivation.STATUS_ACTIVE).update(
                            status=VipActivation.STATUS_SUPERSEDED)
                    member.vip_source = ''
                    member.vip_expires_at = None
                    member.save(update_fields=[
                        'vip_source', 'vip_expires_at', 'updated_at'])
                record_admin_action(
                    request, ADMIN_VIP_CHANGE, 'GoalignAccount',
                    str(account.id), target_account=account,
                    metadata={
                        'source': 'react_admin_api',
                        'before': {'vip_level': previous_level},
                        'after': {'vip_level': vip_level},
                    },
                )
            return Response({'message': f'VIP updated to {account.vip_level}', 'vip_level': account.vip_level}, status=status.HTTP_200_OK)
        elif field == 'kyc':
            # Accept both 'kyc_status' and the legacy frontend key
            # 'status'; no silent default (a missing status used to
            # default to 'verified', approving rejected applications).
            kyc_status = request.data.get('kyc_status', request.data.get('status'))
            if kyc_status not in ('unverified', 'pending', 'verified', 'rejected'):
                return Response({'error': 'Invalid KYC status'}, status=status.HTTP_400_BAD_REQUEST)
            previous_status = account.kyc_status
            with transaction.atomic():
                account.kyc_status = kyc_status
                account.save(update_fields=['kyc_status', 'updated_at'])
                record_admin_action(
                    request, kyc_action_name(kyc_status), 'GoalignAccount',
                    str(account.id), target_account=account,
                    metadata={
                        'source': 'react_admin_api',
                        'before': {'kyc_status': previous_status},
                        'after': {'kyc_status': kyc_status},
                        'reason': str(request.data.get('reason') or ''),
                    },
                )
            return Response({'message': f'KYC status updated to {account.kyc_status}', 'kyc_status': account.kyc_status}, status=status.HTTP_200_OK)

        return Response({'error': 'Invalid field'}, status=status.HTTP_400_BAD_REQUEST)


class AdminAuditLogView(APIView):
    """GET /api/admin/audit-log?action=&target_user=&page=&page_size=

    Read-only, admin-only. ``target_user`` accepts a Goalign account
    id or an email (substring, case-insensitive). There is deliberately
    no create/update/delete endpoint: entries are append-only.
    """

    permission_classes = [IsGoalignAdmin, IsEmailVerified]

    def get(self, request):
        entries = AuditLog.objects.select_related('actor').order_by('-timestamp', '-id')
        action = (request.query_params.get('action') or '').strip()
        if action:
            entries = entries.filter(action=action)
        target_user = (
            request.query_params.get('target_user')
            or request.query_params.get('target_account')
            or ''
        ).strip()
        if target_user:
            if target_user.isdigit():
                entries = entries.filter(target_account_id=int(target_user))
            else:
                entries = entries.filter(metadata__target_email__icontains=target_user)

        page, page_size = _admin_page_params(request)
        page_entries, meta = _paginate(entries, page, page_size)
        data = [
            {
                'id': e.id,
                'timestamp': e.timestamp.isoformat() if e.timestamp else None,
                'action': e.action,
                'actor': {
                    'id': e.actor_id,
                    'username': e.actor.get_username() if e.actor else None,
                    'email': e.actor.email if e.actor else None,
                    'account_id': e.actor_account_id,
                },
                'target_type': e.target_type,
                'target_identifier': e.target_identifier,
                'target_account_id': e.target_account_id,
                'metadata': sanitize_metadata(e.metadata or {}),
                'ip_address': str(e.ip_address) if e.ip_address else None,
                'user_agent': e.user_agent,
                'request_id': e.request_id,
            }
            for e in page_entries
        ]
        return Response({'entries': data, **meta}, status=status.HTTP_200_OK)
