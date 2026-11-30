// Learn: short experiments that show the ideas behind every blockchain.
import { newPrivateKey, sign, state, verify, walletFromKey } from "../store.js";
import { HeaderHasher, hashHeader, meetsDifficulty, merkleRoot, sha256Hex } from "../sha256.js";
import { ARROW, esc, fp, GLOSSARY, num, term } from "../ui.js";

const TOPICS = [
  ["basics", "The basics"],
  ["fingerprints", "Fingerprints"],
  ["puzzle", "The mining puzzle"],
  ["past", "Changing the past"],
  ["signatures", "Signatures"],
  ["consensus", "Who decides?"],
  ["words", "Word list"],
];

let root = null;
let stopCurrent = null;

export function render(el, { query }) {
  root = el;
  const topic = TOPICS.some(([k]) => k === query.get("topic")) ? query.get("topic") : "basics";
  el.innerHTML = `
    <div class="page-head">
      <h1>Learn</h1>
      <p>Short experiments that show the ideas behind every blockchain. Everything here runs in your browser.</p>
    </div>
    <div class="learn">
      <nav class="learn-nav" aria-label="Topics">
        ${TOPICS.map(([k, label]) => `<button type="button" data-topic="${k}">${label}</button>`).join("")}
      </nav>
      <div class="lesson" id="lesson"></div>
    </div>`;
  el.querySelector(".learn-nav").addEventListener("click", (e) => {
    const b = e.target.closest("[data-topic]");
    if (b) open(b.dataset.topic, true);
  });
  open(topic);
  return () => {
    stopCurrent?.();
    root = null;
  };
}

export function update() {
  const live = root?.querySelector("#live-network");
  if (live && state.info) live.textContent = networkLine();
}

function open(topic, user) {
  stopCurrent?.();
  stopCurrent = null;
  for (const b of root.querySelectorAll(".learn-nav button")) b.setAttribute("aria-current", b.dataset.topic === topic);
  history.replaceState(null, "", `#learn?topic=${topic}`);
  const lesson = root.querySelector("#lesson");
  LESSONS[topic](lesson);
  if (user && window.innerWidth < 900) lesson.scrollIntoView({ behavior: "smooth", block: "start" });
}

const LESSONS = { basics, fingerprints, puzzle, past, signatures, consensus, words };

// ------------------------------------------------------------ the basics

function basics(el) {
  el.innerHTML = `
    <h2>What is a blockchain, in plain words</h2>
    <p>Imagine a notebook that records every payment ever made, where thousands of people each keep an identical copy.
    Nobody owns the notebook and nobody can secretly rewrite it.</p>
    <svg class="diagram" viewBox="0 0 680 150" role="img" aria-label="Three blocks, each storing the fingerprint of the one before it">
      ${[0, 1, 2]
        .map((i) => {
          const x = 10 + i * 230;
          const codes = ["0000a91f", "00007c2e", "00003b85"];
          return `<rect class="b" x="${x}" y="10" width="190" height="128" rx="8"></rect>
            <text class="t" x="${x + 16}" y="36">Block ${i + 1}</text>
            <text x="${x + 16}" y="62">Payments</text>
            <text class="m" x="${x + 16}" y="82">${["Reward to Alice", "Alice pays Bob 2", "Bob pays Carol 1"][i]}</text>
            <text x="${x + 16}" y="106">Previous: ${i ? codes[i - 1] : "none"}</text>
            <text class="m" x="${x + 16}" y="126">Seal: ${codes[i]}</text>
            ${i ? `<path class="l win" d="M${x - 40} 74h34M${x - 12} 69l6 5-6 5"></path>` : ""}`;
        })
        .join("")}
    </svg>
    <div class="prose">
      <ul>
        <li><b>Pages are ${term("block", "blocks")}.</b> New payments are written on a new page, and each page is sealed with a code
        that depends on everything written on it and on the page before. Change one word on an old page and every seal
        after it breaks, so everyone notices.</li>
        <li><b>${term("mining", "Mining")} is how a page gets added.</b> Sealing a page requires solving a puzzle that takes a lot of
        computer guesses. Whoever solves it first adds the page and is paid in new coins. Because the puzzle is hard,
        nobody can quickly rewrite many pages.</li>
        <li><b>Your wallet is a secret key.</b> It lets you sign payments, like a signature only you can make. Without it,
        nobody can spend your coins, and nobody can undo it for you if you lose it.</li>
      </ul>
      <p>That is all a cryptocurrency like Bitcoin is: this notebook, these rules, and many computers checking each other.
      BapiCoin works the same way, just smaller, so you can see every step. Start with <button class="btn-link" data-next="fingerprints">fingerprints</button>.</p>
    </div>`;
  el.querySelector("[data-next]").addEventListener("click", () => open("fingerprints", true));
}

