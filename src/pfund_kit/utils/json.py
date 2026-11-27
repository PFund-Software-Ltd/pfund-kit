"""Stable JSON: the same value serializes to the same string in every run.

For hashing a value (e.g. a component's setup) and comparing the hash across runs,
so only encodings that don't change between runs or processes are allowed.
"""

from __future__ import annotations

import datetime
import json
from decimal import Decimal
from enum import Enum
from pathlib import Path
from typing import Any

from pydantic import BaseModel

__all__ = ["stable_default", "stable_dumps"]


def stable_default(value: Any) -> Any:
    """Encodes a value json can't, as json.dumps()'s `default` hook.

    Raises:
        TypeError: If the value has no encoding that is the same in every run.
    """
    if isinstance(value, (set, frozenset)):
        # NOTE: set order changes across processes (hash randomization), sort it
        return sorted(value, key=repr)
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, (datetime.date, datetime.time)):
        return value.isoformat()
    if isinstance(value, (Path, Decimal)):
        return str(value)
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json")
    # e.g. sklearn estimators, whose repr lists their params
    if type(value).__repr__ is not object.__repr__:
        return repr(value)
    # object.__repr__ includes the memory address, which changes every run
    raise TypeError(
        f"cannot encode {type(value).__name__} {value!r} stably, "
        + f"define {type(value).__name__}.__repr__ to return a value that is the same in every run"
    )


def stable_dumps(obj: Any) -> str:
    """Serializes `obj` to the same JSON string in every run: sorted keys, no whitespace, see stable_default()."""
    return json.dumps(
        obj, sort_keys=True, separators=(",", ":"), default=stable_default
    )
