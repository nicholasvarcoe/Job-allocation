"""Condition language used by rules in config/rules.yaml.

A condition is a mapping of field name to a test. All entries must pass.

    when:
      stream: main                      # equals
      brand: {in: [Breville, Sunbeam]}  # one of
      age_days: {gte: 30}               # gt, gte, lt, lte
      fault: {contains: "do not fix"}   # case-insensitive substring
      fault: {regex: "give to \\w+"}    # case-insensitive regular expression
      model: {blank: true}              # empty or missing
      tags: {has: hard}                 # list membership
      any: [ {...}, {...} ]             # at least one sub-condition passes
      all: [ {...}, {...} ]             # every sub-condition passes
      not: {...}                        # sub-condition fails
"""
from __future__ import annotations

import re
from typing import Any, Mapping

OPERATORS = {"in", "not_in", "gt", "gte", "lt", "lte", "contains", "regex", "blank", "has", "eq", "ne"}


def is_blank(value: Any) -> bool:
    return value is None or value == "" or value == [] or (isinstance(value, str) and not value.strip())


def _num(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _same(a: Any, b: Any) -> bool:
    if isinstance(a, bool) or isinstance(b, bool):
        return bool(a) == bool(b)
    na, nb = _num(a), _num(b)
    if na is not None and nb is not None:
        return na == nb
    return str(a).strip().casefold() == str(b).strip().casefold()


def _test(value: Any, test: Any) -> bool:
    if not isinstance(test, Mapping):
        return (not is_blank(value)) and _same(value, test)
    for op, arg in test.items():
        if op not in OPERATORS:
            raise ValueError(f"Unknown operator '{op}' in condition")
        if op == "blank":
            ok = is_blank(value) == bool(arg)
        elif op == "eq":
            ok = (not is_blank(value)) and _same(value, arg)
        elif op == "ne":
            ok = is_blank(value) or not _same(value, arg)
        elif op == "in":
            ok = (not is_blank(value)) and any(_same(value, a) for a in arg)
        elif op == "not_in":
            ok = is_blank(value) or not any(_same(value, a) for a in arg)
        elif op in ("gt", "gte", "lt", "lte"):
            v, a = _num(value), _num(arg)
            if v is None or a is None:
                ok = False
            else:
                ok = {"gt": v > a, "gte": v >= a, "lt": v < a, "lte": v <= a}[op]
        elif op == "contains":
            ok = (not is_blank(value)) and str(arg).casefold() in str(value).casefold()
        elif op == "regex":
            ok = (not is_blank(value)) and re.search(str(arg), str(value), re.IGNORECASE) is not None
        elif op == "has":
            ok = isinstance(value, (list, set, tuple)) and any(_same(v, arg) for v in value)
        if not ok:
            return False
    return True


def matches(when: Mapping[str, Any] | None, record: Mapping[str, Any]) -> bool:
    """True when the record satisfies the condition. An empty condition always passes."""
    if not when:
        return True
    for key, test in when.items():
        if key == "any":
            if not any(matches(sub, record) for sub in test):
                return False
        elif key == "all":
            if not all(matches(sub, record) for sub in test):
                return False
        elif key == "not":
            if matches(test, record):
                return False
        elif not _test(record.get(key), test):
            return False
    return True
