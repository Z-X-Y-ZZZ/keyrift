"""Compare SQLite tables by logical row identity."""

from .core import DiffError, compare

__all__ = ["DiffError", "compare"]
__version__ = "0.1.0"
