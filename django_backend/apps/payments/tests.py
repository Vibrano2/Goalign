import hashlib
import hmac
import json
import uuid
from decimal import Decimal
from unittest.mock import MagicMock, patch

from django.contrib.auth.models import Group
from django.core.cache import cache
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from apps.authentication.models import GoalignAccount
from apps.ledger.services import post_ledger_transaction
from apps.wallets.models import Balance, WithdrawalRequest

from .client import IvorypayClient, IvorypayError, IvorypayUnavailable
from .models import IvorypayPayment, IvorypayWebhookEvent, VipPlan, VipSubscription
from .services import reconcile_payment

SECRET = 'sk_test_secret'
STRONG_PASSWORD = 'Str0ng!Passw0rd#42'

IVORYPAY_SETTINGS = dict(
    IVORYPAY_ENABLED=True,
    IVORYPAY_SECRET_KEY=SECRET,
    IVORYPAY_ENVIRONMENT='TEST',
    ENABLE_MOCK_FINANCE=False,
)


class FakeIvorypayClient:
    """Stand-in for IvorypayClient; tests set class-level behavior."""

    collection_response = {}
    collection_error = None
    verify_response = {}
    verify_error = None
    crypto_payout_response = {'status': 'PENDING'}
    crypto_payout_error = None
    fiat_payout_response = {'status': 'PENDING'}
    fiat_payout_error = None
    blockchain_response = {'address': '0xPERMANENT', 'customerId': 'cust-1'}
    balance_response = {'breakDown': [
        {'currency': 'USDT', 'balance': Decimal('100000')},
        {'currency': 'USDC', 'balance': Decimal('100000')},
    ]}
    quote_response = {'totalAmountInCrypto': Decimal('41'),
                      'payoutTermsVersion': Decimal('1'),
                      'payoutQuoteFingerprint': 'f' * 64}
    banks_response = [
        {'id': 'b1', 'name': 'Access Bank', 'code': '044',
         'country': 'NG', 'currency': 'NGN'},
        {'id': 'b2', 'name': 'Equity Bank Kenya', 'code': '68',
         'country': 'KE', 'currency': 'KES'},
        {'id': 'b3', 'name': 'GTBank', 'code': '058',
         'country': 'NG', 'currency': 'NGN'},
    ]
    banks_error = None
    resolve_response = {'accountName': 'Jane Doe',
                        'accountNumber': '0123456789', 'bankCode': '044'}
    resolve_error = None
    supported_payout_response = [
        {'network': 'BSC_MAINNET', 'tokens': ['USDT', 'USDC']},
        {'network': 'POLYGON', 'tokens': ['USDT', 'USDC']},
        {'network': 'MAINNET', 'tokens': ['USDT', 'USDC', 'ETH']},
        {'network': 'SOLANA', 'tokens': ['USDT', 'USDC', 'SOL']},
        {'network': 'BITCOIN', 'tokens': ['BTC']},
        {'network': 'BSC_TESTNET', 'tokens': ['USDT', 'USDC']},
    ]
    supported_payout_error = None
    plan_response = {'planCode': 'PLN-VIP1'}
    plan_error = None
    subscription_response = {
        'approvalUrl': 'https://checkout.ivorypay.io/subscription/CHK1'}
    subscription_error = None
    cancel_response = {'status': 'CANCELLED'}
    cancel_error = None
    reapproval_response = {
        'approvalUrl': 'https://checkout.ivorypay.io/subscription/RE1'}
    reapproval_error = None
    calls = []

    def __init__(self, *args, **kwargs):
        pass

    @classmethod
    def reset(cls):
        cls.collection_response = {}
        cls.collection_error = None
        cls.verify_response = {}
        cls.verify_error = None
        cls.crypto_payout_response = {'status': 'PENDING'}
        cls.crypto_payout_error = None
        cls.fiat_payout_response = {'status': 'PENDING'}
        cls.fiat_payout_error = None
        cls.blockchain_response = {
            'address': '0xPERMANENT', 'customerId': 'cust-1'}
        cls.balance_response = {'breakDown': [
            {'currency': 'USDT', 'balance': Decimal('100000')},
            {'currency': 'USDC', 'balance': Decimal('100000')},
        ]}
        cls.quote_response = {'totalAmountInCrypto': Decimal('41'),
                              'payoutTermsVersion': Decimal('1'),
                              'payoutQuoteFingerprint': 'f' * 64}
        cls.quote_deposit_error = None
        cls.banks_response = [
            {'id': 'b1', 'name': 'Access Bank', 'code': '044',
             'country': 'NG', 'currency': 'NGN'},
            {'id': 'b2', 'name': 'Equity Bank Kenya', 'code': '68',
             'country': 'KE', 'currency': 'KES'},
            {'id': 'b3', 'name': 'GTBank', 'code': '058',
             'country': 'NG', 'currency': 'NGN'},
        ]
        cls.banks_error = None
        cls.resolve_response = {'accountName': 'Jane Doe',
                                'accountNumber': '0123456789',
                                'bankCode': '044'}
        cls.resolve_error = None
        cls.supported_payout_response = [
            {'network': 'BSC_MAINNET', 'tokens': ['USDT', 'USDC']},
            {'network': 'POLYGON', 'tokens': ['USDT', 'USDC']},
            {'network': 'MAINNET', 'tokens': ['USDT', 'USDC', 'ETH']},
            {'network': 'SOLANA', 'tokens': ['USDT', 'USDC', 'SOL']},
            {'network': 'BITCOIN', 'tokens': ['BTC']},
            {'network': 'BSC_TESTNET', 'tokens': ['USDT', 'USDC']},
        ]
        cls.supported_payout_error = None
        cls.plan_response = {'planCode': 'PLN-VIP1'}
        cls.plan_error = None
        cls.subscription_response = {
            'approvalUrl': 'https://checkout.ivorypay.io/subscription/CHK1'}
        cls.subscription_error = None
        cls.cancel_response = {'status': 'CANCELLED'}
        cls.cancel_error = None
        cls.reapproval_response = {
            'approvalUrl': 'https://checkout.ivorypay.io/subscription/RE1'}
        cls.reapproval_error = None
        cls.calls = []

    def create_collection(self, payload):
        type(self).calls.append(('create_collection', payload))
        if type(self).collection_error:
            raise type(self).collection_error
        return type(self).collection_response

    def verify_transaction(self, reference):
        type(self).calls.append(('verify_transaction', reference))
        if type(self).verify_error:
            raise type(self).verify_error
        return type(self).verify_response

    def create_crypto_payout(self, payload):
        type(self).calls.append(('create_crypto_payout', payload))
        if type(self).crypto_payout_error:
            raise type(self).crypto_payout_error
        return type(self).crypto_payout_response

    def create_fiat_payout(self, payload):
        type(self).calls.append(('create_fiat_payout', payload))
        if type(self).fiat_payout_error:
            raise type(self).fiat_payout_error
        return type(self).fiat_payout_response

    def get_balance(self, fiat_currency='USD'):
        type(self).calls.append(('get_balance', fiat_currency))
        return type(self).balance_response

    def quote_crypto_payout(self, *args):
        type(self).calls.append(('quote_crypto_payout', args))
        return type(self).quote_response

    def quote_fiat_payout(self, *args):
        type(self).calls.append(('quote_fiat_payout', args))
        return type(self).quote_response

    quote_deposit_response = {'paymentQuote': {
        'currency': 'XOF', 'feeBearer': 'CUSTOMER',
        'principalAmount': Decimal('10000'),
        'platformFee': Decimal('270'), 'businessFee': Decimal('0'),
        'totalAmount': Decimal('10270'),
        'merchantNetAmount': Decimal('10000'),
        'collectionQuote': 'opaque-token',
        'expiresAt': '2026-12-21T13:05:00.000Z',
    }}
    quote_deposit_error = None

    def get_collection_quote(self, params):
        type(self).calls.append(('get_collection_quote', params))
        if type(self).quote_deposit_error:
            raise type(self).quote_deposit_error
        return type(self).quote_deposit_response

    def create_blockchain_account(self, payload):
        type(self).calls.append(('create_blockchain_account', payload))
        return type(self).blockchain_response

    def list_payout_banks(self):
        type(self).calls.append(('list_payout_banks', None))
        if type(self).banks_error:
            raise type(self).banks_error
        return type(self).banks_response

    def resolve_payout_account(self, payload):
        type(self).calls.append(('resolve_payout_account', payload))
        if type(self).resolve_error:
            raise type(self).resolve_error
        return type(self).resolve_response

    def create_subscription_plan(self, payload):
        type(self).calls.append(('create_subscription_plan', payload))
        if type(self).plan_error:
            raise type(self).plan_error
        return type(self).plan_response

    def create_subscription(self, payload):
        type(self).calls.append(('create_subscription', payload))
        if type(self).subscription_error:
            raise type(self).subscription_error
        return type(self).subscription_response

    def cancel_subscription(self, sub_code):
        type(self).calls.append(('cancel_subscription', sub_code))
        if type(self).cancel_error:
            raise type(self).cancel_error
        return type(self).cancel_response

    def get_subscription_reapproval_url(self, sub_code):
        type(self).calls.append(('get_subscription_reapproval_url', sub_code))
        if type(self).reapproval_error:
            raise type(self).reapproval_error
        return type(self).reapproval_response

    def get_subscription(self, subscription_id):
        type(self).calls.append(('get_subscription', subscription_id))
        return {'id': subscription_id, 'status': 'ACTIVE'}

    def get_supported_payout_network_tokens(self):
        type(self).calls.append(
            ('get_supported_payout_network_tokens', None))
        if type(self).supported_payout_error:
            raise type(self).supported_payout_error
        return type(self).supported_payout_response


