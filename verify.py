"""Check the graph's answers against an independent plain-Python implementation over the raw CSVs.

    python verify.py          # prints each check and a pass count; exit code 1 on any mismatch

The plain-Python side never touches Relate: it re-derives every number from data/meco with
dictionaries and breadth-first search, so a bug in a Cypher query shows up as a mismatch.
"""
from __future__ import annotations

import csv
import sys
from collections import Counter, defaultdict, deque
from pathlib import Path

from build import career_steps, cand_id, contest_id
from lompat_core import ROOT, connect, run

DATA = ROOT / "data" / "meco"
PARTY_EVENTS = {"replace", "merge", "absorb", "split"}


def read(name: str) -> list[dict]:
    with open(DATA / name, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


class Source:
    """Everything the checks need, computed from the CSVs alone."""

    def __init__(self) -> None:
        self.ballots = read("consol_ballots.csv")
        self.parties = {p["party_uid"]: p["party"] for p in read("lookup_party.csv")}
        self.code_to_uid = {v: k for k, v in self.parties.items()}
        self.succ = read("lookup_party_succession.csv")
        self.by_id = {cand_id(b): b for b in self.ballots}
        self.steps = [(self.by_id[s["a"]], self.by_id[s["b"]]) for s in career_steps(self.ballots)]

    def reach(self, a: str, b: str, kinds=None, direction: str = "forward") -> bool:
        adj = defaultdict(set)
        for s in self.succ:
            if kinds and s["type"] not in kinds:
                continue
            if direction in ("forward", "any"):
                adj[s["predecessor_uid"]].add(s["successor_uid"])
            if direction in ("backward", "any"):
                adj[s["successor_uid"]].add(s["predecessor_uid"])
        seen, todo = set(), deque([a])
        while todo:
            x = todo.popleft()
            for y in adj[x]:
                if y == b:
                    return True
                if y not in seen:
                    seen.add(y)
                    todo.append(y)
        return False

    def change(self, a: dict, b: dict) -> str:
        pa, pb = a["party_uid"], b["party_uid"]
        if pa == pb:
            return "same party"
        if "BEBAS" in (self.parties[pa], self.parties[pb]):
            return "to or from independent"
        if self.reach(pa, pb, PARTY_EVENTS):
            return "party renamed, merged or dissolved"
        if self.reach(pa, pb):
            return "followed a breakaway"
        if self.reach(pb, pa):
            return "returned to a parent party"
        if self.reach(pa, pb, direction="any"):
            return "related party (shared ancestor)"
        return "unrelated party"

    def faced_distance(self, a: str, b: str, limit: int = 8) -> int | None:
        people_in = defaultdict(set)
        for x in self.ballots:
            people_in[contest_id(x)].add(x["candidate_uid"])
        contests_of = defaultdict(set)
        for c, ps in people_in.items():
            for p in ps:
                contests_of[p].add(c)
        dist, todo = {a: 0}, deque([a])
        while todo:
            p = todo.popleft()
            if dist[p] >= limit:
                continue
            for c in contests_of[p]:
                for q in people_in[c]:
                    if q not in dist:
                        dist[q] = dist[p] + 1
                        todo.append(q)
        return dist.get(b)


def checks(src: Source, db) -> list[tuple[str, object, object]]:
    out = []
    counts = {r["label"]: r["nodes"] for r in run(db, "graph_counts")}
    out.append(("candidacies", len(src.ballots), counts["Candidacy"]))
    out.append(("contests", len({contest_id(b) for b in src.ballots}), counts["Contest"]))
    out.append(("people", len(read("lookup_candidate.csv")), counts["Person"]))
    out.append(("parties", len(src.parties), counts["Party"]))
    out.append(("elections", len({b["election"] for b in src.ballots}), counts["Election"]))
    out.append(("career steps", len(src.steps), sum(r["steps"] for r in run(db, "change_outcomes"))
                + sum(1 for a, b in src.steps if b["result"] == "pending")))

    labels = Counter(src.change(a, b) for a, b in src.steps)
    graph = {r["change"]: r["steps"] for r in run(db, "change_summary")}
    for kind in sorted(k for k in labels if k != "same party"):
        out.append((f"steps labelled '{kind}'", labels[kind], graph.get(kind, 0)))

    outcomes = {r["change"]: r for r in run(db, "change_outcomes")}
    for kind in ("same party", "unrelated party", "followed a breakaway"):
        done = [(a, b) for a, b in src.steps if src.change(a, b) == kind and b["result"] != "pending"]
        won = sum(1 for _, b in done if b["result"].startswith("won"))
        out.append((f"won next contest after '{kind}'", won, outcomes[kind]["won_next"]))

    for name, uid in (("Anwar bin Ibrahim", "4XZBA"), ("Mahathir bin Mohamad", "ZAT99")):
        mine = [b for b in src.ballots if b["candidate_uid"] == uid]
        career = run(db, "career", uid=uid)
        out.append((f"{name}: contests", len(mine), len(career)))
        out.append((f"{name}: parties in order",
                    [b["party"] for b in sorted(mine, key=lambda b: (b["date"], b["seat"]))],
                    [r["party"] for r in career]))

    for a, b in (("4XZBA", "ZAT99"), ("JE64X", "F0G2M")):
        rows = run(db, "faced_chain", a=a, b=b)
        graph_len = len(rows[0]["contests"]) if rows else None
        out.append((f"shortest faced-each-other chain {a}->{b}", src.faced_distance(a, b), graph_len))

    movers = {r["uid"] for r in run(db, "frequent_movers", min=3)}
    per_person = Counter(a["candidate_uid"] for a, b in src.steps if src.change(a, b) == "unrelated party")
    out.append(("people with 3+ moves to an unrelated party", sorted(p for p, n in per_person.items() if n >= 3),
                sorted(movers)))
    return out


def main() -> int:
    src, db = Source(), connect()
    results = checks(src, db)
    failed = 0
    for name, expected, got in results:
        ok = expected == got
        failed += not ok
        shown = expected if not isinstance(expected, list) or len(expected) < 6 else f"{len(expected)} items"
        print(f"{'PASS' if ok else 'FAIL'}  {name}: {shown}" + ("" if ok else f"  (graph said {got})"))
    print(f"\n{len(results) - failed}/{len(results)} checks agree with the plain-Python implementation")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
