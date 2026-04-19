import json
import os
import sys
import time
from pathlib import Path

# Allow imports from project root
CURRENT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = CURRENT_DIR.parent
sys.path.append(str(PROJECT_ROOT))

from app.analyzer_utils import analyze_python_file
from app.review_utils import build_review_summary
from app.langgraph_flow import pr_review_graph


def load_json(path: Path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def evaluate_real_pr_cases():
    cases_path = CURRENT_DIR / "real_pr_cases.json"
    cases = load_json(cases_path)

    results = []

    print("\n=== Running REAL PR benchmark cases ===")

    for case in cases:
        name = case["name"]
        pr_url = case["pr_url"]

        start = time.time()

        try:
            final_state = pr_review_graph.invoke(
                {
                    "pr_url": pr_url,
                    "workflow_path": [],
                }
            )

            duration = round(time.time() - start, 2)

            review_summary = final_state.get("review_summary", {})
            actual_recommendation = review_summary.get("approval_recommendation")
            actual_workflow_decision = final_state.get("workflow_decision")
            actual_final_action = final_state.get("final_action")
            actual_reviewable_findings = review_summary.get("total_reviewable_findings", 0)

            recommendation_match = (
                actual_recommendation == case["expected_approval_recommendation"]
            )
            workflow_match = (
                actual_workflow_decision == case["expected_workflow_decision"]
            )
            final_action_match = (
                actual_final_action == case["expected_final_action"]
            )
            findings_in_range = (
                case["expected_min_reviewable_findings"]
                <= actual_reviewable_findings
                <= case["expected_max_reviewable_findings"]
            )

            passed = (
                recommendation_match
                and workflow_match
                and final_action_match
                and findings_in_range
            )

            result = {
                "name": name,
                "type": "real_pr",
                "passed": passed,
                "duration_seconds": duration,
                "expected_recommendation": case["expected_approval_recommendation"],
                "actual_recommendation": actual_recommendation,
                "expected_workflow_decision": case["expected_workflow_decision"],
                "actual_workflow_decision": actual_workflow_decision,
                "expected_final_action": case["expected_final_action"],
                "actual_final_action": actual_final_action,
                "expected_findings_range": [
                    case["expected_min_reviewable_findings"],
                    case["expected_max_reviewable_findings"],
                ],
                "actual_reviewable_findings": actual_reviewable_findings,
                "notes": case.get("notes", ""),
            }

        except Exception as e:
            duration = round(time.time() - start, 2)

            result = {
                "name": name,
                "type": "real_pr",
                "passed": False,
                "duration_seconds": duration,
                "error": str(e),
                "notes": case.get("notes", ""),
            }

        results.append(result)
        print(json.dumps(result, indent=2))

    return results


def evaluate_synthetic_cases():
    cases_path = CURRENT_DIR / "synthetic_cases.json"
    cases = load_json(cases_path)

    results = []

    print("\n=== Running SYNTHETIC benchmark cases ===")

    for case in cases:
        name = case["name"]
        file_path = PROJECT_ROOT / case["file_path"]

        start = time.time()

        try:
            with open(file_path, "r", encoding="utf-8") as f:
                file_content = f.read()

            lines = file_content.splitlines()
            changed_lines = list(range(1, len(lines) + 1))

            analysis_result = analyze_python_file(
                file_content=file_content,
                filename=os.path.basename(file_path),
                changed_lines=changed_lines,
            )

            review_summary = build_review_summary(
                analysis_results=[analysis_result],
                pr_url=f"synthetic://{name}",
            )

            duration = round(time.time() - start, 2)

            actual_recommendation = review_summary.get("approval_recommendation")
            actual_overall_risk = review_summary.get("overall_risk")
            actual_reviewable_findings = review_summary.get("total_reviewable_findings", 0)

            recommendation_match = (
                actual_recommendation == case["expected_approval_recommendation"]
            )
            risk_match = (
                actual_overall_risk == case["expected_overall_risk"]
            )
            findings_in_range = (
                case["expected_min_reviewable_findings"]
                <= actual_reviewable_findings
                <= case["expected_max_reviewable_findings"]
            )

            passed = recommendation_match and risk_match and findings_in_range

            result = {
                "name": name,
                "type": "synthetic",
                "passed": passed,
                "duration_seconds": duration,
                "expected_recommendation": case["expected_approval_recommendation"],
                "actual_recommendation": actual_recommendation,
                "expected_overall_risk": case["expected_overall_risk"],
                "actual_overall_risk": actual_overall_risk,
                "expected_findings_range": [
                    case["expected_min_reviewable_findings"],
                    case["expected_max_reviewable_findings"],
                ],
                "actual_reviewable_findings": actual_reviewable_findings,
                "findings": review_summary.get("findings", []),
                "notes": case.get("notes", ""),
            }

        except Exception as e:
            duration = round(time.time() - start, 2)

            result = {
                "name": name,
                "type": "synthetic",
                "passed": False,
                "duration_seconds": duration,
                "error": str(e),
                "notes": case.get("notes", ""),
            }

        results.append(result)
        print(json.dumps(result, indent=2))

    return results


def summarize_results(all_results):
    total = len(all_results)
    passed = sum(1 for r in all_results if r.get("passed"))
    failed = total - passed

    avg_duration = round(
        sum(r.get("duration_seconds", 0) for r in all_results) / total,
        2
    ) if total else 0

    real_results = [r for r in all_results if r["type"] == "real_pr"]
    synthetic_results = [r for r in all_results if r["type"] == "synthetic"]

    summary = {
        "total_cases": total,
        "passed_cases": passed,
        "failed_cases": failed,
        "pass_rate_percent": round((passed / total) * 100, 2) if total else 0,
        "average_duration_seconds": avg_duration,
        "real_pr_cases": {
            "total": len(real_results),
            "passed": sum(1 for r in real_results if r.get("passed")),
        },
        "synthetic_cases": {
            "total": len(synthetic_results),
            "passed": sum(1 for r in synthetic_results if r.get("passed")),
        },
    }

    return summary


def save_report(all_results, summary):
    output = {
        "summary": summary,
        "results": all_results,
    }

    report_path = CURRENT_DIR / "benchmark_report.json"

    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(output, f, indent=2)

    print("\n=== Benchmark Summary ===")
    print(json.dumps(summary, indent=2))
    print(f"\nSaved benchmark report to: {report_path}")


if __name__ == "__main__":
    real_results = evaluate_real_pr_cases()
    synthetic_results = evaluate_synthetic_cases()

    all_results = real_results + synthetic_results
    summary = summarize_results(all_results)

    save_report(all_results, summary)