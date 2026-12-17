"""30-day readmission risk score: "which discharged patients should get a follow-up call first?"

    python model/train_risk_model.py

Uses only what is known on the day of discharge (no follow-up visits, no post-discharge data).
Trains on earlier discharges and tests on the most recent ones, the way it would be used.
Writes model/report.md, model/*.png, model/coefficients.csv, model/fairness.csv and the table
mart.discharge_risk_scores.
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
from scipy.stats import fisher_exact

matplotlib.use("Agg")
warnings.filterwarnings("ignore", category=FutureWarning)  # sklearn 1.10 renamed C; keep C for older versions
import matplotlib.pyplot as plt  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / "model"
TEST_FROM = "2024-01-01"      # discharges on/after this date are the hold-out test set
CALL_CAPACITY = 0.20          # the care team can call the top 20% of discharges
MIN_AUC_GAIN = 0.02           # boosted trees must beat logistic regression by this much AUC to replace it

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
order by i.stay_id  -- fixed row order, so the seeded bootstraps give the same answer every run
"""

# Audit-only attributes: joined onto the test set for the fairness check, never used as model features.
AUDIT_SQL = """
select r.stay_id, p.race, p.ethnicity
from mart.v_readmissions_30d r
join mart.v_patients p using (patient_id)
"""
AUDIT_DIMS = {"payer_type": "Payer", "sex": "Sex", "race": "Race", "ethnicity": "Ethnicity", "age_band": "Age band"}
AGE_BANDS = ([0, 18, 45, 65, 80, 200], ["Under 18", "18-44", "45-64", "65-79", "80+"])
MIN_POS_FOR_AUC = 10  # fewer readmissions than this in a subgroup: AUC is reported as "too few"
N_BOOT = 2000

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


