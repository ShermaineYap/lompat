"""Lompat: Streamlit app over lompat.rl.   streamlit run app.py"""
from __future__ import annotations

import queue
import threading
import time
from concurrent.futures import Future

import altair as alt
import pandas as pd
import streamlit as st

from lompat_core import QUERIES, STORE, _plain, connect, is_read_only, run

st.set_page_config(page_title="Lompat · Malaysian election careers as a graph", page_icon="🔀", layout="wide")

STEP_COLOURS = {
    "first contest": "#9aa5b1",
    "same party": "#9aa5b1",
    "party renamed, merged or dissolved": "#2f7ebd",
    "followed a breakaway": "#c27c0e",
    "returned to a parent party": "#7a5cc2",
    "related party (shared ancestor)": "#2a9d8f",
    "to or from independent": "#6b7a8f",
    "unrelated party": "#d1495b",
}
CHANGES = [k for k in STEP_COLOURS if k not in ("first contest", "same party")]


class Graph:
    """Owns the Relate connection on one thread (connections are thread-affine)."""

    def __init__(self) -> None:
        self.jobs: queue.Queue = queue.Queue()
        self.ready = threading.Event()
        threading.Thread(target=self._loop, daemon=True).start()
        self.ready.wait()

    def _loop(self) -> None:
        t = time.perf_counter()
        db = connect()
        self.open_ms = (time.perf_counter() - t) * 1000
        self.ready.set()
        while True:
            fut, fn = self.jobs.get()
            try:
                fut.set_result(fn(db))
            except Exception as e:  # handed back to the caller
                fut.set_exception(e)

    def call(self, fn):
        fut: Future = Future()
        self.jobs.put((fut, fn))
        return fut.result()


@st.cache_resource
def graph() -> Graph:
    return Graph()


@st.cache_data(show_spinner=False)
def q(name: str, **params):
    t = time.perf_counter()
    rows = graph().call(lambda db: run(db, name, **params))
    return rows, (time.perf_counter() - t) * 1000


def show_query(name: str, ms: float, params: dict | None = None) -> None:
    with st.expander(f"Cypher behind this view · `{name}` · {ms:.0f} ms"):
        st.caption(QUERIES[name]["about"])
        st.code(QUERIES[name]["cypher"], language="cypher")
        if params:
            st.caption("Parameters: " + ", ".join(f"${k} = {v!r}" for k, v in params.items()))


def chip(change: str) -> str:
    c = STEP_COLOURS.get(change, "#9aa5b1")
    return f"<span style='background:{c}1f;color:{c};border:1px solid {c}66;border-radius:999px;padding:1px 9px;font-size:0.8rem;white-space:nowrap'>{change}</span>"


def dot_escape(s: str) -> str:
    return str(s).replace('"', "'")


st.markdown("""
<style>
.block-container {padding-top: 1.6rem; max-width: 1200px;}
h1 {font-size: 2.1rem !important; letter-spacing: -0.02em; margin-bottom: 0 !important;}
.lede {color: #5b6673; font-size: 1.02rem; margin-top: .2rem;}
.stat {border: 1px solid #e3e7ec; border-radius: 10px; padding: 10px 14px; background: #fbfcfd;}
.stat b {font-size: 1.35rem; display: block;}
.stat span {color: #6b7683; font-size: .82rem;}
</style>""", unsafe_allow_html=True)

st.markdown("# Lompat")
st.markdown("<div class='lede'>Every Malaysian election career since 1955 as one Relate graph file. "
            "When a candidate's party label changes, the graph checks the party succession records to tell "
            "a rename or merger apart from a real move.</div>", unsafe_allow_html=True)