// ------------------------------------------------------------ fingerprints

function fingerprints(el) {
  el.innerHTML = `
    <h2>Hashes: a fingerprint for any data</h2>
    <p>A hash function turns any text or file into a fixed-length code, its fingerprint. BapiCoin uses SHA-256, the same
    one as Bitcoin. The same input always gives the same fingerprint, a tiny change gives a completely different one,
    and you cannot work backwards from the fingerprint to the input.</p>
    <div class="panel" style="margin-top: 20px; max-width: 640px">
      <label class="field"><span>Type something</span><input class="input" id="fp-in" value="BapiCoin" autocomplete="off"></label>
      <div class="hexgrid" id="fp-grid" style="margin-top: 16px" aria-label="SHA-256 fingerprint"></div>
      <p class="muted small" id="fp-diff" style="margin-top: 12px">Change one letter, or add a space at the end, and watch which characters change.</p>
    </div>`;
  const input = el.querySelector("#fp-in");
  const grid = el.querySelector("#fp-grid");
  let previous = null;
  const paint = () => {
    const hash = sha256Hex(input.value);
    grid.innerHTML = [...hash].map((c, i) => `<span class="${previous && previous[i] !== c ? "changed" : ""}">${c}</span>`).join("");
    if (previous && previous !== hash) {
      const changed = [...hash].filter((c, i) => previous[i] !== c).length;
      el.querySelector("#fp-diff").textContent = `${changed} of 64 characters changed. You cannot predict which ones, so you cannot work backwards.`;
    }
    previous = hash;
  };
  input.addEventListener("input", paint);
  paint();
}

// ------------------------------------------------------------ the puzzle

