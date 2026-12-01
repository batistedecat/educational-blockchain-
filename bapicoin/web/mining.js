// The mining session. It lives outside the Mine screen so that mining keeps
// going if you look at another screen meanwhile.
import { mineBlock } from "./miner.js";
import { api, refresh, state } from "./store.js";

export const mining = {
  running: false,
  phase: "idle", // idle | collect | build | guess | share
  total: 0,
  current: 0,
  template: null,
  tried: 0,
  rate: 0,
  nonce: null,
  hash: null,
  started: 0,
  found: null, // the last block found, for the animation
  // After a solution: "found" -> "mined" -> "sending" -> "sent" (or "refused"),
  // shown one after another on the Mine page.
  stage: null,
  outcome: null, // { index, nonce, hash, tried, seconds, reward, payments, zeros }
  results: [], // one line per block in this session
  notice: null,
  error: null,
};

const listeners = new Set();
export function onMining(fn) {
  listeners.add(fn);
  return () => listeners.delete(fn);
}
function emit(kind) {
  for (const fn of listeners) fn(kind);
}

let controller = null;
let lastRefusal = null; // the node's last reason for refusing one of our blocks
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const STAGE_PAUSE = 700;

function setStage(stage) {
  mining.stage = stage;
  emit("stage");
}

export function stopMining() {
  if (controller) controller.abort();
}

export async function startMining(count) {
  if (mining.running || !state.wallet) return;
  controller = new AbortController();
  const signal = controller.signal;
  Object.assign(mining, { running: true, total: count, current: 0, results: [], notice: null, error: null, found: null, stage: null, outcome: null });
  emit("start");
  try {
    while (mining.current < count && !signal.aborted) {
      mining.current += 1;
      const line = await mineOne(signal);
      if (line) {
        mining.results.push(line);
        await refresh();
        emit("found");
      } else if (!signal.aborted && mining.error) {
        break;
      } else if (!signal.aborted) {
        mining.current -= 1; // retry this block on top of the newer chain
      }
    }
  } finally {
    mining.running = false;
    mining.phase = "idle";
    controller = null;
    emit("end");
  }
}

async function mineOne(signal) {
  mining.phase = "collect";
  mining.tried = 0;
  mining.rate = 0;
  mining.seconds = 0;
  mining.nonce = null;
  mining.hash = null;
  emit("phase");
  let template;
  try {
    template = await api(`/mining/template?address=${state.wallet.address}`);
  } catch (error) {
    mining.error = `Could not start mining: ${error.message}`;
    return null;
  }
  if (signal.aborted) return null;

  mining.phase = "build";
  mining.template = template;
  emit("phase");
  await sleep(450); // a short pause so the new block can be seen before guessing starts
  if (signal.aborted) return null;

  mining.phase = "guess";
  mining.started = performance.now();
  emit("phase");

  // Restart if another miner adds a block first, or after 60 s to include new payments.
  const restart = new AbortController();
  const relay = () => restart.abort();
  signal.addEventListener("abort", relay, { once: true });
  let restartReason = null;
  const watcher = setInterval(async () => {
    if (performance.now() - mining.started > 60000) {
      restartReason = "Taking a fresh block with the newest payments.";
      restart.abort();
      return;
    }
    try {
      const info = await api("/?format=json", { retries: 1 });
      if (info.tip !== template.previous_hash) {
        restartReason = `Another computer added block ${info.height} first. Starting again on top of it.`;
        restart.abort();
      }
    } catch {
      /* keep mining; the share step will tell */
    }
  }, 5000);

  const result = await mineBlock(
    template,
    (p) => {
      mining.tried = p.tried;
      mining.nonce = p.nonce;
      mining.hash = p.hash;
      const seconds = (performance.now() - mining.started) / 1000;
      mining.rate = seconds > 0 ? p.tried / seconds : 0;
      emit("progress");
    },
    restart.signal,
  );
  clearInterval(watcher);
  signal.removeEventListener("abort", relay);
  if (!result) {
    if (restartReason && !signal.aborted) {
      mining.notice = restartReason;
      emit("notice");
    }
    return null;
  }

  const seconds = (performance.now() - mining.started) / 1000;
  const block = { ...template, nonce: result.nonce, hash: result.hash };
  mining.tried = result.tried;
  mining.nonce = result.nonce;
  mining.hash = result.hash;
  mining.found = block;
  mining.seconds = seconds;
  mining.phase = "share";
  mining.outcome = {
    index: block.index,
    nonce: result.nonce,
    hash: result.hash,
    tried: result.tried,
    seconds,
    reward: block.transactions[0].amount,
    payments: block.transactions.length - 1,
  };
  // The three steps after a solution, paced so each one can be read.
  setStage("found");
  emit("solved");
  await sleep(STAGE_PAUSE);
  setStage("mined");
  await sleep(STAGE_PAUSE);
  setStage("sending");

  try {
    const answer = await api("/blocks", { method: "POST", body: { block }, retries: 1 });
    if (answer.message !== "block added") {
      mining.notice = "Another computer added this block first. Trying again on top of theirs.";
      setStage("refused");
      emit("notice");
      return null;
    }
  } catch (error) {
    // A refusal because the chain moved on is normal: try again on top of it.
    // The same refusal twice in a row is a real problem, so show it.
    if (/previous|index|timestamp/.test(error.message) && error.message !== lastRefusal) {
      lastRefusal = error.message;
      mining.notice = "The chain moved on while you were guessing. Trying again on top of it.";
      setStage("refused");
      emit("notice");
      return null;
    }
    lastRefusal = null;
    mining.error = `The node did not accept the block: ${error.message}`;
    setStage("refused");
    return null;
  }
  setStage("sent");
  lastRefusal = null;
  await sleep(mining.current < mining.total ? 1600 : 300);
  return {
    index: block.index,
    hash: block.hash,
    tried: result.tried,
    seconds,
    reward: block.transactions[0].amount,
    payments: block.transactions.length - 1,
  };
}
