// Small shared helpers: formatting, fingerprints, the word list and the chain view.
import { state } from "./store.js";

export const COIN = 100_000_000;

export function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
}

/** Whole units -> "1.5" (same as format_amount in transaction.py). */
export function formatAmount(units) {
  const sign = units < 0 ? "-" : "";
  const abs = Math.abs(units);
  const whole = Math.floor(abs / COIN);
  const frac = String(abs % COIN).padStart(8, "0").replace(/0+$/, "");
  return sign + whole.toLocaleString("en-US") + (frac ? "." + frac : "");
}

export function bapi(units) {
  return `${formatAmount(units)} BAPI`;
}

/** "1.5" -> 150000000, without floating point rounding. Returns null if not valid. */
export function parseAmount(text) {
  const match = /^\s*(\d+)(?:[.,](\d{0,8}))?\s*$/.exec(String(text));
  if (!match) return null;
  const units = Number(match[1]) * COIN + Number((match[2] || "").padEnd(8, "0"));
  return Number.isSafeInteger(units) ? units : null;
}

export function num(n) {
  return Number(n).toLocaleString("en-US");
}

export function compact(n) {
  if (n >= 1e9) return (n / 1e9).toFixed(1).replace(/\.0$/, "") + "B";
  if (n >= 1e6) return (n / 1e6).toFixed(1).replace(/\.0$/, "") + "M";
  if (n >= 1e3) return (n / 1e3).toFixed(1).replace(/\.0$/, "") + "k";
  return String(n);
}

export function ago(timestamp) {
  const s = Math.max(0, Math.round(Date.now() / 1000 - timestamp));
  if (s < 60) return s < 5 ? "just now" : `${s} s ago`;
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  return `${Math.floor(s / 86400)} d ago`;
}

export function when(timestamp) {
  return new Date(timestamp * 1000).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "medium" });
}

export function short(text, n = 10) {
  return text && text.length > n ? text.slice(0, n) + "…" : text;
}

/** A stable colour for a fingerprint, so the same hash looks the same everywhere. */
export function fpColor(hash) {
  if (!hash) return "var(--line-2)";
  const tail = parseInt(hash.slice(-6), 16);
  return `hsl(${tail % 360} 42% 52%)`;
}

function zeros(hash, shown) {
  const lead = /^0*/.exec(shown)[0].length;
  return `<span class="z">${shown.slice(0, lead)}</span>${esc(shown.slice(lead))}`;
}

/** A short fingerprint chip. Hovering it highlights the same fingerprint everywhere. */
export function fp(hash, n = 12, extra = "") {
  if (!hash) return `<span class="fp plain">none</span>`;
  const shown = hash.length > n ? hash.slice(0, n) + "…" : hash;
  return `<code class="fp ${extra}" data-hash="${esc(hash)}" style="--fp:${fpColor(hash)}" title="${esc(hash)}"><span>${zeros(hash, shown)}</span></code>`;
}

export function hashFull(hash) {
  return `<span class="hash-full">${zeros(hash, hash)}</span>`;
}

/** The full hash in groups of 8, so a fingerprint and the target line up digit by digit. */
export function hashGrouped(hash) {
  const lead = /^0*/.exec(hash)[0].length;
  let out = "";
  for (let i = 0; i < hash.length; i++) {
    if (i && i % 8 === 0) out += " ";
    out += i < lead ? `<span class="z">${hash[i]}</span>` : hash[i];
  }
  return out;
}

export function leadingZeros(hash) {
  return /^0*/.exec(hash)[0].length;
}

/** How to show an address: "you", the owner's name, or a shortened address. */
export function who(address, { n = 14 } = {}) {
  if (!address) return "";
  if (state.wallet && address === state.wallet.address) return `<span class="who you">you</span>`;
  const name = state.names.get(address);
  if (name) return `<span class="who" title="${esc(address)}">${esc(name)}</span>`;
  return `<span class="mono small" title="${esc(address)}">${esc(short(address, n))}</span>`;
}

export function nameOrShort(address, n = 14) {
  if (state.wallet && address === state.wallet.address) return "you";
  return state.names.get(address) || short(address, n);
}

// ------------------------------------------------------------ word list

