"""The HTTP API of a Bapicoin node (Flask).

Run it with ``python -m bapicoin node --port 5001`` for local development or
``gunicorn bapicoin:app`` on a server (see gunicorn.conf.py).
"""

import logging
import os
import threading
import time
from collections import defaultdict, deque
from dataclasses import dataclass, field

from flask import Flask, Response, jsonify, request

from . import __version__
from .chain import Blockchain
from .crypto import is_valid_address
from .names import NameRegistry, normalize
from .p2p import PeerManager
from .params import DEFAULT_PARAMS, Params
from .storage import Storage
from .transaction import ValidationError, format_amount, tx_id

log = logging.getLogger(__name__)

# The web interface (plain HTML, CSS and JavaScript) is served by the node
# itself, so one server hosts both the API and the website.
WEB_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")


@dataclass
class NodeConfig:
    data_dir: str = "data"
    params: Params = DEFAULT_PARAMS
    public_url: str | None = None  # how other nodes can reach this node
    peers: list = field(default_factory=list)  # seed peers to connect to on start
    allow_private_peers: bool = True  # set False on public servers
    mine_token: str | None = None  # if set, POST /mine needs header X-Mine-Token
    mining_max_seconds: float = 60.0
    requests_per_minute: int = 60  # per client, for POST endpoints
    sync_interval: float = 30.0  # seconds between background syncs (0 = off)


class RateLimiter:
    """Very small sliding-window limiter, kept in memory."""

    def __init__(self, per_minute: int):
        self.per_minute = per_minute
        self.hits = defaultdict(deque)
        self.lock = threading.Lock()

    def allow(self, key: str) -> bool:
        if self.per_minute <= 0:
            return True
        now = time.monotonic()
        with self.lock:
            hits = self.hits[key]
            while hits and now - hits[0] > 60:
                hits.popleft()
            if len(hits) >= self.per_minute:
                return False
            hits.append(now)
            return True


class Node:
    """Glue between the blockchain, storage, peers and the HTTP API."""

    def __init__(self, config: NodeConfig):
        self.config = config
        self.blockchain = Blockchain(config.params)
        self.storage = Storage(config.data_dir)
        self.peers = PeerManager(config.public_url, allow_private=config.allow_private_peers)
        self.names = NameRegistry(config.params.network_id)
        self.storage.load_names(self.names)
        saved_peers = self.storage.load(self.blockchain)
        for peer in list(config.peers) + saved_peers:
            try:
                self.peers.add_seed(peer) if peer in config.peers else self.peers.add(peer)
            except ValueError as error:
                log.warning("ignoring peer %s: %s", peer, error)

    def save(self) -> None:
        self.storage.save(self.blockchain, self.peers.list())

    def sync_from(self, peer: str) -> bool:
        """Download ``peer``'s chain and switch to it if it has more work."""
        info = self.peers.get_json(peer, "/")
        our_work = self.blockchain.total_work(self.blockchain.chain)
        if not isinstance(info, dict) or not isinstance(info.get("total_work"), int):
            return False
        if info["total_work"] <= our_work:
            return False  # cheap check first: only download chains that could win
        data = self.peers.get_json(peer, "/chain")
        if not isinstance(data, dict):
            return False
        try:
            replaced = self.blockchain.replace_chain(data.get("chain"))
        except ValidationError as error:
            log.warning("rejected chain from %s: %s", peer, error)
            return False
        if replaced:
            log.info("switched to chain from %s (height %d)", peer, self.blockchain.height)
            self.save()
        return replaced

    def sync_all(self) -> bool:
        replaced = False
        for peer in self.peers.list():
            replaced = self.sync_from(peer) or replaced
        return replaced

    def sync_names(self) -> int:
        """Copy name records from every peer (bad or clashing ones are skipped)."""
        changed = 0
        for peer in self.peers.list():
            data = self.peers.get_json(peer, "/names")
            if isinstance(data, dict):
                changed += self.names.merge(data.get("names"))
        if changed:
            self.storage.save_names(self.names)
        return changed

    def discover_peers(self) -> None:
        """Tell our peers about us and learn about their peers."""
        for peer in self.peers.list():
            if self.config.public_url:
                self.peers.post_json(peer, "/nodes/register", {"nodes": [self.config.public_url]})
            data = self.peers.get_json(peer, "/nodes")
            for other in (data or {}).get("nodes", [])[:50] if isinstance(data, dict) else []:
                try:
                    self.peers.add(other)
                except ValueError:
                    pass

    def background_loop(self) -> None:
        """Keep the node connected and in sync, even if peers were down earlier."""
        delay = 1.0
        while True:
            try:
                self.discover_peers()
                if self.sync_all():
                    log.info("caught up with the network (height %d)", self.blockchain.height)
                self.sync_names()
                self.save()
            except Exception:  # never let the background thread die
                log.exception("background sync failed")
            time.sleep(delay)
            delay = min(delay * 2, self.config.sync_interval)

    def accept_block(self, block, origin=None) -> tuple[str, int]:
        try:
            status = self.blockchain.add_block(block)
        except ValidationError as error:
            index = block.get("index") if isinstance(block, dict) else None
            log.warning("refused block %s from %s: %s", index, origin or "a miner", error)
            return f"invalid block: {error}", 400
        if status == "added":
            self.save()
            self.peers.broadcast("/blocks", {"block": block, "origin": self.config.public_url}, exclude=origin)
            return "block added", 201
        if status == "known":
            return "block already known", 200
        # The block does not build on our tip: the sender may have a better chain.
        if origin:
            try:
                peer = self.peers.add(origin)
                threading.Thread(target=self.sync_from, args=(peer,), daemon=True).start()
            except ValueError as error:
                log.info("cannot sync from %s: %s", origin, error)
        return "block does not extend our chain; syncing", 202