function puzzle(el) {
  el.innerHTML = `
    <h2>Proof of work: hard to solve, easy to check</h2>
    <p>To mine, you must find a number that, added to the data, gives a fingerprint starting with a certain number of
    zeros. Because fingerprints are unpredictable, the only way is to try number after number. Every extra zero makes
    it about 16 times harder. Checking someone's answer takes just one try.</p>
    <div class="panel" style="margin-top: 20px">
      <div class="grid-even" style="gap: 16px">
        <label class="field"><span>Data</span><input class="input" id="pz-data" value="Alice pays Bob 2 BAPI" autocomplete="off"></label>
        <label class="field"><span>How many zeros at the start? <b id="pz-z-label">5</b></span>
          <input type="range" id="pz-zeros" min="1" max="6" value="5">
          <small id="pz-expect"></small>
        </label>
      </div>
      <div class="row" style="margin-top: 14px"><button class="btn btn-primary" id="pz-go">Start guessing</button><span class="muted small" id="pz-count"></span></div>
      <div class="compare" style="margin: 18px -20px -20px; border-top: 1px solid var(--line)">
        <div class="compare-row"><span>Text</span><span class="hash-full" id="pz-text">–</span></div>
        <div class="compare-row"><span>${term("hash", "Fingerprint")}</span><span class="hash-full" id="pz-hash">–</span></div>
        <div class="verdict" id="pz-verdict"></div>
        <div class="guesses" id="pz-recent"></div>
      </div>
    </div>`;
  const zeros = el.querySelector("#pz-zeros");
  const data = el.querySelector("#pz-data");
  const go = el.querySelector("#pz-go");
  let running = false;
  let frame = 0;
  const expect = () => {
    el.querySelector("#pz-z-label").textContent = zeros.value;
    el.querySelector("#pz-expect").textContent = `Expected tries: about ${num(16 ** Number(zeros.value))}`;
  };
  zeros.addEventListener("input", expect);
  expect();

  const paintHash = (hash, want) => {
    let html = "";
    for (let i = 0; i < hash.length; i++) {
      const c = hash[i];
      if (i < want) html += `<span style="color: ${c === "0" ? "var(--ok)" : "var(--bad)"}; font-weight: 500">${c}</span>`;
      else html += c;
    }
    return html;
  };

  const stop = () => {
    running = false;
    cancelAnimationFrame(frame);
    go.textContent = "Start guessing";
  };
  stopCurrent = stop;

  go.addEventListener("click", () => {
    if (running) return stop();
    running = true;
    go.textContent = "Stop";
    const want = Number(zeros.value);
    const prefix = "0".repeat(want);
    const text = data.value;
    const recent = [];
    let nonce = 0;
    const started = performance.now();
    el.querySelector("#pz-verdict").className = "verdict bad";
    const step = () => {
      const until = performance.now() + 14;
      let hash = "";
      while (performance.now() < until) {
        for (let k = 0; k < 200; k++) {
          hash = sha256Hex(text + nonce);
          if (hash.startsWith(prefix)) {
            const seconds = (performance.now() - started) / 1000;
            el.querySelector("#pz-text").innerHTML = `${esc(text)}<b style="color: var(--accent)">${nonce}</b>`;
            el.querySelector("#pz-hash").innerHTML = paintHash(hash, want);
            el.querySelector("#pz-count").textContent = `${num(nonce + 1)} tries in ${seconds.toFixed(2)} s`;
            const v = el.querySelector("#pz-verdict");
            v.className = "verdict ok";
            v.textContent = `Found: the number ${num(nonce)}. Anyone can check it with one calculation, but finding it took ${num(nonce + 1)} tries.`;
            el.querySelector("#pz-recent").innerHTML = "";
            stop();
            return;
          }
          nonce++;
        }
      }
      recent.unshift(`<div><span class="n">${num(nonce - 1)}</span>${hash}</div>`);
      recent.length = Math.min(recent.length, 6);
      el.querySelector("#pz-text").innerHTML = `${esc(text)}<b style="color: var(--accent)">${nonce - 1}</b>`;
      el.querySelector("#pz-hash").innerHTML = paintHash(hash, want);
      el.querySelector("#pz-count").textContent = `${num(nonce)} tries so far`;
      el.querySelector("#pz-verdict").textContent = `Does not start with ${prefix}. Trying the next number.`;
      el.querySelector("#pz-recent").innerHTML = recent.join("");
      frame = requestAnimationFrame(step);
    };
    frame = requestAnimationFrame(step);
  });
}

// ------------------------------------------------------------ changing the past

const DEMO_DIFFICULTY = 4096;
const EDIT = { block: 2, tx: 1 };

function demoChain() {
  const blocks = [{ index: 0, timestamp: 1770076800, previous_hash: "0".repeat(64), merkle_root: sha256Hex("practice"), difficulty: DEMO_DIFFICULTY, nonce: 0, network: "learn-demo", transactions: [] }];
  blocks[0].hash = hashHeader(blocks[0]);
  const pays = [
    [{ from: "new coins", to: "Alice", amount: 3 }],
    [{ from: "new coins", to: "Bob", amount: 3 }, { from: "Alice", to: "Bob", amount: 2 }],
    [{ from: "new coins", to: "Alice", amount: 3 }, { from: "Bob", to: "Carol", amount: 1 }],
    [{ from: "new coins", to: "Carol", amount: 3 }],
  ];
  pays.forEach((txs, i) => {
    const prev = blocks[blocks.length - 1];
    const b = { index: i + 1, timestamp: prev.timestamp + 30 * (i + 1), previous_hash: prev.hash, merkle_root: merkleRoot(txs), difficulty: DEMO_DIFFICULTY, nonce: 0, network: "learn-demo", transactions: txs };
    const hasher = new HeaderHasher(b);
    while (!meetsDifficulty(hasher.hashHex(b.nonce), DEMO_DIFFICULTY)) b.nonce++;
    b.hash = hasher.hashHex(b.nonce);
    blocks.push(b);
  });
  return blocks;
}

