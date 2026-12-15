"""Offline validation of deployment manifests: every refusal path."""

import json

import pytest

import manifest as mf
from release_testdata import DEPLOYER, JOURNEY_PASS, OTHER, VERIFIER, tx_hash


def errors(data, **kw):
    return mf.validate(data, **kw).errors


def assert_refused(data, needle, **kw):
    errs = errors(data, **kw)
    assert errs, "expected the manifest to be refused"
    assert any(needle.lower() in e.lower() for e in errs), errs


def test_good_manifest_passes(good_manifest):
    res = mf.validate(good_manifest)
    assert res.ok, res.errors
    assert res.contracts == {"JourneyPass": JOURNEY_PASS}
    assert len(res.transactions) == 5
    assert res.warnings == []


def test_minimal_manifest_passes(minimal_manifest):
    assert mf.validate(minimal_manifest).ok


def test_legacy_workflow_shape_passes():
    # Exactly the shape the old printf in deploy-journey-demo.yml produced.
    data = {"network": "base-sepolia", "chainId": 84532, "JourneyPass": JOURNEY_PASS.lower(),
            "demoAthleteId": 1, "verifier": VERIFIER.lower()}
    assert mf.validate(data).ok


def test_extra_contract_keys_allowed_and_checked(minimal_manifest):
    minimal_manifest["TalentRegistry"] = OTHER
    res = mf.validate(minimal_manifest)
    assert res.ok and res.contracts["TalentRegistry"] == OTHER
    minimal_manifest["NodeLicense"] = "0x1234"
    assert_refused(minimal_manifest, "NodeLicense")


def test_not_an_object():
    assert_refused([1, 2], "JSON object")
    assert_refused("x", "JSON object")


@pytest.mark.parametrize("key", mf.REQUIRED)
def test_missing_required_field(minimal_manifest, key):
    del minimal_manifest[key]
    assert_refused(minimal_manifest, f"missing required field '{key}'")


# ---- network / chain refusals

@pytest.mark.parametrize("cid", [8453, 1, 10, 137, 42161])
def test_mainnet_chain_ids_refused(minimal_manifest, cid):
    minimal_manifest["chainId"] = cid
    assert_refused(minimal_manifest, "mainnet" if cid in (8453, 1, 10, 137) else "REFUSED")


def test_base_mainnet_explicit_message(minimal_manifest):
    minimal_manifest["chainId"] = 8453
    assert_refused(minimal_manifest, "Base mainnet")


@pytest.mark.parametrize("cid", [11155111, 31337, 0, -1, 84531])
def test_other_chain_ids_refused(minimal_manifest, cid):
    minimal_manifest["chainId"] = cid
    assert_refused(minimal_manifest, "not Base Sepolia")


@pytest.mark.parametrize("cid", ["84532", "0x14a34", 84532.0, True, None, [84532]])
def test_chain_id_wrong_type_refused(minimal_manifest, cid):
    minimal_manifest["chainId"] = cid
    assert_refused(minimal_manifest, "chainId")


@pytest.mark.parametrize("net", ["base", "base-mainnet", "mainnet", "Ethereum", "BASE"])
def test_mainnet_network_names_refused(minimal_manifest, net):
    minimal_manifest["network"] = net
    assert_refused(minimal_manifest, "mainnet")


@pytest.mark.parametrize("net", ["sepolia", "base_sepolia", "Base-Sepolia", "base-goerli", ""])
def test_other_network_names_refused(minimal_manifest, net):
    minimal_manifest["network"] = net
    assert_refused(minimal_manifest, "must be 'base-sepolia'")


def test_network_wrong_type(minimal_manifest):
    minimal_manifest["network"] = 84532
    assert_refused(minimal_manifest, "network: must be a string")


# ---- addresses

@pytest.mark.parametrize("field", ["JourneyPass", "verifier", "deployer"])
@pytest.mark.parametrize("value,needle", [
    ("0x0000000000000000000000000000000000000000", "zero address"),
    ("", "not an address"),
    ("null", "not an address"),
    ("0x1234", "not an address"),
    ("dbF03B407c01E7cD3CBea99509d93f8DDDC8C6FB", "not an address"),
    ("0xdbF03B407c01E7cD3CBea99509d93f8DDDC8C6FBaa", "not an address"),
    ("0xZZF03B407c01E7cD3CBea99509d93f8DDDC8C6FB", "not an address"),
    ("0xdbF03B407c01E7cD3CBea99509d93f8DDDC8C6Fb", "checksum"),
    (None, "address string"),
    (123, "address string"),
])
def test_bad_addresses_refused(minimal_manifest, field, value, needle):
    minimal_manifest[field] = value
    assert_refused(minimal_manifest, needle)


def test_all_lowercase_or_uppercase_ok_unless_strict(minimal_manifest):
    minimal_manifest["JourneyPass"] = JOURNEY_PASS.lower()
    assert mf.validate(minimal_manifest).ok
    minimal_manifest["JourneyPass"] = "0x" + JOURNEY_PASS[2:].upper()
    assert mf.validate(minimal_manifest).ok
    assert_refused(minimal_manifest, "not EIP-55", strict_checksum=True)


def test_strict_checksum_accepts_checksummed(good_manifest):
    assert mf.validate(good_manifest, strict_checksum=True).ok


def test_verifier_equals_deployer_refused(minimal_manifest):
    minimal_manifest["deployer"] = minimal_manifest["verifier"].lower()
    assert_refused(minimal_manifest, "must be different wallets")


def test_verifier_without_deployer_ok(minimal_manifest):
    assert "deployer" not in minimal_manifest
    assert mf.validate(minimal_manifest).ok


