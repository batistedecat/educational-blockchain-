// Mine: the wallet on the side, the computer's guesses as they happen, and
// after a success the three steps: solution found, block mined, sent to the
// network.
import { pendingCount, state, myName } from "../store.js";
import { mining, onMining, startMining, stopMining } from "../mining.js";
import { threadCount } from "../miner.js";
import { targetHex } from "../sha256.js";
import { bapi, compact, copyText, esc, fp, hashGrouped, leadingZeros, num, term } from "../ui.js";

const LOG_LINES = 12;
const CHECK = `<svg viewBox="0 0 12 12" aria-hidden="true"><path d="M2.5 6.2 5 8.6l4.6-5"/></svg>`;
const CROSS = `<svg viewBox="0 0 12 12" aria-hidden="true"><path d="M3 3l6 6M9 3 3 9"/></svg>`;

let root = null;
let count = 1;
let log = []; // [nonce, hash], newest first
let frame = 0;
let showKey = false;
let isNew = false;

export function render(el, { query }) {
  root = el;
  log = [];
  showKey = false;
  try {
    isNew = sessionStorage.getItem("bapicoin.new") === "1";
    sessionStorage.removeItem("bapicoin.new");
  } catch {
    isNew = false;
  }
  el.innerHTML = `
    <div class="mine-layout">
      <aside class="side" id="side" aria-label="Your wallet"></aside>

      <section class="mine-main">
        <div class="page-head">
          <h1>Mine</h1>
          <p>Your computer guesses numbers until one gives the block a ${term("hash", "fingerprint")} below the ${term("target", "target")}. The first computer to find one adds the block and earns 3 BAPI.</p>
        </div>

        <div class="mine-controls">
          <button class="btn btn-primary btn-lg" id="go">Start mining</button>
          <div class="row">
            <span class="muted small" id="count-label">Blocks</span>
            <div class="seg" role="group" aria-labelledby="count-label" id="count">
              ${[1, 3, 5, 10].map((n) => `<button type="button" data-n="${n}" aria-pressed="${n === count}">${n}</button>`).join("")}
            </div>
          </div>
        </div>
        <p class="muted small" id="expect"></p>
        <p class="small" id="pending-note" hidden></p>
        <p class="form-error" id="mine-error" hidden></p>
        <p class="muted small" id="mine-notice" hidden></p>

        <ol class="outcome" id="outcome" hidden aria-live="polite"></ol>

        <div class="box work" id="work">
          <div class="work-head">
            <h2 id="w-title">Next block</h2>
            <span class="state" id="w-state">Waiting to start</span>
          </div>
          <div class="work-meta" id="w-meta"></div>
          <div class="compare">
            <div class="compare-row"><span>${term("target", "Must be below")}</span><span id="w-target" class="hash-full"></span></div>
            <div class="compare-row"><span>Latest guess</span><span id="w-hash" class="hash-full muted">appears when mining starts</span></div>
          </div>
          <div class="attempts">
            <div class="attempts-head">
              <span>Attempts <span class="muted">· newest first</span></span>
              <span class="muted" id="w-stats"></span>
            </div>
            <div class="attempts-log" id="log" aria-hidden="true"></div>
            <div class="meter" aria-hidden="true"><div id="meter"></div></div>
            <p class="muted small" id="meter-label"></p>
          </div>
        </div>

        <div id="results-panel" class="section" hidden>
          <h3>Mined in this session</h3>
          <div class="results" id="results"></div>
        </div>
      </section>
    </div>`;

  el.querySelector("#count").addEventListener("click", (e) => {
    const b = e.target.closest("button[data-n]");
    if (!b || mining.running) return;
    count = Number(b.dataset.n);
    for (const x of el.querySelectorAll("#count button")) x.setAttribute("aria-pressed", x === b);
  });
  el.querySelector("#go").addEventListener("click", () => (mining.running ? stopMining() : startMining(count)));
  el.querySelector("#side").addEventListener("click", onSideClick);

  const off = onMining(onEvent);
  paintAll();

  const auto = Number(query.get("start"));
  if (auto && !mining.running) {
    history.replaceState(null, "", "#mine");
    count = [1, 3, 5, 10].includes(auto) ? auto : 1;
    for (const x of el.querySelectorAll("#count button")) x.setAttribute("aria-pressed", Number(x.dataset.n) === count);
    startMining(count);
  }
  return () => {
    off();
    cancelAnimationFrame(frame);
    frame = 0;
    root = null;
  };
}