def boot_recall(flag_pos: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    """Bootstrap distribution of recall: resample a group's readmitted patients with replacement.
    The call list is held fixed (the 20% threshold is set once on the whole test period)."""
    return flag_pos[rng.integers(0, len(flag_pos), (N_BOOT, len(flag_pos)))].mean(axis=1)


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    p = k / n
    centre, half = (p + z * z / (2 * n)) / (1 + z * z / n), z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return max(0.0, centre - half), min(1.0, centre + half)


def subgroup_audit(test: pd.DataFrame, score: np.ndarray, share: float) -> pd.DataFrame:
    """Recall, precision, share called and AUC by subgroup, at the call-capacity cut-off set on the whole
    test set. Recall gets a 95% bootstrap CI (Wilson when every or no readmission was called, where the
    bootstrap collapses to a single point). Each group's recall is compared with everyone else's by
    Fisher's exact test, Holm-corrected across the groups with enough readmissions to judge."""
    t = test.copy()
    k = int(round(share * len(t)))
    t["flagged"] = False
    t.iloc[np.argsort(-score)[:k], t.columns.get_loc("flagged")] = True
    t["score"] = score
    t["age_band"] = pd.cut(t.age_at_admit, AGE_BANDS[0], labels=AGE_BANDS[1], right=False).astype(str)
    rng = np.random.default_rng(1)
    rows = []
    groups = [("Overall", "All test discharges", np.ones(len(t), dtype=bool))]
    for dim, dim_label in AUDIT_DIMS.items():
        vals = t[dim].fillna("Unknown")
        for val in sorted(vals.unique(), key=lambda v: (AGE_BANDS[1].index(v) if v in AGE_BANDS[1] else 0, v)):
            groups.append((dim_label, val, (vals == val).to_numpy()))
    for dim_label, val, m in groups:
        g, rest = t[m], t[~m]
        pos = g.readmitted_30d.to_numpy() == 1
        n_pos, n_called = int(pos.sum()), int(g.flagged.sum())
        tp = int((g.flagged.to_numpy() & pos).sum())
        row = dict(dimension=dim_label, subgroup=val, n_discharges=len(g), n_readmissions=n_pos,
                   n_called=n_called, n_readmissions_called=tp, share_called=g.flagged.mean(),
                   recall=np.nan, recall_ci_low=np.nan, recall_ci_high=np.nan, recall_ci_method="",
                   precision=tp / n_called if n_called else np.nan,
                   auc=round(roc_auc_score(g.readmitted_30d, g.score), 3)
                   if MIN_POS_FOR_AUC <= n_pos < len(g) else "too few",
                   recall_rest=np.nan, recall_gap_vs_rest=np.nan, fisher_p=np.nan)
        if n_pos:
            row["recall"] = tp / n_pos
            if 0 < tp < n_pos:
                lo, hi = np.percentile(boot_recall(g.flagged.to_numpy()[pos].astype(float), rng), [2.5, 97.5])
                row["recall_ci_method"] = "bootstrap"
            else:
                lo, hi = wilson(tp, n_pos)
                row["recall_ci_method"] = "wilson"
            row["recall_ci_low"], row["recall_ci_high"] = lo, hi
            rpos = rest.readmitted_30d.to_numpy() == 1
            if rpos.sum():
                rtp = int((rest.flagged.to_numpy() & rpos).sum())
                row["recall_rest"] = rtp / rpos.sum()
                row["recall_gap_vs_rest"] = row["recall"] - row["recall_rest"]
                row["fisher_p"] = fisher_exact([[tp, n_pos - tp], [rtp, int(rpos.sum()) - rtp]])[1]
        rows.append(row)
    out = pd.DataFrame(rows)
    judged = (out.dimension != "Overall") & (out.n_readmissions >= MIN_POS_FOR_AUC) & out.fisher_p.notna()
    p = out.loc[judged, "fisher_p"].sort_values()
    holm = np.minimum(1, np.maximum.accumulate(p.to_numpy() * (len(p) - np.arange(len(p)))))
    out["fisher_p_holm"] = pd.Series(holm, index=p.index)
    num = out.select_dtypes("number").columns.difference(["n_discharges", "n_readmissions", "n_called", "n_readmissions_called"])
    out[num] = out[num].round(3)
    return out


def plot_fairness(f: pd.DataFrame, path: pathlib.Path) -> None:
    d = f[(f.dimension != "Overall") & (f.n_readmissions > 0)].reset_index(drop=True)
    overall = f.loc[f.dimension == "Overall", "recall"].iloc[0]
    ypos, labels, y, prev = [], [], 0, None
    for r in d.itertuples():
        if prev is not None and r.dimension != prev:
            y += 0.8  # gap between dimensions
        ypos.append(y); labels.append(f"{r.dimension}: {r.subgroup}  ({r.n_readmissions} readm.)"); y += 1
        prev = r.dimension
    fig, ax = plt.subplots(figsize=(7.6, 0.32 * y + 1.4), dpi=150)
    ink, accent = "#333333", "#2a6f97"
    ax.axvline(overall * 100, color="#999", ls="--", lw=1)
    ax.text(overall * 100, y - 0.2, f" overall {overall:.0%}", color="#555", fontsize=8, va="center")
    for yy, r in zip(ypos, d.itertuples()):
        thin = r.n_readmissions < MIN_POS_FOR_AUC
        ax.plot([r.recall_ci_low * 100, r.recall_ci_high * 100], [yy, yy], color=accent, lw=2,
                alpha=0.45 if thin else 1, solid_capstyle="round")
        ax.plot(r.recall * 100, yy, "o", ms=6, color="white" if thin else accent, mec=accent, mew=1.6)
    ax.set_yticks(ypos); ax.set_yticklabels(labels, fontsize=8, color=ink)
    ax.set_ylim(y + 0.3, -0.7); ax.set_xlim(-2, 102)
    ax.set_xlabel("Recall: % of the group's readmissions that got a call (95% CI)", fontsize=9, color=ink)
    ax.set_title(f"Who the top-{int(CALL_CAPACITY * 100)}% call list reaches, by subgroup (test period)\n"
                 f"Hollow dot = fewer than {MIN_POS_FOR_AUC} readmissions; groups with none are left off.\n"
                 f"CI by bootstrap; Wilson where all of a group's readmissions were called",
                 fontsize=10, color=ink, loc="left")
    ax.grid(axis="x", alpha=0.25); ax.tick_params(length=0)
    for sname in ("top", "right", "left"):
        ax.spines[sname].set_visible(False)
    fig.tight_layout(); fig.savefig(path); plt.close(fig)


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
    # Keep the explainable model unless the boosted trees are better by a margin that matters AND that is
    # not noise: the AUC gain must be at least MIN_AUC_GAIN and its 95% bootstrap interval must exclude zero.
    rng = np.random.default_rng(0)
    yt_all, diffs = test[y].to_numpy(), []
    for _ in range(1000):
        i = rng.integers(0, len(yt_all), len(yt_all))
        if yt_all[i].sum() in (0, len(i)):
            continue
        diffs.append(roc_auc_score(yt_all[i], results["gradient_boosting"]["p"][i])
                     - roc_auc_score(yt_all[i], results["logistic"]["p"][i]))
    auc_diff_ci = [float(np.percentile(diffs, 2.5)), float(np.percentile(diffs, 97.5))]
    auc_gain = results["gradient_boosting"]["auc"] - results["logistic"]["auc"]
    chosen = "gradient_boosting" if auc_gain >= MIN_AUC_GAIN and auc_diff_ci[0] > 0 else "logistic"
    best = results[chosen]
    yt = test[y].to_numpy()
    c = confusion_at_capacity(yt, best["p"], CALL_CAPACITY)
    curve = pd.DataFrame([confusion_at_capacity(yt, best["p"], s) for s in (0.05, 0.1, 0.2, 0.3, 0.4, 0.5, 0.75, 1.0)])
    plot_confusion(c, len(test), OUT / "confusion_matrix.png")
    # Subgroup audit of the chosen model on the test set at the call-capacity cut-off
    audit = test.merge(con.execute(AUDIT_SQL).df(), on="stay_id", how="left")
    assert (audit.stay_id.to_numpy() == test.stay_id.to_numpy()).all()
    fairness = subgroup_audit(audit, best["p"], CALL_CAPACITY)
    fairness.to_csv(OUT / "fairness.csv", index=False)
    plot_fairness(fairness, OUT / "fairness_recall.png")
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
        test_base_rate=float(yt.mean()), min_auc_gain=MIN_AUC_GAIN, auc_gain_gb_minus_lr=round(auc_gain, 3),
        auc_diff_gb_minus_lr_ci95=[round(v, 3) for v in auc_diff_ci],
        auc={k: round(v["auc"], 3) for k, v in results.items()},
        avg_precision={k: round(v["ap"], 3) for k, v in results.items()},
        at_capacity=c, curve=curve.to_dict(orient="records"),
    )
    (OUT / "metrics.json").write_text(json.dumps(metrics, indent=2, default=float))
    write_report(metrics, coefs, fairness)
    print(json.dumps({k: metrics[k] for k in ("chosen_model", "n_train", "n_test", "test_positives", "auc", "avg_precision")}, indent=1))
    print({k: (round(v, 3) if isinstance(v, float) else v) for k, v in c.items()})


