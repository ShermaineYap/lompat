## Inspiration

In Malaysia, *lompat parti* (party jumping) is a national argument. People count party switches all the time. But a results table records only the party label on each election day, and party labels change for reasons that have nothing to do with the candidate: parties get renamed, merge, get absorbed or dissolve. Counting label changes overstates switching. To know whether someone actually moved, you have to follow the **connections**: the candidate's career, joined to the history of the parties themselves.

## What it does

Lompat turns every Malaysian federal, state and by-election since 1955 into **one Relate single-file store**, `lompat.rl` (28 MB): 27,212 candidacies, 14,845 people, 10,202 contests and 133 parties linked by 58 succession records.

For each of the 12,739 career steps (a person's consecutive election days), the graph walks the party succession records and labels the step. The verdict is written back onto the `NEXT` relationship as evidence:

| What the label change really was | Steps | Won the next contest |
|---|---:|---:|
| Stayed with the same party | 10,333 | 58.2% |
| To or from independent | 917 | 14.6% |
| Moved to an **unrelated party** | 909 | 25.6% |
| **Followed a breakaway** (e.g. UMNO → BERSATU, 2017 splinter) | 245 | 31.8% |
| Party **renamed, merged or dissolved** | 197 | 28.2% |
| Related party (shared ancestor) | 119 | 50.9% |
| Returned to a parent party | 19 | 26.3% |

Of the 2,406 label changes, only 909 (38%) were moves to an unrelated party. 197 (8%) were the party changing around the candidate, and 383 (16%) were moves within one party family. Win rates are descriptive, not causal, and leave out 139 pending results.

The app (live at **lompat.streamlit.app**) has five views, each with a **"Cypher behind this view"** panel showing the exact query and its time:

- **Candidate career:** full-text name search, then every contest in order, with each step labelled and the succession records that justify the label (for example, Mahathir Mohamad: UMNO → BERSATU → PEJUANG, two breakaways, evidenced by the 2017 and 2020 splinter records).
- **Party changes:** all 2,406 changes classified, filterable by kind and year, plus the frequent movers.
- **Who faced whom:** the shortest chain of shared contests between any two candidates (Anwar Ibrahim to Mahathir: 5 contests, about a third of a second).
- **Party families:** the succession graph around any party.
- **Ask the graph:** any read-only Cypher. Statements that would write are refused before they run.

**For agents:** an MCP server (`mcp_server.py`) exposes `get_schema`, `list_queries`, `run_query` and `read_cypher`. It is read-only twice over: the store is opened read-only, and every statement is first checked by Relate's planner with `connection.classify()`.

## What connects to what

```
(:Person)-[:RAN]->(:Candidacy)-[:IN]->(:Contest)-[:PART_OF]->(:Election)
(:Contest)-[:IN_STATE]->(:State)
(:Candidacy)-[:UNDER]->(:Party)      (:Candidacy)-[:ALIGNED]->(:Coalition)
(:Candidacy)-[:NEXT {change}]->(:Candidacy)                 a person's next election day
(:Party)-[:SUCCEEDED_BY {kind, year}]->(:Party)             replace, merge, absorb, split, splinter
```

The step label comes from quantified path patterns over `SUCCEEDED_BY`. For example, a rename or merger is a forward path made only of party-event records:
`EXISTS { (pa) (()-[s:SUCCEEDED_BY]->() WHERE s.kind IN ['replace','merge','absorb','split'])+ (pb) }`.

## How we built it

- **Relate 1.6.0** as an embedded Python library: single-file store, uniqueness constraints, Cypher 25 quantified path patterns with inline predicates, `SHORTEST`, a full-text index with `SEARCH`, derived properties written back to relationships, and `classify()` as a write guard.
- **Why a single file:** the data is a reference artefact that changes only when an election happens. One file anyone can download, commit or `pip install relate-db` to open fits better than a server. One writer (`build.py`, about 5 seconds), many read-only readers.
- `queries.cypher` holds every named query; the app, MCP server, CLI script and tests all load from it.
- Streamlit and Altair for the app, the MCP Python SDK for the server, pytest for the tests.

## Measured, not claimed

- **22 of 22** answers from the graph match an independent plain-Python implementation over the raw CSVs (`python verify.py`). It recomputes counts, every label category, win rates, careers, shortest chains and frequent movers with dictionaries and hand-written breadth-first search.
- 7 tests pass, including a real MCP round trip that checks a `DETACH DELETE` is refused.
- Open read-only: about 0.36 s. Change summary: 22 ms. Shortest chain: about 330 ms. (Python 3.13 on a cloud Linux machine.)

## Challenges

- **Same-day candidacies:** some people stand for a parliamentary and a state seat on the same day, which complicates "next contest". The career chain links election days, and the unit of counting is documented.
- **Honest classification:** "unrelated party" is only as good as the succession table. For example, the corpus links PPPM to Amanah but not PAS to Amanah, so a PAS-to-Amanah step reads as unrelated. This is listed under limitations rather than patched by hand.
- Relate connections are bound to the thread that opened them, so the app runs all queries on one dedicated worker thread.

## Accomplishments

- A real national dataset turned into one inspectable file, with every number on screen traceable to a named Cypher query and cross-checked independently.
- Clone to running in about two minutes, with **no API key** and no server.

## What we learned

The interesting answer was never in any single table: it only appears when a career chain meets a party lineage. Writing the graph's verdict back as a relationship property made later questions one-hop lookups and gave every claim an evidence trail.

## What's next

- Add mid-term defection records from parliamentary sources, so allegiance changes between elections appear too.
- Coalition-level moves (a party leaving a coalition) using the coalition succession records already in the store.
- A WebAssembly build so the file opens entirely in the browser.

## Limitations

Party is recorded as of each election day, so mid-term defections appear only at the person's next contest. These are living politicians: Lompat shows records, not judgements, and deliberately does not load candidate ethnicity, age or date of birth.

## Data, tools and AI use

- **Data:** Malaysian Election Corpus (Thevesh Theva, *Scientific Data*), CC0, pinned to commit f67535b.
- **Built:** 9 to 11 December 2026, entirely within the contest period. No earlier code was reused.
- **AI tools:** built with substantial help from Claude (Anthropic), which wrote most of the code, queries and documentation under my direction. I reviewed the results and checked them with `verify.py`. The video narration is an AI-generated voice (Piper TTS).
- **No paid services** and no LLM at runtime, so judges need no keys.
- Not affiliated with or endorsed by Neo4j.
