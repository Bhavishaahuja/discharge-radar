"""Render a static preview of the dashboard (dashboard/preview.png) from the extracts.

    python dashboard/render_preview.py

It is the layout reference for the Power BI / Tableau build and the image shown in the README.
"""
import pathlib

import matplotlib
import pandas as pd

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[1]
X = ROOT / "dashboard" / "extracts"
BLUE, GRAY, INK, INK2 = "#257de0", "#b8b8b8", "#191919", "#666666"
MIN_N = 50  # groups smaller than this are left off the bar charts

plt.rcParams.update({"font.size": 9, "axes.edgecolor": "#cccccc", "axes.labelcolor": INK2,
                     "xtick.color": INK2, "ytick.color": INK2, "axes.spines.top": False,
                     "axes.spines.right": False})


def bars(ax, df, label_col, title):
    df = df[df.index_admissions >= MIN_N].sort_values("rate")
    ax.barh(df[label_col], df.rate, color=BLUE, height=0.6)
    for y, (r, n) in enumerate(zip(df.rate, df.index_admissions)):
        ax.text(r + 0.15, y, f"{r:.1f}%  (n={n:,})", va="center", fontsize=8, color=INK)
    ax.set_xlim(0, df.rate.max() * 1.55)
    ax.set_title(title, loc="left", fontsize=10, color=INK, weight="bold")
    ax.xaxis.set_visible(False); ax.spines["bottom"].set_visible(False)


def main() -> None:
    fact = pd.read_csv(X / "readmission_fact_monthly.csv", parse_dates=["discharge_month"])
    out = pd.read_csv(X / "department_outliers.csv")

    def by(col):
        g = fact.groupby(col, as_index=False)[["index_admissions", "readmissions"]].sum()
        g["rate"] = 100 * g.readmissions / g.index_admissions
        return g

    fig = plt.figure(figsize=(14, 8.6), dpi=150)
    gs = fig.add_gridspec(3, 3, height_ratios=[0.38, 1.3, 1.3], hspace=0.5, wspace=0.55)

    # KPI row
    tot = fact[["index_admissions", "readmissions", "acute_returns", "total_readmission_cost"]].sum()
    kpis = [("Index admissions", f"{tot.index_admissions:,.0f}"),
            ("30-day readmission rate", f"{100 * tot.readmissions / tot.index_admissions:.1f}%"),
            ("Readmission or ER return", f"{100 * tot.acute_returns / tot.index_admissions:.1f}%"),
            ("Cost of readmissions", f"${tot.total_readmission_cost / 1e6:.2f}M")]
    kax = fig.add_subplot(gs[0, :]); kax.axis("off")
    for i, (k, v) in enumerate(kpis):
        kax.text(i / 4, 0.75, v, fontsize=22, weight="bold", color=INK, transform=kax.transAxes)
        kax.text(i / 4, 0.2, k, fontsize=10, color=INK2, transform=kax.transAxes)

    # Trend: 12-month rolling rate
    m = fact.groupby("discharge_month")[["index_admissions", "readmissions"]].sum().asfreq("MS", fill_value=0)
    roll = 100 * m.readmissions.rolling(12).sum() / m.index_admissions.rolling(12).sum()
    ax = fig.add_subplot(gs[1, :2])
    ax.plot(roll.index, roll, color=BLUE, lw=2)
    ax.set_title("Readmission rate, rolling 12 months", loc="left", fontsize=10, color=INK, weight="bold")
    ax.set_ylabel("% of index admissions"); ax.set_ylim(0, max(6, roll.max() * 1.3)); ax.grid(axis="y", alpha=0.3)

    # Department O/E
    ax = fig.add_subplot(gs[1, 2])
    d = out[(out.level == "service_line") & (out.index_admissions >= MIN_N)].sort_values("oe_ratio")
    colors = [BLUE if f == "Higher than expected" else GRAY for f in d.outlier_flag]
    ax.barh(d.service_line, d.oe_ratio, color=colors, height=0.6)
    ax.axvline(1, color=INK, lw=1)
    for y, (r, f) in enumerate(zip(d.oe_ratio, d.outlier_flag)):
        ax.text(max(r, 1) + 0.04, y, f"{r:.2f}" + ("  higher than expected" if f == "Higher than expected" else ""),
                va="center", fontsize=8, color=INK)
    ax.set_xlim(0, d.oe_ratio.max() * 1.9)
    ax.set_title("Departments: observed ÷ expected", loc="left", fontsize=10, color=INK, weight="bold")
    ax.xaxis.set_visible(False); ax.spines["bottom"].set_visible(False)

    bars(fig.add_subplot(gs[2, 0]), by("condition_group"), "condition_group", "Readmission rate by condition")
    bars(fig.add_subplot(gs[2, 1]), by("payer_type"), "payer_type", "By payer")
    bars(fig.add_subplot(gs[2, 2]), by("age_group"), "age_group", "By age group")

    fig.suptitle("Discharge Radar: 30-day readmissions, 2017-2026 (synthetic data)", x=0.01, ha="left",
                 fontsize=14, weight="bold", color=INK)
    fig.text(0.01, 0.005, f"Groups with fewer than {MIN_N} index admissions are not shown. Unplanned readmissions only "
             "(CMS planned-readmission logic). Source: Synthea; views in sql/views.", fontsize=8, color=INK2)
    fig.savefig(ROOT / "dashboard" / "preview.png", bbox_inches="tight")
    print("wrote dashboard/preview.png")


if __name__ == "__main__":
    main()
