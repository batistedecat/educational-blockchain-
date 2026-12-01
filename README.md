

https://github.com/user-attachments/assets/91f1df07-8a1c-485b-aff2-e52ab262e401


# BapiCoin: A Minimal Educational Blockchain in Python

BapiCoin is a deliberately small blockchain written in Python with Flask.
I built it to learn how blockchains really work, so the code stays short and
readable. It is a **test network: BapiCoins have no monetary value**.

It is small, but it is a real blockchain: blocks are protected by Proof of Work,
coins can only be spent with the owner's private key, nodes find each other and
agree on one chain, and the chain survives restarts.

---

## Why?
A few years ago, blockchain and cryptocurrencies came up a lot. You heard about it everywhere, even during late evenings in the pub with friends. It was always described as something disruptive and important. That hype has mostly passed now.
I still wanted to know what people were actually talking about back then. What is a blockchain really?
How does it work?

Is it money? No it isn't! It does not meet the macro-economic definition of money!

Instead of pretending to know what it is, I decided to build a simple blockchain myself that focuses on the core ideas.

---

## What This Project Demonstrates

- A fixed **genesis block** shared by every node
- **SHA-256** hashing and **Proof of Work** on the block header, with automatic **difficulty adjustment**
- **Wallets**: Ed25519 private/public keys and addresses
- **Digital signatures**: only the owner of an address can spend from it
- **Transaction validation**: balances, fees and nonces (replay protection)
- **Mining rewards** that halve over time, with a capped supply
- A **mempool** of pending transactions
- **Peer-to-peer gossip** of transactions and blocks, and peer discovery
- **Consensus**: the valid chain with the most cumulative work wins
- **Persistence** to disk
- **Names**: claim a name like `ella` with a signed record, then anyone can pay `ella`
- A test suite with 84 tests

---

## Web Interface

👉 **https://bapicoin-blockchain.onrender.com**

The node serves its own website: open the node's address in a browser and you
get the web interface; programs asking for JSON (other nodes, the command-line
wallet, curl) still get the API. It is plain HTML, CSS and JavaScript in
`bapicoin/web/`, with no build step.

The site is written for people with no technical background. Underlined words
show a plain explanation when you point at them, and a "next step" line always
says what to do next. A first visit opens on one short page that asks for a
name and makes a personal wallet (a new key pair and address) with one button.
After that the site has these sections, and a "View blockchain" button in the
header on every page:

* **Mine**: your wallet (name, balance, address, private key) on the side, and
  mining of 1 to 10 blocks with one click. You watch every guess and its
  fingerprint against the target as it happens; when one wins, the page shows
  the steps in order: solution found, block mined, sent to the network.
  Mining runs in your browser on several threads.
* **Blockchain** (the explorer): the chain drawn as linked blocks (hover a fingerprint to see
  the link to the next block), what every field means, and checks the page
  recalculates itself (fingerprint, mining puzzle, payments, link).
* **Send**: pay another address, follow the payment from signed to waiting to
  final, and see every field of the signed payment explained.
* **Wallet**: how the private key, public key and address relate, your
  history, and a `wallet.json` backup that also works with the command-line wallet.
* **Learn**: the basics, fingerprints (hashes), the mining puzzle, changing the
  past (break a practice chain and try to repair it), signatures and
  consensus, plus a word list.

The wallet is created in the browser when you press "Make personal wallet" and kept there (`localStorage`): the
private key never leaves your device, and payments are signed in the page.

**Names.** The name typed on the welcome page is registered to the new wallet. After that, people
can pay "ella" instead of a 44-character address, and payments read as
"bob pays ella 2 BAPI" in the explorer and the history. How it works
(`bapicoin/names.py`):

* A name is claimed with a small record signed by the wallet's private key, so
  nobody can claim a name for an address they don't own.
* Each name belongs to one address and each address has one name, for good:
  the first claim a node sees wins and can never be replaced.
* Nodes copy each other's name records, so a name claimed on one node reaches
  the others.
* Names are a directory next to the chain, not part of the blocks: a payment
  still goes to the address, and the name is only a shortcut to it. Two nodes
  that were cut off from each other could accept the same name for different
  people; on a real network this is solved by writing names into blocks.

To try it locally, run a node (`python -m bapicoin node --port 5001`) and open
http://localhost:5001. Add `?node=https://other-node` to the page address to
use the page with another node.

The older Streamlit app (`streamlit_interface.py`) still works but is no
longer needed.

---

## Quick Start

Requires Python 3.10 or newer.

```bash
git clone https://github.com/batistedecat/Bapicoin-blockchain-.git
cd Bapicoin-blockchain-
python3 -m venv env_bapicoin && source env_bapicoin/bin/activate
pip install -r requirements.txt        # or requirements-node.txt for just the node
```

