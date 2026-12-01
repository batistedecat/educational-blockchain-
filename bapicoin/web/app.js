// Page shell: navigation, the wallet chip, the "next step" hint and word tooltips.
import { isSetUp, loadWallet, markSetUp, myName, pendingCount, refresh, startPolling, state, subscribe } from "./store.js";
import { mining, onMining } from "./mining.js";
import { bapi, esc, GLOSSARY } from "./ui.js";
import * as mine from "./views/mine.js";
import * as explorer from "./views/explorer.js";
import * as send from "./views/send.js";
import * as wallet from "./views/wallet.js";
import * as learn from "./views/learn.js";
import * as welcome from "./views/welcome.js";

const VIEWS = { welcome, mine, explorer, send, wallet, learn };
const TITLES = { welcome: "Make your wallet", mine: "Mine", explorer: "Blockchain", send: "Send", wallet: "Wallet", learn: "Learn" };
// Pages that work before someone has a wallet. Everything else starts at the
// welcome page until a wallet with a name exists.
const OPEN = new Set(["welcome", "explorer", "learn"]);
const main = document.getElementById("main");
let current = null; // { name, view, cleanup }

function route() {
  const [hash, query] = location.hash.replace(/^#/, "").split("?");
  let name = VIEWS[hash] ? hash : "mine";
  const ready = isSetUp();
  if (!ready && !OPEN.has(name)) name = "welcome";
  if (ready && name === "welcome") name = "mine";
  return { name, query: new URLSearchParams(query || "") };
}

let wasSetUp = null;

function show() {
  const { name, query } = route();
  if (current && current.cleanup) current.cleanup();
  wasSetUp = isSetUp();
  document.body.classList.toggle("setup", !wasSetUp);
  for (const a of document.querySelectorAll(".tabs a, #chain-btn")) {
    a.toggleAttribute("aria-current", a.dataset.route === name);
    if (a.dataset.route === name) a.setAttribute("aria-current", "page");
  }
  document.title = `${TITLES[name]} · BapiCoin`;
  main.innerHTML = "";
  const view = VIEWS[name];
  current = { name, view, cleanup: view.render(main, { query }) };
  updateChrome();
  hideTip();
  window.scrollTo({ top: 0 });
}

// ------------------------------------------------------------ header

function updateChrome() {
  const dot = document.getElementById("status-dot");
  dot.className = "status-dot" + (state.online === true ? " online" : state.online === false ? " offline" : "");
  dot.title = state.online ? "Connected to the network" : state.online === false ? "Cannot reach the network" : "Connecting";
  const chip = document.getElementById("chip-balance");
  const label = !state.wallet ? "" : mining.running ? "Mining…" : state.balance ? bapi(state.balance.balance) : state.online === false ? "Offline" : "…";
  chip.textContent = myName() ? `${myName()} · ${label}` : label;
  document.getElementById("footer-node").textContent = state.info
    ? `Connected · ${state.info.network} · node ${state.info.version}`
    : state.online === false ? "Cannot reach the network" : "Connecting";
  updateNextStep();
}

function updateNextStep() {
  const box = document.getElementById("nextstep");
  const { name } = route();
  let html = "";
  let warn = false;
  if (state.online === null) {
    html = `<span>Connecting to the network. An idle server can take up to a minute to wake up.</span>`;
  } else if (state.online === false) {
    warn = true;
    html = `<span><strong>Cannot reach the network</strong> (${esc(state.error)}). The Learn section still works.</span>
      <button class="btn btn-sm" data-action="retry">Try again</button>`;
  } else if (mining.running) {
    html = "";
  } else if (name === "welcome" || !isSetUp()) {
    html = "";
  } else if (state.balance && state.balance.balance === 0 && pendingCount() === 0) {
    html = name === "mine" ? "" : `<span><strong>Next step:</strong> mine your first block to receive 3 BAPI.</span>
      <a class="btn btn-sm" href="#mine">Go to Mine</a>`;
  } else if (pendingCount() > 0) {
    html = name === "mine" ? "" : `<span><strong>Next step:</strong> your payment is waiting. It becomes final when the next block is mined.</span>
      <a class="btn btn-sm" href="#mine?start=1">Mine a block now</a>`;
  } else if (state.balance && name === "mine" && mining.results.length) {
    html = `<span><strong>Next step:</strong> send some BAPI to someone by name.</span>
      <a class="btn btn-sm" href="#send">Send</a>`;
  }
  box.hidden = !html;
  box.innerHTML = html ? `<div class="nextstep-inner${warn ? " warn" : ""}">${html}</div>` : "";
}

document.getElementById("nextstep").addEventListener("click", (e) => {
  if (e.target.closest("[data-action=retry]")) {
    state.online = null;
    updateChrome();
    refresh();
  }
});

// ------------------------------------------------------------ word tooltips

const tip = document.getElementById("tip");
let tipFor = null;

function showTip(el) {
  if (el.classList.contains("repeat")) return;
  const entry = GLOSSARY[el.dataset.term];
  if (!entry) return;
  tipFor = el;
  tip.innerHTML = `<b>${esc(entry[0])}</b>${esc(entry[1])}`;
  tip.hidden = false;
  const r = el.getBoundingClientRect();
  const w = tip.offsetWidth;
  const h = tip.offsetHeight;
  let left = Math.min(Math.max(8, r.left + r.width / 2 - w / 2), window.innerWidth - w - 8);
  let top = r.top - h - 8;
  if (top < 64) top = r.bottom + 8;
  tip.style.left = `${left}px`;
  tip.style.top = `${top}px`;
}
function hideTip() {
  tip.hidden = true;
  tipFor = null;
}
document.addEventListener("mouseover", (e) => {
  const el = e.target.closest(".term");
  if (el) showTip(el);
  else if (tipFor) hideTip();
});
document.addEventListener("focusin", (e) => {
  const el = e.target.closest(".term");
  if (el) showTip(el);
});
document.addEventListener("focusout", (e) => e.target.closest(".term") && hideTip());
document.addEventListener("click", (e) => {
  const el = e.target.closest(".term");
  if (el) (tipFor === el ? hideTip() : showTip(el));
});
window.addEventListener("scroll", () => tipFor && hideTip(), { passive: true });

// A word with an explanation is underlined only the first time it appears on
// a page; later copies read as plain text.
function markRepeatedTerms() {
  const seen = new Set();
  for (const el of main.querySelectorAll(".term")) {
    const key = el.dataset.term;
    el.classList.toggle("repeat", seen.has(key));
    if (el.classList.contains("repeat")) el.removeAttribute("tabindex");
    else el.setAttribute("tabindex", "0");
    seen.add(key);
  }
}
let termFrame = 0;
new MutationObserver(() => {
  if (!termFrame) termFrame = requestAnimationFrame(() => ((termFrame = 0), markRepeatedTerms()));
}).observe(main, { childList: true, subtree: true });

// Hovering a fingerprint highlights it everywhere it appears (for example as
// one block's fingerprint and as the next block's "previous").
document.addEventListener("mouseover", (e) => {
  const chip = e.target.closest(".fp[data-hash]");
  const hash = chip ? chip.dataset.hash : null;
  for (const el of document.querySelectorAll(".fp.hi")) if (el.dataset.hash !== hash) el.classList.remove("hi");
  for (const el of document.querySelectorAll(".link.hi")) el.classList.remove("hi");
  if (!hash) return;
  for (const el of document.querySelectorAll(`.fp[data-hash="${hash}"]`)) el.classList.add("hi");
  const card = chip.closest(".blk");
  if (card) {
    const link = card.previousElementSibling?.classList.contains("link") ? card.previousElementSibling : null;
    const next = card.nextElementSibling?.classList.contains("link") ? card.nextElementSibling : null;
    const isPrev = chip.closest(".blk-row")?.firstElementChild?.textContent === "Previous";
    (isPrev ? link : next)?.classList.add("hi");
  }
});

// ------------------------------------------------------------ start

window.addEventListener("hashchange", show);
subscribe(() => {
  // The list of names arrived and shows this wallet's name (or it lost it):
  // move between the welcome page and the app.
  if (isSetUp() !== wasSetUp) {
    if (isSetUp()) markSetUp();
    return show();
  }
  updateChrome();
  current?.view.update?.();
});
onMining((kind) => (kind === "start" || kind === "end" || kind === "found") && updateChrome());

(async function start() {
  await loadWallet();
  // A returning visitor whose name is not yet known here: wait for the list
  // of names so the welcome page does not flash up for them.
  if (state.wallet && !isSetUp()) await refresh();
  show();
  updateChrome();
  await refresh();
  startPolling(10000);
})();
