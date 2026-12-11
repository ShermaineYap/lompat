"""Lompat MCP server: lets any MCP-capable agent query lompat.rl, read-only.

    python mcp_server.py          # stdio transport

Two independent safeguards keep the store unchanged:
  1. the store is opened with read_only=True;
  2. every statement is first passed to Relate's planner (connection.classify) and anything
     that is not a pure read is refused before it runs.

If you have the official Relate CLI, `relate serve --database lompat.rl --mcp stdio --read-only`
serves the same file with Relate's own MCP tools; this server adds Lompat's named queries.
"""
from __future__ import annotations

import json
import threading

from mcp.server.fastmcp import FastMCP

from lompat_core import QUERIES, connect, is_read_only, run, _plain

SCHEMA = """Lompat graph (Malaysian elections 1955-2026, from the Malaysian Election Corpus, CC0)

(:Person {uid, name})-[:RAN]->(:Candidacy {id, date, votes, result})-[:IN]->(:Contest {id, date, seat})
(:Contest)-[:PART_OF]->(:Election {code})        codes: GE-xx general, SE-xx state, BY-xx by-election
(:Contest)-[:IN_STATE]->(:State {name})
(:Candidacy)-[:UNDER]->(:Party {uid, code, name})
(:Candidacy)-[:ALIGNED]->(:Coalition {uid, code, name})
(:Candidacy)-[:NEXT {change}]->(:Candidacy)      a person's next election day; change is one of:
    'same party', 'to or from independent', 'party renamed, merged or dissolved',
    'followed a breakaway', 'returned to a parent party', 'related party (shared ancestor)', 'unrelated party'
(:Party)-[:SUCCEEDED_BY {kind, year, note}]->(:Party)   kind: replace, merge, absorb, split, splinter
(:Coalition)-[:SUCCEEDED_BY {kind, year, note}]->(:Coalition)
result values: won, won_uncontested, lost, lost_deposit, pending
Full-text index person_name on Person.name: MATCH (p:Person) SEARCH p IN (FULLTEXT INDEX person_name FOR 'name' LIMIT 5) SCORE AS s
Parties are recorded as of each election day only; mid-term defections are not in the data."""

mcp = FastMCP("lompat")
_local = threading.local()


def _db():
    # Relate connections are bound to the thread that opened them
    if not hasattr(_local, "db"):
        _local.db = connect()
    return _local.db


@mcp.tool()
def get_schema() -> str:
    """Describe the Lompat graph: node labels, relationships, properties and value lists."""
    return SCHEMA


@mcp.tool()
def list_queries() -> str:
    """List Lompat's named, tested queries with what each does and its parameters."""
    return json.dumps({n: q["about"] for n, q in QUERIES.items() if n != "derive_changes"}, indent=1)


@mcp.tool()
def run_query(name: str, params: dict | None = None) -> str:
    """Run one of Lompat's named queries (see list_queries), e.g. name='search_person', params={'q': 'Anwar'}."""
    if name not in QUERIES or name == "derive_changes":
        return f"Unknown query '{name}'. Call list_queries."
    rows = run(_db(), name, **(params or {}))
    return json.dumps(rows[:200], ensure_ascii=False)


@mcp.tool()
def read_cypher(statement: str, params: dict | None = None) -> str:
    """Run a read-only Cypher statement against the graph. Statements that write are refused."""
    db = _db()
    if not is_read_only(db, statement):
        return "Refused: this statement would write to the store. Lompat is read-only."
    rows = db.execute(statement, params or {}).data()
    return json.dumps([_plain(r) for r in rows[:200]], ensure_ascii=False)


if __name__ == "__main__":
    mcp.run()
