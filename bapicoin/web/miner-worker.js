// Background mining thread. Tries nonces start, start + step, start + 2*step, ...
// and reports progress about 20 times per second.
import { HeaderHasher, targetWords, lessThan, wordsToHex } from "./sha256.js";

let job = null;

self.onmessage = (event) => {
  const msg = event.data;
  if (msg.type === "start") {
    job = {
      id: msg.id,
      hasher: new HeaderHasher(msg.block),
      target: targetWords(msg.block.difficulty),
      nonce: msg.start,
      step: msg.step,
    };
    setTimeout(run, 0);
  } else if (msg.type === "stop") {
    job = null;
  }
};

function run() {
  const current = job;
  if (!current) return;
  const { hasher, target, step } = current;
  const started = performance.now();
  let nonce = current.nonce;
  let tried = 0;
  while (performance.now() - started < 45) {
    for (let k = 0; k < 2000; k++) {
      const H = hasher.hash(nonce);
      tried++;
      if (lessThan(H, target)) {
        self.postMessage({ type: "found", id: current.id, nonce, hash: wordsToHex(H), tried });
        job = null;
        return;
      }
      nonce += step;
    }
  }
  current.nonce = nonce;
  const sample = nonce - step;
  self.postMessage({ type: "progress", id: current.id, tried, sampleNonce: sample, sampleHash: hasher.hashHex(sample) });
  setTimeout(run, 0);
}
