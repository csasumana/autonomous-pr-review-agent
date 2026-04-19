import json
import requests
from typing import Any

from app.config import LLM_PROVIDER, LLM_API_KEY, LLM_MODEL


def llm_available() -> bool:
    return bool(LLM_PROVIDER and LLM_API_KEY and LLM_MODEL)


def get_provider_config() -> tuple[str | None, dict[str, str] | None]:
    """
    Returns (base_url, headers) for supported providers.
    We use OpenAI-compatible chat completions format.
    """
    if not llm_available():
        return None, None

    if LLM_PROVIDER == "groq":
        return (
            "https://api.groq.com/openai/v1/chat/completions",
            {
                "Authorization": f"Bearer {LLM_API_KEY}",
                "Content-Type": "application/json",
            },
        )

    if LLM_PROVIDER == "openai":
        return (
            "https://api.openai.com/v1/chat/completions",
            {
                "Authorization": f"Bearer {LLM_API_KEY}",
                "Content-Type": "application/json",
            },
        )

    if LLM_PROVIDER == "openrouter":
        return (
            "https://openrouter.ai/api/v1/chat/completions",
            {
                "Authorization": f"Bearer {LLM_API_KEY}",
                "Content-Type": "application/json",
            },
        )

    return None, None


def build_llm_review_payload(review_summary: dict[str, Any]) -> dict[str, Any]:
    review_draft = review_summary.get("review_draft", {})

    return {
        "overall_risk": review_summary.get("overall_risk"),
        "approval_recommendation": review_summary.get("approval_recommendation"),
        "risk_score": review_summary.get("risk_score"),
        "summary": review_summary.get("summary"),
        "findings": review_summary.get("findings", []),
        "suppressed_findings_count": review_summary.get("suppressed_findings_count", 0),
        "review_draft": {
            "headline": review_draft.get("headline"),
            "overall_comment": review_draft.get("overall_comment"),
            "inline_comments": review_draft.get("inline_comments", []),
            "final_recommendation": review_draft.get("final_recommendation"),
        },
    }


def build_markdown_review_from_summary(
    review_summary: dict[str, Any],
    refined_summary: str | None,
    reviewer_rationale: str | None,
) -> str:
    """
    Deterministically generate GitHub-ready markdown.
    This is safer than asking the LLM to emit a giant markdown string inside JSON.
    """
    review_draft = review_summary.get("review_draft", {})
    findings = review_summary.get("findings", [])
    recommendation = review_summary.get("approval_recommendation", "REVIEW")
    overall_risk = review_summary.get("overall_risk", "UNKNOWN")

    lines = []
    lines.append("## Automated PR Review")
    lines.append("")
    lines.append(f"**Recommendation:** `{recommendation}`")
    lines.append(f"**Overall Risk:** `{overall_risk}`")
    lines.append("")

    if refined_summary:
        lines.append("### Refined Summary")
        lines.append(refined_summary)
        lines.append("")

    if reviewer_rationale:
        lines.append("### Reviewer Rationale")
        lines.append(reviewer_rationale)
        lines.append("")

    lines.append("### Top Findings")
    if findings:
        for f in findings[:5]:
            lines.append(
                f"- **{f.get('severity', 'UNKNOWN')}** | `{f.get('type', 'UNKNOWN')}` | "
                f"`{f.get('file', 'unknown')}:{f.get('line', '?')}` — {f.get('description', '')}"
            )
    else:
        lines.append("- No reviewable findings.")

    lines.append("")
    lines.append("### Final Recommendation")
    lines.append(review_draft.get("overall_comment", "Review completed."))

    return "\n".join(lines)


def extract_json_object(text: str) -> dict[str, Any]:
    """
    Robustly extract a JSON object from LLM output.
    Handles:
    - pure JSON
    - markdown fenced JSON
    - extra prose before/after JSON
    """
    text = text.strip()

    # Remove code fences if present
    if text.startswith("```"):
        text = text.replace("```json", "").replace("```", "").strip()

    # Try direct parse first
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    # Try extracting first JSON object span
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        candidate = text[start:end + 1]
        return json.loads(candidate)

    raise ValueError("LLM did not return valid JSON.")


def call_llm_refinement(review_summary: dict[str, Any]) -> dict[str, Any]:
    """
    Provider-agnostic LLM refinement.
    The LLM never changes the deterministic recommendation.
    """
    if not llm_available():
        return {
            "enabled": False,
            "provider": None,
            "status": "SKIPPED_NO_PROVIDER_OR_KEY",
            "model": None,
            "refined_summary": None,
            "reviewer_rationale": None,
            "markdown_review": build_markdown_review_from_summary(
                review_summary, None, None
            ),
        }

    base_url, headers = get_provider_config()

    if not base_url or not headers:
        return {
            "enabled": False,
            "provider": LLM_PROVIDER,
            "status": "SKIPPED_UNSUPPORTED_PROVIDER",
            "model": LLM_MODEL,
            "refined_summary": None,
            "reviewer_rationale": None,
            "markdown_review": build_markdown_review_from_summary(
                review_summary, None, None
            ),
        }

    payload = build_llm_review_payload(review_summary)

    system_prompt = (
        "You are a senior Python code reviewer. "
        "You must ONLY use the provided structured findings. "
        "Do not invent new issues. "
        "Do not contradict the provided approval recommendation. "
        "Return ONLY valid JSON."
    )

    user_prompt = f"""
You are given grounded static-analysis review results for a pull request.

Use ONLY the JSON below:
{json.dumps(payload, indent=2)}

Return STRICT JSON with exactly these keys:
- refined_summary
- reviewer_rationale

Requirements:
- refined_summary: 2-4 sentence polished summary for engineering stakeholders
- reviewer_rationale: 2-4 sentence explanation of why the recommendation makes sense
- Do NOT add any extra keys
- Do NOT wrap in markdown fences
- Do NOT add prose before or after the JSON
- Do NOT add new issues
- Keep recommendation aligned with the given approval_recommendation
"""

    request_body = {
        "model": LLM_MODEL,
        "temperature": 0.2,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }

    try:
        response = requests.post(
            base_url,
            headers=headers,
            json=request_body,
            timeout=45,
        )
        response.raise_for_status()

        data = response.json()
        content = data["choices"][0]["message"]["content"]

        parsed = extract_json_object(content)

        refined_summary = parsed.get("refined_summary")
        reviewer_rationale = parsed.get("reviewer_rationale")
        markdown_review = build_markdown_review_from_summary(
            review_summary,
            refined_summary,
            reviewer_rationale,
        )

        return {
            "enabled": True,
            "provider": LLM_PROVIDER,
            "status": "SUCCESS",
            "model": LLM_MODEL,
            "refined_summary": refined_summary,
            "reviewer_rationale": reviewer_rationale,
            "markdown_review": markdown_review,
        }

    except Exception as e:
        # Graceful fallback: still return deterministic markdown
        return {
            "enabled": True,
            "provider": LLM_PROVIDER,
            "status": f"ERROR: {str(e)}",
            "model": LLM_MODEL,
            "refined_summary": None,
            "reviewer_rationale": None,
            "markdown_review": build_markdown_review_from_summary(
                review_summary, None, None
            ),
        }