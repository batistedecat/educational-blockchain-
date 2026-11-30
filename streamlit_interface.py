# BapiCoin web frontend (Streamlit)
# by: Batiste Decat, started 3 Feb 2026
#
# Web interface for a BapiCoin node: wallet, mining, payments, a block
# explorer and interactive explanations of how the chain works.
#
# The node URL comes from the environment variable BAPICOIN_NODE_URL or
# `node_url` in .streamlit/secrets.toml.
import copy
import json
import os
import time
from datetime import datetime, timezone
from decimal import Decimal

import pandas as pd
import requests
import streamlit as st

from bapicoin import block as blk
from bapicoin import crypto
from bapicoin.chain import Blockchain
from bapicoin.params import COIN, Params
from bapicoin.transaction import (
    ValidationError,
    create_transaction,
    format_amount,
    is_coinbase,
    tx_id,
)

DEFAULT_NODE_URL = "https://bapicoin-blockchain.onrender.com"
MINING_CHUNK = 50_000  # nonces tried between two progress updates

st.set_page_config(page_title="BapiCoin", layout="wide")


# ================================================================ helpers

def node_url() -> str:
    try:
        from_secrets = st.secrets.get("node_url")
    except Exception:  # no secrets file
        from_secrets = None
    return (os.environ.get("BAPICOIN_NODE_URL") or from_secrets or DEFAULT_NODE_URL).rstrip("/")


URL = node_url()


def api(method: str, path: str, timeout: float = 30, retries: int = 3, **kwargs):
    """Call the node. Returns (data, error_message).

    Retries with backoff, because a free Render server can take about a
    minute to wake up."""
    delay, last_error = 2, "unknown error"
    for attempt in range(retries):
        try:
            response = requests.request(method, URL + path, timeout=timeout, **kwargs)
            try:
                data = response.json()
            except ValueError:
                data = {}
            if response.ok:
                return data, None
            last_error = data.get("error") or data.get("message") or f"HTTP {response.status_code}"
            if response.status_code < 500:
                return None, last_error  # our request was wrong: retrying won't help
        except requests.RequestException as error:
            last_error = f"could not reach the node ({error.__class__.__name__})"
        if attempt < retries - 1:
            time.sleep(delay)
            delay *= 2
    return None, last_error


@st.cache_data(ttl=5, show_spinner=False)
def cached_get(path: str, timeout: float = 30):
    return api("GET", path, timeout=timeout)


def refresh():
    cached_get.clear()


def short(text: str, n: int = 10) -> str:
    return text[:n] + "…" if isinstance(text, str) and len(text) > n else text


