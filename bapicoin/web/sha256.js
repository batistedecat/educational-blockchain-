// SHA-256, canonical JSON and the Proof of Work check, in plain JavaScript.
//
// These functions give exactly the same results as bapicoin/crypto.py and
// bapicoin/block.py, so the page can check blocks itself and mine them in the
// browser. The hashing is synchronous (unlike WebCrypto) because mining needs
// millions of hashes per second.

const K = new Uint32Array([
  0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
  0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
  0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
  0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
  0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
  0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
  0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
  0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2,
]);
const IV = [0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19];
const W = new Int32Array(64);
const encoder = new TextEncoder();

function compress(H, bytes, off) {
  for (let i = 0; i < 16; i++) {
    const j = off + i * 4;
    W[i] = (bytes[j] << 24) | (bytes[j + 1] << 16) | (bytes[j + 2] << 8) | bytes[j + 3];
  }
  for (let i = 16; i < 64; i++) {
    const a = W[i - 15], b = W[i - 2];
    const s0 = ((a >>> 7) | (a << 25)) ^ ((a >>> 18) | (a << 14)) ^ (a >>> 3);
    const s1 = ((b >>> 17) | (b << 15)) ^ ((b >>> 19) | (b << 13)) ^ (b >>> 10);
    W[i] = (W[i - 16] + s0 + W[i - 7] + s1) | 0;
  }
  let a = H[0] | 0, b = H[1] | 0, c = H[2] | 0, d = H[3] | 0;
  let e = H[4] | 0, f = H[5] | 0, g = H[6] | 0, h = H[7] | 0;
  for (let i = 0; i < 64; i++) {
    const S1 = ((e >>> 6) | (e << 26)) ^ ((e >>> 11) | (e << 21)) ^ ((e >>> 25) | (e << 7));
    const t1 = (h + S1 + ((e & f) ^ (~e & g)) + K[i] + W[i]) | 0;
    const S0 = ((a >>> 2) | (a << 30)) ^ ((a >>> 13) | (a << 19)) ^ ((a >>> 22) | (a << 10));
    const t2 = (S0 + ((a & b) ^ (a & c) ^ (b & c))) | 0;
    h = g; g = f; f = e; e = (d + t1) | 0; d = c; c = b; b = a; a = (t1 + t2) | 0;
  }
  H[0] = (H[0] + a) | 0; H[1] = (H[1] + b) | 0; H[2] = (H[2] + c) | 0; H[3] = (H[3] + d) | 0;
  H[4] = (H[4] + e) | 0; H[5] = (H[5] + f) | 0; H[6] = (H[6] + g) | 0; H[7] = (H[7] + h) | 0;
}

function writeLength(buf, total, msgLen) {
  const bits = msgLen * 8;
  const high = Math.floor(bits / 0x100000000);
  const low = bits >>> 0;
  buf[total - 8] = high >>> 24; buf[total - 7] = high >>> 16; buf[total - 6] = high >>> 8; buf[total - 5] = high;
  buf[total - 4] = low >>> 24; buf[total - 3] = low >>> 16; buf[total - 2] = low >>> 8; buf[total - 1] = low;
}

export function wordsToHex(H) {
  let out = "";
  for (let i = 0; i < 8; i++) out += (H[i] >>> 0).toString(16).padStart(8, "0");
  return out;
}

export function sha256Bytes(bytes) {
  const total = Math.ceil((bytes.length + 9) / 64) * 64;
  const buf = new Uint8Array(total);
  buf.set(bytes);
  buf[bytes.length] = 0x80;
  writeLength(buf, total, bytes.length);
  const H = new Uint32Array(IV);
  for (let off = 0; off < total; off += 64) compress(H, buf, off);
  const out = new Uint8Array(32);
  for (let i = 0; i < 8; i++) {
    out[i * 4] = H[i] >>> 24; out[i * 4 + 1] = H[i] >>> 16; out[i * 4 + 2] = H[i] >>> 8; out[i * 4 + 3] = H[i];
  }
  return out;
}

export function bytesToHex(bytes) {
  let out = "";
  for (const b of bytes) out += b.toString(16).padStart(2, "0");
  return out;
}

export function hexToBytes(hex) {
  const out = new Uint8Array(hex.length / 2);
  for (let i = 0; i < out.length; i++) out[i] = parseInt(hex.substr(i * 2, 2), 16);
  return out;
}

/** SHA-256 of a text (UTF-8) or of bytes, as 64 hex characters. */
export function sha256Hex(data) {
  return bytesToHex(sha256Bytes(typeof data === "string" ? encoder.encode(data) : data));
}