export function update() {
  if (!root) return;
  paintSide();
  paintIdle();
}

function onEvent(kind) {
  if (!root) return;
  if (kind === "progress") {
    if (mining.nonce !== null) {
      log.unshift([mining.nonce, mining.hash]);
      log.length = Math.min(log.length, LOG_LINES);
    }
    if (!frame) frame = requestAnimationFrame(() => ((frame = 0), paintProgress()));
    return;
  }
  if (kind === "start" || (kind === "phase" && mining.phase === "collect")) log = [];
  paintAll();
  if (kind === "stage" && mining.stage === "found") {
    const box = root.querySelector("#outcome");
    const r = box.getBoundingClientRect();
    if (r.top < 70 || r.bottom > window.innerHeight) box.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }
}

function paintAll() {
  paintSide();
  paintButton();
  paintBlock();
  paintProgress();
  paintOutcome();
  paintResults();
  paintIdle();
}

// ------------------------------------------------------------ wallet side panel

function paintSide() {
  const side = root.querySelector("#side");
  const w = state.wallet;
  if (!w) return;
  const b = state.balance;
  const waiting = pendingCount();
  side.innerHTML = `
    <h2 class="side-title">Your wallet</h2>
    <div class="side-name">${esc(myName() || "No name yet")}</div>

    <div class="side-item side-balance">
      <div class="side-label">Balance</div>
      <div class="balance">${b ? bapi(b.balance) : "…"}</div>
      ${waiting ? `<div class="small" style="color: var(--accent)">${waiting} payment${waiting > 1 ? "s" : ""} waiting to be mined</div>` : ""}
    </div>

    <div class="side-item">
      <div class="side-label">${term("address", "Address")}</div>
      <div class="hash-full side-code">${esc(w.address)}</div>
      <button class="btn-link small copy" data-act="copy">Copy address</button>
    </div>

    <div class="side-item side-key">
      <div class="side-label">${term("privatekey", "Private key")}</div>
      <div class="hash-full side-code${showKey ? "" : " muted"}">${showKey ? esc(w.privateKey) : "•".repeat(24)}</div>
      <button class="btn-link small" data-act="key">${showKey ? "Hide" : "Show"}</button>
      <p class="muted small">Never share it. Whoever has it controls the coins.</p>
    </div>

    ${isNew ? `<p class="small side-note">Your wallet was made in this browser. Download a copy from <a href="#wallet">Wallet</a> to keep it safe.</p>` : ""}

    <div class="side-links">
      <a href="#send">Send BAPI</a>
      <a href="#wallet">Wallet details</a>
    </div>`;
}

function onSideClick(e) {
  const act = e.target.closest("[data-act]")?.dataset.act;
  if (act === "copy") copyText(e.target, state.wallet.address);
  if (act === "key") {
    showKey = !showKey;
    paintSide();
  }
}

// ------------------------------------------------------------ controls

function paintButton() {
  const go = root.querySelector("#go");
  go.textContent = mining.running ? "Stop" : mining.results.length ? "Mine again" : "Start mining";
  go.classList.toggle("btn-primary", !mining.running);
  for (const x of root.querySelectorAll("#count button")) x.disabled = mining.running;
  const err = root.querySelector("#mine-error");
  err.hidden = !mining.error || mining.running;
  err.textContent = mining.error || "";
  const notice = root.querySelector("#mine-notice");
  notice.hidden = !mining.notice;
  notice.textContent = mining.notice || "";
}

