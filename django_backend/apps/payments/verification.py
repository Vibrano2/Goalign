"""Server-side on-chain deposit verification (fail-closed).

Every deposit is verified against a trusted public API / node RPC
before any credit. The verifier confirms the transaction exists,
that it pays the address assigned to *that* user, extracts the
on-chain amount and output index, and counts confirmations. Credit
happens only at >= REQUIRED_CONFIRMATIONS, only for the on-chain
amount, and only through ``manual_deposits.credit_verified_deposit``.

Outcomes:
- ``verified``  tx pays the user's address; amount/output known.
                  ``confirmations`` may still be < required (pending).
- ``failed``    definitive: wrong recipient, block hash submitted as
                  txid, failed/reverted tx, wrong token contract.
                  Never credited; needs a new submission.
- ``transient`` API down/timeout/tx not found yet. Stays pending and
                  is retried by the poller; never credited meanwhile.

Configuration is environment-only (no secrets in code; API keys, if a
provider needs one, come from the environment):

- ``DEPOSIT_REQUIRED_CONFIRMATIONS`` (default 3)
- ``DEPOSIT_VERIFY_TIMEOUT_SECONDS`` (default 10)
- ``DEPOSIT_API_URL_<NETWORK>`` base URL override per network, e.g.
  staging/testnet: ``DEPOSIT_API_URL_BTC=https://mempool.space/testnet/api``
- ``DEPOSIT_RPC_URL_ERC20`` / ``DEPOSIT_RPC_URL_BEP20`` /
  ``DEPOSIT_RPC_URL_SOL`` / ``DEPOSIT_RPC_URL_XRP``
- ``DEPOSIT_TRON_API_KEY`` optional TronGrid key.
- ``DEPOSIT_ROUTESCAN_API_KEY`` enables ETH native auto-detection
  via Routescan (Etherscan-compatible txlist/txlistinternal).
  Without it ETH keeps the optional-txid fallback. Free tier
  requires the "Powered by Routescan.io APIs" attribution shown in
  the superadmin deposits queue.
- ``DEPOSIT_NODEREAL_API_KEY`` enables BNB native auto-detection
  via NodeReal/BSCTrace ``nr_getAssetTransfers``. Without it BNB
  keeps the optional-txid fallback.
- ``DEPOSIT_TRONGRID_API_KEY`` (alias of DEPOSIT_TRON_API_KEY)
  raises TronGrid limits; TRX/USDT scanning already works keyless
  and is unchanged when absent.
- BTC uses mempool.space, no key (DEPOSIT_API_URL_BTC override).
- Legacy ``DEPOSIT_EXPLORER_API_URL_<NETWORK>`` /
  ``DEPOSIT_EXPLORER_API_KEY_<NETWORK>`` still enable ETH/BNB.
- ``DEPOSIT_EXPLORER_MIN_INTERVAL_SECONDS`` overrides the polite
  per-provider call spacing (rate-limit respect; 429s are
  transient and retried by the next poller run, never credited).

Base URLs are fixed by configuration, never derived from user input;
the txid is format-validated before it is placed in any URL/body.
"""
import json
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from decimal import Decimal

from .hd import keccak256
from .validation import _base58check_payload, validate_txid

REQUIRED_CONFIRMATIONS = int(
    os.environ.get('DEPOSIT_REQUIRED_CONFIRMATIONS', '3'))


def _timeout():
    try:
        return max(1, int(os.environ.get(
            'DEPOSIT_VERIFY_TIMEOUT_SECONDS', '10')))
    except ValueError:
        return 10


def _env(name, default=''):
    return os.environ.get(name, default).strip()


# ------------------------------------------------- explorer providers
# Named free-tier explorers for native-coin address history.
# Fail-closed: ETH/BNB auto-detection stays disabled (optional-txid
# fallback, shared mode untouched) until the owner supplies the
# provider key via secure entry into the server environment.

_PROVIDER_MIN_INTERVAL = {
    'routescan': 0.25,   # free key 5 req/s
    'nodereal': 1.7,     # 250 CU/call, 150 CU/s free tier
    'trongrid': 0.1,
    'mempool': 0.25,     # no published limit; poll politely
}
_provider_last_call = {}


def _rate_gate(provider):
    """Space provider calls to respect free-tier rate limits."""
    override = _env('DEPOSIT_EXPLORER_MIN_INTERVAL_SECONDS')
    try:
        interval = (float(override) if override
                    else _PROVIDER_MIN_INTERVAL.get(provider, 0))
    except ValueError:
        interval = _PROVIDER_MIN_INTERVAL.get(provider, 0)
    if interval <= 0:
        return
    now = time.monotonic()
    wait = _provider_last_call.get(provider, 0) + interval - now
    if wait > 0:
        time.sleep(min(wait, 5))
        now = time.monotonic()
    _provider_last_call[provider] = now


def _routescan_key():
    return _env('DEPOSIT_ROUTESCAN_API_KEY')


def _nodereal_key():
    return _env('DEPOSIT_NODEREAL_API_KEY')


def _trongrid_key():
    return _env('DEPOSIT_TRONGRID_API_KEY') or _env('DEPOSIT_TRON_API_KEY')


