from typing import Optional, Union
from __future__ import annotations
import json
from typing import Any, Iterable, List, Optional, Set, Union

def parse_str_list(
    value: Any,
    name: str,
    *,
    allowed: Optional[Iterable[str]] = None,
    unique: bool = False,
    lower: bool = False,
    max_items: Optional[int] = None,
) -> Optional[List[str]]:
    """
    Normalize a parameter into a list[str].

    Accepts:
      - list[Any]: coerced to list[str] (trimmed; empty items dropped)
      - comma-separated string: "a,b,c"
      - JSON/array-like string: '["a","b"]' or "['a','b']"
      - empty / whitespace-only -> None

    Raises ValueError on invalid formats.

    Options:
      - allowed: restrict to a set of allowed values (after lower-casing if lower=True)
      - unique: deduplicate while preserving order
      - lower: lowercase all items
      - max_items: enforce a maximum number of items
    """
    if value is None:
        return None

    items: List[str] = []

    if isinstance(value, list):
        items = [str(v).strip() for v in value if v is not None and str(v).strip() != ""]

    elif isinstance(value, str):
        s = value.strip()
        if not s:
            return None

        parsed = False
        if s.startswith("[") and s.endswith("]"):
            # Try JSON first; replace single quotes with double quotes for JSON-ish inputs
            try:
                # Only replace if it looks like a JSON-ish list of strings with single quotes
                jsonish = s if '"' in s else s.replace("'", '"')
                arr = json.loads(jsonish)
                if isinstance(arr, list):
                    items = [str(v).strip() for v in arr if v is not None and str(v).strip() != ""]
                    parsed = True
            except json.JSONDecodeError:
                parsed = False

        if not parsed:
            # Fallback: comma-separated
            items = [part.strip() for part in s.split(",") if part.strip() != ""]

    else:
        # Coerce unexpected scalars to single-item list
        s = str(value).strip()
        if not s:
            return None
        items = [s]

    if lower:
        items = [it.lower() for it in items]

    if max_items is not None and len(items) > max_items:
        raise ValueError(f"'{name}' may contain at most {max_items} items (got {len(items)})")

    if allowed is not None:
        allowed_set: Set[str] = set(allowed if not lower else (a.lower() for a in allowed))
        invalid = [it for it in items if it not in allowed_set]
        if invalid:
            raise ValueError(f"'{name}' contains invalid values: {invalid}. Allowed: {sorted(allowed_set)}")

    if unique:
        seen: Set[str] = set()
        deduped: List[str] = []
        for it in items:
            if it not in seen:
                seen.add(it)
                deduped.append(it)
        items = deduped

    return items or None


def parse_int_list(
    value: Any,
    name: str,
    *,
    min_value: Optional[int] = None,
    max_value: Optional[int] = None,
    unique: bool = False,
    max_items: Optional[int] = None,
) -> Optional[List[int]]:
    """
    Normalize a parameter into a list[int].

    Accepts:
      - list[int|str]: coerced to int
      - comma-separated string: "1,2,3"
      - JSON/array-like string: "[1,2]" or "['1','2']"
      - empty / whitespace-only -> None

    Applies optional min/max bounds per element. Raises ValueError on invalid inputs.
    """
    str_items = parse_str_list(value, name, unique=unique, max_items=max_items)
    if str_items is None:
        return None

    out: List[int] = []
    for s in str_items:
        try:
            iv = int(s)
        except (ValueError, TypeError):
            raise ValueError(f"'{name}' must contain only integers; got {s!r}")
        if min_value is not None and iv < min_value:
            raise ValueError(f"'{name}' items must be >= {min_value}; got {iv}")
        if max_value is not None and iv > max_value:
            raise ValueError(f"'{name}' items must be <= {max_value}; got {iv}")
        out.append(iv)

    return out or None

def _is_empty(value: object) -> bool:
    # Treat None, empty string, or whitespace-only string as "not provided"
    return value is None or (isinstance(value, str) and value.strip() == "")

def parse_optional_int(value: Union[str, int, None], name: str, *, min_value: int | None = None, max_value: int | None = None) -> Optional[int]:
    """
    Parse a numeric string (or int) into an int. Returns None if value is None/empty string.
    Raises ValueError if the string is not a valid integer or if it violates the optional range.
    """
    if _is_empty(value):
        return None
    try:
        ivalue = int(value)  # works for both str and int
    except (ValueError, TypeError):
        raise ValueError(f"'{name}' must be a numeric string like '1' or '100', got {value!r}")
    if min_value is not None and ivalue < min_value:
        raise ValueError(f"'{name}' must be >= {min_value}, got {ivalue}")
    if max_value is not None and ivalue > max_value:
        raise ValueError(f"'{name}' must be <= {max_value}, got {ivalue}")
    return ivalue

def parse_optional_bool(value: Union[str, bool, None], name: str) -> Optional[bool]:
    """
    Parse a boolean string (or bool) into a bool. Returns None if value is None/empty string.
    Accepts: true/false, 1/0, yes/no, y/n, on/off (case-insensitive).
    """
    if _is_empty(value):
        return None
    if isinstance(value, bool):
        return value

    s = str(value).strip().lower()
    truthy = {"true", "1", "yes", "y", "on"}
    falsy  = {"false", "0", "no", "n", "off"}
    if s in truthy:
        return True
    if s in falsy:
        return False
    raise ValueError(f"'{name}' must be a boolean string like 'true'/'false' (or '1'/'0'), got {value!r}")