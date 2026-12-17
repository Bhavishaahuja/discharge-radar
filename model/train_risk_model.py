"""30-day readmission risk score: "which discharged patients should get a follow-up call first?"

    python model/train_risk_model.py

Uses only what is known on the day of discharge (no follow-up visits, no post-discharge data).
Trains on earlier discharges and tests on the most recent ones, the way it would be used.
Writes model/report.md, model/*.png, model/coefficients.csv and the table mart.discharge_risk_scores.
"""
import json
import warnings
import pathlib

import duckdb
import matplotlib
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, roc_auc_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

matplotlib.use("Agg")
warnings.filterwarnings("ignore", category=FutureWarning)  # sklearn 1.10 renamed C; keep C for older versions
import matplotlib.pyplot as plt  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / "model"
TEST_FROM = "2024-01-01"      # discharges on/after this date are the hold-out test set
CALL_CAPACITY = 0.20          # the care team can call the top 20% of discharges

FEATURES_SQL = """
with idx as (select * from mart.v_readmissions_30d),
enc as (
    select i.stay_id,
           count(*) filter (where e.encounter_class = 'inpatient' and e.start_ts::date >= i.admit_date - 365) as prior_admits_12m,
           count(*) filter (where e.encounter_class = 'emergency' and e.start_ts::date >= i.admit_date - 182) as ed_visits_6m,
           count(*) filter (where e.encounter_class in ('ambulatory','outpatient','wellness','virtual')
                              and e.start_ts::date >= i.admit_date - 365) as outpatient_visits_12m
    from idx i
    join mart.v_encounters e on e.patient_id = i.patient_id and e.start_ts::date < i.admit_date
    group by 1
),
cond as (
    select i.stay_id,
           bool_or(c.description ilike '%heart failure%')                          as hx_heart_failure,
           bool_or(c.description ilike '%obstructive%' or c.description ilike '%emphysema%') as hx_copd,
           bool_or((c.description ilike '%diabetes mellitus%' or c.description ilike '%diabetic%')
                   and c.description not ilike '%prediabetes%')                    as hx_diabetes,
           bool_or(c.description ilike '%chronic kidney disease%' or c.description ilike '%end-stage renal%') as hx_ckd,
           bool_or(c.description ilike '%malignant%' or c.description ilike '%carcinoma%') as hx_cancer,
           bool_or(c.description ilike '%hypertension%')                           as hx_hypertension,
           bool_or(c.description ilike '%atrial fibrillation%')                    as hx_afib,
           bool_or(c.description ilike '%dementia%' or c.description ilike '%alzheimer%') as hx_dementia,
           count(distinct c.code) filter (where c.description ilike '%(disorder)%') as active_disorders
    from idx i
    join raw.conditions c on c.patient_id = i.patient_id
     and c.onset_date <= i.discharge_date
     and (c.resolved_date is null or c.resolved_date > i.discharge_date)
    group by 1
)
select i.stay_id, i.patient_id, i.discharge_date, i.hospital_name,
       i.age_at_admit, i.sex, i.payer_type, i.condition_group, i.service_line,
       i.los_days, i.icu_flag::int as icu_flag, ln(1 + i.stay_cost) as log_stay_cost,
       coalesce(enc.prior_admits_12m, 0) as prior_admits_12m,
       coalesce(enc.ed_visits_6m, 0) as ed_visits_6m,
       coalesce(enc.outpatient_visits_12m, 0) as outpatient_visits_12m,
       coalesce(cond.hx_heart_failure, false)::int as hx_heart_failure,
       coalesce(cond.hx_copd, false)::int as hx_copd,
       coalesce(cond.hx_diabetes, false)::int as hx_diabetes,
       coalesce(cond.hx_ckd, false)::int as hx_ckd,
       coalesce(cond.hx_cancer, false)::int as hx_cancer,
       coalesce(cond.hx_hypertension, false)::int as hx_hypertension,
       coalesce(cond.hx_afib, false)::int as hx_afib,
       coalesce(cond.hx_dementia, false)::int as hx_dementia,
       coalesce(cond.active_disorders, 0) as active_disorders,
       i.readmitted_30d::int as readmitted_30d
from idx i
left join enc using (stay_id)
left join cond using (stay_id)
"""

CATEGORICAL = ["sex", "payer_type", "condition_group"]
NUMERIC = ["age_at_admit", "los_days", "icu_flag", "log_stay_cost", "prior_admits_12m", "ed_visits_6m",
           "outpatient_visits_12m", "hx_heart_failure", "hx_copd", "hx_diabetes", "hx_ckd", "hx_cancer",
           "hx_hypertension", "hx_afib", "hx_dementia", "active_disorders"]
