import socket
import threading
import time

import pytest
import requests
from werkzeug.serving import make_server

from bapicoin import transaction as t
from bapicoin.node import NodeConfig, create_app
from bapicoin.p2p import PeerManager, normalize_peer


@pytest.mark.parametrize("raw, expected", [
    ("127.0.0.1:5002", "http://127.0.0.1:5002"),
    ("http://127.0.0.1:5002/", "http://127.0.0.1:5002"),
    ("https://node.example.com", "https://node.example.com"),
])
def test_normalize_peer(raw, expected):
    assert normalize_peer(raw) == expected


@pytest.mark.parametrize("raw", ["", "ftp://x", "http://h/path", "http://u:p@h", "http://h:99999"])
def test_normalize_peer_rejects(raw):
    with pytest.raises(ValueError):
        normalize_peer(raw)


def test_private_peers_can_be_refused():
    peers = PeerManager(allow_private=False)
    with pytest.raises(ValueError, match="private"):
        peers.add("http://127.0.0.1:5000")


def test_cannot_add_self():
    with pytest.raises(ValueError):
        PeerManager(self_url="http://127.0.0.1:5001").add("127.0.0.1:5001")


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def network(tmp_path, params):
    """Start real HTTP nodes in threads; node 2+ use node 1 as seed peer."""
    servers = []

    def start(count):
        urls = [f"http://127.0.0.1:{free_port()}" for _ in range(count)]
        for i, url in enumerate(urls):
            config = NodeConfig(
                data_dir=str(tmp_path / f"n{i}"), params=params, public_url=url,
                peers=[urls[0]] if i else [], sync_interval=0.5,
            )
            server = make_server("127.0.0.1", int(url.rsplit(":", 1)[1]), create_app(config), threaded=True)
            threading.Thread(target=server.serve_forever, daemon=True).start()
            servers.append(server)
        return urls

    yield start
    for server in servers:
        server.shutdown()


def wait_for(condition, timeout=15):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if condition():
            return True
        time.sleep(0.2)
    return False


def test_three_nodes_share_blocks_and_transactions(network, params, alice, bob):
    a, b, c = network(3)
    assert wait_for(lambda: len(requests.get(a + "/nodes").json()["nodes"]) == 2)

    requests.post(b + "/mine", json={"miner_address": alice.address})
    assert wait_for(lambda: all(requests.get(u + "/").json()["height"] == 1 for u in (a, b, c)))

    tx = t.create_transaction(alice.private_key, bob.address, 100, 1, 0, params.network_id)
    assert requests.post(c + "/transactions/new", json=tx).status_code == 201
    assert wait_for(lambda: requests.get(a + "/mempool").json()["size"] == 1)

    requests.post(a + "/mine", json={"miner_address": alice.address})
    assert wait_for(lambda: all(requests.get(f"{u}/balance/{bob.address}").json()["balance"] == 100 for u in (a, b, c)))