def fairness_text(f: pd.DataFrame) -> str:
    """Plain-English summary of the subgroup audit, written from the numbers."""
    o = f[f.dimension == "Overall"].iloc[0]
    g = f[f.dimension != "Overall"]
    judged = g[g.fisher_p_holm.notna()]
    thin = g[(g.n_readmissions > 0) & (g.n_readmissions < MIN_POS_FOR_AUC)]
    none = g[g.n_readmissions == 0]
    def name(r):
        return f"{r.dimension.lower()} {r.subgroup}"
    under = judged[judged.recall_gap_vs_rest < 0].sort_values("recall_gap_vs_rest")
    noise = under[under.fisher_p >= 0.05]
    flagged = under[under.fisher_p < 0.05]
    lead = (f"The {int(CALL_CAPACITY * 100)}% call list reaches {o.recall:.0%} of all {o.n_readmissions} test "
            f"readmissions (95% CI {o.recall_ci_low:.0%} to {o.recall_ci_high:.0%}). {len(judged)} groups have at "
            f"least {MIN_POS_FOR_AUC} readmissions, enough to judge. ")
    if not len(flagged):
        lead += "None of them is reached noticeably less often than everyone else. "
    else:
        lead += ("The score under-reaches " + " and ".join(f"**{name(r)}**" for r in flagged.itertuples())
                 + (", by " + " and ".join(f"{abs(r.recall_gap_vs_rest) * 100:.0f}" for r in flagged.itertuples())
                    + " points of recall")
                 + (". These gaps are large, but each rests on a handful of patients: they would show up by chance "
                    "less than 5% of the time for one group, yet with this many groups tested at least one gap this "
                    "size is not surprising (none survives a Holm correction). Treat them as leads to re-test on "
                    "real data, not as proof of bias. "
                    if (flagged.fisher_p_holm >= 0.05).all() else
                    ". Gaps that survive a Holm correction for the number of groups tested are unlikely to be noise. "))
    if len(noise):
        items = [f"{name(r)} ({abs(r.recall_gap_vs_rest) * 100:.0f} points)" for r in noise.itertuples()]
        lead += "Smaller shortfalls for " + (", ".join(items[:-1]) + " and " if len(items) > 1 else "") + items[-1] + " are within noise. "
    parts = [lead]
    bullets = []
    for r in flagged.itertuples():
        why = (f" The list already calls {r.share_called:.0%} of this group, more than its share, so the gap is not "
               f"about coverage: the score ranks patients poorly within the group (AUC {r.auc} vs {o.auc} overall)."
               if r.share_called > CALL_CAPACITY and isinstance(r.auc, float) and r.auc < o.auc else "")
        bullets.append(f"- **{r.dimension}: {r.subgroup}.** {r.n_readmissions_called} of {r.n_readmissions} "
                       f"readmissions called ({r.recall:.0%}, CI {r.recall_ci_low:.0%} to {r.recall_ci_high:.0%}) vs "
                       f"{r.recall_rest:.0%} for everyone else; Fisher p = {r.fisher_p:.3f}, "
                       f"{r.fisher_p_holm:.2f} after Holm.{why}")
    if bullets:
        parts.append("\n\n" + "\n".join(bullets) + "\n\n")
    if len(thin):
        worst = thin.sort_values("recall").iloc[0]
        parts.append(f"{len(thin)} smaller groups have 1 to {MIN_POS_FOR_AUC - 1} readmissions each "
                     f"(lowest: {name(worst)}, {worst.n_readmissions_called} of {worst.n_readmissions}, CI "
                     f"{worst.recall_ci_low:.0%} to {worst.recall_ci_high:.0%}); their intervals are too wide to "
                     "show a gap or rule one out. ")
    if len(none):
        parts.append(f"{len(none)} groups had no readmissions in the test period "
                     f"({', '.join(name(r) for r in none.itertuples())}), so recall cannot be measured for them.")
    return "".join(parts)