PLAIN = {  # plain-English names for the report
    "age_at_admit": "Age", "los_days": "Length of stay (days)", "icu_flag": "ICU stay",
    "log_stay_cost": "Cost of the stay (log)", "prior_admits_12m": "Hospital stays in prior 12 months",
    "ed_visits_6m": "ER visits in prior 6 months", "outpatient_visits_12m": "Clinic visits in prior 12 months",
    "hx_heart_failure": "Has heart failure", "hx_copd": "Has COPD", "hx_diabetes": "Has diabetes",
    "hx_ckd": "Has chronic kidney disease", "hx_cancer": "Has cancer", "hx_hypertension": "Has hypertension",
    "hx_afib": "Has atrial fibrillation", "hx_dementia": "Has dementia",
    "active_disorders": "Number of active chronic conditions",
}


def load(con) -> pd.DataFrame:
    return con.execute(FEATURES_SQL).df()


def build(kind: str) -> Pipeline:
    pre = ColumnTransformer([
        ("num", StandardScaler(), NUMERIC),
        ("cat", OneHotEncoder(handle_unknown="ignore", min_frequency=10), CATEGORICAL),
    ])
    if kind == "logistic":
        clf = LogisticRegression(C=0.3, class_weight="balanced", max_iter=2000)
    else:
        clf = HistGradientBoostingClassifier(max_depth=3, learning_rate=0.05, max_iter=300,
                                             class_weight="balanced", random_state=0)
    return Pipeline([("pre", pre), ("clf", clf)])


def confusion_at_capacity(y: np.ndarray, score: np.ndarray, share: float) -> dict:
    k = int(round(share * len(y)))
    flagged = np.zeros(len(y), dtype=bool)
    flagged[np.argsort(-score)[:k]] = True
    tp = int((flagged & (y == 1)).sum()); fp = int((flagged & (y == 0)).sum())
    fn = int((~flagged & (y == 1)).sum()); tn = int((~flagged & (y == 0)).sum())
    return dict(share=share, calls=k, tp=tp, fp=fp, fn=fn, tn=tn,
                recall=tp / max(tp + fn, 1), precision=tp / max(k, 1),
                threshold=float(np.sort(score)[::-1][k - 1]) if k else None)


def plot_confusion(c: dict, n_test: int, path: pathlib.Path) -> None:
    fig, ax = plt.subplots(figsize=(7.2, 5.4), dpi=150)
    cells = [[("Called and readmitted", c["tp"], "#2a7f62", "Caught: the call reached\nsomeone who needed it"),
              ("Called, not readmitted", c["fp"], "#c9a227", "Extra calls: cost of\ncasting a wider net")],
             [("Not called, readmitted", c["fn"], "#b23a48", "Missed: readmitted\nwithout a call"),
              ("Not called, not readmitted", c["tn"], "#6c757d", "Correctly left off\nthe call list")]]
    for r in range(2):
        for col in range(2):
            title, n, color, note = cells[r][col]
            ax.add_patch(plt.Rectangle((col, 1 - r), 1, 1, color=color, alpha=0.88))
            ax.text(col + 0.5, 1 - r + 0.68, f"{n:,}", ha="center", va="center", fontsize=24, color="white", weight="bold")
            ax.text(col + 0.5, 1 - r + 0.43, title, ha="center", va="center", fontsize=10, color="white", weight="bold")
            ax.text(col + 0.5, 1 - r + 0.2, note, ha="center", va="center", fontsize=8.5, color="white")
    ax.set_xlim(0, 2); ax.set_ylim(0, 2); ax.set_xticks([0.5, 1.5]); ax.set_yticks([0.5, 1.5])
    ax.set_xticklabels(["Actually readmitted", "Not readmitted"]); ax.set_yticklabels(["Not on call list", "On call list"])
    ax.tick_params(length=0); [s.set_visible(False) for s in ax.spines.values()]
    ax.set_title(f"Top {int(c['share'] * 100)}% of {n_test:,} discharges get a call "
                 f"→ catches {c['recall']:.0%} of readmissions", fontsize=11)
    fig.tight_layout(); fig.savefig(path); plt.close(fig)


