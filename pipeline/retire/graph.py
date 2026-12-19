"""The same pipeline as a LangGraph StateGraph.

ingest -> resolve -> (human_review interrupt if new low-confidence matches) -> compute
       -> validate -> (retry ingest once on failure) -> export

Scoring stays deterministic; the graph adds orchestration, a human-in-the-loop
checkpoint for town matching, and a retry path. LLM nodes (bulletin PDF
parsing, grounded town summaries, a read-only research agent) plug in here
later without touching the scoring code.

Run:  python -m retire graph
"""
from __future__ import annotations

from typing import Any, TypedDict

import pandas as pd

from . import air, build, config


# Graph state holds only small, serialisable values; DataFrames live on disk as
# Parquet so the checkpointer can persist (and resume) every step.
TOWNS_PQ = config.PROCESSED / "towns.parquet"
SCORED_PQ = config.PROCESSED / "scored.parquet"


class State(TypedDict, total=False):
    cpcb_names: list[str]
    towns_path: str
    review: list[dict]
    scored_path: str
    air_meta: dict
    problems: list[str]
    attempts: int
    town_count: int


def n_ingest(s: State) -> State:
    df = air.load_bulletins()
    return {"cpcb_names": sorted(df.city.unique()), "attempts": s.get("attempts", 0) + 1}


def n_resolve(s: State) -> State:
    return _resolve_to_disk(s["cpcb_names"])


def _resolve_to_disk(names: list[str]) -> State:
    towns, review = build.resolve(names)
    config.PROCESSED.mkdir(parents=True, exist_ok=True)
    towns.to_parquet(TOWNS_PQ)
    return {"towns_path": str(TOWNS_PQ), "review": review}


def n_human_review(s: State) -> State:
    from langgraph.types import interrupt

    decision = interrupt({
        "message": f"{len(s['review'])} towns need a human: add rows to data/manual/town_overrides.csv, then resume.",
        "items": s["review"][:50],
    })
    if decision == "rerun":
        return _resolve_to_disk(s["cpcb_names"])
    return {}


def n_compute(s: State) -> State:
    df, meta = build.compute(air.load_bulletins(), pd.read_parquet(s["towns_path"]))
    df.to_parquet(SCORED_PQ)
    return {"scored_path": str(SCORED_PQ), "air_meta": meta}


def n_validate(s: State) -> State:
    return {"problems": build.validate(pd.read_parquet(s["scored_path"]), build.previous_payload())}


def n_export(s: State) -> State:
    payload = build.to_json(pd.read_parquet(s["scored_path"]), s["air_meta"], s["review"])
    build.export(payload, s["review"])
    return {"town_count": payload["meta"]["town_count"]}


def after_validate(s: State) -> str:
    if not s["problems"]:
        return "export"
    return "ingest" if s.get("attempts", 0) < 2 else "end"


def make_graph(ask_human: bool = False):
    from langgraph.checkpoint.memory import MemorySaver
    from langgraph.graph import END, START, StateGraph

    g = StateGraph(State)
    g.add_node("ingest", n_ingest)
    g.add_node("resolve", n_resolve)
    g.add_node("human_review", n_human_review)
    g.add_node("compute", n_compute)
    g.add_node("validate", n_validate)
    g.add_node("export", n_export)
    g.add_edge(START, "ingest")
    g.add_edge("ingest", "resolve")
    g.add_conditional_edges("resolve", lambda s: "human_review" if (ask_human and s.get("review")) else "compute",
                            {"human_review": "human_review", "compute": "compute"})
    g.add_edge("human_review", "compute")
    g.add_edge("compute", "validate")
    g.add_conditional_edges("validate", after_validate, {"export": "export", "ingest": "ingest", "end": END})
    g.add_edge("export", END)
    return g.compile(checkpointer=MemorySaver())


def run(ask_human: bool = False) -> dict:
    graph = make_graph(ask_human)
    cfg = {"configurable": {"thread_id": "weekly-build"}}
    result = graph.invoke({"attempts": 0}, cfg)
    if "__interrupt__" in result:
        print(result["__interrupt__"][0].value["message"])
    elif result.get("problems"):   # must fail loudly, or CI reports a refresh that never happened
        raise SystemExit("validation failed:\n- " + "\n- ".join(result["problems"]))
    return result
