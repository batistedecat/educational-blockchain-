// Explorer: the chain drawn as linked blocks, and every block checked by this page.
import { scrollToEnd as toEnd } from "../ui.js";
import { api, isValidAddress, resolveRecipient, state } from "../store.js";
import { hashHeader, meetsDifficulty, merkleRoot, targetHex } from "../sha256.js";
import { bapi, chainHtml, compact, esc, fp, formatAmount, mark, num, term, when, ago, who } from "../ui.js";

let root = null;
let blocks = [];
let selected = null;
let lastHeight = -1;

export function render(el, { query }) {
  root = el;
  blocks = [];
  lastHeight = -1;
  selected = query.has("block") ? Number(query.get("block")) : null;
  el.innerHTML = `
    <div class="page-head">
      <h1>Blockchain</h1>
      <p>Every block is public. This page checks each ${term("hash", "fingerprint")} itself, so you don't have to trust the server.</p>
    </div>
    <p class="summary" id="stats"></p>

    <section class="section">
      <div class="section-head">
        <h2>Latest blocks</h2>
        <form class="row" id="goto">
          <label class="muted small" for="goto-n">Open block</label>
          <input class="input" id="goto-n" inputmode="numeric" placeholder="number" style="width: 110px; height: 34px">
        </form>
      </div>
      <div class="chain-scroll" id="chain-scroll"><div class="chain" id="chain"><p class="loading">Loading blocks…</p></div></div>
    </section>

    <section class="section" id="detail"></section>

    <section class="section">
      <div class="section-head"><h2>Waiting payments</h2></div>
      <div id="mempool"><p class="empty">Loading…</p></div>
    </section>

    <section class="section">
      <div class="section-head"><h2>Look up a name or address</h2></div>
      <form class="row narrow" id="lookup">
        <input class="input" id="lookup-addr" placeholder="ella or bapi…" style="flex: 1; min-width: 200px" autocomplete="off" spellcheck="false">
        <button class="btn">Look up</button>
      </form>
      <div id="lookup-out" style="margin-top: 12px"></div>
    </section>`;

  el.querySelector("#chain").addEventListener("click", (e) => {
    const card = e.target.closest(".blk");
    if (card) select(Number(card.dataset.index), true);
  });
  el.querySelector("#goto").addEventListener("submit", (e) => {
    e.preventDefault();
    const n = parseInt(el.querySelector("#goto-n").value, 10);
    if (Number.isInteger(n) && n >= 0) select(n, true);
  });
  el.querySelector("#lookup").addEventListener("submit", lookup);
  el.querySelector("#detail").addEventListener("click", (e) => {
    const nav = e.target.closest("[data-go]");
    if (nav) select(Number(nav.dataset.go), true);
  });
  update();
  return () => (root = null);
}

export function update() {
  if (!root || !state.info) return;
  const i = state.info;
  const newest = blocks.length ? blocks[blocks.length - 1] : null;
  const parts = [
    `<b>${num(i.height + 1)}</b> blocks${newest && newest.index === i.height ? `, the newest added ${ago(newest.timestamp)}` : ""}`,
    `about <b>${compact(i.difficulty)}</b> guesses to mine the next one`,
    i.mempool_size ? `<b>${num(i.mempool_size)}</b> payment${i.mempool_size > 1 ? "s" : ""} waiting` : "no payments waiting",
  ];
  if (i.peers.length) parts.push(`connected to <b>${num(i.peers.length)}</b> other node${i.peers.length > 1 ? "s" : ""}`);
  root.querySelector("#stats").innerHTML = parts.join(" · ") + ".";
  if (i.height !== lastHeight) loadBlocks();
  loadMempool();
}

async function loadBlocks() {
  const height = state.info.height;
  const previous = lastHeight;
  lastHeight = height;
  try {
    const data = await api(`/blocks?start=${Math.max(0, height - 49)}&limit=50`, { retries: 2 });
    if (!root) return;
    blocks = data.blocks;
    const enterIndex = previous >= 0 && height > previous ? height : undefined;
    paintChain(enterIndex);
    update();
    if (selected === null) select(height, false);
    else if (previous < 0) select(selected, false, true);
  } catch (error) {
    if (root) root.querySelector("#chain").innerHTML = `<p class="form-error">Could not load the blocks: ${esc(error.message)}</p>`;
  }
}

