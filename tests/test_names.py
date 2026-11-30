import time

import pytest

from bapicoin import names
from bapicoin.names import NameRegistry, create_record
from bapicoin.node import NodeConfig, create_app
from bapicoin.transaction import ValidationError


@pytest.fixture
def registry(params):
    return NameRegistry(params.network_id)


def test_claim_and_look_up(registry, params, alice):
    record = create_record(alice.private_key, "Ella", params.network_id)
    assert record["name"] == "ella"
    assert registry.add(record, fresh=True)
    assert registry.get("ELLA")["address"] == alice.address
    assert registry.name_of(alice.address) == "ella"
    assert not registry.add(record)  # already known


def test_first_claim_wins(registry, params, alice, bob):
    registry.add(create_record(alice.private_key, "ella", params.network_id), fresh=True)
    with pytest.raises(ValidationError, match="already taken"):
        registry.add(create_record(bob.private_key, "ella", params.network_id), fresh=True)
    # even a backdated claim copied from another node cannot replace it
    old = create_record(bob.private_key, "ella", params.network_id, timestamp=1)
    assert not registry.add(old)
    assert registry.get("ella")["address"] == alice.address


def test_one_name_per_wallet(registry, params, alice):
    registry.add(create_record(alice.private_key, "ella", params.network_id), fresh=True)
    with pytest.raises(ValidationError, match="already has the name"):
        registry.add(create_record(alice.private_key, "ella2", params.network_id), fresh=True)


@pytest.mark.parametrize("name", ["ab", "1abc", "has space", "x" * 21, "coinbase", "émile"])
def test_bad_names(registry, params, alice, name):
    with pytest.raises(ValidationError):
        registry.add(create_record(alice.private_key, name, params.network_id), fresh=True)


def test_forged_or_tampered_records_are_refused(registry, params, alice, bob):
    record = create_record(alice.private_key, "ella", params.network_id)
    with pytest.raises(ValidationError, match="signature"):
        registry.add({**record, "name": "other"}, fresh=True)
    with pytest.raises(ValidationError, match="does not belong"):
        registry.add({**record, "address": bob.address}, fresh=True)
    with pytest.raises(ValidationError, match="another network"):
        registry.add(create_record(alice.private_key, "ella", "other-net"), fresh=True)


def test_direct_claims_must_be_recent(registry, params, alice):
    stale = create_record(alice.private_key, "ella", params.network_id, timestamp=int(time.time()) - 3600)
    with pytest.raises(ValidationError, match="current time"):
        registry.add(stale, fresh=True)
    assert registry.add(stale)  # but a copy from another node is fine


def test_names_api_and_restart(tmp_path, params, alice, bob):
    def make():
        return create_app(NodeConfig(data_dir=str(tmp_path), params=params, sync_interval=0)).test_client()

    client = make()
    record = create_record(alice.private_key, "ella", params.network_id)
    assert client.post("/names", json={"record": record}).status_code == 201
    taken = client.post("/names", json={"record": create_record(bob.private_key, "ella", params.network_id)})
    assert taken.status_code == 400 and "taken" in taken.get_json()["error"]
    assert client.get("/names/ella").get_json()["address"] == alice.address
    assert client.get(f"/names/address/{alice.address}").get_json()["name"] == "ella"
    assert client.get("/names/nobody").status_code == 404

    client = make()  # names survive a restart
    assert client.get("/names").get_json()["count"] == 1


def test_signature_matches_browser_format(alice, params):
    # The web page signs the same canonical JSON of every field but the signature.
    record = create_record(alice.private_key, "ella", params.network_id)
    payload = names.signing_payload(record)
    assert payload.startswith(b'{"address":') and b'"signature"' not in payload
