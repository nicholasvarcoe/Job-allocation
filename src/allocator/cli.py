"""Command line. `allocate run` does one morning's work: extract, allocate, render, send, log."""
from __future__ import annotations

import argparse
import sys
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from . import __version__, config as config_mod, mailer, render, runlog
from .datasource import make_source
from .engine import ConfigError, WEEKDAYS, allocate, match_techs
from .jobs import build_jobs


def _run(args) -> int:
    cfg = config_mod.load(args.config)
    for w in config_mod.check(cfg):
        print(f"WARNING: {w}", file=sys.stderr)
    tz = ZoneInfo(cfg.timezone)
    now = datetime.now(tz)
    run_date = datetime.strptime(args.date, "%Y-%m-%d").date() if args.date else now.date()
    scheduled = (cfg.settings.get("schedule") or {}).get("weekdays", WEEKDAYS[:5])
    if WEEKDAYS[run_date.weekday()] not in scheduled and not args.force:
        print(f"{run_date:%d/%m/%Y} is not a scheduled day. Nothing done. Use --force to run anyway.")
        return 0

    extract = make_source(cfg.settings.get("data_source", {}), cfg.timezone, args.data).load()
    jobs = build_jobs(extract, cfg.settings, run_date)
    techs = cfg.techs()
    run_log_cfg = cfg.settings.get("run_log") or {}
    log_dir = Path(args.log_dir or run_log_cfg.get("dir", "runs"))
    previous_run, carried = None, 0
    if args.previous != "none":
        previous_run, previous = runlog.previous_allocations(
            log_dir, run_date, args.previous, int(run_log_cfg.get("carry_over_max_days", 4)))
        carried = runlog.mark_carried(jobs, previous)
    result = allocate(jobs, techs, cfg.rules, run_date, extract.carry_over, unit=cfg.unit,
                      effort_model=cfg.effort_model(), overrun=float(cfg.capacity.get("overrun", 0)),
                      away_today=match_techs(args.away, techs))

    stamp = run_id = now.strftime("%Y%m%d-%H%M%S")
    n = 2
    while (log_dir / run_id).exists():      # a re-run in the same second, for example with --away
        run_id, n = f"{stamp}-{n}", n + 1
    meta = {"run_id": run_id, "as_at": extract.as_at, "label": args.label, "source": extract.source,
            "fingerprint": cfg.fingerprint, "placeholder_rules": not args.confirmed_rules,
            "last_activity": extract.last_activity}
    context = render.build_context(result, cfg.settings, meta)
    html = render.render_html(context)
    email_cfg = cfg.settings.get("email") or {}
    subject = render.subject(context, email_cfg.get("subject_prefix", "Job allocation proposal"))

    email_outcome = "not requested"
    if args.send:
        try:
            mailer.send(email_cfg, mailer.build_message(email_cfg, subject, html, render.render_text(context)))
            email_outcome = f"sent to {', '.join(email_cfg['to'])}"
        except mailer.MailNotConfigured as exc:
            email_outcome = f"not sent: {exc}"
        except Exception as exc:  # the run log must still be written when the mail server fails
            email_outcome = f"send failed: {exc}"

    run_info = {
        "run_id": run_id, "version": __version__, "run_at": now, "run_date": run_date, "phase": 1,
        "source": extract.source, "data_as_at": extract.as_at, "config_fingerprint": cfg.fingerprint,
        "subject": subject, "email": email_outcome, "label": args.label,
        "counts": {"jobs": len(jobs), "allocated": len(result["assignments"]),
                   "unallocated": len(result["unallocated"]), "flagged": len(result["held"])},
        "away_today": [x["name"] for x in result["technicians"]
                       if x["unavailable_reason"] == "reported away today"],
        "previous_run": previous_run["run_id"] if previous_run else None, "carried_over": carried,
        "database_writes": 0,
    }
    folder = runlog.write(log_dir, run_id, jobs, result, html, run_info)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(html, encoding="utf-8")
    if args.plain_out:
        Path(args.plain_out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.plain_out).write_text(render.render_plain(context), encoding="utf-8")
    if args.eml:
        Path(args.eml).parent.mkdir(parents=True, exist_ok=True)
        draft = mailer.build_draft(email_cfg, subject, html, render.render_text(context))
        Path(args.eml).write_bytes(draft.as_bytes())

    c = run_info["counts"]
    print(f"{subject}\n  jobs {c['jobs']}: allocated {c['allocated']}, unallocated {c['unallocated']}, flagged {c['flagged']}")
    if previous_run:
        print(f"  carried over: {carried} job(s) still in Queue from run {previous_run['run_id']} "
              f"({str(previous_run['run_date'])[:10]})")
    print(f"  email: {email_outcome}\n  log:   {folder}" + (f"\n  html:  {args.out}" if args.out else "")
          + (f"\n  draft: {args.eml}" if args.eml else ""))
    return 1 if email_outcome.startswith("send failed") else 0


