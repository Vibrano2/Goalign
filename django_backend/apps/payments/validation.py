"""Shared money-flow validation: asset/network pairs, amounts,
destination addresses and transaction ids (audit v2 H4/H5/H7/M4).

Address checks are format + checksum where the chain's encoding
allows it with the stdlib only:

- ERC20/BEP20: ``0x`` + 40 hex chars (EIP-55 mixed-case checksum is
  NOT verified -- that needs Keccak-256, which the stdlib lacks).
- TRC20/BTC(legacy)/LTC(legacy)/DOGE/XRP: base58check double-SHA256
  checksum and version byte verified.
- BTC/LTC segwit and ADA: bech32 (BIP-173) checksum verified.
- SOL: base58 decoding to exactly 32 bytes.

These checks catch typos and wrong-network addresses; they cannot
prove an address is controlled by the platform or the user.
"""
import hashlib
import re
from decimal import Decimal, InvalidOperation

# The only asset/network combinations the platform accepts for manual
# deposits and crypto withdrawals. Anything else (e.g. BTC on TRC20)
# is rejected even if both halves are individually known.
ASSET_NETWORKS = {
    'BTC': {'BTC'},
    'ETH': {'ERC20'},
    'SOL': {'SOL'},
    'XRP': {'XRP'},
    'USDC': {'ERC20', 'BEP20', 'SOL'},
    'USDT': {'TRC20', 'ERC20', 'BEP20', 'SOL'},
    'PYUSD': {'ERC20', 'SOL'},
    'DOGE': {'DOGE'},
    'LINK': {'ERC20'},
    'ADA': {'ADA'},
    'LTC': {'LTC'},
    'SHIB': {'ERC20'},
    'TRX': {'TRC20'},
    'BNB': {'BEP20'},
}
SUPPORTED_ASSETS = set(ASSET_NETWORKS)
SUPPORTED_NETWORKS = set().union(*ASSET_NETWORKS.values())

# Sane per-asset bounds for a single manual deposit / withdrawal, in
# asset units. These are anti-fat-finger / anti-abuse caps, not a
# substitute for admin verification of the actual transfer.
ASSET_MIN_AMOUNT = {
    'BTC': Decimal('0.0001'), 'ETH': Decimal('0.001'),
    'SOL': Decimal('0.01'), 'XRP': Decimal('1'),
    'USDC': Decimal('1'), 'USDT': Decimal('1'), 'PYUSD': Decimal('1'),
    'DOGE': Decimal('1'), 'LINK': Decimal('0.1'), 'ADA': Decimal('1'),
    'LTC': Decimal('0.001'), 'SHIB': Decimal('1000'),
    'TRX': Decimal('1'), 'BNB': Decimal('0.001'),
}
ASSET_MAX_AMOUNT = {
    'BTC': Decimal('100'), 'ETH': Decimal('10000'),
    'SOL': Decimal('100000'), 'XRP': Decimal('10000000'),
    'USDC': Decimal('1000000'), 'USDT': Decimal('1000000'),
    'PYUSD': Decimal('1000000'), 'DOGE': Decimal('100000000'),
    'LINK': Decimal('1000000'), 'ADA': Decimal('10000000'),
    'LTC': Decimal('100000'), 'SHIB': Decimal('1000000000000'),
    'TRX': Decimal('100000000'), 'BNB': Decimal('100000'),
}
DEFAULT_MIN_AMOUNT = Decimal('0.00000001')
DEFAULT_MAX_AMOUNT = Decimal('1000000')
MAX_DECIMAL_PLACES = 8
_EIGHT_DP = Decimal('0.00000001')


def pair_supported(asset, network):
    return network in ASSET_NETWORKS.get(asset, set())


def parse_amount(value, asset=None, *, field='amount'):
    """Parse a money amount or raise ValueError with a user message.

    Rejects NaN/Infinity (``Decimal('NaN')`` parses fine and used to
    500), non-positive values, more than 8 decimal places (which the
    DECIMAL(30,8) columns would silently round), and amounts outside
    the per-asset min/max bounds when ``asset`` is given.
    """
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        raise ValueError(f'{field.capitalize()} must be a valid number.')
    if amount.is_nan() or amount.is_infinite():
        raise ValueError(f'{field.capitalize()} must be a finite number.')
    if amount <= 0:
        raise ValueError(f'{field.capitalize()} must be greater than zero.')
    try:
        if amount != amount.quantize(_EIGHT_DP):
            raise ValueError(
                f'{field.capitalize()} supports at most '
                f'{MAX_DECIMAL_PLACES} decimal places.')
    except InvalidOperation:
        raise ValueError(f'{field.capitalize()} is too large.')
    if asset:
        minimum = ASSET_MIN_AMOUNT.get(asset, DEFAULT_MIN_AMOUNT)
        maximum = ASSET_MAX_AMOUNT.get(asset, DEFAULT_MAX_AMOUNT)
        if amount < minimum:
            raise ValueError(
                f'{field.capitalize()} is below the minimum of '
                f'{minimum} {asset}.')
        if amount > maximum:
            raise ValueError(
                f'{field.capitalize()} exceeds the maximum of '
                f'{maximum} {asset}.')
    return amount


