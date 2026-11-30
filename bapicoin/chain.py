"""The blockchain: validation, balances, the mempool and consensus.

Consensus rule: every node follows the *valid* chain with the most
cumulative Proof of Work (the sum of all block difficulties). Simply having
more blocks is not enough, because cheap low-difficulty blocks would
otherwise win.
"""

import statistics
import threading
import time
from dataclasses import dataclass, field

from . import block as blk
from . import transaction as txn
from .crypto import canonical_json, is_hex, is_valid_address
from .params import DEFAULT_PARAMS, Params
from .transaction import ValidationError


@dataclass
class State:
    """Balances and nonces of every address, i.e. 'who owns what' right now."""

    balances: dict = field(default_factory=dict)
    nonces: dict = field(default_factory=dict)

    def copy(self) -> "State":
        return State(dict(self.balances), dict(self.nonces))

    def balance(self, address: str) -> int:
        return self.balances.get(address, 0)

    def nonce(self, address: str) -> int:
        return self.nonces.get(address, 0)

    def apply(self, tx: dict) -> None:
        """Apply one transaction, or raise ValidationError and leave the state unchanged."""
        if txn.is_coinbase(tx):
            self.balances[tx["recipient"]] = self.balance(tx["recipient"]) + tx["amount"]
            return
        sender, cost = tx["sender"], tx["amount"] + tx["fee"]
        if tx["nonce"] != self.nonce(sender):
            raise ValidationError(
                f"wrong nonce {tx['nonce']} for {sender}: expected {self.nonce(sender)}"
            )
        if self.balance(sender) < cost:
            raise ValidationError(
                f"insufficient funds: {sender} has {self.balance(sender)} units, needs {cost}"
            )
        self.balances[sender] = self.balance(sender) - cost
        self.balances[tx["recipient"]] = self.balance(tx["recipient"]) + tx["amount"]
        self.nonces[sender] = tx["nonce"] + 1


def _is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


