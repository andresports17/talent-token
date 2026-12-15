// Talent Token shared wallet helpers. Base Sepolia (chainId 84532) only.
// Safety rules enforced here:
//   - deployment.json is validated (chainId === 84532, a real 0x + 40-hex address) before use
//   - writes are blocked unless the wallet is on Base Sepolia
//   - every write is simulated first, then success is reported ONLY after the receipt
//     is confirmed with status 'success'
//   - rejections, reverts and timeouts are shown in plain words, never as success

export const CHAIN = Object.freeze({
  id: 84532,
  hex: '0x14a34',
  name: 'Base Sepolia',
  rpc: 'https://sepolia.base.org',
  explorer: 'https://sepolia.basescan.org'
});

// Pinned version. Changing it is a security-relevant change: review the release first.
export const VIEM_URL = 'https://cdn.jsdelivr.net/npm/viem@2.21.0/+esm';

export const $ = id => document.getElementById(id);
export const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
export const short = a => (a ? a.slice(0, 6) + '…' + a.slice(-4) : '');
export const txUrl = h => `${CHAIN.explorer}/tx/${h}`;
export const addrUrl = a => `${CHAIN.explorer}/address/${a}`;

export function isAddress(a) {
  return typeof a === 'string' && /^0x[0-9a-fA-F]{40}$/.test(a) && !/^0x0{40}$/.test(a);
}

// ------------------------------------------------------------------ viem (loaded on demand)
let viemPromise = null;
export function loadViem() {
  if (!viemPromise) {
    viemPromise = import(VIEM_URL).catch(err => {
      viemPromise = null; // allow a retry
      const e = new Error('The blockchain library could not be loaded. Check your connection or ad blocker, then try again.');
      e.kind = 'lib';
      e.cause = err;
      throw e;
    });
  }
  return viemPromise;
}

let chainDef = null;
export function baseSepolia(v) {
  if (!chainDef) {
    chainDef = v.defineChain({
      id: CHAIN.id,
      name: CHAIN.name,
      nativeCurrency: {name: 'Sepolia Ether', symbol: 'ETH', decimals: 18},
      rpcUrls: {default: {http: [CHAIN.rpc]}},
      blockExplorers: {default: {name: 'Basescan', url: CHAIN.explorer}},
      testnet: true
    });
  }
  return chainDef;
}

export function publicClient(v) {
  return v.createPublicClient({chain: baseSepolia(v), transport: v.http(CHAIN.rpc, {timeout: 20000, retryCount: 2})});
}

// ------------------------------------------------------------------ deployment.json
// Returns {ok:true, address, athleteId, verifier} or {ok:false, kind:'missing'|'invalid', reason}.
// There is deliberately NO way to point the site at a different contract from the URL,
// so a shared link cannot trick a visitor into signing for a look-alike contract.
export async function loadDeployment(url = 'deployment.json') {
  let r;
  try {
    r = await fetch(url, {cache: 'no-store'});
  } catch (e) {
    return {ok: false, kind: 'missing', reason: 'The deployment file could not be reached.'};
  }
  if (r.status === 404) return {ok: false, kind: 'missing', reason: 'No contract has been deployed for this site yet.'};
  if (!r.ok) return {ok: false, kind: 'missing', reason: `The deployment file returned an error (HTTP ${r.status}).`};
  let d;
  try {
    d = await r.json();
  } catch (e) {
    return {ok: false, kind: 'invalid', reason: 'The deployment file is not valid JSON, so it was ignored.'};
  }
  if (!d || typeof d !== 'object') return {ok: false, kind: 'invalid', reason: 'The deployment file is empty or malformed, so it was ignored.'};
  if (typeof d.chainId !== 'number') {
    return {ok: false, kind: 'invalid', reason: 'The deployment file has no numeric chainId (it must be 84532, Base Sepolia), so it was ignored.'};
  }
  if (d.chainId !== CHAIN.id) {
    return {ok: false, kind: 'invalid', reason: `The deployment file is for chain ${esc(d.chainId)}, not Base Sepolia (84532), so it was ignored.`};
  }
  if (!isAddress(d.JourneyPass)) {
    return {ok: false, kind: 'invalid', reason: 'The deployment file has no valid JourneyPass contract address, so it was ignored.'};
  }
  let athleteId = 1;
  if (d.demoAthleteId !== undefined) {
    const n = Number(d.demoAthleteId);
    if (!Number.isSafeInteger(n) || n < 1) return {ok: false, kind: 'invalid', reason: 'The deployment file has an invalid athlete id, so it was ignored.'};
    athleteId = n;
  }
  return {ok: true, address: d.JourneyPass, athleteId, verifier: isAddress(d.verifier) ? d.verifier : null};
}

