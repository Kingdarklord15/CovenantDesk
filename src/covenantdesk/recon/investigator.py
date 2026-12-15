"""An LLM investigator for tie-out breaks, with typed read-only tools and a verifier.

The playbook (``recon.playbook``) tries every hypothesis in a fixed order. The investigator
lets a model choose which hypotheses to test, one tool call at a time. It can't compute
anything itself: every number comes from the same engine code the playbook uses, and its
conclusion is only accepted if a tool result in this session actually reproduced the issuer's
figure under that cause. Otherwise the verifier tells it so and the loop continues, up to a
budget of calls. "Unexplained" is always an acceptable answer; a wrong explanation is not.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any

from covenantdesk.covenants import expression
from covenantdesk.covenants.evaluate import check_covenant, resolve_variant
from covenantdesk.covenants.model import Binding, Covenant, Frequency, Measurement
from covenantdesk.metrics import VARIANTS, Basis, Period
from covenantdesk.recon.playbook import (
    CauseKind,
    _unit_slip_values,
    alternative_variants,
    quarter_before,
    rounded_value,
)
from covenantdesk.recon.tieout import matches_at, round_to

MAX_CALLS = 12
SYSTEMATIC = {CauseKind.DEFINITION, CauseKind.MEASUREMENT, CauseKind.BASIS, CauseKind.ROUNDING}
TOOLS = (
    "try_definition", "try_measurement", "try_basis", "try_rounding", "try_unit_slip",
    "try_stale_quarter", "list_variants", "conclude",
)  # fmt: skip
LABELS = [k.value for k in CauseKind] + ["unexplained"]


@dataclass
class Workbench:
    """Read-only tools over one covenant's figures. Records which hypotheses reproduced."""

    covenant: Covenant
    history: Sequence[Period]
    reported: Mapping[date, Decimal]
    decimals: int
    at: date  # the first quarter that breaks
    reproduced: dict[str, str] = field(default_factory=dict)  # cause kind -> description

    def _anytime(self, cov: Covenant) -> Covenant:
        return cov.model_copy(update={"frequency": Frequency.QUARTERLY, "first_test_date": None})

    def _value(self, cov: Covenant, day: date) -> Decimal | None:
        return check_covenant(self._anytime(cov), self.history, day).value

    def _all_quarters(self, cov: Covenant, kind: CauseKind, description: str) -> dict[str, Any]:
        rows, ok = [], True
        for day, theirs in sorted(self.reported.items()):
            ours = self._value(cov, day)
            match = ours is not None and matches_at(ours, theirs, self.decimals)
            ok &= match
            rows.append({"quarter": str(day), "ours": _show(ours, self.decimals),
                         "theirs": str(theirs), "match": match})  # fmt: skip
        if ok:
            self.reproduced[kind.value] = description
        return {"reproduces_every_quarter": ok, "quarters": rows}

    def describe(self) -> dict[str, Any]:
        cov = self.covenant
        assert cov.expression is not None
        terms = {}
        for term in expression.terms(expression.parse(cov.expression)):
            terms[term] = resolve_variant(cov, term)[0]
        rows = []
        for day, theirs in sorted(self.reported.items()):
            ours = self._value(cov, day)
            match = ours is not None and matches_at(ours, theirs, self.decimals)
            rows.append(
                {
                    "quarter": str(day),
                    "ours": _show(ours, self.decimals),
                    "theirs": str(theirs),
                    "match": match,
                }
            )
        return {
            "formula": cov.expression,
            "terms": terms,
            "alternative_definitions": {t: alternative_variants(v) for t, v in terms.items()},
            "measurement": str(cov.measurement),
            "basis": str(cov.basis),
            "first_break": str(self.at),
            "quarters": rows,
        }

    # --- tools -------------------------------------------------------------------------------

    def list_variants(self, term: str) -> dict[str, Any]:
        current, _ = resolve_variant(self.covenant, term)
        return {
            "term": term,
            "current": current,
            "alternatives": {
                v: (VARIANTS[v].__doc__ or "").strip().split("\n")[0]
                for v in alternative_variants(current)
            },
        }

    def try_definition(self, term: str, variant: str) -> dict[str, Any]:
        assert self.covenant.expression is not None
        if term not in expression.terms(expression.parse(self.covenant.expression)):
            return {"error": f"{term!r} is not in the formula"}
        if variant not in VARIANTS:
            # Models often drop the family prefix ("cash_only" for "net_debt.cash_only").
            family = resolve_variant(self.covenant, term)[0].split(".")[0]
            if f"{family}.{variant}" in VARIANTS:
                variant = f"{family}.{variant}"
            else:
                return {"error": f"unknown variant {variant!r}; use list_variants"}
        defs = {**self.covenant.definitions, term: Binding(variant=variant)}
        cov = self.covenant.model_copy(update={"definitions": defs})
        return self._all_quarters(cov, CauseKind.DEFINITION, f"issuer used {term} = {variant}")

    def try_measurement(self, measurement: str) -> dict[str, Any]:
        try:
            m = Measurement(measurement)
        except ValueError:
            return {"error": f"measurement must be one of {[x.value for x in Measurement]}"}
        cov = self.covenant.model_copy(update={"measurement": m})
        return self._all_quarters(cov, CauseKind.MEASUREMENT, f"issuer measured {m}")

    def try_basis(self, basis: str) -> dict[str, Any]:
        try:
            b = Basis(basis)
        except ValueError:
            return {"error": f"basis must be one of {[x.value for x in Basis]}"}
        cov = self.covenant.model_copy(update={"basis": b})
        return self._all_quarters(cov, CauseKind.BASIS, f"issuer used {b} figures")

    def try_rounding(self) -> dict[str, Any]:
        rows, ok = [], True
        for day, theirs in sorted(self.reported.items()):
            v = rounded_value(self.covenant, self.history, day)
            match = v is not None and matches_at(v, theirs, self.decimals)
            ok &= match
            rows.append({"quarter": str(day), "ours_rounded": _show(v, self.decimals),
                         "theirs": str(theirs), "match": match})  # fmt: skip
        if ok:
            self.reproduced[CauseKind.ROUNDING.value] = "computed from amounts rounded to crore"
        return {"reproduces_every_quarter": ok, "quarters": rows}

    def try_unit_slip(self) -> dict[str, Any]:
        theirs = self.reported[self.at]
        found = []
        for description, value in _unit_slip_values(self.covenant, self.history, self.at):
            match = matches_at(value, theirs, self.decimals)
            found.append({"slip": description, "value": _show(value, self.decimals),
                          "matches_break_quarter": match})  # fmt: skip
            if match:
                self.reproduced[CauseKind.UNIT_SLIP.value] = description
        return {"quarter": str(self.at), "theirs": str(theirs), "candidates": found}

    def try_stale_quarter(self) -> dict[str, Any]:
        try:
            previous = quarter_before(self.at)
        except KeyError:
            return {"error": "no previous quarter"}
        value = self._value(self.covenant, previous)
        theirs = self.reported[self.at]
        match = value is not None and matches_at(value, theirs, self.decimals)
        if match:
            self.reproduced[CauseKind.STALE_QUARTER.value] = (
                f"{self.at:%b %Y} figure equals {previous:%b %Y}"
            )
        return {"quarter": str(self.at), "previous_quarter_value": _show(value, self.decimals),
                "theirs": str(theirs), "matches": match}  # fmt: skip

    def call(self, tool: str, args: Mapping[str, str]) -> dict[str, Any]:
        match tool:
            case "list_variants":
                return self.list_variants(args.get("term", ""))
            case "try_definition":
                return self.try_definition(args.get("term", ""), args.get("variant", ""))
            case "try_measurement":
                return self.try_measurement(args.get("measurement", ""))
            case "try_basis":
                return self.try_basis(args.get("basis", ""))
            case "try_rounding":
                return self.try_rounding()
            case "try_unit_slip":
                return self.try_unit_slip()
            case "try_stale_quarter":
                return self.try_stale_quarter()
            case _:
                return {"error": f"unknown tool {tool!r}; tools: {', '.join(TOOLS)}"}


