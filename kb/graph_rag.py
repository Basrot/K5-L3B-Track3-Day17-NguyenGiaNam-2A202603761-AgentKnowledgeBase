"""Part 6 — GraphRAG: answer by walking the knowledge graph, not by ranking chunks.

    seeds     entities/symbols named in the question  +  pages BM25 likes best
    expand    breadth-first walk up to `hops`, skipping structural edges and hub nodes
    textualize  typed facts  "head -[REL]-> tail  (source; evidence)"  + best chunk per reached page

Global/community summaries (Edge et al., 2024) are a stretch goal; this is the *local* variant.

    python -m kb.graph_rag "Can I use the 3D view together with map mode?"
    python -m kb.graph_rag --related "map mode"
"""
from __future__ import annotations

import argparse
import re
from collections import deque
from functools import lru_cache

from . import llm
from .flat_rag import generate
from .graph_build import canon, load
from .retriever import get_retriever, tokenize

SKIP_RELATIONS = {"IN_SECTION", "NEXT", "MEMBER_OF"}   # structural: they connect everything to everything
HUB_DEGREE = 40                                        # do not expand *through* nodes busier than this
MAX_FACTS = 40
MAX_PAGES = 6


@lru_cache(maxsize=1)
def graph():
    return load()


def _label(g, n: str) -> str:
    return g.nodes[n].get("label", n)


# --------------------------------------------------------------------------- seeds
def seeds(question: str, g=None, k_pages: int = 3) -> list[str]:
    """Return seed node ids for the question, most specific first, no duplicates:
      1. every Symbol / Entity node whose canonical label occurs in the question
         (match whole words; for single-word labels require length >= 4 to avoid noise),
      2. the pages of the top-`k_pages` BM25 chunks for the question ("page:<slug>").
    """
    g = g or graph()
    question_text = canon(question)
    entity_types = {"Symbol", "Feature", "Method", "Option", "Event", "Library", "Mode", "Component", "Value"}
    labels = sorted(
        ((n, canon(d.get("label", ""))) for n, d in g.nodes(data=True)
         if d.get("type") in entity_types and d.get("label")),
        key=lambda item: (-len(item[1]), item[0]),
    )
    found = []
    for node, label in labels:
        if len(label) < 4 and " " not in label and "." not in label:
            continue
        pattern = rf"(?<![a-z0-9]){re.escape(label)}(?![a-z0-9])"
        if re.search(pattern, question_text):
            found.append(node)

    for chunk in get_retriever().search(question, k_pages):
        page_id = f"page:{chunk['slug']}"
        if page_id in g and page_id not in found:
            found.append(page_id)
    return found


# --------------------------------------------------------------------------- expand
def expand(g, start: list[str], hops: int = 2) -> tuple[set[str], list[tuple]]:
    """Breadth-first walk from the seeds over edges in BOTH directions (g.out_edges and
    g.in_edges), up to `hops` steps. Ignore edges whose relation is in SKIP_RELATIONS.
    A node with total degree > HUB_DEGREE may be reached but is not expanded further
    (seeds are always expanded). Returns (visited nodes, list of traversed edges as
    (u, v, data) tuples, each edge once)."""
    seeds_set = {node for node in start if node in g}
    visited = set(seeds_set)
    queue = deque((node, 0) for node in start if node in g)
    traversed = []
    seen_edges = set()

    while queue:
        node, depth = queue.popleft()
        if depth >= hops:
            continue
        if node not in seeds_set and g.degree(node) > HUB_DEGREE:
            continue

        incident = list(g.out_edges(node, data=True)) + list(g.in_edges(node, data=True))
        for source, target, data in incident:
            if data.get("relation") in SKIP_RELATIONS:
                continue
            edge_id = (source, target, repr(sorted(data.items())))
            if edge_id not in seen_edges:
                seen_edges.add(edge_id)
                traversed.append((source, target, data))
            neighbor = target if source == node else source
            if neighbor not in visited:
                visited.add(neighbor)
                queue.append((neighbor, depth + 1))
    return visited, traversed


# --------------------------------------------------------------------------- textualize
def _edge_score(d: dict, question_tokens: set[str], g, u, v) -> float:
    """Prefer semantic (llm) edges and edges whose endpoints share words with the question."""
    words = set(tokenize(_label(g, u) + " " + _label(g, v)))
    return {"llm": 3.0, "derived": 1.0}.get(d.get("layer"), 0.5) + len(words & question_tokens)