// ------------------------------------------------------------------ injected wallet
export const eth = () => (typeof window !== 'undefined' && window.ethereum && typeof window.ethereum.request === 'function' ? window.ethereum : null);
export const hasWallet = () => !!eth();

export async function walletChainId() {
  const w = eth();
  if (!w) return null;
  const h = await w.request({method: 'eth_chainId'});
  return typeof h === 'string' ? parseInt(h, 16) : Number(h);
}

export async function connectedAccount() {
  const w = eth();
  if (!w) return null;
  try {
    const a = await w.request({method: 'eth_accounts'});
    return Array.isArray(a) && isAddress(a[0]) ? a[0] : null;
  } catch (e) {
    return null;
  }
}

export async function requestAccount() {
  const w = eth();
  if (!w) throw Object.assign(new Error('No wallet found. Install Coinbase Wallet or MetaMask, then reload this page.'), {kind: 'nowallet'});
  const a = await w.request({method: 'eth_requestAccounts'});
  if (!Array.isArray(a) || !isAddress(a[0])) throw new Error('Your wallet did not share an account.');
  return a[0];
}

// Ask the wallet to switch to Base Sepolia; add the network first if the wallet doesn't know it.
export async function switchToBaseSepolia() {
  const w = eth();
  if (!w) throw Object.assign(new Error('No wallet found.'), {kind: 'nowallet'});
  try {
    await w.request({method: 'wallet_switchEthereumChain', params: [{chainId: CHAIN.hex}]});
  } catch (e) {
    const code = e?.code ?? e?.data?.originalError?.code;
    if (code === 4902 || /unrecognized|not added|unknown chain|not been added/i.test(e?.message || '')) {
      await w.request({
        method: 'wallet_addEthereumChain',
        params: [{
          chainId: CHAIN.hex,
          chainName: CHAIN.name,
          nativeCurrency: {name: 'Sepolia Ether', symbol: 'ETH', decimals: 18},
          rpcUrls: [CHAIN.rpc],
          blockExplorerUrls: [CHAIN.explorer]
        }]
      });
    } else {
      throw e;
    }
  }
  const now = await walletChainId();
  if (now !== CHAIN.id) throw Object.assign(new Error('Your wallet is still on another network.'), {kind: 'network'});
}

export function onWalletChange({accounts, chain}) {
  const w = eth();
  if (!w || typeof w.on !== 'function') return;
  if (accounts) w.on('accountsChanged', a => accounts(Array.isArray(a) && isAddress(a[0]) ? a[0] : null));
  if (chain) w.on('chainChanged', h => chain(typeof h === 'string' ? parseInt(h, 16) : Number(h)));
}

// ------------------------------------------------------------------ errors in plain words
const FRIENDLY = {
  AlreadyClaimed: 'This wallet already holds a pass for this talent. Only one per wallet.',
  ClaimsClosed: 'Claims are closed for this talent right now.',
  UnknownAthlete: 'This talent profile does not exist on the contract.',
  BadText: 'The text is empty, too long (80 characters max) or contains quotes or backslashes.',
  MissingProof: 'Add a proof link or a proof file fingerprint.',
  UnknownMilestone: 'That milestone does not exist.',
  NotProposed: 'That milestone has already been decided.',
  Soulbound: 'Passes cannot be transferred.',
  AccessControlUnauthorizedAccount: 'This wallet does not have permission for that action.'
};

function walk(err, pred) {
  let e = err;
  for (let i = 0; e && i < 8; i++) {
    if (pred(e)) return e;
    e = e.cause;
  }
  return null;
}