def when(timestamp: int) -> str:
    return datetime.fromtimestamp(timestamp, timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def compact(n: int) -> str:
    for size, suffix in ((10**9, "B"), (10**6, "M"), (10**3, "k")):
        if n >= size:
            return f"{n / size:.1f}{suffix}"
    return str(n)


def bapi(units: int) -> str:
    return f"{format_amount(units)} BAPI"


def to_units(value: float) -> int:
    return int(Decimal(f"{value:.8f}") * COIN)


def leading_zero_bits(hex_hash: str) -> int:
    return 256 - int(hex_hash, 16).bit_length()


def my_key() -> str:
    return st.session_state.private_key


def my_address() -> str:
    return crypto.address_from_private_key(my_key())


# ============================================================ wallet setup

# A test wallet is created automatically for each browser session.
if "private_key" not in st.session_state:
    st.session_state.private_key = crypto.generate_private_key()

ADDRESS = my_address()

# ================================================================== node

with st.spinner("Connecting to the node. An idle server can take up to a minute to respond.", show_time=True):
    info, info_error = cached_get("/", timeout=60)
ONLINE = info_error is None

balance_info = None
if ONLINE:
    balance_info, _ = cached_get(f"/balance/{ADDRESS}")
BALANCE = balance_info["balance"] if balance_info else 0

# ================================================================ sidebar

with st.sidebar:
    st.subheader("Your wallet")
    st.caption("Your address. Share it so others can send you coins (use the copy icon).")
    st.code(ADDRESS, language=None, wrap_lines=True)
    st.metric("Balance", bapi(BALANCE))
    if st.button("Refresh", width="stretch"):
        refresh()
        st.rerun()
    st.divider()
    st.subheader("Network")
    if ONLINE:
        a, b = st.columns(2)
        a.metric("Blocks", info["height"] + 1, help="How many blocks the chain has. Each block holds a group of payments.")
        b.metric("Waiting", info["mempool_size"], help="Payments sent but not yet put into a block.")
        a.metric("Difficulty", compact(info["difficulty"]), help=f"How many guesses it takes, on average, to mine one block: {info['difficulty']:,}.")
        b.metric("Peers", len(info["peers"]), help="Other computers running a copy of the chain.")
        st.caption(f"Node: `{URL}`")
    else:
        st.error(f"Cannot reach the node: {info_error}")
        st.caption("The Learn section still works offline.")

# ================================================================= header

st.title("BapiCoin")
st.write(
    "BapiCoin is a small cryptocurrency built to show how blockchains like Bitcoin work. "
    "You get a wallet automatically. Mine blocks to earn coins, send them to others, and look inside the chain. "
    "The coins are for practice only and have no real value."
)

with st.expander("New to this? What is a blockchain, in plain words"):
    st.markdown(
        """
Imagine a notebook that records every payment ever made, where **thousands of people each keep an identical
copy**. Nobody owns the notebook and nobody can secretly rewrite it.

- **Pages are blocks.** New payments are written on a new page, and each page is sealed with a code that depends
  on everything written on it and on the page before. Change one word on an old page and every seal after it
  breaks, so everyone notices.
- **Mining is how a page gets added.** Sealing a page requires solving a puzzle that takes a lot of computer
  guesses. Whoever solves it first adds the page and is paid in new coins. Because the puzzle is hard, nobody
  can quickly rewrite many pages.
- **Your wallet is a secret key.** It lets you sign payments, like a signature only you can make. Without it,
  nobody can spend your coins, and nobody can undo it for you if you lose it.

That is all a cryptocurrency like Bitcoin is: this notebook, these rules, and many computers checking each other.
BapiCoin works exactly the same way, just smaller, so you can see every step.
"""
    )

pending_count = (balance_info["next_nonce"] - balance_info["nonce"]) if balance_info else 0
if ONLINE:
    if BALANCE == 0 and pending_count == 0:
        next_step = "Next step: open **Mine** and mine your first block to receive 3 BAPI."
    elif pending_count:
        next_step = "Next step: your payment is waiting. Mine a block to make it final."
    else:
        next_step = "Next step: send some BAPI to a friend in **Send**, or explore the chain in **Explorer**."
    st.markdown(next_step)

tab_mine, tab_send, tab_wallet, tab_explore, tab_learn = st.tabs(
    ["Mine", "Send", "Wallet", "Explorer", "Learn"]
)


def need_network():
    st.warning("This part needs a connection to the node. Press Refresh in the sidebar to try again.")


# ================================================================== MINE

def mine_one_block(number: int, total: int):
    """Mine one block on this page's server and submit it.

    Returns a one-line summary if the block was added, otherwise None."""
    template, error = api("GET", f"/mining/template?address={ADDRESS}")
    if error:
        st.error(f"Could not start mining: {error}")
        return None

    with st.status(f"Mining block {template['index']} ({number} of {total})", expanded=True) as status:
        st.caption(
            "Searching for a number that gives this block a fingerprint (hash) below the target. "
            "Each guess changes the fingerprint completely, so the only way is to keep trying."
        )
        progress = st.empty()
        started = time.monotonic()
        nonce, block = 0, None
        while block is None:
            block = blk.mine(template, start_nonce=nonce, max_tries=MINING_CHUNK)
            if block is None:
                nonce += MINING_CHUNK
                sample = blk.hash_header({**template, "nonce": nonce})
                elapsed = time.monotonic() - started
                progress.markdown(
                    f"Guesses so far: **{nonce:,}** ({nonce / max(elapsed, 0.001):,.0f} per second)  \n"
                    f"Latest fingerprint: `{sample}`"
                )
                if elapsed > 60:  # take a fresh template with the newest payments
                    template, error = api("GET", f"/mining/template?address={ADDRESS}")
                    if error:
                        status.update(label=f"Mining stopped: {error}", state="error")
                        return None
                    nonce, started = 0, time.monotonic()
        elapsed = time.monotonic() - started
        progress.markdown(
            f"Found after **{block['nonce'] + 1:,}** guesses in {elapsed:.1f} seconds.  \n"
            f"Winning fingerprint: `{block['hash']}`"
        )
        result, error = api("POST", "/blocks", json={"block": block}, retries=1)
        if error:
            status.update(label=f"The node did not accept the block: {error}", state="error")
            return None
        if result.get("message") != "block added":
            status.update(label="Someone else mined this block first. Try again.", state="error")
            return None
        reward = block["transactions"][0]["amount"]
        confirmed = len(block["transactions"]) - 1
        summary = (
            f"Block {block['index']}: {block['nonce'] + 1:,} guesses, {elapsed:.1f} s, earned {bapi(reward)}"
            + (f", {confirmed} payment(s) made final" if confirmed else "")
        )
        status.update(label=summary, state="complete", expanded=False)
        return summary


def mine_and_rerun(how_many: int) -> None:
    summaries = [line for i in range(1, how_many + 1) if (line := mine_one_block(i, how_many))]
    if summaries:
        st.session_state.mine_report = summaries
        refresh()
        st.rerun()  # redraw everything with the new balance and chain


with tab_mine:
    st.subheader("Mine")
    st.write(
        "Mining is how new blocks are added to the chain. To add a block, a computer has to win a guessing "
        "game: find a number that gives the block a fingerprint starting with enough zeros. "
        "Whoever finds it first gets **3 BAPI** plus the tips of the payments in that block."
    )
    if not ONLINE:
        need_network()
    else:
        report = st.session_state.pop("mine_report", None)
        if report:
            st.success(f"Mined {len(report)} block(s). Your balance is now {bapi(BALANCE)}.")
            for line in report:
                st.text(line)

        how_many = st.segmented_control("How many blocks?", [1, 3, 5, 10], default=1)
        if st.button("Start mining", type="primary"):
            mine_and_rerun(how_many or 1)
        st.caption(
            f"One block takes about {info['difficulty']:,} guesses. "
            "That usually means a few seconds here."
        )

        with st.expander("What happens when I press Start mining?"):
            st.markdown(
                """
1. **Collect payments.** The app takes the payments that are waiting and adds one more: a reward of
   3 BAPI to your address.
2. **Make a block.** The block contains those payments, the fingerprint of the previous block (this is what
   links the blocks into a chain), the time, and an empty slot for a number called the *nonce*.
3. **Guess.** It puts a number in the slot and calculates the block's fingerprint with SHA-256. If the
   fingerprint is small enough, the block is valid. If not, it tries the next number. It usually needs
   about a million tries.
4. **Share.** The finished block is sent to the network. Other computers check it with a single calculation
   and add it to their copy of the chain. Your reward is now part of the chain.

If many blocks are mined quickly, the game automatically gets harder, so that a new block appears about
every 30 seconds. The guessing here runs on the website's server. You can also mine on your own computer
with `python -m bapicoin mine`.
"""
            )

# ================================================================== SEND

def confirm_pending_payments(key: str) -> None:
    """A shortcut to make waiting payments final without switching tabs."""
    if pending_count:
        st.info(f"You have {pending_count} payment(s) waiting. They become final when the next block is mined.")
        if st.button("Mine a block now", key=key):
            mine_and_rerun(1)


with tab_send:
    st.subheader("Send")
    if not ONLINE:
        need_network()
    elif BALANCE == 0 and pending_count == 0:
        st.info("You don't have any coins yet. Mine a block in the Mine tab first; it only takes a few seconds.")
    else:
        st.write(
            f"You have **{bapi(BALANCE)}**. To pay someone, you need their address. "
            "They can find it in the sidebar of this page on their own device."
        )
        with st.form("send_form", clear_on_submit=False):
            recipient = st.text_input("Their address", placeholder="bapi...")
            c1, c2 = st.columns(2)
            amount = c1.number_input("Amount (BAPI)", min_value=0.0001, value=1.0, step=0.5, format="%.4f")
            fee = c2.number_input(
                "Tip for the miner (BAPI)", min_value=0.0, value=0.0001, step=0.0001, format="%.4f",
                help="Miners choose which payments to put in their block. A tip (called a fee) makes yours more attractive.",
            )
            send = st.form_submit_button("Send", type="primary")
        if send:
            try:
                recipient = recipient.strip()
                if not crypto.is_valid_address(recipient):
                    raise ValidationError("That is not a valid address. An address starts with 'bapi' and has 44 characters in total.")
                if recipient == ADDRESS:
                    raise ValidationError("That is your own address. Enter someone else's.")
                nonce_info, error = api("GET", f"/balance/{ADDRESS}")
                if error:
                    raise ValidationError(error)
                tx = create_transaction(
                    my_key(), recipient, to_units(amount), to_units(fee), nonce_info["next_nonce"], info["network"]
                )
            except ValidationError as error:
                st.error(str(error))
            else:
                result, error = api("POST", "/transactions/new", json=tx, retries=1)
                if error:
                    if "insufficient funds" in error:
                        error = "You don't have enough BAPI for this amount plus the tip."
                    st.error(f"Payment refused: {error}")
                else:
                    st.session_state.send_report = {"tx": tx, "tx_id": result["tx_id"]}
                    refresh()
                    st.rerun()  # redraw with the new balance and the waiting payment

        report = st.session_state.pop("send_report", None)
        if report:
            tx = report["tx"]
            st.success(
                f"Payment of {bapi(tx['amount'])} sent. It is now waiting to be put into a block. "
                "Mine a block to make it final."
            )
            with st.expander("What did my wallet just do?"):
                st.write(
                    "Your wallet created the payment below and **signed** it with your secret key. "
                    "A signature works like a seal that only your key can make, but anyone can check. "
                    "Every computer in the network checks it, so nobody can change the amount or "
                    "spend your coins without your key. The *nonce* counts how many payments you have "
                    "sent, so the same payment can never be used twice."
                )
                st.json(tx)
                st.caption(f"Payment id: `{report['tx_id']}`")
        confirm_pending_payments("confirm_send")

# ================================================================ WALLET

with tab_wallet:
    st.subheader("Wallet")
    st.write(
        "Your wallet is really just one secret number, your **private key**. From it, two other values are "
        "calculated. You can go from the private key to the address, but never back."
    )

    public_key = crypto.public_key_from_private(my_key())
    k1, k2, k3 = st.columns(3)
    with k1:
        st.markdown("**1. Private key (secret)**")
        if st.toggle("Show"):
            st.code(my_key(), language=None, wrap_lines=True)
        else:
            st.code("•" * 32, language=None)
        st.caption("Like a password that can never be reset. Whoever has it controls the coins.")
    with k2:
        st.markdown("**2. Public key**")
        st.code(public_key, language=None, wrap_lines=True)
        st.caption("Calculated from the private key. Others use it to check your signatures.")
    with k3:
        st.markdown("**3. Address**")
        st.code(ADDRESS, language=None, wrap_lines=True)
        st.caption("A short fingerprint of the public key. This is what you share to get paid.")

    if ONLINE and balance_info:
        b1, b2, b3 = st.columns(3)
        b1.metric("Balance", bapi(balance_info["balance"]))
        b2.metric("Payments sent", balance_info["nonce"])
        b3.metric("Waiting", pending_count)
        confirm_pending_payments("confirm_wallet")

        st.markdown("**History** (last 100 blocks)")
        start = max(0, info["height"] - 99)
        recent, _ = cached_get(f"/blocks?start={start}&limit=100")
        pending, _ = cached_get("/mempool")
        rows = []
        for tx in (pending or {}).get("transactions", []):
            if ADDRESS in (tx["sender"], tx["recipient"]):
                sent = tx["sender"] == ADDRESS
                rows.append({"what": "Sent" if sent else "Received", "amount (BAPI)": f"{'-' if sent else '+'}{format_amount(tx['amount'])}", "other address": short(tx["recipient"] if sent else tx["sender"], 16), "status": "waiting", "time": ""})
        for b in reversed((recent or {}).get("blocks", [])):
            for tx in b["transactions"]:
                if ADDRESS in (tx["sender"], tx["recipient"]):
                    sent = tx["sender"] == ADDRESS
                    kind = "Mining reward" if is_coinbase(tx) else ("Sent" if sent else "Received")
                    other = "" if is_coinbase(tx) else short(tx["recipient"] if sent else tx["sender"], 16)
                    rows.append({"what": kind, "amount (BAPI)": f"{'-' if sent else '+'}{format_amount(tx['amount'])}", "other address": other, "status": f"final (block {b['index']})", "time": when(b["timestamp"])})
        if rows:
            st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
        else:
            st.caption("Nothing yet.")

    st.markdown("**Keep this wallet**")
    st.write(
        "This wallet only exists in this browser tab. If you close the tab, it is gone. "
        "Download the key file to keep it and load it again later."
    )
    st.download_button(
        "Download wallet.json",
        data=json.dumps({"private_key": my_key()}, indent=2),
        file_name="wallet.json",
        mime="application/json",
    )
    with st.expander("Load a saved wallet or start a new one"):
        uploaded = st.file_uploader("Load wallet.json", type="json")
        if uploaded is not None and st.button("Load this wallet"):
            try:
                key = json.loads(uploaded.getvalue())["private_key"]
                crypto.address_from_private_key(key)
                st.session_state.private_key = key
                refresh()
                st.rerun()
            except (ValueError, KeyError, TypeError):
                st.error("That file is not a BapiCoin wallet.")
        st.caption("A new wallet replaces this one. Download this one first if you want to keep its coins.")
        if st.button("Start a new wallet"):
            st.session_state.private_key = crypto.generate_private_key()
            refresh()
            st.rerun()
    st.caption(
        "Practice only: on this website the key passes through the site's server. Real wallets keep the key on "
        "your own device, like the command-line wallet (`python -m bapicoin wallet`)."
    )

# ============================================================== EXPLORER

with tab_explore:
    st.subheader("Explorer")
    st.write("Everything in the chain is public. Here you can look inside every block and check it yourself.")
    if not ONLINE:
        need_network()
    else:
        start = max(0, info["height"] - 49)
        data, error = cached_get(f"/blocks?start={start}&limit=50")
        if error:
            st.error(f"Could not load the blocks: {error}")
        else:
            blocks = data["blocks"]
            st.markdown("**How the blocks are linked**")
            st.caption(
                "Each block stores the fingerprint of the block before it (\"previous\"). "
                "If someone changes an old block, its fingerprint changes and the next block no longer points to it."
            )
            chain_view = blocks[-5:]
            cols = st.columns(len(chain_view))
            for col, b in zip(cols, chain_view):
                with col.container(border=True):
                    st.markdown(f"**Block {b['index']}**")
                    st.caption(f"previous  `{short(b['previous_hash'], 10)}`  \nfingerprint  `{short(b['hash'], 10)}`")

            st.markdown("**Latest blocks**")
            table = pd.DataFrame(
                [
                    {
                        "block": b["index"],
                        "time": when(b["timestamp"]),
                        "payments": len(b["transactions"]),
                        "mined by": "" if not b["transactions"] else ("you" if b["transactions"][0]["recipient"] == ADDRESS else short(b["transactions"][0]["recipient"], 16)),
                        "fingerprint (hash)": short(b["hash"], 24),
                    }
                    for b in reversed(blocks)
                ]
            )
            st.dataframe(table, hide_index=True, width="stretch")

            chosen = st.selectbox("Open a block", [b["index"] for b in reversed(blocks)], format_func=lambda i: f"Block {i}")
            b = next(x for x in blocks if x["index"] == chosen)
            h1, h2 = st.columns([3, 2])
            with h1:
                st.markdown("**What is in the block header**")
                explain = {
                    "index": "Block number",
                    "timestamp": when(b["timestamp"]),
                    "previous_hash": "Fingerprint of the previous block",
                    "merkle_root": "One fingerprint of all the payments in this block",
                    "difficulty": "How hard this block was to mine",
                    "nonce": "The winning guess",
                    "network": "Which BapiCoin network",
                }
                st.dataframe(
                    pd.DataFrame([{"field": k, "value": str(b[k]), "meaning": v} for k, v in explain.items()]),
                    hide_index=True, width="stretch",
                )
            with h2:
                st.markdown("**Check it yourself**")
                if b["index"] == 0:
                    st.caption("Block 0 is the starting block. It is built into every node, so it needs no mining.")
                checks = [("The fingerprint matches the block's contents", blk.hash_header(b) == b["hash"])]
                if b["index"] > 0:
                    checks.append(("The guessing puzzle was really solved", blk.meets_difficulty(b["hash"], b["difficulty"])))
                    checks.append(("The payments match the block header", blk.merkle_root(b["transactions"]) == b["merkle_root"]))
                st.dataframe(
                    pd.DataFrame([{"check": name, "result": "OK" if ok else "FAILED"} for name, ok in checks]),
                    hide_index=True, width="stretch",
                )
                st.caption("Calculated by this page from the block's data. You don't have to trust the node.")
            st.markdown("**Payments in this block**")
            if b["transactions"]:
                st.dataframe(
                    pd.DataFrame(
                        [
                            {
                                "type": "mining reward" if is_coinbase(tx) else "payment",
                                "from": "new coins" if is_coinbase(tx) else short(tx["sender"], 16),
                                "to": short(tx["recipient"], 16),
                                "amount (BAPI)": format_amount(tx["amount"]),
                                "tip (BAPI)": format_amount(tx["fee"]),
                            }
                            for tx in b["transactions"]
                        ]
                    ),
                    hide_index=True, width="stretch",
                )
                st.caption("The first entry of every block is the miner's reward: the only way new coins are created.")
            else:
                st.caption("The starting block has no payments.")
            with st.expander("Show the raw data"):
                st.json(b)

        st.markdown("**Payments waiting for a block**")
        pending, _ = cached_get("/mempool")
        if pending and pending["transactions"]:
            st.dataframe(
                pd.DataFrame(
                    [
                        {"from": short(tx["sender"], 16), "to": short(tx["recipient"], 16), "amount (BAPI)": format_amount(tx["amount"]), "tip (BAPI)": format_amount(tx["fee"])}
                        for tx in pending["transactions"]
                    ]
                ),
                hide_index=True, width="stretch",
            )
        else:
            st.caption("None at the moment.")

        st.markdown("**Look up any address**")
        lookup = st.text_input("Address", placeholder="bapi...", label_visibility="collapsed")
        if lookup.strip():
            found, error = api("GET", f"/balance/{lookup.strip()}")
            st.write(f"Balance: {found['balance_bapi']} BAPI. Payments sent: {found['nonce']}." if found else f":red[{error}]")

# ================================================================= LEARN

@st.cache_resource(show_spinner=False)
def demo_chain():
    """A small local blockchain, independent of the network, used in the 'Changing the past' example."""
    params = Params(network_id="learn-demo", initial_difficulty=2**12, min_difficulty=2**12)
    chain = Blockchain(params)
    alice, bob = crypto.generate_private_key(), crypto.generate_private_key()
    alice_addr, bob_addr = crypto.address_from_private_key(alice), crypto.address_from_private_key(bob)
    chain.mine_block(alice_addr)
    chain.add_transaction(create_transaction(alice, bob_addr, 2 * COIN, 0, 0, params.network_id))
    chain.mine_block(alice_addr)
    chain.mine_block(bob_addr)
    return chain


with tab_learn:
    st.subheader("Learn")
    st.write("Short experiments that show the ideas behind every blockchain. Pick one.")
    lesson = st.segmented_control(
        "Topic",
        ["Fingerprints", "The mining puzzle", "Changing the past", "Signatures", "Who decides?", "Word list"],
        default="Fingerprints",
        label_visibility="collapsed",
    ) or "Fingerprints"

    if lesson == "Fingerprints":
        st.markdown("**Hashes: a fingerprint for any data**")
        st.write(
            "A hash function turns any text or file into a fixed-length code, its fingerprint. BapiCoin uses "
            "SHA-256, the same one as Bitcoin. Three things make it useful: the same input always gives the same "
            "fingerprint, a tiny change gives a completely different one, and you cannot work backwards from "
            "the fingerprint to the input."
        )
        text = st.text_input("Type something", value="BapiCoin")
        st.code(crypto.sha256_hex(text.encode()), language=None)
        st.caption("Try changing one letter, or adding a space at the end, and compare.")

    elif lesson == "The mining puzzle":
        st.markdown("**Proof of work: hard to solve, easy to check**")
        st.write(
            "To mine, you must find a number that, added to the data, gives a fingerprint starting with a "
            "certain number of zeros. Because fingerprints are unpredictable, the only way is to try number after "
            "number. Every extra zero makes it about 16 times harder. Checking someone's answer takes just one try."
        )
        data = st.text_input("Data", value="Alice pays Bob 2 BAPI")
        zeros = st.slider("How many zeros at the start?", 1, 5, 3)
        st.caption(f"Expected number of tries: about {16 ** zeros:,}")
        if st.button("Start guessing"):
            box, started, nonce = st.empty(), time.monotonic(), 0
            prefix = "0" * zeros
            while True:
                digest = crypto.sha256_hex(f"{data}{nonce}".encode())
                if digest.startswith(prefix):
                    break
                nonce += 1
                if nonce % 20_000 == 0:
                    box.markdown(f"Try {nonce:,}: `{digest}`")
            box.markdown(
                f"Found: the number **{nonce}**, after {nonce + 1:,} tries in {time.monotonic() - started:.2f} seconds.  \n"
                f"Fingerprint of `{data}{nonce}`: `{digest}`"
            )
            st.caption("Anyone can now check this with one calculation, but finding it took all those tries.")

    elif lesson == "Changing the past":
        st.markdown("**Why nobody can secretly change old payments**")
        st.write(
            "Below is a small practice chain made just for this example. In block 2, Alice paid Bob 2 BAPI. "
            "Change that amount and see which checks fail."
        )
        chain = demo_chain()
        fake_amount = st.number_input("Amount in block 2 (BAPI)", min_value=0.0, value=2.0, step=1.0)
        cover_up = st.checkbox("Try to hide the change: also update block 2's header and fingerprint")
        forged = copy.deepcopy(chain.chain)
        forged[2]["transactions"][1]["amount"] = to_units(fake_amount)
        if cover_up:
            forged[2]["merkle_root"] = blk.merkle_root(forged[2]["transactions"])
            forged[2]["hash"] = blk.hash_header(forged[2])
        rows = []
        for i, b in enumerate(forged[1:], start=1):
            rows.append(
                {
                    "block": i,
                    "payments match header": "OK" if blk.merkle_root(b["transactions"]) == b["merkle_root"] else "FAILED",
                    "puzzle solved": "OK" if b["hash"] == blk.hash_header(b) and blk.meets_difficulty(b["hash"], b["difficulty"]) else "FAILED",
                    "points to previous block": "OK" if b["previous_hash"] == forged[i - 1]["hash"] else "FAILED",
                }
            )
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
        try:
            chain.validate_chain(forged)
            st.success("The chain is valid: nothing was changed.")
        except ValidationError:
            st.error("Every computer in the network would reject this chain.")
            if cover_up:
                st.write(
                    "Updating the header gave block 2 a new fingerprint. That new fingerprint does not solve the "
                    "mining puzzle, and block 3 still points to the old one. To get away with it, the cheater would "
                    "have to mine block 2 again, and every block after it, faster than everyone else adds new blocks. "
                    "That is what makes a blockchain so hard to change."
                )
            else:
                st.write(
                    "The payments no longer match the summary stored in the block's header. "
                    "Tick the box above to see what happens if the cheater also updates the header."
                )

    elif lesson == "Signatures":
        st.markdown("**Digital signatures: proving a payment is really yours**")
        st.write(
            "Your private key can sign a message. Anyone with your public key can check the signature, but only "
            "your private key can create it. If even one character of the message changes, the signature no "
            "longer fits. That is how the network knows a payment was really made by the owner of the coins."
        )
        if "demo_key" not in st.session_state:
            st.session_state.demo_key = crypto.generate_private_key()
        message = st.text_input("Message to sign", value="Pay Bob 2 BAPI")
        signature = crypto.sign(st.session_state.demo_key, message.encode())
        st.caption("Signature")
        st.code(signature, language=None, wrap_lines=True)
        check = st.text_input("Now change the message, as a cheater would", value=message)
        ok = crypto.verify(crypto.public_key_from_private(st.session_state.demo_key), check.encode(), signature)
        (st.success if ok else st.error)(
            "The signature fits this message." if ok else "The signature does not fit this message, so it is rejected."
        )

    elif lesson == "Who decides?":
        st.markdown("**Consensus: agreeing without a boss**")
        st.markdown(
            """
No bank or company runs a blockchain. Many computers (called nodes) each keep a full copy, and all follow the
same rules:

- **Check everything.** Each node checks every block and payment itself and ignores anything that breaks the rules.
- **Pass it on.** New payments and blocks are passed from node to node until everyone has them.
- **The most work wins.** Sometimes two miners find a block at the same moment and the chain splits in two.
  Every node then follows the branch with the most mining work behind it. Payments from the losing branch go
  back to the waiting list, so nothing is lost.

To cheat, you would need more computing power than all honest miners together, which is called a *51% attack*.
On a small network like this one that is easy, which is why BapiCoin is only for learning.
"""
        )
        if ONLINE:
            st.caption(
                f"This network right now: {info['height'] + 1} blocks, connected to {len(info['peers'])} other node(s)."
            )

    else:
        st.markdown("**Word list**")
        terms = {
            "Block": "A group of payments added to the chain at the same time.",
            "Blockchain": "The list of all blocks, each one linked to the one before it.",
            "Hash (fingerprint)": "A short code calculated from data. Any change to the data changes it completely.",
            "Mining": "Guessing numbers until a block's hash is small enough, to add that block to the chain.",
            "Nonce": "The number the miner changes with every guess.",
            "Difficulty": "How many guesses it takes on average to mine a block. It adjusts automatically.",
            "Mining reward": "The new coins a miner receives for adding a block. Currently 3 BAPI.",
            "Fee (tip)": "Extra coins you give the miner to include your payment.",
            "Mempool": "The waiting list of payments that are not yet in a block.",
            "Private key": "Your secret number. It controls your coins. Never share it.",
            "Public key": "Calculated from the private key. Used by others to check your signatures.",
            "Address": "A short code made from your public key. Share it to receive coins.",
            "Signature": "Proof, made with your private key, that you approved a payment.",
            "Node": "A computer that keeps a copy of the chain and checks the rules.",
            "Merkle root": "One hash that sums up all the payments in a block.",
            "Consensus": "How all nodes agree on one version of the chain.",
        }
        st.dataframe(
            pd.DataFrame([{"term": k, "meaning": v} for k, v in terms.items()]),
            hide_index=True, width="stretch",
        )
