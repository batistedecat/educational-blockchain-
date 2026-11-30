"""Command line: run a node, manage a wallet, mine.

    python -m bapicoin node --port 5001
    python -m bapicoin wallet new
    python -m bapicoin wallet balance
    python -m bapicoin wallet name ella
    python -m bapicoin wallet send --to ella --amount 1.5
    python -m bapicoin mine --blocks 3

Private keys stay on your machine: the wallet signs transactions locally and
only sends the signed result to a node.
"""

import argparse
import json
import logging
import os
import sys
import time
from pathlib import Path

import requests

from . import block as blk
from . import crypto
from . import names
from .transaction import ValidationError, create_transaction, format_amount, parse_amount

DEFAULT_NODE = os.environ.get("BAPICOIN_NODE", "http://127.0.0.1:5001")
DEFAULT_WALLET = os.environ.get("BAPICOIN_WALLET", "wallet.json")


# ------------------------------------------------------------------ helpers

def fail(message: str) -> None:
    print(f"error: {message}", file=sys.stderr)
    sys.exit(1)


def call(method: str, url: str, **kwargs):
    try:
        response = requests.request(method, url, timeout=kwargs.pop("timeout", 30), **kwargs)
    except requests.RequestException as error:
        fail(f"could not reach {url}: {error}")
    try:
        data = response.json()
    except ValueError:
        data = {"error": response.text}
    if not response.ok:
        fail(f"{response.status_code}: {data.get('error') or data.get('message') or data}")
    return data


def load_wallet(path: str) -> dict:
    try:
        with open(path) as f:
            wallet = json.load(f)
        wallet["address"] = crypto.address_from_private_key(wallet["private_key"])
        return wallet
    except FileNotFoundError:
        fail(f"no wallet at {path}; create one with `python -m bapicoin wallet new`")
    except (ValueError, KeyError):
        fail(f"{path} is not a valid wallet file")


# ----------------------------------------------------------------- commands

def cmd_node(args) -> None:
    from .node import NodeConfig, create_app

    public_url = args.public_url or f"http://127.0.0.1:{args.port}"
    app = create_app(
        NodeConfig(
            data_dir=args.data_dir or f"data/node-{args.port}",
            public_url=public_url,
            peers=args.peer or [],
            allow_private_peers=not args.no_private_peers,
            mine_token=args.mine_token,
        )
    )
    print(f"BapiCoin node listening on {public_url}")
    app.run(host=args.host, port=args.port, threaded=True)


def cmd_wallet_new(args) -> None:
    path = Path(args.wallet)
    if path.exists():
        fail(f"{path} already exists; refusing to overwrite a wallet")
    private_key = crypto.generate_private_key()
    path.write_text(json.dumps({"private_key": private_key}, indent=2))
    path.chmod(0o600)  # only you can read your private key
    print(f"New wallet saved to {path} (keep it secret, keep a backup)")
    print(f"Address: {crypto.address_from_private_key(private_key)}")


def cmd_wallet_address(args) -> None:
    print(load_wallet(args.wallet)["address"])


def cmd_wallet_balance(args) -> None:
    address = args.address or load_wallet(args.wallet)["address"]
    data = call("GET", f"{args.node}/balance/{address}")
    print(f"{address}: {data['balance_bapi']} BAPI ({data['balance']} units)")


def cmd_wallet_name(args) -> None:
    wallet = load_wallet(args.wallet)
    try:
        names.check_name(names.normalize(args.name))
    except ValidationError as error:
        fail(str(error))
    info = call("GET", f"{args.node}/")
    record = names.create_record(wallet["private_key"], args.name, info["network"])
    data = call("POST", f"{args.node}/names", json={"record": record})
    print(f"{data['message']} ({wallet['address']})")


def resolve_recipient(node: str, to: str) -> str:
    """Accept an address or a registered name."""
    if crypto.is_valid_address(to):
        return to
    record = call("GET", f"{node}/names/{names.normalize(to)}")
    print(f"{record['name']} is {record['address']}")
    return record["address"]


