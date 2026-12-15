import hashlib

import pytest

import evm


@pytest.mark.parametrize("data,expected", [
    (b"", "c5d2460186f7233c927e7db2dcc703c0e500b653ca82273b7bfad8045d85a470"),
    (b"abc", "4e03657aea45a94fc7d47ba826c8d667c0d1e6e33a64a036ec44f58fa12d6c45"),
    (b"The quick brown fox jumps over the lazy dog",
     "4d741b6f1eb29cb2a9b9911c82f56fa8d73b04959d3d9d222895df6c0b28aa15"),
])
def test_keccak256_vectors(data, expected):
    assert evm.keccak256(data).hex() == expected


def test_keccak_is_not_hashlib_sha3():
    assert evm.keccak256(b"") != hashlib.sha3_256(b"").digest()


@pytest.mark.parametrize("n", [0, 1, 135, 136, 137, 271, 272, 273, 1000])
def test_permutation_matches_hashlib_sha3_across_block_boundaries(n):
    data = (bytes(range(256)) * 4)[:n]
    assert evm._sha3_256(data) == hashlib.sha3_256(data).digest()


def test_keccak_rejects_str():
    with pytest.raises(TypeError):
        evm.keccak256("abc")


EIP55 = [
    "0x5aAeb6053F3E94C9b9A09f33669435E7Ef1BeAed",
    "0xfB6916095ca1df60bB79Ce92cE3Ea74c37c5d359",
    "0xdbF03B407c01E7cD3CBea99509d93f8DDDC8C6FB",
    "0xD1220A0cf47c7B9Be7A2E6BA89F429762e7b9aDb",
    "0x52908400098527886E0F7030069857D2E4169EE7",
    "0x8617E340B3D01FA5F11F306F4090FD50E238070D",
    "0xde709f2102306220921060314715629080e2fb77",
    "0x27b1fdb04752bbc536007a920d24acb045561c26",
]


@pytest.mark.parametrize("addr", EIP55)
def test_eip55_vectors(addr):
    assert evm.to_checksum_address(addr.lower()) == addr
    assert evm.is_checksum_address(addr)


def test_bad_checksum_detected():
    bad = "0x5aAeb6053F3E94C9b9A09f33669435E7Ef1BeAeD"
    assert evm.is_hex_address(bad)
    assert not evm.is_checksum_address(bad)


@pytest.mark.parametrize("v", ["", "0x", "0x123", "5aAeb6053F3E94C9b9A09f33669435E7Ef1BeAed",
                               "0x5aAeb6053F3E94C9b9A09f33669435E7Ef1BeAeg", None, 123,
                               "0x5aAeb6053F3E94C9b9A09f33669435E7Ef1BeAed00"])
def test_is_hex_address_rejects(v):
    assert not evm.is_hex_address(v)


def test_to_checksum_rejects_non_address():
    with pytest.raises(ValueError):
        evm.to_checksum_address("0x1234")
