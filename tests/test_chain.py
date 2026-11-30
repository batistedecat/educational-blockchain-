import copy
import time

import pytest

from bapicoin import block as blk
from bapicoin import transaction as t
from bapicoin.chain import Blockchain
from bapicoin.params import COIN, Params
from bapicoin.transaction import ValidationError


def send(chain, sender, recipient, amount, fee=0, nonce=None):
    nonce = chain.next_nonce(sender.address) if nonce is None else nonce
    return t.create_transaction(sender.private_key, recipient.address, amount, fee, nonce, chain.params.network_id)


def mine(chain, wallet, n=1):
    for _ in range(n):
        assert chain.mine_block(wallet.address) is not None


def test_every_node_has_the_same_genesis(params):
    assert Blockchain(params).chain[0] == Blockchain(params).chain[0]


def test_mining_pays_the_reward(chain, alice):
    mine(chain, alice, 2)
    assert chain.height == 2
    assert chain.balance(alice.address) == 2 * chain.params.block_reward
    chain.validate_chain(chain.chain)


def test_transfer_with_fee(chain, alice, bob):
    mine(chain, alice)
    chain.add_transaction(send(chain, alice, bob, 1 * COIN, fee=500))
    mine(chain, alice)
    assert chain.balance(bob.address) == 1 * COIN
    assert chain.balance(alice.address) == 2 * chain.params.block_reward - 1 * COIN
    assert not chain.mempool


def test_overspending_is_rejected(chain, alice, bob):
    mine(chain, alice)
    with pytest.raises(ValidationError, match="insufficient funds"):
        chain.add_transaction(send(chain, alice, bob, chain.params.block_reward + 1))


def test_pending_spends_count_against_balance(chain, alice, bob):
    mine(chain, alice)
    half = chain.params.block_reward // 2
    chain.add_transaction(send(chain, alice, bob, half))
    chain.add_transaction(send(chain, alice, bob, half))
    with pytest.raises(ValidationError, match="insufficient funds"):
        chain.add_transaction(send(chain, alice, bob, 1))


def test_replay_and_wrong_nonce_rejected(chain, alice, bob):
    mine(chain, alice)
    tx = send(chain, alice, bob, 1)
    chain.add_transaction(tx)
    with pytest.raises(ValidationError, match="already known"):
        chain.add_transaction(tx)
    mine(chain, alice)
    with pytest.raises(ValidationError):
        chain.add_transaction(tx)  # already confirmed
    with pytest.raises(ValidationError, match="nonce"):
        chain.add_transaction(send(chain, alice, bob, 1, nonce=5))


def test_tampered_transaction_is_detected(chain, alice, bob):
    mine(chain, alice)
    chain.add_transaction(send(chain, alice, bob, 1 * COIN))
    mine(chain, alice, 2)
    forged = copy.deepcopy(chain.chain)
    forged[2]["transactions"][1]["amount"] = 2 * COIN
    with pytest.raises(ValidationError):
        chain.validate_chain(forged)


def test_rewriting_history_needs_proof_of_work(chain, alice, bob):
    """The old attack: edit a block and just re-link the following blocks."""
    mine(chain, alice, 4)
    forged = copy.deepcopy(chain.chain)
    forged[1]["transactions"][0]["recipient"] = bob.address
    for i in range(1, len(forged)):
        if i > 1:
            forged[i]["previous_hash"] = forged[i - 1]["hash"]
        forged[i]["merkle_root"] = blk.merkle_root(forged[i]["transactions"])
        forged[i]["hash"] = blk.hash_header(forged[i])  # header hash without redoing PoW
    with pytest.raises(ValidationError, match="Proof of Work"):
        chain.validate_chain(forged)


def test_forged_chain_printing_money_is_rejected(chain, alice):
    """The old attack: a longer chain paying an attacker 10**12 coins."""
    attacker = Blockchain(chain.params)
    template = attacker.block_template(alice.address)
    template["transactions"][0]["amount"] = 10**12
    template["merkle_root"] = blk.merkle_root(template["transactions"])
    forged = blk.mine(template)
    with pytest.raises(ValidationError, match="coinbase"):
        attacker.add_block(forged)
    with pytest.raises(ValidationError, match="coinbase"):
        chain.validate_chain(attacker.chain + [forged])


def test_foreign_genesis_rejected(chain, alice, params):
    other = Blockchain(Params(**{**params.__dict__, "genesis_message": "something else"}))
    other.mine_block(alice.address)
    with pytest.raises(ValidationError, match="genesis"):
        chain.validate_chain(other.chain)


def test_block_with_extra_coinbase_rejected(chain, alice, bob):
    template = chain.block_template(alice.address)
    template["transactions"].append(t.create_coinbase(bob.address, 1, 1, chain.params.network_id))
    template["merkle_root"] = blk.merkle_root(template["transactions"])
    with pytest.raises(ValidationError):
        chain.add_block(blk.mine(template))


def test_future_timestamp_rejected(chain, alice):
    template = chain.block_template(alice.address, now=int(time.time()) + 3 * 3600)
    with pytest.raises(ValidationError, match="future"):
        chain.add_block(blk.mine(template))


def test_block_not_on_tip_is_reported_as_fork(chain, alice):
    other = Blockchain(chain.params)
    mine(other, alice, 2)
    assert chain.add_block(other.chain[2]) == "fork"
    assert chain.add_block(other.chain[1]) == "added"
    assert chain.add_block(other.chain[1]) == "known"


def test_most_work_wins_and_orphaned_transactions_return(chain, alice, bob):
    mine(chain, alice)
    rival = Blockchain(chain.params)
    rival.replace_chain(chain.chain)
    tx = send(chain, alice, bob, 1 * COIN)
    chain.add_transaction(tx)
    mine(chain, alice)  # our chain: tx confirmed at height 2
    mine(rival, bob, 3)  # rival: more work, without the tx
    assert not chain.replace_chain(chain.chain[:2])  # less work: ignored
    assert chain.replace_chain(rival.chain)
    assert chain.height == 4
    assert t.tx_id(tx) in chain.mempool  # back in the mempool, not lost


def test_difficulty_increases_when_blocks_are_fast(alice):
    params = Params(network_id="bapicoin-test", initial_difficulty=2**8, min_difficulty=2**8,
                    retarget_interval=4, target_block_time=60, genesis_timestamp=int(time.time()) - 100)
    chain = Blockchain(params)
    for _ in range(8):
        template = chain.block_template(alice.address, now=chain.last_block["timestamp"] + 1)
        assert chain.add_block(blk.mine(template)) == "added"
    assert chain.last_block["difficulty"] > params.initial_difficulty
    chain.validate_chain(chain.chain)


def test_reward_halving(params):
    assert params.block_reward_at(0) == params.block_reward
    assert params.block_reward_at(params.halving_interval) == params.block_reward // 2
    assert params.block_reward_at(params.halving_interval * 100) == 0


def test_mining_in_chunks_finds_the_same_block(chain, alice):
    template = chain.block_template(alice.address)
    full = blk.mine(template)
    nonce, found = 0, None
    while found is None:
        found = blk.mine(template, start_nonce=nonce, max_tries=1000)
        nonce += 1000
    assert found == full
    assert chain.add_block(found) == "added"
