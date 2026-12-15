"""Online (--rpc) checks against a local mock JSON-RPC server."""

import pytest

import manifest as mf
import rpc_client
from release_testdata import JOURNEY_PASS, OTHER, tx_hash


def online(data, url, **kw):
    res = mf.validate(data)
    assert res.ok, res.errors
    mf.check_online(res, url, sleep=lambda s: None, **kw)
    return res


def test_online_all_good(good_manifest, rpc):
    res = online(good_manifest, rpc.url)
    assert res.ok, res.errors
    methods = [m for m, _ in rpc.calls]
    assert methods[0] == "eth_chainId"
    assert methods.count("eth_getCode") == 1
    assert methods.count("eth_getTransactionReceipt") == 5


def test_online_cli_ok(good_manifest, write_json, rpc, capsys):
    assert mf.main([write_json(good_manifest), "--rpc", rpc.url, "--retries", "0"]) == 0
    assert "online" in capsys.readouterr().out


@pytest.mark.parametrize("cid,needle", [("0x2105", "Base mainnet"), ("0x1", "Ethereum mainnet"),
                                        ("0xaa36a7", "expected 0x14a34"), ("0x7a69", "expected 0x14a34")])
def test_online_wrong_chain_refused_before_other_calls(good_manifest, rpc, cid, needle):
    rpc.chain_id = cid
    res = online(good_manifest, rpc.url)
    assert not res.ok and any(needle in e for e in res.errors), res.errors
    assert [m for m, _ in rpc.calls] == ["eth_chainId"]


def test_online_bad_chain_id_value(good_manifest, rpc):
    rpc.chain_id = "banana"
    res = online(good_manifest, rpc.url)
    assert any("bad value" in e for e in res.errors)


def test_online_no_code_refused(good_manifest, rpc):
    rpc.code = {}
    res = online(good_manifest, rpc.url)
    assert any("no contract code" in e for e in res.errors), res.errors


def test_online_extra_contract_without_code(good_manifest, rpc):
    good_manifest["TalentRegistry"] = OTHER
    res = online(good_manifest, rpc.url)
    assert [e for e in res.errors if "TalentRegistry" in e]
    assert not [e for e in res.errors if "JourneyPass" in e]


def test_online_code_retry_then_success(good_manifest, rpc):
    rpc.code = {}
    sleeps = []

    def sleep(s):
        sleeps.append(s)
        rpc.code = {JOURNEY_PASS.lower(): "0x60"}

    res = mf.validate(good_manifest)
    mf.check_online(res, rpc.url, retries=3, delay=0.5, sleep=sleep)
    assert res.ok, res.errors
    assert sleeps == [0.5]


def test_online_retries_exhausted(good_manifest, rpc):
    rpc.code = {}
    n = []
    res = mf.validate(good_manifest)
    mf.check_online(res, rpc.url, retries=2, delay=0, sleep=lambda s: n.append(s))
    assert not res.ok
    assert len(n) >= 2


def test_online_reverted_tx_refused(good_manifest, rpc):
    rpc.receipts[tx_hash(3)]["status"] = "0x0"
    res = online(good_manifest, rpc.url)
    assert any("failed on-chain" in e and tx_hash(3) in e for e in res.errors), res.errors


def test_online_missing_receipt_refused(good_manifest, rpc):
    del rpc.receipts[tx_hash(4)]
    res = online(good_manifest, rpc.url)
    assert any("not found" in e for e in res.errors), res.errors


def test_online_create_receipt_address_mismatch(good_manifest, rpc):
    rpc.receipts[tx_hash(1)]["contractAddress"] = OTHER
    res = online(good_manifest, rpc.url)
    assert any("created" in e for e in res.errors), res.errors


def test_online_rpc_error_on_getcode(good_manifest, rpc):
    rpc.error_methods["eth_getCode"] = "boom"
    res = online(good_manifest, rpc.url)
    assert any("boom" in e for e in res.errors)


def test_online_rpc_error_on_chainid(good_manifest, rpc):
    rpc.error_methods["eth_chainId"] = "nope"
    res = online(good_manifest, rpc.url)
    assert any("nope" in e for e in res.errors)


def test_online_http_error(good_manifest, rpc):
    rpc.http_status = 503
    res = online(good_manifest, rpc.url)
    assert any("HTTP 503" in e for e in res.errors)


def test_online_non_json_reply(good_manifest, rpc):
    rpc.raw_reply = b"<html>"
    res = online(good_manifest, rpc.url)
    assert any("not return JSON" in e for e in res.errors)


def test_online_reply_without_result(good_manifest, rpc):
    rpc.raw_reply = b'{"jsonrpc":"2.0","id":1}'
    res = online(good_manifest, rpc.url)
    assert any("no result" in e for e in res.errors)


def test_online_unreachable(good_manifest):
    res = online(good_manifest, "http://127.0.0.1:1")
    assert any("cannot reach" in e for e in res.errors)


@pytest.mark.parametrize("url", ["file:///etc/passwd", "ftp://x", "sepolia.base.org", "", "http://"])
def test_bad_rpc_url_refused(url):
    with pytest.raises(rpc_client.RpcError):
        rpc_client.call(url, "eth_chainId")


def test_cli_offline_failure_skips_online(good_manifest, write_json, rpc):
    good_manifest["chainId"] = 8453
    assert mf.main([write_json(good_manifest), "--rpc", rpc.url]) == 1
    assert rpc.calls == []


def test_cli_online_failure_exit_1(good_manifest, write_json, rpc, capsys):
    rpc.chain_id = "0x2105"
    assert mf.main([write_json(good_manifest), "--rpc", rpc.url, "--retries", "0"]) == 1
    assert "Base mainnet" in capsys.readouterr().err