def sign(data, secret=SECRET):
    compact = json.dumps(data, separators=(',', ':')).encode('utf-8')
    return hmac.new(
        secret.encode('utf-8'), compact, hashlib.sha512).hexdigest()


@override_settings(**IVORYPAY_SETTINGS)
class IvorypayBaseTest(TestCase):
    def setUp(self):
        cache.clear()
        FakeIvorypayClient.reset()
        self.client = APIClient()
        self.patcher = patch(
            'apps.payments.services.IvorypayClient', FakeIvorypayClient)
        self.patcher.start()
        self.addCleanup(self.patcher.stop)
        self.vip_patcher = patch(
            'apps.payments.vip.IvorypayClient', FakeIvorypayClient)
        self.vip_patcher.start()
        self.addCleanup(self.vip_patcher.stop)

    def register(self, email='user@example.com'):
        response = self.client.post(
            '/api/auth/register',
            {'email': email, 'password': STRONG_PASSWORD},
            format='json')
        assert response.status_code == 201, response.data
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {response.data['access']}")
        return GoalignAccount.objects.get(email=email)

    def fund(self, account, amount='100', asset='USDT'):
        post_ledger_transaction(
            reference_id=f'FUND_{uuid.uuid4().hex[:12]}',
            transaction_type='TEST_FUND',
            description='test funding',
            entries=[
                {'user': None, 'account_type': 'system', 'asset': asset,
                 'direction': 'debit', 'amount': Decimal(amount)},
                {'user': account, 'account_type': 'spot', 'asset': asset,
                 'direction': 'credit', 'amount': Decimal(amount)},
            ])

    def make_admin(self, email='admin@example.com'):
        account = self.register(email)
        group, _ = Group.objects.get_or_create(name='ADMIN')
        from django.contrib.auth.models import User
        User.objects.get(email=email).groups.add(group)
        return account

    def request_withdrawal(self, **overrides):
        body = {
            'asset': 'USDT', 'amount': '40',
            'address': '0xDEST', 'network': 'BSC_MAINNET',
            'idempotencyKey': uuid.uuid4().hex,
        }
        body.update(overrides)
        return self.client.post('/api/wallet/withdraw', body, format='json')

    def balance(self, account, asset='USDT'):
        row = Balance.objects.filter(
            user_id=account.id, asset=asset, account_type='spot').first()
        return row.available if row else Decimal('0')

    def create_crypto_deposit(self, amount='10'):
        FakeIvorypayClient.collection_response = {
            'reference': 'x',
            'collectionDetails': {
                'network': 'BSC_TESTNET', 'address': '0xCOLLECT'},
            'amountInCrypto': Decimal('10.5'),
            'amountInFiat': Decimal('15000'),
            'fiatCurrency': 'NGN',
            'currency': 'USDT',
            'expiresAt': '2026-12-21T13:00:00.000Z',
        }
        return self.client.post(
            '/api/wallet/deposit/ivorypay',
            {'method': 'crypto', 'token': 'USDT',
             'network': 'BSC_TESTNET', 'amount': amount},
            format='json')

    def webhook(self, event, data, secret=SECRET, signature=None):
        body = json.dumps(
            {'event': event, 'data': data}, separators=(',', ':'))
        return self.client.post(
            '/api/webhooks/ivorypay', data=body,
            content_type='application/json',
            HTTP_X_IVORYPAY_SIGNATURE=signature or sign(data, secret))


