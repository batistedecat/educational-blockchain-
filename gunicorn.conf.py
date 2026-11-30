# gunicorn settings, picked up automatically by `gunicorn bapicoin:app`.
import os

# Exactly ONE worker process: each worker would otherwise hold its own,
# separate copy of the blockchain and they would drift apart. Threads share
# one copy safely because the Blockchain class uses a lock.
workers = 1
threads = 8
bind = f"0.0.0.0:{os.environ.get('PORT', '5001')}"
timeout = 120  # mining a block inside a request can take a while
