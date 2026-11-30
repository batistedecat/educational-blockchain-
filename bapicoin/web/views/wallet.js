// Wallet: the three keys, the balance and history, and backing up the key.
import { api, newPrivateKey, pendingCount, state, useWallet, walletFromKey } from "../store.js";
import { ARROW, bapi, copyText, download, esc, formatAmount, num, short, term, when } from "../ui.js";

let root = null;
let reveal = false;
let confirmNew = false;

export function render(el) {
  root = el;
  reveal = false;
  confirmNew = false;
  el.innerHTML = `
    <div class="page-head">
      <h1>Wallet</h1>
      <p>Your wallet is really just one secret number, your ${term("privatekey", "private key")}. Two other values are
      calculated from it. You can go from the private key to the address, but never back.</p>
    </div>
    <div id="keys"></div>
    <div class="stats section" id="numbers" style="margin-top: 24px"></div>
    <section class="section">
      <div class="section-head"><h2>History</h2><p>Your payments and rewards in the last 100 blocks.</p></div>
      <div class="panel" id="history"><p class="empty">Loading…</p></div>
    </section>
    <section class="section">
      <div class="section-head"><h2>Keep this wallet</h2></div>
      <div class="panel stack" id="backup"></div>
    </section>`;
  el.addEventListener("click", onClick);
  el.addEventListener("change", onFile);
  paintKeys();
  paintBackup();
  update();
  return () => {
    el.removeEventListener("click", onClick);
    el.removeEventListener("change", onFile);
    root = null;
  };
}

export function update() {
  if (!root) return;
  const b = state.balance;
  root.querySelector("#numbers").innerHTML = `
    <div class="stat"><div class="stat-label">Balance</div><div class="stat-value">${b ? bapi(b.balance) : "…"}</div></div>
    <div class="stat"><div class="stat-label">Payments sent</div><div class="stat-value">${b ? num(b.nonce) : "…"}</div></div>
    <div class="stat"><div class="stat-label">${term("mempool", "Waiting")}</div><div class="stat-value">${b ? num(pendingCount()) : "…"}</div></div>
    <div class="stat"><div class="stat-label">Next step</div><div class="stat-value" style="font-size: 15px; padding-top: 6px">${
      !b ? "" : pendingCount() ? `<a href="#mine?start=1">Mine a block now</a>` : b.balance ? `<a href="#send">Send BAPI</a>` : `<a href="#mine">Mine your first block</a>`
    }</div></div>`;
  loadHistory();
}

function paintKeys() {
  const w = state.wallet;
  root.querySelector("#keys").innerHTML = `
    <div class="keys">
      <div class="key secret">
        <h3><span>1. ${term("privatekey", "Private key")}</span><span class="badge">secret</span></h3>
        <div class="hash-full">${reveal ? esc(w.privateKey) : "•".repeat(32)}</div>
        <p>Like a password that can never be reset. Whoever has it controls the coins.</p>
        <button class="btn btn-sm" data-act="reveal" style="margin-top: 10px; align-self: flex-start">${reveal ? "Hide" : "Show"}</button>
      </div>
      <div class="arrow">${ARROW}<span>one way</span></div>
      <div class="key">
        <h3><span>2. ${term("publickey", "Public key")}</span></h3>
        <div class="hash-full">${esc(w.publicKey)}</div>
        <p>Calculated from the private key. Others use it to check your signatures.</p>
      </div>
      <div class="arrow">${ARROW}<span>one way</span></div>
      <div class="key">
        <h3><span>3. ${term("address", "Address")}</span></h3>
        <div class="hash-full" style="color: var(--ink)">${esc(w.address)}</div>
        <p>A short fingerprint of the public key. This is what you share to get paid.</p>
        <button class="btn btn-sm copy" data-act="copy" style="margin-top: 10px; align-self: flex-start">Copy address</button>
      </div>
    </div>`;
}

