import json

import pytest

from scripts.answer_eval import ROOT, answer_checks, digest, retrieval_metrics, save, summarize_review


def test_diagnostic_targets_and_corpus_fingerprint():
    dataset = json.loads((ROOT / "data/answer_eval.json").read_text(encoding="utf-8"))
    corpus = json.loads((ROOT / "data/passages.json").read_text(encoding="utf-8"))
    known = {p["id"] for p in corpus}
    assert digest(ROOT / "data/passages.json") == dataset["corpus_sha256"]
    assert len(dataset["items"]) == len({r["id"] for r in dataset["items"]}) == 30
    for row in dataset["items"]:
        assert set(row["target_ids"]) <= known
        assert isinstance(row["expected_insufficient"], bool)
        assert row["required_points"]
        assert row["critical_errors"]


def test_retrieval_denominator_excludes_unlabelled_cases():
    rows = [
        {"target_ids": ["a"], "top_ids": ["x", "a"]},
        {"target_ids": ["b"], "top_ids": ["x"]},
        {"target_ids": [], "top_ids": ["x"]},
    ]
    assert retrieval_metrics(rows) == {"n": 2, "target_hit_at_5": 0.5, "mrr_at_5": 0.25}
    assert retrieval_metrics([]) == {"n": 0}


@pytest.mark.parametrize("answer,declared,valid,present,agree", [
    ("解释 [a]", ["a"], True, True, True),
    ("伪造 [fake]", ["a"], False, True, False),
    ("解释 [a]", ["fake"], False, True, False),
    ("现有资料不足", [], True, False, True),
])
def test_citation_checks_cover_inline_declared_and_empty(answer, declared, valid, present, agree):
    case = {"expected_insufficient": True}
    response = {"candidates": [{"id": "a"}], "status": "insufficient"}
    raw = {"answer": answer, "citation_ids": declared, "insufficient": True}
    checks = answer_checks(case, response, raw)
    assert checks["citation_ids_valid"] is valid
    assert checks["citation_present"] is present
    assert checks["inline_and_declared_agree"] is agree
    assert checks["insufficient_matches"] is True


@pytest.mark.parametrize("scores,errors,passed", [
    ([2, 2, 2, 1, 1], [], 1),
    ([2, 0, 2, 2, 2], [], 0),
    ([2, 2, 2, 2, 2], ["关键错误"], 0),
])
def test_review_pass_requires_all_dimensions_and_no_critical_error(tmp_path, scores, errors, passed):
    names = ["correctness", "evidence_support", "attribution", "usefulness", "role_boundary"]
    save(tmp_path / "manifest.json", {"rubric": dict.fromkeys(names), "review_rule": "固定规则"})
    save(tmp_path / "results.json", [{"id": "a01", "http_status": 200}])
    save(tmp_path / "summary.json", {"semantic_review": "pending"})
    save(tmp_path / "review.json", [{
        "id": "a01", "scores": dict(zip(names, scores)), "critical_errors": errors,
        "reviewer": "test", "notes": "逐题证据",
    }])
    result = summarize_review(tmp_path)
    assert result["reviewed"] == 1
    assert result["passed"] == passed
    assert result["review_sha256"] == digest(tmp_path / "review.json")


@pytest.mark.parametrize("review", [
    [],
    [{"id": "a01"}, {"id": "a01"}],
    [{"id": "a01", "scores": {"correctness": None}}],
])
def test_review_rejects_incomplete_or_duplicate_rows(tmp_path, review):
    save(tmp_path / "manifest.json", {"rubric": {"correctness": {}}, "review_rule": "固定规则"})
    save(tmp_path / "results.json", [{"id": "a01", "http_status": 200}])
    save(tmp_path / "review.json", review)
    with pytest.raises(ValueError):
        summarize_review(tmp_path)
