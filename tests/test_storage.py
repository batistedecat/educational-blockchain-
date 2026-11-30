import json

from bapicoin.chain import Blockchain
from bapicoin.storage import Storage


def test_save_and_load_roundtrip(tmp_path, chain, alice):
    chain.mine_block(alice.address)
    chain.mine_block(alice.address)
    Storage(tmp_path).save(chain, {"http://127.0.0.1:5002"})
    restored = Blockchain(chain.params)
    peers = Storage(tmp_path).load(restored)
    assert peers == ["http://127.0.0.1:5002"]
    assert restored.chain == chain.chain
    assert restored.balance(alice.address) == chain.balance(alice.address)


def test_tampered_file_is_not_trusted(tmp_path, chain, alice):
    chain.mine_block(alice.address)
    storage = Storage(tmp_path)
    storage.save(chain)
    data = json.loads(storage.path.read_text())
    data["chain"][1]["transactions"][0]["amount"] = 10**12
    storage.path.write_text(json.dumps(data))
    restored = Blockchain(chain.params)
    assert storage.load(restored) == []
    assert restored.height == 0
    assert (tmp_path / "node.corrupt.json").exists()


def test_missing_file_means_new_node(tmp_path, chain):
    assert Storage(tmp_path / "new").load(chain) == []
    assert chain.height == 0
