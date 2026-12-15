# Testnet launch runbook: Journey Pass on Base Sepolia

This guide is for the owner. It takes about 30 minutes. You do not need to write any code.

**What you are doing:** putting the free Journey Pass demo on **Base Sepolia**, a practice
network that uses play money ("test ETH"). Nothing here costs real money, and nothing here
can touch mainnet. The tools are built to refuse mainnet.

> **Three rules**
> 1. Use **brand-new wallets** made only for this. Never use a wallet that holds real crypto.
> 2. Never paste a private key or recovery phrase into a chat, an email, a document or code.
>    The only place a private key goes is the GitHub **secret** box in Step 4.
> 3. If anything asks you to switch to "Base" (mainnet) or to spend real ETH, stop.

---

## Step 1: Make two new test wallets

You need two separate wallets:

| Wallet | What it does |
|---|---|
| **Deployer** (throwaway) | Puts the contract on the test network and becomes its admin. |
| **Verifier** | The only wallet allowed to mark milestones Verified or Rejected. |

They **must be different wallets**. The tools refuse to run if they are the same.

**In MetaMask** (browser extension or phone app):
1. Click the account name at the top, then **Add account or hardware wallet**, then **Add a new account**.
   Name it `Talent TEST deployer`.
2. Do it again and name the second one `Talent TEST verifier`.

**In Coinbase Wallet** (the self-custody app, not the Coinbase exchange app):
1. Tap the wallet name, then **Add & manage wallets**, then **Create new wallet**. Name it `Talent TEST deployer`.
2. Repeat for `Talent TEST verifier`.

Write down the **address** of each one: the text that starts with `0x`. Addresses are safe to share.

## Step 2: Add the Base Sepolia test network

Most wallets have it built in:
- MetaMask: open the network menu, turn on **Show test networks**, and choose **Base Sepolia**.
  If it isn't listed, add it with these values:
  network name `Base Sepolia`, RPC URL `https://sepolia.base.org`, chain ID `84532`,
  currency `ETH`, block explorer `https://sepolia.basescan.org`.
- Coinbase Wallet: Settings, then **Developer settings**, then turn on **Testnets**. Choose **Base Sepolia**.

Check the chain ID is **84532**. If you ever see **8453** (no final 2), that is real mainnet. Stop.

## Step 3: Get free test ETH

Get test ETH for the **deployer** (it pays the gas). The verifier needs a small amount too,
so it can click Verify on the website later.

Faucets (free; some ask you to sign in):
- Coinbase Developer Platform faucet: https://portal.cdp.coinbase.com/products/faucet (choose Base Sepolia)
- Alchemy Base Sepolia faucet: https://www.alchemy.com/faucets/base-sepolia
- Superchain faucet: https://console.optimism.io/faucet (choose Base Sepolia)

Paste the wallet **address** (starting `0x`) into the faucet. Never paste a private key into a faucet.
A small amount, around 0.01 to 0.05 test ETH, is plenty. Faucet limits change. If one is empty, try another.

To check that it arrived, open `https://sepolia.basescan.org/address/<your deployer address>`.
You should see a balance above 0.

## Step 4: Give GitHub the two settings

In the GitHub repository: **Settings**, then **Secrets and variables**, then **Actions**.

1. **Secrets** tab, then **New repository secret**:
   - Name: `DEMO_DEPLOYER_KEY`
   - Value: the **deployer** wallet's private key. In MetaMask: account menu, then **Account details**,
     then **Show private key**. Coinbase Wallet only lets you export a recovery phrase, not one wallet's
     key, so use MetaMask for the deployer if you can.
   - You type this yourself, straight into GitHub. GitHub hides it and never shows it again,
     even to you. Our tools never print it.
2. **Variables** tab, then **New repository variable**:
   - Name: `JOURNEY_VERIFIER`
   - Value: the **verifier** wallet's address (starts with `0x`). This is not a secret.

## Step 5: Run the deployment