function past(el) {
  let chain = demoChain();
  const originalHashes = chain.map((b) => b.hash);
  let guesses = 0;
  let busy = null;
  let frame = 0;
  stopCurrent = () => cancelAnimationFrame(frame);

  el.innerHTML = `
    <h2>Why nobody can secretly change old payments</h2>
    <p>Below is a small practice chain made just for this example. In block 2, Alice paid Bob 2 BAPI. Play the cheater:
    change that amount, then try to cover it up. Every check is recalculated as you go.</p>
    <div class="demo-chain" id="demo" style="margin-top: 20px"></div>
    <div class="callout" id="demo-msg" style="margin-top: 14px"></div>
    <div class="row" style="margin-top: 14px"><button class="btn btn-sm" id="demo-reset">Start over</button><span class="muted small" id="demo-count"></span></div>`;

  const status = (b, i) => {
    const prev = chain[i - 1];
    return {
      pay: merkleRoot(b.transactions) === b.merkle_root,
      seal: hashHeader(b) === b.hash && meetsDifficulty(b.hash, b.difficulty),
      link: b.previous_hash === prev.hash,
    };
  };

  const card = (b, i) => {
    const s = status(b, i);
    const broken = !(s.pay && s.seal && s.link);
    let action = `<span class="muted small">Valid</span>`;
    if (busy === i) action = `<span class="small">Guessing… <span class="mono" id="demo-nonce">${num(b.nonce)}</span></span>`;
    else if (!s.pay || !s.link) action = `<button class="btn btn-sm" data-fix="${i}">Update the header</button>`;
    else if (!s.seal) action = `<button class="btn btn-sm btn-primary" data-mine="${i}">Mine it again</button>`;
    const pays = b.transactions
      .map((tx, k) => {
        if (i === EDIT.block && k === EDIT.tx)
          return `<div class="pay">${tx.from} pays ${tx.to} <input id="demo-amount" inputmode="decimal" value="${tx.amount}" aria-label="Amount Alice pays Bob"> BAPI</div>`;
        return `<div class="pay">${tx.from === "new coins" ? `Reward: ${tx.amount} to ${tx.to}` : `${tx.from} pays ${tx.to} ${tx.amount} BAPI`}</div>`;
      })
      .join("");
    const check = (ok, label) => `<div class="${ok ? "" : "bad"}"><span class="dot"></span>${label}</div>`;
    return `
      <div class="dblk${broken ? " broken" : ""}" data-i="${i}">
        <div class="dblk-head"><b>Block ${i}</b>${fp(b.hash, 8, b.hash !== originalHashes[i] ? "changed" : "")}</div>
        <div class="dblk-body">${pays}</div>
        <div class="dblk-meta">
          <div class="r"><span>Previous</span>${fp(b.previous_hash, 8)}</div>
          <div class="r"><span>Guess</span><span class="mono">${num(b.nonce)}</span></div>
        </div>
        <div class="dblk-checks">
          ${check(s.pay, "Payments match header")}
          ${check(s.seal, "Puzzle solved")}
          ${check(s.link, `Points to block ${i - 1}`)}
        </div>
        <div class="dblk-act">${action}</div>
      </div>`;
  };

  const paint = () => {
    const demo = el.querySelector("#demo");
    const focused = document.activeElement?.id === "demo-amount";
    const caret = focused ? document.activeElement.selectionStart : null;
    demo.innerHTML = chain
      .slice(1)
      .map((b, k) => {
        const i = k + 1;
        const link = i === 1 ? "" : `<div class="link${status(b, i).link ? "" : " broken"}"></div>`;
        return link + card(b, i);
      })
      .join("");
    if (focused) {
      const input = demo.querySelector("#demo-amount");
      input.focus();
      input.setSelectionRange(caret, caret);
    }
    const all = chain.slice(1).map((b, k) => status(b, k + 1));
    const valid = all.every((s) => s.pay && s.seal && s.link);
    const changed = chain[EDIT.block].transactions[EDIT.tx].amount !== 2;
    const msg = el.querySelector("#demo-msg");
    const redone = chain.filter((b, i) => b.hash !== originalHashes[i]).length;
    el.querySelector("#demo-count").textContent = guesses ? `Guesses spent on cheating: ${num(guesses)}` : "";
    if (valid && !changed) {
      msg.className = "callout ok";
      msg.textContent = "The chain is valid: every block passes every check. Change the amount in block 2 to play the cheater.";
    } else if (valid) {
      msg.className = "callout";
      msg.innerHTML = `You rewrote ${redone} block${redone > 1 ? "s" : ""} with ${num(guesses)} guesses, and the chain looks valid again.
        It worked only because this practice chain is tiny and easy, and nobody else is adding blocks. On a real network the puzzle
        takes millions of guesses per block and honest miners add a new block every 30 seconds, so a cheater would have to
        out-guess everyone else together. That is what makes the past so hard to change.`;
    } else if (!all[EDIT.block - 1].pay) {
      msg.className = "callout bad";
      msg.textContent = "Every computer in the network would reject this chain: block 2's payments no longer match the summary in its header. Try to hide it with Update the header.";
    } else if (!all[EDIT.block - 1].seal || chain.some((b, i) => i > 0 && !status(b, i).seal)) {
      msg.className = "callout bad";
      msg.textContent = "Updating the header gave the block a new fingerprint, and the new fingerprint does not solve the puzzle. The cheater has to mine it again.";
    } else {
      msg.className = "callout bad";
      msg.textContent = "The next block still points to the old fingerprint, so the link is broken. To fix it, the cheater has to update that block too, which changes its fingerprint, and so on to the end of the chain.";
    }
  };

  const mineAgain = (i) => {
    const b = chain[i];
    const hasher = new HeaderHasher(b);
    busy = i;
    b.nonce = 0;
    paint();
    const step = () => {
      for (let k = 0; k < 60; k++) {
        guesses++;
        const h = hasher.hashHex(b.nonce);
        if (meetsDifficulty(h, b.difficulty)) {
          b.hash = h;
          busy = null;
          paint();
          return;
        }
        b.nonce++;
      }
      const n = el.querySelector("#demo-nonce");
      if (n) n.textContent = num(b.nonce);
      frame = requestAnimationFrame(step);
    };
    frame = requestAnimationFrame(step);
  };

  el.querySelector("#demo").addEventListener("input", (e) => {
    if (e.target.id !== "demo-amount") return;
    const value = Number(e.target.value.replace(",", "."));
    if (!Number.isFinite(value)) return;
    chain[EDIT.block].transactions[EDIT.tx].amount = value;
    paint();
  });
  el.querySelector("#demo").addEventListener("click", (e) => {
    if (busy !== null) return;
    const fix = e.target.closest("[data-fix]");
    const mine = e.target.closest("[data-mine]");
    if (fix) {
      const i = Number(fix.dataset.fix);
      const b = chain[i];
      b.merkle_root = merkleRoot(b.transactions);
      b.previous_hash = chain[i - 1].hash;
      b.hash = hashHeader(b);
      paint();
    } else if (mine) {
      mineAgain(Number(mine.dataset.mine));
    }
  });
  el.querySelector("#demo-reset").addEventListener("click", () => {
    cancelAnimationFrame(frame);
    busy = null;
    chain = demoChain();
    guesses = 0;
    paint();
  });
  paint();
}

