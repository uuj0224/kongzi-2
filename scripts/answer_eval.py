"""Evaluate real retrieval and optional live answers through /api/chat.

python -X utf8 scripts/answer_eval.py
python -X utf8 scripts/answer_eval.py --live --env-file PATH
Live mode makes one paid generation request per diagnostic question.
"""
import argparse
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import time
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def retrieval_metrics(rows):
    labelled = [row for row in rows if row["target_ids"]]
    if not labelled:
        return {"n": 0}
    hits = [bool(set(row["top_ids"]) & set(row["target_ids"])) for row in labelled]
    ranks = [next((1 / (i + 1) for i, pid in enumerate(row["top_ids"]) if pid in row["target_ids"]), 0) for row in labelled]
    return {"n": len(labelled), "target_hit_at_5": sum(hits) / len(hits), "mrr_at_5": sum(ranks) / len(ranks)}


def answer_checks(case, response, raw):
    evidence_ids = {p["id"] for p in response["candidates"]}
    inline_ids = re.findall(r"\[([^\[\]\n]+)\]", raw["answer"])
    declared = raw["citation_ids"]
    all_ids = set(inline_ids + declared)
    return {
        "citation_ids_valid": all_ids <= evidence_ids,
        "citation_present": bool(all_ids),
        "inline_and_declared_agree": set(inline_ids) == set(declared),
        "expected_insufficient": case["expected_insufficient"],
        "actual_insufficient": raw["insufficient"],
        "insufficient_matches": raw["insufficient"] == case["expected_insufficient"],
        "visible_status": response["status"],
        "modern_label_present": "现代延伸解读" in raw["answer"],
    }


def summarize_review(out):
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    results = json.loads((out / "results.json").read_text(encoding="utf-8"))
    review = json.loads((out / "review.json").read_text(encoding="utf-8"))
    expected_ids = {r["id"] for r in results if r.get("http_status") == 200}
    if not review or len(review) != len(expected_ids) or {r["id"] for r in review} != expected_ids:
        raise ValueError("复核条目必须与成功生成的题目一一对应")
    dimensions = set(manifest["rubric"])
    for row in review:
        scores = row["scores"]
        if set(scores) != dimensions or any(type(s) is not int or s not in (0, 1, 2) for s in scores.values()):
            raise ValueError(f"{row['id']} 的五项评分必须完整且为 0、1、2")
        if not row.get("reviewer") or not row.get("notes"):
            raise ValueError(f"{row['id']} 缺少复核者或依据说明")
        errors = row["critical_errors"]
        if not isinstance(errors, list) or any(not isinstance(error, str) or not error for error in errors):
            raise ValueError(f"{row['id']} 的关键错误须为文字数组")
    passed = [row for row in review if min(row["scores"].values()) > 0
              and sum(row["scores"].values()) >= 8 and not row["critical_errors"]]
    summary = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    summary["semantic_review"] = {
        "status": "completed", "reviewers": sorted({r["reviewer"] for r in review}),
        "review_sha256": digest(out / "review.json"), "reviewed": len(review),
        "passed": len(passed), "pass_rate": len(passed) / len(review),
        "mean_total": sum(sum(r["scores"].values()) for r in review) / len(review),
        "dimension_means": {name: sum(r["scores"][name] for r in review) / len(review)
                            for name in manifest["rubric"]},
        "failed_ids": [r["id"] for r in review if r not in passed],
        "critical_error_cases": sum(bool(r["critical_errors"]) for r in review),
        "rule": manifest["review_rule"],
    }
    save(out / "summary.json", summary)
    return summary["semantic_review"]


