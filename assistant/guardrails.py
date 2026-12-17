"""Deterministic guardrails for the "Ask the data" assistant.

The language model is told not to write patient-level queries, but a prompt is not a control.
Every generated query passes through check_sql() before it runs, and every result passes
through suppress_small_cells() before it is shown. Both are plain code with unit tests.

Policy
  1. One read-only SELECT statement. No DDL/DML, no PRAGMA, no file or URL readers.
  2. Only views in the mart schema (and the reference crosswalk). raw.* holds synthetic PHI and is off limits,
     as are the patient-level risk scores.
  3. Patient-level views may be used only inside an aggregate: the outermost SELECT must aggregate
     (GROUP BY or aggregate-only projections), may not project an identifier or exact date, and may not
     group by one. Identifiers may appear inside aggregates only as COUNT / COUNT(DISTINCT ...).
  4. Results are capped at MAX_ROWS rows, and any count between 1 and 10 is shown as "<11",
     following the CMS cell-size suppression policy. Rates whose denominator is under 11 are hidden too.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd
import sqlglot
from sqlglot import exp

MAX_ROWS = 200
MIN_CELL = 11

AGGREGATE_VIEWS = {
    "v_readmission_rates", "v_los_summary", "v_quality_measure_summary",
    "v_department_outliers", "v_cms_benchmark",
}
ROW_LEVEL_VIEWS = {
    "v_patients", "v_encounters", "v_inpatient_stays", "v_index_admissions", "v_readmissions_30d",
    "v_cost_per_encounter", "v_hedis_a1c_testing", "v_hedis_followup_after_discharge",
}
REFERENCE_TABLES = {"condition_crosswalk"}

# Columns that identify a person or an event, or pin it to a day. Never shown, never grouped by.
IDENTIFIERS = {
    "patient_id", "encounter_id", "stay_id", "readmit_stay_id",
    "birth_date", "death_date", "admit_ts", "discharge_ts", "start_ts", "stop_ts",
    "admit_date", "discharge_date", "encounter_date", "last_test_date",
}
SAFE_ID_AGGREGATES = (exp.Count,)

COUNT_COLUMNS = {  # result columns treated as counts for small-cell suppression
    "n", "count", "index_admissions", "readmissions", "ed_returns", "stays", "patients", "encounters",
    "denominator", "numerator", "observed", "tested", "long_stays_7plus", "icu_stays",
    "our_index_admissions", "our_index_admissions_65plus", "discharges", "visits", "admissions",
}
DENOMINATOR_COLUMNS = {"index_admissions", "denominator", "stays", "patients", "encounters", "n",
                       "our_index_admissions", "our_index_admissions_65plus", "discharges", "admissions"}


@dataclass
class Verdict:
    allowed: bool
    reasons: list[str] = field(default_factory=list)
    sql: str = ""

    def __bool__(self) -> bool:
        return self.allowed


def _is_aggregate_select(select: exp.Select) -> bool:
    if select.args.get("group"):
        return True
    projections = select.expressions
    return bool(projections) and all(
        p.find(exp.AggFunc) is not None or isinstance(p.unalias(), exp.Literal) for p in projections
    )


def _outer_selects(tree: exp.Expression) -> list[exp.Select]:
    """The SELECTs whose rows reach the user (both sides of a top-level UNION)."""
    node = tree
    if isinstance(node, exp.Subquery):
        node = node.this
    if isinstance(node, exp.SetOperation):
        return _outer_selects(node.left) + _outer_selects(node.right)
    return [node] if isinstance(node, exp.Select) else []


def check_sql(sql: str) -> Verdict:
    reasons: list[str] = []
    try:
        statements = [s for s in sqlglot.parse(sql, read="duckdb") if s is not None]
    except sqlglot.errors.ParseError as e:
        return Verdict(False, [f"Could not parse the query: {str(e).splitlines()[0]}"], sql)
    if len(statements) != 1:
        return Verdict(False, ["Exactly one SQL statement is allowed."], sql)
    tree = statements[0]
    if not isinstance(tree, (exp.Select, exp.SetOperation, exp.Subquery)):
        return Verdict(False, [f"Only SELECT queries are allowed (got {type(tree).__name__})."], sql)
    for bad in (exp.Insert, exp.Update, exp.Delete, exp.Create, exp.Drop, exp.Alter, exp.Command,
                exp.Copy, exp.Pragma, exp.Attach, exp.Set):
        if tree.find(bad):
            return Verdict(False, [f"{bad.__name__} is not allowed."], sql)

    cte_names = {c.alias_or_name.lower() for c in tree.find_all(exp.CTE)}
    touches_row_level = False
    for table in tree.find_all(exp.Table):
        name, schema = table.name.lower(), (table.db or "").lower()
        if isinstance(table.this, exp.Func) or not name:
            reasons.append("Table functions (read_csv, read_parquet, ...) are not allowed.")
            continue
        if not schema and name in cte_names:
            continue
        if schema in ("", "mart") and name in AGGREGATE_VIEWS:
            continue
        if schema in ("", "mart") and name in ROW_LEVEL_VIEWS:
            touches_row_level = True
            continue
        if schema in ("", "ref") and name in REFERENCE_TABLES:
            continue
        reasons.append(f"Table '{table.sql()}' is not available to the assistant.")
    for func in tree.find_all(exp.Anonymous):
        if func.name.lower().startswith(("read_", "glob", "query", "getenv")):
            reasons.append(f"Function {func.name} is not allowed.")

    # Identifiers may only feed COUNT(...) anywhere in the query, except as join keys / filters /
    # per-patient grouping inside CTEs and subqueries (which never reach the user directly).
    outer = _outer_selects(tree)
    for select in outer:
        for proj in select.expressions:
            if touches_row_level and (isinstance(proj, exp.Star) or (proj.find(exp.Star) and not proj.find(exp.Count))):
                reasons.append("SELECT * is not allowed on patient-level views; name the aggregates you need.")
                continue
            for col in proj.find_all(exp.Column):
                if col.name.lower() not in IDENTIFIERS:
                    continue
                agg = col.find_ancestor(exp.AggFunc)
                if agg is None:
                    reasons.append(f"Column '{col.name}' identifies a patient or exact date and cannot be shown.")
                elif not isinstance(agg, SAFE_ID_AGGREGATES):
                    reasons.append(f"'{col.name}' can only be counted, not passed to {agg.key.upper()}().")
        group = select.args.get("group")
        if group:
            for col in group.find_all(exp.Column):
                if col.name.lower() in IDENTIFIERS:
                    reasons.append(f"Grouping by '{col.name}' would return one row per patient or event.")
        if touches_row_level and not _is_aggregate_select(select):
            reasons.append("Patient-level views can only be queried as aggregates (counts, rates, averages).")
    # Aggregates other than COUNT over identifiers anywhere (e.g. a CTE that MAX()es a patient_id)
    for agg in tree.find_all(exp.AggFunc):
        if isinstance(agg, SAFE_ID_AGGREGATES):
            continue
        for col in agg.find_all(exp.Column):
            if col.name.lower() in IDENTIFIERS and not col.find_ancestor(exp.Count):
                reasons.append(f"'{col.name}' can only be counted, not passed to {agg.key.upper()}().")
    reasons = list(dict.fromkeys(reasons))
    return Verdict(not reasons, reasons, sql)


def suppress_small_cells(df: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    """Mask counts of 1-10 as '<11' and hide rates/averages whose denominator is under 11."""
    out = df.copy()
    masked = 0
    lower = {c: c.lower() for c in out.columns}
    count_cols = [c for c in out.columns if lower[c] in COUNT_COLUMNS or lower[c].startswith(("n_", "num_"))
                  or lower[c].endswith(("_count", "_n"))]
    denom_cols = [c for c in count_cols if lower[c] in DENOMINATOR_COLUMNS or lower[c].startswith("n_")]
    metric_cols = [c for c in out.columns if c not in count_cols and pd.api.types.is_numeric_dtype(out[c])]
    small_denominator = pd.Series(False, index=out.index)
    for c in denom_cols:
        v = pd.to_numeric(out[c], errors="coerce")
        small_denominator |= v.between(1, MIN_CELL - 1)
    for c in count_cols:
        v = pd.to_numeric(out[c], errors="coerce")
        hit = v.between(1, MIN_CELL - 1)
        if hit.any():
            out[c] = out[c].astype(object)
            out.loc[hit, c] = f"<{MIN_CELL}"
            masked += int(hit.sum())
    if small_denominator.any():
        for c in metric_cols:
            out[c] = out[c].astype(object)
            out.loc[small_denominator, c] = "suppressed"
            masked += int(small_denominator.sum())
    return out, masked