def explorer_status():
    """Configured/enabled state per explorer. Never returns keys."""
    eth_legacy = bool(_env('DEPOSIT_EXPLORER_API_URL_ERC20'))
    bnb_legacy = bool(_env('DEPOSIT_EXPLORER_API_URL_BEP20'))
    return [
        {
            'provider': 'Routescan', 'asset': 'ETH',
            'network': 'ERC20',
            'configured': bool(_routescan_key()) or eth_legacy,
            'enabled': bool(_routescan_key()) or eth_legacy,
            'env_var': 'DEPOSIT_ROUTESCAN_API_KEY',
            'attribution': 'Powered by Routescan.io APIs',
            'attribution_url': 'https://routescan.io',
            'note': 'ETH auto-detection off until key is set; '
                    'optional txid submission remains.',
        },
        {
            'provider': 'NodeReal / BSCTrace', 'asset': 'BNB',
            'network': 'BEP20',
            'configured': bool(_nodereal_key()) or bnb_legacy,
            'enabled': bool(_nodereal_key()) or bnb_legacy,
            'env_var': 'DEPOSIT_NODEREAL_API_KEY',
            'attribution': '',
            'attribution_url': '',
            'note': 'BNB auto-detection off until key is set; '
                    'optional txid submission remains.',
        },
        {
            'provider': 'TronGrid', 'asset': 'TRX / USDT',
            'network': 'TRC20',
            'configured': bool(_trongrid_key()),
            'enabled': True,
            'env_var': 'DEPOSIT_TRONGRID_API_KEY',
            'attribution': '',
            'attribution_url': '',
            'note': 'Scanning works keyless today; a free key '
                    'raises limits on the shared server IP.',
        },
        {
            'provider': 'mempool.space', 'asset': 'BTC',
            'network': 'BTC',
            'configured': True,
            'enabled': True,
            'env_var': '',
            'attribution': '',
            'attribution_url': '',
            'note': 'No key required.',
        },
    ]


@dataclass
class VerificationResult:
    outcome: str  # 'verified' | 'failed' | 'transient'
    amount: Decimal = None
    output_index: int = None
    output_indexes: list = field(default_factory=list)
    confirmations: int = 0
    reason: str = ''

    @property
    def ready_to_credit(self):
        return (self.outcome == 'verified'
                and self.confirmations >= REQUIRED_CONFIRMATIONS
                and self.amount is not None and self.amount > 0)


class _Transient(Exception):
    pass


class _NotFound(Exception):
    pass


def _http_json(url, payload=None, headers=None):
    """GET (payload None) or POST JSON. Raises _Transient/_NotFound."""
    data = None
    request_headers = {'Accept': 'application/json',
                       'User-Agent': 'Goalign-deposit-verifier/1.0'}
    if payload is not None:
        data = json.dumps(payload).encode()
        request_headers['Content-Type'] = 'application/json'
    if headers:
        request_headers.update(headers)
    request = urllib.request.Request(url, data=data, headers=request_headers)
    try:
        with urllib.request.urlopen(request, timeout=_timeout()) as response:
            body = response.read(2_000_000)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise _NotFound(url)
        if exc.code == 429:
            retry_after = ''
            try:
                retry_after = exc.headers.get('Retry-After', '') or ''
            except Exception:
                retry_after = ''
            suffix = f' (retry after {retry_after}s)' if retry_after else ''
            raise _Transient(
                f'HTTP 429 rate limited by verification API{suffix}; '
                'retried next poller run')
        raise _Transient(f'HTTP {exc.code} from verification API')
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise _Transient(f'verification API unreachable: {exc}')
    try:
        return json.loads(body.decode('utf-8', 'replace'))
    except (ValueError, UnicodeDecodeError):
        # Some endpoints (mempool tip height) return a bare number.
        text = body.decode('utf-8', 'replace').strip()
        if text.isdigit():
            return int(text)
        raise _Transient('verification API returned non-JSON data')


def _failed(reason):
    return VerificationResult(outcome='failed', reason=reason)


def _transient(reason):
    return VerificationResult(outcome='transient', reason=reason)


# --------------------------------------------------------------- BTC / UTXO

def _verify_esplora(asset, network, txid, address):
    """Bitcoin via mempool.space / Blockstream Esplora API shape."""
    base = _env('DEPOSIT_API_URL_BTC', 'https://mempool.space/api').rstrip('/')
    txid = txid.lower().removeprefix('0x')
    try:
        tx = _http_json(f'{base}/tx/{txid}')
    except _NotFound:
        # A block hash is a well-formed 64-hex string but not a txid.
        try:
            _http_json(f'{base}/block/{txid}')
            return _failed('Submitted hash is a block hash, not a '
                           'transaction ID.')
        except _NotFound:
            return _transient('Transaction not found yet; it may still '
                              'be propagating.')
    # A tx spending FROM the deposit address is an operator sweep;
    # its change output back to the address is not a new deposit.
    for vin in tx.get('vin') or []:
        prevout = vin.get('prevout') or {}
        if prevout.get('scriptpubkey_address') == address:
            return _failed('Transaction spends from the deposit '
                           'address (sweep), not a deposit.')
    outputs = []
    total_sats = 0
    for index, vout in enumerate(tx.get('vout') or []):
        if vout.get('scriptpubkey_address') == address:
            outputs.append(index)
            total_sats += int(vout.get('value') or 0)
    if not outputs:
        return _failed('Transaction does not pay your assigned '
                       'deposit address.')
    status = tx.get('status') or {}
    confirmations = 0
    if status.get('confirmed') and status.get('block_height') is not None:
        tip = _http_json(f'{base}/blocks/tip/height')
        confirmations = max(0, int(tip) - int(status['block_height']) + 1)
    return VerificationResult(
        outcome='verified',
        amount=Decimal(total_sats) / Decimal(100_000_000),
        output_index=outputs[0], output_indexes=outputs,
        confirmations=confirmations,
        reason=f'{confirmations} confirmation(s)')


def _verify_blockcypher(asset, network, txid, address):
    """LTC/DOGE via BlockCypher (outputs[].addresses/value, confirmations)."""
    chain = {'LTC': 'ltc', 'DOGE': 'doge'}[network]
    base = _env(f'DEPOSIT_API_URL_{network}',
                f'https://api.blockcypher.com/v1/{chain}/main').rstrip('/')
    txid = txid.lower().removeprefix('0x')
    try:
        tx = _http_json(f'{base}/txs/{txid}')
    except _NotFound:
        try:
            _http_json(f'{base}/blocks/{txid}')
            return _failed('Submitted hash is a block hash, not a '
                           'transaction ID.')
        except _NotFound:
            return _transient('Transaction not found yet; it may still '
                              'be propagating.')
    for inp in tx.get('inputs') or []:
        if address in (inp.get('addresses') or []):
            return _failed('Transaction spends from the deposit '
                           'address (sweep), not a deposit.')
    outputs = []
    total = 0
    for index, output in enumerate(tx.get('outputs') or []):
        if address in (output.get('addresses') or []):
            outputs.append(index)
            total += int(output.get('value') or 0)
    if not outputs:
        return _failed('Transaction does not pay your assigned '
                       'deposit address.')
    return VerificationResult(
        outcome='verified',
        amount=Decimal(total) / Decimal(100_000_000),
        output_index=outputs[0], output_indexes=outputs,
        confirmations=int(tx.get('confirmations') or 0),
        reason=f"{int(tx.get('confirmations') or 0)} confirmation(s)")


