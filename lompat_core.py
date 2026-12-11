"""Shared helpers: open the Lompat store and run the named queries in queries.cypher."""
from __future__ import annotations

import datetime as _dt
import os
import re
from pathlib import Path

import relate

ROOT = Path(__file__).resolve().parent
STORE = Path(os.environ.get("LOMPAT_STORE", ROOT / "lompat.rl"))
QUERY_FILE = ROOT / "queries.cypher"


def load_queries(path: Path = QUERY_FILE) -> dict[str, dict]:
    """Parse queries.cypher into {name: {"about": str, "cypher": str}}."""
    text = path.read_text(encoding="utf-8")
    out: dict[str, dict] = {}
    for block in re.split(r"(?m)^// name: ", text)[1:]:
        name, _, rest = block.partition("\n")
        about = ""
        lines = []
        for line in rest.splitlines():
            if line.startswith("// about: "):
                about = line[len("// about: "):].strip()
            elif line.startswith("// ----"):
                break
            elif not line.startswith("//"):
                lines.append(line)
        cypher = "\n".join(lines).strip().rstrip(";").strip()
        out[name.strip()] = {"about": about, "cypher": cypher}
    return out


QUERIES = load_queries()


def connect(path: Path | str = STORE, read_only: bool = True):
    return relate.connect(str(path), read_only=read_only)


def _plain(value):
    if isinstance(value, (_dt.date, _dt.datetime)):
        return value.isoformat()
    if isinstance(value, list):
        return [_plain(v) for v in value]
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    return value


def run(db, name: str, **params) -> list[dict]:
    """Run a named query and return plain Python rows (dates as ISO strings)."""
    rows = db.execute(QUERIES[name]["cypher"], params).data()
    return [_plain(r) for r in rows]


def is_read_only(db, statement: str) -> bool:
    """Ask Relate's planner whether a statement only reads, without running it."""
    return db.classify(statement).query_type == "r"
