// Talking to the node, and the wallet that lives in this browser.
import * as ed from "./vendor/noble-ed25519.js";
import { bytesToHex, canonicalJson, hexToBytes, sha256Hex, TX_FIELDS } from "./sha256.js";

// The page is served by the node itself, so the API is on the same site.
// ?node=https://... lets a developer point the page at another node.
const params = new URLSearchParams(location.search);
export const NODE_URL = (params.get("node") || "").replace(/\/$/, "");

export const state = {
  info: null, // GET / : height, tip, difficulty, peers...
  online: null, // null = still connecting
  error: null,
  balance: null, // GET /balance/<address>
  wallet: null, // { privateKey, publicKey, address }
  names: new Map(), // address -> name
  addresses: new Map(), // name -> address
};

const listeners = new Set();
export function subscribe(fn) {
  listeners.add(fn);
  return () => listeners.delete(fn);
}
function emit() {
  for (const fn of listeners) fn(state);
}

export class ApiError extends Error {}

/** Call the node. Retries network errors and 5xx, because a sleeping free server can take a while to wake. */
export async function api(path, { method = "GET", body, retries = 3, timeout = 30000 } = {}) {
  let delay = 1500;
  let lastError = "unknown error";
  for (let attempt = 0; attempt < retries; attempt++) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), timeout);
    try {
      const response = await fetch(NODE_URL + path, {
        method,
        headers: { Accept: "application/json", ...(body ? { "Content-Type": "application/json" } : {}) },
        body: body ? JSON.stringify(body) : undefined,
        signal: controller.signal,
      });
      let data = {};
      try {
        data = await response.json();
      } catch {
        /* not JSON */
      }
      if (response.ok) return data;
      lastError = data.error || data.message || `HTTP ${response.status}`;
      if (response.status < 500) throw new ApiError(lastError);
    } catch (error) {
      if (error instanceof ApiError) throw error;
      lastError = "could not reach the node";
    } finally {
      clearTimeout(timer);
    }
    if (attempt < retries - 1) {
      await new Promise((r) => setTimeout(r, delay));
      delay *= 2;
    }
  }
  throw new ApiError(lastError);
}

let namesLoaded = 0;
export async function loadNames(force) {
  if (!force && Date.now() - namesLoaded < 8000) return;
  const data = await api("/names", { retries: 1 });
  state.names = new Map(data.names.map((r) => [r.address, r.name]));
  state.addresses = new Map(data.names.map((r) => [r.name, r.address]));
  namesLoaded = Date.now();
}

export function myName() {
  return state.wallet ? state.names.get(state.wallet.address) || null : null;
}

export const NAME_RULE = /^[a-z][a-z0-9_]{2,19}$/;

/** Claim a name for this wallet with a record signed by its key (see names.py). */
export async function registerName(name) {
  const record = {
    type: "name",
    name: name.trim().toLowerCase(),
    address: state.wallet.address,
    public_key: state.wallet.publicKey,
    timestamp: Math.floor(Date.now() / 1000),
    network: state.info.network,
    signature: "",
  };
  const unsigned = { ...record };
  delete unsigned.signature;
  record.signature = await sign(state.wallet.privateKey, canonicalJson(unsigned));
  await api("/names", { method: "POST", body: { record }, retries: 1 });
  await loadNames(true);
  emit();
  return record.name;
}

/** A name or an address -> an address, or null if no one has that name. */
export async function resolveRecipient(text) {
  const value = text.trim();
  if (isValidAddress(value)) return value;
  const name = value.toLowerCase().replace(/^@/, "");
  if (state.addresses.has(name)) return state.addresses.get(name);
  try {
    const record = await api(`/names/${encodeURIComponent(name)}`, { retries: 1 });
    return record.address;
  } catch {
    return null;
  }
}