# --------------------------------------------------------------------- EVM

# Token contracts + decimals. Only transfers of these exact contracts
# count; a look-alike token paying the user is a wrong-recipient fail.
EVM_TOKENS = {
    ('USDT', 'ERC20'): ('0xdac17f958d2ee523a2206206994597c13d831ec7', 6),
    ('USDC', 'ERC20'): ('0xa0b86991c6218b36c1d19d4a2e9eb0ce3606eb48', 6),
    ('PYUSD', 'ERC20'): ('0x6c3ea9036406852006290770bedfcaba227c1988', 6),
    ('LINK', 'ERC20'): ('0x514910771af9ca656af840dff83e8264ecf986ca', 18),
    ('SHIB', 'ERC20'): ('0x95ad61b0a150d79219dcf64e1ecfa01b4d394a84', 18),
    ('USDT', 'BEP20'): ('0x55d398326f99059ff775485246999027b3197955', 18),
    ('USDC', 'BEP20'): ('0x8ac76a51cc950d9822d68b83fe1ad97b32cd580d', 18),
}
_TRANSFER_TOPIC = '0x' + keccak256(b'Transfer(address,address,uint256)').hex()


def _rpc(url, method, params):
    response = _http_json(url, {'jsonrpc': '2.0', 'id': 1,
                                'method': method, 'params': params})
    if not isinstance(response, dict):
        raise _Transient('RPC returned malformed data')
    if response.get('error'):
        raise _Transient(f"RPC error: {response['error']}")
    return response.get('result')


def _routescan_get(action, **params):
    """Routescan Etherscan-compatible GET. Key in header, never URL."""
    base = _env(
        'DEPOSIT_ROUTESCAN_API_URL',
        'https://api.routescan.io/v2/network/mainnet/evm/1/etherscan/api'
    ).rstrip('/')
    query = '&'.join(
        ['module=account', f'action={action}']
        + [f'{name}={value}' for name, value in params.items()])
    _rate_gate('routescan')
    data = _http_json(f'{base}?{query}',
                      headers={'apikey': _routescan_key()})
    if not isinstance(data, dict):
        raise _Transient('Routescan returned malformed data')
    result = data.get('result')
    if isinstance(result, list):
        return result
    message = str(data.get('message') or result or '')
    if 'no transactions' in message.lower() or result in (None, ''):
        return []
    raise _Transient(f'Routescan error: {message[:120]}')


def _nodereal_transfers(**params):
    """NodeReal nr_getAssetTransfers. Key is in the endpoint path."""
    base = _env('DEPOSIT_NODEREAL_API_URL',
                'https://bsc-mainnet.nodereal.io/v1').rstrip('/')
    _rate_gate('nodereal')
    result = _rpc(f'{base}/{_nodereal_key()}',
                  'nr_getAssetTransfers', [params])
    if not isinstance(result, dict):
        raise _Transient('NodeReal returned malformed data')
    return result.get('transfers') or []


def _internal_native_amount(asset, network, txid, address):
    """Sum internal native transfers to address in one tx.

    Returns (Decimal amount, [output indexes]) or (None, []) when
    no explorer is configured / no internal transfer pays address.
    Raises _Transient on provider errors (fail-closed pending).
    """
    address = address.lower()
    if asset == 'ETH' and _routescan_key():
        rows = _routescan_get('txlistinternal', txhash=txid)
        outputs, total = [], 0
        for index, row in enumerate(rows):
            if not isinstance(row, dict):
                continue
            if (row.get('to') or '').lower() == address \
                    and (row.get('from') or '').lower() != address \
                    and row.get('isError') in (None, '0', 0) \
                    and int(row.get('value') or 0) > 0:
                outputs.append(index)
                total += int(row['value'])
        if total > 0:
            return Decimal(total) / Decimal(10 ** 18), outputs
        return None, []
    if asset == 'BNB' and _nodereal_key():
        rows = _nodereal_transfers(
            category=['internal'], toAddress=address,
            transactionHash=txid, excludeZeroValue=True,
            maxCount='0x64')
        outputs, total = [], 0
        for index, row in enumerate(rows):
            if not isinstance(row, dict):
                continue
            if (row.get('to') or '').lower() == address \
                    and (row.get('from') or '').lower() != address \
                    and row.get('receiptsStatus') in (None, 1, '1') \
                    and int(row.get('value') or '0x0', 16) > 0:
                outputs.append(index)
                total += int(row['value'], 16)
        if total > 0:
            return Decimal(total) / Decimal(10 ** 18), outputs
        return None, []
    return None, []


