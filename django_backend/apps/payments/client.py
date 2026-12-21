"""Ivorypay Business (IVB) API client.

Docs: https://ivorypay.gitbook.io/ivorypay-api-documentation/
Base URL https://api.ivorypay.io/api/v1, auth is the raw secret key in
the Authorization header, responses are {success, message, data}.

Money-safety notes:
- Provider amounts are parsed with json parse_float/parse_int=Decimal so
  no float ever enters our ledger math. Outgoing Decimal amounts are
  serialized as JSON numbers at the wire boundary only.
- No automatic retries on money-moving POSTs: a timeout/5xx means the
  outcome is UNKNOWN; callers must reconcile by the saved reference
  (verify endpoint) instead of re-POSTing with a new reference.
- The secret key is never logged.
"""
import json
import logging
import urllib.error
import urllib.parse
import urllib.request
from decimal import Decimal

from django.conf import settings

logger = logging.getLogger(__name__)


class IvorypayError(Exception):
    """Provider rejected the request (4xx) or returned success=false."""

    def __init__(self, message, status=None, error_code=None):
        super().__init__(message)
        self.status = status
        self.error_code = error_code


class IvorypayUnavailable(IvorypayError):
    """Network error / timeout / 5xx: outcome unknown, reconcile first."""


def ivorypay_enabled():
    return bool(getattr(settings, 'IVORYPAY_ENABLED', False))


def ivorypay_configured():
    """True only when enabled AND a secret key is present (fail closed)."""
    return ivorypay_enabled() and bool(
        getattr(settings, 'IVORYPAY_SECRET_KEY', '')
    )


def _json_default(obj):
    if isinstance(obj, Decimal):
        # Wire format only: provider expects a JSON number.
        return int(obj) if obj == obj.to_integral_value() else float(obj)
    raise TypeError(f'Not JSON serializable: {type(obj)}')


