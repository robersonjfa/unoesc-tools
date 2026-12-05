"""Keyword aliases for renamed parameters. Not part of the public API."""
from __future__ import annotations

import warnings
from functools import wraps


def deprecated_params(**aliases: str):
    """Map old keyword names to new ones and warn once per call.

    ``aliases`` is ``old_name=new_name``. Positional arguments are unchanged.
    """

    def deco(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            for old, new in aliases.items():
                if old not in kwargs:
                    continue
                warnings.warn(
                    f"{fn.__name__}(): parameter {old!r} is deprecated; use {new!r}",
                    DeprecationWarning,
                    stacklevel=2,
                )
                kwargs.setdefault(new, kwargs.pop(old))
            return fn(*args, **kwargs)

        return wrapper

    return deco
