#!/usr/bin/env python3
"""Validate a Talent Token deployment manifest (deployments/base-sepolia.json).

Base Sepolia (chainId 84532) ONLY. Anything else -- and Base mainnet (8453) in
particular -- is refused.

    python3 tools/release/manifest.py deployments/base-sepolia.json
    python3 tools/release/manifest.py deployments/base-sepolia.json --rpc https://sepolia.base.org

Offline checks: network/chainId, required fields, address format (0x + 40 hex, not the
zero address, EIP-55 checksum when mixed case), verifier != deployer, tx hash format,
no secret-looking fields.
Online checks (--rpc): the RPC is Base Sepolia, every contract address has code, and
every listed transaction has a successful receipt (and created the listed contract).

Exit code 0 = OK, 1 = manifest refused, 2 = usage / unreadable file.
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import re
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import rpc_client  # noqa: E402
from evm import (  # noqa: E402
    TX_HASH_RE, ZERO_ADDRESS, has_mixed_case, is_checksum_address, is_hex_address,
)

BASE_SEPOLIA_CHAIN_ID = 84532
BASE_SEPOLIA_CHAIN_HEX = "0x14a34"
NETWORK = "base-sepolia"

# Known production chains we must never publish a manifest for.
MAINNET_CHAIN_IDS = {
    8453: "Base mainnet",
    1: "Ethereum mainnet",
    10: "Optimism mainnet",
    137: "Polygon mainnet",
    42161: "Arbitrum One",
}
MAINNET_NETWORK_NAMES = {"base", "base-mainnet", "base_mainnet", "mainnet", "ethereum", "eth", "homestead"}

REQUIRED = ("network", "chainId", "JourneyPass", "demoAthleteId", "verifier")
METADATA_KEYS = {
    "$schema", "network", "chainId", "demoAthleteId", "verifier", "deployer",
    "transactions", "commit", "timestamp", "script", "notes",
}
CONTRACT_KEY_RE = re.compile(r"^[A-Z][A-Za-z0-9_]*$")
COMMIT_RE = re.compile(r"^[0-9a-f]{7,40}$")
SECRET_KEY_RE = re.compile(r"(private|secret|mnemonic|seed|passphrase|password|^key$|apikey|api_key)", re.I)


@dataclass
class Result:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    contracts: dict[str, str] = field(default_factory=dict)
    transactions: list[dict] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


def _check_address(res: Result, label: str, value, strict_checksum: bool) -> bool:
    if not isinstance(value, str):
        res.errors.append(f"{label}: must be an address string, got {type(value).__name__}")
        return False
    if not is_hex_address(value):
        res.errors.append(f"{label}: {value!r} is not an address (need 0x followed by 40 hex characters)")
        return False
    if value.lower() == ZERO_ADDRESS:
        res.errors.append(f"{label}: is the zero address 0x000...000 -- the deployment did not record a real address")
        return False
    if has_mixed_case(value):
        if not is_checksum_address(value):
            res.errors.append(f"{label}: {value} has a bad EIP-55 checksum (likely a typo)")
            return False
    elif strict_checksum:
        res.errors.append(f"{label}: {value} is not EIP-55 checksummed (--strict-checksum)")
        return False
    return True


def _mainnet_chain_msg(cid: int) -> str:
    return (f"chainId {cid} is {MAINNET_CHAIN_IDS[cid]}. REFUSED: mainnet is blocked "
            f"(needs the owner's written go-ahead, an outside audit and a Safe multisig).")


def validate(data, strict_checksum: bool = False) -> Result:
    res = Result()
    if not isinstance(data, dict):
        res.errors.append("manifest must be a JSON object")
        return res

    for k in REQUIRED:
        if k not in data:
            res.errors.append(f"missing required field {k!r}")

    for k in data:
        if isinstance(k, str) and SECRET_KEY_RE.search(k):
            res.errors.append(f"field {k!r} looks like a secret. REFUSED: never put keys or seeds in a manifest")

    # network
    if "network" in data:
        net = data["network"]
        if not isinstance(net, str):
            res.errors.append("network: must be a string")
        elif net.strip().lower() in MAINNET_NETWORK_NAMES:
            res.errors.append(f"network {net!r} is mainnet. REFUSED: only base-sepolia is allowed")
        elif net != NETWORK:
            res.errors.append(f"network {net!r} is not allowed; must be {NETWORK!r}")

    # chainId
    if "chainId" in data:
        cid = data["chainId"]
        if isinstance(cid, bool) or not isinstance(cid, int):
            res.errors.append(f"chainId: must be the number {BASE_SEPOLIA_CHAIN_ID}, got {cid!r}")
        elif cid in MAINNET_CHAIN_IDS:
            res.errors.append(_mainnet_chain_msg(cid))
        elif cid != BASE_SEPOLIA_CHAIN_ID:
            res.errors.append(f"chainId {cid} is not Base Sepolia ({BASE_SEPOLIA_CHAIN_ID}). REFUSED")

    # contracts (capitalised keys)
    for k, v in data.items():
        if not isinstance(k, str):
            continue
        if CONTRACT_KEY_RE.match(k):
            if _check_address(res, k, v, strict_checksum):
                res.contracts[k] = v
        elif k not in METADATA_KEYS and not SECRET_KEY_RE.search(k):
            res.warnings.append(f"unknown field {k!r} ignored (contract names must start with a capital letter)")

    seen: dict[str, str] = {}
    for name, addr in res.contracts.items():
        low = addr.lower()
        if low in seen:
            res.errors.append(f"{name} and {seen[low]} have the same address {addr}")
        else:
            seen[low] = name

    # roles
    verifier = deployer = None
    if "verifier" in data and _check_address(res, "verifier", data["verifier"], strict_checksum):
        verifier = data["verifier"].lower()
    if "deployer" in data and _check_address(res, "deployer", data["deployer"], strict_checksum):
        deployer = data["deployer"].lower()
    if verifier and deployer and verifier == deployer:
        res.errors.append("verifier is the same wallet as the deployer/admin. REFUSED: they must be different wallets")
    if verifier and verifier in seen:
        res.errors.append(f"verifier is the address of the {seen[verifier]} contract; it must be a separate wallet")

    # demo athlete
    if "demoAthleteId" in data:
        aid = data["demoAthleteId"]
        if isinstance(aid, bool) or not isinstance(aid, int) or aid < 1:
            res.errors.append(f"demoAthleteId: must be a whole number >= 1, got {aid!r}")

    # transactions
    if "transactions" in data:
        txs = data["transactions"]
        if not isinstance(txs, list):
            res.errors.append("transactions: must be a list")
        else:
            hashes: set[str] = set()
            for i, tx in enumerate(txs):
                label = f"transactions[{i}]"
                entry = {"hash": tx} if isinstance(tx, str) else tx
                if not isinstance(entry, dict):
                    res.errors.append(f"{label}: must be a hash string or an object with 'hash'")
                    continue
                h = entry.get("hash")
                if not isinstance(h, str) or not TX_HASH_RE.match(h):
                    res.errors.append(f"{label}: hash {h!r} is not a transaction hash (0x + 64 hex)")
                    continue
                if h.lower() in hashes:
                    res.errors.append(f"{label}: duplicate transaction hash {h}")
                    continue
                hashes.add(h.lower())
                if "contractAddress" in entry and entry["contractAddress"] is not None:
                    if not _check_address(res, f"{label}.contractAddress", entry["contractAddress"], strict_checksum):
                        continue
                res.transactions.append(entry)

    # metadata
    if "commit" in data:
        c = data["commit"]
        if not isinstance(c, str) or not COMMIT_RE.match(c):
            res.errors.append(f"commit: {c!r} is not a git commit sha (lowercase hex)")
    if "timestamp" in data:
        ts = data["timestamp"]
        try:
            if not isinstance(ts, str):
                raise ValueError
            parsed = _dt.datetime.fromisoformat(ts.replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                raise ValueError
        except ValueError:
            res.errors.append(f"timestamp: {ts!r} is not an ISO-8601 UTC time like 2026-01-31T12:00:00Z")
    return res


def _retry(fn, retries: int, delay: float, sleep=time.sleep):
    """Call fn() until it returns a truthy 'done' flag; returns the last value."""
    value = fn()
    for _ in range(retries):
        if value[0]:
            break
        sleep(delay)
        value = fn()
    return value


def check_online(res: Result, url: str, retries: int = 0, delay: float = 3.0, sleep=time.sleep) -> list[str]:
    """Return a list of online errors (also appended to res.errors)."""
    errs: list[str] = []
    try:
        cid = rpc_client.chain_id(url)
    except rpc_client.RpcError as e:
        errs.append(str(e))
        res.errors.extend(errs)
        return errs
    if cid != BASE_SEPOLIA_CHAIN_ID:
        if cid in MAINNET_CHAIN_IDS:
            errs.append(f"RPC is on {MAINNET_CHAIN_IDS[cid]} (chainId {cid}). REFUSED: Base Sepolia only")
        else:
            errs.append(f"RPC chainId is {hex(cid)} ({cid}), expected {BASE_SEPOLIA_CHAIN_HEX} (Base Sepolia). REFUSED")
        res.errors.extend(errs)
        return errs

    for name, addr in res.contracts.items():
        def get_code(addr=addr):
            code = rpc_client.call(url, "eth_getCode", [addr, "latest"])
            return (isinstance(code, str) and code not in ("0x", "0x0", ""), code)
        try:
            ok, _ = _retry(get_code, retries, delay, sleep)
        except rpc_client.RpcError as e:
            errs.append(f"{name}: {e}")
            continue
        if not ok:
            errs.append(f"{name}: no contract code at {addr} on Base Sepolia (wrong address or not deployed)")

    for tx in res.transactions:
        h = tx["hash"]
        def get_receipt(h=h):
            r = rpc_client.call(url, "eth_getTransactionReceipt", [h])
            return (r is not None, r)
        try:
            _, receipt = _retry(get_receipt, retries, delay, sleep)
        except rpc_client.RpcError as e:
            errs.append(f"tx {h}: {e}")
            continue
        if not isinstance(receipt, dict):
            errs.append(f"tx {h}: not found on Base Sepolia")
            continue
        status = receipt.get("status")
        if status != "0x1":
            errs.append(f"tx {h}: failed on-chain (status {status})")
            continue
        want = tx.get("contractAddress")
        got = receipt.get("contractAddress")
        if want and tx.get("type", "CREATE") == "CREATE" and got and got.lower() != want.lower():
            errs.append(f"tx {h}: created {got}, but the manifest says {want}")

    res.errors.extend(errs)
    return errs


def load(path: str):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("manifest", nargs="+", help="manifest JSON file(s)")
    ap.add_argument("--rpc", help="Base Sepolia RPC URL for online checks (e.g. https://sepolia.base.org)")
    ap.add_argument("--strict-checksum", action="store_true", help="require EIP-55 checksummed addresses")
    ap.add_argument("--retries", type=int, default=5, help="online: retries for missing code/receipts (default 5)")
    ap.add_argument("--retry-delay", type=float, default=3.0, help="online: seconds between retries")
    args = ap.parse_args(argv)

    status = 0
    for path in args.manifest:
        try:
            data = load(path)
        except FileNotFoundError:
            print(f"FAIL {path}: file not found", file=sys.stderr)
            status = max(status, 2)
            continue
        except (OSError, ValueError) as e:
            print(f"FAIL {path}: not valid JSON ({e})", file=sys.stderr)
            status = max(status, 2)
            continue
        res = validate(data, strict_checksum=args.strict_checksum)
        if res.ok and args.rpc:
            check_online(res, args.rpc, retries=args.retries, delay=args.retry_delay)
        for w in res.warnings:
            print(f"warning {path}: {w}", file=sys.stderr)
        if res.ok:
            mode = "offline + online" if args.rpc else "offline"
            print(f"OK   {path}: {len(res.contracts)} contract(s), {len(res.transactions)} tx(s) checked ({mode})")
        else:
            for e in res.errors:
                print(f"FAIL {path}: {e}", file=sys.stderr)
            status = max(status, 1)
    return status


if __name__ == "__main__":
    sys.exit(main())