def _verify_evm(asset, network, txid, address):
    default_rpc = ('https://ethereum-rpc.publicnode.com'
                   if network == 'ERC20'
                   else 'https://bsc-dataseed.binance.org')
    url = _env(f'DEPOSIT_RPC_URL_{network}', default_rpc)
    txid = '0x' + txid.lower().removeprefix('0x')
    address = address.lower()
    tx = _rpc(url, 'eth_getTransactionByHash', [txid])
    if tx is None:
        block = _rpc(url, 'eth_getBlockByHash', [txid, False])
        if block is not None:
            return _failed('Submitted hash is a block hash, not a '
                           'transaction ID.')
        return _transient('Transaction not found yet; it may still be '
                          'propagating.')
    receipt = _rpc(url, 'eth_getTransactionReceipt', [txid])
    if receipt is None or tx.get('blockNumber') is None:
        confirmations = 0
        block_number = None
    else:
        if int(receipt.get('status') or '0x0', 16) != 1:
            return _failed('Transaction reverted/failed on-chain.')
        block_number = int(tx['blockNumber'], 16)
        current = int(_rpc(url, 'eth_blockNumber', []), 16)
        confirmations = max(0, current - block_number + 1)

    if asset in ('ETH', 'BNB'):
        if (tx.get('from') or '').lower() == address:
            return _failed('Transaction spends from the deposit '
                           'address (sweep), not a deposit.')
        if (tx.get('to') or '').lower() == address:
            amount = Decimal(int(tx.get('value') or '0x0', 16)) \
                / Decimal(10 ** 18)
            if amount <= 0:
                return _failed('Transaction pays zero to your address.')
            return VerificationResult(
                outcome='verified', amount=amount, output_index=0,
                output_indexes=[0], confirmations=confirmations,
                reason=f'{confirmations} confirmation(s)')
        # Contract-mediated (internal) native transfer: only an
        # indexed explorer can prove it. Without the provider key
        # this stays a definitive no-credit, exactly as before.
        amount, outputs = _internal_native_amount(
            asset, network, txid, address)
        if amount is None:
            return _failed('Transaction does not pay your assigned '
                           'deposit address.')
        return VerificationResult(
            outcome='verified', amount=amount,
            output_index=outputs[0], output_indexes=outputs,
            confirmations=confirmations,
            reason=f'{confirmations} confirmation(s) (internal '
                   'transfer)')

    token = EVM_TOKENS.get((asset, network))
    if token is None:
        return _failed(f'{asset} on {network} has no verified token '
                       'contract configured; deposits are disabled.')
    contract, decimals = token
    if receipt is None:
        # Cannot inspect logs until mined; stay pending, do not credit.
        return VerificationResult(
            outcome='verified', amount=None, output_index=None,
            confirmations=0,
            reason='Transaction seen, awaiting mining to verify the '
                   'token transfer.')
    outputs = []
    total_raw = 0
    for log in receipt.get('logs') or []:
        topics = log.get('topics') or []
        if len(topics) < 3 or topics[0].lower() != _TRANSFER_TOPIC:
            continue
        if (log.get('address') or '').lower() != contract:
            continue
        recipient = '0x' + topics[2][-40:].lower()
        sender = '0x' + topics[1][-40:].lower()
        if recipient != address or sender == address:
            continue
        outputs.append(int(log.get('logIndex') or '0x0', 16))
        total_raw += int(log.get('data') or '0x0', 16)
    if not outputs:
        return _failed('Transaction contains no '
                       f'{asset} transfer to your assigned deposit '
                       'address.')
    return VerificationResult(
        outcome='verified',
        amount=Decimal(total_raw) / Decimal(10 ** decimals),
        output_index=outputs[0], output_indexes=outputs,
        confirmations=confirmations,
        reason=f'{confirmations} confirmation(s)')


# -------------------------------------------------------------------- TRON

TRON_USDT_CONTRACT = 'TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t'


def _tron_hex_address(base58_address):
    payload = _base58check_payload(base58_address)
    if payload is None:
        return None
    return payload.hex()  # 41 + 20 bytes, lowercase


def _verify_tron(asset, network, txid, address):
    base = _env('DEPOSIT_API_URL_TRC20',
                'https://api.trongrid.io').rstrip('/')
    headers = {}
    api_key = _trongrid_key()
    if api_key:
        headers['TRON-PRO-API-KEY'] = api_key
    txid = txid.lower().removeprefix('0x')
    info = _http_json(f'{base}/wallet/gettransactioninfobyid',
                      {'value': txid}, headers=headers)
    if not info:
        return _transient('Transaction not found yet; it may still be '
                          'propagating.')
    if info.get('receipt', {}).get('result') not in (None, 'SUCCESS'):
        return _failed('Transaction failed on-chain.')
    block_number = info.get('blockNumber')
    confirmations = 0
    if block_number is not None:
        now = _http_json(f'{base}/wallet/getnowblock', {}, headers=headers)
        current = ((now.get('block_header') or {})
                   .get('raw_data') or {}).get('number')
        if current is not None:
            confirmations = max(0, int(current) - int(block_number) + 1)
    user_hex = _tron_hex_address(address)

    if asset == 'TRX':
        tx = _http_json(f'{base}/wallet/gettransactionbyid',
                        {'value': txid}, headers=headers)
        contracts = ((tx.get('raw_data') or {}).get('contract') or [])
        outputs = []
        total_sun = 0
        for index, contract in enumerate(contracts):
            value = ((contract.get('parameter') or {}).get('value') or {})
            if (contract.get('type') == 'TransferContract'
                    and str(value.get('owner_address') or '').lower() != user_hex
                    and str(value.get('to_address') or '').lower() == user_hex):
                outputs.append(index)
                total_sun += int(value.get('amount') or 0)
        if not outputs:
            return _failed('Transaction does not pay your assigned '
                           'deposit address.')
        return VerificationResult(
            outcome='verified',
            amount=Decimal(total_sun) / Decimal(1_000_000),
            output_index=outputs[0], output_indexes=outputs,
            confirmations=confirmations,
            reason=f'{confirmations} confirmation(s)')

    if asset != 'USDT':
        return _failed(f'{asset} on TRC20 is not supported for deposits.')
    contract_hex = _tron_hex_address(TRON_USDT_CONTRACT)
    outputs = []
    total_raw = 0
    for index, log in enumerate(info.get('log') or []):
        topics = log.get('topics') or []
        if len(topics) < 3:
            continue
        if topics[0].lower().removeprefix('0x') != _TRANSFER_TOPIC[2:]:
            continue
        if str(log.get('address') or '').lower() != contract_hex[2:]:
            continue
        recipient = '41' + topics[2][-40:].lower()
        sender = '41' + topics[1][-40:].lower()
        if recipient != user_hex or sender == user_hex:
            continue
        outputs.append(index)
        total_raw += int(log.get('data') or '0', 16)
    if not outputs:
        return _failed('Transaction contains no USDT (TRC20) transfer '
                       'to your assigned deposit address.')
    return VerificationResult(
        outcome='verified',
        amount=Decimal(total_raw) / Decimal(1_000_000),
        output_index=outputs[0], output_indexes=outputs,
        confirmations=confirmations,
        reason=f'{confirmations} confirmation(s)')