function paintIdle() {
  if (!root || !state.info) return;
  const threads = threadCount();
  root.querySelector("#expect").textContent = mining.running
    ? mining.total > 1
      ? `Block ${mining.current} of ${mining.total}.`
      : ""
    : `About ${num(state.info.difficulty)} guesses per block, on ${threads} thread${threads > 1 ? "s" : ""}. Usually a few seconds.`;
  const waiting = pendingCount();
  const note = root.querySelector("#pending-note");
  note.hidden = !waiting || mining.running;
  note.textContent = waiting ? `Your payment${waiting > 1 ? "s are" : " is"} waiting. Mining the next block makes ${waiting > 1 ? "them" : "it"} final.` : "";
  if (!mining.running && !mining.found) paintBlock();
}

// ------------------------------------------------------------ the block being mined

function currentBlock() {
  if (mining.found && (mining.phase === "share" || !mining.running)) return mining.found;
  return mining.running ? mining.template : null;
}

function paintBlock() {
  const block = currentBlock();
  const title = root.querySelector("#w-title");
  const meta = root.querySelector("#w-meta");
  const st = root.querySelector("#w-state");
  if (block) {
    const payments = block.transactions.length - 1;
    title.textContent = `Block ${num(block.index)}`;
    meta.innerHTML = metaHtml(block.previous_hash, `1 reward${payments ? ` + ${payments} payment${payments > 1 ? "s" : ""}` : ""}`, block.difficulty);
    root.querySelector("#w-target").innerHTML = hashGrouped(targetHex(block.difficulty));
  } else if (state.info) {
    title.textContent = `Block ${num(state.info.height + 1)}`;
    meta.innerHTML = metaHtml(state.info.tip, `1 reward${state.info.mempool_size ? ` + up to ${state.info.mempool_size} waiting` : ""}`, state.info.difficulty);
    root.querySelector("#w-target").innerHTML = hashGrouped(targetHex(state.info.difficulty));
  }
  const solved = !!mining.found && (mining.phase === "share" || !mining.running);
  const live = (text) => `<span class="pulse"></span>${text}`;
  if (mining.running && mining.phase === "collect") st.innerHTML = live("Collecting payments");
  else if (mining.running && mining.phase === "build") st.innerHTML = live("Building the block");
  else if (mining.running && mining.phase === "guess") st.innerHTML = live("Guessing");
  else if (solved && mining.stage === "refused") st.textContent = "Not added";
  else if (solved) st.textContent = "Solved";
  else st.textContent = "Waiting to start";
  st.classList.toggle("ok", solved && mining.stage !== "refused");
}

function metaHtml(previous, payments, difficulty) {
  return `
    <span><span class="muted">${term("previous", "Previous")}</span> ${fp(previous, 12)}</span>
    <span><span class="muted">Holds</span> ${payments}</span>
    <span><span class="muted">${term("difficulty", "Difficulty")}</span> ${num(difficulty)}</span>`;
}

function paintProgress() {
  if (!root) return;
  const block = currentBlock();
  const guessing = mining.running && mining.phase === "guess";
  const solved = !!mining.found && (mining.phase === "share" || !mining.running);
  const seconds = guessing ? (performance.now() - mining.started) / 1000 : mining.seconds || 0;

  root.querySelector("#w-stats").textContent =
    mining.tried || guessing
      ? `${compact(mining.tried)} guesses · ${compact(Math.round(mining.rate))} per second · ${seconds.toFixed(1)} s`
      : "";

  const difficulty = block ? block.difficulty : state.info?.difficulty || 1;
  const ratio = mining.tried / difficulty;
  root.querySelector("#meter").style.width = `${Math.min(100, ratio * 100)}%`;
  root.querySelector("#meter-label").textContent =
    mining.tried === 0
      ? "The bar compares your guesses with the average needed."
      : ratio <= 1
        ? `${Math.round(ratio * 100)}% of the average number of guesses.`
        : `${ratio.toFixed(1)} times the average. Every guess has the same small chance, so some blocks take longer.`;

  const hashEl = root.querySelector("#w-hash");
  if (mining.hash && (guessing || solved)) {
    hashEl.classList.remove("muted");
    hashEl.innerHTML = hashGrouped(mining.hash);
    hashEl.classList.toggle("win", solved);
  } else {
    hashEl.classList.add("muted");
    hashEl.classList.remove("win");
    hashEl.textContent = "appears when mining starts";
  }

  const target = targetHex(difficulty);
  const need = leadingZeros(target);
  const rows = (guessing || solved ? log : []).map(
    ([n, h]) => `<div><span class="n">${num(n)}</span><span class="h">${zeroed(h)}</span><span class="v">too high</span></div>`,
  );
  if (solved && mining.hash) {
    rows.unshift(`<div class="win"><span class="n">${num(mining.nonce)}</span><span class="h">${zeroed(mining.hash)}</span><span class="v">below target</span></div>`);
  }
  const list = root.querySelector("#log");
  list.innerHTML = rows.length
    ? rows.slice(0, LOG_LINES).join("")
    : `<p class="muted">Each line will be one guess: the number tried and the fingerprint it gives. A fingerprint needs ${need} leading zeros or more to win.</p>`;
}

