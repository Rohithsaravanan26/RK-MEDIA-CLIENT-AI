from __future__ import annotations

import re
from dataclasses import dataclass

BANNED_CLICHES = [
    "i hope this email finds you well",
    "hope this finds you well",
    "synergy",
    "circle back",
    "game-changer",
    "guaranteed viral",
    "10x your revenue",
    "dear sir/madam",
    "to whom it may concern",
]


@dataclass
class ValidationResult:
    passed: bool
    status: str  # PASSED | FAILED_CITATION | FAILED_COMPLIANCE
    issues: list[str]


def validate_draft(
    *,
    subject: str,
    body_text: str,
    cited_fact_ids: list[str],
    valid_fact_ids: set[str],
    channel: str = "EMAIL",
    require_opt_out: bool = True,
) -> ValidationResult:
    issues: list[str] = []
    status = "PASSED"

    text_lower = f"{subject}\n{body_text}".lower()

    # 1. Fact-grounding check: every cited fact must exist in DB
    unknown = [fid for fid in cited_fact_ids if fid not in valid_fact_ids]
    if unknown:
        issues.append(f"Unverified/fabricated citation IDs: {unknown}")
        status = "FAILED_CITATION"
    if valid_fact_ids and not cited_fact_ids:
        issues.append("Draft cites zero verified company evidence facts.")
        status = "FAILED_CITATION"

    # 2. Banned AI cliché / exaggerated promise check
    for cliche in BANNED_CLICHES:
        if cliche in text_lower:
            issues.append(f"Contains banned phrase/cliche: '{cliche}'")
            if status == "PASSED":
                status = "FAILED_CITATION"

    # 3. Length discipline (cold emails stay concise & scannable)
    words = len(re.findall(r"\S+", body_text or ""))
    if channel == "EMAIL" and words > 230:
        issues.append(f"Email too long ({words} words; max 230).")
        if status == "PASSED":
            status = "FAILED_CITATION"
    if channel == "EMAIL" and words < 25:
        issues.append("Email body too short.")
        if status == "PASSED":
            status = "FAILED_CITATION"

    # 4. Placeholder leak check
    if re.search(r"\{\{.*?\}\}|\[INSERT|\[NAME|\[COMPANY", body_text or "", re.I):
        issues.append("Unresolved template placeholder found in draft.")
        status = "FAILED_COMPLIANCE"

    # 5. Compliance opt-out check for email
    if channel == "EMAIL" and require_opt_out:
        if not any(kw in text_lower for kw in ("unsubscribe", "opt out", "opt-out", "stop emailing", "no thanks", "prefer not")):
            issues.append("Missing clear opt-out/unsubscribe instruction in email footer.")
            status = "FAILED_COMPLIANCE"

    return ValidationResult(passed=(len(issues) == 0), status=status, issues=issues)
