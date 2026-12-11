"""Build lompat.rl, a single-file Relate store, from the Malaysian Election Corpus CSVs.

    python build.py                      # writes ./lompat.rl from ./data/meco
    python build.py --data DIR --out FILE

Takes about 10 seconds. The CSVs in data/meco are a pinned copy of
github.com/Thevesh/paper-malaysian-election-corpus (CC0), commit f67535b.
Candidate ethnicity, age and date of birth are in the source data but are
deliberately NOT loaded: Lompat does not need them.
"""
from __future__ import annotations

import argparse
import csv
import os
import shutil
import time
from pathlib import Path

import relate

from lompat_core import QUERIES, ROOT

KEYS = [("Person", "uid"), ("Party", "uid"), ("Coalition", "uid"), ("Contest", "id"),
        ("Candidacy", "id"), ("Election", "code"), ("State", "name")]


def read(data: Path, name: str) -> list[dict]:
    with open(data / name, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def career_steps(ballots: list[dict]) -> list[dict]:
    """Link each candidacy to every candidacy of the same person on their next election day.

    Someone standing for a parliament and a state seat on the same day has two candidacies
    that day; both link to both of the next day's candidacies.
    """
    days: dict[str, dict[str, list[str]]] = {}
    for b in ballots:
        days.setdefault(b["candidate_uid"], {}).setdefault(b["date"], []).append(cand_id(b))
    pairs = []
    for by_day in days.values():
        ordered = sorted(by_day)
        for d1, d2 in zip(ordered, ordered[1:]):
            pairs += [{"a": a, "b": b} for a in by_day[d1] for b in by_day[d2]]
    return pairs


def contest_id(b: dict) -> str:
    return f"{b['date']}|{b['election']}|{b['state']}|{b['seat']}"


def cand_id(b: dict) -> str:
    return f"{contest_id(b)}|{b['ballot_order']}"


def build(data: Path, out: Path) -> dict:
    t0 = time.time()
    if out.is_dir():
        shutil.rmtree(out)
    elif out.exists():
        out.unlink()
    db = relate.connect(str(out))

    def batch(cypher: str, rows: list, size: int = 2000) -> None:
        for i in range(0, len(rows), size):
            db.execute(cypher, {"rows": rows[i:i + size]})

    for label, key in KEYS:
        db.execute(f"CREATE CONSTRAINT {label.lower()}_key IF NOT EXISTS "
                   f"FOR (n:{label}) REQUIRE n.{key} IS UNIQUE")

    batch("UNWIND $rows AS r CREATE (:Party {uid: r.party_uid, code: r.party, name: r.party_name_en, "
          "name_bm: r.party_name_bm})", read(data, "lookup_party.csv"))
    batch("UNWIND $rows AS r CREATE (:Coalition {uid: r.coalition_uid, code: r.coalition, "
          "name: r.coalition_name_en})", read(data, "lookup_coalition.csv"))
    batch("UNWIND $rows AS r MATCH (a:Party {uid: r.predecessor_uid}), (b:Party {uid: r.successor_uid}) "
          "CREATE (a)-[:SUCCEEDED_BY {kind: r.type, year: toInteger(r.year), note: r.notes}]->(b)",
          read(data, "lookup_party_succession.csv"))
    batch("UNWIND $rows AS r MATCH (a:Coalition {uid: r.predecessor_uid}), (b:Coalition {uid: r.successor_uid}) "
          "CREATE (a)-[:SUCCEEDED_BY {kind: r.type, year: toInteger(r.year), note: r.notes}]->(b)",
          read(data, "lookup_coalition_succession.csv"))
    batch("UNWIND $rows AS r CREATE (:Person {uid: r.candidate_uid, name: r.name})",
          read(data, "lookup_candidate.csv"))

    ballots = read(data, "consol_ballots.csv")
    contests = {contest_id(b): {"id": contest_id(b), "date": b["date"], "election": b["election"],
                                "state": b["state"], "seat": b["seat"]} for b in ballots}
    batch("UNWIND $rows AS r CREATE (:State {name: r})", sorted({b["state"] for b in ballots}))
    batch("UNWIND $rows AS r CREATE (:Election {code: r})", sorted({b["election"] for b in ballots}))
    batch("UNWIND $rows AS r MATCH (e:Election {code: r.election}), (s:State {name: r.state}) "
          "CREATE (c:Contest {id: r.id, date: date(r.date), seat: r.seat})-[:PART_OF]->(e) "
          "CREATE (c)-[:IN_STATE]->(s)", list(contests.values()))
    cands = [{"id": cand_id(b), "contest": contest_id(b), "person": b["candidate_uid"],
              "party": b["party_uid"], "coalition": b["coalition_uid"], "date": b["date"],
              "votes": int(b["votes"] or 0), "result": b["result"]} for b in ballots]
    batch("UNWIND $rows AS r MATCH (p:Person {uid: r.person}), (c:Contest {id: r.contest}), "
          "(pt:Party {uid: r.party}), (co:Coalition {uid: r.coalition}) "
          "CREATE (p)-[:RAN]->(x:Candidacy {id: r.id, date: date(r.date), votes: r.votes, result: r.result})-[:IN]->(c) "
          "CREATE (x)-[:UNDER]->(pt) CREATE (x)-[:ALIGNED]->(co)", cands)
    batch("UNWIND $rows AS r MATCH (a:Candidacy {id: r.a}), (b:Candidacy {id: r.b}) CREATE (a)-[:NEXT]->(b)",
          career_steps(ballots))

    # the graph labels its own career steps (see "derive_changes" in queries.cypher)
    labelled = db.execute(QUERIES["derive_changes"]["cypher"]).data()[0]["labelled"]
    db.execute("CREATE FULLTEXT INDEX person_name IF NOT EXISTS FOR (n:Person) ON EACH [n.name]")
    db.close()
    return {"seconds": round(time.time() - t0, 1), "steps_labelled": labelled,
            "megabytes": round(out.stat().st_size / 1e6, 1)}


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", type=Path, default=ROOT / "data" / "meco")
    ap.add_argument("--out", type=Path, default=ROOT / "lompat.rl")
    args = ap.parse_args()
    print(build(args.data, args.out))
