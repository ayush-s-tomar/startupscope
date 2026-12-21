import datetime
import json
import os
import tempfile
import threading
from pathlib import Path

HISTORY_FILE = Path("outputs/history.json")
_HISTORY_LOCK = threading.Lock()


def _read_history():
    HISTORY_FILE.parent.mkdir(parents=True, exist_ok=True)
    if not HISTORY_FILE.exists():
        HISTORY_FILE.write_text("[]", encoding="utf-8")
    try:
        with HISTORY_FILE.open(encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError):
        return []
    if not isinstance(data, list):
        return []
    return [entry for entry in data if isinstance(entry, dict) and "timestamp" in entry]


def _write_history(entries):
    HISTORY_FILE.parent.mkdir(parents=True, exist_ok=True)
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=HISTORY_FILE.parent,
            prefix=f".{HISTORY_FILE.name}.",
            suffix=".tmp",
            delete=False,
        ) as f:
            temp_path = Path(f.name)
            json.dump(entries, f, indent=2, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp_path, HISTORY_FILE)
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)


def load_history():
    """Return saved report entries, newest first."""
    with _HISTORY_LOCK:
        data = _read_history()
    return sorted(data, key=lambda entry: entry["timestamp"], reverse=True)


def add_entry(company_name: str, content: str, mode: str = "single", extra_label: str = ""):
    """Save a new report entry and return it."""
    now = datetime.datetime.now(datetime.UTC)
    entry = {
        "id": now.strftime("%Y%m%d_%H%M%S_%f"),
        "company": company_name,
        "mode": mode,
        "label": extra_label or company_name,
        "timestamp": now.isoformat(),
        "display_time": now.strftime("%d %b, %I:%M %p UTC"),
        "content": content,
    }

    with _HISTORY_LOCK:
        history = _read_history()
        history.insert(0, entry)
        _write_history(history[:50])
    return entry


def clear_history():
    """Remove all saved report entries."""
    with _HISTORY_LOCK:
        _write_history([])