class ClientHeaderTests(TestCase):
    @override_settings(IVORYPAY_SECRET_KEY=SECRET)
    def test_explicit_user_agent_and_raw_auth_header(self):
        captured = {}

        class FakeResponse:
            status = 200

            def read(self):
                return b'{"success": true, "message": "ok", "data": {"a": 1.5}}'

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        def fake_urlopen(request, timeout=None):
            captured['headers'] = dict(request.header_items())
            captured['url'] = request.full_url
            captured['body'] = request.data
            return FakeResponse()

        with patch('apps.payments.client.urllib.request.urlopen',
                   fake_urlopen):
            data = IvorypayClient().create_collection(
                {'amount': Decimal('10.5'), 'reference': 'r1'})
        headers = {k.lower(): v for k, v in captured['headers'].items()}
        # Cloudflare bans the default Python-urllib signature (1010).
        self.assertEqual(headers['user-agent'], 'Goalign-Backend/1.0')
        self.assertEqual(headers['authorization'], SECRET)
        self.assertEqual(data['a'], Decimal('1.5'))  # no float leakage
        self.assertIn(b'"amount": 10.5', captured['body'])


class DepositCreateTests(IvorypayBaseTest):
    def test_create_crypto_deposit_saves_reference_first(self):
        account = self.register()
        response = self.create_crypto_deposit()
        self.assertEqual(response.status_code, 201, response.data)
        payment = IvorypayPayment.objects.get(account=account)
        self.assertEqual(
            response.data['payment']['reference'], str(payment.reference))
        self.assertEqual(payment.expected_amount, Decimal('10.5'))
        self.assertEqual(
            payment.collection_details['address'], '0xCOLLECT')
        kind, payload = FakeIvorypayClient.calls[0]
        self.assertEqual(kind, 'create_collection')
        self.assertEqual(payload['reference'], str(payment.reference))
        self.assertEqual(payload['type'], 'CRYPTO')
        self.assertEqual(payload['chain'], 'BSC_TESTNET')

    def test_create_fiat_mobile_money_deposit(self):
        self.register()
        FakeIvorypayClient.collection_response = {
            'collectionDetails': {'checkoutUrl': 'https://checkout.example/x'},
            'amountInFiat': Decimal('10010'),
            'fiatCurrency': 'XOF', 'currency': 'USDT',
        }
        response = self.client.post(
            '/api/wallet/deposit/ivorypay',
            {'method': 'mobile_money', 'fiat_currency': 'XOF',
             'amount': '10000', 'phone_number': '+221771234567'},
            format='json')
        self.assertEqual(response.status_code, 201, response.data)
        payment = IvorypayPayment.objects.get()
        self.assertEqual(payment.method, 'mobile_money')
        self.assertEqual(payment.expected_amount, Decimal('10010'))
        _, payload = FakeIvorypayClient.calls[0]
        self.assertEqual(payload['type'], 'FIAT')
        self.assertEqual(payload['phoneNumber'], '+221771234567')

    def test_validation_rejects_bad_network_and_amount(self):
        self.register()
        for body in (
            {'method': 'crypto', 'token': 'USDT', 'network': 'TRON',
             'amount': '10'},
            {'method': 'crypto', 'token': 'DOGE', 'network': 'BSC_MAINNET',
             'amount': '10'},
            {'method': 'crypto', 'token': 'USDT', 'network': 'BSC_MAINNET',
             'amount': '-5'},
            {'method': 'mobile_money', 'fiat_currency': 'XOF',
             'amount': '100.5', 'phone_number': '+221771234567'},
            {'method': 'mobile_money', 'fiat_currency': 'NGN',
             'amount': '100', 'phone_number': '+2348012345678'},
        ):
            response = self.client.post(
                '/api/wallet/deposit/ivorypay', body, format='json')
            self.assertEqual(response.status_code, 400, body)
        self.assertEqual(IvorypayPayment.objects.count(), 0)

    def test_provider_rejection_marks_failed(self):
        self.register()
        FakeIvorypayClient.collection_error = IvorypayError(
            'Currency not enabled', 400, 'COLLECTION_CURRENCY_NOT_ENABLED')
        response = self.create_crypto_deposit()
        self.assertEqual(response.status_code, 400)
        self.assertEqual(IvorypayPayment.objects.get().status, 'failed')

    @override_settings(IVORYPAY_ENABLED=True, IVORYPAY_SECRET_KEY='')
    def test_enabled_without_key_fails_closed_503(self):
        self.register()
        response = self.create_crypto_deposit()
        self.assertEqual(response.status_code, 503)
        self.assertEqual(IvorypayPayment.objects.count(), 0)

    @override_settings(IVORYPAY_ENABLED=False)
    def test_disabled_503(self):
        self.register()
        self.assertEqual(self.create_crypto_deposit().status_code, 503)


