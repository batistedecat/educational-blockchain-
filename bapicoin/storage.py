"""Saving the node's data to disk so a restart does not erase the chain.

Everything is stored as one JSON file in the node's data directory. Writes
go to a temporary file first and are then renamed over the old file, so a
crash in the middle of a write never leaves a half-written chain behind.
On start-up the saved chain is fully re-validated before it is trusted.
"""

import json
import logging
import os
import tempfile
import threading
from pathlib import Path

from .transaction import ValidationError

log = logging.getLogger(__name__)


class Storage:
    def __init__(self, data_dir):
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.path = self.data_dir / "node.json"
        self._write_lock = threading.Lock()

    def save(self, blockchain, peers=()) -> None:
        data = blockchain.export()
        data["peers"] = sorted(peers)
        with self._write_lock:
            fd, tmp = tempfile.mkstemp(dir=self.data_dir, prefix=".node-", suffix=".json")
            try:
                with os.fdopen(fd, "w") as f:
                    json.dump(data, f)
                    f.flush()
                    os.fsync(f.fileno())
                os.replace(tmp, self.path)
            except BaseException:
                if os.path.exists(tmp):
                    os.unlink(tmp)
                raise

    def load(self, blockchain) -> list:
        """Load saved data into ``blockchain``. Returns the saved peer list.

        A missing file means a brand-new node. A corrupt or invalid file is
        moved aside (never silently trusted) and the node starts fresh.
        """
        if not self.path.exists():
            return []
        try:
            with open(self.path) as f:
                data = json.load(f)
            blockchain.load(data)
            log.info("loaded %d blocks from %s", len(blockchain.chain), self.path)
            return list(data.get("peers", []))
        except (OSError, ValueError, KeyError, TypeError, ValidationError) as error:
            broken = self.path.with_suffix(".corrupt.json")
            os.replace(self.path, broken)
            log.error("saved chain is invalid (%s); moved it to %s and starting fresh", error, broken)
            return []