# ------------------------------------------------------------------ Solana

SOLANA_MINTS = {
    'USDT': ('Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB', 6),
    'USDC': ('EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v', 6),
    'PYUSD': ('2b1kV6DkPAnxd5ixfnxCpjxmKwqjjaYmCZfHsFu24GXo', 6),
}


def _verify_solana(asset, network, txid, address):
    url = _env('DEPOSIT_RPC_URL_SOL',
               'https://api.mainnet-beta.solana.com')
    tx = _rpc(url, 'getTransaction', [txid, {
        'encoding': 'jsonParsed', 'commitment': 'finalized',
        'maxSupportedTransactionVersion': 0}])
    if tx is None:
        return _transient('Transaction not found yet; it may still be '
                          'propagating.')
    meta = tx.get('meta') or {}
    if meta.get('err') is not None:
        return _failed('Transaction failed on-chain.')
    slot = tx.get('slot')
    confirmations = 0
    if slot is not None:
        current = _rpc(url, 'getSlot', [{'commitment': 'finalized'}])
        if isinstance(current, int):
            # Slots are ~0.4s; treat finalized + slot distance as the
            # confirmation count (conservative, fail-closed).
            confirmations = max(0, current - int(slot) + 1)
    account_keys = ((tx.get('transaction') or {}).get('message') or {}) \
        .get('accountKeys') or []
    keys = [k.get('pubkey') if isinstance(k, dict) else k
            for k in account_keys]

    if asset == 'SOL':
        if address not in keys:
            return _failed('Transaction does not pay your assigned '
                           'deposit address.')
        index = keys.index(address)
        pre = (meta.get('preBalances') or [0] * len(keys))[index]
        post = (meta.get('postBalances') or [0] * len(keys))[index]
        lamports = int(post) - int(pre)
        if lamports <= 0:
            return _failed('Transaction does not increase your '
                           'deposit address balance.')
        return VerificationResult(
            outcome='verified',
            amount=Decimal(lamports) / Decimal(1_000_000_000),
            output_index=index, output_indexes=[index],
            confirmations=confirmations,
            reason=f'{confirmations} confirmation(s)')

    token = SOLANA_MINTS.get(asset)
    if token is None:
        return _failed(f'{asset} on Solana is not supported for deposits.')
    mint, decimals = token
    pre_by_index = {entry.get('accountIndex'): entry
                    for entry in meta.get('preTokenBalances') or []}
    outputs = []
    total_raw = 0
    for entry in meta.get('postTokenBalances') or []:
        if entry.get('owner') != address or entry.get('mint') != mint:
            continue
        index = entry.get('accountIndex')
        post_amount = int((entry.get('uiTokenAmount') or {})
                          .get('amount') or 0)
        pre_entry = pre_by_index.get(index) or {}
        pre_amount = int((pre_entry.get('uiTokenAmount') or {})
                         .get('amount') or 0)
        delta = post_amount - pre_amount
        if delta > 0:
            outputs.append(index)
            total_raw += delta
    if not outputs:
        return _failed(f'Transaction contains no {asset} transfer to '
                       'your assigned deposit address.')
    return VerificationResult(
        outcome='verified',
        amount=Decimal(total_raw) / Decimal(10 ** decimals),
        output_index=outputs[0], output_indexes=outputs,
        confirmations=confirmations,
        reason=f'{confirmations} confirmation(s)')


# --------------------------------------------------------------------- XRP

def _verify_xrp(asset, network, txid, address, destination_tag=None):
    url = _env('DEPOSIT_RPC_URL_XRP', 'https://xrplcluster.com')
    result = _rpc(url, 'tx', [{'transaction': txid.upper(),
                               'binary': False}])
    if not result or result.get('error'):
        return _transient('Transaction not found yet; it may still be '
                          'propagating.')
    if not result.get('validated'):
        return VerificationResult(
            outcome='verified', amount=None, output_index=None,
            confirmations=0,
            reason='Transaction seen, awaiting ledger validation.')
    tx = result.get('tx_json') or result
    meta = result.get('meta') or {}
    if tx.get('Account') == address:
        return _failed('Transaction spends from the deposit '
                       'address (sweep), not a deposit.')
    if tx.get('TransactionType') != 'Payment' \
            or tx.get('Destination') != address:
        return _failed('Transaction does not pay your assigned '
                       'deposit address.')
    if destination_tag is not None \
            and tx.get('DestinationTag') != destination_tag:
        return _failed('Transaction destination tag does not match '
                       'your assigned tag.')
    if meta.get('TransactionResult') not in (None, 'tesSUCCESS'):
        return _failed('Transaction failed on-chain.')
    delivered = meta.get('delivered_amount') or tx.get('Amount')
    if not isinstance(delivered, str) or not delivered.isdigit():
        return _failed('Transaction does not deliver native XRP.')
    ledger_index = result.get('ledger_index') or tx.get('ledger_index')
    confirmations = 1
    if ledger_index is not None:
        info = _rpc(url, 'server_info', [{}])
        validated = ((info or {}).get('info') or {}) \
            .get('validated_ledger') or {}
        current = validated.get('seq')
        if current is not None:
            confirmations = max(0, int(current) - int(ledger_index) + 1)
    return VerificationResult(
        outcome='verified',
        amount=Decimal(int(delivered)) / Decimal(1_000_000),
        output_index=0, output_indexes=[0],
        confirmations=confirmations,
        reason=f'{confirmations} confirmation(s)')


# --------------------------------------------------------------------- ADA