class IvorypayClient:
    def __init__(self, secret_key=None, base_url=None, timeout=None):
        self.secret_key = secret_key or settings.IVORYPAY_SECRET_KEY
        self.base_url = (base_url or settings.IVORYPAY_BASE_URL).rstrip('/')
        self.timeout = timeout or getattr(
            settings, 'IVORYPAY_TIMEOUT_SECONDS', 20)

    # -- transport -----------------------------------------------------
    def _request(self, method, path, payload=None):
        url = f'{self.base_url}{path}'
        body = None
        headers = {
            'Authorization': self.secret_key,
            'Accept': 'application/json',
            # Cloudflare in front of api.ivorypay.io bans the default
            # Python-urllib signature (403 error 1010); an explicit
            # product User-Agent reaches the API.
            'User-Agent': 'Goalign-Backend/1.0',
        }
        if payload is not None:
            body = json.dumps(payload, default=_json_default).encode('utf-8')
            headers['Content-Type'] = 'application/json'
        request = urllib.request.Request(
            url, data=body, headers=headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as resp:
                raw = resp.read()
                status = resp.status
        except urllib.error.HTTPError as exc:
            raw = exc.read() if exc.fp else b''
            status = exc.code
            data = self._parse(raw)
            message = (data or {}).get('message') or f'HTTP {status}'
            error_code = (data or {}).get('errorCode')
            logger.warning(
                'Ivorypay %s %s failed: HTTP %s code=%s attempt=%s',
                method, path, status, error_code,
                (data or {}).get('attemptId'))
            if status >= 500:
                raise IvorypayUnavailable(message, status, error_code)
            raise IvorypayError(message, status, error_code)
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            logger.warning(
                'Ivorypay %s %s unreachable: %s', method, path, type(exc).__name__)
            raise IvorypayUnavailable(
                'Ivorypay is unreachable; outcome unknown, reconcile by reference.')

        data = self._parse(raw)
        if data is None:
            raise IvorypayUnavailable(
                f'Ivorypay returned a non-JSON response (HTTP {status}).')
        if data.get('success') is not True:
            raise IvorypayError(
                data.get('message') or 'Ivorypay request failed',
                status, data.get('errorCode'))
        return data.get('data') or {}

    @staticmethod
    def _parse(raw):
        if not raw:
            return None
        try:
            return json.loads(
                raw.decode('utf-8'),
                parse_float=Decimal, parse_int=Decimal)
        except (ValueError, UnicodeDecodeError):
            return None

    # -- collections ---------------------------------------------------
    def create_collection(self, payload):
        """POST /transactions — crypto or fiat/mobile-money collection."""
        return self._request('POST', '/transactions', payload)

    def verify_transaction(self, reference):
        """GET /business/transactions/<ref>/verify (authenticated)."""
        return self._request(
            'GET', f'/business/transactions/{reference}/verify')

    def create_blockchain_account(self, payload):
        """POST /blockchain-accounts/create — permanent customer address."""
        return self._request('POST', '/blockchain-accounts/create', payload)

    # -- payouts -------------------------------------------------------
    def create_crypto_payout(self, payload):
        """POST /crypto-transfer."""
        return self._request('POST', '/crypto-transfer', payload)

    def get_supported_payout_network_tokens(self):
        """GET /crypto-transfer/supported/network-tokens (read-only)."""
        return self._request(
            'GET', '/crypto-transfer/supported/network-tokens')

    def create_fiat_payout(self, payload):
        """POST /fiat-transfer (bank transfer or mobile money)."""
        return self._request('POST', '/fiat-transfer', payload)

    def list_payout_banks(self):
        """GET /fiat-transfer/banks — banks for active currencies.

        Response data is a list (not an object); _request returns it
        as-is when non-empty.
        """
        return self._request('GET', '/fiat-transfer/banks')

    def resolve_payout_account(self, payload):
        """POST /fiat-transfer/account-resolution — recipient lookup.

        Payload carries the account number; it is never logged here
        (only method/path/status are, on failure).
        """
        return self._request(
            'POST', '/fiat-transfer/account-resolution', payload)


    # -- balances & quotes (pre-payout checks) -------------------------
    def get_balance(self, fiat_currency='USD'):
        """GET /balance — collection-wallet balances per token."""
        query = urllib.parse.urlencode({'fiatCurrency': fiat_currency})
        return self._request('GET', f'/balance?{query}')

    def quote_crypto_payout(self, amount, token, network, address,
                            fiat_currency):
        """GET /rates/crypto-transfer — fee/gas preview, read-only."""
        query = urllib.parse.urlencode({
            'amount': str(amount), 'token': token, 'network': network,
            'fiatCurrency': fiat_currency, 'address': address,
        })
        return self._request('GET', f'/rates/crypto-transfer?{query}')

    def quote_fiat_payout(self, amount, token, fiat_currency, payout_method):
        """GET /rates/fiat-transfer — recipient amount + terms fingerprint."""
        query = urllib.parse.urlencode({
            'amount': str(amount), 'token': token,
            'fiatCurrency': fiat_currency, 'payoutMethod': payout_method,
        })
        return self._request('GET', f'/rates/fiat-transfer?{query}')


    # -- subscriptions (VIP recurring billing) -------------------------
    def create_subscription_plan(self, payload):
        """POST /subscriptions/plans — returns planCode."""
        return self._request('POST', '/subscriptions/plans', payload)

    def create_subscription(self, payload):
        """POST /subscriptions/create — returns approvalUrl only.

        Repeating with the same email+planCode while checkout is
        pending returns the same approvalUrl (no duplicate).
        """
        return self._request('POST', '/subscriptions/create', payload)

    def cancel_subscription(self, sub_code):
        """PATCH /subscriptions/<subCode>/cancel."""
        return self._request(
            'PATCH', f'/subscriptions/{sub_code}/cancel', {})

    def get_subscription_reapproval_url(self, sub_code):
        """GET /subscriptions/<subCode>/re-approval — approvalUrl."""
        return self._request(
            'GET', f'/subscriptions/{sub_code}/re-approval')

    def get_subscription(self, subscription_id):
        """GET /subscriptions/<id> (UUID, not subCode)."""
        return self._request('GET', f'/subscriptions/{subscription_id}')

    def get_collection_quote(self, params):
        """GET /exchange-rates/convert-merchant-checkout (read-only).

        Returns data including paymentQuote with the approval token
        to pass as collectionQuote on POST /transactions.
        """
        query = urllib.parse.urlencode(params)
        return self._request(
            'GET', f'/exchange-rates/convert-merchant-checkout?{query}')
