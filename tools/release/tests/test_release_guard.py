"""chain_guard.py: pre-deploy refusal unless the RPC is Base Sepolia."""

import pytest

import chain_guard as cg
from release_testdata import DEPLOYER, VERIFIER


def test_guard_ok(rpc, capsys):
    assert cg.main(["--rpc", rpc.url, "--verifier", VERIFIER, "--deployer", DEPLOYER, "--min-balance-wei", "1"]) == 0
    assert "Base Sepolia" in capsys.readouterr().out


def test_guard_rpc_only_ok(rpc):
    assert cg.guard(rpc.url) == []


@pytest.mark.parametrize("cid,needle", [("0x2105", "Base mainnet"), ("0x1", "mainnet"), ("0xaa36a7", "not Base Sepolia")])
def test_guard_wrong_chain(rpc, cid, needle, capsys):
    rpc.chain_id = cid
    assert cg.main(["--rpc", rpc.url]) == 1
    assert needle in capsys.readouterr().err


def test_guard_unreachable():
    errs = cg.guard("http://127.0.0.1:1")
    assert errs and "cannot reach" in errs[0]


def test_guard_bad_url():
    assert cg.guard("not-a-url")


@pytest.mark.parametrize("v,needle", [("", "not an address"), ("0x" + "0" * 40, "zero address"),
                                      ("0xabc", "not an address")])
def test_guard_bad_verifier(rpc, v, needle):
    errs = cg.guard(rpc.url, verifier=v)
    assert any(needle in e for e in errs), errs


def test_guard_verifier_equals_deployer(rpc):
    errs = cg.guard(rpc.url, verifier=DEPLOYER.lower(), deployer=DEPLOYER)
    assert any("separate verifier" in e for e in errs)


def test_guard_empty_balance(rpc):
    rpc.balances = {}
    errs = cg.guard(rpc.url, verifier=VERIFIER, deployer=DEPLOYER, min_balance_wei=1)
    assert any("faucet" in e for e in errs), errs


def test_guard_balance_rpc_error(rpc):
    rpc.error_methods["eth_getBalance"] = "down"
    errs = cg.guard(rpc.url, verifier=VERIFIER, deployer=DEPLOYER, min_balance_wei=1)
    assert any("balance" in e for e in errs)


def test_guard_balance_not_checked_by_default(rpc):
    rpc.balances = {}
    assert cg.guard(rpc.url, verifier=VERIFIER, deployer=DEPLOYER) == []