def _verify_ada(asset, network, txid, address):
    base = _env('DEPOSIT_API_URL_ADA',
                'https://api.koios.rest/api/v1').rstrip('/')
    rows = _http_json(f'{base}/tx_info',
                      {'_tx_hashes': [txid.lower().removeprefix('0x')]})
    if not rows:
        return _transient('Transaction not found yet; it may still be '
                          'propagating.')
    tx = rows[0]
    for inp in tx.get('inputs') or []:
        payment_addr = inp.get('payment_addr') or {}
        if isinstance(payment_addr, dict):
            payment_addr = payment_addr.get('bech32')
        if payment_addr == address:
            return _failed('Transaction spends from the deposit '
                           'address (sweep), not a deposit.')
    outputs = []
    total_lovelace = 0
    for index, output in enumerate(tx.get('outputs') or []):
        if output.get('payment_addr', {}).get('bech32') == address \
                or output.get('payment_addr') == address:
            outputs.append(index)
            total_lovelace += int(output.get('value') or 0)
    if not outputs:
        return _failed('Transaction does not pay your assigned '
                       'deposit address.')
    return VerificationResult(
        outcome='verified',
        amount=Decimal(total_lovelace) / Decimal(1_000_000),
        output_index=outputs[0], output_indexes=outputs,
        confirmations=int(tx.get('num_confirmations') or 0),
        reason=f"{int(tx.get('num_confirmations') or 0)} confirmation(s)")


# ---------------------------------------------------------------- dispatch

# (asset, network) pairs with a real verifier. Anything else fails
# closed at submission time (deposits disabled), never manual-trust.
VERIFIABLE_PAIRS = {
    ('BTC', 'BTC'), ('LTC', 'LTC'), ('DOGE', 'DOGE'),
    ('ETH', 'ERC20'), ('BNB', 'BEP20'),
    ('USDT', 'ERC20'), ('USDC', 'ERC20'), ('PYUSD', 'ERC20'),
    ('LINK', 'ERC20'), ('SHIB', 'ERC20'),
    ('USDT', 'BEP20'), ('USDC', 'BEP20'),
    ('TRX', 'TRC20'), ('USDT', 'TRC20'),
    ('SOL', 'SOL'), ('USDT', 'SOL'), ('USDC', 'SOL'), ('PYUSD', 'SOL'),
    ('XRP', 'XRP'), ('ADA', 'ADA'),
}


def verify_deposit_tx(asset, network, txid, address, destination_tag=None):
    """Verify one claimed deposit. Never raises for API problems."""
    asset = str(asset or '').strip().upper()
    network = str(network or '').strip().upper()
    txid = str(txid or '').strip()
    if (asset, network) not in VERIFIABLE_PAIRS:
        return _failed(f'{asset} deposits on {network} are disabled: '
                       'no on-chain verifier is available.')
    if validate_txid(network, txid):
        return _failed('Transaction ID is not well-formed for this '
                       'network.')
    if not address:
        return _failed('No deposit address is assigned to this account '
                       'for this network.')
    try:
        if network == 'BTC':
            return _verify_esplora(asset, network, txid, address)
        if network in ('LTC', 'DOGE'):
            return _verify_blockcypher(asset, network, txid, address)
        if network in ('ERC20', 'BEP20'):
            return _verify_evm(asset, network, txid, address)
        if network == 'TRC20':
            return _verify_tron(asset, network, txid, address)
        if network == 'SOL':
            return _verify_solana(asset, network, txid, address)
        if network == 'XRP':
            return _verify_xrp(asset, network, txid, address,
                               destination_tag=destination_tag)
        if network == 'ADA':
            return _verify_ada(asset, network, txid, address)
    except _Transient as exc:
        return _transient(str(exc))
    except Exception as exc:  # malformed API payload etc: fail closed
        return _transient(f'verification error: {exc}')
    return _failed(f'No verifier for {network}.')


# ------------------------------------------------------- address scanning
# Auto-detection: the poller scans each assigned per-user address for
# incoming transfers so users never type/paste a txid. Scanning only
# *discovers* candidate txids; every candidate still goes through
# verify_deposit_tx above before any credit, so a scanner false
# positive can never credit. API errors are transient (retry next
# run, never credit). Bounded: recent txs only (``limit``), assigned
# addresses only, already-known txs skipped by the caller.
#
# Native ETH/BNB have no address-history method on a plain JSON-RPC
# node, so they auto-detect only when Routescan (ETH) / NodeReal
# (BNB) keys are configured, or a legacy Etherscan-compatible
# explorer API (DEPOSIT_EXPLORER_API_URL_ERC20 / _BEP20); otherwise
# they keep the optional-txid fallback. Scanner candidates are
# never credited directly: verify_deposit_tx re-checks recipient,
# amount, receipt status and confirmations (reorg-safe: a tx that
# drops out or loses confirmations stays pending, never credits). EVM tokens scan via
# eth_getLogs Transfer events over a recent block window
# (DEPOSIT_SCAN_BLOCKS_<NETWORK>, default 10000 ERC20 / 30000 BEP20;
# the 2-minute cron only needs a window covering cron downtime --
# older deposits can still be claimed by pasting the txid).

@dataclass
class ScanResult:
    outcome: str  # 'ok' | 'transient' | 'unsupported'
    txids: list = field(default_factory=list)
    reason: str = ''


def _scan_limit(limit):
    try:
        return max(1, min(int(limit), 100))
    except (TypeError, ValueError):
        return 25


def auto_detect_supported(asset, network):
    """True if deposits to the assigned address are auto-detected."""
    asset = str(asset or '').strip().upper()
    network = str(network or '').strip().upper()
    if (asset, network) not in VERIFIABLE_PAIRS:
        return False
    if asset == 'ETH':
        return bool(_routescan_key()
                    or _env('DEPOSIT_EXPLORER_API_URL_ERC20'))
    if asset == 'BNB':
        return bool(_nodereal_key()
                    or _env('DEPOSIT_EXPLORER_API_URL_BEP20'))
    return True


AUTO_DETECT_PAIRS = {pair for pair in VERIFIABLE_PAIRS
                     if pair[0] not in ('ETH', 'BNB')}
# Pairs that need the optional-txid fallback unless an explorer API
# is configured (see above).
FALLBACK_PAIRS = VERIFIABLE_PAIRS - AUTO_DETECT_PAIRS


