import asyncio
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from lompat_core import QUERIES, connect, is_read_only, run  # noqa: E402
import verify  # noqa: E402


@pytest.fixture(scope="module")
def db():
    return connect()


@pytest.fixture(scope="module")
def results(db):
    return verify.checks(verify.Source(), db)


def test_every_check_agrees_with_plain_python(results):
    bad = [(n, e, g) for n, e, g in results if e != g]
    assert not bad, bad


def test_every_named_query_parses(db):
    for name, q in QUERIES.items():
        if name != "derive_changes":
            assert is_read_only(db, q["cypher"]), name


def test_writes_are_classified_as_writes(db):
    for stmt in ["CREATE (n:X)", "MATCH (n) DETACH DELETE n", "MATCH (p:Person) SET p.name = 'x'",
                 "MERGE (n:Party {code: 'X'})"]:
        assert not is_read_only(db, stmt), stmt


def test_store_is_opened_read_only(db):
    with pytest.raises(Exception):
        db.execute("CREATE (:Probe)")


def test_search_finds_a_known_name(db):
    rows = run(db, "search_person", q="Anwar Ibrahim")
    assert rows[0]["name"] == "Anwar bin Ibrahim"


def test_breakaway_is_explained_by_a_succession_record(db):
    rows = run(db, "explain_step", from_party="UMNO", to_party="BERSATU")
    assert rows[0]["records"] == ["UMNO -splinter 2017-> BERSATU"]


def test_mcp_server_refuses_writes_and_answers_reads():
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    async def go():
        params = StdioServerParameters(command=sys.executable, args=[str(ROOT / "mcp_server.py")], cwd=str(ROOT))
        async with stdio_client(params) as (r, w), ClientSession(r, w) as s:
            await s.initialize()
            tools = {t.name for t in (await s.list_tools()).tools}
            refused = await s.call_tool("read_cypher", {"statement": "MATCH (p:Person) DETACH DELETE p"})
            found = await s.call_tool("run_query", {"name": "search_person", "params": {"q": "Mahathir"}})
            return tools, refused.content[0].text, json.loads(found.content[0].text)

    tools, refused, found = asyncio.run(go())
    assert {"get_schema", "list_queries", "run_query", "read_cypher"} <= tools
    assert refused.startswith("Refused")
    assert found[0]["name"] == "Mahathir bin Mohamad"