Start a node:

```bash
python -m bapicoin node --port 5001
```

In a second terminal, create a wallet, mine and check your balance:

```bash
python -m bapicoin wallet new          # saves your private key in wallet.json
python -m bapicoin wallet name ella    # optional: others can now pay "ella"
python -m bapicoin mine --blocks 3     # your computer does the Proof of Work
python -m bapicoin wallet balance
```

Send coins to someone:

```bash
python -m bapicoin wallet send --to bob --amount 1.5    # a name or an address
python -m bapicoin mine                # confirm it in the next block
```

`wallet.json` is your money: keep it secret and keep a backup. It never leaves
your computer; the wallet signs transactions locally and only sends the signed
transaction to the node.

Run the tests with `pip install pytest && python -m pytest`.

---

## Run a Small Network on Your Computer

Open three terminals:

```bash
python -m bapicoin node --port 5001
python -m bapicoin node --port 5002 --peer http://127.0.0.1:5001
python -m bapicoin node --port 5003 --peer http://127.0.0.1:5001
```

Nodes 2 and 3 introduce themselves to node 1 and learn about each other. Now
mine on one node and send a transaction through another:

```bash
python -m bapicoin mine --node http://127.0.0.1:5002 --blocks 2
python -m bapicoin wallet send --node http://127.0.0.1:5003 --to <address> --amount 1
curl http://127.0.0.1:5001/     # every node reports the same height and tip
```

Each node stores its chain in `data/node-<port>/node.json`. Stop a node, mine
a few blocks elsewhere, start it again: it catches up by itself.

To connect nodes on different computers, start them with
`--host 0.0.0.0 --public-url http://<your-ip>:5001`.

---

## About the Blockchain Data Structure

