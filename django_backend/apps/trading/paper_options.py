"""Paper options trading: long call/put only, paper USDT only.

Prices come from the live OKX/Deribit chain (ask to buy, bid to
close, mark for unrealized PnL). Nothing here touches the real
ledger, balances, deposits, withdrawals or VIP. Max loss is the
premium plus fees: no short or naked writing exists.
"""
from datetime import datetime, timezone as dt_timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from django.db import transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.authentication.identity import require_own_account
from apps.authentication.permissions import IsEmailVerifiedForWrite
from .models import PaperAccount, PaperLedgerEntry, PaperOptionPosition
from .options_chain import (
    SUPPORTED, OptionsChainUnavailable, get_options_chain)

STARTING_BALANCE = Decimal('100000')
FEE_RATE = Decimal('0.0003')  # 0.03% paper fee, labelled in UI
MIN_QTY = Decimal('0.01')
MAX_QTY = Decimal('10')
MAX_OPEN_POSITIONS = 50
MAX_CHAIN_AGE_SECONDS = 120
CENT = Decimal('0.00000001')


def _money(value):
    return Decimal(str(value)).quantize(CENT, rounding=ROUND_HALF_UP)


def _dec(value):
    try:
        return Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return None


def ensure_paper_account(account):
    paper, created = PaperAccount.objects.get_or_create(
        user_id=account.id,
        defaults={'balance': STARTING_BALANCE})
    if created:
        PaperLedgerEntry.objects.create(
            account=paper, entry_type='starting_balance',
            amount=STARTING_BALANCE, balance_after=paper.balance,
            description='Paper starting balance. Paper USDT only.')
    return paper


def _fresh_chain(symbol):
    """Chain payload or (None, error_response). Rejects stale data."""
    if symbol not in SUPPORTED:
        return None, Response(
            {'error': 'Paper options are available for BTCUSDT and '
                      'ETHUSDT only.', 'code': 'unsupported_symbol'},
            status=status.HTTP_400_BAD_REQUEST)
    try:
        payload = get_options_chain(symbol)
    except OptionsChainUnavailable as exc:
        return None, Response(
            {'error': str(exc), 'code': 'options_chain_unavailable'},
            status=status.HTTP_503_SERVICE_UNAVAILABLE)
    if payload.get('stale') or \
            (payload.get('age_seconds') or 0) > MAX_CHAIN_AGE_SECONDS:
        return None, Response(
            {'error': 'Market data is stale. Refresh and try again.',
             'code': 'stale_market_data'},
            status=status.HTTP_503_SERVICE_UNAVAILABLE)
    return payload, None


def _find_contract(payload, expiry_iso, strike, option_type):
    for row in payload.get('chain') or []:
        if row.get('expiry') == expiry_iso and \
                _dec(row.get('strike')) == strike:
            return row.get(option_type)
    return None


def _parse_expiry(value):
    try:
        parsed = datetime.fromisoformat(
            str(value).replace('Z', '+00:00'))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt_timezone.utc)
    return parsed


def intrinsic(option_type, strike, underlying_price):
    if option_type == 'call':
        return max(Decimal('0'), underlying_price - strike)
    return max(Decimal('0'), strike - underlying_price)


