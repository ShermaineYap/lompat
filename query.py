"""Run any named query from queries.cypher against lompat.rl and print the rows.

    python query.py                          # list the queries
    python query.py change_summary
    python query.py search_person q="Anwar Ibrahim"
    python query.py career uid=4XZBA
    python query.py moves change="unrelated party" from_year=2018 to_year=2026
"""
import json
import sys
import time

from lompat_core import QUERIES, connect, run


def parse(value: str):
    try:
        return int(value)
    except ValueError:
        return value


def main(argv: list[str]) -> None:
    if not argv:
        for name, q in QUERIES.items():
            print(f"{name:20} {q['about']}")
        return
    name, params = argv[0], dict(a.split("=", 1) for a in argv[1:])
    db = connect()
    t = time.perf_counter()
    rows = run(db, name, **{k: parse(v) for k, v in params.items()})
    print(json.dumps(rows, indent=2, ensure_ascii=False))
    print(f"-- {len(rows)} rows in {(time.perf_counter() - t) * 1000:.0f} ms", file=sys.stderr)


if __name__ == "__main__":
    main(sys.argv[1:])