def _scan_esplora(address, limit):
    base = _env('DEPOSIT_API_URL_BTC', 'https://mempool.space/api').rstrip('/')
    _rate_gate('mempool')
    txs = _http_json(f'{base}/address/{address}/txs')
    txids = []
    for tx in (txs or [])[:limit]:
        # Skip operator sweeps (spending from the deposit address).
        if any((vin.get('prevout') or {}).get('scriptpubkey_address')
               == address for vin in tx.get('vin') or []):
            continue
        if any(vout.get('scriptpubkey_address') == address
               and int(vout.get('value') or 0) > 0
               for vout in tx.get('vout') or []):
            if tx.get('txid'):
                txids.append(tx['txid'])
    return txids


def _scan_blockcypher(network, address, limit):
    chain = {'LTC': 'ltc', 'DOGE': 'doge'}[network]
    base = _env(f'DEPOSIT_API_URL_{network}',
                f'https://api.blockcypher.com/v1/{chain}/main').rstrip('/')
    data = _http_json(f'{base}/addrs/{address}?limit={limit}')
    txids = []
    for ref in (data.get('txrefs') or []) + \
            (data.get('unconfirmed_txrefs') or []):
        # txrefs list outputs to this address; value>0 = received.
        if int(ref.get('value') or 0) > 0 and ref.get('tx_hash'):
            if ref['tx_hash'] not in txids:
                txids.append(ref['tx_hash'])
    return txids[:limit]


def _scan_evm_token(asset, network, address, limit):
    default_rpc = ('https://ethereum-rpc.publicnode.com'
                   if network == 'ERC20'
                   else 'https://bsc-dataseed.binance.org')
    url = _env(f'DEPOSIT_RPC_URL_{network}', default_rpc)
    contract, _decimals = EVM_TOKENS[(asset, network)]
    try:
        window = int(_env(f'DEPOSIT_SCAN_BLOCKS_{network}',
                          '10000' if network == 'ERC20' else '30000'))
    except ValueError:
        window = 10000
    current = int(_rpc(url, 'eth_blockNumber', []), 16)
    start = max(0, current - max(1, window))
    recipient_topic = '0x' + '00' * 12 + address.lower().removeprefix('0x')
    txids = []
    # Chunk ranges: many public RPCs cap eth_getLogs block spans.
    chunk = 10000
    block = start
    while block <= current and len(txids) < limit:
        end = min(current, block + chunk - 1)
        logs = _rpc(url, 'eth_getLogs', [{
            'fromBlock': hex(block), 'toBlock': hex(end),
            'address': contract,
            'topics': [_TRANSFER_TOPIC, None, recipient_topic],
        }]) or []
        for log in logs:
            txid = log.get('transactionHash')
            topics = log.get('topics') or []
            sender = ('0x' + topics[1][-40:].lower()
                      if len(topics) > 1 else '')
            if txid and sender != address.lower() and txid not in txids:
                txids.append(txid)
        block = end + 1
    return txids[-limit:]


def _scan_routescan_eth(address, limit):
    """ETH native history via Routescan txlist + txlistinternal."""
    txids = []
    for action in ('txlist', 'txlistinternal'):
        rows = _routescan_get(
            action, address=address, page=1, offset=limit, sort='desc')
        for row in rows:
            if not isinstance(row, dict):
                continue
            if (row.get('to') or '').lower() == address.lower() \
                    and (row.get('from') or '').lower() != address.lower() \
                    and int(row.get('value') or 0) > 0 \
                    and row.get('isError') in (None, '0', 0) \
                    and row.get('txreceipt_status') in (None, '', '1', 1) \
                    and row.get('hash') and row['hash'] not in txids:
                txids.append(row['hash'])
    return txids[:limit]


def _scan_nodereal_bnb(address, limit):
    """BNB native history via NodeReal nr_getAssetTransfers.

    toBlock=latest alone makes NodeReal scan the most recent
    100,000 blocks; older deposits keep the optional-txid path.
    """
    rows = _nodereal_transfers(
        category=['external', 'internal'], toAddress=address,
        toBlock='latest', order='desc', excludeZeroValue=True,
        maxCount=hex(limit))
    txids = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        if (row.get('to') or '').lower() == address.lower() \
                and (row.get('from') or '').lower() != address.lower() \
                and int(row.get('value') or '0x0', 16) > 0 \
                and row.get('receiptsStatus') in (None, 1, '1') \
                and row.get('asset') in (None, 'BNB') \
                and row.get('hash') and row['hash'] not in txids:
            txids.append(row['hash'])
    return txids[:limit]


def _scan_evm_native_explorer(network, address, limit):
    base = _env(f'DEPOSIT_EXPLORER_API_URL_{network}').rstrip('/')
    if not base:
        return None  # unsupported without an explorer/indexer
    key = _env(f'DEPOSIT_EXPLORER_API_KEY_{network}')
    url = (f'{base}?module=account&action=txlist&address={address}'
           f'&page=1&offset={limit}&sort=desc')
    if key:
        url += f'&apikey={key}'
    data = _http_json(url)
    txids = []
    for tx in (data.get('result') or []) if isinstance(data, dict) else []:
        if not isinstance(tx, dict):
            continue
        if (tx.get('to') or '').lower() == address.lower() \
                and (tx.get('from') or '').lower() != address.lower() \
                and int(tx.get('value') or 0) > 0 \
                and tx.get('isError') in (None, '0', 0) \
                and tx.get('hash'):
            txids.append(tx['hash'])
    return txids


def _tron_headers():
    headers = {}
    api_key = _trongrid_key()
    if api_key:
        headers['TRON-PRO-API-KEY'] = api_key
    return headers