class WebhookDepositTests(IvorypayBaseTest):
    def _success_data(self, reference, **overrides):
        data = {
            'reference': reference,
            'status': 'SUCCESS',
            'token': 'USDT',
            'expectedAmountInCrypto': 10.5,
            'receivedAmountInCrypto': 10.5,
            'settledAmountInCrypto': 10,
            'cryptoTransactionHash': '0xabc',
            'environment': 'TEST',
        }
        data.update(overrides)
        return data

    def test_webhook_success_credits_settled_once_despite_duplicates(self):
        account = self.register()
        reference = self.create_crypto_deposit().data['payment']['reference']
        data = self._success_data(reference)
        FakeIvorypayClient.verify_response = {
            **data,
            'expectedAmountInCrypto': Decimal('10.5'),
            'receivedAmountInCrypto': Decimal('10.5'),
            'settledAmountInCrypto': Decimal('10'),
        }
        first = self.webhook('cryptoCollection.success', data)
        second = self.webhook('cryptoCollection.success', data)
        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        self.assertTrue(second.data.get('duplicate'))
        self.assertEqual(self.balance(account), Decimal('10'))
        payment = IvorypayPayment.objects.get(reference=reference)
        self.assertTrue(payment.fulfilled)
        self.assertEqual(payment.credited_amount, Decimal('10'))
        self.assertEqual(IvorypayWebhookEvent.objects.count(), 1)

    def test_invalid_signature_rejected_no_credit(self):
        account = self.register()
        reference = self.create_crypto_deposit().data['payment']['reference']
        data = self._success_data(reference)
        response = self.webhook(
            'cryptoCollection.success', data, signature='0' * 128)
        self.assertEqual(response.status_code, 401)
        self.assertEqual(self.balance(account), Decimal('0'))

    def test_tampered_body_rejected(self):
        account = self.register()
        reference = self.create_crypto_deposit().data['payment']['reference']
        data = self._success_data(reference)
        signature = sign(data)
        tampered = {**data, 'settledAmountInCrypto': 9999}
        response = self.webhook(
            'cryptoCollection.success', tampered, signature=signature)
        self.assertEqual(response.status_code, 401)
        self.assertEqual(self.balance(account), Decimal('0'))

    def test_amount_mismatch_does_not_credit(self):
        account = self.register()
        reference = self.create_crypto_deposit().data['payment']['reference']
        payment = IvorypayPayment.objects.get(reference=reference)
        reconcile_payment(payment, {
            'status': 'SUCCESS', 'token': 'USDT',
            'expectedAmountInCrypto': Decimal('10.5'),
            'receivedAmountInCrypto': Decimal('5'),
            'settledAmountInCrypto': Decimal('5'),
        })
        payment.refresh_from_db()
        self.assertEqual(payment.status, 'mismatch')
        self.assertFalse(payment.fulfilled)
        self.assertEqual(self.balance(account), Decimal('0'))

    def test_failed_and_expired_no_credit(self):
        account = self.register()
        for status_value in ('FAILED', 'EXPIRED'):
            reference = self.create_crypto_deposit().data['payment']['reference']
            data = {'reference': reference, 'status': status_value,
                    'token': 'USDT'}
            FakeIvorypayClient.verify_response = dict(data)
            response = self.webhook('cryptoCollection.failed', data)
            self.assertEqual(response.status_code, 200)
            payment = IvorypayPayment.objects.get(reference=reference)
            self.assertEqual(payment.status, status_value.lower())
        self.assertEqual(self.balance(account), Decimal('0'))

    def test_status_endpoint_reconciles_missed_webhook(self):
        account = self.register()
        reference = self.create_crypto_deposit().data['payment']['reference']
        FakeIvorypayClient.verify_response = {
            'reference': reference, 'status': 'SUCCESS', 'token': 'USDT',
            'expectedAmountInCrypto': Decimal('10.5'),
            'receivedAmountInCrypto': Decimal('10.5'),
            'settledAmountInCrypto': Decimal('10'),
            'cryptoTransactionHash': '0xabc',
        }
        response = self.client.get(
            f'/api/wallet/deposit/ivorypay/{reference}')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['payment']['status'], 'success')
        self.assertEqual(self.balance(account), Decimal('10'))

    def test_cross_account_status_404(self):
        self.register('owner@example.com')
        reference = self.create_crypto_deposit().data['payment']['reference']
        self.register('other@example.com')
        response = self.client.get(
            f'/api/wallet/deposit/ivorypay/{reference}')
        self.assertEqual(response.status_code, 404)

    def test_permanent_address_and_deposit_credit(self):
        account = self.register()
        response = self.client.get(
            '/api/wallet/deposit-address?coin=USDT&network=BSC_TESTNET')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['address'], '0xPERMANENT')
        data = {
            'status': 'SUCCESS', 'token': 'USDT', 'address': '0xPERMANENT',
            'receivedAmountInCrypto': 25, 'settledAmountInCrypto': 24.5,
            'cryptoTransactionHash': '0xperm1', 'environment': 'TEST',
        }
        self.assertEqual(
            self.webhook('permanentWalletDeposit.success', data).status_code,
            200)
        self.assertEqual(
            self.webhook('permanentWalletDeposit.success', data).status_code,
            200)
        self.assertEqual(self.balance(account), Decimal('24.5'))


