// Lompat: every query the app, the MCP server and the tests use.
// Each block starts with "// name:" and a one-line "// about:". Parameters start with $.
// Run any of them yourself:  python query.py <name> key=value ...


// ---------------------------------------------------------------- build step
// name: derive_changes
// about: Build step. Label every career step (NEXT) by walking the party succession graph, and write the verdict back onto the relationship.
MATCH (a:Candidacy)-[n:NEXT]->(b:Candidacy),
      (a)-[:UNDER]->(pa:Party), (b)-[:UNDER]->(pb:Party)
WITH n, pa, pb,
     EXISTS { (pa) (()-[s:SUCCEEDED_BY]->() WHERE s.kind IN ['replace','merge','absorb','split'])+ (pb) } AS party_event,
     EXISTS { (pa)-[:SUCCEEDED_BY]->+(pb) } AS forward,
     EXISTS { (pb)-[:SUCCEEDED_BY]->+(pa) } AS backward,
     EXISTS { (pa)-[:SUCCEEDED_BY]-+(pb) } AS related
SET n.change = CASE
      WHEN pa = pb THEN 'same party'
      WHEN pa.code = 'BEBAS' OR pb.code = 'BEBAS' THEN 'to or from independent'
      WHEN party_event THEN 'party renamed, merged or dissolved'
      WHEN forward THEN 'followed a breakaway'
      WHEN backward THEN 'returned to a parent party'
      WHEN related THEN 'related party (shared ancestor)'
      ELSE 'unrelated party'
    END
RETURN count(n) AS labelled;


// ---------------------------------------------------------------- overview
// name: graph_counts
// about: How many nodes of each kind the store holds.
MATCH (n) RETURN labels(n)[0] AS label, count(*) AS nodes ORDER BY nodes DESC;

// name: change_summary
// about: Every career step where the party label changed, grouped by what the succession graph says happened.
MATCH (:Candidacy)-[n:NEXT]->(:Candidacy)
WHERE n.change <> 'same party'
RETURN n.change AS change, count(*) AS steps
ORDER BY steps DESC;

// name: change_outcomes
// about: For each kind of step (including staying put), how often the candidate won the next contest. Pending results are left out.
MATCH (:Candidacy)-[n:NEXT]->(b:Candidacy)
WHERE b.result <> 'pending'
WITH n.change AS change, count(*) AS steps,
     sum(CASE WHEN b.result STARTS WITH 'won' THEN 1 ELSE 0 END) AS won_next
RETURN change, steps, won_next, round(100.0 * won_next / steps, 1) AS win_rate_pct
ORDER BY steps DESC;


// ---------------------------------------------------------------- people
// name: search_person
// about: Full-text search on candidate names (BM25), returning the best matches with their number of contests.
MATCH (p:Person)
SEARCH p IN (FULLTEXT INDEX person_name FOR $q LIMIT 12) SCORE AS score
OPTIONAL MATCH (p)-[:RAN]->(x:Candidacy)
WITH p, score, count(x) AS contests, min(x.date) AS first, max(x.date) AS last
WHERE contests > 0
RETURN p.uid AS uid, p.name AS name, contests, toString(first) AS first, toString(last) AS last, score
ORDER BY score DESC, contests DESC;

// name: career
// about: One person's whole career, in order, with what happened to the party label at each step.
MATCH (p:Person {uid: $uid})-[:RAN]->(x:Candidacy)-[:IN]->(c:Contest)-[:PART_OF]->(e:Election),
      (c)-[:IN_STATE]->(s:State), (x)-[:UNDER]->(pt:Party), (x)-[:ALIGNED]->(co:Coalition)
OPTIONAL MATCH (:Candidacy)-[n:NEXT]->(x)
WITH p, x, c, e, s, pt, co, collect(DISTINCT n.change) AS arrived
RETURN toString(x.date) AS date, e.code AS election, s.name AS state, c.seat AS seat,
       pt.code AS party, co.code AS coalition, x.votes AS votes, x.result AS result,
       CASE WHEN size(arrived) = 0 THEN 'first contest' ELSE arrived[0] END AS step
ORDER BY date, seat;

// name: explain_step
// about: The evidence for a step's label: the chain of succession records linking the two parties.
MATCH (a:Party {code: $from_party}), (b:Party {code: $to_party})
MATCH p = SHORTEST 1 (a)-[:SUCCEEDED_BY]-+(b)
RETURN [n IN nodes(p) | n.code] AS parties,
       [r IN relationships(p) | startNode(r).code + ' -' + r.kind + ' ' + toString(r.year) + '-> ' + endNode(r).code] AS records;

// name: frequent_movers
// about: People who moved to an unrelated party at least $min times, with the parties they stood for in order.
MATCH (p:Person)-[:RAN]->(:Candidacy)-[n:NEXT {change: 'unrelated party'}]->(:Candidacy)
WITH p, count(n) AS moves WHERE moves >= $min
MATCH (p)-[:RAN]->(y:Candidacy)-[:UNDER]->(pt:Party)
WITH p, moves, y, pt ORDER BY y.date
WITH p, moves, count(y) AS contests, collect(pt.code) AS seq
RETURN p.uid AS uid, p.name AS name, moves, contests,
       reduce(acc = [], c IN seq | CASE WHEN size(acc) > 0 AND acc[-1] = c THEN acc ELSE acc + [c] END) AS parties
ORDER BY moves DESC, name;

// name: moves
// about: Every career step of one kind between two years, newest first, with the result of the next contest.
MATCH (p:Person)-[:RAN]->(a:Candidacy)-[n:NEXT {change: $change}]->(b:Candidacy),
      (a)-[:UNDER]->(pa:Party), (b)-[:UNDER]->(pb:Party), (b)-[:IN]->(c:Contest)-[:IN_STATE]->(s:State)
WHERE b.date.year >= $from_year AND b.date.year <= $to_year
RETURN p.uid AS uid, p.name AS name, toString(a.date) AS from_date, pa.code AS from_party,
       toString(b.date) AS to_date, pb.code AS to_party, s.name AS state, c.seat AS seat, b.result AS result
ORDER BY to_date DESC, name
LIMIT 500;


// ---------------------------------------------------------------- connections
// name: faced_chain
// about: The shortest chain of "stood in the same contest" links between two people.
MATCH (a:Person {uid: $a}), (b:Person {uid: $b})
MATCH p = SHORTEST 1 (a) (()-[:RAN]->(:Candidacy)-[:IN]->(:Contest)<-[:IN]-(:Candidacy)<-[:RAN]-()){1,8} (b)
RETURN [n IN nodes(p) WHERE n:Person | n.name] AS people,
       [n IN nodes(p) WHERE n:Contest | toString(n.date) + ' ' + n.seat] AS contests;

// name: party_family
// about: A party's family in the succession graph: renames, mergers, absorptions and breakaways up to $hops steps away.
MATCH (x:Party {code: $party})
MATCH p = (x)-[:SUCCEEDED_BY]-{1,6}(y:Party)
WHERE length(p) <= $hops
UNWIND relationships(p) AS r
WITH DISTINCT r
RETURN startNode(r).code AS from_party, r.kind AS kind, r.year AS year, endNode(r).code AS to_party
ORDER BY year;

// name: party_codes
// about: Every party code with its full name, for pickers.
MATCH (p:Party) RETURN p.code AS code, p.name AS name ORDER BY code;