def create_app(config: NodeConfig | None = None) -> Flask:
    config = config or NodeConfig()
    node = Node(config)
    chain = node.blockchain
    limiter = RateLimiter(config.requests_per_minute)

    app = Flask(__name__, static_folder=WEB_DIR, static_url_path="/static")
    app.config["MAX_CONTENT_LENGTH"] = 4 * 1024 * 1024  # refuse huge request bodies
    app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 0  # browsers re-check the web files on each visit
    app.extensions["bapicoin_node"] = node

    def error(message, status=400):
        return jsonify({"error": message}), status

    def json_body():
        body = request.get_json(silent=True)
        return body if isinstance(body, dict) else None

    @app.before_request
    def rate_limit():
        if request.method == "POST":
            # Behind a proxy (Render) the client IP is the first X-Forwarded-For entry.
            client = request.headers.get("X-Forwarded-For", request.remote_addr or "").split(",")[0].strip()
            if not limiter.allow(client):
                log.warning("rate limit hit by %s on %s", client, request.path)
                return error("too many requests, slow down", 429)
        return None

    # ---------------------------------------------------------------- info

    def wants_html() -> bool:
        """Browsers ask for HTML; programs (other nodes, the CLI, curl) get JSON."""
        best = request.accept_mimetypes.best_match(["application/json", "text/html"])
        return best == "text/html" and request.args.get("format") != "json"

    @app.get("/")
    def info():
        if wants_html():
            return web_page()
        last = chain.last_block
        return jsonify(
            {
                "name": "BapiCoin node",
                "version": __version__,
                "network": config.params.network_id,
                "height": last["index"],
                "tip": last["hash"],
                "difficulty": chain.expected_difficulty(chain.chain),
                "total_work": chain.total_work(chain.chain),
                "mempool_size": len(chain.mempool),
                "peers": node.peers.list(),
            }
        )

    def web_page():
        with open(os.path.join(WEB_DIR, "index.html"), encoding="utf-8") as page:
            # The version in the asset URLs makes browsers fetch new files after an update.
            html = page.read().replace("__VERSION__", __version__)
        response = Response(html, mimetype="text/html")
        response.headers["Cache-Control"] = "no-cache"
        return response

    @app.get("/app")
    def web_app():
        return web_page()

    @app.get("/health")
    @app.get("/test_connection")  # old name, kept for older frontends
    def health():
        return jsonify({"status": "ok"})

    # --------------------------------------------------------------- blocks

    @app.get("/chain")
    def full_chain():
        with chain.lock:
            blocks = list(chain.chain)
        return jsonify(
            {
                "network": config.params.network_id,
                "chain": blocks,
                "length": len(blocks),
                "total_work": chain.total_work(blocks),
            }
        )

    @app.get("/blocks")
    def blocks_range():
        start = request.args.get("start", 0, type=int)
        limit = min(max(request.args.get("limit", 100, type=int), 1), 500)
        with chain.lock:
            blocks = chain.chain[max(start, 0) : max(start, 0) + limit]
        return jsonify({"blocks": blocks, "height": chain.height})

    @app.get("/blocks/<int:index>")
    def block_by_index(index):
        with chain.lock:
            if index > chain.height:
                return error("no block with that index", 404)
            return jsonify(chain.chain[index])

    @app.post("/blocks")
    def receive_block():
        body = json_body()
        if body is None or "block" not in body:
            return error('send JSON like {"block": {...}, "origin": "http://host:port"}')
        message, status = node.accept_block(body["block"], body.get("origin"))
        return jsonify({"message": message}), status

    # ---------------------------------------------------------- transactions

    @app.post("/transactions/new")
    def new_transaction():
        tx = json_body()
        if tx is None:
            return error("send a signed transaction as a JSON object (see `bapicoin wallet send`)")
        try:
            tid = chain.add_transaction(tx)
        except ValidationError as exc:
            if "already known" in str(exc):
                return jsonify({"message": "transaction already known", "tx_id": tx_id(tx)}), 200
            log.warning("refused payment: %s", exc)
            return error(str(exc))
        node.save()
        node.peers.broadcast("/transactions/new", tx)
        return jsonify(
            {
                "message": f"Transaction will be added to block {chain.height + 1} or later",
                "tx_id": tid,
            }
        ), 201

    @app.get("/transactions/<tid>")
    def get_transaction(tid):
        tx, index = chain.find_transaction(tid)
        if tx is None:
            return error("unknown transaction", 404)
        return jsonify({"transaction": tx, "status": "confirmed" if index is not None else "pending", "block": index})

    @app.get("/mempool")
    def mempool():
        with chain.lock:
            txs = list(chain.mempool.values())
        return jsonify({"transactions": txs, "size": len(txs)})

    @app.get("/balance/<address>")
    def balance(address):
        if not is_valid_address(address):
            return error("not a valid bapicoin address")
        with chain.lock:
            units = chain.balance(address)
            nonce = chain.state.nonce(address)
            next_nonce = chain.next_nonce(address)
        return jsonify(
            {
                "address": address,
                "balance": units,
                "balance_bapi": format_amount(units),
                "nonce": nonce,
                "next_nonce": next_nonce,
            }
        )

    # --------------------------------------------------------------- mining

    @app.get("/mining/template")
    def mining_template():
        """For external miners (`bapicoin mine`): they do the work and POST /blocks."""
        try:
            return jsonify(chain.block_template(request.args.get("address", "")))
        except ValidationError as exc:
            return error(str(exc))

    @app.post("/mine")
    def mine():
        """Let the node itself mine one block. Optional, can be protected by a token."""
        if config.mine_token and request.headers.get("X-Mine-Token") != config.mine_token:
            return error("mining on this node needs a valid X-Mine-Token header", 403)
        body = json_body() or {}
        address = body.get("miner_address", "")
        if not is_valid_address(address):
            return error('send {"miner_address": "bapi..."} so the reward goes to your wallet')
        started = time.monotonic()
        block = chain.mine_block(address, config.mining_max_seconds)
        if block is None:
            return error("no block found in time (or another block won); try again", 503)
        node.save()
        node.peers.broadcast("/blocks", {"block": block, "origin": config.public_url})
        return jsonify(
            {
                "message": "New block forged",
                "seconds": round(time.monotonic() - started, 2),
                "block": block,
            }
        ), 201

    # ---------------------------------------------------------------- names

    @app.get("/names")
    def list_names():
        records = node.names.records()
        return jsonify({"names": records, "count": len(records)})

    @app.get("/names/<name>")
    def get_name(name):
        record = node.names.get(name)
        if record is None:
            return error("no one has this name", 404)
        return jsonify(record)

    @app.get("/names/address/<address>")
    def name_of_address(address):
        record = node.names.by_address.get(address)
        if record is None:
            return error("this address has no name", 404)
        return jsonify(record)

    @app.post("/names")
    def register_name():
        """Claim a name with a record signed by the wallet (see bapicoin/names.py).

        Owners send {"record": {...}}. Other nodes forward records with an
        "origin"; those may be older. Either way the first claim of a name wins.
        """
        body = json_body()
        record = body.get("record") if body else None
        origin = body.get("origin") if body else None
        try:
            changed = node.names.add(record, fresh=origin is None)
        except ValidationError as exc:
            return error(str(exc))
        if changed:
            node.storage.save_names(node.names)
            node.peers.broadcast("/names", {"record": record, "origin": config.public_url or "peer"}, exclude=origin)
            return jsonify({"message": f"the name {record['name']} is now yours", "name": record["name"]}), 201
        return jsonify({"message": "name already known", "name": normalize(record["name"])}), 200

    # ---------------------------------------------------------------- peers

    @app.get("/nodes")
    def list_nodes():
        return jsonify({"nodes": node.peers.list()})

    @app.post("/nodes/register")
    def register_nodes():
        body = json_body()
        nodes = body.get("nodes") if body else None
        if not isinstance(nodes, list) or not nodes:
            return error('send {"nodes": ["http://host:port", ...]}')
        added, rejected = [], {}
        for address in nodes[:50]:
            try:
                added.append(node.peers.add(address))
            except ValueError as exc:
                rejected[str(address)] = str(exc)
        node.save()
        return jsonify({"message": "New nodes have been added", "added": added, "rejected": rejected, "total_nodes": node.peers.list()}), 201

    @app.get("/nodes/resolve")
    def consensus():
        replaced = node.sync_all()
        return jsonify(
            {
                "message": "Our chain was replaced" if replaced else "Our chain is authoritative",
                "replaced": replaced,
                "height": chain.height,
                "total_work": chain.total_work(chain.chain),
            }
        )

    if config.sync_interval > 0:
        threading.Thread(target=node.background_loop, daemon=True).start()
    return app


def _env_flag(name: str, default: bool) -> bool:
    value = os.environ.get(name)
    return default if value is None else value.strip().lower() in ("1", "true", "yes")


def create_app_from_env() -> Flask:
    """Build the app from BAPICOIN_* environment variables (used by gunicorn)."""
    # Show the node's own messages (refused blocks, syncing) in the server log.
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    peers = [p for p in os.environ.get("BAPICOIN_PEERS", "").split(",") if p.strip()]
    return create_app(
        NodeConfig(
            data_dir=os.environ.get("BAPICOIN_DATA_DIR", "data"),
            public_url=os.environ.get("BAPICOIN_PUBLIC_URL") or None,
            peers=peers,
            allow_private_peers=_env_flag("BAPICOIN_ALLOW_PRIVATE_PEERS", False),
            mine_token=os.environ.get("BAPICOIN_MINE_TOKEN") or None,
            mining_max_seconds=float(os.environ.get("BAPICOIN_MINING_MAX_SECONDS", "60")),
            requests_per_minute=int(os.environ.get("BAPICOIN_REQUESTS_PER_MINUTE", "60")),
        )
    )