Each block is a JSON object. Amounts are whole numbers of the smallest unit:
**1 BAPI = 100,000,000 units** (like Bitcoin's satoshis), because floating
point numbers round differently and would break hashes.

```json
{
  "index": 2,
  "timestamp": 1796055000,
  "previous_hash": "00000e6ae00dde32...",
  "merkle_root": "7b1c...",
  "difficulty": 1048576,
  "nonce": 745579,
  "network": "bapicoin-testnet-1",
  "hash": "00000bd324c278b9...",
  "transactions": [
    {"sender": "COINBASE", "recipient": "bapi63d3...", "amount": 300010000,
     "fee": 0, "nonce": 2, "network": "bapicoin-testnet-1",
     "sender_public_key": "", "signature": ""},
    {"sender": "bapi63d3...", "recipient": "bapiad30...", "amount": 250000000,
     "fee": 10000, "nonce": 0, "network": "bapicoin-testnet-1",
     "sender_public_key": "9f2c...", "signature": "51ab..."}
  ]
}
```

### Block fields

* **index**: position in the chain (the genesis block is 0)
* **timestamp**: when the block was mined (Unix seconds)
* **previous_hash**: hash of the previous block; this links the chain
* **merkle_root**: one hash that summarises all transactions in the block
* **difficulty**: how hard the Proof of Work was
* **nonce**: the number the miner searched for
* **hash**: SHA-256 of the header (every field above), which must be below the target

### Transaction fields

* **sender / recipient**: addresses (`bapi` + 40 hex characters)
* **amount / fee**: in units; the fee goes to the miner
* **nonce**: how many transactions the sender sent before (stops replays)
* **sender_public_key / signature**: prove the owner of the address signed it
* The first transaction of every block is the **coinbase**: the miner's reward
  (block reward + all fees). It is the only way new coins are created.

---

## How It Works

### Proof of Work
The miner changes the `nonce` until

```
SHA256(block header) < 2**256 / difficulty
```

Because the header contains `previous_hash` and the `merkle_root` of all
transactions, changing anything in an old block changes its hash, breaks its
Proof of Work and breaks the link to every later block. An attacker would have
to redo the work for all of those blocks faster than the rest of the network.

Every 10 blocks the difficulty is adjusted so that a block is found about every
30 seconds. All network rules live in [`bapicoin/params.py`](bapicoin/params.py).

### Validation
A node checks every block it receives: correct index and previous hash, sane
timestamp, correct difficulty, valid Proof of Work, correct merkle root, exactly
one coinbase paying the right reward, and for every transaction a valid
signature, the right nonce and enough balance. Invalid blocks and transactions
are rejected with an error message explaining why.

### Consensus
When nodes disagree, each one follows the **valid chain with the most
cumulative work** (the sum of all difficulties), not simply the longest chain.
Transactions from abandoned blocks go back into the mempool.

### Rewards and supply
The block reward is 3 BAPI and halves every 100,000 blocks, so there will never
be more than about 600,000 BAPI.

---

## Code Layout

| File | What it does |
|---|---|
| `bapicoin/params.py` | Network rules: genesis, difficulty, rewards, limits |
| `bapicoin/crypto.py` | Hashing, keys, addresses, signatures |
| `bapicoin/transaction.py` | Creating, signing and checking transactions |
| `bapicoin/block.py` | Block header, merkle root, Proof of Work, genesis |
| `bapicoin/chain.py` | Validation, balances, mempool, consensus |
| `bapicoin/storage.py` | Saving the chain and the names to disk |
| `bapicoin/names.py` | Names for addresses (signed claims) |
| `bapicoin/p2p.py` | Peers, gossip |
| `bapicoin/node.py` | HTTP API (Flask), also serves the website |
| `bapicoin/web/` | Website: HTML, CSS and JavaScript (mining, signing and checks run in the browser) |
| `bapicoin/cli.py` | `python -m bapicoin node / wallet / mine` |
| `streamlit_interface.py` | Older Streamlit frontend |
| `tests/` | pytest suite |

---

## HTTP API

| Method | Path | Description |
|---|---|---|
| GET | `/` | Node info: network, height, tip, difficulty, peers (browsers get the website) |
| GET | `/chain` | The full chain |
| GET | `/blocks?start=N&limit=M` | A range of blocks |
| GET | `/blocks/<index>` | One block |
| POST | `/blocks` | Submit a mined block `{"block": {...}}` |
| POST | `/transactions/new` | Submit a **signed** transaction |
| GET | `/transactions/<id>` | Look up a transaction (pending or confirmed) |
| GET | `/mempool` | Pending transactions |
| GET | `/balance/<address>` | Balance and next nonce of an address |
| GET | `/mining/template?address=bapi...` | Block to mine (used by `bapicoin mine`) |
| POST | `/mine` | Let the node mine one block: `{"miner_address": "bapi..."}` |
| GET | `/names` | Every name and its address |
| GET | `/names/<name>` | The address behind a name |
| GET | `/names/address/<address>` | The name of an address |
| POST | `/names` | Claim a name: `{"record": {...}}` signed by the wallet (see `names.py`) |
| GET | `/nodes` | Known peers |
| POST | `/nodes/register` | Add peers: `{"nodes": ["http://host:port"]}` |
| GET | `/nodes/resolve` | Sync with peers now |

Example with curl:

```bash
curl http://localhost:5001/balance/bapi63d39f3ec946db546dd22ea5645a5ca502718fcb
curl -X POST -H "Content-Type: application/json" \
     -d '{"miner_address": "bapi63d39f3ec946db546dd22ea5645a5ca502718fcb"}' \
     http://localhost:5001/mine
```

---

## Deploying a Public Node (e.g. Render)

* Build command: `pip install -r requirements-node.txt`
* Start command: `gunicorn bapicoin:app` (settings come from `gunicorn.conf.py`;
  keep **one worker**, otherwise each worker has its own separate chain)
* Environment variables:
  * `BAPICOIN_PUBLIC_URL`: the node's public URL, e.g. `https://bapicoin-blockchain.onrender.com`
  * `BAPICOIN_PEERS`: comma-separated peer URLs (optional)
  * `BAPICOIN_DATA_DIR`: where to store the chain (use a persistent disk if you have one)
  * `BAPICOIN_MINE_TOKEN`: if set, `POST /mine` needs the header `X-Mine-Token`
  * `BAPICOIN_REQUESTS_PER_MINUTE`: POST requests allowed per client per minute
    (default 60). Each visitor of the website counts separately.
* Public nodes refuse private/local peer addresses by default
  (`BAPICOIN_ALLOW_PRIVATE_PEERS=1` turns that off).

Nothing else is needed for the website: it is served by the same node.

---

## Known Limitations

BapiCoin is for learning. It is much safer than a toy, but it is **not** a
production cryptocurrency and must never hold anything of value:

* Pure Python mining is millions of times slower than real miners, so a single
  fast computer can out-mine everyone (a "51% attack" is easy on a small network).
* The networking is plain HTTP without authentication or encryption between nodes,
  and nodes are only lightly protected against denial-of-service.
* The whole chain is stored in one JSON file, which will get slow as it grows.
* The code has not been audited by security professionals.

---

## Possible Extensions

* Headers-first sync and a proper database (SQLite) for long chains
* A UTXO model like Bitcoin instead of accounts
* Encrypted wallet files with a password
* WebSocket or asyncio networking instead of HTTP polling
* A block explorer with transaction search
* Light clients that verify transactions with merkle proofs

Each extension corresponds to a real-world blockchain concept.

If you can explain BapiCoin without looking at the code, you understand the fundamentals.
