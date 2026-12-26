# Metric methodology

Every metric result records its ID, version, status, score, explanation and evaluation duration. Scores range from 0 to 1 and higher is better. Missing reference fields or required configuration yield `unavailable` with a null score; malformed configuration or evaluator failures yield `error` with a null score. Aggregate means exclude unavailable and error values and show their denominator. Automatic metrics never overwrite human review records.

| Metric | Method | Useful for | Main limitation |
| --- | --- | --- | --- |
| `exact_match` | Unicode string equality | Strict fixed outputs | Formatting differences count as failures. |
| `normalized_exact_match` | Collapse whitespace and Unicode case-fold before equality | Loose labels | Can hide meaningful capitalization. |
| `case_insensitive_match` | Unicode case-fold before equality | Labels with variable case | Whitespace remains significant. |
| `json_validity` | Parse complete output as JSON | Structured response syntax | Valid JSON can contain wrong facts. |
| `json_schema` | Draft 2020-12 validation of parsed JSON | Structured contract compliance | A schema only checks stated constraints. External references are disallowed. |
| `required_field_completeness` | Fraction of configured top-level fields present and non-null | Extraction completeness | Does not check field values. |
| `numeric_tolerance` | Absolute numeric difference within tolerance | Numeric answers | Parsing and scale must fit the task. |
| `length_constraint` | Inclusive character count limits | Format limits | No quality judgment. |
| `keyword_presence` | Every configured literal phrase occurs, ignoring case | Required wording | Substrings can match out of context. |
| `forbidden_content` | No configured literal phrase occurs, ignoring case | Disallowed wording | Literal matching misses paraphrases. |
| `regex_match` | Search configured pattern with 50 ms timeout | Structured text patterns | Regex syntax may match unintended text; timeouts produce errors. |
| `token_precision` | Multiset token overlap / output tokens | Concision relative to reference | Whitespace tokens are lexical only. |
| `token_recall` | Multiset token overlap / reference tokens | Coverage relative to reference | Whitespace tokens are lexical only. |
| `token_f1` | Harmonic mean of token precision and recall | Balanced lexical overlap | Paraphrases may score low. |
| `rouge_l` | Longest common token subsequence F1 | Sequence overlap | Limited to 256 tokens per text; does not verify facts. |
| `precision_at_k` | Relevant retrieved document count / K | Labelled retrieval traces | Requires relevance labels; short result lists are penalized. |
| `recall_at_k` | Distinct relevant IDs retrieved / all relevant IDs | Labelled retrieval traces | Requires complete relevance labels. |
| `mrr` | Reciprocal rank of first relevant hit | Ranking quality | Ignores later relevant hits. |
| `ndcg` | Binary relevance DCG / ideal DCG | Ranking quality | Treats relevance as binary. |

Metrics requiring settings read them from `metric_configs` in the experiment. Example:

```json
{
  "json_schema": {"schema": {"type": "object", "required": ["name"]}},
  "required_field_completeness": {"fields": ["name", "amount"]},
  "numeric_tolerance": {"absolute_tolerance": 0.05},
  "length_constraint": {"min_chars": 1, "max_chars": 500},
  "keyword_presence": {"keywords": ["source"]},
  "forbidden_content": {"phrases": ["placeholder"]},
  "regex_match": {"pattern": "INV-[0-9]+"},
  "precision_at_k": {"k": 5},
  "recall_at_k": {"k": 5},
  "mrr": {"k": 5},
  "ndcg": {"k": 5}
}
```

Provider latency is measured around the HTTP request. Provider token counts are labelled `provider`; no estimated counts or costs are fabricated. P95 comparison latency uses a nearest-rank percentile over successful responses and must be interpreted with the reported sample count. Retrieval metrics require uploaded passage IDs and relevance labels. Missing labels yield unavailable scores. They measure retrieval ranking, not whether the generated answer is faithful. Lexical or semantic similarity is not a factual correctness assessment.
