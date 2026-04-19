# 🔍 Autonomous PR Review Agent

An end-to-end **agentic code review system** that takes a GitHub Pull Request URL, fetches the PR diff, reconstructs changed Python files, runs static analysis (**Bandit + Ruff + Pylint + custom policy checks**), generates a structured review, and routes high-impact outcomes through a **Human-in-the-Loop (HITL)** approval workflow using **LangGraph**.

This project demonstrates **production-minded agent design**:
- deterministic static analysis for reliability
- LLM refinement for reviewer-friendly summaries
- explicit workflow routing via LangGraph
- human approval gate before finalizing risky reviews
- benchmark-driven tuning using real PRs + synthetic high-risk cases
- Streamlit UI for interactive demo
- audit logging for human decisions

---

## 🚀 Why this project matters

Most “AI code review” demos are just wrappers around an LLM prompt.

This project is different:
- It uses **real GitHub PR data**
- It performs **actual static analysis**
- It filters findings to **changed lines only**
- It applies **risk scoring + routing logic**
- It uses a **Human-in-the-Loop checkpoint** before final review actions
- It supports **APPROVE / EDIT / REJECT** decisions with an audit trail

This makes it closer to a **real internal engineering tool** than a toy chatbot.

---

## ✨ Features

### Core PR Review Pipeline
- Accepts a GitHub PR URL
- Parses owner / repo / PR number
- Fetches changed files from GitHub REST API
- Filters to Python files only
- Reconstructs full file contents using GitHub `contents_url`
- Extracts changed line numbers from unified diffs
- Runs analyzers only on relevant Python files
- Filters findings to **changed lines only**

### Static Analysis Stack
- **Bandit** for security issues
- **Ruff** for fast lint / correctness checks
- **Pylint** for quality and maintainability checks
- **Custom detectors** for:
  - hardcoded secrets
  - SQL injection-like query construction
  - `eval()` usage
  - `subprocess.run(..., shell=True)`
  - `requests` without timeout
  - bare `except:`
  - `print()` in production code
  - TODO / FIXME comments

### Review Intelligence
- Unified normalized finding schema
- Severity-aware weighting
- Risk score computation
- Overall risk classification: `LOW / MEDIUM / HIGH`
- Approval recommendation:
  - `APPROVE`
  - `REVIEW`
  - `BLOCK`

### Agentic Workflow (LangGraph)
- Deterministic review summary node
- Optional LLM refinement node (provider-agnostic)
- Workflow routing:
  - `AUTO_APPROVE`
  - `NEEDS_REVIEW`
  - `BLOCK`
- Resume workflow for human review decisions:
  - `APPROVE`
  - `EDIT`
  - `REJECT`

### Human-in-the-Loop (HITL)
- Streamlit review UI
- Pending review queue
- Human can:
  - approve generated review
  - edit the review before approval
  - reject / request changes
- Audit trail stored in `audit_log.json`

### Evaluation
- Hybrid benchmark suite:
  - real open-source PRs
  - synthetic high-risk Python cases
- Used benchmark results to:
  - improve false-negative handling (`eval`, secrets)
  - suppress noisy findings (`C0304`, missing final newline)
  - validate routing logic and human review behavior

---

## 🧱 Architecture

