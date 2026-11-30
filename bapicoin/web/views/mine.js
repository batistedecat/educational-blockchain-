// Mine: one click to mine blocks, with the guessing shown as it happens.
import { api, state } from "../store.js";
import { mining, onMining, startMining, stopMining } from "../mining.js";
import { threadCount } from "../miner.js";
import { targetHex } from "../sha256.js";
import { bapi, chainHtml, compact, esc, fp, hashGrouped, num, term, when } from "../ui.js";

const STEPS = [
  ["collect", "Collect payments", "Take the waiting payments, plus a reward of 3 BAPI for you."],
  ["build", "Build the block", "Add the previous block's fingerprint, the time and an empty slot for the guess."],
  ["guess", "Guess", "Try number after number until the fingerprint is below the target."],
  ["share", "Share it", "Send the block to the network. Every computer checks it with one calculation."],
];

let root = null;
let count = 1;
let recent = [];
let chainBlocks = [];
let frame = 0;

export function render(el, { query }) {
  root = el;
  recent = [];
  el.innerHTML = `
    <div class="page-head">
      <h1>Mine</h1>
      <p>${term("mining", "Mining")} is how new ${term("block", "blocks")} are added to the chain. To add a block,
      a computer must win a guessing game: find a number that gives the block a ${term("hash", "fingerprint")}
      starting with enough zeros. Whoever finds it first earns 3 BAPI plus the ${term("fee", "tips")} in that block.</p>
    </div>

    <div class="grid-2">
      <div class="panel">
        <div class="panel-title">Mine a block</div>
        <div class="row" style="justify-content: space-between">
          <span class="muted small">How many blocks?</span>
          <div class="seg" role="group" aria-label="How many blocks" id="count">
            ${[1, 3, 5, 10].map((n) => `<button type="button" data-n="${n}" aria-pressed="${n === count}">${n}</button>`).join("")}
          </div>
        </div>
        <div class="mine-controls">
          <button class="btn btn-primary btn-lg" id="go" style="flex: 1">Start mining</button>
        </div>
        <p class="muted small" id="expect" style="margin-top: 10px"></p>

        <div class="stats" style="margin-top: 18px; grid-template-columns: repeat(3, minmax(0, 1fr))">
          <div class="stat"><div class="stat-label">Guesses</div><div class="stat-value" id="s-tried">0</div></div>
          <div class="stat"><div class="stat-label">Per second</div><div class="stat-value" id="s-rate">0</div></div>
          <div class="stat"><div class="stat-label">Time</div><div class="stat-value" id="s-time">0.0 s</div></div>
        </div>
        <div class="meter" aria-hidden="true"><div id="meter"></div></div>
        <p class="muted small" id="meter-label" style="margin-top: 6px">Compared with the average number of guesses needed.</p>

        <ol class="process" id="process">
          ${STEPS.map(([key, title, text]) => `<li data-step="${key}"><div><b>${title}</b><span>${text}</span></div></li>`).join("")}
        </ol>
        <p class="form-error" id="mine-error" hidden style="margin-top: 14px"></p>
        <p class="muted small" id="mine-notice" hidden style="margin-top: 14px"></p>
      </div>

      <div class="stack">
        <div class="panel candidate" id="candidate">
          <div class="candidate-head">
            <h2 id="c-title">Next block</h2>
            <span class="state" id="c-state">Waiting to start</span>
          </div>
          <div class="fields">
            <div>${term("previous", "Previous")}</div><div class="val" id="c-prev"></div>
            <div>Payments</div><div class="val" id="c-txs"></div>
            <div>Time</div><div class="val" id="c-time"></div>
            <div>${term("difficulty", "Difficulty")}</div><div class="val" id="c-diff"></div>
            <div>${term("nonce", "Guess (nonce)")}</div><div><span class="nonce" id="c-nonce">–</span></div>
          </div>
          <div class="compare">
            <div class="compare-row"><span>${term("target", "Must be below")}</span><span id="c-target" class="hash-full"></span></div>
            <div class="compare-row"><span>${term("hash", "Fingerprint")}</span><span id="c-hash" class="hash-full muted">appears when guessing starts</span></div>
            <div class="verdict bad" id="c-verdict"></div>
            <div class="guesses" id="guesses" aria-hidden="true"></div>
          </div>
        </div>
        <div class="panel" id="results-panel" hidden>
          <div class="panel-title">This session</div>
          <div class="results" id="results"></div>
        </div>
      </div>
    </div>

    <section class="section">
      <div class="section-head">
        <h2>The chain</h2>
        <p>Each block points to the fingerprint of the block before it. Hover a fingerprint to see the link.</p>
      </div>
      <div class="chain-scroll" id="chain-scroll"><div class="chain" id="chain"></div></div>
      <p class="muted small"><a href="#explorer">Open the explorer</a> to look inside every block.</p>
    </section>`;

  el.querySelector("#count").addEventListener("click", (e) => {
    const b = e.target.closest("button[data-n]");
    if (!b || mining.running) return;
    count = Number(b.dataset.n);
    for (const x of el.querySelectorAll("#count button")) x.setAttribute("aria-pressed", x === b);
  });
  el.querySelector("#go").addEventListener("click", () => (mining.running ? stopMining() : startMining(count)));
  el.querySelector("#chain").addEventListener("click", (e) => {
    const card = e.target.closest(".blk");
    if (card) location.hash = `#explorer?block=${card.dataset.index}`;
  });

  const off = onMining(onEvent);
  paintAll();
  loadChain();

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
    root = null;
  };
}

