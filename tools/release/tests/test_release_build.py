"""build_manifest.py: Foundry broadcast -> manifest."""

import json

import pytest

import build_manifest as bm
import manifest as mf
from release_testdata import DEPLOYER, FIXTURES, JOURNEY_PASS, OTHER, VERIFIER, tx_hash

COMMIT = "0123456789abcdef0123456789abcdef01234567"


def build(b, **kw):
    kw.setdefault("verifier", VERIFIER)
    kw.setdefault("commit", COMMIT)
    kw.setdefault("timestamp", "2026-12-15T12:00:00Z")
    return bm.build(b, **kw)


def refused(b, needle, **kw):
    with pytest.raises(bm.BuildError) as e:
        build(b, **kw)
    assert needle.lower() in str(e.value).lower(), str(e.value)


def test_build_from_fixture(broadcast):
    m = build(broadcast, script="DeployJourneyDemo.s.sol")
    assert m["network"] == "base-sepolia" and m["chainId"] == 84532
    assert m["JourneyPass"] == JOURNEY_PASS  # checksummed from lowercase input
    assert m["verifier"] == VERIFIER and m["deployer"] == DEPLOYER
    assert m["demoAthleteId"] == 1 and m["commit"] == COMMIT
    assert m["script"] == "DeployJourneyDemo.s.sol"
    assert [t["hash"] for t in m["transactions"]] == [tx_hash(n) for n in range(1, 6)]
    assert m["transactions"][0] == {"hash": tx_hash(1), "type": "CREATE", "contractName": "JourneyPass",
                                    "contractAddress": JOURNEY_PASS}
    assert m["transactions"][1]["function"].startswith("createDemoAthlete")
    assert mf.validate(m, strict_checksum=True).ok


def test_built_manifest_matches_good_fixture(broadcast):
    m = build(broadcast, script="DeployJourneyDemo.s.sol")
    assert m == json.loads((FIXTURES / "manifest_good.json").read_text())


def test_lowercase_verifier_is_checksummed(broadcast):
    assert build(broadcast, verifier=VERIFIER.lower())["verifier"] == VERIFIER


def test_default_timestamp_is_utc_iso(broadcast):
    m = bm.build(broadcast, verifier=VERIFIER)
    assert m["timestamp"].endswith("Z") and "commit" not in m


def test_multiple_creates_and_name_collisions(broadcast):
    extra = json.loads(json.dumps(broadcast["transactions"][0]))
    extra["hash"] = tx_hash(9)
    extra["contractName"] = "TalentRegistry"
    extra["contractAddress"] = OTHER
    dup = json.loads(json.dumps(broadcast["transactions"][0]))
    dup["hash"] = tx_hash(10)
    dup["contractAddress"] = "0x52908400098527886E0F7030069857D2E4169EE7"
    dup["transactionType"] = "CREATE2"
    broadcast["transactions"] += [extra, dup]
    broadcast["receipts"] += [{"status": "0x1", "transactionHash": tx_hash(9)},
                              {"status": "0x1", "transactionHash": tx_hash(10)}]
    m = build(broadcast)
    assert m["TalentRegistry"] == OTHER
    assert m["JourneyPass_2"] == "0x52908400098527886E0F7030069857D2E4169EE7"
    assert m["transactions"][-1]["type"] == "CREATE2"


def test_additional_contracts_collected(broadcast):
    broadcast["transactions"][0]["additionalContracts"] = [
        {"transactionType": "CREATE", "contractName": "Helper", "address": OTHER},
        {"transactionType": "CREATE", "address": "0x52908400098527886E0F7030069857D2E4169EE7"},  # unnamed: skipped
    ]
    m = build(broadcast)
    assert m["Helper"] == OTHER
    assert "0x52908400098527886E0F7030069857D2E4169EE7" not in json.dumps(m)


@pytest.mark.parametrize("chain,needle", [(8453, "Base mainnet"), (1, "Ethereum mainnet"),
                                          (11155111, "not Base Sepolia"), (None, "not Base Sepolia"),
                                          ("0x2105", "Base mainnet"), ("junk", "not Base Sepolia")])
def test_wrong_chain_refused(broadcast, chain, needle):
    broadcast["chain"] = chain
    refused(broadcast, needle)


def test_chain_as_hex_string_ok(broadcast):
    broadcast["chain"] = "0x14a34"
    assert build(broadcast)["chainId"] == 84532


def test_tx_signed_for_other_chain_refused(broadcast):
    broadcast["transactions"][2]["transaction"]["chainId"] = "0x2105"
    refused(broadcast, "signed for chain 8453")


def test_tx_unreadable_chain_refused(broadcast):
    broadcast["transactions"][2]["transaction"]["chainId"] = "zz"
    refused(broadcast, "unreadable chainId")


def test_not_an_object():
    refused([], "JSON object")


