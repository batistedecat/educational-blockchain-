"""Transactions: creating, signing and checking them.

A normal transaction moves coins from one address to another and is signed
with the sender's private key. A *coinbase* transaction is the first
transaction of every block: it creates the miner's reward out of nothing and
therefore has no sender and no signature.

Bapicoin uses an *account model* (like Ethereum): every address has a balance
and a nonce. The nonce counts how many transactions the address has sent, and
each new transaction must use the next number. That stops replay attacks,
where somebody re-submits an old signed transaction to spend it twice.
"""

from decimal import Decimal, InvalidOperation

from . import crypto
from .params import COIN

COINBASE = "COINBASE"
TX_FIELDS = (
    "sender",
    "sender_public_key",
    "recipient",
    "amount",
    "fee",
    "nonce",
    "network",
    "signature",
)


class ValidationError(ValueError):
    """Raised when a transaction or block breaks a rule. The message says which."""


def _is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def signing_payload(tx: dict) -> bytes:
    """The exact bytes that get signed: every field except the signature."""
    return crypto.canonical_json({k: tx[k] for k in TX_FIELDS if k != "signature"})


def tx_id(tx: dict) -> str:
    return crypto.sha256_hex(crypto.canonical_json({k: tx[k] for k in TX_FIELDS}))


def is_coinbase(tx: dict) -> bool:
    return tx.get("sender") == COINBASE


def create_transaction(private_key_hex, recipient, amount, fee, nonce, network) -> dict:
    """Build and sign a transaction. Run this on the sender's own machine."""
    public_key = crypto.public_key_from_private(private_key_hex)
    tx = {
        "sender": crypto.address_from_public_key(public_key),
        "sender_public_key": public_key,
        "recipient": recipient,
        "amount": amount,
        "fee": fee,
        "nonce": nonce,
        "network": network,
        "signature": "",
    }
    tx["signature"] = crypto.sign(private_key_hex, signing_payload(tx))
    return tx


def create_coinbase(recipient, amount, height, network) -> dict:
    """The miner's reward. ``nonce`` is the block height so every coinbase is unique."""
    return {
        "sender": COINBASE,
        "sender_public_key": "",
        "recipient": recipient,
        "amount": amount,
        "fee": 0,
        "nonce": height,
        "network": network,
        "signature": "",
    }


def _check_shape(tx) -> None:
    if not isinstance(tx, dict):
        raise ValidationError("transaction must be a JSON object")
    if set(tx) != set(TX_FIELDS):
        missing = sorted(set(TX_FIELDS) - set(tx))
        extra = sorted(set(tx) - set(TX_FIELDS))
        raise ValidationError(f"wrong transaction fields (missing {missing}, unexpected {extra})")
    for field in ("amount", "fee", "nonce"):
        if not _is_int(tx[field]):
            raise ValidationError(f"{field} must be a whole number of units")
    if not crypto.is_valid_address(tx["recipient"]):
        raise ValidationError("recipient is not a valid bapicoin address")


def check_transaction(tx, network: str, max_amount: int) -> None:
    """Checks that need no knowledge of balances ("stateless" checks).

    Balance and nonce checks happen in ``Blockchain`` because they depend on
    the current state of the chain.
    """
    _check_shape(tx)
    if is_coinbase(tx):
        raise ValidationError("users cannot submit coinbase (reward) transactions")
    if tx["network"] != network:
        raise ValidationError(f"transaction is for network {tx['network']!r}, not {network!r}")
    if not 0 < tx["amount"] <= max_amount:
        raise ValidationError("amount must be positive and below the maximum supply")
    if not 0 <= tx["fee"] <= max_amount:
        raise ValidationError("fee must be zero or positive")
    if tx["nonce"] < 0:
        raise ValidationError("nonce must not be negative")
    if not crypto.is_valid_address(tx["sender"]):
        raise ValidationError("sender is not a valid bapicoin address")
    if tx["sender"] == tx["recipient"]:
        raise ValidationError("sender and recipient must differ")
    public_key = tx["sender_public_key"]
    if not crypto.is_hex(public_key, 64) or crypto.address_from_public_key(public_key) != tx["sender"]:
        raise ValidationError("sender_public_key does not belong to the sender address")
    if not crypto.verify(tx["sender_public_key"], signing_payload(tx), tx["signature"]):
        raise ValidationError("invalid signature")


def check_coinbase(tx, network: str, height: int, expected_amount: int) -> None:
    _check_shape(tx)
    if not is_coinbase(tx):
        raise ValidationError("the first transaction of a block must be the coinbase reward")
    if tx["network"] != network:
        raise ValidationError("coinbase is for another network")
    if tx["nonce"] != height:
        raise ValidationError("coinbase nonce must equal the block index")
    if tx["fee"] != 0 or tx["sender_public_key"] != "" or tx["signature"] != "":
        raise ValidationError("coinbase must have no fee, public key or signature")
    if tx["amount"] != expected_amount:
        raise ValidationError(
            f"coinbase pays {tx['amount']} units but block reward + fees is {expected_amount}"
        )


def parse_amount(text) -> int:
    """Convert a human amount like "1.5" (BAPI) into whole units."""
    try:
        value = Decimal(str(text)) * COIN
    except InvalidOperation:
        raise ValidationError(f"not a number: {text!r}") from None
    if value != value.to_integral_value():
        raise ValidationError("amount has more than 8 decimal places")
    return int(value)


def format_amount(units: int) -> str:
    """Convert whole units back into a human BAPI string, e.g. 150000000 -> "1.5"."""
    sign = "-" if units < 0 else ""
    whole, frac = divmod(abs(units), COIN)
    frac_text = f"{frac:08d}".rstrip("0")
    return f"{sign}{whole}.{frac_text}" if frac_text else f"{sign}{whole}"
