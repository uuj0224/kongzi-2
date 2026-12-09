"""Cross-encoder reranker ablation with a dev/test topic split.

Why a split: the fusion prototype's +3.5pt turned out to be statistically
insignificant (McNemar p=0.55) because every knob was read off the same 100
questions. Here the 50 topics are split 25/25 *by topic* (both question forms of
a topic stay on the same side, so the two paraphrases can't leak), configs are
selected on dev only, and test is scored once with the winning config.

    .\\.venv\\Scripts\\python.exe -u -X utf8 scripts/rerank_eval.py --split dev
    .\\.venv\\Scripts\\python.exe -u -X utf8 scripts/rerank_eval.py --split test --config dense_rerank@20

Scoring reuses scripts/benchmark.py's metric definitions so numbers stay comparable
with docs/性能实测_2026-12-07.md.
"""
import argparse
import json
import random
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
OUT = ROOT / "artifacts/rerank"
OUT.mkdir(parents=True, exist_ok=True)

RERANKER_DIR = ROOT / "data/models/bge-reranker-base"


def metric(rows):
    result = dict(n=len(rows))
    for k in (1, 5, 10):
        result[f"target_hit_at_{k}"] = round(
            sum(bool(set(r["top_ids"][:k]) & set(r["relevant_ids"])) for r in rows) / len(rows), 4)
        result[f"target_recall_at_{k}"] = round(
            sum(len(set(r["top_ids"][:k]) & set(r["relevant_ids"])) / len(r["relevant_ids"]) for r in rows) / len(rows), 4)
    result["mrr_at_5"] = round(
        sum(next((1 / (i + 1) for i, pid in enumerate(r["top_ids"][:5]) if pid in r["relevant_ids"]), 0) for r in rows) / len(rows), 4)
    return result


