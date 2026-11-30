"""Blocks, block hashes and Proof of Work.

A block has a *header* (small, fixed set of fields) and a list of
transactions. The transactions are summarised in the header by their
``merkle_root``, so the header hash commits to every transaction. Proof of
Work is done on the header hash, which means changing any transaction in a
block invalidates its Proof of Work, and (through ``previous_hash``) every
block after it as well.
"""

import time

from .crypto import canonical_json, sha256_hex
from .transaction import tx_id

HEADER_FIELDS = (
    "index",
    "timestamp",
    "previous_hash",
    "merkle_root",
    "difficulty",
    "nonce",
    "network",
)
BLOCK_FIELDS = HEADER_FIELDS + ("hash", "transactions")
MAX_TARGET = 2**256


def merkle_root(transactions: list) -> str:
    """Hash the transaction ids pairwise until one hash is left (Bitcoin-style)."""
    level = [tx_id(tx) for tx in transactions]
    if not level:
        return sha256_hex(b"")
    while len(level) > 1:
        if len(level) % 2 == 1:
            level.append(level[-1])
        level = [sha256_hex((a + b).encode()) for a, b in zip(level[0::2], level[1::2])]
    return level[0]


def header_of(block: dict) -> dict:
    return {field: block[field] for field in HEADER_FIELDS}


def hash_header(block: dict) -> str:
    return sha256_hex(canonical_json(header_of(block)))


def target_for(difficulty: int) -> int:
    return MAX_TARGET // difficulty


def meets_difficulty(block_hash: str, difficulty: int) -> bool:
    return int(block_hash, 16) < target_for(difficulty)


def mine(
    template: dict,
    max_seconds: float | None = None,
    start_nonce: int = 0,
    max_tries: int | None = None,
) -> dict | None:
    """Try nonces until the header hash is below the target.

    Returns the finished block, or None if ``max_seconds`` ran out or
    ``max_tries`` nonces (counting from ``start_nonce``) were tried first.
    Calling it in chunks lets a user interface show progress.
    The header is serialised once and only the nonce digits change, which
    keeps this pure-Python loop reasonably fast.
    """
    block = dict(template)
    block["nonce"] = 0
    prefix, suffix = canonical_json(header_of(block)).split(b'"nonce":0', 1)
    prefix += b'"nonce":'
    target = target_for(block["difficulty"])
    deadline = None if max_seconds is None else time.monotonic() + max_seconds
    nonce = start_nonce
    end = None if max_tries is None else start_nonce + max_tries
    while True:
        digest = sha256_hex(prefix + str(nonce).encode() + suffix)
        if int(digest, 16) < target:
            block["nonce"] = nonce
            block["hash"] = digest
            return block
        nonce += 1
        if end is not None and nonce >= end:
            return None
        if deadline is not None and nonce % 20_000 == 0 and time.monotonic() > deadline:
            return None


def genesis_block(params) -> dict:
    """The first block, identical on every node. It needs no Proof of Work."""
    block = {
        "index": 0,
        "timestamp": params.genesis_timestamp,
        "previous_hash": "0" * 64,
        "merkle_root": sha256_hex(params.genesis_message.encode()),
        "difficulty": params.initial_difficulty,
        "nonce": 0,
        "network": params.network_id,
        "transactions": [],
    }
    block["hash"] = hash_header(block)
    return block
