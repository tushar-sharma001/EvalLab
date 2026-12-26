from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import time
from dataclasses import dataclass

from jsonschema import Draft202012Validator, ValidationError

METRICS = {
    "exact_match": {"description": "Exact output equality", "requires": ["expected_output"]},
    "normalized_exact_match": {"description": "Whitespace-normalized, case-folded equality", "requires": ["expected_output"]},
    "json_validity": {"description": "Output parses as JSON", "requires": []},
    "json_schema": {"description": "Output conforms to a supplied JSON Schema", "requires": ["schema"]},
    "token_f1": {"description": "Token overlap F1; lexical similarity, not factual correctness", "requires": ["reference_answer"]},
}
VARIABLE = re.compile(r"{{\s*([a-z_][a-z0-9_]*)\s*}}")
ALLOWED_VARIABLES = {"user_input", "expected_output", "reference_answer"}


def parse_cases(raw: bytes, filename: str) -> tuple[list[dict], str]:
    try:
        decoded = raw.decode("utf-8-sig")
        if filename.lower().endswith(".csv"):
            items = list(csv.DictReader(io.StringIO(decoded)))
        elif filename.lower().endswith(".jsonl"):
            items = [json.loads(line) for line in decoded.splitlines() if line.strip()]
        elif filename.lower().endswith(".json"):
            items = json.loads(decoded)
        else:
            raise ValueError("Use CSV, JSON, or JSONL")
    except (UnicodeError, csv.Error, json.JSONDecodeError) as exc:
        raise ValueError(f"Invalid dataset: {exc}") from exc
    if not isinstance(items, list) or not items:
        raise ValueError("Dataset must be a non-empty list of cases")
    cases = []
    seen = set()
    for position, item in enumerate(items, start=1):
        if not isinstance(item, dict):
            raise ValueError(f"Case {position} must be an object")
        key = str(item.get("case_key") or item.get("id") or position).strip()
        user_input = item.get("user_input")
        if not key or key in seen:
            raise ValueError(f"Duplicate or empty case ID at row {position}")
        if not isinstance(user_input, str) or not user_input.strip() or len(user_input) > 20_000:
            raise ValueError(f"Case {key} needs user_input of at most 20,000 characters")
        seen.add(key)
        cases.append({
            "case_key": key,
            "user_input": user_input,
            "expected_output": _optional_text(item.get("expected_output")),
            "reference_answer": _optional_text(item.get("reference_answer")),
            "metadata_json": item.get("metadata") if isinstance(item.get("metadata"), dict) else {},
        })
    canonical = json.dumps(cases, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
    return cases, hashlib.sha256(canonical).hexdigest()


def _optional_text(value):
    if value is None:
        return None
    if not isinstance(value, str) or len(value) > 20_000:
        raise ValueError("Expected and reference answers must be strings of at most 20,000 characters")
    return value


def validate_template(template: str) -> None:
    if len(template) > 20_000:
        raise ValueError("Prompt template exceeds 20,000 characters")
    unknown = set(VARIABLE.findall(template)) - ALLOWED_VARIABLES
    if unknown:
        raise ValueError(f"Unknown template variables: {', '.join(sorted(unknown))}")
    if template.count("{{") != len(VARIABLE.findall(template)):
        raise ValueError("Malformed prompt variable")


def render(template: str, case) -> str:
    values = {name: getattr(case, name) or "" for name in ALLOWED_VARIABLES}
    return VARIABLE.sub(lambda match: values[match.group(1)], template)


@dataclass(frozen=True)
class MetricScore:
    metric_id: str
    status: str
    score: float | None
    explanation: str | None
    duration_ms: float
    version: str = "1.0.0"


def score_metric(metric_id: str, actual: str, case, config: dict | None = None) -> MetricScore:
    started = time.perf_counter()
    config = config or {}
    status = "scored"
    value = None
    explanation = None
    try:
        if metric_id == "exact_match":
            if case.expected_output is None:
                status, explanation = "unavailable", "expected_output is missing"
            else:
                value = float(actual == case.expected_output)
        elif metric_id == "normalized_exact_match":
            if case.expected_output is None:
                status, explanation = "unavailable", "expected_output is missing"
            else:
                def normalize(s):
                    return " ".join(s.casefold().split())
                value = float(normalize(actual) == normalize(case.expected_output))
        elif metric_id == "json_validity":
            try:
                json.loads(actual)
                value = 1.0
            except json.JSONDecodeError as exc:
                value, explanation = 0.0, str(exc)
        elif metric_id == "json_schema":
            schema = config.get("schema")
            if schema is None:
                status, explanation = "unavailable", "schema configuration is missing"
            else:
                validate_schema(schema)
                try:
                    Draft202012Validator(schema).validate(json.loads(actual))
                    value = 1.0
                except (json.JSONDecodeError, ValidationError) as exc:
                    value, explanation = 0.0, str(exc)[:500]
        elif metric_id == "token_f1":
            if case.reference_answer is None:
                status, explanation = "unavailable", "reference_answer is missing"
            else:
                reference = case.reference_answer.casefold().split()
                output = actual.casefold().split()
                if not reference and not output:
                    value = 1.0
                elif not reference or not output:
                    value = 0.0
                else:
                    from collections import Counter
                    overlap = sum((Counter(reference) & Counter(output)).values())
                    precision, recall = overlap / len(output), overlap / len(reference)
                    value = 2 * precision * recall / (precision + recall) if overlap else 0.0
        else:
            raise ValueError(f"Unsupported metric {metric_id}")
    except Exception as exc:
        status, value, explanation = "error", None, str(exc)[:500]
    return MetricScore(metric_id, status, value, explanation, (time.perf_counter() - started) * 1000)


def validate_schema(schema: dict) -> None:
    Draft202012Validator.check_schema(schema)

    def walk(value):
        if isinstance(value, dict):
            reference = value.get("$ref")
            if reference is not None and (not isinstance(reference, str) or not reference.startswith("#/")):
                raise ValueError("Only internal JSON Schema references are allowed")
            for nested in value.values():
                walk(nested)
        elif isinstance(value, list):
            for nested in value:
                walk(nested)

    walk(schema)


def safe_csv_cell(value):
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value
