// Wallet: the three keys, the balance and history, and backing up the key.
import { api, myName, NAME_RULE, newPrivateKey, pendingCount, registerName, state, useWallet, walletFromKey } from "../store.js";
import { ARROW, bapi, copyText, download, esc, formatAmount, num, term, when, who } from "../ui.js";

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
      <p>A wallet is one secret number, your ${term("privatekey", "private key")}. Everything else is calculated from it.</p>
    </div>
    <div class="row" style="justify-content: space-between; align-items: flex-end; gap: 24px 40px; margin-bottom: 32px">
      <div id="name"></div>
      <div id="numbers"></div>
    </div>
    <div id="keys"></div>
    <section class="section">
      <div class="section-head"><h2>History</h2><p>Your payments and rewards in the last 100 blocks.</p></div>
      <div id="history"><p class="empty">Loading…</p></div>
    </section>
    <section class="section">
      <div class="section-head"><h2>Keep this wallet</h2></div>
      <div class="stack narrow" id="backup" style="max-width: 760px"></div>
    </section>`;
  el.addEventListener("click", onClick);
  el.addEventListener("change", onFile);
  el.addEventListener("submit", onName);
  paintName();
  paintKeys();
  paintBackup();
  update();
  return () => {
    el.removeEventListener("click", onClick);
    el.removeEventListener("change", onFile);
    el.removeEventListener("submit", onName);
    root = null;
  };
}

let shownName;
export function update() {
  if (!root) return;
  if (shownName !== myName()) paintName();
  const b = state.balance;
  const waiting = pendingCount();
  const next = !b ? "" : waiting ? `<a href="#mine?start=1">Mine a block now</a>` : b.balance ? `<a href="#send">Send BAPI</a>` : `<a href="#mine">Mine your first block</a>`;
  root.querySelector("#numbers").innerHTML = `
    <div class="muted small">Balance</div>
    <div class="balance">${b ? bapi(b.balance) : "…"}</div>
    <div class="muted small" style="margin-top: 4px">${
      b ? `${num(b.nonce)} payment${b.nonce === 1 ? "" : "s"} sent · ${waiting ? `${num(waiting)} waiting` : "nothing waiting"} · ${next}` : ""
    }</div>`;
  loadHistory();
}

function paintName() {
  const box = root.querySelector("#name");
  shownName = myName();
  if (shownName) {
    box.innerHTML = `
      <div class="muted small">Your ${term("name", "name")}</div>
      <div class="name-big">${esc(shownName)}</div>
      `;
    return;
  }
  box.innerHTML = `
    <form class="stack" id="name-form">
      <div><h2>Choose your name</h2>
      <p class="muted small" style="margin-top: 4px">Then people can pay "<b>ella</b>" instead of a 44-character address.
      Each name can be taken only once, and your wallet keeps it for good.</p></div>
      <div class="namebox">
        <input class="input" id="name-in" placeholder="e.g. ella" autocomplete="off" spellcheck="false" autocapitalize="off" maxlength="20" aria-label="Your name">
        <button class="btn btn-primary">Save name</button>
      </div>
      <p class="muted small" id="name-msg">3 to 20 characters: lowercase letters, digits or _, starting with a letter.</p>
    </form>`;
}

async function onName(e) {
  if (e.target.id !== "name-form") return;
  e.preventDefault();
  const msg = root.querySelector("#name-msg");
  const value = root.querySelector("#name-in").value.trim().toLowerCase();
  if (!NAME_RULE.test(value)) {
    msg.className = "form-error";
    msg.textContent = "3 to 20 characters: lowercase letters, digits or _, starting with a letter.";
    return;
  }
  if (!state.info) {
    msg.className = "form-error";
    msg.textContent = "Not connected to the network yet.";
    return;
  }
  try {
    await registerName(value);
    paintName();
  } catch (error) {
    msg.className = "form-error";
    msg.textContent = error.message.replace(/^the name/, "The name");
  }
}

function paintKeys() {
  const w = state.wallet;
  root.querySelector("#keys").innerHTML = `
    <div class="keys">
      <div class="key secret">
        <h3><span>${term("privatekey", "Private key")}</span></h3>
        <div class="hash-full">${reveal ? esc(w.privateKey) : "•".repeat(32)}</div>
        <p>Never share it. Whoever has it controls the coins.</p>
        <button class="btn btn-sm" data-act="reveal" style="margin-top: 10px; align-self: flex-start">${reveal ? "Hide" : "Show"}</button>
      </div>
      <div class="arrow">${ARROW}<span>one way</span></div>
      <div class="key">
        <h3><span>${term("publickey", "Public key")}</span></h3>
        <div class="hash-full">${esc(w.publicKey)}</div>
        <p>Lets others check your signatures.</p>
      </div>
      <div class="arrow">${ARROW}<span>one way</span></div>
      <div class="key">
        <h3><span>${term("address", "Address")}</span></h3>
        <div class="hash-full" style="color: var(--ink)">${esc(w.address)}</div>
        <p>Share this to get paid.</p>
        <button class="btn btn-sm copy" data-act="copy" style="margin-top: 10px; align-self: flex-start">Copy address</button>
      </div>
    </div>`;
}

function paintBackup() {
  root.querySelector("#backup").innerHTML = `
    <p class="muted">This wallet lives only in this browser. Download it to keep it.</p>
    <div class="row">
      <button class="btn" data-act="download">Download wallet.json</button>
      <label class="btn">Load a saved wallet<input type="file" accept=".json,application/json" id="file" hidden></label>
      <button class="btn" data-act="new">${confirmNew ? "Yes, replace this wallet" : "Start a new wallet"}</button>
      ${confirmNew ? `<button class="btn-link" data-act="cancel">Cancel</button>` : ""}
    </div>
    <p class="${confirmNew ? "form-error" : "muted small"}">${
      confirmNew
        ? "A new wallet replaces this one. Download this one first if you want to keep its coins."
        : ""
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
    paintName();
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
    paintName();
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
      rows.push({ what: out ? "Sent" : "Received", amount: out ? -tx.amount : tx.amount, other: out ? tx.recipient : tx.sender, time: `<span class="badge wait">waiting</span>` });
    }
    for (const b of recent.blocks.slice().reverse()) {
      b.transactions.forEach((tx, i) => {
        if (tx.sender !== me && tx.recipient !== me) return;
        const reward = i === 0 && tx.sender === "COINBASE";
        const out = tx.sender === me;
        rows.push({
          what: `${reward ? "Mining reward" : out ? "Sent" : "Received"}, block <a href="#explorer?block=${b.index}">${num(b.index)}</a>`,
          amount: out ? -(tx.amount + tx.fee) : tx.amount,
          other: reward ? "" : out ? tx.recipient : tx.sender,
          time: when(b.timestamp),
        });
      });
    }
    const box = root.querySelector("#history");
    box.innerHTML = rows.length
      ? `<div class="table-wrap"><table class="table">
          <thead><tr><th>What</th>${rows.some((r) => r.other) ? "<th>With</th>" : ""}<th>When</th><th class="num">Amount</th></tr></thead>
          <tbody>${rows
            .map(
              (r) => `<tr><td>${r.what}</td>${rows.some((x) => x.other) ? `<td>${r.other ? who(r.other) : ""}</td>` : ""}<td class="muted small">${r.time}</td>
              <td class="num ${r.amount > 0 ? "plus" : ""}">${r.amount > 0 ? "+" : "−"}${formatAmount(Math.abs(r.amount))} BAPI</td></tr>`,
            )
            .join("")}</tbody></table></div>`
      : `<p class="empty">Nothing yet. <a href="#mine">Mine your first block</a> to receive 3 BAPI.</p>`;
  } catch {
    /* shown in the header */
  }
}