def _check(args) -> int:
    cfg = config_mod.load(args.config)
    warnings = config_mod.check(cfg)
    techs = cfg.techs()
    print(f"Config OK ({cfg.fingerprint}). {sum(t.enabled for t in techs)} of {len(techs)} technicians enabled.")
    for w in warnings:
        print(f"WARNING: {w}")
    return 0


def _roster(args) -> int:
    from .roster_draft import build

    cfg_dir = Path(args.config)
    import yaml
    settings = yaml.safe_load((cfg_dir / "settings.yaml").read_text(encoding="utf-8"))
    rd = settings.get("roster_draft") or {}
    text = build(Path(args.workbook), cfg_dir / "reference" / "statuses.csv", rd.get("workshop_brands", []),
                 settings.get("brand_aliases") or {}, int(rd.get("window_days", 120)), int(rd.get("min_jobs", 20)))
    out = Path(args.out)
    if out.exists() and not args.overwrite:
        print(f"{out} exists. Use --overwrite to replace it, or --out to write elsewhere.")
        return 1
    out.write_text(text, encoding="utf-8")
    print(f"Wrote {out}")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="allocate", description="Bravo morning job allocation (proposal only)")
    p.add_argument("--config", default="config", help="config folder (default: config)")
    sub = p.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("run", help="build today's proposal")
    r.add_argument("--data", help="export workbook or folder (overrides data_source.path)")
    r.add_argument("--date", help="run date YYYY-MM-DD (default: today, Sydney time)")
    r.add_argument("--send", action="store_true", help="email the proposal (default: do not send)")
    r.add_argument("--out", help="also save the HTML to this file")
    r.add_argument("--plain-out", help="also save a plain layout (no styling) for mail systems that strip it")
    r.add_argument("--eml", help="also save the email as an unsent draft (.eml) that opens in Outlook")
    r.add_argument("--log-dir", help="run log folder (overrides run_log.dir)")
    r.add_argument("--label", help="banner text, e.g. 'DRY RUN'")
    r.add_argument("--away", default="", help="technicians away today, comma separated: \"Jeff N, Saud A\"")
    r.add_argument("--previous", help="run id to carry jobs over from (default: the latest earlier run "
                                      "within run_log.carry_over_max_days), or 'none' to switch carry-over off")
    r.add_argument("--force", action="store_true", help="run on a non-scheduled day")
    r.add_argument("--confirmed-rules", action="store_true", help="drop the 'rules are first drafts' footer")
    r.set_defaults(func=_run)

    c = sub.add_parser("check", help="validate the config files")
    c.set_defaults(func=_check)

    d = sub.add_parser("roster-draft", help="draft technicians.yaml from job history")
    d.add_argument("--workbook", required=True, help="workbook with the query 5 and query 6 results")
    d.add_argument("--out", default="config/technicians.yaml")
    d.add_argument("--overwrite", action="store_true")
    d.set_defaults(func=_roster)

    args = p.parse_args(argv)
    try:
        return args.func(args)
    except (ConfigError, FileNotFoundError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