def test_verifier_is_a_contract_refused(minimal_manifest):
    minimal_manifest["verifier"] = JOURNEY_PASS
    assert_refused(minimal_manifest, "separate wallet")


def test_two_contracts_same_address_refused(minimal_manifest):
    minimal_manifest["TalentRegistry"] = JOURNEY_PASS.lower()
    assert_refused(minimal_manifest, "same address")


# ---- other fields

@pytest.mark.parametrize("aid", [0, -1, "1", 1.5, True, None])
def test_bad_demo_athlete_id(minimal_manifest, aid):
    minimal_manifest["demoAthleteId"] = aid
    assert_refused(minimal_manifest, "demoAthleteId")


def test_transactions_must_be_list(minimal_manifest):
    minimal_manifest["transactions"] = {"hash": tx_hash(1)}
    assert_refused(minimal_manifest, "must be a list")


@pytest.mark.parametrize("tx", ["0x1234", tx_hash(1)[:-1], tx_hash(1) + "00", 5, None, {"hash": None}, {}])
def test_bad_transaction_entries(minimal_manifest, tx):
    minimal_manifest["transactions"] = [tx]
    assert errors(minimal_manifest)


def test_transactions_as_plain_hash_strings(minimal_manifest):
    minimal_manifest["transactions"] = [tx_hash(1), tx_hash(2)]
    res = mf.validate(minimal_manifest)
    assert res.ok and [t["hash"] for t in res.transactions] == [tx_hash(1), tx_hash(2)]


def test_duplicate_transaction_refused(minimal_manifest):
    minimal_manifest["transactions"] = [tx_hash(1), tx_hash(1).upper().replace("0X", "0x")]
    assert_refused(minimal_manifest, "duplicate")


def test_transaction_contract_address_checked(minimal_manifest):
    minimal_manifest["transactions"] = [{"hash": tx_hash(1), "contractAddress": "0x00"}]
    assert_refused(minimal_manifest, "contractAddress")


@pytest.mark.parametrize("commit", ["", "xyz", "ABCDEF1", "abc", 123, "g" * 40, "a" * 41])
def test_bad_commit(minimal_manifest, commit):
    minimal_manifest["commit"] = commit
    assert_refused(minimal_manifest, "commit")


@pytest.mark.parametrize("ts", ["yesterday", "2026-13-01T00:00:00Z", 1765000000, "2026-12-15T12:00:00"])
def test_bad_timestamp(minimal_manifest, ts):
    minimal_manifest["timestamp"] = ts
    assert_refused(minimal_manifest, "timestamp")


@pytest.mark.parametrize("key", ["privateKey", "DEMO_DEPLOYER_KEY_private", "mnemonic", "seedPhrase", "secret",
                                 "key", "PrivateKey"])
def test_secret_looking_fields_refused(minimal_manifest, key):
    minimal_manifest[key] = "0x" + "ab" * 32
    assert_refused(minimal_manifest, "looks like a secret")


def test_unknown_lowercase_field_warns_but_passes(minimal_manifest):
    minimal_manifest["foo"] = "bar"
    res = mf.validate(minimal_manifest)
    assert res.ok and any("foo" in w for w in res.warnings)


def test_multiple_errors_collected():
    errs = errors({"network": "base", "chainId": 8453, "JourneyPass": "0x0", "demoAthleteId": 0, "verifier": ""})
    assert len(errs) >= 5


# ---- CLI

def test_cli_ok(write_json, good_manifest, capsys):
    assert mf.main([write_json(good_manifest)]) == 0
    assert "OK" in capsys.readouterr().out


def test_cli_fixture_file_ok():
    from release_testdata import FIXTURES
    assert mf.main([str(FIXTURES / "manifest_good.json")]) == 0


def test_cli_refuses_mainnet(write_json, good_manifest, capsys):
    good_manifest["chainId"] = 8453
    assert mf.main([write_json(good_manifest)]) == 1
    err = capsys.readouterr().err
    assert "FAIL" in err and "mainnet" in err


def test_cli_missing_file(tmp_path, capsys):
    assert mf.main([str(tmp_path / "nope.json")]) == 2
    assert "not found" in capsys.readouterr().err


def test_cli_invalid_json(write_json, capsys):
    assert mf.main([write_json("{not json")]) == 2
    assert "not valid JSON" in capsys.readouterr().err


def test_cli_many_files_worst_status_wins(write_json, good_manifest):
    ok = write_json(good_manifest, "a.json")
    bad = dict(good_manifest, chainId=1)
    assert mf.main([ok, write_json(bad, "b.json")]) == 1


def test_cli_strict_flag(write_json, minimal_manifest):
    minimal_manifest["JourneyPass"] = JOURNEY_PASS.lower()
    p = write_json(minimal_manifest)
    assert mf.main([p]) == 0
    assert mf.main([p, "--strict-checksum"]) == 1


def test_cli_subprocess(good_manifest, write_json):
    import subprocess
    import sys
    from release_testdata import RELEASE_DIR
    p = write_json(good_manifest)
    r = subprocess.run([sys.executable, str(RELEASE_DIR / "manifest.py"), p], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    good_manifest["network"] = "base-mainnet"
    r = subprocess.run([sys.executable, str(RELEASE_DIR / "manifest.py"), write_json(good_manifest, "x.json")],
                       capture_output=True, text=True)
    assert r.returncode == 1 and "REFUSED" in r.stderr


def test_deployer_and_verifier_unchanged_roundtrip(good_manifest):
    assert good_manifest["deployer"] == DEPLOYER
    assert json.loads(json.dumps(good_manifest)) == good_manifest
