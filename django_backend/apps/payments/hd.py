"""Watch-only HD address derivation (BIP32 public derivation).

Only extended *public* keys (xpub/zpub/tpub/...) are ever read, from
server environment variables. No private key, seed or mnemonic is
accepted, stored or needed anywhere in this codebase: derivation can
produce deposit addresses but can never spend. The operator keeps the
corresponding wallet offline and sweeps funds themselves.

Pure stdlib: secp256k1 point arithmetic, HMAC-SHA512 CKDpub,
hash160, base58check, bech32 (BIP-173) and Keccak-256 (for EVM/TRON
addresses; hashlib.sha3_256 is NIST SHA-3, not Keccak).
"""
import hashlib
import hmac as hmac_module

# ---------------------------------------------------------------- secp256k1
_P = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEFFFFFC2F
_N = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141
_G = (
    0x79BE667EF9DCBBAC55A06295CE870B07029BFCDB2DCE28D959F2815B16F81798,
    0x483ADA7726A3C4655DA4FBFC0E1108A8FD17B448A68554199C47D08FFB10D4B8,
)


def _point_add(p1, p2):
    if p1 is None:
        return p2
    if p2 is None:
        return p1
    x1, y1 = p1
    x2, y2 = p2
    if x1 == x2 and (y1 + y2) % _P == 0:
        return None
    if p1 == p2:
        slope = (3 * x1 * x1) * pow(2 * y1, -1, _P) % _P
    else:
        slope = (y2 - y1) * pow(x2 - x1, -1, _P) % _P
    x3 = (slope * slope - x1 - x2) % _P
    y3 = (slope * (x1 - x3) - y1) % _P
    return x3, y3


def _point_mul(scalar, point=_G):
    result = None
    addend = point
    while scalar:
        if scalar & 1:
            result = _point_add(result, addend)
        addend = _point_add(addend, addend)
        scalar >>= 1
    return result


