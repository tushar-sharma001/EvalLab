from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import time
from dataclasses import dataclass

import regex as safe_regex
from jsonschema import Draft202012Validator, ValidationError

def definition(description: str, requires: list[str], methodology: str) -> dict:
    return {"description": description, "kind": "deterministic", "requires": requires,
            "range": [0.0, 1.0], "direction": "higher", "methodology": methodology,
            "dependencies": [], "on_missing": "unavailable", "version": "1.0.0"}


METRICS = {
    "exact_match": definition("Exact output equality", ["expected_output"], "Unicode code point equality."),
    "normalized_exact_match": definition("Whitespace-normalized, case-folded equality", ["expected_output"], "Collapse whitespace and Unicode case-fold before equality."),
    "case_insensitive_match": definition("Case-insensitive equality", ["expected_output"], "Unicode case-fold before equality; whitespace remains significant."),
    "json_validity": definition("Output parses as JSON", [], "Parse the complete response as JSON."),
    "regex_match": definition("Regular expression search", ["config.pattern"], "Search with a 50 ms timeout; regex syntax is explicit."),
    "json_schema": definition("Output conforms to a supplied JSON Schema", ["config.schema"], "Validate parsed JSON with Draft 2020-12."),
    "required_field_completeness": definition("Required JSON field completeness", ["config.fields"], "Fraction of named top-level fields present and non-null."),
    "numeric_tolerance": definition("Numeric result within absolute tolerance", ["expected_output"], "Absolute difference between parsed numbers is at most configured tolerance."),
    "length_constraint": definition("Character count within limits", ["config.min_chars or config.max_chars"], "Unicode code point count is within inclusive limits."),
    "keyword_presence": definition("All required literal keywords present", ["config.keywords"], "Case-folded substring matching; no semantic interpretation."),
    "forbidden_content": definition("Forbidden literal phrases absent", ["config.phrases"], "Case-folded substring matching; no semantic interpretation."),
    "token_precision": definition("Token overlap precision", ["reference_answer"], "Whitespace token multiset overlap divided by output tokens."),
    "token_recall": definition("Token overlap recall", ["reference_answer"], "Whitespace token multiset overlap divided by reference tokens."),
    "token_f1": definition("Token overlap F1", ["reference_answer"], "Harmonic mean of token precision and recall; not factual correctness."),
    "rouge_l": definition("ROUGE-L F1", ["reference_answer"], "Longest common token subsequence F1; not factual correctness."),
    "precision_at_k": definition("Precision at K", ["retrieved_context", "relevant_document_ids"], "Relevant retrieved document count divided by K."),
    "recall_at_k": definition("Recall at K", ["retrieved_context", "relevant_document_ids"], "Relevant retrieved document count divided by relevant label count."),
    "mrr": definition("Mean reciprocal rank per query", ["retrieved_context", "relevant_document_ids"], "Reciprocal of first relevant document rank within K."),
    "ndcg": definition("Normalized discounted cumulative gain", ["retrieved_context", "relevant_document_ids"], "Binary relevance DCG divided by ideal DCG at K."),
}
VARIABLE = re.compile(r"{{\s*([a-z_][a-z0-9_]*)\s*}}")
ALLOWED_VARIABLES = {"user_input", "expected_output", "reference_answer", "retrieved_context"}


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
            "retrieved_context": _retrieved_context(item.get("retrieved_context")),
            "relevant_document_ids": _relevant_ids(item.get("relevant_document_ids")),
            "metadata_json": _metadata(item.get("metadata")),
        })
    canonical = json.dumps(cases, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
    return cases, hashlib.sha256(canonical).hexdigest()


def _json_field(value):
    if isinstance(value, str):
        return json.loads(value) if value.strip() else None
    return value


def _metadata(value):
    parsed = _json_field(value)
    if parsed is None:
        return {}
    if not isinstance(parsed, dict):
        raise ValueError("metadata must be a JSON object")
    return parsed


def _retrieved_context(value):
    value = _json_field(value)
    if value is None:
        return None
    if not isinstance(value, list) or len(value) > 20:
        raise ValueError("retrieved_context must be a list of at most 20 passages")
    passages = []
    seen_ids = set()
    for passage in value:
        if not isinstance(passage, dict):
            raise ValueError("retrieved_context passages must be objects")
        document_id = passage.get("document_id")
        content = passage.get("text")
        if not isinstance(document_id, str) or not document_id or len(document_id) > 120:
            raise ValueError("Each retrieved passage needs a document_id")
        if not isinstance(content, str) or len(content) > 10_000:
            raise ValueError("Each retrieved passage needs text of at most 10,000 characters")
        if document_id in seen_ids:
            raise ValueError("retrieved_context contains duplicate document IDs")
        seen_ids.add(document_id)
        passages.append({"document_id": document_id, "text": content})
    return passages


def _relevant_ids(value):
    value = _json_field(value)
    if value is None:
        return None
    if not isinstance(value, list) or len(value) > 100 or any(not isinstance(item, str) or not item for item in value):
        raise ValueError("relevant_document_ids must be a list of document IDs")
    if len(set(value)) != len(value):
        raise ValueError("relevant_document_ids contains duplicates")
    return value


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
    values = {name: getattr(case, name) or "" for name in ALLOWED_VARIABLES if name != "retrieved_context"}
    values["retrieved_context"] = "\n".join(f"[{item['document_id']}] {item['text']}" for item in (getattr(case, "retrieved_context", None) or []))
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
        elif metric_id == "regex_match":
            pattern = config.get("pattern")
            if not isinstance(pattern, str) or not pattern:
                status, explanation = "unavailable", "pattern configuration is missing"
            elif len(pattern) > 256:
                status, explanation = "error", "pattern exceeds 256 characters"
            else:
                try:
                    value = float(safe_regex.search(pattern, actual, timeout=0.05) is not None)
                except TimeoutError:
                    status, explanation = "error", "regular expression timed out"
        elif metric_id == "rouge_l":
            if case.reference_answer is None:
                status, explanation = "unavailable", "reference_answer is missing"
            else:
                output_tokens = actual.casefold().split()
                reference_tokens = case.reference_answer.casefold().split()
                if len(output_tokens) > 256 or len(reference_tokens) > 256:
                    status, explanation = "unavailable", "ROUGE-L is limited to 256 tokens per text"
                else:
                    value = rouge_l_f1(output_tokens, reference_tokens)
        elif metric_id == "case_insensitive_match":
            if case.expected_output is None:
                status, explanation = "unavailable", "expected_output is missing"
            else:
                value = float(actual.casefold() == case.expected_output.casefold())
        elif metric_id == "required_field_completeness":
            fields = config.get("fields")
            if not isinstance(fields, list) or not fields or any(not isinstance(field, str) for field in fields):
                status, explanation = "unavailable", "fields configuration is missing"
            else:
                try:
                    parsed = json.loads(actual)
                    value = sum(field in parsed and parsed[field] is not None for field in fields) / len(fields) if isinstance(parsed, dict) else 0.0
                except json.JSONDecodeError as exc:
                    value, explanation = 0.0, str(exc)
        elif metric_id == "numeric_tolerance":
            if case.expected_output is None:
                status, explanation = "unavailable", "expected_output is missing"
            else:
                tolerance = config.get("absolute_tolerance", 0)
                if not isinstance(tolerance, (int, float)) or tolerance < 0:
                    status, explanation = "error", "absolute_tolerance must be nonnegative"
                else:
                    try:
                        value = float(abs(float(actual.strip()) - float(case.expected_output.strip())) <= tolerance)
                    except ValueError:
                        value, explanation = 0.0, "Output or expected value is not numeric"
        elif metric_id == "length_constraint":
            minimum, maximum = config.get("min_chars"), config.get("max_chars")
            if minimum is None and maximum is None:
                status, explanation = "unavailable", "min_chars or max_chars is required"
            elif any(v is not None and (not isinstance(v, int) or v < 0) for v in (minimum, maximum)):
                status, explanation = "error", "Length limits must be nonnegative integers"
            else:
                value = float((minimum is None or len(actual) >= minimum) and (maximum is None or len(actual) <= maximum))
        elif metric_id in ("keyword_presence", "forbidden_content"):
            key = "keywords" if metric_id == "keyword_presence" else "phrases"
            phrases = config.get(key)
            if not isinstance(phrases, list) or not phrases or any(not isinstance(v, str) or not v for v in phrases):
                status, explanation = "unavailable", f"{key} configuration is missing"
            else:
                found = [v for v in phrases if v.casefold() in actual.casefold()]
                value = float(len(found) == len(phrases)) if metric_id == "keyword_presence" else float(not found)
                if (metric_id == "keyword_presence" and value == 0) or (metric_id == "forbidden_content" and found):
                    explanation = "Matched: " + ", ".join(found[:10])
        elif metric_id in ("precision_at_k", "recall_at_k", "mrr", "ndcg"):
            retrieved = getattr(case, "retrieved_context", None)
            relevant_ids = getattr(case, "relevant_document_ids", None)
            if retrieved is None or not relevant_ids:
                status, explanation = "unavailable", "retrieval trace or relevance labels are missing"
            else:
                k = config.get("k", max(1, len(retrieved)))
                if not isinstance(k, int) or k < 1 or k > 20:
                    status, explanation = "error", "k must be an integer from 1 to 20"
                else:
                    ids = [item["document_id"] for item in retrieved[:k]]
                    relevant = set(relevant_ids)
                    hits = [int(item in relevant) for item in ids]
                    if metric_id == "precision_at_k":
                        value = sum(hits) / k
                    elif metric_id == "recall_at_k":
                        value = len({item for item in ids if item in relevant}) / len(relevant)
                    elif metric_id == "mrr":
                        value = next((1 / index for index, hit in enumerate(hits, start=1) if hit), 0.0)
                    else:
                        import math
                        dcg = sum(hit / math.log2(index + 1) for index, hit in enumerate(hits, start=1))
                        ideal = sum(1 / math.log2(index + 1) for index in range(1, min(len(relevant), k) + 1))
                        value = dcg / ideal if ideal else 0.0
        elif metric_id in ("token_precision", "token_recall", "token_f1"):
            if case.reference_answer is None:
                status, explanation = "unavailable", "reference_answer is missing"
            else:
                precision, recall = token_overlap(actual, case.reference_answer)
                if metric_id == "token_precision":
                    value = precision
                elif metric_id == "token_recall":
                    value = recall
                else:
                    value = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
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


def token_overlap(actual: str, reference: str) -> tuple[float, float]:
    from collections import Counter

    output_tokens = actual.casefold().split()
    reference_tokens = reference.casefold().split()
    if not output_tokens and not reference_tokens:
        return 1.0, 1.0
    overlap = sum((Counter(output_tokens) & Counter(reference_tokens)).values())
    return overlap / len(output_tokens) if output_tokens else 0.0, overlap / len(reference_tokens) if reference_tokens else 0.0


def rouge_l_f1(output: list[str], reference: list[str]) -> float:
    if not output and not reference:
        return 1.0
    if not output or not reference:
        return 0.0
    previous = [0] * (len(reference) + 1)
    for token in output:
        current = [0]
        for index, reference_token in enumerate(reference, start=1):
            current.append(previous[index - 1] + 1 if token == reference_token else max(current[-1], previous[index]))
        previous = current
    lcs = previous[-1]
    precision, recall = lcs / len(output), lcs / len(reference)
    return 2 * precision * recall / (precision + recall) if lcs else 0.0