def settle_due_positions(paper=None, now=None):
    """Settle open positions at/past expiry at intrinsic value using
    the underlying mark from a fresh chain. If market data is
    unavailable or stale, positions stay open and retry later:
    settlement never invents a price. Returns settled count."""
    now = now or timezone.now()
    due = PaperOptionPosition.objects.filter(
        status=PaperOptionPosition.STATUS_OPEN, expiry__lte=now)
    if paper is not None:
        due = due.filter(account=paper)
    symbols = sorted(set(due.values_list('symbol', flat=True)))
    marks = {}
    for symbol in symbols:
        payload, error = _fresh_chain(symbol)
        if error is None and payload.get('markPrice') is not None:
            marks[symbol] = _dec(payload['markPrice'])
    settled = 0
    for position in due.select_related('account'):
        mark = marks.get(position.symbol)
        if mark is None:
            continue
        with transaction.atomic():
            locked = PaperOptionPosition.objects.select_for_update().get(
                pk=position.pk)
            if locked.status != PaperOptionPosition.STATUS_OPEN:
                continue
            account = PaperAccount.objects.select_for_update().get(
                pk=locked.account_id)
            payout_per = intrinsic(
                locked.option_type, locked.strike, mark)
            payout = _money(payout_per * locked.quantity)
            fee = _money(payout * FEE_RATE) if payout > 0 else Decimal('0')
            net = payout - fee
            account.balance = _money(account.balance + net)
            account.save(update_fields=['balance', 'updated_at'])
            locked.status = (
                PaperOptionPosition.STATUS_SETTLED if payout > 0
                else PaperOptionPosition.STATUS_EXPIRED)
            locked.exit_price = payout_per
            locked.exit_fee = fee
            locked.settlement_underlying_price = mark
            locked.realized_pnl = _money(
                net - locked.premium - locked.entry_fee)
            locked.closed_at = now
            locked.save()
            PaperLedgerEntry.objects.create(
                account=account, position=locked,
                entry_type='settlement' if payout > 0 else 'expired',
                amount=net, balance_after=account.balance,
                description=(
                    f'Paper {locked.option_type} settled at expiry'
                    if payout > 0 else
                    'Paper option expired worthless. No payout.'))
            settled += 1
    return settled


def position_payload(position, chain=None):
    mark = None
    if chain is not None and position.status == 'open':
        contract = _find_contract(
            chain, position.expiry.isoformat(), position.strike,
            position.option_type)
        if contract and contract.get('mark') is not None:
            mark = _dec(contract['mark'])
    unrealized = None
    if mark is not None:
        unrealized = _money(
            mark * position.quantity
            - position.premium - position.entry_fee)
    return {
        'id': position.id, 'paper': True,
        'symbol': position.symbol, 'underlying': position.underlying,
        'option_type': position.option_type,
        'instrument': position.instrument,
        'strike': str(position.strike),
        'expiry': position.expiry.isoformat(),
        'quantity': str(position.quantity),
        'entry_price': str(position.entry_price),
        'premium': str(position.premium),
        'entry_fee': str(position.entry_fee),
        'status': position.status,
        'mark_price': str(mark) if mark is not None else None,
        'unrealized_pnl': str(unrealized) if unrealized is not None else None,
        'exit_price': str(position.exit_price)
        if position.exit_price is not None else None,
        'exit_fee': str(position.exit_fee),
        'realized_pnl': str(position.realized_pnl)
        if position.realized_pnl is not None else None,
        'settlement_underlying_price':
            str(position.settlement_underlying_price)
            if position.settlement_underlying_price is not None else None,
        'source': position.source,
        'opened_at': position.opened_at.isoformat(),
        'closed_at': position.closed_at.isoformat()
        if position.closed_at else None,
    }


def account_payload(paper):
    return {
        'paper': True,
        'balance': str(paper.balance),
        'currency': 'Paper USDT',
        'starting_balance': str(STARTING_BALANCE),
        'fee_rate_percent': '0.03',
        'reset_count': paper.reset_count,
        'open_positions': paper.positions.filter(status='open').count(),
        'max_open_positions': MAX_OPEN_POSITIONS,
    }


class _PaperView(APIView):
    permission_classes = [IsAuthenticated]

    def paper_account(self, request):
        account, error = require_own_account(request)
        if error:
            return None, error
        paper = ensure_paper_account(account)
        settle_due_positions(paper=paper)
        paper.refresh_from_db()
        return paper, None


class PaperAccountView(_PaperView):
    def get(self, request):
        paper, error = self.paper_account(request)
        if error:
            return error
        return Response(account_payload(paper))


class PaperResetView(_PaperView):
    permission_classes = [IsAuthenticated, IsEmailVerifiedForWrite]

    def post(self, request):
        if request.data.get('confirm') is not True:
            return Response(
                {'error': 'Confirm the paper reset to continue.',
                 'code': 'confirmation_required'},
                status=status.HTTP_400_BAD_REQUEST)
        paper, error = self.paper_account(request)
        if error:
            return error
        with transaction.atomic():
            locked = PaperAccount.objects.select_for_update().get(
                pk=paper.pk)
            locked.positions.filter(status='open').update(
                status=PaperOptionPosition.STATUS_RESET,
                closed_at=timezone.now())
            locked.balance = STARTING_BALANCE
            locked.reset_count += 1
            locked.save(update_fields=[
                'balance', 'reset_count', 'updated_at'])
            PaperLedgerEntry.objects.create(
                account=locked, entry_type='reset',
                amount=STARTING_BALANCE, balance_after=locked.balance,
                description='Paper account reset to 100,000 Paper USDT. '
                            'Open paper positions were closed by reset.')
        return Response(account_payload(locked))