```text
PR URL Input
   ↓
GitHub REST API (PR files + contents_url)
   ↓
Python File Filtering + Diff Parsing
   ↓
Changed-Line Extraction
   ↓
Static Analysis Layer
(Bandit + Ruff + Pylint + Custom Rules)
   ↓
Normalized Findings + Risk Scoring
   ↓
Deterministic Review Summary
   ↓
Optional LLM Refinement
   ↓
LangGraph Routing
 ├── AUTO_APPROVE
 ├── NEEDS_REVIEW → Human-in-the-Loop Queue
 └── BLOCK
   ↓
Resume Review Flow
 ├── APPROVE
 ├── EDIT
 └── REJECT
   ↓
Final Review + Audit Log

🛠️ Tech Stack
Python
FastAPI
LangGraph
Streamlit
GitHub REST API
Bandit
Ruff
Pylint
Groq (optional LLM provider for refinement)
Pydantic
📂 Project Structure
autonomous-pr-review-agent/
│
├── app/
│   ├── main.py
│   ├── config.py
│   ├── graph_state.py
│   ├── langgraph_flow.py
│   ├── graph_nodes.py
│   ├── github_utils.py
│   ├── file_utils.py
│   ├── diff_utils.py
│   ├── analyzer_utils.py
│   ├── review_utils.py
│   ├── llm_utils.py
│   ├── audit_utils.py
│   └── utils.py
│
├── benchmarks/
│   ├── benchmark_cases.json
│   ├── run_benchmarks.py
│   └── benchmark_report.json
│
├── synthetic_prs/
│   ├── safe_refactor.py
│   ├── hardcoded_secret.py
│   ├── subprocess_shell_true.py
│   ├── eval_usage.py
│   ├── sql_concat.py
│   └── requests_no_timeout.py
│
├── streamlit_app.py
├── audit_log.json
├── requirements.txt
├── .env.example
└── README.md
⚙️ Setup
1) Clone the repo
git clone <your-repo-url>
cd autonomous-pr-review-agent
2) Create and activate virtual environment
python -m venv myvenv

Windows (PowerShell):

myvenv\Scripts\activate

Mac/Linux:

source myvenv/bin/activate
3) Install dependencies
pip install -r requirements.txt
4) Create .env

Create a .env file in the project root:

GITHUB_TOKEN=your_github_token_here
GROQ_API_KEY=your_groq_api_key_here
LLM_PROVIDER=groq
GROQ_MODEL=llama-3.3-70b-versatile

If you don’t want LLM refinement, you can leave the Groq variables empty.
The project still works with deterministic review generation.

🔐 GitHub Token Scopes (Minimum Required)

Use a Personal Access Token (classic) with only the minimum scopes:

public_repo → for public repositories
repo → only if you need to review private repositories

Avoid selecting all scopes. This project only needs repository read access.

▶️ Run the API
uvicorn app.main:app --reload

API will start at:

http://127.0.0.1:8000
🖥️ Run the Streamlit UI

In a second terminal:

streamlit run streamlit_app.py
📡 API Endpoints
POST /review-pr

Start a PR review.

Request

{
  "pr_url": "https://github.com/django/django/pull/19037"
}

Response (example)

{
  "status": "success",
  "review_id": "uuid",
  "pr_url": "https://github.com/django/django/pull/19037",
  "workflow_decision": "NEEDS_REVIEW",
  "final_action": "QUEUED_FOR_HUMAN_REVIEW",
  "review_draft": {
    "overall_risk": "MEDIUM",
    "approval_recommendation": "REVIEW",
    "summary": "This PR introduces reviewable changed-line issues..."
  }
}
POST /resume-review

Resume a pending review with a human decision.

APPROVE

{
  "review_id": "uuid",
  "human_decision": "APPROVE"
}

EDIT

{
  "review_id": "uuid",
  "human_decision": "EDIT",
  "edited_review_markdown": "Human-reviewed edit: clarified reviewer wording."
}

REJECT

{
  "review_id": "uuid",
  "human_decision": "REJECT",
  "human_notes": "Rejected for manual follow-up."
}
GET /pending-reviews

List unresolved human review items.

🧪 Benchmarking

Run the benchmark suite:

python benchmarks/run_benchmarks.py
Benchmark Design

The benchmark uses a hybrid evaluation strategy:

Real PR cases
realistic GitHub diffs
validates API + parsing + routing on open-source PRs
Synthetic Python cases
deterministic high-risk patterns
validates security / quality detection for:
eval()
hardcoded secrets
shell=True
SQL string concatenation
requests without timeout
safe refactors
Why hybrid benchmarking?

A large scraped dataset is noisy and hard to label.
Instead, this project uses a small, curated, defensible benchmark that is easier to explain in interviews and more useful for targeted quality tuning.

📊 Benchmark Results

Replace this section with your latest real screenshot or numbers before final push.

Example summary:

8 / 8 benchmark cases passed
2 / 2 real PR cases passed
6 / 6 synthetic cases passed

Key improvements driven by benchmarking:

Added explicit eval() escalation
Added stronger hardcoded secret detection
Added custom SQL injection pattern checks
Suppressed noisy static-analysis findings like C0304
🧾 Human-in-the-Loop Decisions

The agent supports three human review outcomes:

APPROVE
accepts the generated draft review as-is
EDIT
allows a human reviewer to modify the review text before approval
REJECT
discards approval and requests changes / manual follow-up

All decisions are recorded in:

audit_log.json

Each audit entry stores:

event type
review ID
PR URL
draft review
human decision
final action
optional human notes
timestamp

💡 Key Engineering Decisions
1) Changed-line-only filtering

Static analyzers often surface pre-existing issues in untouched code.
This project filters findings to changed lines only to reduce noise and better reflect PR-introduced risk.

2) Deterministic before generative

The approval recommendation is derived from deterministic analyzers + scoring, not directly from the LLM.
The LLM only improves presentation and reviewer rationale.

3) Human-in-the-Loop for high-impact actions

Instead of auto-posting risky reviews, the system queues reviewable cases for a human decision.
This is safer and more realistic for production agent workflows.

4) Benchmark-driven iteration

Instead of blindly adding rules, the project uses a curated benchmark suite to identify:

false negatives
noisy findings
weak routing behavior
🧠 What I learned
How to integrate GitHub PR metadata and file reconstruction
How to normalize outputs from multiple static analysis tools
How to design a risk scoring and routing layer
How to orchestrate multi-step agent workflows with LangGraph
How to implement Human-in-the-Loop approval safely
How to use benchmark-driven tuning instead of random feature creep
🔮 Future Improvements

Potential next steps (not required for current portfolio version):

Persist pending reviews in a real database instead of in-memory storage
Post review comments directly back to GitHub
Add Docker / Docker Compose
Add richer artifact export (Markdown / JSON reports)
Add role-based access / authentication
Expand benchmark suite with additional repos and edge cases
📌 Resume Summary

Built an Autonomous PR Review Agent that reviews GitHub pull requests using static analysis, risk scoring, LangGraph workflow routing, and a Human-in-the-Loop approval system with Streamlit UI and audit logging.