def plot_capacity(curve: pd.DataFrame, base_rate: float, path: pathlib.Path) -> None:
    fig, ax = plt.subplots(figsize=(7, 4.2), dpi=150)
    ax.plot(curve.share * 100, curve.recall * 100, marker="o", color="#2a7f62", label="Risk score")
    ax.plot([0, 100], [0, 100], ls="--", color="#999", label="Calling at random")
    ax.axvline(CALL_CAPACITY * 100, color="#c9a227", lw=1)
    ax.text(CALL_CAPACITY * 100 + 1, 5, f"Call capacity ({int(CALL_CAPACITY * 100)}%)", color="#8a6d0b", fontsize=9)
    ax.set_xlabel("% of discharged patients called (highest risk first)")
    ax.set_ylabel("% of readmissions caught")
    ax.set_title(f"How many readmissions a call list reaches (base rate {base_rate:.1%})", fontsize=11)
    ax.grid(alpha=0.3); ax.legend(frameon=False); fig.tight_layout(); fig.savefig(path); plt.close(fig)


def main() -> None:
    con = duckdb.connect(str(ROOT / "warehouse" / "readmit.duckdb"))
    df = load(con)
    df["discharge_date"] = pd.to_datetime(df["discharge_date"])
    train, test = df[df.discharge_date < TEST_FROM], df[df.discharge_date >= TEST_FROM]
    X, y = NUMERIC + CATEGORICAL, "readmitted_30d"

    results = {}
    for kind in ("logistic", "gradient_boosting"):
        m = build(kind).fit(train[X], train[y])
        p = m.predict_proba(test[X])[:, 1]
        results[kind] = dict(model=m, p=p, auc=roc_auc_score(test[y], p), ap=average_precision_score(test[y], p))
    # Prefer the explainable model unless the boosted trees are clearly better: the 95% bootstrap
    # interval of the AUC difference must sit above zero. With few test positives it rarely does.
    rng = np.random.default_rng(0)
    yt_all, diffs = test[y].to_numpy(), []
    for _ in range(1000):
        i = rng.integers(0, len(yt_all), len(yt_all))
        if yt_all[i].sum() in (0, len(i)):
            continue
        diffs.append(roc_auc_score(yt_all[i], results["gradient_boosting"]["p"][i])
                     - roc_auc_score(yt_all[i], results["logistic"]["p"][i]))
    auc_diff_ci = [float(np.percentile(diffs, 2.5)), float(np.percentile(diffs, 97.5))]
    chosen = "gradient_boosting" if auc_diff_ci[0] > 0 else "logistic"
    best = results[chosen]
    yt = test[y].to_numpy()
    c = confusion_at_capacity(yt, best["p"], CALL_CAPACITY)
    curve = pd.DataFrame([confusion_at_capacity(yt, best["p"], s) for s in (0.05, 0.1, 0.2, 0.3, 0.4, 0.5, 0.75, 1.0)])
    plot_confusion(c, len(test), OUT / "confusion_matrix.png")
    plot_capacity(pd.concat([pd.DataFrame([dict(share=0, recall=0)]), curve]), yt.mean(), OUT / "capacity_curve.png")

    # Coefficients of the logistic model (odds ratio per 1 SD for numeric, vs. reference for categories)
    lm = results["logistic"]["model"]
    names = lm.named_steps["pre"].get_feature_names_out()
    coefs = pd.DataFrame({"feature": names, "coef": lm.named_steps["clf"].coef_[0]})
    coefs["odds_ratio"] = np.exp(coefs.coef)
    def label(f: str) -> str:
        f = f.replace("num__", "").replace("cat__", "")
        for c in CATEGORICAL:
            if f.startswith(c + "_"):
                return f"{c.replace('_', ' ').capitalize()}: {f[len(c) + 1:]}"
        return PLAIN.get(f, f)
    coefs["label"] = coefs.feature.map(label)
    coefs = coefs.sort_values("coef", ascending=False)
    coefs.to_csv(OUT / "coefficients.csv", index=False)

    # Score every index discharge with the chosen model (refit on all data) for operational use.
    final = build(chosen).fit(df[X], df[y])
    scores = df[["stay_id", "patient_id", "discharge_date", "hospital_name", "condition_group", "payer_type", y]].copy()
    scores["risk_score"] = final.predict_proba(df[X])[:, 1].round(4)
    scores["risk_decile"] = pd.qcut(scores.risk_score.rank(method="first"), 10, labels=False) + 1
    con.execute("create or replace table mart.discharge_risk_scores as select * from scores")

    metrics = dict(
        chosen_model=chosen, test_from=TEST_FROM, call_capacity=CALL_CAPACITY,
        n_train=len(train), n_test=len(test), train_positives=int(train[y].sum()), test_positives=int(yt.sum()),
        test_base_rate=float(yt.mean()), auc_diff_gb_minus_lr_ci95=[round(v, 3) for v in auc_diff_ci],
        auc={k: round(v["auc"], 3) for k, v in results.items()},
        avg_precision={k: round(v["ap"], 3) for k, v in results.items()},
        at_capacity=c, curve=curve.to_dict(orient="records"),
    )
    (OUT / "metrics.json").write_text(json.dumps(metrics, indent=2, default=float))
    write_report(metrics, coefs)
    print(json.dumps({k: metrics[k] for k in ("chosen_model", "n_train", "n_test", "test_positives", "auc", "avg_precision")}, indent=1))
    print({k: (round(v, 3) if isinstance(v, float) else v) for k, v in c.items()})


