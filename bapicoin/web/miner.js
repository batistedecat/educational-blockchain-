// Runs Proof of Work on several background threads (Web Workers).
let workers = [];
let nextJob = 1;

function pool() {
  if (!workers.length) {
    const cores = navigator.hardwareConcurrency || 2;
    const count = Math.max(1, Math.min(4, cores - 1));
    for (let i = 0; i < count; i++) {
      workers.push(new Worker(new URL("./miner-worker.js", import.meta.url), { type: "module" }));
    }
  }
  return workers;
}

export function threadCount() {
  return pool().length;
}

/**
 * Find a nonce that gives ``block`` a fingerprint below its target.
 *
 * ``onProgress({ tried, nonce, hash })`` is called many times per second
 * with the total guesses so far and the latest guess. Returns a promise for
 * ``{ nonce, hash, tried }``, or ``null`` if ``signal`` was aborted.
 */
export function mineBlock(block, onProgress, signal) {
  const all = pool();
  const id = nextJob++;
  let tried = 0;
  return new Promise((resolve) => {
    const stop = (result) => {
      for (const w of all) {
        w.postMessage({ type: "stop" });
        w.onmessage = null;
      }
      resolve(result);
    };
    if (signal) {
      if (signal.aborted) return stop(null);
      signal.addEventListener("abort", () => stop(null), { once: true });
    }
    all.forEach((w, i) => {
      w.onmessage = (event) => {
        const msg = event.data;
        if (msg.id !== id) return;
        tried += msg.tried;
        if (msg.type === "found") {
          stop({ nonce: msg.nonce, hash: msg.hash, tried });
        } else {
          onProgress && onProgress({ tried, nonce: msg.sampleNonce, hash: msg.sampleHash });
        }
      };
      w.postMessage({ type: "start", id, block, start: i, step: all.length });
    });
  });
}
