"""Expected bench hours for a Queue job, read from config/fix_times.yaml (built by analysis/fix_times.py)."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from .engine import ConfigError


class FixTimes:
    """Lookup order: model, then machine family, then brand, then the class default.

    Class: warranty (job tagged 'warranty'), extended (tagged 'extended_warranty') or other."""

    CLASS_TAGS = (("warranty", "warranty"), ("extended_warranty", "extended"))

    def __init__(self, doc: dict[str, Any]):
        self.default = {str(k): float(v) for k, v in (doc.get("default") or {}).items()}
        if not self.default:
            raise ConfigError("fix_times: the 'default' block is empty")
        fold = lambda block: {str(name).casefold(): {str(c): float(h) for c, h in (by or {}).items()}  # noqa: E731
                              for name, by in (block or {}).items()}
        self.models, self.brands, self.families = fold(doc.get("models")), fold(doc.get("brands")), fold(doc.get("families"))
        self.basis = doc.get("basis") or {}

    @classmethod
    def from_file(cls, path: str | Path) -> "FixTimes":
        p = Path(path)
        if not p.exists():
            raise ConfigError(f"Fix-time table not found: {p}. Build it with analysis/fix_times.py")
        return cls(yaml.safe_load(p.read_text(encoding="utf-8")) or {})

    def hours(self, job: dict) -> tuple[float, str]:
        cls = self.job_class(job)
        for level, table, key in (("model", self.models, job.get("model")), ("family", self.families, job.get("family")),
                                  ("brand", self.brands, job.get("brand"))):
            value = table.get(str(key).casefold(), {}).get(cls) if key else None
            if value:
                return value, level
        return self.default.get(cls) or self.default.get("other") or max(self.default.values()), "average"

    @classmethod
    def job_class(cls, job: dict) -> str:
        tags = job.get("tags") or []
        return next((name for tag, name in cls.CLASS_TAGS if tag in tags), "other")
