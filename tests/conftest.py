import pytest

from bapicoin import crypto
from bapicoin.chain import Blockchain
from bapicoin.params import Params

# Low difficulty so tests are fast, but high enough (1 in 4096) that a block
# with an altered header almost never still meets the Proof of Work by luck.
TEST_PARAMS = Params(network_id="bapicoin-test", initial_difficulty=2**12, min_difficulty=2**12)


class Wallet:
    def __init__(self):
        self.private_key = crypto.generate_private_key()
        self.address = crypto.address_from_private_key(self.private_key)


@pytest.fixture
def params():
    return TEST_PARAMS


@pytest.fixture
def chain(params):
    return Blockchain(params)


@pytest.fixture
def alice():
    return Wallet()


@pytest.fixture
def bob():
    return Wallet()