def model_text(m: dict) -> str:
    """Which model was chosen and why, stated against the selection rule."""
    gain, (lo, hi) = m["auc_gain_gb_minus_lr"], m["auc_diff_gb_minus_lr_ci95"]
    rule = (f"*Selection rule, fixed before looking at the test set:* keep logistic regression, whose every weight can "
            f"be explained to a nurse manager, unless gradient-boosted trees beat it by at least "
            f"{m['min_auc_gain']:.2f} AUC on the test set **and** the 95% bootstrap interval of that gain excludes zero.")
    ci = f"{lo:+.3f} to {hi:+.3f}"
    if m["chosen_model"] == "gradient_boosting":
        verdict = (f"gradient-boosted trees. They beat logistic regression by {gain:.3f} AUC (95% interval {ci}), "
                   "which clears both bars.")
    else:
        if gain <= 0:
            verdict = (f"logistic regression. Gradient-boosted trees did not beat it (AUC gain {gain:+.3f}, "
                       f"95% interval {ci}).")
        else:
            why = []
            if gain < m["min_auc_gain"]:
                why.append(f"the gain ({gain:+.3f} AUC) is below the {m['min_auc_gain']:.2f} bar")
            if lo <= 0:
                why.append(f"its 95% interval ({ci}) includes zero, so it may be noise")
            verdict = f"logistic regression. Gradient-boosted trees scored a little higher, but {' and '.join(why)}."
    return verdict + "\n\n" + rule


