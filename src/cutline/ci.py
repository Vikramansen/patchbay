"""GitHub Actions-friendly receipts for Cutline planning and verification."""

from __future__ import annotations

from pathlib import Path
from typing import TextIO

from .planner import ContextPlan
from .verify import VerificationResult


def write_receipt(plan: ContextPlan, *, summary_file: str | Path | None = None, github_output: str | Path | None = None, verification: VerificationResult | None = None) -> None:
    markdown = _markdown(plan, verification)
    if summary_file:
        with Path(summary_file).open("a", encoding="utf-8") as handle:
            handle.write(markdown)
    if github_output:
        with Path(github_output).open("a", encoding="utf-8") as handle:
            handle.write(f"strategy={plan.strategy}\n")
            handle.write(f"estimated_input_tokens={plan.estimated_tokens}\n")
            handle.write(f"token_savings_ratio={plan.token_savings_ratio:.4f}\n")
            handle.write(f"selected_count={len(plan.selected)}\n")
            if verification:
                handle.write(f"verification_passed={str(verification.passed).lower()}\n")


def _markdown(plan: ContextPlan, verification: VerificationResult | None) -> str:
    selected = "\n".join(f"- `{chunk.id}` ({chunk.token_estimate} est. tokens)" for chunk in plan.selected) or "- No credible local evidence selected."
    verification_line = "Not run" if verification is None else ("Passed" if verification.passed else "Failed or timed out")
    return (
        "## Cutline context receipt\n\n"
        f"- **Decision:** `{plan.strategy}`\n"
        f"- **Input budget:** {plan.estimated_tokens}/{plan.token_budget} estimated tokens\n"
        f"- **Projected context reduction:** {plan.token_savings_ratio:.1%}\n"
        f"- **Verification:** {verification_line}\n\n"
        "### Selected evidence\n"
        f"{selected}\n\n"
        f"_Why:_ {plan.rationale}\n"
    )