1. Open the **Actions** tab. On the left, click **deploy-journey-demo**.
2. Click **Run workflow**. Choose the `main` branch and click the green **Run workflow** button.
3. Wait about 3 to 5 minutes. The run goes through these steps:
   - **Release tools self-test**: checks our safety tools.
   - **Test first**: runs the Journey Pass tests.
   - **Guard**: refuses to go on unless the network is Base Sepolia (84532), both settings are present,
     the verifier is different from the deployer, and the deployer has test ETH.
   - **Deploy to Base Sepolia**: puts the contract on the test network. It also creates the fictional
     athlete "Jordan Reyes" with three proposed milestones.
   - **Build deployment record** and **Validate deployment record**: write
     `deployments/base-sepolia.json`, then check on the live test network that the contract really
     exists and that every transaction succeeded.
   - **Record addresses**: saves the record to the repository.

## Step 6: Turn on the website

1. **Settings**, then **Pages**. Under **Source**, choose **GitHub Actions**. This only needs doing once.
2. The **website** workflow runs by itself after a successful deployment. You can also start it from
   **Actions**, then **website**, then **Run workflow**.
3. When it finishes, the site address is shown on the Pages settings screen and in the run summary.

## What success looks like

- The deploy-journey-demo run shows a **green tick** on every step.
- The run's summary page says **"JourneyPass deployed on Base Sepolia"** with a link to the contract.
- The repository now has `deployments/base-sepolia.json` with the contract address.
- The website no longer shows the "Preview with a fictional athlete" banner. It says
  "Contract: 0x… on Base Sepolia".

## How to check it yourself on BaseScan

1. Click the contract link in the run summary, or go to `https://sepolia.basescan.org/address/<JourneyPass address>`.
2. Make sure the page header says **Base Sepolia Testnet**.
3. You should see:
   - a **Contract** tab. This means there is real code at that address.
   - a "Contract Creation" transaction from your **deployer** address.
   - four more transactions with a green **Success** label: one "Create Demo Athlete" and three
     "Propose Milestone".
4. Open your deployer address on BaseScan. Its test ETH balance went down a little. That was the gas.

## Then: the pilot test

Open the website with the **verifier** wallet to verify one milestone and reject another. Ask
five outside testers to claim a pass with their own test wallets (see `docs/LAUNCH_CHECKLIST.md`).

## If something fails

Click the red step to read its message. Nothing is deployed until the **Deploy** step, so a failure
before that costs nothing.

| Message says | What to do |
|---|---|
| `Set the DEMO_DEPLOYER_KEY secret` or `Set the JOURNEY_VERIFIER variable` | Do Step 4 again. Check the names are spelled exactly as shown. |
| `DEMO_DEPLOYER_KEY is not a valid private key` | Paste the private key again. It is 64 letters and numbers, with or without `0x` at the start. Do not use the recovery phrase. |
| `JOURNEY_VERIFIER ... not an address` or `zero address` | Put the verifier's `0x…` address in the variable. |
| `use a separate verifier wallet` | The verifier and the deployer are the same wallet. Make a second wallet (Step 1). |
| `needs test ETH from a faucet` | Do Step 3 for the deployer address, wait a minute, then run again. |
| `REFUSED: mainnet is blocked` / `not Base Sepolia` | The network is wrong. Do not change anything to get past this. Ask the engineer. |
| `Test first` failed | A contract test is failing. Ask the engineer. Nothing was deployed. |
| `Deploy` failed with "insufficient funds" | The deployer ran out of test ETH partway. Get more test ETH and run again. A half-finished deploy only wastes test ETH. |
| `Validate` says `no contract code` or `not found` | The checker already waits about two minutes for the test network. Send the run link to the engineer. They can re-check the record without deploying again. (Clicking **Re-run** deploys a fresh copy. That only costs test ETH, so it is fine too.) |
| `Validate` says `failed on-chain` | One of the setup transactions failed. Ask the engineer and send them the run link. |
| Warning: `Could not push the deployment record` | The deploy worked, but GitHub would not let the bot save the file, for example because the branch is protected. Download **base-sepolia-deployment** from the run's **Artifacts** section and ask the engineer to add it by pull request. |
| Website still shows "Preview" | Make sure `deployments/base-sepolia.json` exists on `main`, then run **website** by hand. Refresh the page with the browser's hard-refresh. |

Running the workflow again deploys a **new**, separate copy and replaces the record. That is fine on
a test network, but the website will then point at the new copy.

**Never** fix a failure by trying mainnet, by using a real-funds wallet, or by sending a key to anyone.
If you think a deployer key was exposed, delete the `DEMO_DEPLOYER_KEY` secret, make a new
throwaway wallet, and start again from Step 1. It only ever held test ETH.