counts, _ = q("graph_counts")
c = {r["label"]: r["nodes"] for r in counts}
summary, summary_ms = q("change_summary")
size_mb = STORE.stat().st_size / 1e6
cols = st.columns(5)
for col, (big, small) in zip(cols, [
    (f"{c['Person']:,}", "candidates"), (f"{c['Contest']:,}", "contests, 1955 to 2026"),
    (f"{sum(r['steps'] for r in summary):,}", "party-label changes"),
    (f"{c['Party']}", "parties, linked by succession"), (f"{size_mb:.0f} MB" if size_mb >= 1 else "1 file", "one .rl store, opened read-only")]):
    col.markdown(f"<div class='stat'><b>{big}</b><span>{small}</span></div>", unsafe_allow_html=True)
st.write("")

tab_person, tab_moves, tab_chain, tab_family, tab_cypher = st.tabs(
    ["Candidate career", "Party changes", "Who faced whom", "Party families", "Ask the graph"])

# ------------------------------------------------------------------ career
with tab_person:
    left, right = st.columns([1, 2])
    with left:
        name_q = st.text_input("Search a candidate", value="Mahathir Mohamad", key="person_q")
        hits, hits_ms = q("search_person", q=name_q) if name_q.strip() else ([], 0)
        if not hits:
            st.info("No match. Try another spelling.")
        else:
            labels = [f"{h['name']} · {h['contests']} contest{'s' if h['contests'] != 1 else ''}, {h['first'][:4]} to {h['last'][:4]}" for h in hits]
            pick = st.radio("Matches (full-text search, best first)", range(len(hits)),
                            format_func=lambda i: labels[i], key="person_pick")
            show_query("search_person", hits_ms, {"q": name_q})
    if hits:
        person = hits[pick]
        career, career_ms = q("career", uid=person["uid"])
        with right:
            st.subheader(person["name"])
            moves = [r for r in career if r["step"] not in ("first contest", "same party")]
            st.caption(f"{len(career)} contests · {len({r['party'] for r in career})} party labels · "
                       f"{len(moves)} label changes")
            rows_html = "".join(
                f"<tr><td>{r['date']}</td><td>{r['seat']}<br><span style='color:#7b8794;font-size:.8rem'>{r['state']} · {r['election']}</span></td>"
                f"<td><b>{r['party']}</b><br><span style='color:#7b8794;font-size:.8rem'>{r['coalition']}</span></td>"
                f"<td>{r['result'].replace('_', ' ')}</td><td>{chip(r['step'])}</td></tr>" for r in career)
            st.markdown("<table style='width:100%;font-size:.9rem'><tr><th>Date</th><th>Seat</th><th>Party</th>"
                        f"<th>Result</th><th>Step</th></tr>{rows_html}</table>", unsafe_allow_html=True)
            show_query("career", career_ms, {"uid": person["uid"]})

            prev = None
            for r in career:
                if prev and r["step"] not in ("same party", "first contest") and r["party"] != prev["party"]:
                    ev, ev_ms = q("explain_step", from_party=prev["party"], to_party=r["party"])
                    with st.container(border=True):
                        st.markdown(f"**{prev['party']} → {r['party']}** ({r['date'][:4]}) &nbsp; {chip(r['step'])}",
                                    unsafe_allow_html=True)
                        if ev:
                            st.markdown("Evidence from the succession graph: " +
                                        " · ".join(f"`{x}`" for x in ev[0]["records"]))
                        else:
                            st.markdown("No succession record links these parties, so this is a move between unrelated parties."
                                        if r["step"] == "unrelated party" else "Independent candidacies carry no party lineage.")
                        show_query("explain_step", ev_ms, {"from_party": prev["party"], "to_party": r["party"]})
                prev = r