/** Same bytes as Python's json.dumps(obj, sort_keys=True, separators=(",", ":")). */
export function canonicalJson(value) {
  if (value === null || typeof value !== "object") {
    return JSON.stringify(value).replace(/[\u007f-￿]/g, (ch) => {
      const code = ch.charCodeAt(0);
      return code === 0x7f ? ch : "\\u" + code.toString(16).padStart(4, "0");
    });
  }
  if (Array.isArray(value)) return "[" + value.map(canonicalJson).join(",") + "]";
  const keys = Object.keys(value).sort();
  return "{" + keys.map((k) => canonicalJson(k) + ":" + canonicalJson(value[k])).join(",") + "}";
}

// ------------------------------------------------------------ blocks

export const HEADER_FIELDS = ["index", "timestamp", "previous_hash", "merkle_root", "difficulty", "nonce", "network"];
export const TX_FIELDS = ["sender", "sender_public_key", "recipient", "amount", "fee", "nonce", "network", "signature"];

export function headerOf(block) {
  const header = {};
  for (const f of HEADER_FIELDS) header[f] = block[f];
  return header;
}

export function hashHeader(block) {
  return sha256Hex(canonicalJson(headerOf(block)));
}

export function txId(tx) {
  const picked = {};
  for (const f of Object.keys(tx)) picked[f] = tx[f];
  return sha256Hex(canonicalJson(picked));
}

export function merkleRoot(transactions) {
  let level = transactions.map(txId);
  if (!level.length) return sha256Hex("");
  while (level.length > 1) {
    if (level.length % 2 === 1) level.push(level[level.length - 1]);
    const next = [];
    for (let i = 0; i < level.length; i += 2) next.push(sha256Hex(level[i] + level[i + 1]));
    level = next;
  }
  return level[0];
}

/** The Proof of Work target as 64 hex characters: a valid hash must be below it. */
export function targetHex(difficulty) {
  const target = (1n << 256n) / BigInt(difficulty);
  const hex = target.toString(16);
  return hex.length > 64 ? "f".repeat(64) : hex.padStart(64, "0");
}

export function meetsDifficulty(hashHex, difficulty) {
  return hashHex < targetHex(difficulty); // same length, so text order = number order
}

export function targetWords(difficulty) {
  const hex = targetHex(difficulty);
  const words = new Uint32Array(8);
  for (let i = 0; i < 8; i++) words[i] = parseInt(hex.substr(i * 8, 8), 16);
  return words;
}

export function lessThan(H, T) {
  for (let i = 0; i < 8; i++) {
    const h = H[i] >>> 0;
    if (h !== T[i]) return h < T[i];
  }
  return false;
}

/**
 * Hashes a block header for many nonces, fast.
 *
 * The header JSON is split around the nonce. Everything before the nonce
 * that fills whole 64-byte SHA-256 blocks is hashed once (the "midstate"),
 * so each guess only hashes the last part again.
 */
export class HeaderHasher {
  constructor(block) {
    const json = canonicalJson({ ...headerOf(block), nonce: 0 });
    const cut = json.indexOf('"nonce":0') + '"nonce":'.length;
    const prefix = encoder.encode(json.slice(0, cut));
    this.suffix = encoder.encode(json.slice(cut + 1));
    const full = Math.floor(prefix.length / 64) * 64;
    this.mid = new Uint32Array(IV);
    for (let off = 0; off < full; off += 64) compress(this.mid, prefix, off);
    this.tail = prefix.slice(full);
    this.prefixLength = prefix.length;
    this.buf = new Uint8Array(512);
    this.H = new Uint32Array(8);
  }

  hash(nonce) {
    const buf = this.buf;
    buf.set(this.tail, 0);
    let p = this.tail.length;
    const digits = String(nonce);
    for (let i = 0; i < digits.length; i++) buf[p++] = digits.charCodeAt(i);
    buf.set(this.suffix, p);
    p += this.suffix.length;
    const msgLength = this.prefixLength + digits.length + this.suffix.length;
    buf[p++] = 0x80;
    const total = Math.ceil((p + 8) / 64) * 64;
    buf.fill(0, p, total - 8);
    writeLength(buf, total, msgLength);
    const H = this.H;
    H.set(this.mid);
    for (let off = 0; off < total; off += 64) compress(H, buf, off);
    return H;
  }

  hashHex(nonce) {
    return wordsToHex(this.hash(nonce));
  }
}
