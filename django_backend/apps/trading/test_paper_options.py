"""Paper options: buy/close/settle/reset/idempotency/stale/
insufficient, and proof the real ledger is untouched."""
from datetime import timedelta
from decimal import Decimal
from unittest import mock

from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.authentication.models import AccountSecurity
from apps.ledger.models import LedgerTransaction
from apps.wallets.models import Balance
from . import paper_options as po
from .models import PaperAccount, PaperOptionPosition

PASSWORD = 'Paper!12345'


def chain(mark=50000, stale=False, age=5, expiry=None):
    expiry = expiry or (timezone.now() + timedelta(days=7))
    iso = expiry.isoformat()
    return {
        'symbol': 'BTCUSDT', 'underlying': 'BTC', 'markPrice': mark,
        'source': 'okx', 'stale': stale, 'age_seconds': age,
        'expiries': [iso],
        'chain': [{'expiry': iso, 'strike': 50000,
                   'call': {'instrument': 'BTC-C', 'bid': 1900,
                            'ask': 2000, 'mark': 1950},
                   'put': {'instrument': 'BTC-P', 'bid': 900,
                           'ask': 1000, 'mark': 950}}]}


class PaperOptionsTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        res = self.client.post('/api/auth/register', {
            'email': 'paper@example.com', 'password': PASSWORD},
            format='json')
        assert res.status_code == 201, res.data
        self.account_id = res.data['user']['id']
        AccountSecurity.objects.update_or_create(
            account_id=self.account_id,
            defaults={'email_verified': True})
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {res.data['access']}")
        Balance.objects.update_or_create(
            user_id=self.account_id, asset='USDT', account_type='spot',
            defaults={'total': Decimal('500'), 'available': Decimal('500'),
                      'locked': Decimal('0')})
        self.expiry = timezone.now() + timedelta(days=7)

    def buy(self, key='buy-1', qty='1', option_type='call', payload=None):
        payload = payload or chain(expiry=self.expiry)
        with mock.patch.object(po, 'get_options_chain',
                               return_value=payload):
            return self.client.post('/api/options/paper/buy', {
                'symbol': 'BTCUSDT', 'option_type': option_type,
                'strike': '50000', 'expiry': self.expiry.isoformat(),
                'quantity': qty, 'idempotency_key': key}, format='json')

    def paper(self):
        return PaperAccount.objects.get(user_id=self.account_id)

    def test_account_starts_100k_paper(self):
        res = self.client.get('/api/options/paper/account')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(Decimal(res.data['balance']), Decimal('100000'))
        self.assertTrue(res.data['paper'])

    def test_buy_at_ask_with_fee_and_idempotency(self):
        res = self.buy()
        self.assertEqual(res.status_code, 201, res.data)
        # premium 2000, fee 0.03% = 0.60
        self.assertEqual(Decimal(res.data['position']['premium']),
                         Decimal('2000'))
        self.assertEqual(Decimal(res.data['position']['entry_fee']),
                         Decimal('0.6'))
        self.assertEqual(self.paper().balance, Decimal('97999.4'))
        replay = self.buy()
        self.assertEqual(replay.status_code, 200)
        self.assertTrue(replay.data['idempotent_replay'])
        self.assertEqual(PaperOptionPosition.objects.count(), 1)
        self.assertEqual(self.paper().balance, Decimal('97999.4'))

    def test_close_at_bid_realizes_pnl(self):
        position_id = self.buy().data['position']['id']
        with mock.patch.object(po, 'get_options_chain',
                               return_value=chain(expiry=self.expiry)):
            res = self.client.post(
                f'/api/options/paper/close/{position_id}',
                {'idempotency_key': 'close-1'}, format='json')
        self.assertEqual(res.status_code, 200, res.data)
        # proceeds 1900, fee 0.57, pnl = 1899.43 - 2000.60
        self.assertEqual(Decimal(res.data['position']['realized_pnl']),
                         Decimal('-101.17'))
        self.assertEqual(self.paper().balance, Decimal('99898.83'))

    def test_settle_itm_and_otm(self):
        self.buy(key='itm')
        self.buy(key='otm', option_type='put')
        PaperOptionPosition.objects.update(
            expiry=timezone.now() - timedelta(minutes=1))
        # mark 52000: call intrinsic 2000, put worthless
        past = timezone.now() - timedelta(minutes=1)
        with mock.patch.object(
                po, 'get_options_chain',
                return_value=chain(mark=52000, expiry=past)):
            res = self.client.get('/api/options/paper/positions')
        self.assertEqual(res.status_code, 200)
        by_type = {p['option_type']: p for p in res.data['positions']}
        self.assertEqual(by_type['call']['status'], 'settled')
        self.assertEqual(by_type['put']['status'], 'expired_worthless')
        # 100000 - 2000.60 - 1000.30 + (2000 - 0.60) + 0
        self.assertEqual(self.paper().balance, Decimal('98998.5'))

    def test_stale_chain_rejected(self):
        res = self.buy(payload=chain(stale=True, age=600,
                                     expiry=self.expiry))
        self.assertEqual(res.status_code, 503)
        self.assertEqual(res.data['code'], 'stale_market_data')
        self.assertEqual(PaperOptionPosition.objects.count(), 0)

    def test_insufficient_paper_balance(self):
        self.client.get('/api/options/paper/account')
        PaperAccount.objects.filter(user_id=self.account_id).update(
            balance=Decimal('100'))
        res = self.buy()
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.data['code'], 'insufficient_paper_balance')

    def test_quantity_bounds_and_long_only(self):
        self.assertEqual(self.buy(qty='11').status_code, 400)
        self.assertEqual(self.buy(qty='0.001').status_code, 400)
        res = self.buy(option_type='sell')
        self.assertEqual(res.status_code, 400)

    def test_reset_requires_confirm_and_restores(self):
        self.buy()
        res = self.client.post('/api/options/paper/reset', {},
                               format='json')
        self.assertEqual(res.status_code, 400)
        res = self.client.post('/api/options/paper/reset',
                               {'confirm': True}, format='json')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(Decimal(res.data['balance']), Decimal('100000'))
        self.assertEqual(
            PaperOptionPosition.objects.get().status, 'reset')

    def test_real_ledger_and_balance_untouched(self):
        before_tx = LedgerTransaction.objects.count()
        self.buy()
        position_id = PaperOptionPosition.objects.get().id
        with mock.patch.object(po, 'get_options_chain',
                               return_value=chain(expiry=self.expiry)):
            self.client.post(f'/api/options/paper/close/{position_id}',
                             {'idempotency_key': 'c1'}, format='json')
        self.assertEqual(LedgerTransaction.objects.count(), before_tx)
        self.assertEqual(
            Balance.objects.get(user_id=self.account_id, asset='USDT',
                                account_type='spot').available,
            Decimal('500'))

    def test_history_lists_paper_entries(self):
        self.buy()
        res = self.client.get('/api/options/paper/history')
        types = [e['entry_type'] for e in res.data['entries']]
        self.assertIn('buy', types)
        self.assertIn('starting_balance', types)
