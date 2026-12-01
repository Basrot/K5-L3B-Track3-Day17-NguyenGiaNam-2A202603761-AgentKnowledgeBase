"""Stretch goal: GraphRAG global search over Louvain community summaries.

The community digests are extractive: they group the existing page-note summaries and
facts by graph community, preserving each source slug. This keeps indexing deterministic
and avoids extra LLM calls; query-time generation uses the same model and prompt as flat RAG.

    python -m kb.community_rag --eval-aggregation
    python -m kb.community_rag "Which centrality measures use direction?"
"""
from __future__ import annotations

import argparse
import json
import time
from functools import lru_cache

import networkx as nx

from . import config, llm
from .benchmark import judge, load_questions, page_recall
from .chunking import build_chunks
from .flat_rag import ANSWER_SYSTEM, format_chunks
from .graph_rag import graph
from .retriever import Retriever

MAX_COMMUNITIES = 1
MAX_COMMUNITY_CHARS = 6500
MAX_SUPPORTING_PASSAGES = 1

GLOBAL_ANSWER_SYSTEM = ANSWER_SYSTEM + """
When a question requests several items, include every relevant item explicitly present in the
supporting passages. Distinguish direction-sensitive behavior from behavior that accepts either
direction, and do not infer a setting that the evidence does not state."""


def _page_communities(g: nx.MultiDiGraph) -> list[set[str]]:
    """Cluster documentation pages using Louvain over derived RELATED edges."""
    page_graph = nx.Graph()
    page_ids = {node for node, data in g.nodes(data=True) if data.get("type") == "Page"}
    page_graph.add_nodes_from(page_ids)
    for source, target, data in g.edges(data=True):
        if data.get("relation") != "RELATED" or source not in page_ids or target not in page_ids:
            continue
        weight = float(data.get("weight", 1))
        current = page_graph.get_edge_data(source, target, {}).get("weight", 0.0)
        page_graph.add_edge(source, target, weight=max(current, weight))

    if page_graph.number_of_edges() == 0:
        return [{node} for node in sorted(page_ids)]
    communities = nx.community.louvain_communities(page_graph, weight="weight", seed=42)
    return sorted(communities, key=lambda group: (-len(group), min(group)))


def _community_docs(g: nx.MultiDiGraph | None = None) -> list[dict]:
    """Build source-grounded community digests from the cached page notes."""
    g = g or graph()
    notes_path = config.OUT / "page_notes.json"
    if not notes_path.exists():
        raise SystemExit("out/page_notes.json missing: run `python -m kb.compile_wiki` first")
    notes = json.loads(notes_path.read_text(encoding="utf-8"))
    docs = []
    for index, community in enumerate(_page_communities(g), start=1):
        slugs = sorted(node.removeprefix("page:") for node in community)
        topic_counts: dict[str, int] = {}
        for slug in slugs:
            for topic in notes.get(slug, {}).get("topics", []):
                topic_counts[topic] = topic_counts.get(topic, 0) + 1
        topics = sorted(topic_counts, key=lambda topic: (-topic_counts[topic], topic))[:5]
        lines = [f"Community {index} of {len(community)} related documentation pages."]
        if topics:
            lines.append("Recurring topics: " + ", ".join(topics) + ".")
        def topic_score(slug: str) -> int:
            return sum(topic_counts.get(topic, 0) for topic in notes.get(slug, {}).get("topics", []))

        included = []
        for slug in sorted(slugs, key=lambda item: (-topic_score(item), item)):
            note = notes.get(slug, {})
            title = g.nodes.get(f"page:{slug}", {}).get("title", slug)
            section = g.nodes.get(f"page:{slug}", {}).get("section", "")
            pieces = []
            summary = note.get("summary", "")
            if summary:
                pieces.append(f"[{slug}] {title} ({section}): {summary}")
            topics_here = set(note.get("topics", []))
            fact_limit = 10 if topics_here.intersection(topics) else 2
            for fact in note.get("facts", [])[:fact_limit]:
                if isinstance(fact, str) and fact.strip():
                    pieces.append(f"[{slug}] {fact.strip()}")
            block = "\n".join(pieces)
            if not block or sum(len(line) + 1 for line in lines) + len(block) > MAX_COMMUNITY_CHARS:
                continue
            lines.extend(pieces)
            included.append(slug)
        docs.append({"id": f"community-{index}", "community": index,
                     "pages": included, "text": "\n".join(lines)})
    return docs