class WithdrawalPayoutTests(IvorypayBaseTest):
    def test_withdraw_request_works_without_mock_finance(self):
        account = self.register()
        self.fund(account)
        response = self.request_withdrawal()
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(self.balance(account), Decimal('60'))

    def test_admin_pay_crypto_then_webhook_completes_with_txid(self):
        account = self.register()
        self.fund(account)
        wd_id = self.request_withdrawal().data['withdrawalId']
        self.make_admin()
        response = self.client.post(
            f'/api/admin/withdrawals/{wd_id}/pay-ivorypay', {},
            format='json')
        self.assertEqual(response.status_code, 200, response.data)
        reference = response.data['payment']['reference']
        wd = WithdrawalRequest.objects.get(withdrawal_uuid=wd_id)
        self.assertEqual(wd.status, 'processing')
        kind, payload = FakeIvorypayClient.calls[-1]
        self.assertEqual(kind, 'create_crypto_payout')
        self.assertEqual(payload['amount'], Decimal('40'))
        self.assertEqual(payload['reference'], reference)

        # Double-pay guard: second click sends nothing.
        again = self.client.post(
            f'/api/admin/withdrawals/{wd_id}/pay-ivorypay', {},
            format='json')
        self.assertEqual(again.status_code, 409)
        payout_calls = [c for c in FakeIvorypayClient.calls
                        if c[0] == 'create_crypto_payout']
        self.assertEqual(len(payout_calls), 1)

        data = {
            'reference': reference, 'status': 'SUCCESS', 'token': 'USDT',
            'cryptoTransactionHash': '0xpayouthash', 'environment': 'TEST',
        }
        FakeIvorypayClient.verify_response = dict(data)
        self.assertEqual(
            self.webhook('cryptoPayout.success', data).status_code, 200)
        wd.refresh_from_db()
        self.assertEqual(wd.status, 'completed')
        self.assertEqual(wd.provider_txid, '0xpayouthash')
        self.assertEqual(self.balance(account), Decimal('60'))

    def test_payout_failure_refunds_once(self):
        account = self.register()
        self.fund(account)
        wd_id = self.request_withdrawal().data['withdrawalId']
        self.make_admin()
        reference = self.client.post(
            f'/api/admin/withdrawals/{wd_id}/pay-ivorypay', {},
            format='json').data['payment']['reference']
        data = {'reference': reference, 'status': 'FAILED',
                'token': 'USDT', 'failureReason': 'network error'}
        FakeIvorypayClient.verify_response = dict(data)
        self.webhook('cryptoPayout.failed', data)
        # Redelivery with different payload shape must not refund twice.
        data2 = {**data, 'failureReason': 'network error (retry)'}
        FakeIvorypayClient.verify_response = dict(data2)
        self.webhook('cryptoPayout.failed', data2)
        wd = WithdrawalRequest.objects.get(withdrawal_uuid=wd_id)
        self.assertEqual(wd.status, 'failed')
        self.assertEqual(self.balance(account), Decimal('100'))

    def test_provider_rejection_refunds_and_marks_failed(self):
        account = self.register()
        self.fund(account)
        wd_id = self.request_withdrawal().data['withdrawalId']
        self.make_admin()
        FakeIvorypayClient.crypto_payout_error = IvorypayError(
            'Insufficient balance', 400)
        response = self.client.post(
            f'/api/admin/withdrawals/{wd_id}/pay-ivorypay', {},
            format='json')
        self.assertEqual(response.status_code, 400)
        wd = WithdrawalRequest.objects.get(withdrawal_uuid=wd_id)
        self.assertEqual(wd.status, 'failed')
        self.assertEqual(self.balance(account), Decimal('100'))

    def test_non_admin_cannot_pay(self):
        account = self.register()
        self.fund(account)
        wd_id = self.request_withdrawal().data['withdrawalId']
        response = self.client.post(
            f'/api/admin/withdrawals/{wd_id}/pay-ivorypay', {},
            format='json')
        self.assertEqual(response.status_code, 403)

    def test_fiat_mobile_money_withdrawal_payout(self):
        account = self.register()
        self.fund(account)
        response = self.request_withdrawal(
            address=None, network=None, payout_method='mobile_money',
            fiat_currency='XOF', account_number='+221771234567',
            bank_code='ORANGE_SEN')
        self.assertEqual(response.status_code, 200, response.data)
        wd_id = response.data['withdrawalId']
        self.make_admin()
        pay = self.client.post(
            f'/api/admin/withdrawals/{wd_id}/pay-ivorypay', {},
            format='json')
        self.assertEqual(pay.status_code, 200, pay.data)
        kind, payload = FakeIvorypayClient.calls[-1]
        self.assertEqual(kind, 'create_fiat_payout')
        self.assertEqual(payload['payoutMethod'], 'MOBILE_MONEY')
        self.assertEqual(payload['fiatCurrency'], 'XOF')
        self.assertEqual(payload['amount'], Decimal('40'))  # token units
        reference = pay.data['payment']['reference']
        data = {'reference': reference, 'status': 'SUCCESS',
                'token': 'USDT', 'environment': 'TEST'}
        FakeIvorypayClient.verify_response = dict(data)
        self.webhook('fiatPayout.success', data)
        wd = WithdrawalRequest.objects.get(withdrawal_uuid=wd_id)
        self.assertEqual(wd.status, 'completed')
        self.assertEqual(wd.provider_txid, f'ivorypay:{reference}')

    @override_settings(IVORYPAY_ENABLED=True, IVORYPAY_SECRET_KEY='')
    def test_pay_without_key_503(self):
        account = self.register()
        self.fund(account)
        wd_id = self.request_withdrawal().data['withdrawalId']
        self.make_admin()
        response = self.client.post(
            f'/api/admin/withdrawals/{wd_id}/pay-ivorypay', {},
            format='json')
        self.assertEqual(response.status_code, 503)
        wd = WithdrawalRequest.objects.get(withdrawal_uuid=wd_id)
        self.assertEqual(wd.status, 'pending')


    def test_insufficient_business_balance_leaves_withdrawal_pending(self):
        account = self.register()
        self.fund(account)
        wd_id = self.request_withdrawal().data['withdrawalId']
        self.make_admin()
        FakeIvorypayClient.balance_response = {'breakDown': [
            {'currency': 'USDT', 'balance': Decimal('10')}]}
        response = self.client.post(
            f'/api/admin/withdrawals/{wd_id}/pay-ivorypay', {},
            format='json')
        self.assertEqual(response.status_code, 400)
        self.assertIn('Insufficient Ivorypay business balance',
                      response.data['error'])
        wd = WithdrawalRequest.objects.get(withdrawal_uuid=wd_id)
        self.assertEqual(wd.status, 'pending')
        self.assertEqual(
            [c for c in FakeIvorypayClient.calls
             if c[0] == 'create_crypto_payout'], [])


    def test_currency_not_enabled_distinct_error(self):
        self.register()
        FakeIvorypayClient.collection_error = IvorypayError(
            'not enabled', 400, 'COLLECTION_CURRENCY_NOT_ENABLED')
        response = self.client.post(
            '/api/wallet/deposit/ivorypay',
            {'method': 'mobile_money', 'fiat_currency': 'XOF',
             'amount': '10000', 'phone_number': '+221771234567',
             'mobile_money_network': 'WAVE_SEN'},
            format='json')
        self.assertEqual(response.status_code, 400)
        self.assertIn('not enabled on the Ivorypay account',
                      response.data['error'])
        _, payload = FakeIvorypayClient.calls[0]
        self.assertEqual(payload['mobileMoneyNetwork'], 'WAVE_SEN')

    def test_fiat_settlement_retained_holds_credit(self):
        account = self.register()
        reference = self.create_crypto_deposit().data['payment']['reference']
        payment = IvorypayPayment.objects.get(reference=reference)
        reconcile_payment(payment, {
            'status': 'SUCCESS', 'token': 'USDT',
            'expectedAmountInCrypto': Decimal('10.5'),
            'receivedAmountInCrypto': Decimal('10.5'),
            'settledAmountInCrypto': Decimal('10'),
            'settlementCredit': {'amount': Decimal('15000'),
                                 'currency': 'NGN'},
        })
        payment.refresh_from_db()
        self.assertEqual(payment.status, 'processing')
        self.assertFalse(payment.fulfilled)
        self.assertEqual(self.balance(account), Decimal('0'))


    def test_mobile_money_phone_country_mismatch_rejected(self):
        self.register()
        response = self.client.post(
            '/api/wallet/deposit/ivorypay',
            {'method': 'mobile_money', 'fiat_currency': 'KES',
             'amount': '1000', 'phone_number': '+221771234567'},
            format='json')
        self.assertEqual(response.status_code, 400)
        self.assertIn('Phone country does not match', response.data['error'])

    def test_collection_not_approved_message(self):
        self.register()
        FakeIvorypayClient.collection_error = IvorypayError(
            'timeout', 400, 'COLLECTION_NOT_APPROVED')
        response = self.client.post(
            '/api/wallet/deposit/ivorypay',
            {'method': 'mobile_money', 'fiat_currency': 'XOF',
             'amount': '10000', 'phone_number': '+22997000000'},
            format='json')
        self.assertEqual(response.status_code, 400)
        self.assertIn('did not complete in time', response.data['error'])


    def test_quote_then_confirm_creates_with_token_and_principal(self):
        self.register()
        quote = self.client.post(
            '/api/wallet/deposit/ivorypay/quote',
            {'method': 'mobile_money', 'fiat_currency': 'XOF',
             'amount': '10000', 'phone_number': '+22997000000'},
            format='json')
        self.assertEqual(quote.status_code, 200, quote.data)
        self.assertEqual(quote.data['quote']['total_amount'], '10270')
        self.assertEqual(quote.data['quote']['fee_bearer'], 'CUSTOMER')
        kind, params = FakeIvorypayClient.calls[0]
        self.assertEqual(kind, 'get_collection_quote')
        self.assertEqual(params['quoteReference'], quote.data['reference'])
        self.assertEqual(params['amountType'], 'FIAT')
        self.assertEqual(params['source'], 'BUSINESS_API_FIAT_COLLECTION')
        self.assertEqual(params['context'], 'TEST')
        self.assertEqual(params['blockchain'], 'BSC_TESTNET')

        FakeIvorypayClient.collection_response = {
            'collectionDetails': {'paymentInstructions': {'steps': ['Dial']}},
            'amountInFiat': Decimal('10270'), 'fiatCurrency': 'XOF',
            'currency': 'USDT',
        }
        create = self.client.post(
            '/api/wallet/deposit/ivorypay',
            {'method': 'mobile_money', 'fiat_currency': 'XOF',
             'amount': '10000', 'phone_number': '+22997000000',
             'reference': quote.data['reference'],
             'collection_quote': 'opaque-token'},
            format='json')
        self.assertEqual(create.status_code, 201, create.data)
        kind, payload = FakeIvorypayClient.calls[-1]
        self.assertEqual(payload['amount'], Decimal('10000'))  # principal
        self.assertEqual(payload['collectionQuote'], 'opaque-token')
        self.assertEqual(payload['reference'], quote.data['reference'])

    def test_expired_quote_requires_requote(self):
        self.register()
        FakeIvorypayClient.collection_error = IvorypayError(
            'expired', 400, 'COLLECTION_QUOTE_EXPIRED')
        response = self.client.post(
            '/api/wallet/deposit/ivorypay',
            {'method': 'mobile_money', 'fiat_currency': 'XOF',
             'amount': '10000', 'phone_number': '+22997000000',
             'reference': str(uuid.uuid4()),
             'collection_quote': 'stale'},
            format='json')
        self.assertEqual(response.status_code, 400)
        self.assertIn('quoted total expired', response.data['error'])


    def test_static_account_deposit_event_ignored_safely(self):
        account = self.register()
        data = {'reference': str(uuid.uuid4()), 'status': 'SUCCESS',
                'settledAmountInCrypto': 50, 'token': 'USDT'}
        response = self.webhook('staticAccountDeposit.success', data)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.balance(account), Decimal('0'))
        self.assertEqual(IvorypayPayment.objects.count(), 0)