export function describeError(err) {
  if (!err) return 'Something went wrong.';
  if (err.kind === 'lib' || err.kind === 'nowallet' || err.kind === 'network') return err.message;
  if (walk(err, e => e.code === 4001 || e.name === 'UserRejectedRequestError')) {
    return 'You cancelled the request in your wallet. Nothing was sent.';
  }
  if (walk(err, e => e.code === -32002)) return 'Your wallet already has a request open. Open the wallet to finish or cancel it.';
  if (walk(err, e => e.name === 'ChainMismatchError')) return 'Your wallet is on the wrong network. Switch to Base Sepolia and try again.';
  const rev = walk(err, e => e.name === 'ContractFunctionRevertedError');
  if (rev) {
    const name = rev.data?.errorName;
    if (name && FRIENDLY[name]) return 'The contract refused this: ' + FRIENDLY[name];
    if (name) return 'The contract refused this (' + name + ').';
    if (rev.reason) return 'The contract refused this: ' + rev.reason;
    return 'The contract refused this transaction.';
  }
  if (walk(err, e => /insufficient funds/i.test(e.message || e.details || ''))) {
    return 'Not enough Base Sepolia test ETH to pay gas. Get free test ETH from a faucet, then try again.';
  }
  if (walk(err, e => e.name === 'HttpRequestError' || e.name === 'TimeoutError')) {
    return 'The Base Sepolia network could not be reached. Check your connection and try again.';
  }
  return String(err.shortMessage || err.message || 'Something went wrong.').slice(0, 200);
}

// ------------------------------------------------------------------ transactions
// onState receives {phase, message, hash?, url?}. Phases:
//   checking → signing → pending → confirmed | reverted | failed | unknown
// Returns true ONLY when the receipt is confirmed with status 'success'.
export async function runTx({v, pub, address, abi, account, functionName, args, labels = {}, onState}) {
  const say = s => { try { onState && onState(s); } catch (e) { /* UI errors never mask tx state */ } };
  let hash = null;
  try {
    say({phase: 'checking', message: 'Checking network and transaction…'});
    if (!hasWallet()) throw Object.assign(new Error('No wallet found. Install Coinbase Wallet or MetaMask, then reload.'), {kind: 'nowallet'});
    const cid = await walletChainId();
    if (cid !== CHAIN.id) {
      throw Object.assign(new Error('Your wallet is not on Base Sepolia. Switch networks first; nothing was sent.'), {kind: 'network'});
    }
    // Dry-run against the chain so reverts are caught before the wallet is asked to sign.
    const {request} = await pub.simulateContract({address, abi, functionName, args, account});

    say({phase: 'signing', message: 'Confirm the transaction in your wallet…'});
    const wallet = v.createWalletClient({chain: baseSepolia(v), transport: v.custom(eth())});
    hash = await wallet.writeContract({...request, account, chain: baseSepolia(v)});

    say({phase: 'pending', hash, url: txUrl(hash), message: 'Sent. Waiting for Base Sepolia to confirm it…'});
    let replacedBad = false;
    const receipt = await pub.waitForTransactionReceipt({
      hash,
      timeout: 180000,
      onReplaced: r => {
        if (r.reason !== 'repriced') replacedBad = true;
        hash = r.transaction?.hash || hash;
      }
    });
    if (receipt && receipt.status === 'success' && !replacedBad) {
      say({phase: 'confirmed', hash, url: txUrl(hash), message: labels.ok || 'Confirmed on Base Sepolia.'});
      return true;
    }
    say({phase: 'reverted', hash, url: txUrl(hash), message: replacedBad
      ? 'The transaction was cancelled or replaced in your wallet. Nothing changed.'
      : 'The transaction was included but reverted (failed on-chain). Nothing changed.'});
    return false;
  } catch (err) {
    if (hash && walk(err, e => e.name === 'WaitForTransactionReceiptTimeoutError')) {
      say({phase: 'unknown', hash, url: txUrl(hash), message: 'Still not confirmed after 3 minutes. Check the transaction on Basescan before trying again.'});
      return false;
    }
    say({phase: 'failed', hash, url: hash ? txUrl(hash) : null, message: describeError(err)});
    return false;
  }
}
