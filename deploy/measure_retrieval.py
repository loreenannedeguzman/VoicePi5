"""Measure the live adapter on one public ViDoRe pack with upstream scoring."""
from __future__ import annotations

import argparse
import json
import os
import statistics
from pathlib import Path

from crb import adapter
from crb.data import packs
from crb.score.retrieval import score_run

from voicepi.index import Library


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-root", type=Path, required=True)
    parser.add_argument("--pack", default="vidore_v3_hr")
    parser.add_argument("--collection", default="public_hr")
    parser.add_argument("--adapter", default="http://127.0.0.1:8000")
    parser.add_argument("--index", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    os.environ["CRB_DATA"] = str(args.data_root.resolve())
    questions = packs.load_questions(args.pack)
    qrels = packs.load_qrels(args.pack)
    loaded = adapter.ingest(args.adapter, args.collection, packs.pack_dir(args.pack) / "pages")
    if not loaded.ok:
        raise SystemExit(loaded.error)
    library = Library(args.index)
    vectors = library.semantic_count(args.collection)
    print("Public pack indexed", loaded.data, "seconds", round(loaded.seconds, 2), flush=True)
    full, lexical, errors, timings = {}, {}, [], []
    for number, item in enumerate(questions, 1):
        qid, question = item["qid"], item["question"]
        result = adapter.retrieve(args.adapter, args.collection, question)
        full[qid] = result.pages
        if result.error:
            errors.append({"qid": qid, "error": result.error})
        else:
            timings.append(result.ms)
        lexical[qid] = [row["id"] for row in library.search(args.collection, question, 10)]
        if number % 50 == 0:
            print("Retrieved", number, "of", len(questions), "errors", len(errors), flush=True)
    timings.sort()
    latency = {} if not timings else {"median": statistics.median(timings),
                                      "p95": timings[int(.95 * (len(timings) - 1))]}
    result = {
        "dataset": args.pack, "questions": len(questions), "pages": loaded.data["pages"],
        "semantic_vectors": vectors, "ingest_seconds": round(loaded.seconds, 2),
        "http_adapter": score_run(full, qrels), "lexical_baseline": score_run(lexical, qrels),
        "http_latency_ms": latency, "errors": errors, "ingest_issues": loaded.data.get("issues", []),
    }
    raw = json.dumps(result, indent=2) + "\n"
    args.output.write_text(raw, encoding="utf-8")
    print(raw, end="")


if __name__ == "__main__":
    main()
