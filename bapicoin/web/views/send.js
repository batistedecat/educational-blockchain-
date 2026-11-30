// Send: sign a payment in the browser and follow it until it is in a block.
import { api, createTransaction, isValidAddress, pendingCount, refresh, resolveRecipient, state } from "../store.js";
import { bapi, esc, num, parseAmount, term, who } from "../ui.js";

const FIELD_HELP = {
  sender: "Your address",
  sender_public_key: "Lets anyone check the signature",
  recipient: "Who receives the coins (the name is only a shortcut to this)",
  amount: "In units: 1 BAPI = 100,000,000",
  fee: "The tip for the miner, in units",
  nonce: "How many payments you sent before",
  network: "Which BapiCoin network",
  signature: "Made with your private key",
};

let root = null;
let sent = null; // { tx, id, block }
let poll = null;

export function render(el) {
  root = el;
  el.innerHTML = `
    <div class="page-head">
      <h1>Send</h1>
      <p>To pay someone, type their ${term("name", "name")} or their ${term("address", "address")}. Both are on the Wallet page on their own device.
      Your browser ${term("signature", "signs")} the payment with your secret key before it leaves this page.</p>
    </div>
    <div class="grid-2">
      <form class="panel stack" id="form" novalidate>
        <div class="panel-title">New payment</div>
        <label class="field"><span>Their name or address</span>
          <input class="input mono" id="to" placeholder="ella or bapi…" autocomplete="off" spellcheck="false" autocapitalize="off">
          <div class="resolve" id="resolved" aria-live="polite"></div>
        </label>
        <div class="grid-even" style="gap: 12px">
          <label class="field"><span>Amount (BAPI)</span><input class="input" id="amount" inputmode="decimal" value="1"></label>
          <label class="field"><span>${term("fee", "Tip for the miner")}</span><input class="input" id="fee" inputmode="decimal" value="0.0001"></label>
        </div>
        <p class="muted small" id="have"></p>
        <p class="form-error" id="err" hidden></p>
        <button class="btn btn-primary btn-lg" id="send">Sign and send</button>
      </form>
      <div id="side"></div>
    </div>`;
  el.querySelector("#form").addEventListener("submit", submit);
  let lookupRun = 0;
  el.querySelector("#to").addEventListener("input", async (e) => {
    const text = e.target.value.trim();
    const out = el.querySelector("#resolved");
    const run = ++lookupRun;
    if (!text) return (out.textContent = "", (out.className = "resolve"));
    if (/^bapi/.test(text) && !isValidAddress(text)) return (out.textContent = "", (out.className = "resolve"));
    const address = await resolveRecipient(text);
    if (run !== lookupRun || !root) return;
    if (!address) {
      out.className = "resolve bad";
      out.textContent = `No one has the name "${text}" yet.`;
    } else {
      const name = state.names.get(address);
      out.className = "resolve ok";
      out.innerHTML = isValidAddress(text)
        ? name ? `This address belongs to ${esc(name)}.` : "Valid address. It has no name."
        : `${esc(name || text)} is <span class="mono">${esc(address.slice(0, 18))}…</span>`;
    }
  });
  update();
  paintSide();
  return () => {
    clearInterval(poll);
    root = null;
  };
}

export function update() {
  if (!root) return;
  const have = root.querySelector("#have");
  const b = state.balance;
  if (!b) have.textContent = "";
  else if (b.balance === 0 && pendingCount() === 0)
    have.innerHTML = `You don't have any coins yet. <a href="#mine">Mine a block</a> first; it only takes a few seconds.`;
  else have.innerHTML = `You have <b>${bapi(b.balance)}</b>.${pendingCount() ? ` ${pendingCount()} of your payments ${pendingCount() > 1 ? "are" : "is"} waiting.` : ""}`;
}

function fail(message) {
  const err = root.querySelector("#err");
  err.hidden = false;
  err.textContent = message;
}

