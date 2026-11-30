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
    st.subheader("Network")
    if ONLINE:
        a, b = st.columns(2)
        a.metric("Blocks", info["height"] + 1)
        b.metric("Pending txs", info["mempool_size"])
        a.metric("Difficulty", compact(info["difficulty"]), help=f"Expected number of hashes per block: {info['difficulty']:,}.")
        b.metric("Peers", len(info["peers"]))
        st.caption(f"Connected to `{URL}`")
    else:
        st.error(f"Node unavailable: {info_error}")
        st.caption("The Learn section works without a connection.")
    st.divider()
    st.subheader("Wallet")
    st.caption("Address")
    st.code(ADDRESS, language=None, wrap_lines=True)
    st.metric("Balance", bapi(BALANCE))
    if st.button("Refresh", width="stretch"):
        refresh()
        st.rerun()

# ================================================================= header

st.title("BapiCoin")
st.caption(
    "An educational proof-of-work blockchain. This is a test network and its coins have no monetary value."
)

tab_mine, tab_send, tab_wallet, tab_explore, tab_learn = st.tabs(
    ["Mine", "Send", "Wallet", "Explorer", "Learn"]
)


def need_network():
    st.warning("This section needs a connection to the node. Use Refresh in the sidebar to retry.")


# ================================================================== MINE

def mine_one_block(number: int, total: int):
    """Mine one block on this page's server and submit it.

    Returns a one-line summary if the block was added, otherwise None."""
    template, error = api("GET", f"/mining/template?address={ADDRESS}")
    if error:
        st.error(f"Could not get a block template: {error}")
        return None

    difficulty = template["difficulty"]
    with st.status(f"Mining block {template['index']} ({number} of {total})", expanded=True) as status:
        st.caption(f"Target: `{blk.target_for(difficulty):064x}`")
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
                    f"{nonce:,} hashes in {elapsed:.1f} s ({nonce / max(elapsed, 0.001):,.0f} H/s)  \n"
                    f"Last hash: `{sample}`"
                )
                if elapsed > 60:  # take a fresh template with the newest transactions
                    template, error = api("GET", f"/mining/template?address={ADDRESS}")
                    if error:
                        status.update(label=f"Mining stopped: {error}", state="error")
                        return None
                    nonce, started = 0, time.monotonic()
        elapsed = time.monotonic() - started
        progress.markdown(
            f"Valid nonce {block['nonce']:,} found after {block['nonce'] + 1:,} hashes in {elapsed:.1f} s  \n"
            f"Block hash: `{block['hash']}`"
        )
        result, error = api("POST", "/blocks", json={"block": block}, retries=1)
        if error:
            status.update(label=f"Block rejected by the node: {error}", state="error")
            return None
        if result.get("message") != "block added":
            status.update(label="Another miner found this block first.", state="error")
            return None
        reward = block["transactions"][0]["amount"]
        confirmed = len(block["transactions"]) - 1
        summary = (
            f"Block {block['index']}: {block['nonce'] + 1:,} hashes, {elapsed:.1f} s, reward {bapi(reward)}"
            + (f", {confirmed} transaction(s) confirmed" if confirmed else "")
        )
        status.update(label=summary, state="complete", expanded=False)
        return summary


with tab_mine:
    st.subheader("Mining")
    st.write(
        "Mining adds a new block to the chain. The miner repeatedly hashes the block header with a "
        "different nonce until the hash falls below the network's target. The first valid block earns "
        "the block reward plus the fees of the transactions it includes."
    )
    if not ONLINE:
        need_network()
    else:
        c1, c2, c3 = st.columns(3)
        c1.metric("Block reward", bapi(3 * COIN))
        c2.metric("Expected hashes per block", f"{info['difficulty']:,}")
        c3.metric("Pending transactions", info["mempool_size"])

        how_many = st.segmented_control("Blocks to mine", [1, 3, 5, 10], default=1)
        go = st.button("Start mining", type="primary")

        report = st.session_state.pop("mine_report", None)
        if report:
            st.success(f"Mined {len(report)} block(s). New balance: {bapi(BALANCE)}.")
            for line in report:
                st.text(line)

        if go:
            how_many = how_many or 1
            summaries = [line for i in range(1, how_many + 1) if (line := mine_one_block(i, how_many))]
            if summaries:
                st.session_state.mine_report = summaries
                refresh()
                st.rerun()  # redraw everything with the new balance and chain

        with st.expander("How mining works"):
            st.markdown(
                """
1. **Select transactions.** The miner takes pending transactions from the mempool and adds a
   coinbase transaction that pays the reward to its own address.
2. **Build the header.** The header holds the previous block's hash, the merkle root of the
   transactions, a timestamp, the difficulty and the nonce.
3. **Search.** The miner hashes the header with SHA-256. If the hash, read as a 256-bit number, is
   below `2^256 / difficulty`, the block is valid. Otherwise it increments the nonce and tries again.
4. **Broadcast.** The block is sent to the network. Every node verifies it with a single hash and
   appends it to its copy of the chain.

The difficulty is recalculated every 10 blocks to target one block every 30 seconds.
Mining here runs on the web app's server. To mine on your own machine, run `python -m bapicoin mine`.
"""
            )

