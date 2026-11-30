"""Network rules ("consensus parameters").

Every node on the same network must use exactly the same values, otherwise
they will disagree about which blocks are valid. Tests create their own
``Params`` with a tiny difficulty so they run instantly.
"""

from dataclasses import dataclass

# Amounts are always whole numbers of the smallest unit, never floats:
# floats round (0.1 + 0.2 != 0.3) and would make hashes differ between nodes.
COIN = 100_000_000  # 1 BAPI = 100,000,000 units (like Bitcoin's satoshis)


@dataclass(frozen=True)
class Params:
    network_id: str = "bapicoin-testnet-1"
    # The genesis block is hardcoded: every node starts from the same block.
    genesis_timestamp: int = 1_770_076_800  # 3 Feb 2026, the day Bapicoin started
    genesis_message: str = "BapiCoin genesis: a minimal educational blockchain"

    # Proof of Work. A block is valid if int(block_hash, 16) < 2**256 // difficulty,
    # so on average a miner has to try ``difficulty`` nonces.
    initial_difficulty: int = 2**20
    min_difficulty: int = 2**16
    target_block_time: int = 30  # seconds
    retarget_interval: int = 10  # recompute difficulty every N blocks
    max_retarget_factor: int = 4  # difficulty changes at most 4x per retarget

    # Money supply: the reward halves every ``halving_interval`` blocks, so the
    # total supply is capped at about 2 * block_reward * halving_interval.
    block_reward: int = 3 * COIN
    halving_interval: int = 100_000

    # Limits that protect nodes from huge or malicious inputs.
    max_txs_per_block: int = 500
    max_mempool_size: int = 5_000
    max_future_drift: int = 2 * 60 * 60  # block timestamps may be at most 2h ahead
    median_time_span: int = 11  # timestamp must exceed the median of the last 11 blocks

    @property
    def max_supply(self) -> int:
        total, reward = 0, self.block_reward
        while reward > 0:
            total += reward * self.halving_interval
            reward //= 2
        return total

    def block_reward_at(self, height: int) -> int:
        halvings = height // self.halving_interval
        return self.block_reward >> halvings if halvings < 64 else 0


DEFAULT_PARAMS = Params()
