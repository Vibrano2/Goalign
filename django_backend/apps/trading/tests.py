"""Audit v2 C2/C3/H6/M2/M3 regression tests: simulated-finance
containment, server-side earn/invest plans, P2P escrow."""
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth.models import Group, User
from django.core.cache import cache
from django.test import Client, TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.authentication.models import AccountSecurity, GoalignAccount
from apps.authentication.test_helpers import enrol_totp, totp_code
from apps.trading.models import Order, P2PAd, P2POrder, Stake
from apps.wallets.models import Balance

PASSWORD = 'Str0ng!Passw0rd#42'


def register(client, email):
    response = client.post(
        '/api/auth/register',
        {'email': email, 'password': PASSWORD}, format='json')
    assert response.status_code == 201, response.data
    AccountSecurity.objects.update_or_create(
        account_id=response.data['user']['id'],
        defaults={'email_verified': True})  # mark_verified fixture
    return response.data


def auth(client, tokens):
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens['access']}")


def set_balance(account_id, asset, available, locked='0',
                account_type='spot'):
    Balance.objects.update_or_create(
        user_id=account_id, asset=asset, account_type=account_type,
        defaults={
            'total': Decimal(available) + Decimal(locked),
            'available': Decimal(available),
            'locked': Decimal(locked),
        })


def balance(account_id, asset='USDT', account_type='spot'):
    return Balance.objects.get(
        user_id=account_id, asset=asset, account_type=account_type)


class SpotContainmentTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.user = register(self.client, 'trader@example.com')
        self.account_id = self.user['user']['id']
        auth(self.client, self.user)
        set_balance(self.account_id, 'USDT', '1000')
        set_balance(self.account_id, 'USDC', '1000')
        set_balance(self.account_id, 'BTC', '1')

    def order(self, **overrides):
        body = {'symbol': 'BTCUSDT', 'side': 'buy', 'type': 'market',
                'amount': '0.001'}
        body.update(overrides)
        return self.client.post('/api/trade/order', body, format='json')

    def test_invented_symbol_rejected(self):
        # The C2 mint: deposit USDC, sell USDCUSDT at default price 100.
        response = self.order(symbol='USDCUSDT', side='sell', amount='1')
        self.assertEqual(response.status_code, 400, response.data)
        self.assertEqual(
            self.order(symbol='FAKEUSDT', side='sell').status_code, 400)
        self.assertEqual(self.order(side='hold').status_code, 400)
        self.assertEqual(self.order(type='stop').status_code, 400)
        self.assertEqual(self.order(amount='NaN').status_code, 400)
        self.assertEqual(balance(self.account_id).available, Decimal('1000'))

    def test_listed_pair_trades_in_mock_mode(self):
        response = self.order()
        self.assertEqual(response.status_code, 200, response.data)
        self.assertGreater(balance(self.account_id, 'BTC').available,
                           Decimal('1'))

    def test_limit_order_cancel_unlocks(self):
        response = self.order(type='limit', price='60000', amount='0.01')
        self.assertEqual(response.status_code, 200, response.data)
        order_id = response.data['orderId']
        bal = balance(self.account_id)
        self.assertEqual(bal.available, Decimal('400'))
        self.assertEqual(bal.locked, Decimal('600'))
        response = self.client.post(
            f'/api/trade/order/{order_id}/cancel', {}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        bal = balance(self.account_id)
        self.assertEqual(bal.available, Decimal('1000'))
        self.assertEqual(bal.locked, Decimal('0'))
        self.assertEqual(Order.objects.get(id=order_id).status, 'canceled')
        # Double cancel conflicts, does not unlock twice.
        self.assertEqual(
            self.client.post(
                f'/api/trade/order/{order_id}/cancel', {},
                format='json').status_code, 409)

    @override_settings(ENABLE_MOCK_FINANCE=False)
    def test_production_gating_fails_closed(self):
        for url, body in [
            ('/api/trade/order',
             {'symbol': 'BTCUSDT', 'side': 'buy', 'type': 'market',
              'amount': '0.001'}),
            ('/api/futures/open',
             {'symbol': 'BTCUSDT', 'side': 'long', 'margin': '10'}),
            ('/api/options/trade',
             {'symbol': 'BTCUSDT', 'type': 'call',
              'strike_price': '68000', 'size': '1'}),
            ('/api/copytrade/copy',
             {'master_name': 'Alpha Whale', 'amount': '10'}),
            ('/api/earn/subscribe', {'asset': 'USDT', 'amount': '100'}),
            ('/api/invest/pledge', {'asset': 'USDT', 'amount': '100'}),
            ('/api/invest/quantify/buy', {'planId': 1, 'amount': '50'}),
            ('/api/p2p/order', {'ad_id': 1, 'crypto_amount': '10'}),
        ]:
            response = self.client.post(url, body, format='json')
            self.assertEqual(response.status_code, 503, (url, response.data))
            self.assertEqual(
                response.data.get('code'), 'mock_finance_disabled', url)
        # Options chain is display-only live market data now (not
        # mock finance); with providers unreachable in tests it is
        # either real data or an honest unavailable 503, never the
        # mock gate. Trading above stays gated.
        from unittest import mock as _mock
        from apps.trading import options_chain as _oc
        with _mock.patch.object(_oc, '_fetch_json', return_value=None):
            chain = self.client.get('/api/options/chain/BTCUSDT')
        self.assertEqual(chain.status_code, 503)
        self.assertEqual(chain.data.get('code'),
                         'options_chain_unavailable')
        self.assertEqual(
            self.client.get('/api/copytrade/masters').status_code, 503)
        self.assertEqual(
            self.client.get('/api/invest/quantify-plans').status_code, 503)
        # Nothing settled into withdrawable balance.
        self.assertEqual(balance(self.account_id).available, Decimal('1000'))


class EarnInvestTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.user = register(self.client, 'earner@example.com')
        self.account_id = self.user['user']['id']
        auth(self.client, self.user)
        set_balance(self.account_id, 'USDT', '1000')

    def subscribe(self, **overrides):
        body = {'asset': 'USDT', 'amount': '100'}
        body.update(overrides)
        return self.client.post('/api/earn/subscribe', body, format='json')

    def test_client_apy_ignored_server_plan_applies(self):
        response = self.subscribe(apy='999999')
        self.assertEqual(response.status_code, 200, response.data)
        stake = Stake.objects.get(id=response.data['stakeId'])
        self.assertEqual(stake.apy, Decimal('0.1200'))  # USDT plan
        self.assertEqual(stake.product_type, 'earn')
        # Unknown asset has no plan.
        self.assertEqual(
            self.subscribe(asset='DOGE').status_code, 400)

    def test_cross_product_redemption_blocked_and_yield_via_ledger(self):
        stake_id = self.subscribe(apy='999999').data['stakeId']
        # Earn stake cannot redeem through invest (the C3 cash-out).
        response = self.client.post(
            '/api/invest/redeem', {'stake_id': stake_id}, format='json')
        self.assertEqual(response.status_code, 404, response.data)
        # Backdate a year: yield is capped plan APY, credited once.
        Stake.objects.filter(id=stake_id).update(
            created_at=timezone.now() - timedelta(days=365))
        response = self.client.post(
            '/api/earn/redeem', {'stake_id': stake_id}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['principal'], '100.00000000')
        earned = Decimal(response.data['earned'])
        self.assertGreater(earned, Decimal('11'))
        self.assertLessEqual(earned, Decimal('12'))
        bal = balance(self.account_id)
        self.assertEqual(bal.available, Decimal('1000') + earned)
        self.assertEqual(bal.locked, Decimal('0'))

    def test_maturity_enforced(self):
        stake_id = self.subscribe(duration_days=30).data['stakeId']
        response = self.client.post(
            '/api/earn/redeem', {'stake_id': stake_id}, format='json')
        self.assertEqual(response.status_code, 409, response.data)
        self.assertEqual(response.data.get('code'), 'stake_locked')
        # Quantify plan locks until its maturity too, APY capped.
        response = self.client.post(
            '/api/invest/quantify/buy', {'planId': 6, 'amount': '10000'},
            format='json')
        self.assertEqual(response.status_code, 400)  # insufficient
        set_balance(self.account_id, 'USDT', '20000')
        response = self.client.post(
            '/api/invest/quantify/buy', {'planId': 1, 'amount': '50'},
            format='json')
        self.assertEqual(response.status_code, 200, response.data)
        stake = Stake.objects.get(id=response.data['stakeId'])
        self.assertLessEqual(stake.apy, Decimal('0.25'))
        self.assertEqual(stake.product_type, 'invest_quantify')
        response = self.client.post(
            '/api/invest/redeem', {'stake_id': stake.id}, format='json')
        self.assertEqual(response.status_code, 409, response.data)

    def test_pledge_redeem_only_via_invest(self):
        response = self.client.post(
            '/api/invest/pledge', {'asset': 'USDT', 'amount': '100'},
            format='json')
        self.assertEqual(response.status_code, 200, response.data)
        stake_id = response.data['stakeId']
        self.assertEqual(
            self.client.post(
                '/api/earn/redeem', {'stake_id': stake_id},
                format='json').status_code, 404)
        response = self.client.post(
            '/api/invest/redeem', {'stake_id': stake_id}, format='json')
        self.assertEqual(response.status_code, 200, response.data)

    @override_settings(ENABLE_MOCK_FINANCE=False)
    def test_principal_redeemable_in_production_without_yield(self):
        # Stake created directly (as if from before the gate).
        set_balance(self.account_id, 'USDT', '900', locked='100')
        stake = Stake.objects.create(
            user_id=self.account_id, asset='USDT', amount=Decimal('100'),
            apy=Decimal('0.12'), status='active', product_type='earn')
        Stake.objects.filter(id=stake.id).update(
            created_at=timezone.now() - timedelta(days=365))
        response = self.client.post(
            '/api/earn/redeem', {'stake_id': stake.id}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(Decimal(response.data['earned']), Decimal('0'))
        self.assertEqual(balance(self.account_id).available, Decimal('1000'))


class P2PEscrowTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.merchant = register(self.client, 'merchant@example.com')
        self.buyer = register(self.client, 'buyer@example.com')
        self.merchant_id = self.merchant['user']['id']
        self.buyer_id = self.buyer['user']['id']
        GoalignAccount.objects.filter(id=self.merchant_id).update(
            display_name=None)
        set_balance(self.merchant_id, 'USDT', '1000')
        set_balance(self.buyer_id, 'USDT', '0')
        self.ad = P2PAd.objects.create(
            user_id=self.merchant_id, type='sell', asset='USDT',
            fiat='USD', price=Decimal('1.01'),
            total_amount=Decimal('500'), available_amount=Decimal('500'),
            min_limit=Decimal('100'), max_limit=Decimal('5000'),
            payment_methods=['Bank Transfer'], status='active')

    def order(self, tokens=None, **overrides):
        auth(self.client, tokens or self.buyer)
        body = {'ad_id': self.ad.id, 'crypto_amount': '200',
                'payment_method': 'Bank Transfer'}
        body.update(overrides)
        return self.client.post('/api/p2p/order', body, format='json')

    def test_public_ads_do_not_leak_merchant_email(self):
        response = APIClient().get('/api/p2p/ads')
        self.assertEqual(response.status_code, 200)
        ad = response.data['ads'][0]
        self.assertNotIn('merchant@example.com', str(ad))
        self.assertEqual(ad['merchant_name'],
                         f"Merchant #{self.merchant_id}")

    def test_escrow_lock_checks_and_admin_release(self):
        # Self-trade, limits, payment method, positive amount.
        self.assertEqual(
            self.order(tokens=self.merchant).status_code, 400)
        self.assertEqual(
            self.order(crypto_amount='10').status_code, 400)  # below min
        self.assertEqual(
            self.order(crypto_amount='600').status_code, 400)  # > available
        self.assertEqual(
            self.order(crypto_amount='-5').status_code, 400)
        self.assertEqual(
            self.order(payment_method='Cash').status_code, 400)

        response = self.order()
        self.assertEqual(response.status_code, 200, response.data)
        order = P2POrder.objects.get(id=response.data['orderId'])
        self.assertTrue(order.escrow_locked)
        merchant_bal = balance(self.merchant_id)
        self.assertEqual(merchant_bal.available, Decimal('800'))
        self.assertEqual(merchant_bal.locked, Decimal('200'))
        self.ad.refresh_from_db()
        self.assertEqual(self.ad.available_amount, Decimal('300'))

        # Django-admin release actually moves escrow to the buyer.
        staff = User.objects.create_user(
            username='p2p-admin', email='p2p-admin@example.com',
            password=PASSWORD, is_staff=True)
        staff.groups.add(Group.objects.get_or_create(name='ADMIN')[0])
        staff_account, _ = GoalignAccount.objects.get_or_create(
            email=staff.email, defaults={'is_admin': True})
        enrol_totp(staff_account.id)
        admin_client = Client()
        admin_client.force_login(staff)
        admin_client.post('/admin/api/p2p-dispute-action/', {
            'order_id': order.id, 'action': 'release_to_buyer',
            'reason': 'paid', 'totp_code': totp_code(),
        })
        order.refresh_from_db()
        self.assertEqual(order.status, 'completed')
        self.assertFalse(order.escrow_locked)
        self.assertEqual(balance(self.buyer_id).available, Decimal('200'))
        merchant_bal = balance(self.merchant_id)
        self.assertEqual(merchant_bal.locked, Decimal('0'))
        self.assertEqual(merchant_bal.total, Decimal('800'))
        # Releasing again does not pay twice.
        admin_client.post('/admin/api/p2p-dispute-action/', {
            'order_id': order.id, 'action': 'release_to_buyer',
            'totp_code': totp_code(),
        })
        self.assertEqual(balance(self.buyer_id).available, Decimal('200'))

    def test_admin_refund_unlocks_to_seller(self):
        order_id = self.order().data['orderId']
        staff = User.objects.create_user(
            username='p2p-admin2', email='p2p-admin2@example.com',
            password=PASSWORD, is_staff=True)
        staff.groups.add(Group.objects.get_or_create(name='ADMIN')[0])
        staff_account, _ = GoalignAccount.objects.get_or_create(
            email=staff.email, defaults={'is_admin': True})
        enrol_totp(staff_account.id)
        admin_client = Client()
        admin_client.force_login(staff)
        admin_client.post('/admin/api/p2p-dispute-action/', {
            'order_id': order_id, 'action': 'refund_to_seller',
            'totp_code': totp_code(),
        })
        order = P2POrder.objects.get(id=order_id)
        self.assertEqual(order.status, 'canceled')
        merchant_bal = balance(self.merchant_id)
        self.assertEqual(merchant_bal.available, Decimal('1000'))
        self.assertEqual(merchant_bal.locked, Decimal('0'))
        self.ad.refresh_from_db()
        self.assertEqual(self.ad.available_amount, Decimal('500'))

    def test_legacy_order_without_escrow_refused(self):
        order = P2POrder.objects.create(
            ad=self.ad, buyer_id=self.buyer_id,
            seller_id=self.merchant_id, asset='USDT', fiat='USD',
            crypto_amount=Decimal('200'), fiat_amount=Decimal('202'),
            price=Decimal('1.01'), status='pending',
            payment_method='Bank Transfer', escrow_locked=False)
        staff = User.objects.create_user(
            username='p2p-admin3', email='p2p-admin3@example.com',
            password=PASSWORD, is_staff=True)
        staff.groups.add(Group.objects.get_or_create(name='ADMIN')[0])
        staff_account, _ = GoalignAccount.objects.get_or_create(
            email=staff.email, defaults={'is_admin': True})
        enrol_totp(staff_account.id)
        admin_client = Client()
        admin_client.force_login(staff)
        admin_client.post('/admin/api/p2p-dispute-action/', {
            'order_id': order.id, 'action': 'release_to_buyer',
            'totp_code': totp_code(),
        })
        order.refresh_from_db()
        self.assertEqual(order.status, 'pending')
        self.assertEqual(balance(self.buyer_id).available, Decimal('0'))


class MarketKlineProxyTests(TestCase):
    """Chart-history proxy: allowlisted params only, authenticated,
    upstream mocked (no network in tests)."""

    URL = '/api/market/kline'

    def setUp(self):
        cache.clear()
        self.client = APIClient()
        tokens = register(self.client, 'market@example.com')
        auth(self.client, tokens)

    def test_requires_auth(self):
        anon = APIClient()
        response = anon.get(self.URL, {
            'category': 'spot', 'symbol': 'BTCUSDT', 'interval': '1'})
        self.assertEqual(response.status_code, 401)

    def test_rejects_non_allowlisted_params(self):
        from unittest.mock import patch
        with patch('apps.trading.market.fetch_bybit_kline') as fetch:
            for params in (
                {'category': 'inverse', 'symbol': 'BTCUSDT', 'interval': '1'},
                {'category': 'spot', 'symbol': '../../etc', 'interval': '1'},
                {'category': 'spot', 'symbol': 'BTCUSDT', 'interval': '7'},
                {'category': 'spot', 'symbol': 'BTCUSDT',
                 'interval': '1', 'limit': '99999'},
                {'category': 'spot', 'symbol': 'BTCUSDT',
                 'interval': '1', 'limit': 'abc'},
            ):
                response = self.client.get(self.URL, params)
                self.assertEqual(response.status_code, 400, params)
            fetch.assert_not_called()

    def test_proxies_and_caches_upstream_payload(self):
        from unittest.mock import patch
        payload = {'retCode': 0, 'result': {'list': [
            ['1700000000000', '1', '2', '0.5', '1.5', '10', '15']]}}
        with patch('apps.trading.market.fetch_bybit_kline',
                   return_value=payload) as fetch:
            params = {'category': 'spot', 'symbol': 'btcusdt',
                      'interval': '60', 'limit': '200'}
            first = self.client.get(self.URL, params)
            second = self.client.get(self.URL, params)
        self.assertEqual(first.status_code, 200)
        self.assertEqual(first.data['result']['list'][0][4], '1.5')
        self.assertEqual(second.status_code, 200)
        fetch.assert_called_once_with('spot', 'BTCUSDT', '60', 200)

    def test_upstream_failure_is_502_not_crash(self):
        from unittest.mock import patch
        with patch('apps.trading.market.fetch_bybit_kline',
                   return_value=None), \
                patch('apps.trading.market.fetch_okx_kline',
                      return_value=None):
            response = self.client.get(self.URL, {
                'category': 'linear', 'symbol': 'BTCUSDT',
                'interval': '1'})
        self.assertEqual(response.status_code, 502)
        self.assertIn('error', response.data)

    def test_upstream_error_code_is_502(self):
        from unittest.mock import patch
        with patch('apps.trading.market.fetch_bybit_kline',
                   return_value={'retCode': 10001, 'retMsg': 'bad'}), \
                patch('apps.trading.market.fetch_okx_kline',
                      return_value=None):
            response = self.client.get(self.URL, {
                'category': 'spot', 'symbol': 'NOPEUSDT',
                'interval': '1'})
        self.assertEqual(response.status_code, 502)

    def test_okx_fallback_when_bybit_unavailable(self):
        from unittest.mock import patch
        okx_payload = {'retCode': 0, 'result': {'list': [
            ['1700000000000', '1', '2', '0.5', '1.5', '10', '15']]}}
        with patch('apps.trading.market.fetch_bybit_kline',
                   return_value=None), \
                patch('apps.trading.market.fetch_okx_kline',
                      return_value=okx_payload) as okx:
            response = self.client.get(self.URL, {
                'category': 'spot', 'symbol': 'BTCUSDT',
                'interval': '60'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['result']['list'][0][4], '1.5')
        okx.assert_called_once_with('spot', 'BTCUSDT', '60', 200)

    def test_okx_inst_id_mapping(self):
        from apps.trading.market import _okx_inst_id
        self.assertEqual(_okx_inst_id('spot', 'BTCUSDT'), 'BTC-USDT')
        self.assertEqual(
            _okx_inst_id('linear', 'ETHUSDT'), 'ETH-USDT-SWAP')
        self.assertIsNone(_okx_inst_id('spot', 'BTC'))