@lru_cache(maxsize=1)
def _index() -> tuple[Retriever, list[dict], list[dict]]:
    docs = _community_docs()
    return Retriever(docs, use_embeddings=False), docs, build_chunks("heading")


def answer(question: str, k: int = MAX_COMMUNITIES) -> dict:
    """Retrieve a few global community digests and answer with their cited page evidence."""
    retriever, _docs, chunks = _index()
    hits = retriever.search(question, k)
    summary_context = "\n\n".join(f"[Community {hit['community']}]\n{hit['text']}" for hit in hits)
    pages = list(dict.fromkeys(slug for hit in hits for slug in hit["pages"]))
    candidates = [chunk for chunk in chunks if chunk["slug"] in set(pages)]
    passage_hits = Retriever(candidates, use_embeddings=False).search(
        question, min(MAX_SUPPORTING_PASSAGES, len(candidates))) if candidates else []
    passage_context = format_chunks(passage_hits)
    context = summary_context
    if passage_context:
        context += "\n\nSupporting passages:\n" + passage_context
        pages = list(dict.fromkeys(pages + [chunk["slug"] for chunk in passage_hits]))
    prompt = f"Context:\n{context}\n\nQuestion: {question}\n\nAnswer:"
    answer_text = llm.chat(prompt, system=GLOBAL_ANSWER_SYSTEM, tier="strong", max_tokens=500).strip()
    return {"answer": answer_text, "pages": pages,
            "communities": [hit["community"] for hit in hits],
            "context_tokens": llm.approx_tokens(context)}


def evaluate_aggregation() -> list[dict]:
    """Measure global summaries on the lab's aggregation questions and save the rows."""
    questions = [q for q in load_questions() if q.get("type") == "aggregation"]
    rows = []
    for q in questions:
        llm.reset_usage()
        t0 = time.perf_counter()
        result = answer(q["question"])
        elapsed = time.perf_counter() - t0
        usage = llm.reset_usage()
        verdict = judge(q, result["answer"])
        llm.reset_usage()
        row = {"id": q["id"], "type": q["type"], "system": "global_summaries",
               "answer": result["answer"], "pages": result["pages"],
               "communities": result["communities"],
               "recall": page_recall(result["pages"], q["gold_pages"]),
               "score": verdict["score"], "reason": verdict["reason"], "error": None,
               "latency_s": round(elapsed, 2), "calls": usage.calls,
               "input_tokens": usage.input_tokens, "output_tokens": usage.output_tokens,
               "cost_usd": round(usage.cost_usd(), 5)}
        rows.append(row)
        print(f"{row['id']} score={row['score']} recall={row['recall']} "
              f"communities={row['communities']} latency={row['latency_s']}s")

    path = config.OUT / "community_eval.jsonl"
    path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8")
    print(f"Saved {len(rows)} aggregation rows to {path}")
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("question", nargs="*")
    parser.add_argument("--eval-aggregation", action="store_true",
                        help="evaluate all aggregation questions from data/questions.json")
    args = parser.parse_args()
    if args.eval_aggregation:
        evaluate_aggregation()
    else:
        question = " ".join(args.question) or "Which centrality measures take link direction into account?"
        result = answer(question)
        print(result["answer"])
        print("\ncommunities:", result["communities"], "| pages:", ", ".join(result["pages"]))
