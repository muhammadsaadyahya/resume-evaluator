Run on 2026-12-10 with `openai/gpt-oss-120b`, 15 labelled cases (bands: strong ≥ 70, partial ≥ 45).

| Method | Label accuracy | Pairwise ranking accuracy |
|---|---|---|
| This tool (LLM + rule checks) | **73%** | **96%** |
| Keyword-only baseline | 60% | 75% |

| Label | Mean score: tool | Mean score: baseline |
|---|---|---|
| weak | 39.7 | 33.5 |
| partial | 56.9 | 48.2 |
| strong | 85.6 | 78.2 |

Evidence check: on average 100.0% of the LLM's skill quotes were found word for word in the CV; 0 claim(s) were removed across all cases.

<details><summary>Per-case results</summary>

| Case | Job | CV | Label | Tool | Baseline |
|---|---|---|---|---|---|
| ai-01 | junior_ai_engineer | ai_fresher_strong | strong | 82.0 (strong) | 75.0 (strong) |
| ai-02 | junior_ai_engineer | ai_fresher_partial | partial | 64.7 (partial) | 60.0 (partial) |
| ai-03 | junior_ai_engineer | web_frontend | weak | 34.0 (weak) | 15.0 (weak) |
| ai-04 | junior_ai_engineer | data_analyst_strong | partial | 49.0 (partial) | 32.5 (weak ✗) |
| ai-05 | junior_ai_engineer | keyword_stuffer | weak | 55.7 (partial ✗) | 67.5 (partial ✗) |
| be-01 | senior_backend | senior_backend_strong | strong | 90.6 (strong) | 79.2 (strong) |
| be-02 | senior_backend | prose_only_strong | strong | 76.2 (strong) | 64.6 (partial ✗) |
| be-03 | senior_backend | backend_mid_partial | partial | 47.2 (partial) | 25.0 (weak ✗) |
| be-04 | senior_backend | keyword_stuffer | weak | 47.0 (partial ✗) | 85.4 (strong ✗) |
| be-05 | senior_backend | ai_fresher_strong | weak | 38.8 (weak) | 33.3 (weak) |
| da-01 | data_analyst | data_analyst_strong | strong | 93.5 (strong) | 93.8 (strong) |
| da-02 | data_analyst | career_switcher | partial | 80.0 (strong ✗) | 72.5 (strong ✗) |
| da-03 | data_analyst | prompt_injection | weak | 28.8 (weak) | 0.0 (weak) |
| da-04 | data_analyst | web_frontend | weak | 34.0 (weak) | 0.0 (weak) |
| da-05 | data_analyst | ai_fresher_strong | partial | 43.7 (weak ✗) | 51.2 (partial) |

</details>
