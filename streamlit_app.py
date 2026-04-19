import json
import requests
import streamlit as st

API_BASE = "http://127.0.0.1:8000"


st.set_page_config(page_title="Autonomous PR Review Agent", layout="wide")

st.title("🔍 Autonomous PR Review Agent")
st.caption("FastAPI + LangGraph + HITL + Audit Log")


def pretty_json(data):
    st.json(data, expanded=False)


def render_findings(review_draft: dict):
    findings = review_draft.get("findings", [])
    if not findings:
        st.success("No reviewable findings.")
        return

    st.subheader("Findings")
    for idx, finding in enumerate(findings, start=1):
        with st.expander(
            f"{idx}. {finding.get('severity', 'UNKNOWN')} | "
            f"{finding.get('file', 'unknown')}:{finding.get('line', '-')}"
        ):
            st.write(f"**Type:** {finding.get('type')}")
            st.write(f"**Source:** {finding.get('source')}")
            st.write(f"**Tool Code:** {finding.get('tool_code')}")
            st.write(f"**Description:** {finding.get('description')}")
            st.write(f"**Suggestion:** {finding.get('suggestion')}")
            st.write(f"**Confidence:** {finding.get('confidence')}")


def render_review_draft(review_draft: dict):
    if not review_draft:
        st.warning("No review draft returned.")
        return

    st.subheader("Review Summary")
    st.write(f"**Overall Risk:** {review_draft.get('overall_risk')}")
    st.write(f"**Recommendation:** {review_draft.get('approval_recommendation')}")
    st.write(f"**Summary:** {review_draft.get('summary')}")

    render_findings(review_draft)

    review_draft_block = review_draft.get("review_draft", {})
    if review_draft_block:
        st.subheader("Reviewer Draft")
        st.write(f"**Headline:** {review_draft_block.get('headline')}")
        st.write("**Overall Comment:**")
        st.code(review_draft_block.get("overall_comment", ""), language="markdown")

        inline_comments = review_draft_block.get("inline_comments", [])
        if inline_comments:
            st.subheader("Grouped Inline Comments")
            for c in inline_comments:
                with st.expander(
                    f"{c.get('severity')} | {c.get('file')} | lines {c.get('lines')}"
                ):
                    st.write(f"**Issue Type:** {c.get('issue_type')}")
                    st.write(c.get("comment", ""))


# Session state init
if "last_review_response" not in st.session_state:
    st.session_state.last_review_response = None

if "pending_reviews" not in st.session_state:
    st.session_state.pending_reviews = []


with st.sidebar:
    st.header("API Controls")
    if st.button("Check API Health"):
        try:
            response = requests.get(f"{API_BASE}/health", timeout=10)
            if response.status_code == 200:
                st.success("API is healthy.")
            else:
                st.error(f"API unhealthy: {response.text}")
        except Exception as e:
            st.error(f"API not reachable: {e}")

    if st.button("Refresh Pending Reviews"):
        try:
            response = requests.get(f"{API_BASE}/pending-reviews", timeout=20)
            data = response.json()
            st.session_state.pending_reviews = data.get("pending_reviews", [])
            st.success(f"Loaded {data.get('count', 0)} pending review(s).")
        except Exception as e:
            st.error(f"Failed to load pending reviews: {e}")


st.subheader("1) Run a PR Review")
pr_url = st.text_input(
    "GitHub PR URL",
    placeholder="https://github.com/django/django/pull/19037",
)

if st.button("Run Review", type="primary"):
    if not pr_url.strip():
        st.error("Please enter a PR URL.")
    else:
        try:
            response = requests.post(
                f"{API_BASE}/review-pr",
                json={"pr_url": pr_url.strip()},
                timeout=180,
            )
            data = response.json()
            st.session_state.last_review_response = data

            if response.status_code == 200:
                st.success("Review completed.")
            else:
                st.error(f"Review failed: {data}")
        except Exception as e:
            st.error(f"Error calling API: {e}")


if st.session_state.last_review_response:
    st.divider()
    st.subheader("Latest Review Result")

    latest = st.session_state.last_review_response
    pretty_json(
        {
            "status": latest.get("status"),
            "review_id": latest.get("review_id"),
            "workflow_decision": latest.get("workflow_decision"),
            "final_action": latest.get("final_action"),
            "pr_url": latest.get("pr_url"),
        }
    )

    review_draft = latest.get("review_draft")
    if review_draft:
        render_review_draft(review_draft)

    result = latest.get("result", {})
    if result:
        with st.expander("Full Raw Result"):
            st.code(json.dumps(result, indent=2), language="json")


st.divider()
st.subheader("2) Pending Human Reviews (APPROVE / EDIT / REJECT)")

if not st.session_state.pending_reviews:
    st.info("Click 'Refresh Pending Reviews' in the sidebar to load pending reviews.")

for pending in st.session_state.pending_reviews:
    review_id = pending.get("review_id")
    pr_url_val = pending.get("pr_url")
    draft_review = pending.get("draft_review")

    with st.container(border=True):
        st.write(f"**Review ID:** {review_id}")
        st.write(f"**PR URL:** {pr_url_val}")

        if draft_review:
            render_review_draft(draft_review)

        decision = st.selectbox(
            f"Decision for {review_id}",
            ["APPROVE", "EDIT", "REJECT"],
            key=f"decision_{review_id}",
        )

        edited_text = None
        if decision == "EDIT":
            default_text = ""
            if draft_review:
                review_draft_block = draft_review.get("review_draft", {})
                default_text = review_draft_block.get("overall_comment", "")
            edited_text = st.text_area(
                f"Edited Review Markdown ({review_id})",
                value=default_text,
                height=180,
                key=f"edit_text_{review_id}",
            )

        human_notes = st.text_area(
            f"Optional Human Notes ({review_id})",
            value="",
            height=100,
            key=f"notes_{review_id}",
        )

        if st.button(f"Submit Decision for {review_id}", key=f"submit_{review_id}"):
            payload = {
                "review_id": review_id,
                "human_decision": decision,
                "human_notes": human_notes if human_notes.strip() else None,
            }

            if decision == "EDIT":
                payload["edited_review_markdown"] = edited_text

            try:
                response = requests.post(
                    f"{API_BASE}/resume-review",
                    json=payload,
                    timeout=120,
                )
                data = response.json()

                if response.status_code == 200:
                    st.success(f"Decision submitted: {decision}")
                    st.write("### Final Result")
                    st.code(json.dumps(data, indent=2), language="json")

                    # Refresh pending list after successful decision
                    refresh = requests.get(f"{API_BASE}/pending-reviews", timeout=20)
                    refresh_data = refresh.json()
                    st.session_state.pending_reviews = refresh_data.get("pending_reviews", [])
                else:
                    st.error(f"Resume failed: {data}")
            except Exception as e:
                st.error(f"Error submitting decision: {e}")