# ------------------------------------------------------------------ moves
with tab_moves:
    outcomes, out_ms = q("change_outcomes")
    a, b = st.columns([3, 2])
    with a:
        st.subheader("What the label changes really were")
        st.caption("Each career step where a candidate's party label changed, classified by walking the party "
                   "succession graph (renames, mergers, absorptions, splits and splinters).")
        bars = alt.Chart(pd.DataFrame(summary)).mark_bar(cornerRadiusEnd=3).encode(
            x=alt.X("steps:Q", title="career steps"),
            y=alt.Y("change:N", sort="-x", title=None, axis=alt.Axis(labelLimit=320)),
            color=alt.Color("change:N", scale=alt.Scale(domain=list(STEP_COLOURS), range=list(STEP_COLOURS.values())), legend=None),
            tooltip=["change", "steps"])
        st.altair_chart(bars.properties(height=240), use_container_width=True)
        show_query("change_summary", summary_ms)
    with b:
        st.subheader("Won the next contest?")
        st.caption("Share of steps followed by a win. Descriptive only: incumbents tend to stay put. Pending results excluded.")
        st.dataframe(pd.DataFrame(outcomes).rename(columns={"change": "step", "win_rate_pct": "win %"}),
                     hide_index=True, use_container_width=True)
        show_query("change_outcomes", out_ms)

    st.divider()
    f1, f2 = st.columns([2, 3])
    kind = f1.selectbox("Kind of change", CHANGES, index=CHANGES.index("unrelated party"))
    yr = f2.slider("Year of the later contest", 1955, 2026, (2008, 2026))
    rows, rows_ms = q("moves", change=kind, from_year=yr[0], to_year=yr[1])
    st.markdown(f"**{len(rows)}** steps {chip(kind)} between {yr[0]} and {yr[1]}", unsafe_allow_html=True)
    if rows:
        st.dataframe(pd.DataFrame(rows).drop(columns=["uid"]), hide_index=True, use_container_width=True, height=320)
    show_query("moves", rows_ms, {"change": kind, "from_year": yr[0], "to_year": yr[1]})

    st.subheader("Frequent movers")
    mv, mv_ms = q("frequent_movers", min=3)
    st.caption("Candidates who moved to an unrelated party three or more times.")
    st.dataframe(pd.DataFrame([{**r, "parties": " → ".join(r["parties"])} for r in mv]).drop(columns=["uid"]),
                 hide_index=True, use_container_width=True)
    show_query("frequent_movers", mv_ms, {"min": 3})

# ------------------------------------------------------------------ chain
with tab_chain:
    st.subheader("Shortest chain of shared contests")
    st.caption("Two people are linked when they stood in the same contest. The graph finds the shortest chain between any two candidates.")

    def pick_person(label: str, default: str, key: str):
        text = st.text_input(label, value=default, key=key)
        found, _ = q("search_person", q=text) if text.strip() else ([], 0)
        if not found:
            st.warning("No match.")
            return None
        i = st.selectbox("Match", range(len(found)), key=key + "_pick",
                         format_func=lambda j: f"{found[j]['name']} ({found[j]['first'][:4]} to {found[j]['last'][:4]})")
        return found[i]

    l, r = st.columns(2)
    with l:
        pa = pick_person("From", "Anwar Ibrahim", "ca")
    with r:
        pb = pick_person("To", "Mahathir Mohamad", "cb")
    if pa and pb and pa["uid"] != pb["uid"]:
        chain, chain_ms = q("faced_chain", a=pa["uid"], b=pb["uid"])
        if not chain:
            st.info("No chain of eight contests or fewer links these two.")
        else:
            people, contests = chain[0]["people"], chain[0]["contests"]
            st.markdown(f"**{len(contests)} contest{'s' if len(contests) > 1 else ''}** link "
                        f"{people[0]} and {people[-1]}.")
            steps_html = []
            for i, c_ in enumerate(contests):
                date, _, seat = c_.partition(" ")
                steps_html.append(
                    f"<div style='display:flex;align-items:center;gap:12px;margin:6px 0'>"
                    f"<div style='min-width:260px;background:#eef3f8;border:1px solid #9fb3c8;border-radius:8px;padding:6px 12px;font-weight:600'>{people[i]}</div>"
                    f"<div style='color:#5b6673;font-size:.9rem'>stood with</div>"
                    f"<div style='min-width:260px;background:#eef3f8;border:1px solid #9fb3c8;border-radius:8px;padding:6px 12px;font-weight:600'>{people[i+1]}</div>"
                    f"<div style='color:#2f7ebd;font-size:.9rem'>in {seat}, {date}</div></div>")
            st.markdown("".join(steps_html), unsafe_allow_html=True)
        show_query("faced_chain", chain_ms, {"a": pa["uid"], "b": pb["uid"]})

