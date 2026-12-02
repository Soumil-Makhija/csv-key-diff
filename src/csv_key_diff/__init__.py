"""Compare CSV exports by stable, explicit row identifiers."""

from .core import Change, InputError, Snapshot, compare, load_snapshot

__all__ = ["Change", "InputError", "Snapshot", "compare", "load_snapshot"]
__version__ = "0.1.0"
