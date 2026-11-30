// Page shell: navigation, the wallet chip, the "next step" hint and word tooltips.
import { loadWallet, myName, NAME_RULE, pendingCount, refresh, registerName, startPolling, state, subscribe } from "./store.js";
import { mining, onMining } from "./mining.js";
import { bapi, esc, GLOSSARY } from "./ui.js";
import * as mine from "./views/mine.js";
import * as explorer from "./views/explorer.js";
import * as send from "./views/send.js";
import * as wallet from "./views/wallet.js";
import * as learn from "./views/learn.js";

const VIEWS = { mine, explorer, send, wallet, learn };
const TITLES = { mine: "Mine", explorer: "Explorer", send: "Send", wallet: "Wallet", learn: "Learn" };
const main = document.getElementById("main");
let current = null; // { name, view, cleanup }

function route() {
  const [name, query] = location.hash.replace(/^#/, "").split("?");
  return { name: VIEWS[name] ? name : "mine", query: new URLSearchParams(query || "") };
}

function show() {
  const { name, query } = route();
  if (current && current.cleanup) current.cleanup();
  for (const a of document.querySelectorAll(".tabs a")) {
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
  const label = mining.running ? "Mining…" : state.balance ? bapi(state.balance.balance) : state.online === false ? "Offline" : "…";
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
  } else if (state.info && !myName() && name !== "wallet") {
    html = `<span><strong>First step:</strong> choose a name so people can pay you by name.</span>
      <form class="namebox" data-action="name">
        <input class="input" name="name" placeholder="e.g. ella" autocomplete="off" spellcheck="false" maxlength="20" aria-label="Your name">
        <button class="btn btn-sm btn-primary">Save name</button>
        <span class="form-error small" data-name-error></span>
      </form>`;
  } else if (state.balance && state.balance.balance === 0 && pendingCount() === 0) {
    html = name === "mine" ? "" : `<span><strong>Next step:</strong> mine your first block to receive 3 BAPI.</span>
      <a class="btn btn-sm" href="#mine">Go to Mine</a>`;
  } else if (pendingCount() > 0) {
    html = name === "mine" ? "" : `<span><strong>Next step:</strong> your payment is waiting. It becomes final when the next block is mined.</span>
      <a class="btn btn-sm" href="#mine?start=1">Mine a block now</a>`;
  } else if (state.balance && name === "mine" && mining.results.length) {
    html = `<span><strong>Next step:</strong> send some BAPI to someone, or look inside the chain.</span>
      <a class="btn btn-sm" href="#send">Send</a><a class="btn btn-sm" href="#explorer">Explorer</a>`;
  }
  const input = box.querySelector("input[name=name]");
  const focused = input && document.activeElement === input;
  if (input && html.includes('data-action="name"')) return; // keep the form the person may be typing in
  box.hidden = !html;
  box.innerHTML = html ? `<div class="nextstep-inner${warn ? " warn" : ""}">${html}</div>` : "";
  const fresh = box.querySelector("input[name=name]");
  if (fresh) {
    fresh.value = nameDraft;
    if (focused) fresh.focus();
  }
}

let nameDraft = "";
document.getElementById("nextstep").addEventListener("input", (e) => {
  if (e.target.name === "name") nameDraft = e.target.value;
});
document.getElementById("nextstep").addEventListener("submit", async (e) => {
  const form = e.target.closest("[data-action=name]");
  if (!form) return;
  e.preventDefault();
  const out = form.querySelector("[data-name-error]");
  const value = form.name.value.trim().toLowerCase();
  if (!NAME_RULE.test(value)) {
    out.textContent = "3 to 20 characters: lowercase letters, digits or _, starting with a letter.";
    return;
  }
  form.querySelector("button").disabled = true;
  try {
    await registerName(value);
    nameDraft = "";
  } catch (error) {
    out.textContent = error.message.replace(/^the name/, "The name");
    form.querySelector("button").disabled = false;
  }
});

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
  updateChrome();
  current?.view.update?.();
});
onMining((kind) => (kind === "start" || kind === "end" || kind === "found") && updateChrome());

(async function start() {
  await loadWallet();
  show();
  updateChrome();
  await refresh();
  startPolling(10000);
})();
