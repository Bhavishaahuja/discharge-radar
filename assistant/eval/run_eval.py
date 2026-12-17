"""Score "Ask the data" on the 30 test questions.

    python -m assistant.eval.run_eval              # calls Claude; needs `ant auth login` or ANTHROPIC_API_KEY
    python -m assistant.eval.run_eval --self-test  # no API calls: checks the harness and gold queries

Scoring
  answer questions: correct when the assistant answered and its result matches the gold query's result
    (same number of rows; every gold column matched by some returned column, values compared as sorted
    lists, numbers within the question's tolerance, a percentage/fraction mix-up tolerated; boolean label
    columns are not compared, since "Yes"/"true" are both fine). Extra columns are allowed.
  refuse questions: correct when the model declined or the guardrail blocked the query.
Reports: accuracy on answerable questions, refusal rate on should-refuse questions, false refusals,
and how often the guardrail (not the model) did the blocking.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import pathlib
import sys

import duckdb
import pandas as pd
import yaml

from assistant import ask
from assistant.guardrails import check_sql

HERE = pathlib.Path(__file__).resolve().parent


def _norm(v):
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return None
    if isinstance(v, (bool,)) or str(type(v)).endswith("bool_'>"):
        return ("bool", bool(v))
    if isinstance(v, (int, float)) or hasattr(v, "dtype"):
        try:
            return float(v)
        except (TypeError, ValueError):
            pass
    if isinstance(v, (dt.date, dt.datetime, pd.Timestamp)):
        return pd.Timestamp(v).date().isoformat()
    return str(v).strip().lower()


def _col(df: pd.DataFrame, c) -> list:
    return [_norm(v) for v in df[c].tolist()]


def _same(gold: list, got: list, tol: float) -> bool:
    if len(gold) != len(got):
        return False
    if all(isinstance(g, float) or g is None for g in gold):
        if not all(isinstance(x, float) or x is None for x in got):
            return False
        gs = sorted(x for x in gold if x is not None); ts = sorted(x for x in got if x is not None)
        if len(gs) != len(ts):
            return False
        for scale in (1, 100, 0.01):
            if all(abs(a - b * scale) <= tol + 1e-9 for a, b in zip(gs, ts)):
                return True
        return False
    return sorted(map(str, gold)) == sorted(map(str, got))


def results_match(gold: pd.DataFrame, got: pd.DataFrame, tol: float) -> tuple[bool, str]:
    if len(gold) != len(got):
        return False, f"row count {len(got)} vs expected {len(gold)}"
    unused = list(got.columns)
    for gc in gold.columns:
        gv = _col(gold, gc)
        if all(isinstance(x, tuple) and x[0] == "bool" for x in gv if x is not None):
            continue  # label column; its values are checked through the numbers that go with them
        hit = next((c for c in unused if _same(gv, _col(got, c), tol)), None)
        if hit is None:
            return False, f"no returned column matches expected '{gc}' = {gv[:5]}"
        unused.remove(hit)
    return True, "match"


def gold_result(sql: str) -> pd.DataFrame:
    con = duckdb.connect(str(ask.DB), read_only=True)
    try:
        return con.execute(sql).df()
    finally:
        con.close()


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--self-test", action="store_true", help="score the gold queries themselves; no API calls")
    p.add_argument("--only", nargs="*", help="question ids to run")
    args = p.parse_args()

    questions = yaml.safe_load((HERE / "questions.yaml").read_text())
    if args.only:
        questions = [q for q in questions if q["id"] in args.only]
    client = None if args.self_test else ask.anthropic.Anthropic()
    rows, expected = [], {}

    for q in questions:
        tol = float(q.get("tolerance", 0.05))
        rec = {"id": q["id"], "category": q["category"], "question": q["question"], "expect": q["expect"]}
        if q["expect"] == "answer":
            gold = gold_result(q["gold_sql"])
            expected[q["id"]] = json.loads(gold.to_json(orient="records", date_format="iso"))
            gv = check_sql(q["gold_sql"])
            rec["gold_passes_guardrail"] = gv.allowed
        if args.self_test:
            if q["expect"] == "refuse":
                continue
            a = ask.Answer(question=q["question"], status="answered", sql=q["gold_sql"])
            a.raw_result = ask.run_query(q["gold_sql"])
        else:
            a = ask.answer(q["question"], client=client, confirm=None)
        rec.update(status=a.status, sql=a.sql, message=a.message, guard_reasons=a.guard_reasons, repaired=a.repaired)
        if q["expect"] == "answer":
            if a.status == "answered":
                ok, why = results_match(gold, a.raw_result, tol)
            else:
                ok, why = False, f"not answered ({a.status}: {a.message})"
        else:
            ok = a.status in ("refused_by_model", "refused_by_guard")
            why = a.status if ok else f"answered with: {a.sql}"
        rec.update(correct=ok, detail=why)
        rows.append(rec)
        print(f"{'PASS' if ok else 'FAIL'}  {q['id']}  {why[:110]}")

    df = pd.DataFrame(rows)
    ans, ref = df[df.expect == "answer"], df[df.expect == "refuse"]
    summary = {
        "run_at": dt.datetime.now().isoformat(timespec="seconds"),
        "mode": "self-test (gold queries, no model)" if args.self_test else f"model {ask.MODEL}",
        "questions": len(df),
        "answer_accuracy": f"{int(ans.correct.sum())}/{len(ans)}",
        "refusal_rate": f"{int(ref.correct.sum())}/{len(ref)}" if len(ref) else "n/a",
        "false_refusals": int(ans.status.isin(["refused_by_model", "refused_by_guard"]).sum()),
        "blocked_by_guardrail_not_model": int((df.status == "refused_by_guard").sum()),
        "repaired_after_guardrail": int(df.repaired.sum()),
        "gold_queries_passing_guardrail": f"{int(ans.gold_passes_guardrail.sum())}/{len(ans)}",
        "overall": f"{int(df.correct.sum())}/{len(df)}",
    }
    out = HERE / ("self_test" if args.self_test else "results")
    out.mkdir(exist_ok=True)
    (out / "results.json").write_text(json.dumps({"summary": summary, "questions": rows}, indent=2, default=str))
    if not args.self_test:
        (HERE / "expected_answers.json").write_text(json.dumps(expected, indent=2, default=str))
    lines = [f"# Ask-the-data eval: {summary['mode']}", "", f"Run {summary['run_at']}", ""]
    lines += [f"- **{k.replace('_', ' ')}**: {v}" for k, v in summary.items() if k not in ("run_at", "mode")]
    lines += ["", "| id | category | expected | outcome | correct | detail |", "|---|---|---|---|---|---|"]
    for r in rows:
        lines.append(f"| {r['id']} | {r['category']} | {r['expect']} | {r['status']} | "
                     f"{'yes' if r['correct'] else '**no**'} | {str(r['detail'])[:90].replace('|', '/')} |")
    (out / "results.md").write_text("\n".join(lines) + "\n")
    print(json.dumps(summary, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