class PayoutBankDirectoryTests(IvorypayBaseTest):
    def test_banks_filtered_by_currency(self):
        self.register()
        response = self.client.get('/api/wallet/payout-banks?currency=NGN')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(
            [(b['name'], b['code']) for b in response.data['banks']],
            [('Access Bank', '044'), ('GTBank', '058')])
        self.assertIn(('list_payout_banks', None),
                      FakeIvorypayClient.calls)

    def test_banks_rejects_non_payout_currency(self):
        self.register()
        response = self.client.get('/api/wallet/payout-banks?currency=XAF')
        self.assertEqual(response.status_code, 400)
        self.assertEqual(FakeIvorypayClient.calls, [])

    def test_resolve_account_success(self):
        self.register()
        response = self.client.post(
            '/api/wallet/payout-account/resolve',
            {'account_number': '0123456789', 'bank_code': '044',
             'currency': 'NGN'},
            format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['account_name'], 'Jane Doe')
        self.assertTrue(response.data['name_verified'])
        kind, payload = FakeIvorypayClient.calls[-1]
        self.assertEqual(kind, 'resolve_payout_account')
        self.assertEqual(payload, {
            'accountNumber': '0123456789', 'bankCode': '044',
            'currency': 'NGN'})

    def test_resolve_invalid_account_and_validation(self):
        self.register()
        FakeIvorypayClient.resolve_error = IvorypayError(
            'Account not found', 400)
        response = self.client.post(
            '/api/wallet/payout-account/resolve',
            {'account_number': '0123456789', 'bank_code': '044',
             'currency': 'NGN'},
            format='json')
        self.assertEqual(response.status_code, 400)
        self.assertIn('Account not found', response.data['error'])
        # Local validation never reaches the provider.
        FakeIvorypayClient.calls = []
        for body in (
            {'account_number': 'abc', 'bank_code': '044',
             'currency': 'NGN'},
            {'account_number': '0123456789', 'bank_code': '',
             'currency': 'NGN'},
            {'account_number': '0123456789', 'bank_code': '044',
             'currency': 'XAF'},
            {'account_number': '0123456789', 'bank_code': '044',
             'currency': 'ZAR'},  # account_name required for ZAR
        ):
            response = self.client.post(
                '/api/wallet/payout-account/resolve', body, format='json')
            self.assertEqual(response.status_code, 400, body)
        self.assertEqual(FakeIvorypayClient.calls, [])

    def test_resolve_unavailable_is_502(self):
        self.register()
        FakeIvorypayClient.resolve_error = IvorypayUnavailable('down')
        response = self.client.post(
            '/api/wallet/payout-account/resolve',
            {'account_number': '0123456789', 'bank_code': '044',
             'currency': 'NGN'},
            format='json')
        self.assertEqual(response.status_code, 502)

    @override_settings(IVORYPAY_ENABLED=False)
    def test_disabled_503(self):
        self.register()
        self.assertEqual(
            self.client.get(
                '/api/wallet/payout-banks?currency=NGN').status_code, 503)
        self.assertEqual(
            self.client.post(
                '/api/wallet/payout-account/resolve',
                {'account_number': '0123456789', 'bank_code': '044',
                 'currency': 'NGN'},
                format='json').status_code, 503)

    def test_unauthenticated_blocked(self):
        self.assertIn(
            self.client.get(
                '/api/wallet/payout-banks?currency=NGN').status_code,
            (401, 403))
        self.assertIn(
            self.client.post(
                '/api/wallet/payout-account/resolve',
                {'account_number': '0123456789', 'bank_code': '044',
                 'currency': 'NGN'},
                format='json').status_code,
            (401, 403))
        self.assertEqual(FakeIvorypayClient.calls, [])


