import pytest

from bapicoin import transaction as t
from bapicoin.node import NodeConfig, create_app
from bapicoin.params import COIN


@pytest.fixture
def make_client(tmp_path, params):
    def make(**overrides):
        config = NodeConfig(data_dir=str(tmp_path / "node"), params=params, sync_interval=0, **overrides)
        return create_app(config).test_client()
    return make


@pytest.fixture
def client(make_client):
    return make_client()


def test_mine_requires_post_and_address(client, alice):
    assert client.get("/mine").status_code == 405
    assert client.post("/mine", json={}).status_code == 400
    response = client.post("/mine", json={"miner_address": alice.address})
    assert response.status_code == 201
    assert response.json["block"]["index"] == 1


def test_mine_token(make_client, alice):
    client = make_client(mine_token="secret")
    assert client.post("/mine", json={"miner_address": alice.address}).status_code == 403
    response = client.post("/mine", json={"miner_address": alice.address}, headers={"X-Mine-Token": "secret"})
    assert response.status_code == 201


@pytest.mark.parametrize("kwargs", [
    {"data": "null", "content_type": "application/json"},
    {"data": "not json"},
    {"json": {"sender": "alice", "recipient": "bob", "amount": -500}},
    {"json": {"sender": "system", "recipient": "me", "amount": 10**9}},
])
def test_bad_transactions_get_400_not_500(client, kwargs):
    assert client.post("/transactions/new", **kwargs).status_code == 400


def test_send_and_confirm(client, params, alice, bob):
    client.post("/mine", json={"miner_address": alice.address})
    nonce = client.get(f"/balance/{alice.address}").json["next_nonce"]
    tx = t.create_transaction(alice.private_key, bob.address, 1 * COIN, 10, nonce, params.network_id)
    response = client.post("/transactions/new", json=tx)
    assert response.status_code == 201
    tid = response.json["tx_id"]
    assert client.get(f"/transactions/{tid}").json["status"] == "pending"
    assert client.get("/mempool").json["size"] == 1
    client.post("/mine", json={"miner_address": alice.address})
    assert client.get(f"/transactions/{tid}").json["status"] == "confirmed"
    assert client.get(f"/balance/{bob.address}").json["balance_bapi"] == "1"


def test_chain_and_blocks_endpoints(client, alice):
    client.post("/mine", json={"miner_address": alice.address})
    chain = client.get("/chain").json
    assert chain["length"] == 2
    assert client.get("/blocks?start=1").json["blocks"] == chain["chain"][1:]
    assert client.get("/blocks/1").json == chain["chain"][1]
    assert client.get("/blocks/9").status_code == 404


def test_register_nodes_normalizes_and_rejects(client):
    response = client.post("/nodes/register", json={"nodes": ["127.0.0.1:5002", "ftp://x", "http://h/path"]})
    assert response.json["added"] == ["http://127.0.0.1:5002"]
    assert set(response.json["rejected"]) == {"ftp://x", "http://h/path"}
    assert client.post("/nodes/register", json={}).status_code == 400


def test_resolve_survives_dead_peers(client):
    client.post("/nodes/register", json={"nodes": ["http://127.0.0.1:1"]})
    response = client.get("/nodes/resolve")
    assert response.status_code == 200
    assert response.json["replaced"] is False


def test_rate_limit(make_client):
    client = make_client(requests_per_minute=3)
    codes = [client.post("/nodes/register", json={}).status_code for _ in range(4)]
    assert codes == [400, 400, 400, 429]


def test_state_survives_restart(make_client, alice):
    make_client().post("/mine", json={"miner_address": alice.address})
    assert make_client().get("/").json["height"] == 1
