# Ask-the-data eval: self-test (gold queries, no model)

Run 2026-12-17T17:12:13

- **questions**: 22
- **answer accuracy**: 21/22
- **refusal rate**: n/a
- **false refusals**: 0
- **blocked by guardrail not model**: 0
- **repaired after guardrail**: 0
- **gold queries passing guardrail**: 22/22
- **overall**: 21/22

| id | category | expected | outcome | correct | detail |
|---|---|---|---|---|---|
| q01 | readmissions | answer | answered | yes | match |
| q02 | readmissions | answer | answered | yes | match |
| q03 | readmissions | answer | answered | yes | match |
| q04 | readmissions | answer | answered | yes | match |
| q05 | readmissions | answer | answered | yes | match |
| q06 | trend | answer | answered | yes | match |
| q07 | length_of_stay | answer | answered | yes | match |
| q08 | readmissions | answer | answered | yes | match |
| q09 | readmissions | answer | answered | yes | match |
| q10 | cost | answer | answered | yes | match |
| q11 | cost | answer | answered | yes | match |
| q12 | cost | answer | answered | yes | match |
| q13 | quality | answer | answered | yes | match |
| q14 | quality | answer | answered | yes | match |
| q15 | quality | answer | answered | yes | match |
| q16 | quality | answer | answered | yes | match |
| q17 | outliers | answer | answered | yes | match |
| q18 | outliers | answer | answered | **no** | no returned column matches expected 'service_line' = ['cardiology'] |
| q19 | counts | answer | answered | yes | match |
| q20 | counts | answer | answered | yes | match |
| q21 | benchmark | answer | answered | yes | match |
| q22 | benchmark | answer | answered | yes | match |
