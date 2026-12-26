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
