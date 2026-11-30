"""Names for addresses, so people can pay "ella" instead of "bapi3f9c...".

A name is claimed with a small record signed by the wallet's private key:

    {"type": "name", "name": "ella", "address": "bapi...", "public_key": "...",
     "timestamp": 1770000000, "network": "bapicoin-testnet-1", "signature": "..."}

Every node checks the signature, so nobody can claim a name for an address
they don't own. Each name belongs to one address and each address has one
name, for good: the first claim a node sees wins, and a later claim can never
replace it. Nodes copy each other's records, so a name claimed on one node
reaches the others.

The registry lives next to the chain, not inside blocks: it is a directory
that helps people find addresses. Payments still go to the address.
"""

import re
import threading
import time

from . import crypto
from .transaction import ValidationError

NAME_FIELDS = ("type", "name", "address", "public_key", "timestamp", "network", "signature")
NAME_PATTERN = re.compile(r"^[a-z][a-z0-9_]{2,19}$")
RESERVED = {"coinbase", "you", "me", "admin", "bapicoin", "miner", "network", "node", "none", "unknown"}
MAX_NAMES = 100_000
# A claim sent straight to this node must carry the current time. Records
# copied from other nodes can be older.
MAX_CLOCK_DRIFT = 10 * 60


def normalize(name) -> str:
    return name.strip().lower() if isinstance(name, str) else ""


def signing_payload(record: dict) -> bytes:
    return crypto.canonical_json({k: record[k] for k in NAME_FIELDS if k != "signature"})


def create_record(private_key_hex: str, name: str, network: str, timestamp: int | None = None) -> dict:
    """Build and sign a name claim. Run this on the owner's machine."""
    public_key = crypto.public_key_from_private(private_key_hex)
    record = {
        "type": "name",
        "name": normalize(name),
        "address": crypto.address_from_public_key(public_key),
        "public_key": public_key,
        "timestamp": int(time.time()) if timestamp is None else timestamp,
        "network": network,
        "signature": "",
    }
    record["signature"] = crypto.sign(private_key_hex, signing_payload(record))
    return record


def check_name(name: str) -> None:
    if not NAME_PATTERN.match(name):
        raise ValidationError("a name has 3 to 20 characters: lowercase letters, digits or _, starting with a letter")
    if name in RESERVED:
        raise ValidationError(f"the name {name} is reserved")


def check_record(record, network: str) -> None:
    if not isinstance(record, dict) or set(record) != set(NAME_FIELDS):
        raise ValidationError(f"a name record needs exactly the fields {', '.join(NAME_FIELDS)}")
    if record["type"] != "name":
        raise ValidationError("not a name record")
    if not isinstance(record["name"], str):
        raise ValidationError("name must be text")
    check_name(record["name"])
    if record["network"] != network:
        raise ValidationError("name record is for another network")
    timestamp = record["timestamp"]
    if not isinstance(timestamp, int) or isinstance(timestamp, bool) or timestamp < 0:
        raise ValidationError("timestamp must be a whole number of seconds")
    if timestamp > time.time() + MAX_CLOCK_DRIFT:
        raise ValidationError("timestamp is in the future")
    public_key = record["public_key"]
    if not crypto.is_hex(public_key, 64) or crypto.address_from_public_key(public_key) != record["address"]:
        raise ValidationError("public_key does not belong to the address")
    if not crypto.verify(public_key, signing_payload(record), record["signature"]):
        raise ValidationError("invalid signature")


class NameRegistry:
    def __init__(self, network: str):
        self.network = network
        self.by_name: dict = {}
        self.by_address: dict = {}
        self.lock = threading.Lock()

    def __len__(self) -> int:
        return len(self.by_name)

    def records(self) -> list:
        with self.lock:
            return sorted(self.by_name.values(), key=lambda r: (r["timestamp"], r["name"]))

    def get(self, name: str):
        return self.by_name.get(normalize(name))

    def name_of(self, address: str):
        record = self.by_address.get(address)
        return record["name"] if record else None

    def add(self, record, fresh: bool = False) -> bool:
        """Add a signed record. Returns True if it changed the registry.

        A record never replaces an existing one: the first claim wins.
        ``fresh`` is for records sent directly by their owner: they must be
        recent, and a clash is reported as an error instead of being skipped.
        Raises ValidationError when the record is refused.
        """
        check_record(record, self.network)
        if fresh and abs(record["timestamp"] - time.time()) > MAX_CLOCK_DRIFT:
            raise ValidationError("timestamp is too far from the current time; check your clock")
        with self.lock:
            same = self.by_name.get(record["name"])
            if same is not None and same["address"] == record["address"]:
                return False  # already known
            if same is not None:
                if fresh:
                    raise ValidationError(f"the name {record['name']} is already taken")
                return False
            existing = self.by_address.get(record["address"])
            if existing is not None:
                if fresh:
                    raise ValidationError(f"this wallet already has the name {existing['name']}")
                return False
            if len(self.by_name) >= MAX_NAMES:
                raise ValidationError("the name list is full")
            self.by_name[record["name"]] = record
            self.by_address[record["address"]] = record
            return True

    def merge(self, records) -> int:
        """Add records received from another node; bad ones are skipped."""
        changed = 0
        for record in records if isinstance(records, list) else []:
            try:
                changed += self.add(record)
            except ValidationError:
                continue
        return changed