def _show(v: Decimal | None, decimals: int) -> str | None:
    return None if v is None else str(round_to(v, decimals + 2))


SYSTEM = """You investigate why an issuer's reported covenant figure differs from ours.

Possible causes:
- definition: the issuer used a different definition of a term (try_definition; see
  list_variants). Must reproduce EVERY reported quarter.
- measurement: annualised / ttm / as_reported flows (try_measurement). Every quarter.
- basis: standalone vs consolidated figures (try_basis). Every quarter.
- rounding: figures computed from amounts rounded to whole crore (try_rounding). Benign.
- unit_slip: one amount entered in lakh instead of crore or the reverse, one quarter only
  (try_unit_slip).
- stale_quarter: the previous quarter's figure was reprinted (try_stale_quarter).
- unexplained: none of the above reproduces it (e.g. a typo, or two changes at once).

Test one hypothesis per call. Work through the alternative definitions listed for each term,
then the other causes. Conclude only with a cause a tool result reproduced; if nothing did
after the plausible checks, conclude "unexplained". Reply with JSON only:
{"tool": <tool>, "term": "", "variant": "", "measurement": "", "basis": "", "kind": ""}
Tools: list_variants(term), try_definition(term, variant), try_measurement(measurement),
try_basis(basis), try_rounding(), try_unit_slip(), try_stale_quarter(), conclude(kind)."""