def textualize(g, question: str, nodes: set[str], edges: list[tuple]) -> tuple[str, list[str]]:
    """Turn the subgraph into LLM context. Returns (context text, page slugs used).

    * Facts: keep llm-layer and RELATED/LINKS_TO/MENTIONS edges, rank them with _edge_score,
      keep the top MAX_FACTS, one line each:
          Chart.layout -[REQUIRES]-> chart.load   [graph-nexus-api-chart-layout] "evidence..."
      (llm edges carry an evidence quote; other edges just the source slug).
    * Passages: for the reached pages (page:<slug> nodes), rank them by how many kept facts
      cite them, keep MAX_PAGES, and add the best BM25 chunk *from that page* for the question.
      Format passages as "[slug] text" so generate() can cite them.
    """
    question_tokens = set(tokenize(question))
    selected = [
        (u, v, data) for u, v, data in edges
        if u in nodes and v in nodes and (
            data.get("layer") == "llm" or data.get("relation") in {"RELATED", "LINKS_TO", "MENTIONS"}
        )
    ]
    selected.sort(key=lambda edge: _edge_score(edge[2], question_tokens, g, edge[0], edge[1]), reverse=True)
    selected = selected[:MAX_FACTS]

    fact_lines = []
    page_counts = {}
    pages_used = []
    for source, target, data in selected:
        source_slug = data.get("source", "")
        evidence = data.get("evidence", "")
        line = f"{_label(g, source)} -[{data.get('relation', '')}]-> {_label(g, target)}"
        if source_slug:
            line += f" [{source_slug}]"
            if source_slug != "derived" and f"page:{source_slug}" in nodes:
                page_counts[source_slug] = page_counts.get(source_slug, 0) + 1
                if source_slug not in pages_used:
                    pages_used.append(source_slug)
        if evidence:
            line += f' "{evidence}"'
        fact_lines.append(line)

    page_nodes = [node for node in nodes if g.nodes[node].get("type") == "Page"]
    page_nodes.sort(key=lambda node: (-page_counts.get(node.removeprefix("page:"), 0), node))
    retriever = get_retriever()
    best_chunks = {}
    for chunk_index, _score in retriever.bm25.top(tokenize(question), len(retriever.chunks)):
        chunk = retriever.chunks[chunk_index]
        best_chunks.setdefault(chunk["slug"], chunk)

    passages = []
    for page_node in page_nodes[:MAX_PAGES]:
        slug = page_node.removeprefix("page:")
        chunk = best_chunks.get(slug)
        if chunk:
            passages.append(f"[{slug}] {chunk['text']}")
            if slug not in pages_used:
                pages_used.append(slug)

    context = "\n".join(fact_lines)
    if passages:
        context = (context + "\n\n" if context else "") + "\n\n".join(passages)
    return context, pages_used


# --------------------------------------------------------------------------- answer
def answer(question: str, hops: int = 2, hybrid: bool = False) -> dict:
    """GraphRAG answer. hybrid=True also appends the flat-RAG top-4 chunks (graph + text)."""
    g = graph()
    start = seeds(question, g)
    nodes, edges = expand(g, start, hops)
    context, pages = textualize(g, question, nodes, edges)
    if hybrid:
        extra = [c for c in get_retriever().search(question, 4) if c["slug"] not in pages]
        context += "\n\n" + "\n\n".join(f"[{c['slug']}] {c['text']}" for c in extra)
        pages += list(dict.fromkeys(c["slug"] for c in extra))
    return {"answer": generate(question, context), "pages": pages, "seeds": start[:10],
            "subgraph": {"nodes": len(nodes), "edges": len(edges)},
            "context_tokens": llm.approx_tokens(context)}


def related(entity: str, g=None) -> list[str]:
    """Every semantic (llm-layer) edge touching an entity, for exploration in class."""
    g = g or graph()
    key = canon(entity)
    nodes = [n for n, d in g.nodes(data=True) if canon(d.get("label", "")) == key]
    out = []
    for n in nodes:
        for u, v, d in list(g.out_edges(n, data=True)) + list(g.in_edges(n, data=True)):
            if d.get("layer") == "llm":
                out.append(f"{_label(g, u)} -[{d['relation']}]-> {_label(g, v)}  [{d['source']}]")
    return sorted(set(out))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("question", nargs="*")
    ap.add_argument("--related")
    ap.add_argument("--hybrid", action="store_true")
    args = ap.parse_args()
    if args.related:
        print("\n".join(related(args.related)) or "(no semantic edges: did you build with the LLM layer?)")
    else:
        q = " ".join(args.question) or "Can I use the 3D view together with map mode?"
        out = answer(q, hybrid=args.hybrid)
        print(out["answer"], "\n\npages:", ", ".join(out["pages"]))
        print("seeds:", out["seeds"], "| subgraph:", out["subgraph"])