def write_report(m: dict, coefs: pd.DataFrame) -> None:
    c = m["at_capacity"]
    lift = c["recall"] / m["call_capacity"]
    calls_per_catch = c["calls"] / max(c["tp"], 1)
    top = coefs[coefs.coef > 0].head(6)
    rows = "\n".join(f"| {int(r.share*100)}% | {r.calls:,} | {r.tp} of {r.tp + r.fn} ({r.recall:.0%}) | {r.precision:.1%} |"
                     for r in pd.DataFrame(m["curve"]).itertuples())
    drivers = "\n".join(f"- **{r.label}** (odds × {r.odds_ratio:.2f})" for r in top.itertuples())
    text = f"""# Readmission risk score: who gets a follow-up call first

**Question it answers:** on the day a patient goes home, how likely are they to be back in the hospital
(unplanned) within 30 days? The care-transitions team uses the score to order its call list.

**Data:** {m['n_train']:,} discharges before {m['test_from']} to train ({m['train_positives']} readmissions),
{m['n_test']:,} discharges from {m['test_from']} on to test ({m['test_positives']} readmissions, a
{m['test_base_rate']:.1%} base rate). Training on the past and testing on the most recent period mirrors
how the score would actually be used. Only information available at discharge is used.

**Model:** {('logistic regression. Gradient-boosted trees scored a little higher, but the 95% bootstrap interval for the difference in AUC (' + str(m['auc_diff_gb_minus_lr_ci95'][0]) + ' to ' + str(m['auc_diff_gb_minus_lr_ci95'][1]) + ') includes zero, so the gain may be noise. Logistic regression wins the tie because every weight can be explained to a nurse manager' if m['chosen_model'] == 'logistic' else 'gradient-boosted trees (clearly more accurate: the 95% bootstrap interval of the AUC gain, ' + str(m['auc_diff_gb_minus_lr_ci95']) + ', excludes zero)')}.

| | Logistic regression | Gradient-boosted trees |
|---|---|---|
| AUC (0.5 = coin flip, 1.0 = perfect) | {m['auc']['logistic']} | {m['auc']['gradient_boosting']} |
| Average precision (base rate = {m['test_base_rate']:.3f}) | {m['avg_precision']['logistic']} | {m['avg_precision']['gradient_boosting']} |

## The tradeoff, in plain words

![Confusion matrix](confusion_matrix.png)

Say the team has time to call **{int(m['call_capacity']*100)}% of discharged patients** ({c['calls']:,} calls in the test period)
and calls the highest scores first:

- **{c['tp']} of the {c['tp'] + c['fn']} patients who were readmitted got a call** ({c['recall']:.0%}). Calling at random
  would reach about {int(m['call_capacity']*100)}%, so the score finds **{lift:.1f}× as many** at-risk patients for the same effort.
- **{c['fn']} readmitted patients were not called.** These are the misses. To catch more, the list has to grow.
- **{c['fp']:,} calls went to patients who did not come back.** That is the price of the catches: about
  **{calls_per_catch:.0f} calls for every readmission reached**. Those calls are not wasted (they still check
  medications and book follow-up), but they are time.
- **{c['tn']:,} patients were correctly left off the list.**

The threshold is a staffing decision, not a modeling one. More calls catch more readmissions, at a falling rate:

| Share called | Calls | Readmissions reached | Share of calls that reach a future readmission |
|---|---|---|---|
{rows}

![Capacity curve](capacity_curve.png)

## What pushes risk up (logistic model)

{drivers}

Odds ratios for numeric features are per one standard deviation. Categories are one-hot encoded with
regularization (no single reference group), so read their ratios as relative to an average discharge.
The valve-surgery weight is large because the much bigger CABG surgery group almost never readmits.

## Limits

- Synthea data: readmissions are rarer than in real hospitals, so absolute probabilities are low and the
  test set has few positive cases. Expect wide uncertainty around these numbers.
- The score ranks patients; it is not a calibrated probability for an individual.
- It has not been checked for fairness across race, payer or language. That check is required before use.
"""
    (OUT / "report.md").write_text(text)


if __name__ == "__main__":
    main()