class PaperBuyView(_PaperView):
    permission_classes = [IsAuthenticated, IsEmailVerifiedForWrite]

    def post(self, request):
        symbol = str(request.data.get('symbol') or '').upper()
        option_type = str(
            request.data.get('option_type') or '').lower()
        strike = _dec(request.data.get('strike'))
        quantity = _dec(request.data.get('quantity'))
        expiry_raw = str(request.data.get('expiry') or '')
        expiry = _parse_expiry(expiry_raw)
        idem = str(request.data.get('idempotency_key') or '').strip()
        if option_type not in ('call', 'put'):
            return Response({'error': 'Option type must be call or put. '
                                      'Paper trading is long only.'},
                            status=status.HTTP_400_BAD_REQUEST)
        if strike is None or strike <= 0 or expiry is None:
            return Response({'error': 'A valid strike and expiry are '
                                      'required.'},
                            status=status.HTTP_400_BAD_REQUEST)
        if quantity is None or quantity < MIN_QTY or quantity > MAX_QTY:
            return Response(
                {'error': 'Quantity must be between 0.01 and 10 '
                          'contracts.'},
                status=status.HTTP_400_BAD_REQUEST)
        if not idem or len(idem) > 128:
            return Response({'error': 'Idempotency key is required.'},
                            status=status.HTTP_400_BAD_REQUEST)
        if expiry <= timezone.now():
            return Response({'error': 'That expiry has already passed.'},
                            status=status.HTTP_400_BAD_REQUEST)
        paper, error = self.paper_account(request)
        if error:
            return error
        existing = paper.positions.filter(
            buy_idempotency_key=idem).first()
        if existing:
            return Response({'position': position_payload(existing),
                             'account': account_payload(paper),
                             'idempotent_replay': True})
        payload, error = _fresh_chain(symbol)
        if error:
            return error
        contract = _find_contract(payload, expiry_raw, strike, option_type)
        if not contract or contract.get('ask') is None:
            return Response(
                {'error': 'No live ask quote for that contract. '
                          'Pick another strike or expiry.',
                 'code': 'no_quote'},
                status=status.HTTP_400_BAD_REQUEST)
        ask = _dec(contract['ask'])
        premium = _money(ask * quantity)
        fee = _money(premium * FEE_RATE)
        with transaction.atomic():
            locked = PaperAccount.objects.select_for_update().get(
                pk=paper.pk)
            existing = locked.positions.filter(
                buy_idempotency_key=idem).first()
            if existing:
                return Response({'position': position_payload(existing),
                                 'account': account_payload(locked),
                                 'idempotent_replay': True})
            if locked.positions.filter(status='open').count() \
                    >= MAX_OPEN_POSITIONS:
                return Response(
                    {'error': 'Maximum 50 open paper positions. Close '
                              'one first.', 'code': 'position_limit'},
                    status=status.HTTP_400_BAD_REQUEST)
            if premium + fee > locked.balance:
                return Response(
                    {'error': 'Insufficient paper balance for premium '
                              'plus paper fee.',
                     'code': 'insufficient_paper_balance'},
                    status=status.HTTP_400_BAD_REQUEST)
            locked.balance = _money(locked.balance - premium - fee)
            locked.save(update_fields=['balance', 'updated_at'])
            position = PaperOptionPosition.objects.create(
                account=locked, symbol=symbol,
                underlying=payload.get('underlying') or symbol[:3],
                option_type=option_type,
                instrument=contract.get('instrument') or '',
                strike=strike, expiry=expiry, quantity=quantity,
                entry_price=ask, premium=premium, entry_fee=fee,
                source=payload.get('source') or '',
                buy_idempotency_key=idem)
            PaperLedgerEntry.objects.create(
                account=locked, position=position, entry_type='buy',
                amount=-(premium + fee), balance_after=locked.balance,
                description=f'Paper buy {quantity} {option_type} '
                            f'{symbol} strike {strike}. Premium '
                            f'{premium} plus 0.03% paper fee {fee}.',
                idempotency_key=idem)
        return Response({'position': position_payload(position),
                         'account': account_payload(locked)},
                        status=status.HTTP_201_CREATED)