export async function refresh() {
  try {
    state.info = await api("/?format=json", { timeout: 60000 });
    state.online = true;
    state.error = null;
    try {
      await loadNames();
    } catch {
      /* names are optional; addresses still work */
    }
    if (state.wallet) state.balance = await api(`/balance/${state.wallet.address}`);
  } catch (error) {
    state.online = false;
    state.error = error.message;
  }
  emit();
  return state;
}

let timer = null;
export function startPolling(ms = 10000) {
  clearInterval(timer);
  timer = setInterval(() => document.visibilityState === "visible" && refresh(), ms);
}

// ------------------------------------------------------------ wallet

const STORAGE_KEY = "bapicoin.wallet.v1";

export function addressFromPublicKey(publicKeyHex) {
  return "bapi" + sha256Hex(hexToBytes(publicKeyHex)).slice(0, 40);
}

export function isValidAddress(text) {
  return typeof text === "string" && /^bapi[0-9a-f]{40}$/.test(text);
}

export async function walletFromKey(privateKey) {
  if (!/^[0-9a-f]{64}$/.test(privateKey)) throw new Error("A private key is 64 characters from 0-9 and a-f.");
  const publicKey = bytesToHex(await ed.getPublicKeyAsync(hexToBytes(privateKey)));
  return { privateKey, publicKey, address: addressFromPublicKey(publicKey) };
}

export function newPrivateKey() {
  return bytesToHex(crypto.getRandomValues(new Uint8Array(32)));
}

function readStoredKey() {
  try {
    return localStorage.getItem(STORAGE_KEY);
  } catch {
    return null;
  }
}

function storeKey(key) {
  try {
    localStorage.setItem(STORAGE_KEY, key);
    return true;
  } catch {
    return false;
  }
}

/** The wallet saved in this browser, or null on a first visit (the welcome page makes one). */
export async function loadWallet() {
  const key = readStoredKey();
  state.wallet = key && /^[0-9a-f]{64}$/.test(key) ? await walletFromKey(key) : null;
  return state.wallet;
}

/** Make a new key pair, save it in this browser and use it. */
export async function createWallet() {
  await useWallet(newPrivateKey());
  return state.wallet;
}

// Set once a person has finished the welcome page, so it is not shown again
// while the list of names is still loading.
const SETUP_KEY = "bapicoin.setup.v1";

export function isSetUp() {
  if (!state.wallet) return false;
  if (myName()) return true;
  try {
    return localStorage.getItem(SETUP_KEY) === state.wallet.address;
  } catch {
    return false;
  }
}

export function markSetUp() {
  try {
    if (state.wallet) localStorage.setItem(SETUP_KEY, state.wallet.address);
  } catch {
    /* private window: the welcome page may show again next visit */
  }
}

export async function useWallet(privateKey) {
  state.wallet = await walletFromKey(privateKey);
  namesLoaded = 0;
  storeKey(privateKey);
  state.balance = null;
  await refresh();
}

// ------------------------------------------------------------ payments

export async function sign(privateKeyHex, text) {
  return bytesToHex(await ed.signAsync(new TextEncoder().encode(text), hexToBytes(privateKeyHex)));
}

export async function verify(publicKeyHex, text, signatureHex) {
  try {
    return await ed.verifyAsync(hexToBytes(signatureHex), new TextEncoder().encode(text), hexToBytes(publicKeyHex));
  } catch {
    return false;
  }
}

/** Build and sign a payment exactly like create_transaction() in transaction.py. */
export async function createTransaction(wallet, recipient, amount, fee, nonce, network) {
  const tx = {
    sender: wallet.address,
    sender_public_key: wallet.publicKey,
    recipient,
    amount,
    fee,
    nonce,
    network,
    signature: "",
  };
  const unsigned = {};
  for (const f of TX_FIELDS) if (f !== "signature") unsigned[f] = tx[f];
  tx.signature = await sign(wallet.privateKey, canonicalJson(unsigned));
  return tx;
}

export function pendingCount() {
  const b = state.balance;
  return b ? b.next_nonce - b.nonce : 0;
}