# ================================================================== SEND

with tab_send:
    st.subheader("Send")
    if not ONLINE:
        need_network()
    elif BALANCE == 0:
        st.info("Your balance is 0. Mine a block first to receive the block reward.")
    else:
        st.caption(f"Available: {bapi(BALANCE)}")
        with st.form("send_form", clear_on_submit=False):
            recipient = st.text_input("Recipient address", placeholder="bapi...")
            c1, c2 = st.columns(2)
            amount = c1.number_input("Amount (BAPI)", min_value=0.00000001, value=1.0, step=0.5, format="%.8f")
            fee = c2.number_input(
                "Fee (BAPI)", min_value=0.0, value=0.0001, step=0.0001, format="%.8f",
                help="Paid to the miner who includes the transaction. Miners favour higher fees.",
            )
            send = st.form_submit_button("Sign and send", type="primary")
        if send:
            try:
                recipient = recipient.strip()
                if not crypto.is_valid_address(recipient):
                    raise ValidationError("Invalid address. An address is 'bapi' followed by 40 hexadecimal characters.")
                if recipient == ADDRESS:
                    raise ValidationError("The recipient is your own address.")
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
                    st.error(f"Rejected by the node: {error}")
                else:
                    refresh()
                    st.success(
                        f"Transaction accepted into the mempool. It will be confirmed in the next mined block."
                    )
                    st.caption(f"Transaction id: `{result['tx_id']}`")
                    with st.expander("Signed transaction", expanded=True):
                        st.write(
                            "The wallet signs every field except the signature with your private key. Nodes "
                            "verify the signature against the included public key, so the transaction cannot "
                            "be altered or forged. The nonce is the number of transactions previously sent from "
                            "this address, which prevents the same transaction from being replayed."
                        )
                        st.json(tx)

# ================================================================ WALLET