export function update() {
  if (!root) return;
  paintIdle();
  if (state.info && (!chainBlocks.length || chainBlocks[chainBlocks.length - 1].index !== state.info.height)) loadChain();
}

async function loadChain(enterIndex) {
  if (!state.info) return;
  try {
    const start = Math.max(0, state.info.height - 5);
    const data = await api(`/blocks?start=${start}&limit=6`, { retries: 1 });
    if (!root) return;
    chainBlocks = data.blocks;
    const chain = root.querySelector("#chain");
    chain.innerHTML = chainHtml(chainBlocks, { mineAddress: state.wallet?.address, enterIndex });
    const scroll = root.querySelector("#chain-scroll");
    scroll.scrollLeft = scroll.scrollWidth;
  } catch {
    /* the header shows connection problems */
  }
}

function onEvent(kind) {
  if (!root) return;
  if (kind === "progress") {
    if (mining.nonce !== null) {
      recent.unshift([mining.tried, mining.hash]);
      recent.length = Math.min(recent.length, 6);
    }
    if (!frame) frame = requestAnimationFrame(() => ((frame = 0), paintProgress()));
    return;
  }
  if (kind === "start" || (kind === "phase" && mining.phase === "collect")) recent = [];
  if (kind === "found") {
    const last = mining.results[mining.results.length - 1];
    loadChain(last ? last.index : undefined);
  }
  paintAll();
}

function paintAll() {
  paintButton();
  paintSteps();
  paintCandidate();
  paintProgress();
  paintResults();
  paintIdle();
}

function paintButton() {
  const go = root.querySelector("#go");
  go.textContent = mining.running ? "Stop" : "Start mining";
  go.classList.toggle("btn-primary", !mining.running);
  for (const x of root.querySelectorAll("#count button")) x.disabled = mining.running;
  const err = root.querySelector("#mine-error");
  err.hidden = !mining.error || mining.running;
  err.textContent = mining.error || "";
  const notice = root.querySelector("#mine-notice");
  notice.hidden = !mining.notice;
  notice.textContent = mining.notice || "";
}

function paintSteps() {
  const order = STEPS.map((s) => s[0]);
  const at = order.indexOf(mining.phase);
  for (const li of root.querySelectorAll("#process li")) {
    const i = order.indexOf(li.dataset.step);
    li.classList.toggle("active", mining.running && i === at);
    li.classList.toggle("done", mining.running && i < at);
  }
}

function paintIdle() {
  if (!root || !state.info) return;
  const threads = threadCount();
  root.querySelector("#expect").innerHTML =
    `One block takes about <b>${num(state.info.difficulty)}</b> guesses on average. ` +
    `Your browser guesses on ${threads} thread${threads > 1 ? "s" : ""}, so this usually takes a few seconds.`;
  if (!mining.running && !mining.found) paintCandidate();
}

