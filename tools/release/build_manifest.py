#!/usr/bin/env python3
"""Build deployments/base-sepolia.json from a Foundry broadcast file.

    python3 tools/release/build_manifest.py \
        broadcast/DeployJourneyDemo.s.sol/84532/run-latest.json \
        --verifier 0x... --commit "$GITHUB_SHA" --out deployments/base-sepolia.json

Collects every CREATE/CREATE2 contractName -> contractAddress, every transaction hash,
the deployer (the "from" wallet), the git commit and a UTC timestamp. Refuses to write
anything unless the broadcast is Base Sepolia (84532), every transaction was actually
sent and succeeded, and the result passes tools/release/manifest.py's offline checks.

Exit code 0 = written, 1 = refused, 2 = usage / unreadable file.
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import manifest as mf  # noqa: E402
from evm import TX_HASH_RE, is_hex_address, to_checksum_address  # noqa: E402

CREATE_TYPES = ("CREATE", "CREATE2")


class BuildError(Exception):
    pass


def _cs(addr):
    return to_checksum_address(addr) if is_hex_address(addr) else addr


def _chain_of(broadcast: dict):
    cid = broadcast.get("chain")
    if isinstance(cid, str):
        try:
            cid = int(cid, 0)
        except ValueError:
            pass
    return cid


def build(broadcast: dict, *, verifier: str, commit: str | None = None, demo_athlete_id: int = 1,
          script: str | None = None, timestamp: str | None = None) -> dict:
    if not isinstance(broadcast, dict):
        raise BuildError("broadcast file must be a JSON object")
    cid = _chain_of(broadcast)
    if cid in mf.MAINNET_CHAIN_IDS:
        raise BuildError(mf._mainnet_chain_msg(cid))
    if cid != mf.BASE_SEPOLIA_CHAIN_ID:
        raise BuildError(f"broadcast is for chain {cid!r}, not Base Sepolia ({mf.BASE_SEPOLIA_CHAIN_ID}). REFUSED")

    txs = broadcast.get("transactions")
    if not isinstance(txs, list) or not txs:
        raise BuildError("broadcast has no transactions -- nothing was deployed")

    receipts = broadcast.get("receipts")
    by_hash = {}
    if isinstance(receipts, list):
        for r in receipts:
            if isinstance(r, dict) and isinstance(r.get("transactionHash"), str):
                by_hash[r["transactionHash"].lower()] = r
    else:
        raise BuildError("broadcast has no receipts -- was the script run with --broadcast and did it finish?")

    contracts: dict[str, str] = {}
    out_txs: list[dict] = []
    senders: set[str] = set()
    deployer = None

    def add_contract(name, addr):
        if not name:
            return None
        if not is_hex_address(addr):
            raise BuildError(f"{name}: broadcast has no valid contractAddress ({addr!r})")
        key, n = name, 2
        while key in contracts:
            key, n = f"{name}_{n}", n + 1
        contracts[key] = to_checksum_address(addr)
        return key

    for i, tx in enumerate(txs):
        if not isinstance(tx, dict):
            raise BuildError(f"transactions[{i}] is not an object")
        h = tx.get("hash")
        if not isinstance(h, str) or not TX_HASH_RE.match(h):
            raise BuildError(f"transactions[{i}] has no hash -- it was never sent to the network")
        inner = tx.get("transaction") or {}
        tx_chain = inner.get("chainId")
        if tx_chain is not None:
            try:
                tx_chain_int = int(tx_chain, 0) if isinstance(tx_chain, str) else int(tx_chain)
            except (TypeError, ValueError):
                raise BuildError(f"transactions[{i}] has an unreadable chainId {tx_chain!r}") from None
            if tx_chain_int != mf.BASE_SEPOLIA_CHAIN_ID:
                raise BuildError(f"transactions[{i}] was signed for chain {tx_chain_int}, not Base Sepolia. REFUSED")
        frm = inner.get("from")
        if is_hex_address(frm):
            senders.add(frm.lower())
            deployer = deployer or frm

        receipt = by_hash.get(h.lower())
        if receipt is None:
            raise BuildError(f"transaction {h} has no receipt -- the deployment may be incomplete")
        status = receipt.get("status")
        if status not in ("0x1", 1, "1"):
            raise BuildError(f"transaction {h} failed on-chain (status {status!r})")

        ttype = tx.get("transactionType")
        entry = {"hash": h, "type": ttype}
        if ttype in CREATE_TYPES:
            key = add_contract(tx.get("contractName"), tx.get("contractAddress"))
            if key is None:
                raise BuildError(f"transactions[{i}] creates a contract with no contractName")
            entry["contractName"] = key
            entry["contractAddress"] = contracts[key]
        else:
            if tx.get("contractName"):
                entry["contractName"] = tx["contractName"]
            if tx.get("function"):
                entry["function"] = tx["function"]
        out_txs.append(entry)

        for extra in tx.get("additionalContracts") or []:
            if isinstance(extra, dict) and extra.get("contractName"):
                add_contract(extra["contractName"], extra.get("address") or extra.get("contractAddress"))

    if len(senders) > 1:
        raise BuildError("transactions were sent from more than one wallet; expected a single deployer")
    if not contracts:
        raise BuildError("no contracts were created in this broadcast")

    out: dict = {"network": mf.NETWORK, "chainId": mf.BASE_SEPOLIA_CHAIN_ID}
    out.update(contracts)
    out["demoAthleteId"] = demo_athlete_id
    out["verifier"] = _cs(verifier)
    if deployer:
        out["deployer"] = _cs(deployer)
    if script:
        out["script"] = script
    if commit:
        out["commit"] = commit.lower()
    out["timestamp"] = timestamp or _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0).strftime(
        "%Y-%m-%dT%H:%M:%SZ")
    out["transactions"] = out_txs

    res = mf.validate(out)
    if not res.ok:
        raise BuildError("built manifest failed validation:\n  - " + "\n  - ".join(res.errors))
    return out


def _script_from_path(path: str) -> str | None:
    # broadcast/<Script>.s.sol/<chain>/run-latest.json
    parts = Path(path).parts
    for i, p in enumerate(parts):
        if p == "broadcast" and i + 1 < len(parts):
            return parts[i + 1]
    return None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("broadcast", help="broadcast/<Script>/84532/run-latest.json")
    ap.add_argument("--verifier", required=True, help="verifier wallet address")
    ap.add_argument("--commit", help="git commit sha the deployment was built from")
    ap.add_argument("--demo-athlete-id", type=int, default=1)
    ap.add_argument("--timestamp", help="override timestamp (ISO-8601 UTC); default now")
    ap.add_argument("--out", help="output path (default: print to stdout)")
    args = ap.parse_args(argv)

    try:
        with open(args.broadcast, encoding="utf-8") as f:
            broadcast = json.load(f)
    except FileNotFoundError:
        print(f"FAIL: broadcast file not found: {args.broadcast}", file=sys.stderr)
        return 2
    except (OSError, ValueError) as e:
        print(f"FAIL: cannot read broadcast file {args.broadcast}: {e}", file=sys.stderr)
        return 2

    try:
        out = build(broadcast, verifier=args.verifier, commit=args.commit, demo_athlete_id=args.demo_athlete_id,
                    script=_script_from_path(args.broadcast), timestamp=args.timestamp)
    except BuildError as e:
        print(f"FAIL: {e}", file=sys.stderr)
        return 1

    text = json.dumps(out, indent=2) + "\n"
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(text, encoding="utf-8")
        print(f"wrote {args.out}: " + ", ".join(f"{k}={v}" for k, v in out.items() if mf.CONTRACT_KEY_RE.match(k)))
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
