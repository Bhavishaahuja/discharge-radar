# Readmission risk score: who gets a follow-up call first

**Question it answers:** on the day a patient goes home, how likely are they to be back in the hospital
(unplanned) within 30 days? The care-transitions team uses the score to order its call list.

**Data:** 3,101 discharges before 2024-01-01 to train (95 readmissions),
1,116 discharges from 2024-01-01 on to test (35 readmissions, a
3.1% base rate). Training on the past and testing on the most recent period mirrors
how the score would actually be used. Only information available at discharge is used.

**Model:** gradient-boosted trees (clearly more accurate: the 95% bootstrap interval of the AUC gain, [0.004, 0.064], excludes zero).

| | Logistic regression | Gradient-boosted trees |
|---|---|---|
| AUC (0.5 = coin flip, 1.0 = perfect) | 0.822 | 0.855 |
| Average precision (base rate = 0.031) | 0.118 | 0.118 |

## The tradeoff, in plain words

![Confusion matrix](confusion_matrix.png)

Say the team has time to call **20% of discharged patients** (223 calls in the test period)
and calls the highest scores first:

- **27 of the 35 patients who were readmitted got a call** (77%). Calling at random
  would reach about 20%, so the score finds **3.9× as many** at-risk patients for the same effort.
- **8 readmitted patients were not called.** These are the misses. To catch more, the list has to grow.
- **196 calls went to patients who did not come back.** That is the price of the catches: about
  **8 calls for every readmission reached**. Those calls are not wasted (they still check
  medications and book follow-up), but they are time.
- **885 patients were correctly left off the list.**

The threshold is a staffing decision, not a modeling one. More calls catch more readmissions, at a falling rate:

| Share called | Calls | Readmissions reached | Share of calls that reach a future readmission |
|---|---|---|---|
| 5% | 56 | 8 of 35 (23%) | 14.3% |
| 10% | 112 | 14 of 35 (40%) | 12.5% |
| 20% | 223 | 27 of 35 (77%) | 12.1% |
| 30% | 335 | 31 of 35 (89%) | 9.3% |
| 40% | 446 | 34 of 35 (97%) | 7.6% |
| 50% | 558 | 34 of 35 (97%) | 6.1% |
| 75% | 837 | 34 of 35 (97%) | 4.1% |
| 100% | 1,116 | 35 of 35 (100%) | 3.1% |

![Capacity curve](capacity_curve.png)

## What pushes risk up (logistic model)

- **Condition group: Cardiac surgery (valve)** (odds × 42.72)
- **Condition group: Acute MI** (odds × 4.13)
- **Condition group: COVID-19** (odds × 2.56)
- **Has heart failure** (odds × 2.51)
- **ICU stay** (odds × 2.47)
- **Payer type: Medicare** (odds × 1.66)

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

The 20% call list reaches 77% of all 35 test readmissions (95% CI 63% to 89%). 7 groups have at least 10 readmissions, enough to judge. The score under-reaches **sex Male** and **age band 80+**, by 38 and 33 points of recall. These gaps are large, but each rests on a handful of patients: they would show up by chance less than 5% of the time for one group, yet with this many groups tested at least one gap this size is not surprising (none survives a Holm correction). Treat them as leads to re-test on real data, not as proof of bias. Smaller shortfalls for race white (11 points) and payer Medicare (4 points) are within noise. 

- **Sex: Male.** 13 of 21 readmissions called (62%, CI 43% to 81%) vs 100% for everyone else; Fisher p = 0.012, 0.08 after Holm.
- **Age band: 80+.** 8 of 14 readmissions called (57%, CI 29% to 79%) vs 90% for everyone else; Fisher p = 0.039, 0.19 after Holm. The list already calls 37% of this group, more than its share, so the gap is not about coverage: the score ranks patients poorly within the group (AUC 0.679 vs 0.855 overall).

8 smaller groups have 1 to 9 readmissions each (lowest: payer Dual eligible, 4 of 6, CI 33% to 100%); their intervals are too wide to show a gap or rule one out. 4 groups had no readmissions in the test period (payer Medicaid, payer Uninsured, race native, race other), so recall cannot be measured for them.

| Group | Discharges | Readmissions | Share called | Recall (95% CI) | Precision | AUC |
|---|---|---|---|---|---|---|
| Overall: All test discharges | 1,116 | 35 | 20% | 77% (63%–89%) | 12% | 0.855 |
| Payer: Commercial | 200 | 4 | 8% | 100% (51%–100%)* | 24% | too few |
| Payer: Dual eligible | 138 | 6 | 24% | 67% (33%–100%) | 12% | too few |
| Payer: Medicaid | 70 | 0 | 1% | – | 0% | too few |
| Payer: Medicare | 676 | 25 | 25% | 76% (60%–92%) | 11% | 0.814 |
| Payer: Uninsured | 32 | 0 | 6% | – | 0% | too few |
| Sex: Female | 522 | 14 | 21% | 100% (78%–100%)* | 13% | 0.922 |
| Sex: Male | 594 | 21 | 19% | 62% (43%–81%) | 12% | 0.812 |
| Race: asian | 69 | 1 | 25% | 100% (21%–100%)* | 6% | too few |
| Race: black | 171 | 5 | 21% | 80% (40%–100%) | 11% | too few |
| Race: hawaiian | 23 | 1 | 22% | 100% (21%–100%)* | 20% | too few |
| Race: native | 8 | 0 | 0% | – | – | too few |
| Race: other | 13 | 0 | 23% | – | 0% | too few |
| Race: white | 832 | 28 | 20% | 75% (57%–89%) | 13% | 0.845 |
| Ethnicity: hispanic | 189 | 8 | 18% | 75% (50%–100%) | 18% | too few |
| Ethnicity: nonhispanic | 927 | 27 | 20% | 78% (59%–93%) | 11% | 0.847 |
| Age band: 18-44 | 100 | 1 | 4% | 100% (21%–100%)* | 25% | too few |
| Age band: 45-64 | 354 | 9 | 15% | 100% (70%–100%)* | 17% | too few |
| Age band: 65-79 | 399 | 11 | 17% | 82% (55%–100%) | 13% | 0.827 |
| Age band: 80+ | 263 | 14 | 37% | 57% (29%–79%) | 8% | 0.679 |

\* Every (or no) readmission in the group was called, so the bootstrap interval collapses to a single point;
the Wilson interval is shown instead. Group labels for race and ethnicity are as Synthea records them.

## Limits

- Synthea data: readmissions are rarer than in real hospitals, so absolute probabilities are low and the
  test set has few positive cases. Expect wide uncertainty around these numbers.
- The score ranks patients; it is not a calibrated probability for an individual.
- Fairness was checked on the test period across payer, sex, race, ethnicity and age band (see
  "Fairness check" above). With 35 test readmissions most subgroup gaps cannot be told
  apart from noise, and small groups cannot be judged at all; re-run the audit on real hospital data,
  with more readmissions, before use.
  Language is not in the Synthea data and could not be checked.