# ------------------------------------------------------------------ family
with tab_family:
    st.subheader("Party families")
    st.caption("The succession records that let Lompat tell a rename from a move.")
    codes, _ = q("party_codes")
    code_list = [r["code"] for r in codes]
    f1, f2 = st.columns([2, 1])
    party = f1.selectbox("Party", code_list, index=code_list.index("UMNO"),
                         format_func=lambda x: f"{x} · {next(r['name'] for r in codes if r['code'] == x)}")
    hops = f2.slider("Steps away", 1, 6, 2)
    fam, fam_ms = q("party_family", party=party, hops=hops)
    if not fam:
        st.info("No succession records for this party.")
    else:
        colour = {"splinter": "#c27c0e", "split": "#7a5cc2", "merge": "#2f7ebd", "absorb": "#2a9d8f", "replace": "#6b7a8f"}
        dot = ["digraph{rankdir=LR; bgcolor=transparent; node[shape=box style=\"rounded,filled\" fillcolor=\"#eef3f8\" color=\"#9fb3c8\" fontname=Helvetica fontsize=11]; edge[fontname=Helvetica fontsize=9]",
               f'"{party}" [fillcolor="#2f7ebd" fontcolor=white color="#2f7ebd"]']
        for e in fam:
            dot.append(f'"{e["from_party"]}" -> "{e["to_party"]}" [label="{e["kind"]} {e["year"]}" color="{colour.get(e["kind"], "#999")}" fontcolor="{colour.get(e["kind"], "#999")}"]')
        dot.append("}")
        st.graphviz_chart("\n".join(dot))
    show_query("party_family", fam_ms, {"party": party, "hops": hops})

# ------------------------------------------------------------------ cypher
with tab_cypher:
    st.subheader("Ask the graph in Cypher")
    st.caption("Read-only. Each statement goes to Relate's planner first (`classify`); anything that would write is refused before it runs. "
               "Agents get the same access through the MCP server in the repo.")
    example = ("MATCH (p:Person)-[:RAN]->(x:Candidacy)-[:UNDER]->(:Party {code: 'BERSATU'})\n"
               "MATCH (p)-[:RAN]->(y:Candidacy)-[:NEXT]->(x), (y)-[:UNDER]->(prev:Party)\n"
               "RETURN prev.code AS came_from, count(DISTINCT p) AS people\nORDER BY people DESC")
    stmt = st.text_area("Cypher", value=example, height=150)
    if st.button("Run", type="primary"):
        try:
            ok = graph().call(lambda db: is_read_only(db, stmt))
            if not ok:
                st.error("Refused: this statement would write. Lompat is read-only.")
            else:
                t = time.perf_counter()
                res = graph().call(lambda db: [_plain(r) for r in db.execute(stmt).data()])
                st.caption(f"{len(res)} rows in {(time.perf_counter() - t) * 1000:.0f} ms")
                st.dataframe(pd.DataFrame(res[:1000]), hide_index=True, use_container_width=True)
        except Exception as e:
            st.error(str(e)[:500])

st.divider()
st.caption("Data: Malaysian Election Corpus (Thevesh Theva), CC0, pinned to commit f67535b. Candidate ethnicity, age and date "
           "of birth are not loaded. Parties are recorded as of each election day, so mid-term defections do not appear. "
           "Built with Relate by Neo4j 1.6.0. Not affiliated with or endorsed by Neo4j.")