def write_report(m: dict, coefs: pd.DataFrame, fairness: pd.DataFrame) -> None:
    c = m["at_capacity"]
    lift = c["recall"] / m["call_capacity"]
    calls_per_catch = c["calls"] / max(c["tp"], 1)
    top = coefs[coefs.coef > 0].head(6)
    rows = "\n".join(f"| {int(r.share*100)}% | {r.calls:,} | {r.tp} of {r.tp + r.fn} ({r.recall:.0%}) | {r.precision:.1%} |"
                     for r in pd.DataFrame(m["curve"]).itertuples())
    frows = "\n".join(
        f"| {r.dimension}: {r.subgroup} | {r.n_discharges:,} | {r.n_readmissions} | {r.share_called:.0%} | "
        + (f"{r.recall:.0%} ({r.recall_ci_low:.0%}–{r.recall_ci_high:.0%}){'*' if r.recall_ci_method == 'wilson' else ''}"
           if r.n_readmissions else "–")
        + f" | {'–' if pd.isna(r.precision) else f'{r.precision:.0%}'} | {r.auc} |" for r in fairness.itertuples())
    drivers = "\n".join(f"- **{r.label}** (odds × {r.odds_ratio:.2f})" for r in top.itertuples())
    text = f"""# Readmission risk score: who gets a follow-up call first

**Question it answers:** on the day a patient goes home, how likely are they to be back in the hospital
(unplanned) within 30 days? The care-transitions team uses the score to order its call list.

**Data:** {m['n_train']:,} discharges before {m['test_from']} to train ({m['train_positives']} readmissions),
{m['n_test']:,} discharges from {m['test_from']} on to test ({m['test_positives']} readmissions, a
{m['test_base_rate']:.1%} base rate). Training on the past and testing on the most recent period mirrors
how the score would actually be used. Only information available at discharge is used.

**Model:** {model_text(m)}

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

## Fairness check

![Recall by subgroup](fairness_recall.png)

Does the call list reach readmitted patients equally across groups? For each group: how many of its
readmitted patients landed in the top {int(m['call_capacity']*100)}% (recall), with a 95% bootstrap interval.
Race and ethnicity are not model inputs; they were joined on only for this check. Payer and sex are inputs.
"Within noise" is judged by Fisher's exact test of the group's recall against everyone else's, corrected
(Holm) for the number of groups tested. Full table: `fairness.csv`.

{fairness_text(fairness)}

| Group | Discharges | Readmissions | Share called | Recall (95% CI) | Precision | AUC |
|---|---|---|---|---|---|---|
{frows}

\\* Every (or no) readmission in the group was called, so the bootstrap interval collapses to a single point;
the Wilson interval is shown instead. Group labels for race and ethnicity are as Synthea records them.

## Limits

- Synthea data: readmissions are rarer than in real hospitals, so absolute probabilities are low and the
  test set has few positive cases. Expect wide uncertainty around these numbers.
- The score ranks patients; it is not a calibrated probability for an individual.
- Fairness was checked on the test period across payer, sex, race, ethnicity and age band (see
  "Fairness check" above). With {m['test_positives']} test readmissions most subgroup gaps cannot be told
  apart from noise, and small groups cannot be judged at all; re-run the audit on real hospital data,
  with more readmissions, before use.
  Language is not in the Synthea data and could not be checked.
"""
    (OUT / "report.md").write_text(text)


if __name__ == "__main__":
    main()