// ------------------------------------------------------------ signatures

async function signatures(el) {
  const demo = await walletFromKey(newPrivateKey());
  el.innerHTML = `
    <h2>Digital signatures: proving a payment is really yours</h2>
    <p>Your private key can sign a message. Anyone with your public key can check the signature, but only your private
    key can create it. If even one character of the message changes, the signature no longer fits. That is how the
    network knows a payment was really made by the owner of the coins.</p>
    <h3 style="margin: 22px 0 10px">1. The owner signs</h3>
    <div class="sig-flow">
      <div class="sig-box">
        <div class="label">Message</div>
        <input class="input" id="sg-msg" value="Pay Bob 2 BAPI" autocomplete="off">
        <div class="label" style="margin-top: 12px">${term("privatekey", "Private key")} (secret)</div>
        <div class="hash-full muted">${"•".repeat(32)}</div>
      </div>
      <div class="arrow">${ARROW}</div>
      <div class="sig-box">
        <div class="label">${term("signature", "Signature")}</div>
        <div class="hash-full" id="sg-sig" style="color: var(--accent)"></div>
      </div>
    </div>
    <h3 style="margin: 26px 0 10px">2. Anyone checks</h3>
    <div class="sig-flow">
      <div class="sig-box">
        <div class="label">Message as received. Change it, as a cheater would.</div>
        <input class="input" id="sg-check" value="Pay Bob 2 BAPI" autocomplete="off">
        <div class="label" style="margin-top: 12px">${term("publickey", "Public key")}</div>
        <div class="hash-full">${demo.publicKey}</div>
      </div>
      <div class="arrow">${ARROW}</div>
      <div class="sig-box" id="sg-result"></div>
    </div>`;
  const msg = el.querySelector("#sg-msg");
  const check = el.querySelector("#sg-check");
  let signature = "";
  let run = 0;
  const recheck = async () => {
    const id = ++run;
    const ok = await verify(demo.publicKey, check.value, signature);
    if (id !== run) return;
    el.querySelector("#sg-result").innerHTML = ok
      ? `<span class="badge ok">Valid</span><p style="margin-top: 10px">The signature fits this message, so the network accepts it.</p>`
      : `<span class="badge bad">Rejected</span><p style="margin-top: 10px">The signature does not fit this message. Without the private key, nobody can make one that does.</p>`;
  };
  const resign = async () => {
    signature = await sign(demo.privateKey, msg.value);
    el.querySelector("#sg-sig").textContent = signature;
    check.value = msg.value;
    recheck();
  };
  msg.addEventListener("input", resign);
  check.addEventListener("input", recheck);
  resign();
}