class Blockchain:
    def __init__(self, params: Params = DEFAULT_PARAMS):
        self.params = params
        self.lock = threading.RLock()  # Flask serves requests on several threads
        self.chain: list = [blk.genesis_block(params)]
        self.state = State()
        self.mempool: dict = {}  # tx id -> tx, in arrival order
        self.tx_index: dict = {}  # tx id -> block index, for confirmed transactions

    # ------------------------------------------------------------------ info

    @property
    def last_block(self) -> dict:
        return self.chain[-1]

    @property
    def height(self) -> int:
        return self.last_block["index"]

    @staticmethod
    def total_work(blocks: list) -> int:
        return sum(b["difficulty"] for b in blocks[1:])

    def balance(self, address: str) -> int:
        with self.lock:
            return self.state.balance(address)

    def next_nonce(self, address: str) -> int:
        """The nonce the next transaction from ``address`` must use (counts the mempool)."""
        with self.lock:
            return self.pending_state().nonce(address)

    def find_transaction(self, tx_hash: str):
        """Return (tx, block_index) for confirmed, (tx, None) for pending, or (None, None)."""
        with self.lock:
            if tx_hash in self.tx_index:
                index = self.tx_index[tx_hash]
                for tx in self.chain[index]["transactions"]:
                    if txn.tx_id(tx) == tx_hash:
                        return tx, index
            if tx_hash in self.mempool:
                return self.mempool[tx_hash], None
            return None, None

    # ------------------------------------------------------- consensus rules

    def expected_difficulty(self, previous_blocks: list) -> int:
        """Difficulty the next block must use, given the blocks before it.

        Every ``retarget_interval`` blocks the difficulty is scaled so that
        blocks arrive every ``target_block_time`` seconds on average.
        """
        p = self.params
        previous = previous_blocks[-1]
        next_index = previous["index"] + 1
        if next_index % p.retarget_interval != 0 or next_index < p.retarget_interval:
            return previous["difficulty"]
        first = previous_blocks[next_index - p.retarget_interval]
        actual = max(1, previous["timestamp"] - first["timestamp"])
        expected = p.target_block_time * (p.retarget_interval - 1)
        new = previous["difficulty"] * expected // actual
        new = max(previous["difficulty"] // p.max_retarget_factor, new)
        new = min(previous["difficulty"] * p.max_retarget_factor, new)
        return max(p.min_difficulty, new)

    def median_time_past(self, previous_blocks: list) -> int:
        recent = [b["timestamp"] for b in previous_blocks[-self.params.median_time_span:]]
        return int(statistics.median(recent))

    def _check_block_shape(self, block) -> None:
        if not isinstance(block, dict) or set(block) != set(blk.BLOCK_FIELDS):
            raise ValidationError("block has missing or unexpected fields")
        for name in ("index", "timestamp", "difficulty", "nonce"):
            if not _is_int(block[name]) or block[name] < 0:
                raise ValidationError(f"block {name} must be a non-negative integer")
        for name in ("previous_hash", "merkle_root", "hash"):
            if not is_hex(block[name], 64):
                raise ValidationError(f"block {name} must be 64 hex characters")
        if not isinstance(block["transactions"], list):
            raise ValidationError("block transactions must be a list")

    def validate_block(self, block: dict, previous_blocks: list, state: State, now=None) -> State:
        """Check every rule for ``block`` on top of ``previous_blocks``.

        Returns the new state after the block, or raises ValidationError.
        """
        p = self.params
        now = int(time.time()) if now is None else now
        previous = previous_blocks[-1]
        self._check_block_shape(block)

        if block["network"] != p.network_id:
            raise ValidationError("block belongs to another network")
        if block["index"] != previous["index"] + 1:
            raise ValidationError(f"expected block index {previous['index'] + 1}")
        if block["previous_hash"] != previous["hash"]:
            raise ValidationError("previous_hash does not match the previous block")
        if block["timestamp"] <= self.median_time_past(previous_blocks):
            raise ValidationError("timestamp is too old")
        if block["timestamp"] > now + p.max_future_drift:
            raise ValidationError("timestamp is too far in the future")
        if block["difficulty"] != self.expected_difficulty(previous_blocks):
            raise ValidationError("wrong difficulty")
        if block["hash"] != blk.hash_header(block):
            raise ValidationError("block hash does not match its header (block was altered)")
        if not blk.meets_difficulty(block["hash"], block["difficulty"]):
            raise ValidationError("not enough Proof of Work")

        txs = block["transactions"]
        if not 1 <= len(txs) <= p.max_txs_per_block:
            raise ValidationError(f"a block needs 1 to {p.max_txs_per_block} transactions")
        if block["merkle_root"] != blk.merkle_root(txs):
            raise ValidationError("merkle_root does not match the transactions")

        new_state = state.copy()
        seen = set()
        for tx in txs[1:]:
            txn.check_transaction(tx, p.network_id, p.max_supply)
            tid = txn.tx_id(tx)
            if tid in seen:
                raise ValidationError("duplicate transaction in block")
            seen.add(tid)
            new_state.apply(tx)
        fees = sum(tx["fee"] for tx in txs[1:])
        txn.check_coinbase(
            txs[0], p.network_id, block["index"], p.block_reward_at(block["index"]) + fees
        )
        new_state.apply(txs[0])
        return new_state

    def validate_chain(self, blocks) -> State:
        """Validate a whole chain from genesis. Returns its final state."""
        if not isinstance(blocks, list) or not blocks:
            raise ValidationError("chain must be a non-empty list of blocks")
        if canonical_json(blocks[0]) != canonical_json(self.chain[0]):
            raise ValidationError("chain starts from a different genesis block")
        state = State()
        for i in range(1, len(blocks)):
            try:
                state = self.validate_block(blocks[i], blocks[:i], state)
            except ValidationError as error:
                raise ValidationError(f"block {i}: {error}") from None
        return state

    # ------------------------------------------------------------- mutation

    def add_block(self, block: dict) -> str:
        """Add a block that extends our tip.

        Returns "added", "known" (we already have it) or "fork" (it does not
        build on our tip: the caller should sync with the sender). Raises
        ValidationError for invalid blocks.
        """
        with self.lock:
            index = block.get("index") if isinstance(block, dict) else None
            if _is_int(index) and index <= self.height and self.chain[index]["hash"] == block.get("hash"):
                return "known"
            if not isinstance(block, dict) or block.get("previous_hash") != self.last_block["hash"]:
                return "fork"
            self.state = self.validate_block(block, self.chain, self.state)
            self.chain.append(block)
            for tx in block["transactions"]:
                self.tx_index[txn.tx_id(tx)] = block["index"]
            self._rebuild_mempool(list(self.mempool.values()))
            return "added"

    def replace_chain(self, blocks: list) -> bool:
        """Switch to ``blocks`` if it is valid and has more total work than ours."""
        state = self.validate_chain(blocks)  # slow part, done without the lock
        with self.lock:
            if self.total_work(blocks) <= self.total_work(self.chain):
                return False
            # Transactions from blocks we are abandoning go back into the mempool.
            common = 0
            while (
                common < min(len(blocks), len(self.chain))
                and blocks[common]["hash"] == self.chain[common]["hash"]
            ):
                common += 1
            orphaned = [tx for b in self.chain[common:] for tx in b["transactions"][1:]]
            pending = orphaned + list(self.mempool.values())
            self.chain = list(blocks)
            self.state = state
            self.tx_index = {
                txn.tx_id(tx): b["index"] for b in self.chain for tx in b["transactions"]
            }
            self._rebuild_mempool(pending)
            return True

    def pending_state(self) -> State:
        """The state after applying every mempool transaction (used for nonces/balances)."""
        with self.lock:
            state = self.state.copy()
            for tx in self.mempool.values():
                state.apply(tx)
            return state

    def add_transaction(self, tx: dict) -> str:
        """Validate a signed transaction and put it in the mempool. Returns its id."""
        p = self.params
        txn.check_transaction(tx, p.network_id, p.max_supply)
        tid = txn.tx_id(tx)
        with self.lock:
            if tid in self.mempool or tid in self.tx_index:
                raise ValidationError("transaction already known")
            if len(self.mempool) >= p.max_mempool_size:
                raise ValidationError("mempool is full, try again later")
            self.pending_state().apply(tx)  # raises on bad nonce or insufficient funds
            self.mempool[tid] = tx
            return tid

    def _rebuild_mempool(self, candidates: list) -> None:
        """Keep only transactions that are still valid on top of the current chain."""
        self.mempool = {}
        state = self.state.copy()
        for tx in candidates:
            tid = txn.tx_id(tx)
            if tid in self.tx_index or tid in self.mempool:
                continue
            try:
                state.apply(tx)
            except ValidationError:
                continue
            self.mempool[tid] = tx

    # ---------------------------------------------------------------- mining

    def block_template(self, miner_address: str, now=None) -> dict:
        """An unmined block paying ``miner_address``, filled from the mempool."""
        if not is_valid_address(miner_address):
            raise ValidationError("miner address is not a valid bapicoin address")
        p = self.params
        with self.lock:
            state = self.state.copy()
            chosen = []
            for tx in self.mempool.values():
                if len(chosen) >= p.max_txs_per_block - 1:
                    break
                try:
                    state.apply(tx)
                    chosen.append(tx)
                except ValidationError:
                    continue
            index = self.height + 1
            reward = p.block_reward_at(index) + sum(tx["fee"] for tx in chosen)
            now = int(time.time()) if now is None else now
            template = {
                "index": index,
                "timestamp": max(now, self.median_time_past(self.chain) + 1),
                "previous_hash": self.last_block["hash"],
                "merkle_root": "",
                "difficulty": self.expected_difficulty(self.chain),
                "nonce": 0,
                "network": p.network_id,
                "hash": "",
                "transactions": [txn.create_coinbase(miner_address, reward, index, p.network_id)]
                + chosen,
            }
            template["merkle_root"] = blk.merkle_root(template["transactions"])
            return template

    def mine_block(self, miner_address: str, max_seconds: float | None = None):
        """Build a template, do the Proof of Work and add the block.

        Mining runs without holding the lock so the node keeps answering
        requests. Returns the block, or None if time ran out or another
        block arrived first.
        """
        template = self.block_template(miner_address)
        block = blk.mine(template, max_seconds)
        if block is None:
            return None
        try:
            return block if self.add_block(block) == "added" else None
        except ValidationError:
            return None

    # ----------------------------------------------------------- persistence

    def export(self) -> dict:
        with self.lock:
            return {
                "network": self.params.network_id,
                "chain": list(self.chain),
                "mempool": list(self.mempool.values()),
            }

    def load(self, data: dict) -> None:
        """Restore from ``export()`` output, re-validating everything."""
        if data.get("network") != self.params.network_id:
            raise ValidationError("saved data belongs to another network")
        state = self.validate_chain(data["chain"])
        with self.lock:
            self.chain = list(data["chain"])
            self.state = state
            self.tx_index = {
                txn.tx_id(tx): b["index"] for b in self.chain for tx in b["transactions"]
            }
            self._rebuild_mempool(data.get("mempool", []))
