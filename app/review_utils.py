from typing import Any


SEVERITY_WEIGHTS = {
    "LOW": 3,
    "MEDIUM": 10,
    "HIGH": 25,
}

SUPPRESSED_PYLINT_CODES = {
    "C0114",  # missing-module-docstring
    "C0115",  # missing-class-docstring
    "C0116",  # missing-function-docstring
    "R0903",  # too-few-public-methods
    "E0402",  # relative-beyond-top-level (often false positive in temp-file context)
    "C0304",  # missing-final-newline (noise in temp/generated benchmark files)
}

SUPPRESSED_FINDING_TYPES = {
    "MISSING-FINAL-NEWLINE",
}


def filter_reviewable_findings(findings: list[dict]) -> tuple[list[dict], list[dict]]:
    kept = []
    suppressed = []

    for finding in findings:
        source = finding.get("source")
        tool_code = finding.get("tool_code")
        finding_type = finding.get("type")

        if source == "pylint" and tool_code in SUPPRESSED_PYLINT_CODES:
            suppressed.append(finding)
        elif finding_type in SUPPRESSED_FINDING_TYPES:
            suppressed.append(finding)
        else:
            kept.append(finding)

    return kept, suppressed


def finding_weight(finding: dict) -> int:
    severity = finding.get("severity", "LOW")
    source = finding.get("source", "unknown")
    tool_code = finding.get("tool_code")
    finding_type = finding.get("type")

    base = SEVERITY_WEIGHTS.get(severity, 3)

    if source == "bandit":
        base += 8
    elif source == "custom":
        base += 5
    elif source == "ruff":
        base += 2
    elif source == "pylint":
        base += 0

    # Downweight protected-access in framework-ish code
    if source == "pylint" and tool_code == "W0212":
        base = max(2, base - 5)

    # Explicit escalation for especially risky patterns
    if finding_type in {
        "EVAL_USAGE",
        "HARDCODED_SECRET",
        "SUBPROCESS_SHELL_TRUE",
        "SQL_INJECTION_PATTERN",
    }:
        base += 10

    # Bandit eval finding should also weigh higher even if tool marks it MEDIUM
    if source == "bandit" and tool_code == "B307":
        base += 8

    return max(1, base)


def calculate_risk_score(findings: list[dict]) -> int:
    return sum(finding_weight(finding) for finding in findings)


def classify_overall_risk(score: int) -> str:
    if score >= 60:
        return "HIGH"
    elif score >= 15:
        return "MEDIUM"
    return "LOW"


def approval_recommendation_from_risk(risk: str, high_count: int) -> str:
    if high_count >= 2:
        return "BLOCK"
    if risk == "HIGH":
        return "BLOCK"
    elif risk == "MEDIUM":
        return "REVIEW"
    return "APPROVE"


def flatten_changed_line_findings(analysis_results: list[dict]) -> list[dict]:
    all_findings = []

    for file_result in analysis_results:
        file_findings = file_result.get("findings", [])
        all_findings.extend(file_findings)

    return all_findings


def build_review_summary(analysis_results: list[dict], pr_url: str) -> dict[str, Any]:
    changed_line_findings = flatten_changed_line_findings(analysis_results)
    reviewable_findings, suppressed_findings = filter_reviewable_findings(changed_line_findings)

    risk_score = calculate_risk_score(reviewable_findings)
    overall_risk = classify_overall_risk(risk_score)

    high_count = sum(1 for f in reviewable_findings if f.get("severity") == "HIGH")
    medium_count = sum(1 for f in reviewable_findings if f.get("severity") == "MEDIUM")
    low_count = sum(1 for f in reviewable_findings if f.get("severity") == "LOW")

    approval_recommendation = approval_recommendation_from_risk(overall_risk, high_count)

    summary = generate_summary_text(
        findings=reviewable_findings,
        overall_risk=overall_risk,
        approval_recommendation=approval_recommendation,
        suppressed_count=len(suppressed_findings),
    )

    structured_findings = build_structured_findings(reviewable_findings)
    suppressed_structured = build_structured_findings(suppressed_findings)

    review_draft = build_reviewer_draft(
        reviewable_findings=reviewable_findings,
        suppressed_findings=suppressed_findings,
        overall_risk=overall_risk,
        approval_recommendation=approval_recommendation,
    )

    return {
        "pr_url": pr_url,
        "overall_risk": overall_risk,
        "risk_score": risk_score,
        "approval_recommendation": approval_recommendation,
        "total_changed_line_findings_raw": len(changed_line_findings),
        "total_reviewable_findings": len(reviewable_findings),
        "suppressed_findings_count": len(suppressed_findings),
        "summary": summary,
        "findings": structured_findings,
        "suppressed_findings": suppressed_structured,
        "review_draft": review_draft,
    }


