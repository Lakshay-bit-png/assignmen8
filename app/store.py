"""Loads the JSON dataset, cleans it once, and holds the live state.

Every quirk of the raw data is handled here, so the tools only ever see clean records:
  - IDs are trimmed and upper-cased ("st003" -> "ST003").
  - Names are whitespace-trimmed; all-lowercase names are title-cased (" aarav khanna").
  - Session times are parsed as timezone-aware and shown in the programme timezone (some are UTC "Z").
  - Exact duplicate sessions are collapsed (S057 appears twice).
  - Progress dates in DD/MM/YYYY are converted to ISO dates.
  - An FAQ that has a newer entry with the same question is dropped (F002 -> F017, F003 -> F018).

Successful actions are appended to actions_log.jsonl and replayed on start-up, so a restart
does not silently undo a reschedule.
"""

import json
import re
import threading
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
LOG_PATH = ROOT / "actions_log.jsonl"


def norm_id(value):
    return value.strip().upper() if isinstance(value, str) else value


def clean_name(name: str) -> str:
    name = " ".join(name.split())
    return name.title() if name == name.lower() else name


def parse_datetime(text: str) -> datetime:
    """ISO 8601 with an explicit offset. A time without an offset is ambiguous, so it is rejected."""
    dt = datetime.fromisoformat(text.strip())
    if dt.tzinfo is None:
        raise ValueError("missing timezone offset")
    return dt


def parse_log_date(text: str) -> date:
    text = text.strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        return date.fromisoformat(text)
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", text)
    if m:  # DD/MM/YYYY: the dataset is Indian and "17/12/2026" proves day-first.
        day, month, year = map(int, m.groups())
        return date(year, month, day)
    raise ValueError(f"unrecognised date {text!r}")


class Store:
    def __init__(self, data_dir: Path = DATA_DIR, log_path: Path = LOG_PATH):
        self.data_dir = Path(data_dir)
        self.log_path = Path(log_path)
        self.lock = threading.RLock()
        self.load()
        self._replay_log()

    # ---------- loading ----------

    def _read(self, name):
        return json.loads((self.data_dir / f"{name}.json").read_text(encoding="utf-8"))

    def load(self):
        meta = self._read("meta")
        self.tz = ZoneInfo(meta["timezone"])
        self.now = parse_datetime(meta["now"]).astimezone(self.tz)
        self.warnings = []

        self.students = {}
        for s in self._read("students"):
            sid = norm_id(s["student_id"])
            self.students[sid] = {
                "student_id": sid,
                "name": clean_name(s["name"]),
                "grade": s.get("grade"),
                "coach_id": norm_id(s.get("coach_id")),
                "parent_ids": {norm_id(p) for p in s.get("parent_ids", [])},
                "status": s.get("status"),
            }
        self.parents = {
            norm_id(p["parent_id"]): {"student_ids": {norm_id(x) for x in p.get("student_ids", [])}}
            for p in self._read("parents")
        }
        self.coaches = {
            norm_id(c["coach_id"]): {"student_ids": {norm_id(x) for x in c.get("student_ids", [])}}
            for c in self._read("coaches")
        }

        self.roadmaps = {}
        for r in self._read("roadmaps"):
            self.roadmaps[norm_id(r["student_id"])] = r

        self.sessions = {}
        for raw in self._read("sessions"):
            s = dict(raw)
            s["session_id"] = norm_id(s["session_id"])
            s["student_id"] = norm_id(s["student_id"])
            start = parse_datetime(s["start"])
            s["start"] = start.astimezone(self.tz)
            existing = self.sessions.get(s["session_id"])
            if existing is not None:
                if existing != s:
                    self.warnings.append(f"conflicting duplicate {s['session_id']}; kept the first")
                continue
            self.sessions[s["session_id"]] = s

        self.progress = []
        for raw in self._read("progress_logs"):
            try:
                d = parse_log_date(raw["date"])
            except ValueError:
                self.warnings.append(f"progress {raw.get('log_id')}: bad date, skipped")
                continue
            self.progress.append({
                "log_id": raw["log_id"],
                "student_id": norm_id(raw["student_id"]),
                "date": d,
                "text": raw["text"],
            })

        latest = {}
        for f in self._read("faqs"):
            key = re.sub(r"[^a-z0-9]+", " ", f["question"].lower()).strip()
            if key not in latest or f["updated_at"] > latest[key]["updated_at"]:
                latest[key] = f
        self.faqs = list(latest.values())

        self.actions = []

    def _replay_log(self):
        if not self.log_path.exists():
            return
        for line in self.log_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            entry = json.loads(line)
            self.actions.append(entry)
            if entry["tool"] == "reschedule_session":
                s = entry["result"]["session"]
                self.sessions[s["session_id"]]["start"] = parse_datetime(s["start"]).astimezone(self.tz)

    # ---------- mutation ----------

    def reset(self):
        with self.lock:
            self.log_path.write_text("", encoding="utf-8")
            self.load()

    def record(self, entry: dict):
        """Append one successful action. Written to disk before it counts."""
        with self.log_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        self.actions.append(entry)

    def next_id(self, tool: str, prefix: str) -> str:
        n = sum(1 for a in self.actions if a["tool"] == tool) + 1
        return f"{prefix}-{n:04d}"