function paintCandidate() {
  const t = mining.running ? mining.template : null;
  const box = root.querySelector("#candidate");
  const found = mining.phase === "share" || (!mining.running && mining.found);
  const block = mining.phase === "share" ? mining.found : !mining.running && mining.found ? mining.found : t;
  box.classList.toggle("found", !!found);
  const title = root.querySelector("#c-title");
  const st = root.querySelector("#c-state");
  if (block) {
    title.textContent = `Block ${num(block.index)}`;
    const payments = block.transactions.length - 1;
    root.querySelector("#c-prev").innerHTML = fp(block.previous_hash, 16);
    root.querySelector("#c-txs").innerHTML = `1 reward${payments ? ` + ${payments} payment${payments > 1 ? "s" : ""}` : ""} &nbsp;${fp(block.merkle_root, 10, "plain")}`;
    root.querySelector("#c-time").textContent = when(block.timestamp);
    root.querySelector("#c-diff").textContent = `${num(block.difficulty)} guesses on average`;
    root.querySelector("#c-target").innerHTML = hashGrouped(targetHex(block.difficulty));
  } else if (state.info) {
    title.textContent = `Block ${num(state.info.height + 1)}`;
    root.querySelector("#c-prev").innerHTML = fp(state.info.tip, 16);
    root.querySelector("#c-txs").innerHTML = `1 reward${state.info.mempool_size ? ` + up to ${state.info.mempool_size} waiting` : ""}`;
    root.querySelector("#c-time").textContent = "set when mining starts";
    root.querySelector("#c-diff").textContent = `${num(state.info.difficulty)} guesses on average`;
    root.querySelector("#c-target").innerHTML = hashGrouped(targetHex(state.info.difficulty));
  }
  if (mining.running && mining.phase === "collect") st.innerHTML = `<span class="pulse"></span>Collecting payments`;
  else if (mining.running && mining.phase === "build") st.innerHTML = `<span class="pulse"></span>Building the block`;
  else if (mining.running && mining.phase === "guess") st.innerHTML = `<span class="pulse"></span>Guessing`;
  else if (mining.phase === "share") st.innerHTML = `<span class="pulse"></span>Sharing with the network`;
  else if (found) st.textContent = "Added to the chain";
  else st.textContent = "Waiting to start";
}

function paintProgress() {
  if (!root) return;
  const block = mining.found && (mining.phase === "share" || !mining.running) ? mining.found : mining.template;
  const guessing = mining.running && mining.phase === "guess";
  const solved = mining.phase === "share" || (!mining.running && mining.found);
  root.querySelector("#s-tried").textContent = compact(mining.tried);
  root.querySelector("#s-rate").textContent = compact(Math.round(mining.rate));
  const seconds = guessing ? (performance.now() - mining.started) / 1000 : mining.seconds || 0;
  root.querySelector("#s-time").textContent = `${seconds.toFixed(1)} s`;

  const difficulty = block ? block.difficulty : state.info?.difficulty || 1;
  const ratio = mining.tried / difficulty;
  root.querySelector("#meter").style.width = `${Math.min(100, ratio * 100)}%`;
  root.querySelector("#meter-label").textContent =
    mining.tried === 0
      ? "Compared with the average number of guesses needed."
      : ratio <= 1
        ? `${Math.round(ratio * 100)}% of the average number of guesses.`
        : `${ratio.toFixed(1)} times the average. Every guess has the same small chance, so some blocks take longer.`;

  const nonceEl = root.querySelector("#c-nonce");
  nonceEl.textContent = mining.nonce === null ? "–" : num(mining.nonce);
  const hashEl = root.querySelector("#c-hash");
  const verdict = root.querySelector("#c-verdict");
  if (mining.hash && (guessing || solved)) {
    hashEl.classList.remove("muted");
    hashEl.innerHTML = hashGrouped(mining.hash);
    verdict.className = `verdict ${solved ? "ok" : "bad"}`;
    verdict.textContent = solved
      ? `Below the target. Found after ${num(mining.tried)} guesses.`
      : "Above the target. Trying the next number.";
  } else {
    hashEl.classList.add("muted");
    hashEl.textContent = "appears when guessing starts";
    verdict.textContent = "";
  }
  const rows = recent.map(([n, h]) => `<div><span class="n">Guess ${num(n)}</span>${esc(h)}</div>`);
  if (solved && mining.hash) rows.unshift(`<div class="win"><span class="n">Guess ${num(mining.tried)}</span>${esc(mining.hash)}</div>`);
  root.querySelector("#guesses").innerHTML = guessing || solved ? rows.slice(0, 6).join("") : "";
}

function paintResults() {
  const panel = root.querySelector("#results-panel");
  panel.hidden = !mining.results.length;
  root.querySelector("#results").innerHTML = mining.results
    .map(
      (r) => `<div class="result-line">
        <span>Block ${num(r.index)}</span>
        <span class="muted">${num(r.tried)} guesses in ${r.seconds.toFixed(1)} s${r.payments ? `, ${r.payments} payment${r.payments > 1 ? "s" : ""} made final` : ""}</span>
        <span>+${bapi(r.reward)}</span>
      </div>`,
    )
    .join("");
}