def generate_summary_text(
    findings: list[dict],
    overall_risk: str,
    approval_recommendation: str,
    suppressed_count: int,
) -> str:
    if not findings:
        if suppressed_count > 0:
            return (
                f"No actionable issues were detected after filtering changed-line findings. "
                f"{suppressed_count} noisy/static-analysis finding(s) were suppressed as likely non-actionable."
            )
        return (
            "No issues were detected on changed lines. "
            "Static analysis found no actionable findings introduced by this PR."
        )

    total = len(findings)
    high_count = sum(1 for f in findings if f.get("severity") == "HIGH")
    medium_count = sum(1 for f in findings if f.get("severity") == "MEDIUM")
    low_count = sum(1 for f in findings if f.get("severity") == "LOW")

    noise_note = (
        f" {suppressed_count} noisy/static-analysis finding(s) were suppressed."
        if suppressed_count > 0
        else ""
    )

    return (
        f"This PR has {total} reviewable changed-line finding(s): "
        f"{high_count} HIGH, {medium_count} MEDIUM, {low_count} LOW. "
        f"Overall risk is {overall_risk}, recommendation: {approval_recommendation}."
        f"{noise_note}"
    )


def build_structured_findings(findings: list[dict]) -> list[dict]:
    structured = []

    for finding in findings:
        structured.append(
            {
                "file": finding.get("file"),
                "line": finding.get("line"),
                "severity": finding.get("severity"),
                "source": finding.get("source"),
                "type": finding.get("type"),
                "tool_code": finding.get("tool_code"),
                "description": finding.get("description"),
                "suggestion": finding.get("suggestion"),
                "confidence": finding.get("confidence"),
            }
        )

    severity_order = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}
    structured.sort(
        key=lambda x: (
            severity_order.get(x.get("severity", "LOW"), 99),
            x.get("file") or "",
            x.get("line") or 0,
        )
    )

    return structured


# -------------------------
# REVIEWER DRAFT LAYER
# -------------------------
def build_reviewer_draft(
    reviewable_findings: list[dict],
    suppressed_findings: list[dict],
    overall_risk: str,
    approval_recommendation: str,
) -> dict[str, Any]:
    headline = build_headline(reviewable_findings, approval_recommendation)
    overall_comment = build_overall_comment(
        reviewable_findings=reviewable_findings,
        suppressed_findings=suppressed_findings,
        overall_risk=overall_risk,
        approval_recommendation=approval_recommendation,
    )
    inline_comments = build_grouped_inline_comments(reviewable_findings)
    final_recommendation = approval_recommendation

    return {
        "headline": headline,
        "overall_comment": overall_comment,
        "inline_comments": inline_comments,
        "final_recommendation": final_recommendation,
    }


def build_headline(reviewable_findings: list[dict], approval_recommendation: str) -> str:
    count = len(reviewable_findings)

    if count == 0:
        return f"PR review completed: no actionable issues found ({approval_recommendation})"

    return f"PR review completed: {count} reviewable issue(s) found ({approval_recommendation})"


def build_overall_comment(
    reviewable_findings: list[dict],
    suppressed_findings: list[dict],
    overall_risk: str,
    approval_recommendation: str,
) -> str:
    if not reviewable_findings:
        if suppressed_findings:
            return (
                f"No actionable changed-line issues remain after filtering. "
                f"{len(suppressed_findings)} noisy/static-analysis issue(s) were suppressed. "
                f"Recommendation: {approval_recommendation}."
            )
        return (
            f"No actionable changed-line issues were detected. "
            f"Recommendation: {approval_recommendation}."
        )

    total = len(reviewable_findings)
    high_count = sum(1 for f in reviewable_findings if f.get("severity") == "HIGH")
    medium_count = sum(1 for f in reviewable_findings if f.get("severity") == "MEDIUM")
    low_count = sum(1 for f in reviewable_findings if f.get("severity") == "LOW")

    dominant_types = summarize_dominant_issue_types(reviewable_findings)

    noise_note = ""
    if suppressed_findings:
        noise_note = f" {len(suppressed_findings)} noisy/static-analysis issue(s) were suppressed."

    return (
        f"I found {total} reviewable changed-line issue(s) "
        f"({high_count} HIGH, {medium_count} MEDIUM, {low_count} LOW). "
        f"Overall risk is {overall_risk}. "
        f"Most notable issue categories: {dominant_types}. "
        f"Recommendation: {approval_recommendation}.{noise_note}"
    )


