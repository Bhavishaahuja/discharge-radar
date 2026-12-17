# Readmission risk score: who gets a follow-up call first

**Question it answers:** on the day a patient goes home, how likely are they to be back in the hospital
(unplanned) within 30 days? The care-transitions team uses the score to order its call list.

**Data:** 3,025 discharges before 2024-01-01 to train (74 readmissions),
1,035 discharges from 2024-01-01 on to test (36 readmissions, a
3.5% base rate). Training on the past and testing on the most recent period mirrors
how the score would actually be used. Only information available at discharge is used.

**Model:** logistic regression. Gradient-boosted trees did not beat it (AUC gain -0.003, 95% interval -0.045 to +0.027).

*Selection rule, fixed before looking at the test set:* keep logistic regression, whose every weight can be explained to a nurse manager, unless gradient-boosted trees beat it by at least 0.02 AUC on the test set **and** the 95% bootstrap interval of that gain excludes zero.

| | Logistic regression | Gradient-boosted trees |
|---|---|---|
| AUC (0.5 = coin flip, 1.0 = perfect) | 0.879 | 0.876 |
| Average precision (base rate = 0.035) | 0.163 | 0.252 |

## The tradeoff, in plain words

![Confusion matrix](confusion_matrix.png)

Say the team has time to call **20% of discharged patients** (207 calls in the test period)
and calls the highest scores first:

- **29 of the 36 patients who were readmitted got a call** (81%). Calling at random
  would reach about 20%, so the score finds **4.0× as many** at-risk patients for the same effort.
- **7 readmitted patients were not called.** These are the misses. To catch more, the list has to grow.
- **178 calls went to patients who did not come back.** That is the price of the catches: about
  **7 calls for every readmission reached**. Those calls are not wasted (they still check
  medications and book follow-up), but they are time.
- **821 patients were correctly left off the list.**

The threshold is a staffing decision, not a modeling one. More calls catch more readmissions, at a falling rate:

| Share called | Calls | Readmissions reached | Share of calls that reach a future readmission |
|---|---|---|---|
| 5% | 52 | 8 of 36 (22%) | 15.4% |
| 10% | 104 | 17 of 36 (47%) | 16.3% |
| 20% | 207 | 29 of 36 (81%) | 14.0% |
| 30% | 310 | 35 of 36 (97%) | 11.3% |
| 40% | 414 | 35 of 36 (97%) | 8.5% |
| 50% | 518 | 35 of 36 (97%) | 6.8% |
| 75% | 776 | 35 of 36 (97%) | 4.5% |
| 100% | 1,035 | 36 of 36 (100%) | 3.5% |

![Capacity curve](capacity_curve.png)

## What pushes risk up (logistic model)

- **Condition group: Cardiac surgery (valve)** (odds × 10.72)
- **Condition group: COPD** (odds × 7.46)
- **Has heart failure** (odds × 4.06)
- **Condition group: Acute MI** (odds × 3.15)
- **Payer type: Uninsured** (odds × 2.40)
- **Condition group: Cardiac surgery (CABG)** (odds × 1.74)

Odds ratios for numeric features are per one standard deviation. Categories are one-hot encoded with
regularization (no single reference group), so read their ratios as relative to an average discharge.
The valve-surgery weight is large because the much bigger CABG surgery group almost never readmits.

## Fairness check

![Recall by subgroup](fairness_recall.png)

Does the call list reach readmitted patients equally across groups? For each group: how many of its
readmitted patients landed in the top 20% (recall), with a 95% bootstrap interval.
Race and ethnicity are not model inputs; they were joined on only for this check. Payer and sex are inputs.
"Within noise" is judged by Fisher's exact test of the group's recall against everyone else's, corrected
(Holm) for the number of groups tested. Full table: `fairness.csv`.

The 20% call list reaches 81% of all 36 test readmissions (95% CI 67% to 92%). 7 groups have at least 10 readmissions, enough to judge. None of them is reached noticeably less often than everyone else. Smaller shortfalls for sex Male (21 points), age band 45-64 (15 points) and ethnicity nonhispanic (9 points) are within noise. 8 smaller groups have 1 to 9 readmissions each (lowest: payer Medicaid, 0 of 1, CI 0% to 79%); their intervals are too wide to show a gap or rule one out. 4 groups had no readmissions in the test period (payer Uninsured, race native, race other, age band 18-44), so recall cannot be measured for them.

| Group | Discharges | Readmissions | Share called | Recall (95% CI) | Precision | AUC |
|---|---|---|---|---|---|---|
| Overall: All test discharges | 1,035 | 36 | 20% | 81% (67%–92%) | 14% | 0.879 |
| Payer: Commercial | 197 | 4 | 6% | 100% (51%–100%)* | 36% | too few |
| Payer: Dual eligible | 123 | 5 | 28% | 80% (40%–100%) | 11% | too few |
| Payer: Medicaid | 68 | 1 | 2% | 0% (0%–79%)* | 0% | too few |
| Payer: Medicare | 617 | 26 | 25% | 81% (65%–92%) | 13% | 0.854 |
| Payer: Uninsured | 30 | 0 | 10% | – | 0% | too few |
| Sex: Female | 520 | 20 | 22% | 90% (75%–100%) | 16% | 0.889 |
| Sex: Male | 515 | 16 | 18% | 69% (44%–88%) | 12% | 0.857 |
| Race: asian | 83 | 2 | 26% | 50% (0%–100%) | 4% | too few |
| Race: black | 162 | 6 | 17% | 100% (61%–100%)* | 21% | too few |
| Race: hawaiian | 12 | 1 | 25% | 0% (0%–79%)* | 0% | too few |
| Race: native | 4 | 0 | 25% | – | 0% | too few |
| Race: other | 9 | 0 | 11% | – | 0% | too few |
| Race: white | 765 | 27 | 20% | 82% (67%–96%) | 14% | 0.886 |
| Ethnicity: hispanic | 195 | 8 | 24% | 88% (62%–100%) | 15% | too few |
| Ethnicity: nonhispanic | 840 | 28 | 19% | 79% (61%–93%) | 14% | 0.879 |
| Age band: 18-44 | 97 | 0 | 0% | – | – | too few |
| Age band: 45-64 | 337 | 10 | 13% | 70% (40%–100%) | 16% | 0.881 |
| Age band: 65-79 | 381 | 8 | 16% | 88% (62%–100%) | 12% | too few |
| Age band: 80+ | 220 | 18 | 47% | 83% (67%–100%) | 15% | 0.725 |

\* Every (or no) readmission in the group was called, so the bootstrap interval collapses to a single point;
the Wilson interval is shown instead. Group labels for race and ethnicity are as Synthea records them.

## Limits

- Synthea data: readmissions are rarer than in real hospitals, so absolute probabilities are low and the
  test set has few positive cases. Expect wide uncertainty around these numbers.
- The score ranks patients; it is not a calibrated probability for an individual.
- Fairness was checked on the test period across payer, sex, race, ethnicity and age band (see
  "Fairness check" above). With 36 test readmissions most subgroup gaps cannot be told
  apart from noise, and small groups cannot be judged at all; re-run the audit on real hospital data,
  with more readmissions, before use.
  Language is not in the Synthea data and could not be checked.