// ------------------------------------------------------------ consensus

function networkLine() {
  const i = state.info;
  return i ? `This network right now: ${num(i.height + 1)} blocks, connected to ${num(i.peers.length)} other node${i.peers.length === 1 ? "" : "s"}.` : "";
}

function consensus(el) {
  const box = (x, y, label, cls = "") => `<rect class="b ${cls}" x="${x}" y="${y}" width="84" height="40" rx="6"></rect><text class="t" x="${x + 42}" y="${y + 25}" text-anchor="middle">${label}</text>`;
  el.innerHTML = `
    <h2>Consensus: agreeing without a boss</h2>
    <p>No bank or company runs a blockchain. Many computers, called ${term("node", "nodes")}, each keep a full copy, and all
    follow the same rules.</p>
    <svg class="diagram" viewBox="0 0 680 190" role="img" aria-label="The chain splits after block 3; the branch with more blocks wins">
      ${box(8, 70, "Block 1", "win")}${box(128, 70, "Block 2", "win")}${box(248, 70, "Block 3", "win")}
      ${box(380, 18, "Block 4", "win")}${box(500, 18, "Block 5", "win")}
      ${box(380, 124, "Block 4", "lose")}
      <path class="l win" d="M92 90h36M212 90h36M332 90c24 0 24-52 48-52M464 38h36"></path>
      <path class="l" d="M332 90c24 0 24 54 48 54" stroke-dasharray="4 3"></path>
      <text class="m" x="592" y="42">more work: kept</text>
      <text class="m" x="474" y="148">fewer blocks: dropped,</text>
      <text class="m" x="474" y="164">its payments go back</text>
      <text class="m" x="474" y="180">to the waiting list</text>
    </svg>
    <div class="prose">
      <ul>
        <li><b>Check everything.</b> Each node checks every block and payment itself and ignores anything that breaks the rules.</li>
        <li><b>Pass it on.</b> New payments and blocks are passed from node to node until everyone has them.</li>
        <li><b>The most work wins.</b> Sometimes two miners find a block at the same moment and the chain splits in two.
        Every node then follows the branch with the most mining work behind it. Payments from the losing branch go back
        to the waiting list, so nothing is lost.</li>
      </ul>
      <p>To cheat, you would need more computing power than all honest miners together, which is called a 51% attack.
      On a small network like this one that is easy, which is why BapiCoin is only for learning.</p>
      <p class="muted small" id="live-network">${networkLine()}</p>
    </div>`;
}

// ------------------------------------------------------------ word list

function words(el) {
  const order = ["block", "blockchain", "hash", "previous", "mining", "nonce", "difficulty", "target", "reward", "fee", "mempool", "privatekey", "publickey", "address", "name", "signature", "node", "merkle", "consensus"];
  el.innerHTML = `
    <h2>Word list</h2>
    <p>The words used on this site, in plain language. Underlined words anywhere on the site show these explanations when you point at them.</p>
    <dl class="terms">${order.map((k) => `<div><dt>${esc(GLOSSARY[k][0])}</dt><dd>${esc(GLOSSARY[k][1])}</dd></div>`).join("")}</dl>`;
}
