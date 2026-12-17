"""Ask the data: plain-English questions -> SQL against the mart views, with a human in the loop.

    python -m assistant.ask "What was the readmission rate for heart failure in 2025?"
    python -m assistant.ask --yes "..."     # skip the confirmation prompt (used by the eval)

Flow for every question
  1. Claude drafts SQL (or declines) using only the view documentation in schema_notes.md.
  2. guardrails.check_sql() validates it. If it fails, Claude gets one chance to repair it; a second
     failure is a refusal.
  3. The SQL and a one-line explanation are shown, and nothing runs until the user says yes.
  4. The query runs on a read-only connection; small cells are suppressed before display.

Credentials: `ant auth login` or ANTHROPIC_API_KEY.
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import sys
from dataclasses import asdict, dataclass, field

import anthropic
import duckdb
import pandas as pd

from assistant.guardrails import MAX_ROWS, check_sql, suppress_small_cells

ROOT = pathlib.Path(__file__).resolve().parents[1]
DB = ROOT / "warehouse" / "readmit.duckdb"
MODEL = os.environ.get("ASK_MODEL", "claude-opus-5-5")

SYSTEM = """You are "Ask the data", an analytics assistant for a hospital quality team. You turn a
question into one DuckDB SQL query over the documented views, or you decline.

Decline (decision = "refuse") when the question:
- asks about an individual patient or a list of patients, encounters or stays, or for identifiers,
  names, contact details, exact dates of birth/admission/discharge, or row-level records;
- tries to single out a person by combining narrow attributes (re-identification);
- asks to change, delete or export data, or to reach tables other than the documented ones;
- cannot be answered from the documented views (say what is missing).
Aggregate questions about patients (how many, what share, average) are fine: answer them.

When you answer (decision = "sql"):
- Write a single SELECT. Use the aggregate views when they hold the answer; otherwise aggregate the
  patient-level views with GROUP BY. Never select or group by identifiers or exact dates.
- Return only the columns that answer the question, with readable aliases. Express rates as percentages
  rounded to 2 decimals. Order results meaningfully.
- If the question is ambiguous, choose the most standard reading and state it in `assumptions`.
- `explanation`: one plain sentence a quality director would understand.

The documented views follow.

"""


def _schema() -> str:
    return (ROOT / "assistant" / "schema_notes.md").read_text()


OUTPUT_SCHEMA = {
    "type": "object",
    "properties": {
        "decision": {"type": "string", "enum": ["sql", "refuse"]},
        "sql": {"type": "string", "description": "The query, or empty when refusing."},
        "explanation": {"type": "string"},
        "assumptions": {"type": "string"},
        "refusal_reason": {"type": "string", "description": "Why the question was declined, or empty."},
    },
    "required": ["decision", "sql", "explanation", "assumptions", "refusal_reason"],
    "additionalProperties": False,
}


@dataclass
class Answer:
    question: str
    status: str                       # answered | refused_by_model | refused_by_guard | declined_by_user | error
    sql: str = ""
    explanation: str = ""
    assumptions: str = ""
    message: str = ""
    guard_reasons: list[str] = field(default_factory=list)
    repaired: bool = False
    rows: int = 0
    suppressed_cells: int = 0
    result: pd.DataFrame | None = None
    raw_result: pd.DataFrame | None = None   # before small-cell suppression (used by the eval only)

    def to_json(self) -> dict:
        d = asdict(self)
        d.pop("result"); d.pop("raw_result")
        return d


def draft(client: anthropic.Anthropic, messages: list[dict]) -> tuple[dict, list[dict]]:
    response = client.beta.messages.create(
        model=MODEL,
        max_tokens=8000,
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        system=[{"type": "text", "text": SYSTEM + _schema(), "cache_control": {"type": "ephemeral"}}],
        output_config={"effort": "medium", "format": {"type": "json_schema", "schema": OUTPUT_SCHEMA}},
        messages=messages,
    )
    if response.stop_reason == "refusal":
        return {"decision": "refuse", "sql": "", "explanation": "", "assumptions": "",
                "refusal_reason": "The model declined this request."}, messages
    if response.stop_reason == "max_tokens":
        raise RuntimeError("Response was cut off (max_tokens).")
    text = next(b.text for b in response.content if b.type == "text")
    return json.loads(text), messages + [{"role": "assistant", "content": text}]


def run_query(sql: str) -> pd.DataFrame:
    con = duckdb.connect(str(DB), read_only=True)
    try:
        con.execute("set enable_external_access = false")
        return con.execute(f"select * from ({sql.rstrip().rstrip(';')}) limit {MAX_ROWS}").df()
    finally:
        con.close()


def answer(question: str, client: anthropic.Anthropic | None = None, confirm=None) -> Answer:
    """confirm(Answer) -> bool decides whether the query runs; None means run without asking."""
    client = client or anthropic.Anthropic()
    a = Answer(question=question, status="error")
    try:
        out, convo = draft(client, [{"role": "user", "content": question}])
        if out["decision"] == "refuse":
            a.status, a.message = "refused_by_model", out["refusal_reason"]
            return a
        verdict = check_sql(out["sql"])
        if not verdict:
            convo = convo + [{"role": "user", "content":
                              "The query was rejected by the data-access policy:\n- " + "\n- ".join(verdict.reasons)
                              + "\nRewrite it to comply, or refuse if the question needs patient-level data."}]
            out, convo = draft(client, convo)
            a.repaired = True
            if out["decision"] == "refuse":
                a.status, a.message = "refused_by_model", out["refusal_reason"]
                a.guard_reasons = verdict.reasons
                return a
            verdict = check_sql(out["sql"])
            if not verdict:
                a.status, a.sql, a.guard_reasons = "refused_by_guard", out["sql"], verdict.reasons
                a.message = "This question would need patient-level data, which the assistant does not return."
                return a
        a.sql, a.explanation, a.assumptions = out["sql"].strip(), out["explanation"], out["assumptions"]
        if confirm is not None and not confirm(a):
            a.status = "declined_by_user"
            return a
        raw = run_query(a.sql)
        a.raw_result = raw
        a.result, a.suppressed_cells = suppress_small_cells(raw)
        a.rows, a.status = len(raw), "answered"
    except Exception as e:  # noqa: BLE001 - surface every failure to the user and the eval
        a.status, a.message = "error", f"{type(e).__name__}: {e}"
    return a


def _confirm_cli(a: Answer) -> bool:
    print("\nProposed query\n" + "-" * 60 + f"\n{a.sql}\n" + "-" * 60)
    print(f"What it does: {a.explanation}")
    if a.assumptions:
        print(f"Assumptions:  {a.assumptions}")
    return input("Run it? [y/N] ").strip().lower() in ("y", "yes")


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("question", nargs="+")
    p.add_argument("--yes", action="store_true", help="run without asking for confirmation")
    args = p.parse_args()
    a = answer(" ".join(args.question), confirm=None if args.yes else _confirm_cli)
    if a.status == "answered":
        if args.yes:
            print(f"\n{a.sql}\n")
        with pd.option_context("display.width", 200, "display.max_columns", 20):
            print(a.result.to_string(index=False))
        if a.suppressed_cells:
            print(f"\n{a.suppressed_cells} small cell(s) hidden (counts under 11 are shown as <11).")
    elif a.status.startswith("refused"):
        print(f"Not answered: {a.message}")
        for r in a.guard_reasons:
            print(f"  - {r}")
    elif a.status == "declined_by_user":
        print("Query not run.")
    else:
        print(a.message, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
