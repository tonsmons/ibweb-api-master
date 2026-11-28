"""Argument checks shared by the services."""
from __future__ import annotations

from enum import Enum
from typing import Any

from .errors import ValidationError


def require_id(value: Any, name: str) -> str:
    """A non-empty id as text. Ints (conids) are accepted; blank strings, None and bools are not."""
    if isinstance(value, bool) or not isinstance(value, (str, int)) or not str(value).strip():
        raise ValidationError(f"{name} must be a non-empty string, got {value!r}")
    return str(value).strip()


def require_list(value: Any, name: str) -> list:
    if not isinstance(value, list) or not value:
        raise ValidationError(f"{name} must be a non-empty list, got {value!r}")
    return value


def enum_value(value: Any) -> Any:
    """An Enum member's value, anything else unchanged."""
    return value.value if isinstance(value, Enum) else value


def csv_param(items: Any) -> str | None:
    """Comma-joined query value from strings, Enum members, or Enum members holding lists."""
    if not items:
        return None
    flat: list = []
    for item in items:
        item = enum_value(item)
        flat.extend(item if isinstance(item, (list, tuple)) else [item])
    return ",".join(str(item) for item in flat)