@pytest.mark.parametrize("txs", [None, [], "x"])
def test_no_transactions_refused(broadcast, txs):
    broadcast["transactions"] = txs
    refused(broadcast, "no transactions")


def test_tx_not_object(broadcast):
    broadcast["transactions"].append("oops")
    refused(broadcast, "not an object")


@pytest.mark.parametrize("h", [None, "", "0x12"])
def test_unsent_tx_refused(broadcast, h):
    broadcast["transactions"][1]["hash"] = h
    refused(broadcast, "never sent")


def test_no_receipts_refused(broadcast):
    del broadcast["receipts"]
    refused(broadcast, "no receipts")


def test_missing_receipt_refused(broadcast):
    broadcast["receipts"] = broadcast["receipts"][:-1]
    refused(broadcast, "has no receipt")


@pytest.mark.parametrize("status", ["0x0", 0, None, "failed"])
def test_failed_receipt_refused(broadcast, status):
    broadcast["receipts"][0]["status"] = status
    refused(broadcast, "failed on-chain")


def test_create_without_name_refused(broadcast):
    broadcast["transactions"][0]["contractName"] = None
    refused(broadcast, "no contractName")


@pytest.mark.parametrize("addr", [None, "0x12", ""])
def test_create_without_address_refused(broadcast, addr):
    broadcast["transactions"][0]["contractAddress"] = addr
    refused(broadcast, "contractAddress")


def test_create_zero_address_refused(broadcast):
    broadcast["transactions"][0]["contractAddress"] = "0x" + "0" * 40
    refused(broadcast, "zero address")


def test_multiple_senders_refused(broadcast):
    broadcast["transactions"][3]["transaction"]["from"] = OTHER
    refused(broadcast, "more than one wallet")


def test_no_creates_refused(broadcast):
    broadcast["transactions"] = broadcast["transactions"][1:]
    refused(broadcast, "no contracts")


def test_no_journey_pass_refused(broadcast):
    broadcast["transactions"][0]["contractName"] = "Something"
    refused(broadcast, "JourneyPass")


@pytest.mark.parametrize("v,needle", [(DEPLOYER, "different wallets"), (DEPLOYER.lower(), "different wallets"),
                                      ("", "not an address"), ("0x" + "0" * 40, "zero address"),
                                      ("0x123", "not an address"), (JOURNEY_PASS, "separate wallet")])
def test_bad_verifier_refused(broadcast, v, needle):
    refused(broadcast, needle, verifier=v)


def test_bad_commit_refused(broadcast):
    refused(broadcast, "commit", commit="not-a-sha")


def test_bad_demo_id_refused(broadcast):
    refused(broadcast, "demoAthleteId", demo_athlete_id=0)


# ---- CLI

def test_cli_writes_file(tmp_path, capsys):
    out = tmp_path / "deployments" / "base-sepolia.json"
    bpath = tmp_path / "broadcast" / "DeployJourneyDemo.s.sol" / "84532" / "run-latest.json"
    bpath.parent.mkdir(parents=True)
    bpath.write_text((FIXTURES / "broadcast_journey.json").read_text())
    rc = bm.main([str(bpath), "--verifier", VERIFIER, "--commit", COMMIT, "--out", str(out)])
    assert rc == 0
    m = json.loads(out.read_text())
    assert m["script"] == "DeployJourneyDemo.s.sol" and m["JourneyPass"] == JOURNEY_PASS
    assert mf.main([str(out)]) == 0
    assert "JourneyPass=" in capsys.readouterr().out


def test_cli_stdout(capsys):
    assert bm.main([str(FIXTURES / "broadcast_journey.json"), "--verifier", VERIFIER]) == 0
    assert json.loads(capsys.readouterr().out)["chainId"] == 84532


def test_cli_refusal_writes_nothing(tmp_path, broadcast, capsys):
    broadcast["chain"] = 8453
    b = tmp_path / "b.json"
    b.write_text(json.dumps(broadcast))
    out = tmp_path / "out.json"
    assert bm.main([str(b), "--verifier", VERIFIER, "--out", str(out)]) == 1
    assert not out.exists()
    assert "REFUSED" in capsys.readouterr().err


def test_cli_missing_and_bad_files(tmp_path):
    assert bm.main([str(tmp_path / "none.json"), "--verifier", VERIFIER]) == 2
    bad = tmp_path / "bad.json"
    bad.write_text("{")
    assert bm.main([str(bad), "--verifier", VERIFIER]) == 2


def test_cli_requires_verifier():
    with pytest.raises(SystemExit) as e:
        bm.main([str(FIXTURES / "broadcast_journey.json")])
    assert e.value.code == 2


def test_script_from_path():
    assert bm._script_from_path("broadcast/Deploy.s.sol/84532/run-latest.json") == "Deploy.s.sol"
    assert bm._script_from_path("x/run.json") is None