def _scan_tron(asset, address, limit):
    base = _env('DEPOSIT_API_URL_TRC20',
                'https://api.trongrid.io').rstrip('/')
    headers = _tron_headers()
    txids = []
    _rate_gate('trongrid')
    if asset == 'USDT':
        data = _http_json(
            f'{base}/v1/accounts/{address}/transactions/trc20'
            f'?limit={limit}&only_confirmed=true&only_to=true'
            f'&contract_address={TRON_USDT_CONTRACT}',
            headers=headers)
        for tx in (data.get('data') or []) if isinstance(data, dict) else []:
            token = tx.get('token_info') or {}
            if tx.get('to') == address and tx.get('from') != address \
                    and tx.get('type') in (None, 'Transfer') \
                    and token.get('address') in (None, TRON_USDT_CONTRACT) \
                    and tx.get('transaction_id'):
                txids.append(tx['transaction_id'])
        return txids
    # Native TRX
    data = _http_json(
        f'{base}/v1/accounts/{address}/transactions?limit={limit}'
        '&only_confirmed=true&only_to=true',
        headers=headers)
    user_hex = _tron_hex_address(address)
    for tx in (data.get('data') or []) if isinstance(data, dict) else []:
        contracts = ((tx.get('raw_data') or {}).get('contract') or [])
        for contract in contracts:
            value = ((contract.get('parameter') or {}).get('value') or {})
            if contract.get('type') == 'TransferContract' \
                    and str(value.get('to_address') or '').lower() == user_hex \
                    and str(value.get('owner_address') or '').lower() != user_hex \
                    and int(value.get('amount') or 0) > 0 \
                    and tx.get('txID'):
                txids.append(tx['txID'])
                break
    return txids


def _scan_solana(asset, address, limit):
    url = _env('DEPOSIT_RPC_URL_SOL',
               'https://api.mainnet-beta.solana.com')
    targets = [address]
    if asset != 'SOL':
        mint, _decimals = SOLANA_MINTS[asset]
        accounts = _rpc(url, 'getTokenAccountsByOwner', [
            address, {'mint': mint}, {'encoding': 'jsonParsed'}]) or {}
        targets = [entry.get('pubkey')
                   for entry in accounts.get('value') or []
                   if entry.get('pubkey')]
    txids = []
    for target in targets:
        signatures = _rpc(url, 'getSignaturesForAddress',
                          [target, {'limit': limit}]) or []
        for entry in signatures:
            if entry.get('err') is None and entry.get('signature') \
                    and entry['signature'] not in txids:
                txids.append(entry['signature'])
    return txids[:limit]


def _scan_xrp(address, destination_tag, limit):
    url = _env('DEPOSIT_RPC_URL_XRP', 'https://xrplcluster.com')
    result = _rpc(url, 'account_tx', [{
        'account': address, 'limit': limit,
        'ledger_index_min': -1, 'ledger_index_max': -1}]) or {}
    txids = []
    for entry in result.get('transactions') or []:
        tx = entry.get('tx_json') or entry.get('tx') or {}
        meta = entry.get('meta') or {}
        if tx.get('TransactionType') != 'Payment' \
                or tx.get('Destination') != address \
                or tx.get('Account') == address:
            continue
        if destination_tag is not None \
                and tx.get('DestinationTag') != destination_tag:
            continue
        if meta.get('TransactionResult') not in (None, 'tesSUCCESS'):
            continue
        txid = tx.get('hash') or entry.get('hash')
        if txid:
            txids.append(txid)
    return txids


def _scan_ada(address, limit):
    base = _env('DEPOSIT_API_URL_ADA',
                'https://api.koios.rest/api/v1').rstrip('/')
    rows = _http_json(f'{base}/address_txs', {'_addresses': [address]})
    txids = []
    for row in rows or []:
        txid = row.get('tx_hash') if isinstance(row, dict) else None
        if txid and txid not in txids:
            txids.append(txid)
    # Koios returns oldest-first; keep the most recent ``limit``.
    # The verifier rejects spends/sweeps and non-paying txs.
    return txids[-limit:]


def scan_address_txs(asset, network, address, destination_tag=None,
                     limit=25):
    """Discover recent txids paying ``address``. Never raises for
    API problems; candidates still require verify_deposit_tx."""
    asset = str(asset or '').strip().upper()
    network = str(network or '').strip().upper()
    limit = _scan_limit(limit)
    if (asset, network) not in VERIFIABLE_PAIRS or not address:
        return ScanResult(outcome='unsupported',
                          reason=f'No scanner for {asset} on {network}.')
    try:
        if network == 'BTC':
            txids = _scan_esplora(address, limit)
        elif network in ('LTC', 'DOGE'):
            txids = _scan_blockcypher(network, address, limit)
        elif network in ('ERC20', 'BEP20'):
            if asset in ('ETH', 'BNB'):
                if asset == 'ETH' and _routescan_key():
                    txids = _scan_routescan_eth(address, limit)
                elif asset == 'BNB' and _nodereal_key():
                    txids = _scan_nodereal_bnb(address, limit)
                else:
                    txids = _scan_evm_native_explorer(
                        network, address, limit)
                if txids is None:
                    env_var = ('DEPOSIT_ROUTESCAN_API_KEY'
                               if asset == 'ETH'
                               else 'DEPOSIT_NODEREAL_API_KEY')
                    return ScanResult(
                        outcome='unsupported',
                        reason=f'{asset} auto-detection is not '
                               f'configured ({env_var} not set); '
                               'optional txid submission remains.')
            else:
                txids = _scan_evm_token(asset, network, address, limit)
        elif network == 'TRC20':
            txids = _scan_tron(asset, address, limit)
        elif network == 'SOL':
            txids = _scan_solana(asset, address, limit)
        elif network == 'XRP':
            txids = _scan_xrp(address, destination_tag, limit)
        elif network == 'ADA':
            txids = _scan_ada(address, limit)
        else:
            return ScanResult(outcome='unsupported',
                              reason=f'No scanner for {network}.')
    except _Transient as exc:
        return ScanResult(outcome='transient', reason=str(exc))
    except Exception as exc:  # malformed payload etc: fail closed
        return ScanResult(outcome='transient',
                          reason=f'scan error: {exc}')
    # Only well-formed txids become candidates.
    txids = [t for t in dict.fromkeys(txids)
             if not validate_txid(network, t)]
    return ScanResult(outcome='ok', txids=txids)
