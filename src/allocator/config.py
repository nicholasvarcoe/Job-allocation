"""Loads and checks the three config files. No rule values are held in code."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from .effort import FixTimes
from .engine import UNITS, ConfigError, Tech, load_techs, validate_rules

FILES = ("settings.yaml", "technicians.yaml", "rules.yaml")


@dataclass
class Config:
    dir: Path
    settings: dict[str, Any]
    technicians_doc: dict[str, Any]
    rules: dict[str, Any]
    fingerprint: str

    def techs(self) -> list[Tech]:
        return load_techs(self.technicians_doc, self.capacity)

    @property
    def capacity(self) -> dict[str, Any]:
        return self.settings.get("capacity") or {}

    @property
    def unit(self) -> str:
        return self.capacity.get("unit", "jobs")

    def effort_model(self) -> FixTimes | None:
        """The fix-time table, when capacity is counted in bench hours."""
        if self.unit != "bench_hours":
            return None
        return FixTimes.from_file(self.dir / self.capacity.get("fix_times", "fix_times.yaml"))

    @property
    def timezone(self) -> str:
        return self.settings.get("business", {}).get("timezone", "Australia/Sydney")


def _merge(base: dict, over: dict) -> dict:
    out = dict(base)
    for k, v in over.items():
        out[k] = _merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def _read(path: Path) -> dict:
    try:
        return yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as exc:
        raise ConfigError(f"{path.name} is not valid YAML: {exc}") from exc


def load(config_dir: str | Path) -> Config:
    d = Path(config_dir)
    missing = [f for f in FILES if not (d / f).exists()]
    if missing:
        raise ConfigError(f"Missing config file(s) in {d}: {', '.join(missing)}")
    digest = hashlib.sha256()
    for f in FILES + ("fix_times.yaml",):
        if (d / f).exists():
            digest.update((d / f).read_bytes())
    settings = _read(d / "settings.yaml")
    local = d / "settings.local.yaml"  # machine-specific values (recipients, mail server). Not in git.
    if local.exists():
        settings = _merge(settings, _read(local))
    cfg = Config(d, settings, _read(d / "technicians.yaml"), _read(d / "rules.yaml"), digest.hexdigest()[:12])
    check(cfg)
    return cfg


def check(cfg: Config) -> list[str]:
    """Raises ConfigError on anything that would stop a run. Returns warnings worth showing."""
    s = cfg.settings
    statuses = (s.get("queue") or {}).get("statuses") or {}
    if not statuses:
        raise ConfigError("settings.yaml: queue.statuses is empty")
    for sid, meta in statuses.items():
        if not {"name", "stream"} <= set(meta or {}):
            raise ConfigError(f"settings.yaml: queue status {sid} needs a name and a stream")
    validate_rules(cfg.rules)
    if cfg.unit not in UNITS:
        raise ConfigError(f"settings.yaml: capacity.unit must be one of {list(UNITS)}, not '{cfg.unit}'")
    cfg.effort_model()
    techs = cfg.techs()
    warnings = []
    streams = {m["stream"] for m in statuses.values()}
    enabled = [t for t in techs if t.enabled]
    if not enabled:
        warnings.append("No technician is enabled in technicians.yaml")
    for stream in sorted(streams):
        if not any(stream in t.streams for t in enabled):
            warnings.append(f"No enabled technician is set up for the '{stream}' stream")
    for t in enabled:
        if t.daily_capacity <= 0:
            warnings.append(f"{t.name} is enabled but has no daily capacity")
        if not t.brands:
            warnings.append(f"{t.name} is enabled but has no brands")
    return warnings
