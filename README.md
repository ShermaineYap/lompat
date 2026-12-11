# Lompat: Malaysian election careers as one Relate graph file

*Lompat* is Malay for "jump", the everyday word for a politician switching parties.

Lompat turns every Malaysian federal, state and by-election since 1955 (27,212 candidacies, 14,845 people, 133 parties) into a single [Relate](https://relatedb.ai) store, `lompat.rl`. People, agents and the bundled app can then answer questions that a results table can't.

**Live demo:** https://lompat.streamlit.app · **Video:** see the Devpost entry, or [`docs/lompat_demo.mp4`](docs/lompat_demo.mp4)

**The question at its heart:** a candidate stood under party A at one election and party B at the next. Did they actually move, or was their party renamed, merged or dissolved around them?

A ballot table only records the label on each election day. The answer lives in the *connections*: the candidate's career chain joined to the party succession records (renames, mergers, absorptions, splits and splinters). Lompat walks that graph for every one of the 12,739 career steps in the data and writes the verdict back onto the relationship.

| What the label change really was | Career steps | Won the next contest |
|---|---:|---:|
| Stayed with the same party | 10,333 | 58.2% |
| To or from independent | 917 | 14.6% |
| Moved to an **unrelated party** | 909 | 25.6% |
| Followed a **breakaway** (e.g. UMNO → BERSATU, 2017 splinter) | 245 | 31.8% |
| Party **renamed, merged or dissolved** (not a personal move) | 197 | 28.2% |
| Related party via a shared ancestor | 119 | 50.9% |
| Returned to a parent party | 19 | 26.3% |

Win rates leave out the 139 results still marked pending in the source. They are descriptive, not causal: incumbents tend to stay put.

**Of the 2,406 party-label changes, 197 (8%) were the party itself being renamed, merged or dissolved, and 383 (16%) were moves within one party family (breakaways, returns and shared ancestors). 909 (38%) were moves to an unrelated party, and 917 (38%) involved standing as an independent.** Counting label changes overstates party switching; the graph tells the kinds apart.

![Party families view](docs/party-families.png)

---

## Run it (about 2 minutes, no API key, no server)

Requires Python 3.10 or newer on Linux, macOS or Windows.

```bash
git clone https://github.com/ShermaineYap/lompat && cd lompat
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt                       # pins relate-db==1.6.0
streamlit run app.py                                  # opens http://localhost:8501
```

The store `lompat.rl` is committed, so nothing needs building. To rebuild it from the CSVs (about 5 seconds):

```bash
python build.py            # writes lompat.rl from data/meco
python verify.py           # 22 checks: graph answers vs an independent plain-Python implementation
python -m pytest -q        # 7 tests, including a real MCP round trip
```

Docker is not needed. Nothing calls a paid service or an LLM, so there is no `.env` and no key.

## Inspect the store yourself

`lompat.rl` is an ordinary Relate single-file store. Any of these work:

```bash
python query.py                                   # list the named queries
python query.py change_summary
python query.py search_person q="Mahathir"
python query.py career uid=ZAT99
python query.py explain_step from_party=UMNO to_party=BERSATU
python query.py faced_chain a=4XZBA b=ZAT99
```

```python
import relate
db = relate.connect("lompat.rl", read_only=True)
db.execute("MATCH (n) RETURN labels(n)[0] AS label, count(*) AS n").data()
```

With the official Relate CLI installed (`curl -sSfL https://relatedb.ai/install.sh | bash`), `relate serve --database lompat.rl --bolt 7687 --http 7474 --read-only` lets you open it in Neo4j Browser.

Every query the app, the MCP server and the tests use is in **[`queries.cypher`](queries.cypher)**, one named block each.

## What connects to what

```
(:Person {uid, name})-[:RAN]->(:Candidacy {date, votes, result})-[:IN]->(:Contest {date, seat})
(:Contest)-[:PART_OF]->(:Election {code})          GE general · SE state · BY by-election
(:Contest)-[:IN_STATE]->(:State {name})
(:Candidacy)-[:UNDER]->(:Party {code, name})
(:Candidacy)-[:ALIGNED]->(:Coalition {code, name})
(:Candidacy)-[:NEXT {change}]->(:Candidacy)        the same person's next election day, labelled by the graph
(:Party)-[:SUCCEEDED_BY {kind, year, note}]->(:Party)        replace · merge · absorb · split · splinter
(:Coalition)-[:SUCCEEDED_BY {kind, year, note}]->(:Coalition)
```

| Nodes | Count | Relationships | Count |
|---|---:|---|---:|
| Candidacy | 27,212 | RAN, IN, UNDER, ALIGNED | 27,212 each |
| Person | 14,845 | NEXT | 12,739 |
| Contest | 10,202 | PART_OF, IN_STATE | 10,202 each |
| Party | 133 | SUCCEEDED_BY | 58 |
| Election | 33 | | |
| Coalition | 20 | | |
| State | 16 | | |

### How a step is labelled (`derive_changes` in `queries.cypher`)

For each `NEXT` step from party `pa` to party `pb`, quantified path patterns over `SUCCEEDED_BY` decide:

1. **Party renamed, merged or dissolved:** a forward path made only of `replace`, `merge`, `absorb` or `split` records:
   `(pa) (()-[s:SUCCEEDED_BY]->() WHERE s.kind IN [...])+ (pb)`
2. **Followed a breakaway:** any forward path, so it includes a `splinter`: `(pa)-[:SUCCEEDED_BY]->+(pb)`
3. **Returned to a parent party:** a backward path `(pb)-[:SUCCEEDED_BY]->+(pa)`
4. **Related party:** connected in either direction, e.g. two splinters of one parent
5. **Unrelated party:** no path at all

The verdict is written back as `NEXT.change`, so later questions are one-hop lookups, and the app can show the evidence for any step (`explain_step` returns the chain of succession records).

## What you can do with it

| App tab | What it shows | Relate features |
|---|---|---|
| Candidate career | Full-text name search, then every contest in order with the label for each step and the succession records behind it | Full-text (BM25) `SEARCH`, traversal, `SHORTEST` for evidence |
| Party changes | All 2,406 changes classified, win rate after each kind, filterable list, frequent movers | Labels written back by quantified path patterns |
| Who faced whom | Shortest chain of shared contests between any two candidates | `SHORTEST 1` over a repeated sub-pattern of up to 8 contests |
| Party families | The succession graph around any party | Variable-length paths |
| Ask the graph | Any read-only Cypher; writes are refused before they run | `connection.classify()` |

Every view has a **"Cypher behind this view"** panel showing the exact query and its time.

### Measured on a cloud Linux machine (Python 3.13, relate-db 1.6.0)

| Measure | Result |
|---|---|
| Build the store from the CSVs | 4 to 5 seconds |
| Store size | 28.1 MB, one file |
| Open read-only | about 0.36 seconds |
| Change summary | 22 ms |
| Shortest chain between Anwar Ibrahim and Mahathir Mohamad (5 contests) | about 330 ms |
| Graph answers that match an independent plain-Python implementation | 22 of 22 (`python verify.py`) |

`verify.py` re-derives every headline number from the raw CSVs with dictionaries and hand-written breadth-first search, and never touches Relate. In the graph, the same work is the `derive_changes` query and the four-line `faced_chain` query.

## For agents: MCP

`mcp_server.py` serves the store over MCP (stdio) with four tools: `get_schema`, `list_queries`, `run_query` (the named, tested queries) and `read_cypher`. It has two safeguards: the store is opened read-only, and every statement is first classified by Relate's planner, so anything that would write is refused before it runs. The test suite starts the server and checks both.

Claude Desktop or Claude Code configuration:

```json
{ "mcpServers": { "lompat": {
    "command": "/full/path/to/lompat/.venv/bin/python",
    "args": ["/full/path/to/lompat/mcp_server.py"] } } }
```

or `claude mcp add lompat -- /full/path/.venv/bin/python /full/path/mcp_server.py`.

If you have the Relate CLI, `relate serve --database lompat.rl --mcp stdio --read-only` serves the same file with Relate's own MCP tools (`get_schema`, `read_cypher`). I could not test the CLI in my build environment, so the bundled server uses the Python library.

## Why Relate, and why a single file

- **The data is a reference artefact, not a live service.** It changes only when an election happens. One file that anyone can download, commit, attach to an email or open with `pip install relate-db` fits that better than a server. There is nothing to deploy and no account to create.
- **Read-only by construction.** The app, the CLI script and the MCP server all open the file read-only, so readers, including agents, cannot change the record.
- **Why not directory mode?** Directory stores suit a writer with live readers alongside it. Lompat has one writer (`build.py`, run once) and many readers, so the single file is simpler to ship and to inspect. A directory store would also put hundreds of files in the repo.
- **Why not in-memory?** It would mean rebuilding from CSV on every start and would leave judges nothing persistent to inspect.
- **Why a graph at all?** The core question is a variable-length path over succession records joined to each person's career chain, and the second is a shortest path through shared contests. In SQL both need recursive CTEs; in Relate they are one `MATCH` each, next to full-text search, in the same file.

## Limitations

- **Party is recorded as of each election day.** Defections between elections, which made up much of the 2018 to 2022 turmoil, do not appear until the person next stands. Lompat describes how people stood, not every change of allegiance.
- **The succession table is only as complete as the source.** For example, Amanah was formed in 2015 by former PAS leaders who took over another party (PPPM). The corpus links PPPM to Amanah but not PAS to Amanah, so a PAS-to-Amanah step is labelled "unrelated party".
- **Unit of counting.** A person standing for a parliamentary and a state seat on the same day has two candidacies that day, and both link to the next day's candidacies. About 6% of candidacies (1,614 of 27,212) fall on such days.
- **"Related party (shared ancestor)"** also catches moves between two different splinters of one parent, which some would call a real move.
- **139 results are still marked pending** in the source and are left out of win rates.
- **These are living politicians.** Lompat shows records, not judgements. It does not load candidate ethnicity, age or date of birth, although the source has them.
- Relate is new and releases often; this repo pins `relate-db==1.6.0`.

## Data and licences

- **Data:** [Malaysian Election Corpus (MECo)](https://github.com/Thevesh/paper-malaysian-election-corpus) by Thevesh Theva, published in *Scientific Data*. CC0 1.0. A pinned copy of the six CSVs used is in `data/meco` (from commit `f67535b`, 7 Dec 2026), with its licence.
- **Code:** MIT, see `LICENSE`.
- **Relate** by Neo4j is Apache 2.0. Lompat is not affiliated with or endorsed by Neo4j.

## Built for the Relate by Neo4j Hackathon 2026

- **Started:** 9 December 2026, during the contest period. No earlier code was reused.
- **Relate capabilities used:** embedded Python library; single-file store opened read-only; uniqueness constraints; Cypher 25 quantified path patterns with inline predicates; `SHORTEST`; full-text index with `SEARCH`; writing derived properties back to relationships; `connection.classify()` as a write guard.
- **Third-party tools:** Streamlit, Altair, pandas, the MCP Python SDK, pytest.
- **AI tools:** this project was built with substantial help from Claude (Anthropic), which wrote most of the code, queries and documentation under my direction. I reviewed the results and checked them with `verify.py`.