def summarize_dominant_issue_types(findings: list[dict]) -> str:
    if not findings:
        return "none"

    counts = {}
    for finding in findings:
        key = finding.get("type", "UNKNOWN")
        counts[key] = counts.get(key, 0) + 1

    sorted_types = sorted(counts.items(), key=lambda x: (-x[1], x[0]))
    top_types = [issue_type for issue_type, _ in sorted_types[:3]]

    return ", ".join(top_types)


# -------------------------
# GROUPED INLINE COMMENTS
# -------------------------
def build_grouped_inline_comments(findings: list[dict]) -> list[dict]:
    """
    Group findings by (file, issue type, source, tool_code), then combine lines.
    This reduces repetitive comments.
    """
    if not findings:
        return []

    grouped = {}

    for finding in findings:
        key = (
            finding.get("file"),
            finding.get("type"),
            finding.get("source"),
            finding.get("tool_code"),
        )
        grouped.setdefault(key, []).append(finding)

    comments = []

    for (file_path, issue_type, source, tool_code), group in grouped.items():
        lines = sorted(
            [f.get("line") for f in group if isinstance(f.get("line"), int)]
        )

        highest_severity = get_highest_severity(group)
        comment_text = generate_grouped_comment_text(
            issue_type=issue_type,
            source=source,
            tool_code=tool_code,
            findings_group=group,
            lines=lines,
        )

        comments.append(
            {
                "file": file_path,
                "lines": lines,
                "severity": highest_severity,
                "issue_type": issue_type,
                "comment": comment_text,
            }
        )

    severity_order = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}
    comments.sort(
        key=lambda x: (
            severity_order.get(x.get("severity", "LOW"), 99),
            x.get("file") or "",
            x.get("lines")[0] if x.get("lines") else 0,
        )
    )

    return comments


def get_highest_severity(findings_group: list[dict]) -> str:
    severity_rank = {"LOW": 1, "MEDIUM": 2, "HIGH": 3}
    highest = "LOW"

    for finding in findings_group:
        sev = finding.get("severity", "LOW")
        if severity_rank.get(sev, 0) > severity_rank.get(highest, 0):
            highest = sev

    return highest


def generate_grouped_comment_text(
    issue_type: str,
    source: str,
    tool_code: str | None,
    findings_group: list[dict],
    lines: list[int],
) -> str:
    """
    Generate one combined reviewer-style comment for a grouped issue family.
    """
    line_text = format_lines_for_comment(lines)
    sample_finding = findings_group[0]
    description = sample_finding.get("description", "Issue detected.")
    suggestion = sample_finding.get("suggestion", "Please review this change.")

    # Special case: Pylint protected access
    if source == "pylint" and tool_code == "W0212":
        return (
            f"This change introduces protected member access on {line_text}. "
            f"This can be acceptable in framework/internal code, but it’s worth confirming "
            f"that this access pattern is intentional and consistent with project conventions."
        )

    # Bandit-specific grouped message
    if source == "bandit":
        return (
            f"Security-related finding ({issue_type}) detected on {line_text}. "
            f"{description} Suggested action: {suggestion}"
        )

    # Custom rule grouped message
    if source == "custom":
        return (
            f"Custom policy check ({issue_type}) triggered on {line_text}. "
            f"{description} Suggested action: {suggestion}"
        )

    return (
        f"{issue_type} detected on {line_text}. "
        f"{description} Suggested action: {suggestion}"
    )


def format_lines_for_comment(lines: list[int]) -> str:
    """
    Format line list for readable reviewer comments.
    """
    if not lines:
        return "the affected lines"

    if len(lines) == 1:
        return f"line {lines[0]}"

    if len(lines) <= 5:
        joined = ", ".join(str(x) for x in lines)
        return f"lines {joined}"

    return f"{len(lines)} lines in this file"