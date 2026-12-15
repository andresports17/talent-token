"""Small, dependency-free Ethereum helpers: Keccak-256 and EIP-55 address checksums.

Python's hashlib.sha3_256 is the final NIST SHA-3, which pads differently from the
Keccak-256 that Ethereum uses, so it gives different hashes. This module implements
the original Keccak-f[1600] permutation in pure Python. It is slow but only ever
hashes 40-character addresses here. Known test vectors are checked in the tests.
"""

from __future__ import annotations

import re

_MASK = (1 << 64) - 1

_RC = (
    0x0000000000000001, 0x0000000000008082, 0x800000000000808A, 0x8000000080008000,
    0x000000000000808B, 0x0000000080000001, 0x8000000080008081, 0x8000000000008009,
    0x000000000000008A, 0x0000000000000088, 0x0000000080008009, 0x000000008000000A,
    0x000000008000808B, 0x800000000000008B, 0x8000000000008089, 0x8000000000008003,
    0x8000000000008002, 0x8000000000000080, 0x000000000000800A, 0x800000008000000A,
    0x8000000080008081, 0x8000000000008080, 0x0000000080000001, 0x8000000080008008,
)

# _ROT[x][y]: rotation offset of lane (x, y).
_ROT = (
    (0, 36, 3, 41, 18),
    (1, 44, 10, 45, 2),
    (62, 6, 43, 15, 61),
    (28, 55, 25, 21, 56),
    (27, 20, 39, 8, 14),
)

_RATE = 136  # bytes, for Keccak-256 (capacity 512 bits)

ADDRESS_RE = re.compile(r"^0x[0-9a-fA-F]{40}$")
TX_HASH_RE = re.compile(r"^0x[0-9a-fA-F]{64}$")
ZERO_ADDRESS = "0x" + "0" * 40


def _rotl(v: int, n: int) -> int:
    return ((v << n) | (v >> (64 - n))) & _MASK if n else v


def _keccak_f(a: list[list[int]]) -> None:
    for rc in _RC:
        # theta
        c = [a[x][0] ^ a[x][1] ^ a[x][2] ^ a[x][3] ^ a[x][4] for x in range(5)]
        d = [c[(x - 1) % 5] ^ _rotl(c[(x + 1) % 5], 1) for x in range(5)]
        for x in range(5):
            for y in range(5):
                a[x][y] ^= d[x]
        # rho + pi
        b = [[0] * 5 for _ in range(5)]
        for x in range(5):
            for y in range(5):
                b[y][(2 * x + 3 * y) % 5] = _rotl(a[x][y], _ROT[x][y])
        # chi
        for x in range(5):
            for y in range(5):
                a[x][y] = b[x][y] ^ ((~b[(x + 1) % 5][y]) & b[(x + 2) % 5][y])
        # iota
        a[0][0] ^= rc


def _sponge256(data: bytes, pad: int) -> bytes:
    if not isinstance(data, (bytes, bytearray)):
        raise TypeError("expected bytes")
    msg = bytearray(data)
    msg.append(pad)
    while len(msg) % _RATE:
        msg.append(0)
    msg[-1] |= 0x80
    a = [[0] * 5 for _ in range(5)]
    for off in range(0, len(msg), _RATE):
        block = msg[off:off + _RATE]
        for i in range(_RATE // 8):
            a[i % 5][i // 5] ^= int.from_bytes(block[8 * i:8 * i + 8], "little")
        _keccak_f(a)
    return b"".join(a[i % 5][i // 5].to_bytes(8, "little") for i in range(4))


def keccak256(data: bytes) -> bytes:
    """Ethereum Keccak-256 (original Keccak padding 0x01, not SHA3's 0x06)."""
    return _sponge256(data, 0x01)


def _sha3_256(data: bytes) -> bytes:
    """NIST SHA3-256 via the same permutation; only used to cross-check against hashlib in tests."""
    return _sponge256(data, 0x06)


def is_hex_address(value: object) -> bool:
    return isinstance(value, str) and bool(ADDRESS_RE.match(value))


def to_checksum_address(addr: str) -> str:
    if not is_hex_address(addr):
        raise ValueError(f"not an address: {addr!r}")
    lower = addr[2:].lower()
    h = keccak256(lower.encode("ascii")).hex()
    return "0x" + "".join(ch.upper() if int(h[i], 16) >= 8 else ch for i, ch in enumerate(lower))


def has_mixed_case(addr: str) -> bool:
    body = addr[2:]
    return body != body.lower() and body != body.upper()


def is_checksum_address(addr: str) -> bool:
    return is_hex_address(addr) and to_checksum_address(addr) == addr