with tab_wallet:
    st.subheader("Wallet")
    st.write(
        "A wallet is a private key. The public key is derived from it with Ed25519, and the address is "
        "derived from the public key with SHA-256."
    )

    public_key = crypto.public_key_from_private(my_key())
    k1, k2, k3 = st.columns(3)
    with k1:
        st.markdown("**Private key**")
        if st.toggle("Reveal"):
            st.code(my_key(), language=None, wrap_lines=True)
        else:
            st.code("•" * 32, language=None)
        st.caption("Secret. Anyone holding it controls the funds.")
    with k2:
        st.markdown("**Public key**")
        st.code(public_key, language=None, wrap_lines=True)
        st.caption("Shared in every transaction you sign, so nodes can verify the signature.")
    with k3:
        st.markdown("**Address**")
        st.code(ADDRESS, language=None, wrap_lines=True)
        st.caption("'bapi' + first 40 hex characters of SHA-256(public key).")

    if ONLINE and balance_info:
        b1, b2, b3 = st.columns(3)
        b1.metric("Confirmed balance", bapi(balance_info["balance"]))
        b2.metric("Transactions sent", balance_info["nonce"])
        b3.metric("Pending", balance_info["next_nonce"] - balance_info["nonce"])

        st.markdown("**Recent activity** (last 100 blocks)")
        start = max(0, info["height"] - 99)
        recent, _ = cached_get(f"/blocks?start={start}&limit=100")
        pending, _ = cached_get("/mempool")
        rows = []
        for tx in (pending or {}).get("transactions", []):
            if ADDRESS in (tx["sender"], tx["recipient"]):
                sent = tx["sender"] == ADDRESS
                rows.append({"type": "Sent" if sent else "Received", "amount": f"{'-' if sent else '+'}{format_amount(tx['amount'])}", "counterparty": short(tx["recipient"] if sent else tx["sender"], 16), "block": "pending", "time": ""})
        for b in reversed((recent or {}).get("blocks", [])):
            for tx in b["transactions"]:
                if ADDRESS in (tx["sender"], tx["recipient"]):
                    sent = tx["sender"] == ADDRESS
                    kind = "Mining reward" if is_coinbase(tx) else ("Sent" if sent else "Received")
                    other = "" if is_coinbase(tx) else short(tx["recipient"] if sent else tx["sender"], 16)
                    rows.append({"type": kind, "amount": f"{'-' if sent else '+'}{format_amount(tx['amount'])}", "counterparty": other, "block": str(b["index"]), "time": when(b["timestamp"])})
        if rows:
            st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
        else:
            st.caption("No transactions yet.")

    st.markdown("**Backup**")
    st.write(
        "This wallet exists only in the current browser session. Download the key file to keep it; "
        "the same file works with the command-line wallet (`python -m bapicoin wallet balance --wallet wallet.json`)."
    )
    st.download_button(
        "Download wallet.json",
        data=json.dumps({"private_key": my_key()}, indent=2),
        file_name="wallet.json",
        mime="application/json",
    )
    with st.expander("Restore or replace wallet"):
        uploaded = st.file_uploader("Restore from wallet.json", type="json")
        if uploaded is not None and st.button("Restore"):
            try:
                key = json.loads(uploaded.getvalue())["private_key"]
                crypto.address_from_private_key(key)
                st.session_state.private_key = key
                refresh()
                st.rerun()
            except (ValueError, KeyError, TypeError):
                st.error("Not a valid BapiCoin wallet file.")
        st.caption("Creating a new wallet discards the current one. Download a backup first if it holds funds.")
        if st.button("Create new wallet"):
            st.session_state.private_key = crypto.generate_private_key()
            refresh()
            st.rerun()
    st.caption(
        "Keys generated here are processed by the web app's server. Use them for test coins only; "
        "for anything else, use the command-line wallet, which keeps the key on your machine."
    )

# ============================================================== EXPLORER

