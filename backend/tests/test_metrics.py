import pytest

from app.evaluation import parse_cases, render, safe_csv_cell, score_metric, validate_schema, validate_template


class Case:
    user_input = "Hello"
    expected_output = "World"
    reference_answer = "red blue"


def test_missing_reference_is_unavailable():
    case = Case()
    case.expected_output = None
    score = score_metric("exact_match", "anything", case)
    assert score.status == "unavailable"
    assert score.score is None


def test_json_and_token_scores():
    assert score_metric("json_validity", '{"ok":true}', Case()).score == 1
    assert score_metric("json_validity", "{", Case()).score == 0
    assert score_metric("token_f1", "red green", Case()).score == 0.5


def test_import_duplicate_and_render():
    cases, checksum = parse_cases(b'case_key,user_input\n1,Hello\n', "test.csv")
    assert len(checksum) == 64
    assert cases[0]["case_key"] == "1"
    assert render("Input: {{user_input}}", Case()) == "Input: Hello"
    with pytest.raises(ValueError, match="Duplicate"):
        parse_cases(b'case_key,user_input\n1,a\n1,b\n', "test.csv")
    with pytest.raises(ValueError, match="Unknown"):
        validate_template("{{secret}}")


def test_json_schema_metric():
    schema = {"type": "object", "required": ["ok"], "properties": {"ok": {"type": "boolean"}}}
    good = score_metric("json_schema", '{"ok":true}', Case(), {"schema": schema})
    bad = score_metric("json_schema", '{"ok":"yes"}', Case(), {"schema": schema})
    assert good.score == 1.0
    assert bad.score == 0.0


def test_schema_disallows_external_refs_and_csv_formula():
    with pytest.raises(ValueError, match="internal"):
        validate_schema({"$ref": "https://example.com/schema.json"})
    assert safe_csv_cell("=SUM(1,2)") == "'=SUM(1,2)"
    assert safe_csv_cell("plain") == "plain"


def test_additional_deterministic_metrics():
    case = Case()
    assert score_metric("case_insensitive_match", "world", case).score == 1.0
    assert score_metric("keyword_presence", "red and blue", case, {"keywords": ["red", "blue"]}).score == 1.0
    assert score_metric("keyword_presence", "red", case).status == "unavailable"
    assert score_metric("forbidden_content", "safe text", case, {"phrases": ["secret"]}).score == 1.0
    assert score_metric("length_constraint", "abcd", case, {"min_chars": 2, "max_chars": 5}).score == 1.0
    assert score_metric("required_field_completeness", '{"a":1}', case, {"fields": ["a", "b"]}).score == 0.5
    assert score_metric("token_precision", "red green", case).score == 0.5
    assert score_metric("token_recall", "red green", case).score == 0.5
    assert score_metric("rouge_l", "red green", case).score == 0.5
    assert score_metric("regex_match", "Invoice INV-1", case, {"pattern": r"INV-\d+"}).score == 1.0
    case.expected_output = "100"
    assert score_metric("numeric_tolerance", "100.1", case, {"absolute_tolerance": 0.2}).score == 1.0


def test_retrieval_metrics_require_labels():
    case = Case()
    case.retrieved_context = [
        {"document_id": "noise", "text": "No answer"},
        {"document_id": "doc-a", "text": "Relevant A"},
        {"document_id": "doc-b", "text": "Relevant B"},
    ]
    case.relevant_document_ids = ["doc-a", "doc-b"]
    assert score_metric("precision_at_k", "", case, {"k": 3}).score == pytest.approx(2 / 3)
    assert score_metric("recall_at_k", "", case, {"k": 3}).score == 1.0
    assert score_metric("mrr", "", case, {"k": 3}).score == 0.5
    assert score_metric("ndcg", "", case, {"k": 3}).score == pytest.approx(0.6934, abs=0.001)
    case.relevant_document_ids = None
    assert score_metric("precision_at_k", "", case).status == "unavailable"


def test_retrieval_trace_import():
    raw = b'{"case_key":"q1","user_input":"Question","retrieved_context":[{"document_id":"d1","text":"Answer"}],"relevant_document_ids":["d1"]}\n'
    cases, _ = parse_cases(raw, "trace.jsonl")
    assert cases[0]["retrieved_context"][0]["document_id"] == "d1"
    case = type("Case", (), {**cases[0], "expected_output": None, "reference_answer": None})()
    assert render("Context: {{retrieved_context}}", case) == "Context: [d1] Answer"
