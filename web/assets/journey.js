// Talent Journey Pass app (pass.html).
// Modes:
//   live         deployment.json is valid → reads Base Sepolia, writes through the wallet
//   notdeployed  no (valid) deployment.json → clear "Not deployed yet" state, no fake data
//   error        library or network failure → clear message + retry
//   demo         ONLY with ?demo=1 → fictional data with a persistent DEMO banner, nothing on-chain
import {
  CHAIN, $, esc, short, addrUrl, loadViem, publicClient, loadDeployment, hasWallet, walletChainId,
  connectedAccount, requestAccount, switchToBaseSepolia, onWalletChange, describeError, runTx
} from './wallet.js';

const STATUS = ['None', 'Proposed', 'Verified', 'Rejected'];
const PILL = {1: 'pp', 2: 'pv', 3: 'pr'};
const DOT = {1: 'p', 2: 'v', 3: 'r'};
export const CATEGORIES = ['Athletics', 'Academics & Professions', 'Entrepreneurship', 'Creative Talent', 'Leadership & Service'];

const ABI_SRC = [
  'struct Athlete { bool exists; bool open; bool demo; uint32 passCount; uint32 verifiedCount; uint64 createdAt; uint256 registryTalentId; string name; string sport; string profileURI; }',
  'struct Milestone { uint8 status; uint64 proposedAt; uint64 decidedAt; bytes32 proofHash; string title; string proofURI; string note; }',
  'struct Pass { uint256 athleteId; uint64 claimedAt; uint32 serial; uint32 verifiedAtClaim; }',
  'function athlete(uint256 id) view returns (Athlete)',
  'function athleteCategory(uint256 id) view returns (uint8)',
  'function milestones(uint256 id) view returns (Milestone[])',
  'function passOf(uint256 id, address who) view returns (uint256)',
  'function pass(uint256 tokenId) view returns (Pass)',
  'function milestonesWitnessed(uint256 tokenId) view returns (uint256)',
  'function hasRole(bytes32 role, address who) view returns (bool)',
  'function claim(uint256 id) returns (uint256)',
  'function proposeMilestone(uint256 id, string title, string proofURI, bytes32 proofHash) returns (uint256)',
  'function verifyMilestone(uint256 id, uint256 index, string note)',
  'function rejectMilestone(uint256 id, uint256 index, string note)',
  'error AlreadyClaimed(uint256 athleteId, address supporter)',
  'error ClaimsClosed(uint256 athleteId)',
  'error UnknownAthlete(uint256 athleteId)',
  'error BadText()',
  'error MissingProof()',
  'error UnknownMilestone(uint256 index)',
  'error NotProposed(uint256 index)',
  'error Soulbound()',
  'error AccessControlUnauthorizedAccount(address account, bytes32 neededRole)'
];

let v = null, pub = null, abi = null;
const st = {
  mode: 'loading', address: null, athleteId: 1, account: null, chainId: null,
  isAdmin: false, isVerifier: false, athlete: null, category: 0, ms: [],
  passId: 0, pass: null, witnessed: 0, busy: false, view: 'supporter', problem: ''
};

// Fictional demo data. Used ONLY when the URL has ?demo=1.
const now = Math.floor(Date.now() / 1000);
const DEMO = {
  athlete: {name: 'Jordan Reyes (fictional)', sport: 'soccer', demo: true, passCount: 37, verifiedCount: 1, open: true},
  category: 0,
  ms: [
    {status: 2, title: 'Joined regional development squad', proofURI: 'ipfs://demo/proof-1.json', proofHash: '0x5d1c00000000000000000000000000000000000000000000000000000000a9e4', proposedAt: now - 86400 * 21, decidedAt: now - 86400 * 19, note: 'Confirmed with squad coach'},
    {status: 3, title: 'Scored in county cup final', proofURI: 'ipfs://demo/proof-x.json', proofHash: '0x77b000000000000000000000000000000000000000000000000000000000012c', proposedAt: now - 86400 * 12, decidedAt: now - 86400 * 11, note: 'Match report names a different player'},
    {status: 1, title: 'Selected for U-21 trial', proofURI: 'ipfs://demo/proof-2.json', proofHash: '0x9a3e00000000000000000000000000000000000000000000000000000000f001', proposedAt: now - 86400 * 3, decidedAt: 0, note: ''}
  ]
};

