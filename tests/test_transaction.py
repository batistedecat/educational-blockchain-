import pytest

from bapicoin import transaction as t
from bapicoin.params import COIN

NET = "bapicoin-test"
MAX = 10**15


def make(alice, bob, **changes):
    tx = t.create_transaction(alice.private_key, bob.address, 5 * COIN, 1000, 0, NET)
    tx.update(changes)
    return tx


def test_valid_transaction_passes(alice, bob):
    t.check_transaction(make(alice, bob), NET, MAX)


@pytest.mark.parametrize("amount", [0, -500, 1.5, "lots", True, None, MAX + 1])
def test_bad_amounts_rejected(alice, bob, amount):
    tx = t.create_transaction(alice.private_key, bob.address, 1, 0, 0, NET)
    tx["amount"] = amount
    with pytest.raises(t.ValidationError):
        t.check_transaction(tx, NET, MAX)


def test_changing_any_field_breaks_signature(alice, bob):
    for field, value in [("amount", 6 * COIN), ("fee", 0), ("nonce", 1), ("recipient", alice.address)]:
        with pytest.raises(t.ValidationError):
            t.check_transaction(make(alice, bob, **{field: value}), NET, MAX)


def test_cannot_spend_from_someone_elses_address(alice, bob):
    # Signed by alice but claims to come from bob.
    with pytest.raises(t.ValidationError, match="does not belong"):
        t.check_transaction(make(alice, bob, sender=bob.address, recipient=alice.address), NET, MAX)


def test_fake_system_or_coinbase_sender_rejected(alice, bob):
    for sender in ["system", t.COINBASE]:
        with pytest.raises(t.ValidationError):
            t.check_transaction(make(alice, bob, sender=sender), NET, MAX)


def test_wrong_network_rejected(alice, bob):
    tx = t.create_transaction(alice.private_key, bob.address, 1, 0, 0, "other-net")
    with pytest.raises(t.ValidationError, match="network"):
        t.check_transaction(tx, NET, MAX)


def test_unknown_or_missing_fields_rejected(alice, bob):
    tx = make(alice, bob)
    tx["extra"] = 1
    with pytest.raises(t.ValidationError):
        t.check_transaction(tx, NET, MAX)
    tx = make(alice, bob)
    del tx["fee"]
    with pytest.raises(t.ValidationError):
        t.check_transaction(tx, NET, MAX)
    with pytest.raises(t.ValidationError):
        t.check_transaction(None, NET, MAX)


def test_amount_parsing():
    assert t.parse_amount("1.5") == 150_000_000
    assert t.parse_amount("0.00000001") == 1
    assert t.format_amount(150_000_000) == "1.5"
    assert t.format_amount(3 * COIN) == "3"
    with pytest.raises(t.ValidationError):
        t.parse_amount("0.000000001")
    with pytest.raises(t.ValidationError):
        t.parse_amount("abc")
