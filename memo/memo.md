# Memo

**To:** Director of Quality, Northfield Prairie Health System *(fictional)*
**From:** Bhavisha Ahuja, Quality Analytics
**Date:** December 17, 2026
**Re:** 30-day readmissions: three findings and what to do about each

**Bottom line:** Readmissions are concentrated in two cardiac groups that a short call list can reach. But our
numbers are too low to be believed yet, and we cannot claim that follow-up visits prevent readmissions.
Fix the data first, then run the call program as a measured test.

*Basis: 4,060 adult index discharges, 2017-2026, 110 unplanned 30-day readmissions (2.7%), counted with CMS
planned-readmission rules. Synthetic EHR data (Synthea), benchmarked against CMS Care Compare FY2026.*

---

### 1. Our readmission rates are too low to be real. Do not report them yet.

Our heart failure rate for patients 65+ is **6.1%**. The national median across CMS hospitals is **19.3%**, the
Illinois median **20.2%**, and *no* hospital in the CMS file is as low as we are. Heart attack (2.4% vs 13.3%)
and bypass surgery (0.5% vs 10.5%) look the same. This gap is a capture problem, not a quality story: the record
is missing readmissions, most likely those to other hospitals.

**Action:** Hold external reporting. Reconcile one quarter of discharges against payer claims and the regional
health information exchange to measure how many readmissions we miss, then add that feed to the pipeline.

### 2. Two cardiac groups drive the problem, and a risk score reaches them.

Heart failure and valve surgery are **29% of discharges but 75% of readmissions (83 of 110) and 75% of
readmission cost ($1.81M of $2.41M)**. Valve surgery readmits at 8.6% and heart failure at 6.1%. Cardiology is
the only department above its expected rate (1.37× expected, outside the range chance would explain). A simple risk score, tested on
2024-2026 discharges, put **81% of readmitted patients in the top 20% of the call list**, 4.0× better than calling
at random. The price is about 7 calls for each readmission reached.

**Action:** Start a cardiology transitions program: a nurse call within 48 hours for the top 20% of risk scores,
plus a scheduled 7-day visit for every heart failure and valve patient. At current volume that is about 70 calls
and 110 visits a year: one nurse, a few hours a week.

### 3. Follow-up is uneven, and the data cannot show it works.

Only **24% of discharges in 2025 had a visit within 7 days**: 29% for Medicare, but 17% for Medicaid and
10% for commercial patients. Patients who *were* seen early readmit *more* often (8.5% vs 0.7%). Early visits do not
cause readmissions. They go to the sickest patients, so a simple before/after comparison will mislead us.

**Action:** Roll the call program out in alternating weeks for the first quarter and compare readmission rates
between call weeks and no-call weeks. Separately, close the 7-day follow-up gap for Medicaid and commercial
patients through the scheduling desk. That gap is worth fixing whether or not it moves readmissions.

---

*Methods, SQL and the model are in the repository: `sql/views/`, `model/report.md`, `docs/data_dictionary.md`.*
