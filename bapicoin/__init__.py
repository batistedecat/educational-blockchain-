"""BapiCoin: a minimal, readable blockchain in Python, built for learning."""

__version__ = "0.2.0"

_app = None


def __getattr__(name):
    """Create the Flask app on first use, so ``gunicorn bapicoin:app`` works.

    Done lazily so that importing e.g. ``bapicoin.crypto`` from the wallet or
    the Streamlit frontend does not start a node.
    """
    global _app
    if name == "app":
        if _app is None:
            from .node import create_app_from_env

            _app = create_app_from_env()
        return _app
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