STEP_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "tool": {"type": "string", "enum": list(TOOLS)},
        "term": {"type": "string"},
        "variant": {"type": "string"},
        "measurement": {"type": "string"},
        "basis": {"type": "string"},
        "kind": {"type": "string", "enum": [*LABELS, ""]},
    },
    "required": ["tool", "term", "variant", "measurement", "basis", "kind"],
    "additionalProperties": False,
}


@dataclass
class Investigation:
    label: str  # a CauseKind value or "unexplained"
    description: str
    calls: int
    verified: bool
    transcript: list[dict[str, Any]]
    rejected_conclusions: int = 0
    gave_up: bool = False


def investigate(llm: Any, bench: Workbench, max_calls: int = MAX_CALLS) -> Investigation:
    """Scoped investigation: tools + verifier, at most ``max_calls`` model calls."""
    from covenantdesk.llm.client import LLMError, parse_json

    messages = [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": json.dumps(bench.describe())},
    ]
    transcript: list[dict[str, Any]] = []
    rejected = 0
    for call in range(1, max_calls + 1):
        try:
            reply = llm.complete(messages, schema=STEP_SCHEMA, max_tokens=120)
            step = parse_json(reply)
            tool = str(step.get("tool", ""))
        except (LLMError, ValueError, AttributeError) as e:
            transcript.append({"error": str(e)})
            messages.append({"role": "user", "content": f"Invalid reply ({e}). JSON only."})
            continue
        messages.append({"role": "assistant", "content": reply})
        if tool == "conclude":
            kind = str(step.get("kind", "")) or "unexplained"
            if kind == "unexplained":
                transcript.append({"conclude": kind})
                return Investigation(kind, "no tested cause reproduces the figure", call,
                                     True, transcript, rejected)  # fmt: skip
            if kind in bench.reproduced:
                transcript.append({"conclude": kind})
                return Investigation(kind, bench.reproduced[kind], call, True, transcript,
                                     rejected)  # fmt: skip
            rejected += 1
            feedback = (
                f"Rejected: no tool result in this session reproduced the figure as {kind!r}. "
                f"Reproduced so far: {sorted(bench.reproduced) or 'nothing'}. Test it, or "
                "try another cause, or conclude unexplained."
            )
            transcript.append({"conclude": kind, "rejected": True})
            messages.append({"role": "user", "content": feedback})
            continue
        args = {k: str(step.get(k, "")) for k in ("term", "variant", "measurement", "basis")}
        result = bench.call(tool, args)
        transcript.append({"tool": tool, "args": {k: v for k, v in args.items() if v},
                           "result": result})  # fmt: skip
        messages.append({"role": "user", "content": json.dumps(result)[:2500]})
    return Investigation("unexplained", "call budget used up", max_calls, True, transcript,
                         rejected, gave_up=True)  # fmt: skip


UNSCOPED_SYSTEM = (
    "You see an issuer's covenant figures next to ours and the balance-sheet items behind "
    "them. Say what most likely caused the difference. Reply with JSON only: "
    f'{{"kind": one of {LABELS}, "explanation": "<one sentence>"}}'
)


def investigate_unscoped(llm: Any, bench: Workbench) -> Investigation:
    """One-shot: the model sees everything and answers, with no tools and no verifier."""
    from covenantdesk.llm.client import LLMError, parse_json

    facts = bench.describe()
    facts["alternatives"] = {t: bench.list_variants(t)["alternatives"] for t in facts["terms"]}
    period = next((p for p in bench.history if p.period_end == bench.at), None)
    if period is not None:
        facts["line_items_at_break_rupees"] = {
            k: str(v) for k, v in period.model_dump().items()
            if isinstance(v, Decimal)
        }  # fmt: skip
    schema = {
        "type": "object",
        "properties": {"kind": {"type": "string", "enum": LABELS},
                       "explanation": {"type": "string"}},
        "required": ["kind", "explanation"],
        "additionalProperties": False,
    }  # fmt: skip
    messages = [
        {"role": "system", "content": UNSCOPED_SYSTEM},
        {"role": "user", "content": json.dumps(facts)[:7000]},
    ]
    try:
        answer = parse_json(llm.complete(messages, schema=schema, max_tokens=150))
        kind = str(answer.get("kind", "unexplained"))
        text = str(answer.get("explanation", ""))
    except (LLMError, ValueError, AttributeError) as e:
        kind, text = "unexplained", f"error: {e}"
    return Investigation(kind if kind in LABELS else "unexplained", text, 1, False, [])