with tab_explore:
    st.subheader("Explorer")
    if not ONLINE:
        need_network()
    else:
        start = max(0, info["height"] - 49)
        data, error = cached_get(f"/blocks?start={start}&limit=50")
        if error:
            st.error(f"Could not load blocks: {error}")
        else:
            blocks = data["blocks"]
            st.markdown("**Latest blocks**")
            st.caption("Each block stores the hash of the block before it. Changing an earlier block changes its hash and breaks every link after it.")
            chain_view = blocks[-5:]
            cols = st.columns(len(chain_view))
            for col, b in zip(cols, chain_view):
                with col.container(border=True):
                    st.markdown(f"**Block {b['index']}**")
                    st.caption(f"prev  `{short(b['previous_hash'], 10)}`  \nhash  `{short(b['hash'], 10)}`  \n{len(b['transactions'])} tx")

            table = pd.DataFrame(
                [
                    {
                        "block": b["index"],
                        "time": when(b["timestamp"]),
                        "txs": len(b["transactions"]),
                        "miner": "" if not b["transactions"] else ("you" if b["transactions"][0]["recipient"] == ADDRESS else short(b["transactions"][0]["recipient"], 16)),
                        "difficulty": f"{b['difficulty']:,}",
                        "hash": short(b["hash"], 24),
                    }
                    for b in reversed(blocks)
                ]
            )
            st.dataframe(table, hide_index=True, width="stretch")

            chosen = st.selectbox("Block details", [b["index"] for b in reversed(blocks)], format_func=lambda i: f"Block {i}")
            b = next(x for x in blocks if x["index"] == chosen)
            h1, h2 = st.columns([3, 2])
            with h1:
                st.markdown("**Header**")
                explain = {
                    "index": "Height in the chain",
                    "timestamp": when(b["timestamp"]),
                    "previous_hash": "Hash of the previous block",
                    "merkle_root": "Hash committing to all transactions",
                    "difficulty": "Expected hashes to find a valid block",
                    "nonce": "Value found by the miner",
                    "network": "Network identifier",
                }
                st.dataframe(
                    pd.DataFrame([{"field": k, "value": str(b[k]), "description": v} for k, v in explain.items()]),
                    hide_index=True, width="stretch",
                )
            with h2:
                st.markdown("**Verification**")
                if b["index"] == 0:
                    st.caption("The genesis block is hardcoded in every node and needs no proof of work.")
                checks = [("SHA-256 of header equals block hash", blk.hash_header(b) == b["hash"])]
                if b["index"] > 0:
                    checks.append((f"Hash below target ({leading_zero_bits(b['hash'])} leading zero bits)", blk.meets_difficulty(b["hash"], b["difficulty"])))
                    checks.append(("Merkle root matches transactions", blk.merkle_root(b["transactions"]) == b["merkle_root"]))
                st.dataframe(
                    pd.DataFrame([{"check": name, "result": "pass" if ok else "FAIL"} for name, ok in checks]),
                    hide_index=True, width="stretch",
                )
                st.caption("Computed in this session from the block data, independently of the node.")
            st.markdown("**Transactions**")
            if b["transactions"]:
                st.dataframe(
                    pd.DataFrame(
                        [
                            {
                                "type": "coinbase" if is_coinbase(tx) else "transfer",
                                "from": "" if is_coinbase(tx) else short(tx["sender"], 16),
                                "to": short(tx["recipient"], 16),
                                "amount (BAPI)": format_amount(tx["amount"]),
                                "fee (BAPI)": format_amount(tx["fee"]),
                                "id": short(tx_id(tx), 16),
                            }
                            for tx in b["transactions"]
                        ]
                    ),
                    hide_index=True, width="stretch",
                )
            else:
                st.caption("The genesis block contains no transactions.")
            with st.expander("Raw JSON"):
                st.json(b)

        st.markdown("**Mempool**")
        pending, _ = cached_get("/mempool")
        if pending and pending["transactions"]:
            st.dataframe(
                pd.DataFrame(
                    [
                        {"from": short(tx["sender"], 16), "to": short(tx["recipient"], 16), "amount (BAPI)": format_amount(tx["amount"]), "fee (BAPI)": format_amount(tx["fee"])}
                        for tx in pending["transactions"]
                    ]
                ),
                hide_index=True, width="stretch",
            )
        else:
            st.caption("No pending transactions.")

        st.markdown("**Address lookup**")
        lookup = st.text_input("Address", placeholder="bapi...", label_visibility="collapsed")
        if lookup.strip():
            found, error = api("GET", f"/balance/{lookup.strip()}")
            st.write(f"{found['balance_bapi']} BAPI, {found['nonce']} transaction(s) sent" if found else f":red[{error}]")

# ================================================================= LEARN