async function submit(e) {
  e.preventDefault();
  root.querySelector("#err").hidden = true;
  const typed = root.querySelector("#to").value.trim();
  const to = typed ? await resolveRecipient(typed) : null;
  const amount = parseAmount(root.querySelector("#amount").value);
  const fee = parseAmount(root.querySelector("#fee").value);
  if (!to)
    return fail(/^bapi/.test(typed) ? 'That is not a valid address. An address starts with "bapi" and has 44 characters in total.' : `No one has the name "${typed}". Check the spelling, or ask them for their address.`);
  if (to === state.wallet.address) return fail("That is your own address. Enter someone else's.");
  if (!amount) return fail("Enter an amount above zero, with at most 8 decimals.");
  if (fee === null) return fail("Enter a tip of zero or more, with at most 8 decimals.");
  if (!state.info) return fail("Not connected to the network yet.");
  const button = root.querySelector("#send");
  button.disabled = true;
  button.textContent = "Signing…";
  try {
    const account = await api(`/balance/${state.wallet.address}`, { retries: 1 });
    if (account.balance < amount + fee && account.next_nonce === account.nonce)
      throw new Error(`You don't have enough BAPI for this amount plus the tip. You have ${bapi(account.balance)}.`);
    const tx = await createTransaction(state.wallet, to, amount, fee, account.next_nonce, state.info.network);
    button.textContent = "Sending…";
    const result = await api("/transactions/new", { method: "POST", body: tx, retries: 1 });
    sent = { tx, id: result.tx_id, block: null };
    root.querySelector("#to").value = "";
    root.querySelector("#resolved").textContent = "";
    await refresh();
    paintSide();
    watch();
  } catch (error) {
    fail(/insufficient funds/.test(error.message) ? "You don't have enough BAPI for this amount plus the tip." : `Payment refused: ${error.message}`);
  } finally {
    if (root) {
      button.disabled = false;
      button.textContent = "Sign and send";
    }
  }
}

function watch() {
  clearInterval(poll);
  poll = setInterval(async () => {
    if (!sent || sent.block !== null) return clearInterval(poll);
    try {
      const r = await api(`/transactions/${sent.id}`, { retries: 1 });
      if (r.status === "confirmed") {
        sent.block = r.block;
        refresh();
        paintSide();
      }
    } catch {
      /* try again next time */
    }
  }, 4000);
}

function paintSide() {
  if (!root) return;
  const side = root.querySelector("#side");
  if (!sent) {
    side.innerHTML = `
      <div class="panel">
        <div class="panel-title">What happens when you send</div>
        <ol class="process">
          <li><div><b>Your browser signs it</b><span>A ${term("signature", "signature")} works like a seal only your key can make, but anyone can check.</span></div></li>
          <li><div><b>It waits in line</b><span>The payment joins the ${term("mempool", "waiting payments")} that every node keeps.</span></div></li>
          <li><div><b>A miner puts it in a block</b><span>Once it is inside a mined block it is final and the coins have moved.</span></div></li>
        </ol>
      </div>`;
    return;
  }
  const final = sent.block !== null;
  const tx = sent.tx;
  side.innerHTML = `
    <div class="panel">
      <div class="panel-title">Your payment</div>
      <div class="pipeline">
        <span class="stage done"><span class="dot"></span>Signed</span>
        <span class="bar done"></span>
        <span class="stage ${final ? "done" : "active"}"><span class="dot"></span>Waiting for a block</span>
        <span class="bar ${final ? "done" : ""}"></span>
        <span class="stage ${final ? "done" : ""}"><span class="dot"></span>${final ? `Final in <a href="#explorer?block=${sent.block}">block ${num(sent.block)}</a>` : "Final"}</span>
      </div>
      <p style="margin-bottom: 14px">${final
        ? `You paid ${who(tx.recipient)} ${bapi(tx.amount)}. The payment is now part of the chain.`
        : `You are paying ${who(tx.recipient)} ${bapi(tx.amount)}. It becomes final when the next block is mined.`}</p>
      ${final ? "" : `<a class="btn" href="#mine?start=1">Mine a block now</a>`}
      <h3 style="margin: 22px 0 6px">What did your browser just do?</h3>
      <p class="muted small" style="margin-bottom: 12px">It wrote the payment below and signed it with your private key. Every node checks the
      signature, so nobody can change the amount or spend your coins without your key. The ${term("nonce", "nonce")}
      counts your payments, so the same payment can never be used twice.</p>
      <div class="anatomy">
        ${Object.entries(tx)
          .map(([k, v]) => `<div class="k">${k}<small>${FIELD_HELP[k] || ""}</small></div><div class="v${k === "signature" ? " signed" : ""}">${esc(typeof v === "number" ? num(v) : v)}</div>`)
          .join("")}
      </div>
      <p class="muted small" style="margin-top: 10px">Payment id <span class="mono">${esc(sent.id)}</span></p>
    </div>`;
}