export const GLOSSARY = {
  block: ["Block", "A group of payments added to the chain at the same time."],
  blockchain: ["Blockchain", "The list of all blocks, each one linked to the one before it."],
  hash: ["Hash (fingerprint)", "A short code calculated from data. Any change to the data changes it completely."],
  mining: ["Mining", "Guessing numbers until a block's fingerprint is small enough, to add that block to the chain."],
  nonce: ["Nonce", "The number the miner changes with every guess."],
  difficulty: ["Difficulty", "How many guesses it takes on average to mine a block. It adjusts automatically."],
  reward: ["Mining reward", "The new coins a miner receives for adding a block. Currently 3 BAPI."],
  fee: ["Fee (tip)", "Extra coins you give the miner to include your payment."],
  mempool: ["Waiting payments (mempool)", "The waiting list of payments that are not yet in a block."],
  privatekey: ["Private key", "Your secret number. It controls your coins. Never share it."],
  publickey: ["Public key", "Calculated from the private key. Used by others to check your signatures."],
  address: ["Address", "A short code made from your public key. Share it to receive coins."],
  name: ["Name", "A short name linked to an address, so people can pay \"ella\" instead of a long code. The payment still goes to the address."],
  signature: ["Signature", "Proof, made with your private key, that you approved a payment."],
  node: ["Node", "A computer that keeps a copy of the chain and checks the rules."],
  merkle: ["Merkle root", "One fingerprint that sums up all the payments in a block."],
  consensus: ["Consensus", "How all nodes agree on one version of the chain."],
  target: ["Target", "The number a block's fingerprint must be below. A lower target means more guesses."],
  previous: ["Previous fingerprint", "Each block stores the fingerprint of the block before it. This is the link that makes it a chain."],
};

export function term(key, text) {
  return `<span class="term" tabindex="0" data-term="${key}">${esc(text ?? GLOSSARY[key][0])}</span>`;
}

// ------------------------------------------------------------ chain view

export function blockCard(b, { selected = false, mineAddress = null, enter = false } = {}) {
  const payments = Math.max(0, b.transactions.length - 1);
  const miner = b.transactions[0] ? b.transactions[0].recipient : null;
  const minedByYou = mineAddress && miner === mineAddress;
  const minerName = miner && !minedByYou ? state.names.get(miner) : null;
  const foot = b.index === 0 ? "Starting block" : payments ? `${payments} payment${payments > 1 ? "s" : ""}` : "Reward only";
  return `
    <button type="button" class="blk${selected ? " selected" : ""}${enter ? " enter" : ""}" data-index="${b.index}" style="--fp:${fpColor(b.hash)}" aria-label="Block ${b.index}">
      <div class="blk-top"><span class="blk-n">Block ${num(b.index)}</span><span class="blk-age" data-ts="${b.timestamp}">${ago(b.timestamp)}</span></div>
      <div class="blk-row"><span>Previous</span>${b.index === 0 ? `<span class="fp plain">none</span>` : fp(b.previous_hash, 10)}</div>
      <div class="blk-row"><span>Fingerprint</span>${fp(b.hash, 10)}</div>
      <div class="blk-foot"><span>${foot}</span>${minedByYou ? `<span class="blk-tag">You</span>` : minerName ? `<span class="blk-miner" title="Mined by ${esc(minerName)}">${esc(short(minerName, 12))}</span>` : ""}</div>
    </button>`;
}

/** Blocks side by side, joined by arrows (block i points back to block i-1). */
export function chainHtml(blocks, opts = {}) {
  return blocks
    .map((b, i) => {
      const link = i === 0 ? "" : `<div class="link${opts.enterIndex === b.index ? " enter" : ""}" data-link="${b.index}"></div>`;
      return link + blockCard(b, { ...opts, selected: opts.selected === b.index, enter: opts.enterIndex === b.index });
    })
    .join("");
}

/** Jump (not glide) to the newest block, so scroll snapping lands on a whole card. */
export function scrollToEnd(scroll) {
  scroll.style.scrollBehavior = "auto";
  scroll.scrollLeft = scroll.scrollWidth;
  requestAnimationFrame(() => {
    scroll.scrollLeft = scroll.scrollWidth;
    scroll.style.scrollBehavior = "";
  });
}

export const CHECK = `<svg viewBox="0 0 10 10"><path d="M2 5.2 4.2 7.4 8 3"/></svg>`;
export const CROSS = `<svg viewBox="0 0 10 10"><path d="M3 3l4 4M7 3 3 7"/></svg>`;

export function mark(state) {
  if (state === "pending") return `<span class="mark pending"></span>`;
  return `<span class="mark ${state ? "ok" : "bad"} reveal">${state ? CHECK : CROSS}</span>`;
}

export const ARROW = `<svg viewBox="0 0 26 12"><path d="M1 6h22M18 1.5 23.5 6 18 10.5"/></svg>`;

export function download(filename, text) {
  const url = URL.createObjectURL(new Blob([text], { type: "application/json" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export async function copyText(button, text) {
  try {
    await navigator.clipboard.writeText(text);
    const old = button.textContent;
    button.textContent = "Copied";
    setTimeout(() => (button.textContent = old), 1400);
  } catch {
    button.textContent = "Select and copy manually";
  }
}