@st.cache_resource(show_spinner=False)
def demo_chain():
    """A small local blockchain, independent of the network, used in the integrity example."""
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
    st.subheader("How it works")
    lesson = st.segmented_control(
        "Topic",
        ["Hashing", "Proof of work", "Chain integrity", "Signatures", "Consensus"],
        default="Hashing",
        label_visibility="collapsed",
    ) or "Hashing"

    if lesson == "Hashing":
        st.markdown("**Hash functions**")
        st.write(
            "SHA-256 maps any input to a 256-bit output, written as 64 hexadecimal characters. The output "
            "is deterministic, a one-character change in the input produces an unrelated output, and the input "
            "cannot be recovered from the output. Blockchains use hashes as compact fingerprints of data."
        )
        text = st.text_input("Input", value="BapiCoin")
        st.code(crypto.sha256_hex(text.encode()), language=None)

    elif lesson == "Proof of work":
        st.markdown("**Proof of work**")
        st.write(
            "A miner must find a nonce such that the hash of the data and the nonce meets a target, here "
            "expressed as a number of leading zeros. The only known method is trial and error. Each additional "
            "hexadecimal zero multiplies the expected work by 16, while verifying a solution takes one hash."
        )
        data = st.text_input("Data", value="Alice pays Bob 2 BAPI")
        zeros = st.slider("Leading zeros required", 1, 5, 3)
        st.caption(f"Expected attempts: {16 ** zeros:,}")
        if st.button("Search for a nonce"):
            box, started, nonce = st.empty(), time.monotonic(), 0
            prefix = "0" * zeros
            while True:
                digest = crypto.sha256_hex(f"{data}{nonce}".encode())
                if digest.startswith(prefix):
                    break
                nonce += 1
                if nonce % 20_000 == 0:
                    box.markdown(f"Attempt {nonce:,}: `{digest}`")
            box.markdown(
                f"Nonce **{nonce}** found after {nonce + 1:,} attempts in {time.monotonic() - started:.2f} s  \n"
                f"SHA-256(`{data}{nonce}`) = `{digest}`"
            )

    elif lesson == "Chain integrity":
        st.markdown("**Why recorded history cannot be changed**")
        st.write(
            "Below is a small chain built locally for this example. Block 2 records a payment of 2 BAPI "
            "from Alice to Bob. Change the amount to see which validation rules fail."
        )
        chain = demo_chain()
        fake_amount = st.number_input("Amount in block 2 (BAPI)", min_value=0.0, value=2.0, step=1.0)
        cover_up = st.checkbox("Also recompute block 2's merkle root and hash")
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
                    "merkle root": "pass" if blk.merkle_root(b["transactions"]) == b["merkle_root"] else "FAIL",
                    "proof of work": "pass" if b["hash"] == blk.hash_header(b) and blk.meets_difficulty(b["hash"], b["difficulty"]) else "FAIL",
                    "link to previous": "pass" if b["previous_hash"] == forged[i - 1]["hash"] else "FAIL",
                    "hash": short(b["hash"], 20),
                }
            )
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
        try:
            chain.validate_chain(forged)
            st.success("Chain is valid.")
        except ValidationError as error:
            st.error(f"Chain rejected: {error}")
            if cover_up:
                st.write(
                    "Recomputing the merkle root changes block 2's header, so its hash no longer satisfies the "
                    "proof of work, and block 3 now references a hash that no longer exists. To succeed, an "
                    "attacker would have to redo the proof of work for block 2 and every block after it, faster "
                    "than the rest of the network extends the chain."
                )
            else:
                st.write(
                    "The transactions no longer match the merkle root stored in the header. Select the option "
                    "above to see what happens when the header is updated as well."
                )

    elif lesson == "Signatures":
        st.markdown("**Digital signatures**")
        st.write(
            "A private key produces a signature over a message. Anyone with the matching public key can "
            "verify the signature, but producing a valid signature requires the private key. Nodes use this "
            "to confirm that a transaction was authorised by the owner of the sending address."
        )
        if "demo_key" not in st.session_state:
            st.session_state.demo_key = crypto.generate_private_key()
        message = st.text_input("Signed message", value="Pay Bob 2 BAPI")
        signature = crypto.sign(st.session_state.demo_key, message.encode())
        st.caption("Signature (Ed25519)")
        st.code(signature, language=None, wrap_lines=True)
        check = st.text_input("Message presented for verification", value=message)
        ok = crypto.verify(crypto.public_key_from_private(st.session_state.demo_key), check.encode(), signature)
        (st.success if ok else st.error)("Signature valid" if ok else "Signature invalid for this message")

    else:
        st.markdown("**Consensus**")
        st.markdown(
            """
There is no central authority. Each node keeps its own copy of the chain and applies the same rules:

- **Independent validation.** Every block and transaction is checked locally; invalid data is discarded
  regardless of its source.
- **Propagation.** Nodes forward new transactions and blocks to their peers.
- **Fork choice.** When two valid branches exist, a node follows the one with the greatest cumulative
  proof of work. Transactions from the abandoned branch return to the mempool.

Rewriting history therefore requires more hashing power than the rest of the network combined (a 51%
attack). On a small network this is cheap, which is why BapiCoin is limited to education and testing.
"""
        )
        if ONLINE:
            st.caption(
                f"Current network: {info['height'] + 1} blocks, cumulative work {info['total_work']:,}, "
                f"{len(info['peers'])} peer(s)."
            )