def split(items, seed=20261209):
    topics = sorted({i["topic"] for i in items})
    random.Random(seed).shuffle(topics)
    dev, test = set(topics[: len(topics) // 2]), set(topics[len(topics) // 2:])
    return ([i for i in items if i["topic"] in dev], [i for i in items if i["topic"] in test], sorted(dev), sorted(test))


def load_reranker():
    import os
    from sentence_transformers import CrossEncoder
    target = str(RERANKER_DIR) if (RERANKER_DIR / "config.json").exists() else "BAAI/bge-reranker-base"
    print("reranker:", target, flush=True)
    return CrossEncoder(target, max_length=512, device="cpu", local_files_only=(target == str(RERANKER_DIR)))


def rerank(ce, question, candidates, top_k=5):
    if not candidates:
        return []
    import numpy as np
    pairs = [(question, c["text"] + " " + c.get("note", "")) for c in candidates]
    started = time.perf_counter()
    scores = ce.predict(pairs, batch_size=16, show_progress_bar=False)
    elapsed = (time.perf_counter() - started) * 1000
    order = np.argsort(-np.asarray(scores), kind="stable")[:top_k]
    return [candidates[int(i)] for i in order], elapsed


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", default="dev", choices=["dev", "test", "all"])
    ap.add_argument("--candidates", default="10,20,30")
    ap.add_argument("--config", default="", help="e.g. dense_rerank@20 — evaluate a single config")
    ap.add_argument("--seed", type=int, default=20261209)
    args = ap.parse_args()

    from backend.retrieval import Retriever
    from scripts.benchmark import BigramBM25
    from backend.retrieval import normalize

    items = json.loads((ROOT / "data/retrieval_eval.json").read_text(encoding="utf-8"))["items"]
    passages = json.loads((ROOT / "data/passages.json").read_text(encoding="utf-8"))
    dev, test, dev_topics, test_topics = split(items, args.seed)
    cases = {"dev": dev, "test": test, "all": items}[args.split]
    print("split=%s cases=%d (dev topics %d / test topics %d)" % (args.split, len(cases), len(dev_topics), len(test_topics)), flush=True)

    retriever = Retriever(passages)
    retriever.search(items[0]["question"])  # warm model + index
    bm = BigramBM25(passages, normalize)
    bm.passages = passages
    ce = load_reranker()
    rerank(ce, "预热", passages[:2])  # warm reranker

    configs = [args.config] if args.config else \
        ["dense@0"] + ["dense_rerank@%s" % n for n in args.candidates.split(",")] + \
        ["hybrid_rerank@%s" % n for n in args.candidates.split(",")]

    results = {}
    for cfg in configs:
        mode, _, n = cfg.partition("@")
        n = int(n or 0)
        rows, lat_dense, lat_rerank = [], [], []
        for c in cases:
            t0 = time.perf_counter()
            if mode == "dense":
                cands = retriever.search(c["question"], limit=5 if n == 0 else n)
                if n == 0:
                    ranked = cands
                else:
                    ranked, r_ms = rerank(ce, c["question"], cands)
                    lat_rerank.append(r_ms)
            elif mode == "dense_rerank":
                cands = retriever.search(c["question"], limit=n)
                ranked, r_ms = rerank(ce, c["question"], cands)
                lat_rerank.append(r_ms)
            elif mode == "hybrid_rerank":
                dense_all = retriever.search(c["question"], limit=len(passages))
                fused = bm.rank(c["question"], dense_all)[:n]
                ranked, r_ms = rerank(ce, c["question"], fused)
                lat_rerank.append(r_ms)
            else:
                raise SystemExit("unknown mode " + mode)
            lat_dense.append((time.perf_counter() - t0) * 1000)
            rows.append(dict(id=c["id"], topic=c["topic"], category=c["category"],
                             top_ids=[p["id"] for p in ranked], relevant_ids=c["relevant_ids"]))
        m = metric(rows)
        results[cfg] = dict(metric=m, rows=rows,
                            latency=dict(dense_ms=round(sum(lat_dense) / len(lat_dense), 2),
                                         rerank_ms=round(sum(lat_rerank) / len(lat_rerank), 2) if lat_rerank else 0.0))
        (OUT / f"{args.split}-{mode}-{n}.json").write_text(
            json.dumps(dict(split=args.split, seed=args.seed, config=cfg, **results[cfg]), ensure_ascii=False, indent=2),
            encoding="utf-8")
        print("%-22s R@5 %.3f  Hit@5 %.3f  MRR@5 %.4f  | dense %.1fms + rerank %.1fms" % (
            cfg, m["target_recall_at_5"], m["target_hit_at_5"], m["mrr_at_5"],
            results[cfg]["latency"]["dense_ms"], results[cfg]["latency"]["rerank_ms"]), flush=True)

    # 逐题配对检验：最佳配置 vs baseline（只在同一次运行内比较）
    base = results.get("dense@0")
    if base and len(results) > 1:
        try:
            from scipy.stats import binomtest
            for cfg, res in results.items():
                if cfg == "dense@0":
                    continue
                b_rows = {r["id"]: r for r in base["rows"]}
                t_rows = {r["id"]: r for r in res["rows"]}
                ids = list(t_rows)
                def hit(r):
                    return bool(set(r["top_ids"][:5]) & set(r["relevant_ids"]))
                b = sum(1 for i in ids if not hit(b_rows[i]) and hit(t_rows[i]))
                c_ = sum(1 for i in ids if hit(b_rows[i]) and not hit(t_rows[i]))
                p = binomtest(b, b + c_, 0.5).pvalue if (b + c_) else 1.0
                print("   vs baseline %-18s b=%d c=%d  McNemar p=%.4f" % (cfg, b, c_, p))
        except ImportError:
            pass

    (OUT / f"{args.split}-summary.json").write_text(
        json.dumps({k: {"metric": v["metric"], "latency": v["latency"]} for k, v in results.items()},
                   ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
