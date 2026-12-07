import json
from pathlib import Path

from openpyxl import Workbook

from allocator import config as config_mod
from allocator.cli import main

CONFIG = Path(__file__).resolve().parents[1] / "config"

QUEUE_COLS = ["JobCNTR", "CardNumber", "StatusCNTR", "DateCreate", "DateIn", "LastStatusChange", "ChargeToCNTR",
              "Manufacturer", "ModelNumber", "IsUrgent", "IsRepeatRepair", "Hours", "PrimaryAllocatedToCNTR",
              "DatePartsAvailable", "FaultSummary"]


def _workbook(path):
    wb = Workbook()
    ws = wb.active
    ws.append(QUEUE_COLS)
    ws.append(["1", "700001", "10", "2026-12-04 09:00:00", "2026-12-04 09:00:00", "2026-12-04 09:00:00", "11451",
               "DeLonghi", "ECAM", "1", "0", "1", "0", "00:00:00", "no power, call 0412 345 678"])
    ws.append(["2", "700002", "54", "2026-12-06 09:00:00", "2026-12-06 09:00:00", "2026-12-06 09:00:00", "3075",
               None, None, "0", "0", "1", "0", "00:00:00", "***NEW MODEL*** BREVILLE VERTUO"])
    ws.append(["3", "600003", "10", "2019-01-01 09:00:00", "2019-01-01 09:00:00", "2019-01-01 09:00:00", "5",
               "Breville", "BES920", "0", "0", "1", "0", "00:00:00", "old job"])
    wb.save(path)


def test_repo_config_is_valid():
    cfg = config_mod.load(CONFIG)
    assert cfg.techs()


def test_run_end_to_end_writes_log_and_html(tmp_path, capsys):
    data, out, logs = tmp_path / "export.xlsx", tmp_path / "proposal.html", tmp_path / "runs"
    _workbook(data)
    code = main(["--config", str(CONFIG), "run", "--data", str(data), "--date", "2026-12-07",
                 "--out", str(out), "--log-dir", str(logs), "--label", "TEST"])
    assert code == 0
    html = out.read_text(encoding="utf-8")
    assert "700001" in html and "Flagged for review" in html and "0412" not in html
    run = next(p for p in logs.iterdir() if p.is_dir())
    proposal = json.loads((run / "proposal.json").read_text(encoding="utf-8"))
    decisions = {j["job_number"]: j for j in proposal["jobs"]}
    assert decisions[600003]["decision"] == "flagged"
    assert decisions[700001]["decision"] == "allocated" and decisions[700001]["rules"]
    assert decisions[700002]["decision"] == "allocated"       # brand read from the job text
    info = json.loads((run / "run.json").read_text(encoding="utf-8"))
    assert info["database_writes"] == 0 and info["counts"]["jobs"] == 3
    assert (logs / "index.jsonl").exists()


def test_weekend_is_skipped(tmp_path, capsys):
    data = tmp_path / "export.xlsx"
    _workbook(data)
    code = main(["--config", str(CONFIG), "run", "--data", str(data), "--date", "2026-12-05", "--log-dir", str(tmp_path / "runs")])
    assert code == 0 and "not a scheduled day" in capsys.readouterr().out
    assert not (tmp_path / "runs").exists()


def test_eml_option_saves_an_unsent_draft(tmp_path):
    from email import message_from_bytes, policy
    data, eml = tmp_path / "export.xlsx", tmp_path / "draft.eml"
    _workbook(data)
    code = main(["--config", str(CONFIG), "run", "--data", str(data), "--date", "2026-12-07",
                 "--eml", str(eml), "--log-dir", str(tmp_path / "runs")])
    assert code == 0
    msg = message_from_bytes(eml.read_bytes(), policy=policy.default)
    assert msg["X-Unsent"] == "1" and "Job allocation proposal" in msg["Subject"]
    assert "700001" in msg.get_body(preferencelist=("html",)).get_content()


def test_repo_config_runs_in_bench_hours(tmp_path):
    cfg = config_mod.load(CONFIG)
    assert cfg.unit == "bench_hours" and cfg.effort_model().hours({"tags": []})[0] > 0
    data, out = tmp_path / "export.xlsx", tmp_path / "proposal.html"
    _workbook(data)
    assert main(["--config", str(CONFIG), "run", "--data", str(data), "--date", "2026-12-07", "--out", str(out),
                 "--log-dir", str(tmp_path / "runs")]) == 0
    html = out.read_text(encoding="utf-8")
    assert "Bench hours." in html and "Bench hours rostered" in html and "bench h</span>" in html
