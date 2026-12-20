"""The eval harness as a regression gate: CI fails if retrieval quality drops or access control leaks."""
from evals.run_retrieval import evaluate


def test_retrieval_quality_and_zero_leaks(retriever, people):
    result = evaluate(retriever, people)
    assert result["leaks"] == 0, [r for r in result["rows"] if r[3] == "LEAK"]
    assert result["tenant_leaks"] == 0
    assert result["hit_at_k"] >= 0.85, [r for r in result["rows"] if r[3] == "MISS"]


def test_end_to_end_answer_eval_has_zero_leaks_and_good_answers(retriever, people):
    """The whole agent (scripted model) on every question. The scripted model is deterministic, so this is stable."""
    import json

    from app.demo import build_demo_chains
    from app.graph import build_graph
    from evals.run_answers import DATASET, contains_facts, run_cases

    graph = build_graph(retriever, build_demo_chains())
    result = run_cases(graph, people, json.loads(DATASET.read_text()))
    assert result["leaks"] == 0, [r for r in result["rows"] if r.get("leak")]
    assert result["answered_correctly"] / result["answerable"] >= 0.85, [r for r in result["rows"] if not r["pass"]]
    assert contains_facts("You get 24 days of PTO.", "24 days") and not contains_facts("You get 18 days.", "24 days")
    assert contains_facts("It costs 1500 USD a year", "1,500 USD")  # commas in figures do not matter
    assert not contains_facts("The retainer is 6,000 USD", "60,000 USD")  # no partial-number matches