def cmd_wallet_send(args) -> None:
    wallet = load_wallet(args.wallet)
    args.to = resolve_recipient(args.node, args.to)
    try:
        amount, fee = parse_amount(args.amount), parse_amount(args.fee)
    except ValidationError as error:
        fail(str(error))
    info = call("GET", f"{args.node}/")
    nonce = call("GET", f"{args.node}/balance/{wallet['address']}")["next_nonce"]
    try:
        tx = create_transaction(wallet["private_key"], args.to, amount, fee, nonce, info["network"])
    except ValueError as error:
        fail(str(error))
    data = call("POST", f"{args.node}/transactions/new", json=tx)
    print(f"Sent {format_amount(amount)} BAPI to {args.to} (fee {format_amount(fee)})")
    print(f"Transaction id: {data['tx_id']}")


def cmd_mine(args) -> None:
    """Mine on *this* machine: fetch a template, do the work, submit the block."""
    address = args.address or load_wallet(args.wallet)["address"]
    mined = 0
    while args.blocks == 0 or mined < args.blocks:
        template = call("GET", f"{args.node}/mining/template", params={"address": address})
        print(f"Mining block {template['index']} at difficulty {template['difficulty']}...")
        started = time.monotonic()
        # Re-fetch the template every 20s so we pick up new transactions/blocks.
        block = blk.mine(template, max_seconds=20)
        if block is None:
            continue
        data = call("POST", f"{args.node}/blocks", json={"block": block})
        seconds = time.monotonic() - started
        print(f"  {data['message']}: {block['hash'][:16]}... in {seconds:.1f}s (nonce {block['nonce']})")
        if data["message"] == "block added":
            mined += 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="bapicoin", description="BapiCoin node, wallet and miner")
    parser.add_argument("-v", "--verbose", action="store_true", help="show debug logs")
    sub = parser.add_subparsers(dest="command", required=True)

    node = sub.add_parser("node", help="run a node")
    node.add_argument("--host", default="127.0.0.1", help="use 0.0.0.0 to accept other machines")
    node.add_argument("--port", type=int, default=5001)
    node.add_argument("--data-dir", help="where to store the chain (default data/node-PORT)")
    node.add_argument("--peer", action="append", help="peer URL to connect to (repeatable)")
    node.add_argument("--public-url", help="URL other nodes use to reach this node")
    node.add_argument("--mine-token", help="require this X-Mine-Token for POST /mine")
    node.add_argument("--no-private-peers", action="store_true", help="refuse local/private peer addresses")
    node.set_defaults(func=cmd_node)

    wallet = sub.add_parser("wallet", help="create a wallet, check balance, send coins")
    wallet_sub = wallet.add_subparsers(dest="wallet_command", required=True)
    for name, func, text in (
        ("new", cmd_wallet_new, "create a new wallet file"),
        ("address", cmd_wallet_address, "print your address"),
        ("balance", cmd_wallet_balance, "show a balance"),
        ("send", cmd_wallet_send, "sign and send coins"),
        ("name", cmd_wallet_name, "claim a name others can pay"),
    ):
        p = wallet_sub.add_parser(name, help=text)
        p.add_argument("--wallet", default=DEFAULT_WALLET, help="wallet file (default wallet.json)")
        p.add_argument("--node", default=DEFAULT_NODE, help="node URL")
        p.set_defaults(func=func)
        if name == "balance":
            p.add_argument("--address", help="any address (default: your wallet)")
        if name == "send":
            p.add_argument("--to", required=True, help="recipient name or address")
            p.add_argument("--amount", required=True, help="amount in BAPI, e.g. 1.5")
            p.add_argument("--fee", default="0.0001", help="fee in BAPI for the miner")
        if name == "name":
            p.add_argument("name", help="3 to 20 lowercase letters, digits or _")

    mine = sub.add_parser("mine", help="mine blocks on this machine")
    mine.add_argument("--wallet", default=DEFAULT_WALLET)
    mine.add_argument("--address", help="reward address (default: your wallet)")
    mine.add_argument("--node", default=DEFAULT_NODE)
    mine.add_argument("--blocks", type=int, default=1, help="how many blocks (0 = forever)")
    mine.set_defaults(func=cmd_mine)
    return parser


def main(argv=None) -> None:
    args = build_parser().parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    try:
        args.func(args)
    except KeyboardInterrupt:
        print()


if __name__ == "__main__":
    main()
