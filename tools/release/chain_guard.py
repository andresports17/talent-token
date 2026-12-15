#!/usr/bin/env python3
"""Pre-deploy guard: refuse to continue unless the RPC is Base Sepolia (84532).

    python3 tools/release/chain_guard.py --rpc https://sepolia.base.org \
        --verifier 0x... [--deployer 0x...] [--min-balance-wei 1]

Also checks (when given) that the verifier is a real, non-zero address that differs
from the deployer, and that the deployer wallet holds some test ETH for gas.
Takes addresses only -- never a private key.

Exit code 0 = safe to deploy, 1 = refused.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import manifest as mf  # noqa: E402
import rpc_client  # noqa: E402


def guard(rpc: str, verifier: str | None = None, deployer: str | None = None, min_balance_wei: int = 0) -> list[str]:
    errs: list[str] = []
    res = mf.Result()
    if verifier is not None:
        mf._check_address(res, "JOURNEY_VERIFIER", verifier, False)
    if deployer is not None:
        mf._check_address(res, "deployer", deployer, False)
    errs.extend(res.errors)
    if verifier and deployer and verifier.lower() == deployer.lower():
        errs.append("JOURNEY_VERIFIER is the deployer wallet. REFUSED: use a separate verifier wallet")

    try:
        cid = rpc_client.chain_id(rpc)
    except rpc_client.RpcError as e:
        return errs + [str(e)]
    if cid != mf.BASE_SEPOLIA_CHAIN_ID:
        name = mf.MAINNET_CHAIN_IDS.get(cid)
        if name:
            errs.append(f"RPC is {name} (chainId {cid}). REFUSED: mainnet is blocked")
        else:
            errs.append(f"RPC chainId is {cid}, not Base Sepolia ({mf.BASE_SEPOLIA_CHAIN_ID}). REFUSED")
        return errs

    if deployer and min_balance_wei > 0 and not res.errors:
        try:
            bal = int(rpc_client.call(rpc, "eth_getBalance", [deployer, "latest"]), 16)
        except (rpc_client.RpcError, TypeError, ValueError) as e:
            errs.append(f"cannot read deployer balance: {e}")
        else:
            if bal < min_balance_wei:
                errs.append(f"deployer {deployer} has {bal} wei of Base Sepolia ETH; needs test ETH from a faucet")
    return errs


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--rpc", required=True)
    ap.add_argument("--verifier")
    ap.add_argument("--deployer")
    ap.add_argument("--min-balance-wei", type=int, default=0)
    args = ap.parse_args(argv)
    errs = guard(args.rpc, args.verifier, args.deployer, args.min_balance_wei)
    if errs:
        for e in errs:
            print(f"REFUSED: {e}", file=sys.stderr)
        return 1
    print("OK: RPC is Base Sepolia (84532); safe to deploy the testnet demo")
    return 0


if __name__ == "__main__":
    sys.exit(main())