function zeroed(hash) {
  const z = leadingZeros(hash);
  return `<span class="z">${hash.slice(0, z)}</span>${esc(hash.slice(z))}`;
}

// ------------------------------------------------------------ after a solution

// How many of the three steps are done at each stage; "sending" also marks
// the third step as in progress.
const DONE = { found: 1, mined: 2, sending: 2, sent: 3, refused: 2 };

function paintOutcome() {
  const box = root.querySelector("#outcome");
  const o = mining.outcome;
  if (!o || !mining.stage) {
    box.hidden = true;
    return;
  }
  box.hidden = false;
  const done = DONE[mining.stage];
  const step = (i) => (i < done ? "ok" : i === 2 && mining.stage === "refused" ? "bad" : i === 2 && mining.stage === "sending" ? "now" : "todo");
  const sendState = step(2);
  const items = [
    [
      "Solution found",
      `Guess ${num(o.nonce)} gives a fingerprint that starts with ${leadingZeros(o.hash)} zeros, below the target. Found after ${num(o.tried)} guesses in ${o.seconds.toFixed(1)} s.`,
    ],
    [
      "Block mined",
      `Block ${num(o.index)} is sealed with that number. It pays ${bapi(o.reward)} to ${esc(myName() || "you")}${o.payments ? ` and makes ${o.payments} payment${o.payments > 1 ? "s" : ""} final` : ""}.`,
    ],
    [
      "Sent to the network",
      sendState === "ok"
        ? `The network checked the block and added it to the chain. <a href="#explorer?block=${o.index}">View block ${num(o.index)} in the blockchain</a>`
        : sendState === "bad"
          ? esc(mining.error || mining.notice || "The network did not add this block.")
          : sendState === "now"
            ? "Sending the block so every computer can check it with one calculation."
            : "Every computer checks it with one calculation.",
    ],
  ];
  box.innerHTML = items
    .map(([title, text], i) => {
      const s = step(i);
      const mark = s === "ok" ? `<span class="mark ok reveal">${CHECK}</span>` : s === "bad" ? `<span class="mark bad reveal">${CROSS}</span>` : s === "now" ? `<span class="mark pending"></span>` : `<span class="mark"></span>`;
      return `<li class="${s}">${mark}<div><b>${title}</b><p>${text}</p></div></li>`;
    })
    .join("");
}

function paintResults() {
  const panel = root.querySelector("#results-panel");
  panel.hidden = !mining.results.length;
  root.querySelector("#results").innerHTML = mining.results
    .map(
      (r) => `<div class="result-line">
        <a href="#explorer?block=${r.index}">Block ${num(r.index)}</a>
        <span class="muted">${num(r.tried)} guesses in ${r.seconds.toFixed(1)} s${r.payments ? `, ${r.payments} payment${r.payments > 1 ? "s" : ""} made final` : ""}</span>
        <span>+${bapi(r.reward)}</span>
      </div>`,
    )
    .join("");
}