def _parse_pubkey(data):
    if len(data) == 33 and data[0] in (2, 3):
        x = int.from_bytes(data[1:], 'big')
        y_sq = (pow(x, 3, _P) + 7) % _P
        y = pow(y_sq, (_P + 1) // 4, _P)
        if (y & 1) != (data[0] & 1):
            y = _P - y
        return x, y
    if len(data) == 65 and data[0] == 4:
        return (int.from_bytes(data[1:33], 'big'),
                int.from_bytes(data[33:], 'big'))
    raise ValueError('Invalid public key encoding.')


def _serialize_pubkey(point):
    x, y = point
    return bytes([2 | (y & 1)]) + x.to_bytes(32, 'big')


# ---------------------------------------------------------------- encodings
_B58 = '123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz'


def _b58decode(value):
    if not value or any(c not in _B58 for c in value):
        raise ValueError('Invalid base58 string.')
    number = 0
    for char in value:
        number = number * 58 + _B58.index(char)
    pad = len(value) - len(value.lstrip('1'))
    body = number.to_bytes((number.bit_length() + 7) // 8, 'big') if number else b''
    return b'\x00' * pad + body


def _b58encode(raw):
    pad = len(raw) - len(raw.lstrip(b'\x00'))
    number = int.from_bytes(raw, 'big') if raw.strip(b'\x00') else 0
    encoded = ''
    while number:
        number, rem = divmod(number, 58)
        encoded = _B58[rem] + encoded
    return '1' * pad + encoded


def base58check_encode(payload):
    checksum = hashlib.sha256(hashlib.sha256(payload).digest()).digest()[:4]
    return _b58encode(payload + checksum)


def _base58check_decode(value):
    raw = _b58decode(value)
    if len(raw) < 5:
        raise ValueError('Invalid base58check string.')
    payload, checksum = raw[:-4], raw[-4:]
    expected = hashlib.sha256(hashlib.sha256(payload).digest()).digest()[:4]
    if checksum != expected:
        raise ValueError('Base58check checksum mismatch.')
    return payload


def hash160(data):
    return hashlib.new('ripemd160', hashlib.sha256(data).digest()).digest()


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


def _convert_bits(data, from_bits, to_bits):
    acc = 0
    bits = 0
    result = []
    max_value = (1 << to_bits) - 1
    for value in data:
        acc = (acc << from_bits) | value
        bits += from_bits
        while bits >= to_bits:
            bits -= to_bits
            result.append((acc >> bits) & max_value)
    if bits:
        result.append((acc << (to_bits - bits)) & max_value)
    return result


def bech32_encode(hrp, witness_version, program):
    data = [witness_version] + _convert_bits(program, 8, 5)
    expanded = [ord(c) >> 5 for c in hrp] + [0] + [ord(c) & 31 for c in hrp]
    polymod = _bech32_polymod(expanded + data + [0] * 6) ^ 1
    checksum = [(polymod >> 5 * (5 - i)) & 31 for i in range(6)]
    return hrp + '1' + ''.join(_BECH32_CHARSET[d] for d in data + checksum)


# Keccak-256 (original Keccak padding 0x01, not NIST SHA-3 0x06).
_KECCAK_RC = [
    0x0000000000000001, 0x0000000000008082, 0x800000000000808A,
    0x8000000080008000, 0x000000000000808B, 0x0000000080000001,
    0x8000000080008081, 0x8000000000008009, 0x000000000000008A,
    0x0000000000000088, 0x0000000080008009, 0x000000008000000A,
    0x000000008000808B, 0x800000000000008B, 0x8000000000008089,
    0x8000000000008003, 0x8000000000008002, 0x8000000000000080,
    0x000000000000800A, 0x800000008000000A, 0x8000000080008081,
    0x8000000000008080, 0x0000000080000001, 0x8000000080008008,
]
_KECCAK_RHO = [
    0, 1, 62, 28, 27, 36, 44, 6, 55, 20, 3, 10, 43, 25, 39, 41,
    45, 15, 21, 8, 18, 2, 61, 56, 14,
]
_MASK64 = (1 << 64) - 1


def _rol64(value, shift):
    if not shift:
        return value & _MASK64
    return ((value << shift) | (value >> (64 - shift))) & _MASK64


def keccak256(data=b''):
    rate = 136  # 1088-bit rate for 256-bit output
    state = [0] * 25

    def permute():
        for rc in _KECCAK_RC:
            columns = [
                state[x] ^ state[x + 5] ^ state[x + 10] ^ state[x + 15]
                ^ state[x + 20] for x in range(5)]
            for x in range(5):
                delta = columns[(x - 1) % 5] ^ _rol64(columns[(x + 1) % 5], 1)
                for y in range(0, 25, 5):
                    state[y + x] ^= delta
            moved = [0] * 25
            for x in range(5):
                for y in range(5):
                    moved[y + 5 * ((2 * x + 3 * y) % 5)] = _rol64(
                        state[x + 5 * y], _KECCAK_RHO[x + 5 * y])
            for y in range(0, 25, 5):
                row = moved[y:y + 5]
                for x in range(5):
                    state[y + x] = row[x] ^ (
                        (~row[(x + 1) % 5] & _MASK64) & row[(x + 2) % 5])
            state[0] ^= rc

    padded = bytearray(data)
    padded.append(0x01)
    while len(padded) % rate != rate - 1:
        padded.append(0x00)
    padded.append(0x80)
    for offset in range(0, len(padded), rate):
        block = padded[offset:offset + rate]
        for i in range(rate // 8):
            state[i] ^= int.from_bytes(block[i * 8:(i + 1) * 8], 'little')
        permute()
    return b''.join(state[i].to_bytes(8, 'little') for i in range(4))


# ---------------------------------------------------------------- BIP32
# Extended-public-key version bytes -> default address type.
_VERSION_ADDRESS_TYPE = {
    0x0488B21E: 'p2pkh',    # xpub
    0x049D7CB2: 'p2sh-p2wpkh',  # ypub (unsupported for deposits)
    0x04B24746: 'p2wpkh',   # zpub
    0x043587CF: 'p2pkh',    # tpub (testnet)
    0x045F1CF6: 'p2wpkh',   # vpub (testnet)
    0x019DA462: 'p2pkh',    # Ltub (Litecoin)
    0x01B26EF6: 'p2wpkh',   # Ltpv?/mtub variants vary by wallet
    0x02FACAFD: 'p2pkh',    # dgub (Dogecoin)
}


class ExtendedPublicKey:
    """Parsed watch-only extended public key."""

    def __init__(self, version, depth, fingerprint, child_number,
                 chain_code, point):
        self.version = version
        self.depth = depth
        self.fingerprint = fingerprint
        self.child_number = child_number
        self.chain_code = chain_code
        self.point = point

    @classmethod
    def parse(cls, text):
        text = str(text or '').strip()
        if not text:
            raise ValueError('Extended public key is empty.')
        # Refuse anything that looks like a private extended key.
        if text[:4].lower() in ('xprv', 'yprv', 'zprv', 'tprv', 'vprv',
                                'ltpv', 'dprv'):
            raise ValueError(
                'Private extended keys must never be configured; '
                'supply the watch-only public key (xpub/zpub) instead.')
        payload = _base58check_decode(text)
        if len(payload) != 78:
            raise ValueError('Extended public key must decode to 78 bytes.')
        version = int.from_bytes(payload[0:4], 'big')
        depth = payload[4]
        fingerprint = payload[5:9]
        child_number = int.from_bytes(payload[9:13], 'big')
        chain_code = payload[13:45]
        point = _parse_pubkey(payload[45:78])
        return cls(version, depth, fingerprint, child_number,
                   chain_code, point)

    @property
    def default_address_type(self):
        return _VERSION_ADDRESS_TYPE.get(self.version, 'p2wpkh')

    def derive(self, index):
        """CKDpub for one non-hardened index. Returns a new key."""
        if not isinstance(index, int) or not 0 <= index < 0x80000000:
            raise ValueError('Derivation index must be in [0, 2^31).')
        data = _serialize_pubkey(self.point) + index.to_bytes(4, 'big')
        digest = hmac_module.new(self.chain_code, data,
                                 hashlib.sha512).digest()
        tweak = int.from_bytes(digest[:32], 'big')
        if tweak >= _N:
            raise ValueError('Invalid derivation tweak; use another index.')
        child_point = _point_add(_point_mul(tweak), self.point)
        if child_point is None:
            raise ValueError('Invalid derived key; use another index.')
        fingerprint = hash160(_serialize_pubkey(self.point))[:4]
        return ExtendedPublicKey(
            self.version, self.depth + 1, fingerprint, index,
            digest[32:], child_point)


def address_for_key(key, network, address_type=None):
    """Deposit address for a derived public key on ``network``."""
    network = str(network or '').strip().upper()
    address_type = (address_type or key.default_address_type).lower()
    if network == 'DOGE' and address_type == 'p2wpkh':
        address_type = 'p2pkh'  # Dogecoin has no segwit deposit format
    compressed = _serialize_pubkey(key.point)
    if network in ('ERC20', 'BEP20'):
        x, y = key.point
        raw = x.to_bytes(32, 'big') + y.to_bytes(32, 'big')
        return '0x' + keccak256(raw)[-20:].hex()
    if network == 'TRC20':
        x, y = key.point
        raw = x.to_bytes(32, 'big') + y.to_bytes(32, 'big')
        return base58check_encode(b'\x41' + keccak256(raw)[-20:])
    if network in ('BTC', 'LTC', 'DOGE'):
        if address_type == 'p2wpkh':
            hrp = {'BTC': 'bc', 'LTC': 'ltc'}.get(network)
            if hrp is None:
                raise ValueError(f'{network} has no bech32 deposit format.')
            return bech32_encode(hrp, 0, hash160(compressed))
        if address_type == 'p2pkh':
            version = {'BTC': b'\x00', 'LTC': b'\x30', 'DOGE': b'\x1e'}[network]
            return base58check_encode(version + hash160(compressed))
        raise ValueError(
            f'Unsupported address type {address_type!r} for {network}; '
            'use a zpub (p2wpkh) or xpub (p2pkh).')
    raise ValueError(f'HD derivation is not supported for {network}.')


def derive_address(extended_public_key, network, index, address_type=None):
    """(address, derivation_path) for ``index`` under an account xpub.

    Uses the standard external chain ``m/0/<index>`` so the derived
    addresses appear as ordinary receive addresses in Sparrow /
    Electrum / hardware wallets and can be swept from there.
    """
    key = ExtendedPublicKey.parse(extended_public_key)
    child = key.derive(0).derive(index)
    # Testnet BTC: tpub/vpub keys produce tb1/m/n addresses.
    if network.upper() == 'BTC' and key.version in (0x043587CF, 0x045F1CF6):
        resolved = (address_type or key.default_address_type).lower()
        compressed = _serialize_pubkey(child.point)
        if resolved == 'p2wpkh':
            return bech32_encode('tb', 0, hash160(compressed)), f'm/0/{index}'
        return base58check_encode(b'\x6f' + hash160(compressed)), f'm/0/{index}'
    return address_for_key(child, network, address_type), f'm/0/{index}'