class PaperCloseView(_PaperView):
    permission_classes = [IsAuthenticated, IsEmailVerifiedForWrite]

    def post(self, request, position_id):
        idem = str(request.data.get('idempotency_key') or '').strip()
        if not idem or len(idem) > 128:
            return Response({'error': 'Idempotency key is required.'},
                            status=status.HTTP_400_BAD_REQUEST)
        paper, error = self.paper_account(request)
        if error:
            return error
        position = paper.positions.filter(pk=position_id).first()
        if position is None:
            return Response({'error': 'Paper position not found.'},
                            status=status.HTTP_404_NOT_FOUND)
        if position.status != 'open':
            if position.close_idempotency_key == idem:
                return Response({'position': position_payload(position),
                                 'account': account_payload(paper),
                                 'idempotent_replay': True})
            return Response({'error': 'That paper position is not open.'},
                            status=status.HTTP_400_BAD_REQUEST)
        payload, error = _fresh_chain(position.symbol)
        if error:
            return error
        contract = _find_contract(
            payload, position.expiry.isoformat(), position.strike,
            position.option_type)
        if not contract or contract.get('bid') is None:
            return Response(
                {'error': 'No live bid quote to close at right now.',
                 'code': 'no_quote'},
                status=status.HTTP_400_BAD_REQUEST)
        bid = _dec(contract['bid'])
        proceeds = _money(bid * position.quantity)
        fee = _money(proceeds * FEE_RATE)
        with transaction.atomic():
            locked_pos = PaperOptionPosition.objects.select_for_update() \
                .get(pk=position.pk)
            if locked_pos.status != 'open':
                return Response(
                    {'error': 'That paper position is not open.'},
                    status=status.HTTP_400_BAD_REQUEST)
            locked = PaperAccount.objects.select_for_update().get(
                pk=paper.pk)
            net = proceeds - fee
            locked.balance = _money(locked.balance + net)
            locked.save(update_fields=['balance', 'updated_at'])
            locked_pos.status = PaperOptionPosition.STATUS_CLOSED
            locked_pos.exit_price = bid
            locked_pos.exit_fee = fee
            locked_pos.realized_pnl = _money(
                net - locked_pos.premium - locked_pos.entry_fee)
            locked_pos.close_idempotency_key = idem
            locked_pos.closed_at = timezone.now()
            locked_pos.save()
            PaperLedgerEntry.objects.create(
                account=locked, position=locked_pos, entry_type='close',
                amount=net, balance_after=locked.balance,
                description=f'Paper close at bid {bid}. Proceeds '
                            f'{proceeds} minus 0.03% paper fee {fee}.',
                idempotency_key=idem)
        return Response({'position': position_payload(locked_pos),
                         'account': account_payload(locked)})


class PaperPositionsView(_PaperView):
    def get(self, request):
        paper, error = self.paper_account(request)
        if error:
            return error
        chains = {}
        for symbol in sorted(set(paper.positions.filter(status='open')
                                 .values_list('symbol', flat=True))):
            payload, chain_error = _fresh_chain(symbol)
            if chain_error is None:
                chains[symbol] = payload
        positions = paper.positions.order_by('-opened_at')[:100]
        return Response({
            'paper': True, 'account': account_payload(paper),
            'positions': [position_payload(p, chains.get(p.symbol))
                          for p in positions]})


class PaperHistoryView(_PaperView):
    def get(self, request):
        paper, error = self.paper_account(request)
        if error:
            return error
        entries = paper.ledger_entries.order_by('-created_at')[:100]
        return Response({'paper': True, 'entries': [{
            'id': e.id, 'entry_type': e.entry_type,
            'amount': str(e.amount),
            'balance_after': str(e.balance_after),
            'description': e.description,
            'position_id': e.position_id,
            'created_at': e.created_at.isoformat(),
        } for e in entries]})
