// Welcome: the first page a new visitor sees. One question (a name) and one
// button that makes a real wallet: a new key pair saved in this browser, with
// the name registered to its address.
import { createWallet, markSetUp, myName, NAME_RULE, refresh, registerName, state, useWallet, walletFromKey } from "../store.js";
import { term } from "../ui.js";

let root = null;
let busy = false;

export function render(el) {
  root = el;
  busy = false;
  el.innerHTML = `
    <div class="welcome">
      <h1>Make your personal wallet</h1>
      <p class="welcome-lead">A wallet holds your BapiCoin. It gets a secret ${term("privatekey", "key")} that stays in this browser and an ${term("address", "address")} other people can pay. Your name lets them pay you by name instead.</p>

      <form id="make" class="welcome-form" novalidate>
        <label for="name-in">Your name</label>
        <input class="input input-lg" id="name-in" name="name" autocomplete="off" autocapitalize="off" spellcheck="false" maxlength="20" placeholder="e.g. ella" required>
        <p class="muted small">3 to 20 characters: lowercase letters, digits or _, starting with a letter.</p>
        <button class="btn btn-primary btn-lg" id="make-btn">Make personal wallet</button>
        <p class="form-error" id="make-err" role="alert" hidden></p>
      </form>

      <div class="welcome-restore">
        <button type="button" class="btn-link" id="restore-toggle" aria-expanded="false">I already have a wallet</button>
        <form id="restore" hidden novalidate>
          <label for="key-in">Private key</label>
          <input class="input mono" id="key-in" autocomplete="off" autocapitalize="off" spellcheck="false" placeholder="64 characters, 0-9 and a-f">
          <button class="btn" id="restore-btn">Use this wallet</button>
          <p class="form-error" id="restore-err" role="alert" hidden></p>
        </form>
      </div>
    </div>`;

  const input = el.querySelector("#name-in");
  input.addEventListener("input", () => {
    const lower = input.value.toLowerCase();
    if (lower !== input.value) input.value = lower;
    el.querySelector("#make-err").hidden = true;
  });
  el.querySelector("#make").addEventListener("submit", make);
  el.querySelector("#restore-toggle").addEventListener("click", (e) => {
    const form = el.querySelector("#restore");
    form.hidden = !form.hidden;
    e.target.setAttribute("aria-expanded", String(!form.hidden));
    if (!form.hidden) el.querySelector("#key-in").focus();
  });
  el.querySelector("#restore").addEventListener("submit", restore);
  setTimeout(() => input.focus({ preventScroll: true }), 0);
  return () => {
    root = null;
  };
}

function fail(id, text) {
  const out = root.querySelector(id);
  out.hidden = false;
  out.textContent = text;
}

async function make(e) {
  e.preventDefault();
  if (busy) return;
  const name = root.querySelector("#name-in").value.trim().toLowerCase();
  if (!NAME_RULE.test(name)) return fail("#make-err", "Use 3 to 20 characters: lowercase letters, digits or _, starting with a letter.");
  const button = root.querySelector("#make-btn");
  busy = true;
  button.disabled = true;
  button.textContent = "Making your wallet…";
  try {
    if (!state.info) await refresh();
    if (!state.info) throw new Error("Cannot reach the network right now. Try again in a moment.");
    if (state.addresses.has(name) && state.addresses.get(name) !== state.wallet?.address) {
      throw new Error(`the name ${name} is already taken`);
    }
    // Keep a wallet this browser already has (for example after a failed
    // try), so no coins are ever left behind on a discarded key.
    if (!state.wallet) await createWallet();
    sessionStorageSet("bapicoin.new", "1"); // the Mine page shows a one-time note
    if (!myName()) await registerName(name);
    markSetUp();
    location.hash = "#mine";
  } catch (error) {
    if (!root) return;
    busy = false;
    button.disabled = false;
    button.textContent = "Make personal wallet";
    fail("#make-err", friendly(error.message));
  }
}

async function restore(e) {
  e.preventDefault();
  const key = root.querySelector("#key-in").value.trim().toLowerCase();
  try {
    await walletFromKey(key);
  } catch (error) {
    return fail("#restore-err", error.message);
  }
  root.querySelector("#restore-btn").disabled = true;
  await useWallet(key);
  if (!root) return;
  root.querySelector("#restore-btn").disabled = false;
  if (myName()) {
    markSetUp();
    location.hash = "#mine";
  } else {
    fail("#restore-err", "Wallet loaded. It has no name yet, so choose one above and press Make personal wallet.");
    root.querySelector("#name-in").focus();
  }
}

function friendly(message) {
  if (/already taken/.test(message)) return `${message.replace(/^the name/i, "The name")}. Try another one.`;
  if (/reach/.test(message)) return "Cannot reach the network right now. Try again in a moment.";
  if (/clock/.test(message)) return "Your computer's clock looks wrong. Correct it and try again.";
  return message.charAt(0).toUpperCase() + message.slice(1);
}

function sessionStorageSet(key, value) {
  try {
    sessionStorage.setItem(key, value);
  } catch {
    /* only used for a one-time note */
  }
}