function paintChain(enterIndex) {
  const scroll = root.querySelector("#chain-scroll");
  const atEnd = scroll.scrollLeft + scroll.clientWidth >= scroll.scrollWidth - 40 || enterIndex === undefined;
  root.querySelector("#chain").innerHTML = chainHtml(blocks, { selected, mineAddress: state.wallet?.address, enterIndex });
  if (atEnd) toEnd(scroll);
}

async function select(index, scroll, centre) {
  selected = index;
  history.replaceState(null, "", `#explorer?block=${index}`);
  let block = blocks.find((b) => b.index === index);
  if (!block) {
    try {
      block = await api(`/blocks/${index}`, { retries: 1 });
    } catch (error) {
      root.querySelector("#detail").innerHTML = `<div><p class="form-error">${esc(error.message === "no block with that index" ? `There is no block ${index} yet.` : error.message)}</p></div>`;
      return;
    }
  }
  if (!root) return;
  for (const card of root.querySelectorAll(".blk")) card.classList.toggle("selected", Number(card.dataset.index) === index);
  const card = root.querySelector(`.blk[data-index="${index}"]`);
  if (card && centre) card.scrollIntoView({ block: "nearest", inline: "center" });
  paintDetail(block);
  if (scroll) root.querySelector("#detail").scrollIntoView({ behavior: "smooth", block: "start" });
}

function paintDetail(b) {
  const genesis = b.index === 0;
  const fields = [
    ["index", "Block number", num(b.index)],
    ["timestamp", "When it was mined", `${when(b.timestamp)}`],
    ["previous_hash", term("previous", "Fingerprint of the previous block"), genesis ? "none (this is the first block)" : fp(b.previous_hash, 20)],
    ["merkle_root", term("merkle", "One fingerprint of all the payments"), fp(b.merkle_root, 20, "plain")],
    ["difficulty", term("difficulty", "How hard it was to mine"), `${num(b.difficulty)} guesses on average`],
    ["nonce", term("nonce", "The winning guess"), num(b.nonce)],
    ["hash", term("hash", "This block's fingerprint"), fp(b.hash, 20)],
  ];
  const height = state.info ? state.info.height : b.index;
  root.querySelector("#detail").innerHTML = `
    <div style="border-top: 1px solid var(--line); padding-top: 28px">
      <div class="section-head" style="margin-bottom: 18px">
        <div><h2>Block ${num(b.index)}</h2><p class="muted small" style="margin-top: 2px">${ago(b.timestamp)} · ${when(b.timestamp)}</p></div>
        <div class="row">
          <button class="btn btn-sm" data-go="${b.index - 1}" ${b.index === 0 ? "disabled" : ""}>Previous block</button>
          <button class="btn btn-sm" data-go="${b.index + 1}" ${b.index >= height ? "disabled" : ""}>Next block</button>
        </div>
      </div>
      <div class="grid-even">
        <div>
          <h3 style="margin-bottom: 8px">What is in the block header</h3>
          <div class="table-wrap"><table class="table">
            ${fields.map(([k, meaning, value]) => `<tr><td><div>${meaning}</div><div class="muted small mono">${k}</div></td><td>${value}</td></tr>`).join("")}
          </table></div>
        </div>
        <div>
          <h3 style="margin-bottom: 8px">Check it yourself</h3>
          <ul class="checks" id="checks"></ul>
        </div>
      </div>

      <h3 style="margin: 24px 0 8px">Payments in this block</h3>
      ${genesis ? `<p class="empty">The starting block has no payments. It is built into every node, so it needs no mining.</p>` : paymentsTable(b.transactions)}
      <details class="raw"><summary>Show the raw data</summary><pre class="json">${esc(JSON.stringify(b, null, 2))}</pre></details>
    </div>`;
  runChecks(b);
}

/** One payment as a sentence: "bob pays ella 2.5 BAPI". */
export function paymentSentence(tx, reward) {
  if (reward) return `${who(tx.recipient)} ${isYou(tx.recipient) ? "receive" : "receives"} ${bapi(tx.amount)} for mining this block`;
  return `${who(tx.sender)} ${isYou(tx.sender) ? "pay" : "pays"} ${who(tx.recipient)} ${bapi(tx.amount)}`;
}