class CryptoPayoutSupportedNetworkTests(IvorypayBaseTest):
    def test_unsupported_combo_leaves_withdrawal_pending(self):
        account = self.register()
        self.fund(account)
        wd_id = self.request_withdrawal().data['withdrawalId']
        self.make_admin()
        # Payout docs omit BSC_MAINNET: live list is the arbiter.
        FakeIvorypayClient.supported_payout_response = [
            {'network': 'BSC_TESTNET', 'tokens': ['USDT', 'USDC']},
            {'network': 'POLYGON', 'tokens': ['USDT', 'USDC']},
        ]
        response = self.client.post(
            f'/api/admin/withdrawals/{wd_id}/pay-ivorypay', {},
            format='json')
        self.assertEqual(response.status_code, 400, response.data)
        self.assertIn('does not support USDT payouts on BSC_MAINNET',
                      response.data['error'])
        wd = WithdrawalRequest.objects.get(withdrawal_uuid=wd_id)
        self.assertEqual(wd.status, 'pending')  # no claim, no refund
        self.assertEqual(self.balance(account), Decimal('60'))
        self.assertEqual(IvorypayPayment.objects.count(), 0)
        self.assertEqual(
            [c for c in FakeIvorypayClient.calls
             if c[0] == 'create_crypto_payout'], [])

    def test_supported_check_failure_proceeds_as_before(self):
        account = self.register()
        self.fund(account)
        wd_id = self.request_withdrawal().data['withdrawalId']
        self.make_admin()
        FakeIvorypayClient.supported_payout_error = IvorypayUnavailable(
            'flaky read')
        response = self.client.post(
            f'/api/admin/withdrawals/{wd_id}/pay-ivorypay', {},
            format='json')
        self.assertEqual(response.status_code, 200, response.data)
        wd = WithdrawalRequest.objects.get(withdrawal_uuid=wd_id)
        self.assertEqual(wd.status, 'processing')
        self.assertEqual(
            len([c for c in FakeIvorypayClient.calls
                 if c[0] == 'create_crypto_payout']), 1)


