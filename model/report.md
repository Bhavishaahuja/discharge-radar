# Readmission risk score: who gets a follow-up call first

**Question it answers:** on the day a patient goes home, how likely are they to be back in the hospital
(unplanned) within 30 days? The care-transitions team uses the score to order its call list.

**Data:** 3,084 discharges before 2024-01-01 to train (91 readmissions),
1,105 discharges from 2024-01-01 on to test (36 readmissions, a
3.3% base rate). Training on the past and testing on the most recent period mirrors
how the score would actually be used. Only information available at discharge is used.

**Model:** logistic regression. Gradient-boosted trees scored a little higher, but the 95% bootstrap interval for the difference in AUC (-0.006 to 0.063) includes zero, so the gain may be noise. Logistic regression wins the tie because every weight can be explained to a nurse manager.

| | Logistic regression | Gradient-boosted trees |
|---|---|---|
| AUC (0.5 = coin flip, 1.0 = perfect) | 0.827 | 0.857 |
| Average precision (base rate = 0.033) | 0.124 | 0.125 |

## The tradeoff, in plain words

![Confusion matrix](confusion_matrix.png)

Say the team has time to call **20% of discharged patients** (221 calls in the test period)
and calls the highest scores first:

- **24 of the 36 patients who were readmitted got a call** (67%). Calling at random
  would reach about 20%, so the score finds **3.3× as many** at-risk patients for the same effort.
- **12 readmitted patients were not called.** These are the misses. To catch more, the list has to grow.
- **197 calls went to patients who did not come back.** That is the price of the catches: about
  **9 calls for every readmission reached**. Those calls are not wasted (they still check
  medications and book follow-up), but they are time.
- **872 patients were correctly left off the list.**

The threshold is a staffing decision, not a modeling one. More calls catch more readmissions, at a falling rate:

| Share called | Calls | Readmissions reached | Share of calls that reach a future readmission |
|---|---|---|---|
| 5% | 55 | 4 of 36 (11%) | 7.3% |
| 10% | 110 | 9 of 36 (25%) | 8.2% |
| 20% | 221 | 24 of 36 (67%) | 10.9% |
| 30% | 332 | 31 of 36 (86%) | 9.3% |
| 40% | 442 | 34 of 36 (94%) | 7.7% |
| 50% | 552 | 35 of 36 (97%) | 6.3% |
| 75% | 829 | 35 of 36 (97%) | 4.2% |
| 100% | 1,105 | 36 of 36 (100%) | 3.3% |

![Capacity curve](capacity_curve.png)

## What pushes risk up (logistic model)

- **Condition group: Cardiac surgery (valve)** (odds × 44.87)
- **Condition group: Acute MI** (odds × 4.43)
- **Has heart failure** (odds × 3.01)
- **Condition group: COVID-19** (odds × 2.43)
- **ICU stay** (odds × 2.22)
- **Payer type: Medicare** (odds × 1.58)

Odds ratios for numeric features are per one standard deviation. Categories are one-hot encoded with
regularization (no single reference group), so read their ratios as relative to an average discharge.
The valve-surgery weight is large because the much bigger CABG surgery group almost never readmits.

## Limits

- Synthea data: readmissions are rarer than in real hospitals, so absolute probabilities are low and the
  test set has few positive cases. Expect wide uncertainty around these numbers.
- The score ranks patients; it is not a calibrated probability for an individual.
- It has not been checked for fairness across race, payer or language. That check is required before use.
