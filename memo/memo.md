# Memo

**To:** Director of Quality, Northfield Prairie Health System *(fictional)*
**From:** Bhavisha Ahuja, Quality Analytics
**Date:** December 17, 2026
**Re:** 30-day readmissions: three findings and what to do about each

**Bottom line:** Readmissions are concentrated in two cardiac groups that a short call list can reach. But our
numbers are too low to be believed yet, and we cannot claim that follow-up visits prevent readmissions.
Fix the data first, then run the call program as a measured test.

*Basis: 4,189 adult index discharges, 2017-2026, 127 unplanned 30-day readmissions (3.0%), counted with CMS
planned-readmission rules. Synthetic EHR data (Synthea), benchmarked against CMS Care Compare FY2026.*

---

### 1. Our readmission rates are too low to be real. Do not report them yet.

Our heart failure rate for patients 65+ is **6.2%**. The national median across CMS hospitals is **19.3%**, the
Illinois median **20.2%**, and *no* hospital in the CMS file is as low as we are. Heart attack (2.0% vs 13.3%)
and bypass surgery (0.0% vs 10.5%) look the same. This gap is a capture problem, not a quality story: the record
is missing readmissions, most likely those to other hospitals.

**Action:** Hold external reporting. Reconcile one quarter of discharges against payer claims and the regional
health information exchange to measure how many readmissions we miss, then add that feed to the pipeline.

### 2. Two cardiac groups drive the problem, and a risk score reaches them.

Heart failure and valve surgery are **32% of discharges but 84% of readmissions (107 of 127) and 75% of
readmission cost ($2.08M of $2.79M)**. Valve surgery readmits at 9.4% and heart failure at 7.4%. Cardiology is
the only department above its expected rate (1.48× expected, well outside chance). A simple risk score, tested on
2024-2026 discharges, put **67% of readmitted patients in the top 20% of the call list**, 3.3× better than calling
at random. The price is about 9 calls for each readmission reached.

**Action:** Start a cardiology transitions program: a nurse call within 48 hours for the top 20% of risk scores,
plus a scheduled 7-day visit for every heart failure and valve patient. At current volume that is about 80 calls
and 130 visits a year: one nurse, a few hours a week.

### 3. Follow-up is uneven, and the data cannot show it works.

Only **27% of discharges in 2025 had a visit within 7 days**: 31% for Medicare, but 17% for Medicaid and
commercial patients. Patients who *were* seen early readmit *more* often (10.1% vs 0.5%). Early visits do not
cause readmissions. They go to the sickest patients, so a simple before/after comparison will mislead us.

**Action:** Roll the call program out in alternating weeks for the first quarter and compare readmission rates
between call weeks and no-call weeks. Separately, close the 7-day follow-up gap for Medicaid and commercial
patients through the scheduling desk. That gap is worth fixing whether or not it moves readmissions.

---

*Methods, SQL and the model are in the repository: `sql/views/`, `model/report.md`, `docs/data_dictionary.md`.*