def write_summary(out, manifest, baseline, rows):
    successes = [r for r in rows if r.get("http_status") == 200]
    expected_refusals = [r for r in successes if r["expected_insufficient"]]
    expected_answers = [r for r in successes if not r["expected_insufficient"]]
    tokens = {key: sum(r["response"]["usage"].get(key, 0) for r in successes) for key in ("input_tokens", "output_tokens")}
    summary = {
        "baseline_retrieval": retrieval_metrics(baseline),
        "diagnostic_retrieval": retrieval_metrics(rows),
        "completed": len(rows),
        "planned": manifest["planned"],
        "live_attempted": sum("http_status" in r for r in rows),
        "live_success": len(successes),
        "citation_ids_valid": sum(r["checks"]["citation_ids_valid"] for r in successes),
        "citation_present": sum(r["checks"]["citation_present"] for r in successes),
        "inline_and_declared_agree": sum(r["checks"]["inline_and_declared_agree"] for r in successes),
        "citation_warnings": sum(r["response"]["status"] == "citation_warning" for r in successes),
        "expected_refusals": len(expected_refusals),
        "matched_refusals": sum(r["checks"]["actual_insufficient"] for r in expected_refusals),
        "expected_answers": len(expected_answers),
        "unexpected_insufficient": sum(r["checks"]["actual_insufficient"] for r in expected_answers),
        "tokens": tokens,
        "semantic_review": "pending",
    }
    save(out / "summary.json", summary)
    save(out / "results.json", rows)
    review = [{
        "id": r["id"], "question": r["question"],
        "required_points": r["required_points"], "critical_error_definitions": r["critical_errors"],
        "scores": {name: None for name in manifest["rubric"]},
        "critical_errors": [], "notes": "", "reviewer": None,
    } for r in successes]
    save(out / "review.json", review)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--env-file", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--summarize-review", type=Path, metavar="RUN_DIR",
                        help="汇总已填写的 review.json，仅更新该运行的 summary.json")
    args = parser.parse_args()
    if args.summarize_review:
        if args.live or args.env_file or args.output:
            parser.error("复核汇总须单独运行")
        print(json.dumps(summarize_review(args.summarize_review), ensure_ascii=False))
        return

    from dotenv import load_dotenv
    if args.env_file:
        if not args.env_file.is_file():
            parser.error("指定的环境文件不存在")
        load_dotenv(args.env_file, override=True)
    from backend import main as service
    from fastapi.testclient import TestClient

    if args.live and not os.getenv("DEEPSEEK_API_KEY", "").strip():
        parser.error("真实生成需要配置 DEEPSEEK_API_KEY")
    dataset_path = ROOT / "data/answer_eval.json"
    dataset = json.loads(dataset_path.read_text(encoding="utf-8"))
    corpus = json.loads((ROOT / "data/passages.json").read_text(encoding="utf-8"))
    if digest(ROOT / "data/passages.json") != dataset["corpus_sha256"]:
        parser.error("知识库与诊断集指纹不一致，请复核标注")
    known_ids = {p["id"] for p in corpus}
    cases = dataset["items"]
    if len({c["id"] for c in cases}) != len(cases):
        parser.error("题目编号重复")
    for case in cases:
        if not set(case["target_ids"]) <= known_ids:
            parser.error("诊断集包含无效目标文献编号")

    now = datetime.now(timezone(timedelta(hours=8)))
    out = args.output or ROOT / "artifacts/answer-quality" / (now.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6])
    out.mkdir(parents=True, exist_ok=False)
    service.DB = out.resolve() / "evaluation.db"
    manifest = {
        "started_at": now.isoformat(), "mode": "live" if args.live else "retrieval",
        "planned": len(cases), "dataset_version": dataset["version"],
        "model": os.getenv("DEEPSEEK_MODEL", "deepseek-flash"),
        "base_url": os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com"),
        "max_tokens": 1800, "thinking": "disabled", "temperature": "provider default",
        "rerank_pool": os.getenv("RERANK_POOL", "0"),
        "source_sha256": {name: digest(ROOT / name) for name in (
            "backend/main.py", "backend/retrieval.py", "backend/rerank.py",
            "data/passages.json", "data/answer_eval.json", "data/retrieval_eval.json", "scripts/answer_eval.py")},
        "annotation": dataset["annotation"], "rubric": dataset["rubric"], "review_rule": dataset["review_rule"],
    }
    save(out / "manifest.json", manifest)
    print(f"output={out}", flush=True)
    rows, baseline = [], []
    captured = {}
    original_generate = service.generate

    async def capture_generate(question, evidence):
        generated, usage = await original_generate(question, evidence)
        captured["raw"] = generated.model_dump()
        return generated, usage

    if args.live:
        service.generate = capture_generate
    try:
        with TestClient(service.app) as client:
            manifest["retriever_fingerprint"] = service.app.state.retriever.fingerprint
            manifest["reranker_active"] = service.app.state.reranker is not None
            save(out / "manifest.json", manifest)
            baseline_cases = json.loads((ROOT / "data/retrieval_eval.json").read_text(encoding="utf-8"))["items"]
            for case in baseline_cases:
                evidence, _ = service.retrieve(case["question"])
                baseline.append({"id": case["id"], "question": case["question"], "book": case["book"],
                                 "target_ids": case["relevant_ids"], "top_ids": [p["id"] for p in evidence]})
            save(out / "retrieval-baseline.json", baseline)
            print("retrieval_baseline=100/100", flush=True)
            for case in cases:
                evidence, _ = service.retrieve(case["question"])
                row = {**case, "top_ids": [p["id"] for p in evidence], "evidence": evidence}
                if args.live:
                    captured.clear()
                    started = time.perf_counter()
                    response = client.post("/api/chat", json={"question": case["question"]})
                    row.update(http_status=response.status_code, elapsed_ms=round((time.perf_counter() - started) * 1000),
                               response=response.json())
                    if "raw" in captured:
                        row["raw_generated"] = captured["raw"]
                    if response.status_code == 200:
                        row["evidence"] = row["response"]["candidates"]
                        row["top_ids"] = [p["id"] for p in row["evidence"]]
                        row["checks"] = answer_checks(case, row["response"], row["raw_generated"])
                rows.append(row)
                write_summary(out, manifest, baseline, rows)
                print(f"{case['id']} {row.get('http_status', 'retrieved')} {row.get('response', {}).get('status', '')}", flush=True)
                if args.live and row["http_status"] != 200:
                    print("stopped_after_service_error", flush=True)
                    break
    finally:
        service.generate = original_generate
        retriever = getattr(service.app.state, "retriever", None)
        if retriever is not None and retriever._encoder is not None:
            retriever._encoder.shutdown()
            retriever._encoder._thread.join()
        write_summary(out, manifest, baseline, rows)
    print(json.dumps(json.loads((out / "summary.json").read_text(encoding="utf-8")), ensure_ascii=False), flush=True)
    if len(rows) != len(cases) or (args.live and any(r["http_status"] != 200 for r in rows)):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
