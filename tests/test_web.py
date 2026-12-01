"""The node also serves the web interface: browsers get HTML, programs get JSON."""

import pytest

from bapicoin.node import NodeConfig, create_app


@pytest.fixture
def client(tmp_path, params):
    return create_app(NodeConfig(data_dir=str(tmp_path / "node"), params=params, sync_interval=0)).test_client()


def test_programs_still_get_json_from_root(client):
    for headers in ({}, {"Accept": "*/*"}, {"Accept": "application/json"}):
        response = client.get("/", headers=headers)
        assert response.is_json and "height" in response.get_json()


def test_browsers_get_the_web_page(client):
    browser = "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"
    response = client.get("/", headers={"Accept": browser})
    assert response.mimetype == "text/html"
    page = response.get_data(as_text=True)
    assert "BapiCoin" in page and "__VERSION__" not in page
    # ?format=json lets the page itself ask for the node info
    assert client.get("/?format=json", headers={"Accept": browser}).is_json


@pytest.mark.parametrize(
    "path",
    ["app.js", "app.css", "sha256.js", "miner-worker.js", "views/welcome.js", "views/mine.js", "views/explorer.js", "vendor/noble-ed25519.js"],
)
def test_web_files_are_served(client, path):
    response = client.get(f"/static/{path}")
    assert response.status_code == 200
    response.close()
