# Deployment records

One JSON file per network. Today only **Base Sepolia (testnet, chainId 84532)** is allowed;
the tools refuse Base mainnet (8453) and every other chain.

| File | What it is |
|---|---|
| `base-sepolia.json` | Written by the `deploy-journey-demo` workflow after a successful deploy. Not committed by hand. |
| `manifest.schema.json` | Shape of a record (for editors). `tools/release/manifest.py` is the real check. |

Nothing in this folder is ever a private key, seed phrase or other secret. Never type addresses
in by hand: they come from Foundry's broadcast log via `tools/release/build_manifest.py`.

## Shape

```json
{
  "network": "base-sepolia",
  "chainId": 84532,
  "JourneyPass": "0x<contract address, EIP-55 checksummed>",
  "demoAthleteId": 1,
  "verifier": "0x<verifier wallet>",
  "deployer": "0x<throwaway deployer / admin wallet>",
  "script": "DeployJourneyDemo.s.sol",
  "commit": "<git commit sha the contracts were built from>",
  "timestamp": "<UTC time, e.g. 2026-12-15T12:00:00Z>",
  "transactions": [
    {"hash": "0x<tx hash>", "type": "CREATE", "contractName": "JourneyPass", "contractAddress": "0x..."},
    {"hash": "0x<tx hash>", "type": "CALL", "contractName": "JourneyPass", "function": "createDemoAthlete(string,string,string)"}
  ]
}
```

- Required: `network`, `chainId`, `JourneyPass`, `demoAthleteId`, `verifier`. The website reads `JourneyPass` and `demoAthleteId`.
- Any key starting with a capital letter is a contract name and must be a valid, non-zero address.
- `verifier` must differ from `deployer` and from every contract address.

## Checking a record

```
python3 tools/release/manifest.py deployments/base-sepolia.json                                 # offline
python3 tools/release/manifest.py deployments/base-sepolia.json --rpc https://sepolia.base.org  # on-chain
```

The online check confirms the RPC is Base Sepolia, that every contract address has code, and that
every listed transaction succeeded. The `release-check` workflow runs the offline check on every
`deployments/*.json` (except `*.schema.json`) whenever this folder changes, so every record here
must be a Base Sepolia Journey Pass record.