_HEX64_RE = re.compile(r'^(0x)?[0-9a-fA-F]{64}$')


def normalize_tx_reference(reference):
    """Canonical form used for replay/uniqueness checks.

    Hex transaction hashes are case-insensitive and may or may not
    carry a ``0x`` prefix, so those variants collapse to one value.
    Base58 signatures (Solana) are case-sensitive and kept verbatim.
    """
    ref = str(reference or '').strip()
    ref = re.sub(r'\s+', '', ref)
    if _HEX64_RE.match(ref):
        return ref.lower().removeprefix('0x')
    return ref


# ------------------------------------------------------------- base58

_B58_ALPHABET = '123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz'
_RIPPLE_ALPHABET = 'rpshnaf39wBUDNEGHJKLM4PQRST7VWXYZ2bcdeCg65jkm8oFqi1tuvAxyz'


def _b58decode(value, alphabet=_B58_ALPHABET):
    if not value or any(c not in alphabet for c in value):
        return None
    number = 0
    for char in value:
        number = number * 58 + alphabet.index(char)
    pad = len(value) - len(value.lstrip(alphabet[0]))
    body = number.to_bytes((number.bit_length() + 7) // 8, 'big') if number else b''
    return b'\x00' * pad + body


def _base58check_payload(value, alphabet=_B58_ALPHABET):
    """Decoded payload if the base58check checksum verifies, else None."""
    raw = _b58decode(value, alphabet)
    if raw is None or len(raw) < 5:
        return None
    payload, checksum = raw[:-4], raw[-4:]
    expected = hashlib.sha256(hashlib.sha256(payload).digest()).digest()[:4]
    if checksum != expected:
        return None
    return payload


# ------------------------------------------------------------- bech32

_BECH32_CHARSET = 'qpzry9x8gf2tvdw0s3jn54khce6mua7l'


def _bech32_polymod(values):
    generators = [0x3b6a57b2, 0x26508e6d, 0x1ea119fa, 0x3d4233dd, 0x2a1462b3]
    chk = 1
    for value in values:
        top = chk >> 25
        chk = ((chk & 0x1ffffff) << 5) ^ value
        for i, gen in enumerate(generators):
            if (top >> i) & 1:
                chk ^= gen
    return chk


def _bech32_valid(value, hrp):
    value = value.lower()
    if not value.startswith(hrp + '1') or len(value) < len(hrp) + 7:
        return False
    data_part = value[len(hrp) + 1:]
    if any(c not in _BECH32_CHARSET for c in data_part):
        return False
    expanded = [ord(c) >> 5 for c in hrp] + [0] + [ord(c) & 31 for c in hrp]
    data = [_BECH32_CHARSET.index(c) for c in data_part]
    # BIP-173 checksum constant 1 (bech32, not bech32m). Taproot
    # (bc1p...) uses bech32m constant 0x2bc830a3; accept either so
    # valid taproot deposit addresses are not rejected.
    return _bech32_polymod(expanded + data) in (1, 0x2bc830a3)


# ---------------------------------------------------------- addresses

_EVM_RE = re.compile(r'^0x[0-9a-fA-F]{40}$')


def validate_address(network, address):
    """Return an error message, or None if the address is well-formed
    for ``network`` (format + checksum where feasible)."""
    network = str(network or '').strip().upper()
    address = str(address or '').strip()
    if not address:
        return 'Address is required.'
    if len(address) > 255 or any(c.isspace() for c in address):
        return 'Address is not valid for this network.'

    if network in ('ERC20', 'BEP20'):
        if not _EVM_RE.match(address):
            return (f'Address must be a 0x-prefixed 40-hex-character '
                    f'{network} address.')
        return None
    if network == 'TRC20':
        payload = _base58check_payload(address)
        if (len(address) != 34 or not address.startswith('T')
                or payload is None or len(payload) != 21
                or payload[0] != 0x41):
            return 'Address must be a valid TRC20 (Tron) address starting with T.'
        return None
    if network == 'BTC':
        if address.lower().startswith('bc1'):
            if _bech32_valid(address, 'bc') and len(address) in (42, 62):
                return None
            return 'Address must be a valid BTC bech32 address.'
        payload = _base58check_payload(address)
        if payload is None or len(payload) != 21 or payload[0] not in (0x00, 0x05):
            return 'Address must be a valid BTC address.'
        return None
    if network == 'LTC':
        if address.lower().startswith('ltc1'):
            if _bech32_valid(address, 'ltc'):
                return None
            return 'Address must be a valid LTC bech32 address.'
        payload = _base58check_payload(address)
        if payload is None or len(payload) != 21 or payload[0] not in (0x30, 0x32):
            return 'Address must be a valid LTC address.'
        return None
    if network == 'DOGE':
        payload = _base58check_payload(address)
        if payload is None or len(payload) != 21 or payload[0] != 0x1E:
            return 'Address must be a valid DOGE address.'
        return None
    if network == 'XRP':
        payload = _base58check_payload(address, _RIPPLE_ALPHABET)
        if (not address.startswith('r') or payload is None
                or len(payload) != 21 or payload[0] != 0x00):
            return 'Address must be a valid XRP address starting with r.'
        return None
    if network == 'SOL':
        raw = _b58decode(address)
        if raw is None or len(raw) != 32:
            return 'Address must be a valid Solana address.'
        return None
    if network == 'ADA':
        if _bech32_valid(address, 'addr') and 50 <= len(address) <= 120:
            return None
        return 'Address must be a valid Cardano (addr1...) address.'
    return f'Unsupported network: {network}'


def validate_txid(network, txid):
    """Return an error message, or None if ``txid`` is well-formed for
    ``network``. Format only -- existence on-chain is verified by the
    admin against an explorer (no RPC integration exists)."""
    network = str(network or '').strip().upper()
    txid = str(txid or '').strip()
    if not txid:
        return 'Transaction ID is required.'
    if network in ('ERC20', 'BEP20'):
        if not re.match(r'^0x[0-9a-fA-F]{64}$', txid):
            return ('That does not look like a complete transaction ID. '
                    'Copy it from your wallet instead of typing it -- '
                    'or skip it: deposits to your address are detected '
                    'automatically.')
        return None
    if network in ('TRC20', 'BTC', 'LTC', 'DOGE', 'XRP', 'ADA'):
        if not _HEX64_RE.match(txid):
            return ('That does not look like a complete transaction ID. '
                    'Copy it from your wallet instead of typing it -- '
                    'or skip it: deposits to your address are detected '
                    'automatically.')
        return None
    if network == 'SOL':
        raw = _b58decode(txid)
        if raw is None or len(raw) != 64:
            return ('That does not look like a complete transaction ID. '
                    'Copy it from your wallet instead of typing it -- '
                    'or skip it: deposits to your address are detected '
                    'automatically.')
        return None
    # Unknown/legacy network: still refuse free-form junk.
    if len(txid) < 8 or len(txid) > 128 or any(c.isspace() for c in txid):
        return 'Transaction ID is not valid.'
    return None


_EXPLORERS = {
    'ERC20': 'https://etherscan.io/tx/{tx}',
    'BEP20': 'https://bscscan.com/tx/{tx}',
    'TRC20': 'https://tronscan.org/#/transaction/{tx}',
    'BTC': 'https://blockstream.info/tx/{tx}',
    'SOL': 'https://solscan.io/tx/{tx}',
    'XRP': 'https://xrpscan.com/tx/{tx}',
    'ADA': 'https://cardanoscan.io/transaction/{tx}',
    'DOGE': 'https://blockchair.com/dogecoin/transaction/{tx}',
    'LTC': 'https://blockchair.com/litecoin/transaction/{tx}',
}


def explorer_url(network, tx_reference):
    """Public explorer link for a tx reference, or None if the
    reference is not a well-formed hash for the network."""
    network = str(network or '').strip().upper()
    template = _EXPLORERS.get(network)
    if not template or validate_txid(network, tx_reference):
        return None
    tx = str(tx_reference).strip()
    if network in ('TRC20', 'BTC', 'LTC', 'DOGE', 'XRP', 'ADA'):
        tx = tx.lower().removeprefix('0x')
    return template.format(tx=tx)