function paintBackup() {
  root.querySelector("#backup").innerHTML = `
    <p>This wallet is saved in this browser only, and your private key never leaves this device. If you clear your
    browser data or switch devices, it is gone. Download the key file to keep it, and load it again later.</p>
    <div class="row">
      <button class="btn btn-primary" data-act="download">Download wallet.json</button>
      <label class="btn">Load a saved wallet<input type="file" accept=".json,application/json" id="file" hidden></label>
      <button class="btn" data-act="new">${confirmNew ? "Yes, replace this wallet" : "Start a new wallet"}</button>
      ${confirmNew ? `<button class="btn-link" data-act="cancel">Cancel</button>` : ""}
    </div>
    <p class="${confirmNew ? "form-error" : "muted small"}">${
      confirmNew
        ? "A new wallet replaces this one. Download this one first if you want to keep its coins."
        : "Practice only. Real wallets also keep the key on your own device, often on a separate piece of hardware."
    }</p>
    <p class="form-error" id="file-err" hidden></p>`;
}

async function onClick(e) {
  const act = e.target.closest("[data-act]")?.dataset.act;
  if (!act) return;
  if (act === "reveal") {
    reveal = !reveal;
    paintKeys();
  } else if (act === "copy") {
    copyText(e.target, state.wallet.address);
  } else if (act === "download") {
    download("wallet.json", JSON.stringify({ private_key: state.wallet.privateKey }, null, 2));
  } else if (act === "new") {
    if (!confirmNew) {
      confirmNew = true;
      return paintBackup();
    }
    confirmNew = false;
    await useWallet(newPrivateKey());
    reveal = false;
    paintKeys();
    paintBackup();
  } else if (act === "cancel") {
    confirmNew = false;
    paintBackup();
  }
}

async function onFile(e) {
  if (e.target.id !== "file" || !e.target.files[0]) return;
  try {
    const data = JSON.parse(await e.target.files[0].text());
    await walletFromKey(String(data.private_key || "").trim());
    await useWallet(String(data.private_key).trim());
    reveal = false;
    paintKeys();
    paintBackup();
  } catch {
    const err = root.querySelector("#file-err");
    err.hidden = false;
    err.textContent = "That file is not a BapiCoin wallet.";
  }
}

async function loadHistory() {
  if (!state.info) return;
  const me = state.wallet.address;
  try {
    const [recent, pending] = await Promise.all([
      api(`/blocks?start=${Math.max(0, state.info.height - 99)}&limit=100`, { retries: 1 }),
      api("/mempool", { retries: 1 }),
    ]);
    if (!root) return;
    const rows = [];
    for (const tx of pending.transactions) {
      if (tx.sender !== me && tx.recipient !== me) continue;
      const out = tx.sender === me;
      rows.push({ what: out ? "Sent" : "Received", amount: out ? -tx.amount : tx.amount, other: out ? tx.recipient : tx.sender, status: `<span class="badge wait">waiting</span>`, time: "" });
    }
    for (const b of recent.blocks.slice().reverse()) {
      b.transactions.forEach((tx, i) => {
        if (tx.sender !== me && tx.recipient !== me) return;
        const reward = i === 0 && tx.sender === "COINBASE";
        const out = tx.sender === me;
        rows.push({
          what: reward ? "Mining reward" : out ? "Sent" : "Received",
          amount: out ? -(tx.amount + tx.fee) : tx.amount,
          other: reward ? "" : out ? tx.recipient : tx.sender,
          status: `<a href="#explorer?block=${b.index}">final, block ${num(b.index)}</a>`,
          time: when(b.timestamp),
        });
      });
    }
    const box = root.querySelector("#history");
    box.innerHTML = rows.length
      ? `<div class="table-wrap"><table class="table">
          <thead><tr><th>What</th><th class="num">Amount</th><th>Other address</th><th>Status</th><th>Time</th></tr></thead>
          <tbody>${rows
            .map(
              (r) => `<tr><td>${r.what}</td><td class="num ${r.amount > 0 ? "plus" : ""}">${r.amount > 0 ? "+" : "−"}${formatAmount(Math.abs(r.amount))}</td>
              <td class="mono small" title="${esc(r.other)}">${esc(short(r.other, 18))}</td><td>${r.status}</td><td class="muted small">${r.time}</td></tr>`,
            )
            .join("")}</tbody></table></div>`
      : `<p class="empty">Nothing yet. <a href="#mine">Mine your first block</a> to receive 3 BAPI.</p>`;
  } catch {
    /* shown in the header */
  }
}