// ------------------------------------------------------------------ small UI helpers
function toast(msg) {
  const t = $('toast');
  t.textContent = msg;
  t.hidden = false;
  clearTimeout(toast.h);
  toast.h = setTimeout(() => { t.hidden = true; }, 5000);
}
const day = ts => (ts ? new Date(Number(ts) * 1000).toLocaleDateString(undefined, {month: 'short', day: 'numeric', year: 'numeric'}) : '');
function proofLink(u) {
  if (!u) return '';
  let href = '';
  if (/^ipfs:\/\/[A-Za-z0-9._\-\/]+$/.test(u)) href = 'https://ipfs.io/ipfs/' + u.slice(7);
  else if (/^https:\/\/[^\s"'<>]+$/.test(u)) href = u;
  return href ? `<a href="${esc(href)}" rel="noopener noreferrer nofollow" target="_blank">${esc(u)}</a>` : esc(u);
}

function showTx(boxId, s) {
  const box = $(boxId);
  if (!s) { box.hidden = true; box.innerHTML = ''; return; }
  const cls = {checking: 'pending', signing: 'pending', pending: 'pending', confirmed: 'ok', reverted: 'fail', failed: 'fail', unknown: 'pending'}[s.phase] || '';
  const title = {
    checking: 'Checking…', signing: 'Waiting for your wallet', pending: 'Pending on Base Sepolia',
    confirmed: 'Confirmed', reverted: 'Failed on-chain', failed: 'Not sent', unknown: 'Not confirmed yet'
  }[s.phase] || '';
  const spinning = ['checking', 'signing', 'pending'].includes(s.phase);
  box.className = 'txbox ' + cls;
  box.innerHTML = `<div class="t">${spinning ? '<span class="spin" aria-hidden="true"></span>' : ''}${esc(title)}</div>
    <div>${esc(s.message || '')}</div>
    ${s.url ? `<div><a href="${esc(s.url)}" target="_blank" rel="noopener noreferrer">View transaction on Basescan</a></div>` : ''}`;
  box.hidden = false;
}

// ------------------------------------------------------------------ rendering
function onRightChain() { return st.chainId === CHAIN.id; }

function renderNetbar() {
  const bar = $('netbar'), msg = $('netMsg'), btn = $('netBtn');
  bar.classList.remove('show', 'err');
  btn.hidden = true;
  if (st.mode !== 'live') return;
  if (!hasWallet()) {
    msg.textContent = 'No wallet detected. You can browse milestones; to claim a pass, install Coinbase Wallet or MetaMask.';
    bar.classList.add('show');
    return;
  }
  if (st.account && !onRightChain()) {
    msg.textContent = `Your wallet is on the wrong network${st.chainId ? ' (chain ' + st.chainId + ')' : ''}. Actions are blocked until you switch to Base Sepolia (test network).`;
    btn.hidden = false;
    bar.classList.add('show', 'err');
  }
}

function renderStateBox() {
  const box = $('stateBox');
  if (st.mode === 'notdeployed') {
    box.innerHTML = `<h3>Not deployed yet</h3>
      <p>${esc(st.problem || 'The Journey Pass contract is not live on Base Sepolia yet.')}</p>
      <p>No passes can be claimed until it is. Nothing on this page is fake: there is simply no on-chain data to show.</p>
      <p><a href="pass.html?demo=1">Explore the fictional demo instead</a></p>`;
    box.hidden = false;
  } else if (st.mode === 'error') {
    box.innerHTML = `<h3>Can't reach the test network</h3>
      <p>${esc(st.problem)}</p>
      <p><button class="btn gold small" id="retryBtn" type="button">Try again</button></p>`;
    box.hidden = false;
    $('retryBtn').addEventListener('click', () => location.reload());
  } else if (st.mode === 'loading') {
    box.innerHTML = '<p><span class="sr-only">Loading.</span>Loading on-chain data…</p>';
    box.hidden = false;
  } else {
    box.hidden = true;
  }
}

function renderPassCard() {
  const a = st.athlete, card = $('passCard');
  card.classList.toggle('empty', !a);
  if (!a) {
    $('pcName').textContent = st.mode === 'notdeployed' ? 'Not deployed yet' : st.mode === 'error' ? 'Unavailable' : st.mode === 'loading' ? 'Loading…' : 'No talent profile';
    $('pcCat').textContent = 'Journey Pass';
    $('pcDemo').textContent = 'Base Sepolia';
    $('pcVerified').textContent = '—';
    $('pcSerial').textContent = '—';
    $('pcWitnessed').textContent = '—';
    card.classList.add('unclaimed');
    return;
  }
  $('pcName').textContent = a.name;
  const sport = a.sport ? ' · ' + a.sport.charAt(0).toUpperCase() + a.sport.slice(1) : '';
  $('pcCat').textContent = (CATEGORIES[st.category] || CATEGORIES[0]) + sport;
  $('pcDemo').textContent = st.mode === 'demo' ? 'DEMO · fictional' : a.demo ? 'Test profile · fictional' : 'Journey Pass';
  $('pcVerified').textContent = String(a.verifiedCount);
  if (st.passId) {
    $('pcSerial').textContent = '#' + st.pass.serial;
    $('pcWitnessed').textContent = String(st.witnessed);
    card.classList.remove('unclaimed');
  } else {
    $('pcSerial').textContent = '#' + (Number(a.passCount) + 1);
    $('pcWitnessed').textContent = '—';
    card.classList.add('unclaimed');
  }
}

function renderClaimButton() {
  const btn = $('claimBtn'), a = st.athlete;
  let label = 'Claim free pass', disabled = st.busy;
  if (st.mode === 'notdeployed') { label = 'Not deployed yet'; disabled = true; }
  else if (st.mode === 'error' || st.mode === 'loading') { label = st.mode === 'loading' ? 'Loading…' : 'Unavailable'; disabled = true; }
  else if (!a) { label = 'No talent profile'; disabled = true; }
  else if (st.passId) { label = 'Pass claimed'; disabled = true; }
  else if (!a.open) { label = 'Claims closed'; disabled = true; }
  else if (st.mode === 'live' && !hasWallet()) { label = 'Install a wallet to claim'; disabled = true; }
  else if (st.mode === 'live' && !st.account) label = 'Connect wallet';
  else if (st.mode === 'live' && !onRightChain()) label = 'Switch to Base Sepolia';
  else if (st.busy) label = 'Working…';
  else if (st.mode === 'demo') label = 'Claim free pass (demo)';
  btn.textContent = label;
  btn.disabled = disabled;
}

function renderWalletLine() {
  const el = $('walletLine');
  if (st.mode === 'demo') { el.textContent = 'Demo mode: no wallet is used and nothing is sent on-chain.'; return; }
  if (st.mode !== 'live') { el.textContent = ''; return; }
  if (!st.account) { el.textContent = hasWallet() ? 'Wallet not connected.' : ''; return; }
  el.textContent = `Connected ${short(st.account)} · ${onRightChain() ? 'Base Sepolia' : 'wrong network'}`;
}

function renderRoles() {
  const row = $('roleRow');
  if (st.mode === 'demo') {
    if (!$('viewAs')) {
      row.innerHTML = '<label for="viewAs" class="role-lbl">Demo view as</label><select id="viewAs" class="role-sel"><option value="supporter">Supporter</option><option value="admin">Admin</option><option value="verifier">Verifier</option></select>';
      $('viewAs').addEventListener('change', e => {
        st.view = e.target.value;
        st.isAdmin = st.view === 'admin';
        st.isVerifier = st.view === 'verifier';
        render();
      });
    }
    $('viewAs').value = st.view;
    return;
  }
  const role = st.isVerifier ? 'Verifier' : st.isAdmin ? 'Admin' : 'Supporter';
  row.innerHTML = `<span class="role-lbl">Viewing as</span><span class="pill ${st.isVerifier ? 'pp' : st.isAdmin ? 'pr' : 'pv'}">${role}</span>`;
}

function renderTimeline() {
  const blocked = st.busy || (st.mode === 'live' && !onRightChain());
  if (st.mode !== 'live' && st.mode !== 'demo') {
    $('track').innerHTML = `<div class="tl-empty">${st.mode === 'loading' ? 'Loading milestones…' : 'No on-chain milestones to show.'}</div>`;
    $('adminPanel').hidden = true;
    return;
  }
  const list = st.ms.map((m, i) => ({...m, i})).reverse();
  $('track').innerHTML = list.length ? list.map(m => `
    <article class="ms ${DOT[m.status] || ''}" aria-label="Milestone ${m.i + 1}: ${esc(STATUS[m.status] || 'Unknown')}">
      <div class="dot" aria-hidden="true">${m.i + 1}</div>
      <div>
        <h3>${esc(m.title)}</h3>
        <div class="sub">Proposed ${day(m.proposedAt)}${m.decidedAt ? ' · decided ' + day(m.decidedAt) : ''}</div>
        <div class="sub">Proof: ${proofLink(m.proofURI) || 'fingerprint only'}${m.proofHash && !/^0x0+$/.test(m.proofHash) ? ' · ' + esc(String(m.proofHash).slice(0, 10)) + '…' : ''}</div>
        ${m.note ? `<div class="sub">Verifier note: ${esc(m.note)}</div>` : ''}
        ${st.isVerifier && m.status === 1 ? `<div class="act"><label class="sr-only" for="note${m.i}">Verifier note for milestone ${m.i + 1}</label><input id="note${m.i}" maxlength="80" placeholder="Note (optional)"><button class="btn primary small" data-act="verify" data-i="${m.i}" type="button"${blocked ? ' disabled' : ''}>Verify</button><button class="btn ghost small" data-act="reject" data-i="${m.i}" type="button"${blocked ? ' disabled' : ''}>Reject</button></div>` : ''}
      </div>
      <span class="pill ${PILL[m.status] || ''}">${esc(STATUS[m.status] || 'Unknown')}</span>
    </article>`).join('') : '<div class="tl-empty">No milestones yet. The first one appears here as soon as the admin proposes it.</div>';
  $('adminPanel').hidden = !st.isAdmin;
  $('proposeBtn').disabled = blocked;
}

function render() {
  document.body.classList.toggle('demo-on', st.mode === 'demo');
  renderNetbar();
  renderStateBox();
  renderPassCard();
  renderClaimButton();
  renderWalletLine();
  renderRoles();
  renderTimeline();
  const cl = $('contractLine');
  if (st.mode === 'live') cl.innerHTML = `Contract: <a href="${esc(addrUrl(st.address))}" target="_blank" rel="noopener noreferrer">${esc(short(st.address))}</a> on Base Sepolia`;
  else if (st.mode === 'demo') cl.textContent = 'Demo mode: no contract in use';
  else cl.textContent = 'Contract: not deployed yet';
}

// ------------------------------------------------------------------ chain reads
const read = (fn, args) => pub.readContract({address: st.address, abi, functionName: fn, args});

async function refresh() {
  if (st.mode !== 'live') return;
  const id = BigInt(st.athleteId);
  const [a, ms] = await Promise.all([read('athlete', [id]), read('milestones', [id])]);
  st.athlete = a.exists ? {...a, passCount: Number(a.passCount), verifiedCount: Number(a.verifiedCount)} : null;
  st.ms = ms.map(m => ({...m, status: Number(m.status), proposedAt: Number(m.proposedAt), decidedAt: Number(m.decidedAt)}));
  // Older contracts have no athleteCategory(): treat as Athletics.
  try {
    const c = Number(await read('athleteCategory', [id]));
    st.category = Number.isInteger(c) && c >= 0 && c < CATEGORIES.length ? c : 0;
  } catch (e) {
    st.category = 0;
  }
  st.passId = 0; st.pass = null; st.witnessed = 0; st.isAdmin = false; st.isVerifier = false;
  if (st.account) {
    const pid = await read('passOf', [id, st.account]);
    st.passId = Number(pid);
    if (st.passId) {
      const [p, w] = await Promise.all([read('pass', [pid]), read('milestonesWitnessed', [pid])]);
      st.pass = {serial: Number(p.serial)};
      st.witnessed = Number(w);
    }
    const VER = v.keccak256(v.toBytes('VERIFIER_ROLE'));
    const [isA, isV] = await Promise.all([read('hasRole', [v.zeroHash, st.account]), read('hasRole', [VER, st.account])]);
    st.isAdmin = isA;
    st.isVerifier = isV;
  }
  render();
}

async function safeRefresh() {
  try { await refresh(); }
  catch (e) { toast('Could not refresh on-chain data: ' + describeError(e)); }
}

// ------------------------------------------------------------------ wallet actions
async function connect() {
  try {
    st.account = await requestAccount();
    st.chainId = await walletChainId();
    if (!onRightChain()) {
      render();
      await switchNetwork();
    }
    await safeRefresh();
  } catch (e) {
    toast(describeError(e));
  } finally {
    render();
  }
}

async function switchNetwork() {
  try {
    await switchToBaseSepolia();
    st.chainId = await walletChainId();
  } catch (e) {
    st.chainId = await walletChainId().catch(() => null);
    toast(describeError(e));
  }
  render();
}

async function send(boxId, fn, args, okMsg) {
  if (st.busy) return false;
  if (!onRightChain()) { toast('Switch to Base Sepolia first. Nothing was sent.'); return false; }
  st.busy = true;
  render();
  let ok = false;
  try {
    ok = await runTx({
      v, pub, abi, address: st.address, account: st.account, functionName: fn, args,
      labels: {ok: okMsg}, onState: s => showTx(boxId, s)
    });
  } finally {
    st.busy = false;
    await safeRefresh();
    render();
  }
  return ok;
}

function hashInput(text) {
  const t = text.trim();
  if (!t) return '0x' + '0'.repeat(64);
  if (/^0x[0-9a-fA-F]{64}$/.test(t)) return t;
  if (st.mode === 'live') return v.keccak256(v.toBytes(t));
  // Demo only: a fake, clearly-not-real fingerprint.
  return '0x' + [...t].reduce((h, c) => (h * 31 + c.charCodeAt(0)) >>> 0, 7).toString(16).padStart(64, '0');
}

function wire() {
  $('netBtn').addEventListener('click', switchNetwork);

  $('claimBtn').addEventListener('click', async () => {
    if (st.mode === 'demo') {
      st.passId = 1; st.pass = {serial: st.athlete.passCount + 1}; st.athlete.passCount++; st.witnessed = 0;
      $('passCard').classList.add('claimed');
      showTx('claimTx', {phase: 'confirmed', message: 'DEMO only: pretend pass claimed. Nothing was sent on-chain.'});
      render();
      return;
    }
    if (st.mode !== 'live') return;
    if (!st.account) return connect();
    if (!onRightChain()) return switchNetwork();
    const ok = await send('claimTx', 'claim', [BigInt(st.athleteId)], 'Your Journey Pass is claimed and confirmed on Base Sepolia.');
    if (ok) $('passCard').classList.add('claimed');
  });

  $('track').addEventListener('click', e => {
    const b = e.target.closest('button[data-act]');
    if (!b || b.disabled) return;
    const i = Number(b.dataset.i), note = ($('note' + i)?.value || '').trim();
    const verify = b.dataset.act === 'verify';
    if (/["\\]/.test(note)) { toast('Please leave quotes and backslashes out of the note.'); return; }
    if (st.mode === 'demo') {
      const m = st.ms[i];
      m.status = verify ? 2 : 3; m.decidedAt = Math.floor(Date.now() / 1000); m.note = note;
      if (verify) { st.athlete.verifiedCount++; if (st.passId) st.witnessed++; }
      showTx('tlTx', {phase: 'confirmed', message: `DEMO only: milestone ${verify ? 'verified' : 'rejected'}. Nothing was sent on-chain.`});
      render();
      return;
    }
    send('tlTx', verify ? 'verifyMilestone' : 'rejectMilestone', [BigInt(st.athleteId), BigInt(i), note],
      verify ? 'Milestone verified and confirmed on-chain.' : 'Milestone rejected and confirmed on-chain.');
  });

  $('proposeBtn').addEventListener('click', async () => {
    const title = $('mTitle').value.trim(), proof = $('mProof').value.trim(), raw = $('mHash').value;
    if (!title) { toast('Give the milestone a name.'); return; }
    if (title.length > 80 || /["\\]/.test(title)) { toast('Keep the name under 80 characters, without quotes or backslashes.'); return; }
    if (proof && !/^(ipfs|https):\/\/\S+$/.test(proof)) { toast('The proof link must start with ipfs:// or https://'); return; }
    const h = st.mode === 'live' || st.mode === 'demo' ? hashInput(raw) : null;
    if (!proof && /^0x0+$/.test(h)) { toast('Add a proof link or a file fingerprint.'); return; }
    if (st.mode === 'demo') {
      st.ms.push({status: 1, title, proofURI: proof, proofHash: h, proposedAt: Math.floor(Date.now() / 1000), decidedAt: 0, note: ''});
      ['mTitle', 'mProof', 'mHash'].forEach(id => { $(id).value = ''; });
      showTx('tlTx', {phase: 'confirmed', message: 'DEMO only: milestone proposed. Nothing was sent on-chain.'});
      render();
      return;
    }
    const ok = await send('tlTx', 'proposeMilestone', [BigInt(st.athleteId), title, proof, h], 'Milestone proposed and confirmed on-chain.');
    if (ok) ['mTitle', 'mProof', 'mHash'].forEach(id => { $(id).value = ''; });
  });

  onWalletChange({
    accounts: async a => { st.account = a; showTx('claimTx', null); await safeRefresh(); render(); },
    chain: async id => { st.chainId = id; render(); }
  });
}

// ------------------------------------------------------------------ boot
async function boot() {
  wire();
  const q = new URLSearchParams(location.search);
  if (q.get('demo') === '1') {
    st.mode = 'demo';
    $('demoBanner').hidden = false;
    st.athlete = {...DEMO.athlete};
    st.category = DEMO.category;
    st.ms = DEMO.ms.map(m => ({...m}));
    render();
    return;
  }
  render();
  const dep = await loadDeployment();
  if (!dep.ok) {
    st.mode = 'notdeployed';
    st.problem = dep.reason;
    render();
    return;
  }
  st.address = dep.address;
  st.athleteId = dep.athleteId;
  try {
    v = await loadViem();
    abi = v.parseAbi(ABI_SRC);
    pub = publicClient(v);
    st.mode = 'live';
    if (hasWallet()) {
      st.account = await connectedAccount();
      st.chainId = await walletChainId().catch(() => null);
    }
    await refresh();
  } catch (e) {
    st.mode = 'error';
    st.problem = describeError(e);
    st.athlete = null;
  }
  render();
}

boot().catch(e => {
  st.mode = 'error';
  st.problem = describeError(e);
  try { render(); } catch (_) { /* last resort */ }
});
