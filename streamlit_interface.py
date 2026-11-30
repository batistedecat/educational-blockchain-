# BapiCoin web frontend (Streamlit)
# by: Batiste Decat, started 3 Feb 2026
#
# Talks to a BapiCoin node over HTTP. Set the node URL with the environment
# variable BAPICOIN_NODE_URL or `node_url` in .streamlit/secrets.toml.
import os
import time
from datetime import datetime, timezone

import pandas as pd
import requests
import streamlit as st

from bapicoin import crypto
from bapicoin.transaction import ValidationError, create_transaction, format_amount, parse_amount

DEFAULT_NODE_URL = "https://bapicoin-blockchain.onrender.com"


def node_url() -> str:
    try:
        from_secrets = st.secrets.get("node_url")
    except Exception:  # no secrets file
        from_secrets = None
    return (os.environ.get("BAPICOIN_NODE_URL") or from_secrets or DEFAULT_NODE_URL).rstrip("/")


URL = node_url()


def api(method: str, path: str, timeout: float = 30, retries: int = 3, **kwargs):
    """Call the node. Returns (data, error_message). Retries a few times with backoff
    because a free Render server can take ~a minute to wake up."""
    delay = 2
    last_error = "unknown error"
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


def short(text: str, n: int = 12) -> str:
    return text[:n] + "…" if len(text) > n else text


# ---------------------------------------------------------------- header

st.title("BapiCoin", text_alignment="center")
st.header("A Minimal Educational Blockchain in Python")
st.subheader("Mine blocks, send test coins and explore the chain", divider="gray")
st.caption(
    "This is a **test network**: BapiCoins have no value. "
    f"Connected node: `{URL}`"
)

with st.spinner("Connecting to the node (a sleeping server can take up to a minute)...", show_time=True):
    info, info_error = api("GET", "/", timeout=60)
if info_error:
    st.error(f"Node unavailable: {info_error}")
    st.stop()

c1, c2, c3, c4 = st.columns(4)
c1.metric("Blocks", info["height"] + 1)
c2.metric("Difficulty", f"{info['difficulty']:,}")
c3.metric("Pending transactions", info["mempool_size"])
c4.metric("Peers", len(info["peers"]))

# ---------------------------------------------------------------- wallet

st.divider()
st.subheader("Your test wallet")
st.write(
    "A wallet is a private key. This page can create a **throwaway** wallet that lives only "
    "in this browser session (the key is held by this app's server, so never use it for "
    "anything of value). For a real wallet that stays on your computer, use "
    "`python -m bapicoin wallet new`."
)

if "private_key" not in st.session_state:
    if st.button("Create a throwaway test wallet"):
        st.session_state.private_key = crypto.generate_private_key()
        st.rerun()
else:
    address = crypto.address_from_private_key(st.session_state.private_key)
    st.code(address, language=None)
    balance, error = api("GET", f"/balance/{address}")
    if error:
        st.warning(f"Could not load balance: {error}")
    else:
        st.metric("Balance", f"{balance['balance_bapi']} BAPI")

    with st.form("send_form"):
        st.write("**Send BapiCoins** (signed in this session with your test wallet)")
        recipient = st.text_input("Recipient address", placeholder="bapi…")
        amount_text = st.text_input("Amount (BAPI)", value="1")
        fee_text = st.text_input("Fee for the miner (BAPI)", value="0.0001")
        if st.form_submit_button("Sign and send"):
            try:
                amount, fee = parse_amount(amount_text), parse_amount(fee_text)
                if not crypto.is_valid_address(recipient.strip()):
                    raise ValidationError("recipient is not a valid bapicoin address")
                nonce_info, error = api("GET", f"/balance/{address}")
                if error:
                    raise ValidationError(error)
                tx = create_transaction(
                    st.session_state.private_key, recipient.strip(), amount, fee,
                    nonce_info["next_nonce"], info["network"],
                )
            except ValidationError as error:
                st.error(str(error))
            else:
                result, error = api("POST", "/transactions/new", json=tx, retries=1)
                if error:
                    st.error(f"Rejected by the node: {error}")
                else:
                    st.success(result["message"], icon="✅")
                    st.write("It is now in the pool of pending transactions. Mine a block to confirm it!")

    if st.button("Forget this wallet"):
        del st.session_state.private_key
        st.rerun()

# ---------------------------------------------------------------- mining

st.divider()
st.subheader("Mine a block")
default_miner = (
    crypto.address_from_private_key(st.session_state.private_key)
    if "private_key" in st.session_state else ""
)
miner_address = st.text_input("Reward address", value=default_miner, placeholder="bapi…")
st.caption(
    "Here the node's server does the Proof of Work and pays the reward to this address. "
    "To mine on your own computer, run `python -m bapicoin mine`."
)
if st.button("Mine"):
    if not crypto.is_valid_address(miner_address.strip()):
        st.error("Enter a valid bapi… address (create a test wallet above).")
    else:
        with st.spinner("Searching for a nonce that gives a small enough hash...", show_time=True):
            result, error = api(
                "POST", "/mine", json={"miner_address": miner_address.strip()}, timeout=130, retries=1
            )
        if error:
            st.error(f"Mining failed: {error}")
        else:
            block = result["block"]
            st.success(
                f"Block {block['index']} forged in {result['seconds']}s after trying "
                f"{block['nonce'] + 1:,} nonces. Reward: {format_amount(block['transactions'][0]['amount'])} BAPI."
            )
            st.json(block, expanded=False)

# -------------------------------------------------------------- explorer

st.divider()
st.subheader("Explore the chain")
lookup = st.text_input("Look up the balance of any address", placeholder="bapi…")
if lookup.strip():
    data, error = api("GET", f"/balance/{lookup.strip()}")
    st.write(f"**{data['balance_bapi']} BAPI**" if data else f":red[{error}]")

start = max(0, info["height"] - 49)
blocks_data, error = api("GET", f"/blocks?start={start}&limit=50")
if error:
    st.error(f"Could not load blocks: {error}")
else:
    blocks = list(reversed(blocks_data["blocks"]))
    table = pd.DataFrame(
        [
            {
                "index": b["index"],
                "time (UTC)": datetime.fromtimestamp(b["timestamp"], timezone.utc).strftime("%Y-%m-%d %H:%M:%S"),
                "transactions": len(b["transactions"]),
                "miner": short(b["transactions"][0]["recipient"], 16) if b["transactions"] else "genesis",
                "difficulty": b["difficulty"],
                "hash": short(b["hash"], 16),
            }
            for b in blocks
        ]
    )
    st.write("Latest 50 blocks")
    st.dataframe(table, hide_index=True, width="stretch")
    chosen = st.selectbox("Show a block in full", [b["index"] for b in blocks])
    st.json(next(b for b in blocks if b["index"] == chosen), expanded=False)

mempool, error = api("GET", "/mempool")
if mempool and mempool["transactions"]:
    st.write("Pending transactions")
    st.dataframe(
        pd.DataFrame(
            [
                {
                    "from": short(tx["sender"], 16),
                    "to": short(tx["recipient"], 16),
                    "amount (BAPI)": format_amount(tx["amount"]),
                    "fee (BAPI)": format_amount(tx["fee"]),
                }
                for tx in mempool["transactions"]
            ]
        ),
        hide_index=True,
        width="stretch",
    )