class VipSubscriptionTests(IvorypayBaseTest):
    def subscribe(self, level=1):
        return self.client.post(
            '/api/vip/subscribe', {'level': level}, format='json')

    def invoice_data(self, account, reference=None, attempt=1, **overrides):
        data = {
            'reference': reference or str(uuid.uuid4()),
            'attemptNumber': attempt,
            'customer': {'email': account.email},
            'subscription': {
                'id': 'sub-uuid-1', 'subCode': 'SUB123',
                'status': 'ACTIVE', 'token': 'USDT', 'chain': 'BSC_MAINNET',
            },
            'plan': {'planCode': 'PLN-VIP1', 'amount': 50,
                     'interval': 'MONTHLY'},
            'failureReason': None,
        }
        data.update(overrides)
        return data

    def grant_vip(self, account, reference=None):
        data = self.invoice_data(account, reference)
        FakeIvorypayClient.verify_response = {
            'reference': data['reference'], 'status': 'SUCCESS',
            'token': 'USDT', 'settledAmountInCrypto': Decimal('49'),
        }
        response = self.webhook('invoice.create', data)
        assert response.status_code == 200, response.data
        return data

    def test_subscribe_creates_plan_lazily_and_returns_approval_url(self):
        account = self.register()
        response = self.subscribe(1)
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(
            response.data['approval_url'],
            'https://checkout.ivorypay.io/subscription/CHK1')
        plan_calls = [c for c in FakeIvorypayClient.calls
                      if c[0] == 'create_subscription_plan']
        self.assertEqual(len(plan_calls), 1)
        payload = plan_calls[0][1]
        self.assertEqual(payload['amount'], Decimal('50'))
        self.assertEqual(payload['currency'], 'USD')
        self.assertEqual(payload['interval'], 'MONTHLY')
        self.assertEqual(payload['amountType'], 'FIAT')
        sub_calls = [c for c in FakeIvorypayClient.calls
                     if c[0] == 'create_subscription']
        self.assertEqual(sub_calls[0][1]['planCode'], 'PLN-VIP1')
        self.assertEqual(sub_calls[0][1]['email'], account.email)
        subscription = VipSubscription.objects.get(account=account)
        self.assertEqual(subscription.status, 'pending_approval')
        account.refresh_from_db()
        self.assertEqual(account.vip_level, 0)  # not granted pre-payment

    def test_plan_reused_for_second_subscriber(self):
        self.register('one@example.com')
        self.assertEqual(self.subscribe(1).status_code, 201)
        self.register('two@example.com')
        self.assertEqual(self.subscribe(1).status_code, 201)
        plan_calls = [c for c in FakeIvorypayClient.calls
                      if c[0] == 'create_subscription_plan']
        self.assertEqual(len(plan_calls), 1)
        self.assertEqual(VipPlan.objects.count(), 1)

    def test_pending_same_level_subscribe_resumes(self):
        self.register()
        self.assertEqual(self.subscribe(1).status_code, 201)
        response = self.subscribe(1)
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(VipSubscription.objects.count(), 1)

    def test_duplicate_active_subscription_409(self):
        account = self.register()
        self.subscribe(1)
        self.grant_vip(account)
        self.assertEqual(self.subscribe(1).status_code, 409)
        self.assertEqual(self.subscribe(2).status_code, 409)

    def test_invoice_success_grants_vip_once(self):
        account = self.register()
        self.subscribe(1)
        data = self.grant_vip(account)
        account.refresh_from_db()
        self.assertEqual(account.vip_level, 1)
        subscription = VipSubscription.objects.get(account=account)
        self.assertEqual(subscription.status, 'active')
        self.assertEqual(subscription.sub_code, 'SUB123')
        self.assertIsNotNone(subscription.current_period_end)
        period_end = subscription.current_period_end
        # Redelivery with same reference+attempt (different hash) must
        # not extend the period again.
        variant = dict(data, failureReason='redelivered')
        self.assertEqual(
            self.webhook('invoice.create', variant).status_code, 200)
        subscription.refresh_from_db()
        self.assertEqual(subscription.current_period_end, period_end)
        self.assertEqual(len(subscription.processed_invoice_keys), 1)

    def test_unverified_invoice_does_not_grant(self):
        account = self.register()
        self.subscribe(1)
        data = self.invoice_data(account)
        FakeIvorypayClient.verify_response = {
            'reference': data['reference'], 'status': 'PENDING'}
        self.assertEqual(
            self.webhook('invoice.create', data).status_code, 200)
        account.refresh_from_db()
        self.assertEqual(account.vip_level, 0)
        # Verify read failure also grants nothing, and a later
        # collection webhook with the invoice reference re-drives it.
        FakeIvorypayClient.verify_error = IvorypayUnavailable('down')
        data2 = self.invoice_data(account)
        self.assertEqual(
            self.webhook('invoice.create', data2).status_code, 200)
        account.refresh_from_db()
        self.assertEqual(account.vip_level, 0)
        FakeIvorypayClient.verify_error = None
        FakeIvorypayClient.verify_response = {
            'reference': data2['reference'], 'status': 'SUCCESS'}
        self.assertEqual(self.webhook('cryptoCollection.success', {
            'reference': data2['reference'], 'status': 'SUCCESS',
        }).status_code, 200)
        account.refresh_from_db()
        self.assertEqual(account.vip_level, 1)

    def test_payment_failed_keeps_vip_until_period_end(self):
        account = self.register()
        self.subscribe(1)
        self.grant_vip(account)
        data = self.invoice_data(
            account, failureReason='Insufficient allowance')
        self.assertEqual(
            self.webhook('invoice.payment_failed', data).status_code, 200)
        subscription = VipSubscription.objects.get(account=account)
        self.assertEqual(subscription.status, 'payment_failed')
        account.refresh_from_db()
        self.assertEqual(account.vip_level, 1)

    def test_cancel_keeps_vip_until_period_end(self):
        account = self.register()
        self.subscribe(1)
        self.grant_vip(account)
        response = self.client.post('/api/vip/subscription/cancel')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertIn(
            ('cancel_subscription', 'SUB123'), FakeIvorypayClient.calls)
        subscription = VipSubscription.objects.get(account=account)
        self.assertEqual(subscription.status, 'cancelled')
        account.refresh_from_db()
        self.assertEqual(account.vip_level, 1)

    def test_expiry_command_downgrades_only_subscription_vip(self):
        from datetime import timedelta

        from django.core.management import call_command
        from django.utils import timezone

        account = self.register()
        self.subscribe(1)
        self.grant_vip(account)
        self.client.post('/api/vip/subscription/cancel')
        VipSubscription.objects.filter(account=account).update(
            current_period_end=timezone.now() - timedelta(days=1))
        # Admin-granted VIP with no subscription record.
        admin_granted = GoalignAccount.objects.create(
            email='granted@example.com', vip_level=3)
        call_command('expire_vip_subscriptions')
        account.refresh_from_db()
        admin_granted.refresh_from_db()
        self.assertEqual(account.vip_level, 0)
        self.assertEqual(admin_granted.vip_level, 3)

    def test_get_subscription_and_plans(self):
        self.register()
        response = self.client.get('/api/vip/subscription')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertIsNone(response.data['subscription'])
        self.assertEqual(len(response.data['plans']), 8)
        self.assertEqual(response.data['plans'][0]['amount'], '50')
        self.subscribe(1)
        response = self.client.get('/api/vip/subscription')
        self.assertEqual(
            response.data['subscription']['status'], 'pending_approval')

    def test_reapproval_url(self):
        account = self.register()
        VipSubscription.objects.create(
            account=account, level=1, plan_code='PLN-VIP1',
            sub_code='SUB123', status='re_approval', environment='TEST')
        response = self.client.get('/api/vip/subscription/re-approval')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(
            response.data['approval_url'],
            'https://checkout.ivorypay.io/subscription/RE1')

    def test_currency_not_enabled_surfaces_clearly(self):
        self.register()
        FakeIvorypayClient.plan_error = IvorypayError(
            'currency not enabled', 400, 'COLLECTION_CURRENCY_NOT_ENABLED')
        response = self.subscribe(1)
        self.assertEqual(response.status_code, 502)
        self.assertIn('not enabled', response.data['error'])

    def test_unknown_invoice_webhook_ignored(self):
        self.register()
        data = self.invoice_data(
            GoalignAccount(email='nobody@example.com'))
        response = self.webhook('invoice.create', data)
        self.assertEqual(response.status_code, 200)

    @override_settings(IVORYPAY_ENABLED=False)
    def test_disabled_returns_503(self):
        self.register()
        self.assertEqual(
            self.client.get('/api/vip/subscription').status_code, 503)
        self.assertEqual(self.subscribe(1).status_code, 503)
        self.assertEqual(
            self.client.post('/api/vip/subscription/cancel').status_code,
            503)

    def test_cross_account_isolation(self):
        account_a = self.register('a@example.com')
        self.subscribe(1)
        self.register('b@example.com')
        response = self.client.get('/api/vip/subscription')
        self.assertIsNone(response.data['subscription'])
        self.assertEqual(
            self.client.post('/api/vip/subscription/cancel').status_code,
            404)
        response = self.client.post(
            '/api/vip/subscribe',
            {'level': 1, 'user_id': str(account_a.id)}, format='json')
        self.assertEqual(response.status_code, 403)
        # B can still subscribe for themselves.
        self.assertEqual(self.subscribe(1).status_code, 201)
