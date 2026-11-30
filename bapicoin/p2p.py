"""Talking to other nodes: peer list, gossip and fetching chains.

Nodes form a network by knowing each other's URLs. When a node accepts a
new transaction or block it *gossips* it: it forwards it to all its peers,
who validate it and forward it again. Nodes ignore things they already
know, so gossip stops by itself.
"""

import ipaddress
import logging
import socket
import threading
from urllib.parse import urlparse

import requests

log = logging.getLogger(__name__)

MAX_FAILURES = 3  # drop a peer after this many failed requests in a row


def normalize_peer(address: str) -> str:
    """Turn "127.0.0.1:5002" or "http://127.0.0.1:5002/" into "http://127.0.0.1:5002"."""
    if not isinstance(address, str) or not address.strip():
        raise ValueError("peer address must be a non-empty string")
    address = address.strip()
    if "://" not in address:
        address = "http://" + address
    parsed = urlparse(address)
    if parsed.scheme not in ("http", "https"):
        raise ValueError(f"unsupported scheme in {address!r}: use http or https")
    if not parsed.hostname:
        raise ValueError(f"no host in {address!r}")
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError(f"peer address {address!r} must not contain credentials or query")
    if parsed.path not in ("", "/"):
        raise ValueError(f"peer address {address!r} must not contain a path")
    try:
        port = parsed.port
    except ValueError:
        raise ValueError(f"invalid port in {address!r}") from None
    host = f"[{parsed.hostname}]" if ":" in parsed.hostname else parsed.hostname
    return f"{parsed.scheme}://{host}" + (f":{port}" if port else "")


def is_private_host(hostname: str) -> bool:
    """True if the host resolves to a loopback, private or link-local address."""
    try:
        infos = socket.getaddrinfo(hostname, None)
    except socket.gaierror:
        return True  # unresolvable: treat as unsafe
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
            return True
    return False


class PeerManager:
    def __init__(self, self_url=None, max_peers=32, allow_private=True, timeout=5.0):
        self.self_url = normalize_peer(self_url) if self_url else None
        self.max_peers = max_peers
        # On a public server, refusing private addresses stops people from
        # using /nodes/register to make the node call internal services (SSRF).
        self.allow_private = allow_private
        self.timeout = timeout
        self.peers: set = set()
        self.seeds: set = set()  # peers given at start-up are never dropped
        self.failures: dict = {}
        self.lock = threading.Lock()

    def add_seed(self, address: str) -> str:
        peer = self.add(address)
        with self.lock:
            self.seeds.add(peer)
        return peer

    def add(self, address: str) -> str:
        peer = normalize_peer(address)
        if peer == self.self_url:
            raise ValueError("a node cannot be its own peer")
        if not self.allow_private and is_private_host(urlparse(peer).hostname):
            raise ValueError(f"{peer} is a private or local address")
        with self.lock:
            if peer not in self.peers and len(self.peers) >= self.max_peers:
                raise ValueError("peer list is full")
            self.peers.add(peer)
        return peer

    def list(self) -> list:
        with self.lock:
            return sorted(self.peers)

    def _record(self, peer: str, ok: bool) -> None:
        with self.lock:
            if ok:
                self.failures.pop(peer, None)
                return
            self.failures[peer] = self.failures.get(peer, 0) + 1
            if self.failures[peer] >= MAX_FAILURES and peer not in self.seeds:
                log.warning("dropping unreachable peer %s", peer)
                self.peers.discard(peer)
                self.failures.pop(peer, None)

    def get_json(self, peer: str, path: str):
        """GET ``peer + path``; returns the parsed JSON or None on any failure."""
        try:
            response = requests.get(peer + path, timeout=self.timeout)
            response.raise_for_status()
            self._record(peer, True)
            return response.json()
        except (requests.RequestException, ValueError) as error:
            log.info("GET %s%s failed: %s", peer, path, error)
            self._record(peer, False)
            return None

    def post_json(self, peer: str, path: str, payload) -> bool:
        try:
            response = requests.post(peer + path, json=payload, timeout=self.timeout)
            self._record(peer, response.status_code < 500)
            return response.ok
        except requests.RequestException as error:
            log.info("POST %s%s failed: %s", peer, path, error)
            self._record(peer, False)
            return False

    def broadcast(self, path: str, payload, exclude=None, wait=False) -> None:
        """Send ``payload`` to every peer in background threads."""
        threads = []
        for peer in self.list():
            if peer == exclude:
                continue
            thread = threading.Thread(target=self.post_json, args=(peer, path, payload), daemon=True)
            thread.start()
            threads.append(thread)
        if wait:
            for thread in threads:
                thread.join()
