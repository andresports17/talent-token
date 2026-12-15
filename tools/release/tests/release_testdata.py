"""Test data shared by the tools/release tests (imported directly; conftest only holds fixtures)."""

import sys
from pathlib import Path

RELEASE_DIR = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).resolve().parent / "fixtures"
REPO_ROOT = RELEASE_DIR.parents[1]
sys.path.insert(0, str(RELEASE_DIR))

# EIP-55 test-vector addresses (from the EIP itself). Test data only; never deployed anywhere.
DEPLOYER = "0x5aAeb6053F3E94C9b9A09f33669435E7Ef1BeAed"
VERIFIER = "0xfB6916095ca1df60bB79Ce92cE3Ea74c37c5d359"
JOURNEY_PASS = "0xdbF03B407c01E7cD3CBea99509d93f8DDDC8C6FB"
OTHER = "0xD1220A0cf47c7B9Be7A2E6BA89F429762e7b9aDb"


def tx_hash(n: int) -> str:
    return "0x" + ("%02x" % n) * 32
