"""Sanity checks that the workflows and the deployments folder use the release tools correctly."""

import json
import re

import pytest

import manifest as mf
from release_testdata import REPO_ROOT

WF = REPO_ROOT / ".github" / "workflows"


def read(name):
    p = WF / name
    if not p.exists():
        pytest.skip(f"{name} not present")
    return p.read_text()


def test_deploy_workflow_uses_tools_not_jq_printf():
    y = read("deploy-journey-demo.yml")
    assert "workflow_dispatch" in y
    assert "tools/release/chain_guard.py" in y
    assert "tools/release/build_manifest.py" in y
    assert "tools/release/manifest.py deployments/base-sepolia.json" in y
    assert '--rpc "$BASE_SEPOLIA_RPC_URL"' in y and "https://sepolia.base.org" in y
    assert "printf" not in y and "jq " not in y
    assert "84532" in y
    # Guard runs before the deploy; validation runs after building the record.
    assert y.index("chain_guard.py") < y.index("forge script") < y.index("build_manifest.py") < y.rindex("--rpc \"$BASE")
    assert "git push || true" not in y


def test_deploy_workflow_never_echoes_key():
    y = read("deploy-journey-demo.yml")
    assert not re.search(r"(echo|printf|cat)[^;|&\n]*\$\{?(DEMO_DEPLOYER_KEY|\{\{ *secrets)", y)
    assert "set -x" not in y


def test_pages_copies_manifest_and_publishes_web():
    y = read("pages.yml")
    assert "path: web" in y
    assert "cp deployments/base-sepolia.json web/deployment.json" in y
    assert "workflow_dispatch" in y and "deploy-journey-demo" in y


def test_release_check_workflow():
    y = read("release-check.yml")
    assert "deployments/**" in y and "tools/release/**" in y
    assert "pytest tools/release" in y
    assert "tools/release/manifest.py" in y


def test_schema_matches_validator():
    schema = json.loads((REPO_ROOT / "deployments" / "manifest.schema.json").read_text())
    assert tuple(schema["required"]) == mf.REQUIRED
    assert schema["properties"]["chainId"]["const"] == mf.BASE_SEPOLIA_CHAIN_ID
    assert schema["properties"]["network"]["const"] == mf.NETWORK


def test_committed_deployment_records_are_valid():
    for p in sorted((REPO_ROOT / "deployments").glob("*.json")):
        if p.name.endswith(".schema.json"):
            continue
        res = mf.validate(json.loads(p.read_text()))
        assert res.ok, (p.name, res.errors)