function isYou(address) {
  return state.wallet && address === state.wallet.address;
}

function paymentsTable(txs) {
  return `<div class="table-wrap"><table class="table">
    <thead><tr><th>What happened</th><th>Type</th><th class="num">${term("fee", "Tip")}</th></tr></thead>
    <tbody>${txs
      .map((tx, i) => {
        const reward = i === 0 && tx.sender === "COINBASE";
        return `<tr>
          <td>${paymentSentence(tx, reward)}</td>
          <td class="muted">${reward ? "Mining reward" : "Payment"}</td>
          <td class="num">${reward ? "" : formatAmount(tx.fee)}</td>
        </tr>`;
      })
      .join("")}</tbody></table></div>`;
}

async function runChecks(b) {
  const list = root.querySelector("#checks");
  const prev = blocks.find((x) => x.index === b.index - 1);
  const checks = [
    ["The fingerprint matches the block's contents", "SHA-256 of the header gives exactly this fingerprint.", () => hashHeader(b) === b.hash],
  ];
  if (b.index > 0) {
    checks.push(["The guessing puzzle was really solved", `The fingerprint is below the target ${targetHex(b.difficulty).slice(0, 12)}…`, () => meetsDifficulty(b.hash, b.difficulty)]);
    checks.push(["The payments match the block header", "Their combined fingerprint equals the merkle root.", () => merkleRoot(b.transactions) === b.merkle_root]);
    if (prev) checks.push([`It points to block ${num(prev.index)}`, "Its previous fingerprint is block " + num(prev.index) + "'s fingerprint.", () => b.previous_hash === prev.hash]);
  } else {
    checks.push(["This is the starting block", "Block 0 is the same on every node, so it needs no mining.", () => true]);
  }
  list.innerHTML = checks.map(([title, sub]) => `<li>${mark("pending")}<div>${title}<small>${sub}</small></div></li>`).join("");
  const items = [...list.children];
  for (let i = 0; i < checks.length; i++) {
    await new Promise((r) => setTimeout(r, 220));
    if (!root || !list.isConnected) return;
    const ok = checks[i][2]();
    items[i].firstElementChild.outerHTML = mark(ok);
  }
}

async function loadMempool() {
  try {
    const data = await api("/mempool", { retries: 1 });
    if (!root) return;
    const box = root.querySelector("#mempool");
    if (!data.transactions.length) {
      box.innerHTML = `<p class="empty">None at the moment.</p>`;
      return;
    }
    box.innerHTML = `<div class="table-wrap"><table class="table">
      <thead><tr><th>What will happen</th><th class="num">Tip</th></tr></thead>
      <tbody>${data.transactions.map((tx) => `<tr><td>${paymentSentence(tx, false)}</td><td class="num">${formatAmount(tx.fee)}</td></tr>`).join("")}</tbody>
    </table></div>
    <div class="row" style="margin-top: 12px"><a class="btn btn-sm" href="#mine?start=1">Mine a block to confirm them</a></div>`;
  } catch {
    /* shown in the header */
  }
}

async function lookup(e) {
  e.preventDefault();
  const text = root.querySelector("#lookup-addr").value.trim();
  const out = root.querySelector("#lookup-out");
  const address = await resolveRecipient(text);
  if (!address) {
    out.innerHTML = isValidAddress(text) || /^bapi/.test(text)
      ? `<p class="form-error">That is not a valid address. An address starts with "bapi" and has 44 characters in total.</p>`
      : `<p class="form-error">No one has the name "${esc(text)}".</p>`;
    return;
  }
  try {
    const found = await api(`/balance/${address}`, { retries: 1 });
    out.innerHTML = `<div class="row"><span>Balance <b>${bapi(found.balance)}</b></span><span class="muted">·</span><span>Payments sent <b>${num(found.nonce)}</b></span>${address === state.wallet?.address ? `<span class="badge">This is you</span>` : ""}</div>
      <p class="muted small" style="margin-top: 6px">${state.names.get(address) ? `${esc(state.names.get(address))} · ` : ""}<span class="mono">${esc(address)}</span></p>`;
  } catch (error) {
    out.innerHTML = `<p class="form-error">${esc(error.message)}</p>`;
  }
}
