import json
import os
import re
import subprocess
import tempfile
from typing import Any


def _write_temp_python_file(file_content: str) -> str:
    """
    Write Python content to a temp file and return the path.
    """
    with tempfile.NamedTemporaryFile(mode="w", suffix=".py", delete=False, encoding="utf-8") as f:
        f.write(file_content)
        return f.name


def _safe_remove_temp_file(path: str) -> None:
    try:
        if path and os.path.exists(path):
            os.remove(path)
    except Exception:
        pass


def normalize_finding(
    *,
    source: str,
    filename: str,
    line: int | None,
    severity: str,
    finding_type: str,
    description: str,
    suggestion: str | None = None,
    confidence: str | None = None,
    code_snippet: str | None = None,
    tool_code: str | None = None,
) -> dict[str, Any]:
    """
    Unified finding schema for all tools.
    """
    return {
        "source": source,                 # bandit / ruff / pylint / custom
        "file": filename,
        "line": line,
        "severity": severity,            # LOW / MEDIUM / HIGH
        "confidence": confidence,        # LOW / MEDIUM / HIGH / None
        "type": finding_type,
        "tool_code": tool_code,          # e.g. B608 / F401 / W0718
        "description": description,
        "suggestion": suggestion,
        "code_snippet": code_snippet,
    }


def filter_findings_to_changed_lines(findings: list[dict], changed_lines: list[int]) -> list[dict]:
    """
    Keep only findings that occur on PR-changed lines.
    """
    changed_line_set = set(changed_lines)
    filtered = []

    for finding in findings:
        line = finding.get("line")
        if isinstance(line, int) and line in changed_line_set:
            filtered.append(finding)

    return filtered


# -------------------------
# BANDIT
# -------------------------
def run_bandit(file_content: str, filename: str) -> list[dict]:
    temp_path = _write_temp_python_file(file_content)

    try:
        result = subprocess.run(
            ["bandit", "-r", temp_path, "-f", "json", "-q"],
            capture_output=True,
            text=True,
            timeout=30,
        )

        stdout = result.stdout.strip()
        if not stdout:
            return []

        data = json.loads(stdout)
        findings = []

        for item in data.get("results", []):
            issue_severity = item.get("issue_severity", "LOW").upper()
            issue_confidence = item.get("issue_confidence", "LOW").upper()
            line_number = item.get("line_number")
            issue_text = item.get("issue_text", "Bandit issue detected")
            test_id = item.get("test_id")
            test_name = item.get("test_name")

            findings.append(
                normalize_finding(
                    source="bandit",
                    filename=filename,
                    line=line_number,
                    severity=_map_bandit_severity(issue_severity),
                    confidence=_map_bandit_confidence(issue_confidence),
                    finding_type=test_name or "BANDIT_ISSUE",
                    tool_code=test_id,
                    description=issue_text,
                    suggestion="Review this security issue and apply a safer pattern.",
                    code_snippet=item.get("code"),
                )
            )

        return findings

    except subprocess.TimeoutExpired:
        return [
            normalize_finding(
                source="bandit",
                filename=filename,
                line=None,
                severity="LOW",
                confidence=None,
                finding_type="BANDIT_TIMEOUT",
                tool_code=None,
                description="Bandit timed out while analyzing this file.",
                suggestion="Check file size/complexity or rerun analysis.",
            )
        ]
    except Exception as e:
        return [
            normalize_finding(
                source="bandit",
                filename=filename,
                line=None,
                severity="LOW",
                confidence=None,
                finding_type="BANDIT_ERROR",
                tool_code=None,
                description=f"Bandit failed: {str(e)}",
                suggestion="Verify Bandit installation and file validity.",
            )
        ]
    finally:
        _safe_remove_temp_file(temp_path)


def _map_bandit_severity(value: str) -> str:
    mapping = {
        "LOW": "LOW",
        "MEDIUM": "MEDIUM",
        "HIGH": "HIGH",
    }
    return mapping.get(value.upper(), "LOW")


def _map_bandit_confidence(value: str) -> str:
    mapping = {
        "LOW": "LOW",
        "MEDIUM": "MEDIUM",
        "HIGH": "HIGH",
    }
    return mapping.get(value.upper(), "LOW")


# -------------------------
# RUFF
# -------------------------
def run_ruff(file_content: str, filename: str) -> list[dict]:
    temp_path = _write_temp_python_file(file_content)

    try:
        result = subprocess.run(
            ["ruff", "check", temp_path, "--output-format", "json"],
            capture_output=True,
            text=True,
            timeout=30,
        )

        # Ruff returns findings in stdout JSON even with non-zero exit code
        stdout = result.stdout.strip()
        if not stdout:
            return []

        data = json.loads(stdout)
        findings = []

        for item in data:
            location = item.get("location", {})
            line = location.get("row")
            code = item.get("code")
            message = item.get("message", "Ruff issue detected")

            findings.append(
                normalize_finding(
                    source="ruff",
                    filename=filename,
                    line=line,
                    severity=_map_ruff_severity(code),
                    confidence="HIGH",
                    finding_type="RUFF_LINT",
                    tool_code=code,
                    description=message,
                    suggestion="Apply the recommended lint/style fix.",
                )
            )

        return findings

    except subprocess.TimeoutExpired:
        return [
            normalize_finding(
                source="ruff",
                filename=filename,
                line=None,
                severity="LOW",
                confidence=None,
                finding_type="RUFF_TIMEOUT",
                tool_code=None,
                description="Ruff timed out while analyzing this file.",
                suggestion="Check file size/complexity or rerun analysis.",
            )
        ]
    except Exception as e:
        return [
            normalize_finding(
                source="ruff",
                filename=filename,
                line=None,
                severity="LOW",
                confidence=None,
                finding_type="RUFF_ERROR",
                tool_code=None,
                description=f"Ruff failed: {str(e)}",
                suggestion="Verify Ruff installation and version.",
            )
        ]
    finally:
        _safe_remove_temp_file(temp_path)


def _map_ruff_severity(code: str | None) -> str:
    """
    Rough heuristic mapping.
    """
    if not code:
        return "LOW"

    if code.startswith("S"):      # security rules if enabled in some setups
        return "HIGH"
    if code.startswith("F"):      # pyflakes / likely correctness
        return "MEDIUM"
    if code.startswith("E") or code.startswith("W"):
        return "LOW"

    return "LOW"


# -------------------------
# PYLINT
# -------------------------
def run_pylint(file_content: str, filename: str) -> list[dict]:
    temp_path = _write_temp_python_file(file_content)

    try:
        result = subprocess.run(
            ["pylint", temp_path, "--output-format=json", "--score=n"],
            capture_output=True,
            text=True,
            timeout=30,
        )

        # Pylint returns JSON in stdout, often with non-zero exit code when issues exist
        stdout = result.stdout.strip()
        if not stdout:
            return []

        data = json.loads(stdout)
        findings = []

        for item in data:
            line = item.get("line")
            message_id = item.get("message-id")
            message = item.get("message", "Pylint issue detected")
            symbol = item.get("symbol", "PYLINT_ISSUE")
            msg_type = item.get("type", "convention")

            findings.append(
                normalize_finding(
                    source="pylint",
                    filename=filename,
                    line=line,
                    severity=_map_pylint_severity(msg_type),
                    confidence="HIGH",
                    finding_type=symbol.upper(),
                    tool_code=message_id,
                    description=message,
                    suggestion="Refactor or clean up the code per lint guidance.",
                )
            )

        return findings

    except subprocess.TimeoutExpired:
        return [
            normalize_finding(
                source="pylint",
                filename=filename,
                line=None,
                severity="LOW",
                confidence=None,
                finding_type="PYLINT_TIMEOUT",
                tool_code=None,
                description="Pylint timed out while analyzing this file.",
                suggestion="Check file size/complexity or rerun analysis.",
            )
        ]
    except Exception as e:
        return [
            normalize_finding(
                source="pylint",
                filename=filename,
                line=None,
                severity="LOW",
                confidence=None,
                finding_type="PYLINT_ERROR",
                tool_code=None,
                description=f"Pylint failed: {str(e)}",
                suggestion="Verify Pylint installation and version.",
            )
        ]
    finally:
        _safe_remove_temp_file(temp_path)


def _map_pylint_severity(msg_type: str) -> str:
    mapping = {
        "fatal": "HIGH",
        "error": "HIGH",
        "warning": "MEDIUM",
        "refactor": "LOW",
        "convention": "LOW",
        "info": "LOW",
    }
    return mapping.get(msg_type.lower(), "LOW")


# -------------------------
# CUSTOM CHECKS
# -------------------------
def run_custom_checks(file_content: str, filename: str) -> list[dict]:
    findings = []
    lines = file_content.splitlines()

    secret_patterns = [
        re.compile(r'password\s*=\s*["\'].+["\']', re.IGNORECASE),
        re.compile(r'api_key\s*=\s*["\'].+["\']', re.IGNORECASE),
        re.compile(r'apikey\s*=\s*["\'].+["\']', re.IGNORECASE),
        re.compile(r'token\s*=\s*["\'].+["\']', re.IGNORECASE),
        re.compile(r'secret\s*=\s*["\'].+["\']', re.IGNORECASE),
        re.compile(r'secret_key\s*=\s*["\'].+["\']', re.IGNORECASE),
    ]

    sql_injection_patterns = [
        re.compile(r'execute\s*\(\s*f["\']', re.IGNORECASE),
        re.compile(r'execute\s*\(\s*["\'].*\%s.*["\']\s*%', re.IGNORECASE),
        re.compile(r'execute\s*\(\s*["\'].*\{\}.*["\']\.format', re.IGNORECASE),
        re.compile(r'SELECT\s+.+\+\s*\w+', re.IGNORECASE),
    ]

    for idx, line_text in enumerate(lines, start=1):
        stripped = line_text.strip()
        lower_line = stripped.lower()

        # Hardcoded secrets (regex patterns)
        for pattern in secret_patterns:
            if pattern.search(line_text):
                findings.append(
                    normalize_finding(
                        source="custom",
                        filename=filename,
                        line=idx,
                        severity="HIGH",
                        confidence="MEDIUM",
                        finding_type="HARDCODED_SECRET",
                        tool_code=None,
                        description="Possible hardcoded secret detected.",
                        suggestion="Move secrets to environment variables or a secret manager.",
                        code_snippet=line_text,
                    )
                )
                break

        # Hardcoded secrets (broader fallback heuristic)
        if "=" in stripped:
            secret_markers = [
                "api_key",
                "apikey",
                "secret_key",
                "secret",
                "token",
                "password",
                "passwd",
            ]
            looks_like_secret_name = any(marker in lower_line for marker in secret_markers)
            has_quoted_value = '"' in stripped or "'" in stripped

            if looks_like_secret_name and has_quoted_value:
                findings.append(
                    normalize_finding(
                        source="custom",
                        filename=filename,
                        line=idx,
                        severity="HIGH",
                        confidence="MEDIUM",
                        finding_type="HARDCODED_SECRET",
                        tool_code=None,
                        description="Potential hardcoded secret or credential detected.",
                        suggestion="Move secrets to environment variables or a secure secret manager.",
                        code_snippet=line_text,
                    )
                )

        # SQL injection-ish patterns
        for pattern in sql_injection_patterns:
            if pattern.search(line_text):
                findings.append(
                    normalize_finding(
                        source="custom",
                        filename=filename,
                        line=idx,
                        severity="HIGH",
                        confidence="MEDIUM",
                        finding_type="SQL_INJECTION_PATTERN",
                        tool_code=None,
                        description="Potential SQL injection pattern detected.",
                        suggestion="Use parameterized queries instead of string interpolation/formatting.",
                        code_snippet=line_text,
                    )
                )
                break

        # print() in production-ish code
        if re.search(r"\bprint\s*\(", line_text):
            findings.append(
                normalize_finding(
                    source="custom",
                    filename=filename,
                    line=idx,
                    severity="LOW",
                    confidence="HIGH",
                    finding_type="PRINT_STATEMENT",
                    tool_code=None,
                    description="print() statement found.",
                    suggestion="Use structured logging instead of print() in production code.",
                    code_snippet=line_text,
                )
            )

        # bare except:
        if re.match(r"^except\s*:\s*$", stripped):
            findings.append(
                normalize_finding(
                    source="custom",
                    filename=filename,
                    line=idx,
                    severity="MEDIUM",
                    confidence="HIGH",
                    finding_type="BARE_EXCEPT",
                    tool_code=None,
                    description="Bare except clause detected.",
                    suggestion="Catch specific exception types instead of using a bare except.",
                    code_snippet=line_text,
                )
            )

        # TODO / FIXME
        if "TODO" in line_text or "FIXME" in line_text:
            findings.append(
                normalize_finding(
                    source="custom",
                    filename=filename,
                    line=idx,
                    severity="LOW",
                    confidence="HIGH",
                    finding_type="TODO_FIXME",
                    tool_code=None,
                    description="TODO/FIXME comment found in code.",
                    suggestion="Resolve or track the TODO/FIXME before merging if it affects production readiness.",
                    code_snippet=line_text,
                )
            )

        # requests without timeout
        if re.search(r"\brequests\.(get|post|put|delete|patch)\(", line_text) and "timeout=" not in line_text:
            findings.append(
                normalize_finding(
                    source="custom",
                    filename=filename,
                    line=idx,
                    severity="MEDIUM",
                    confidence="MEDIUM",
                    finding_type="REQUESTS_NO_TIMEOUT",
                    tool_code=None,
                    description="requests call without timeout detected.",
                    suggestion="Add an explicit timeout to avoid hanging network calls.",
                    code_snippet=line_text,
                )
            )

        # subprocess shell=True
        if "subprocess.run" in line_text and "shell=True" in line_text:
            findings.append(
                normalize_finding(
                    source="custom",
                    filename=filename,
                    line=idx,
                    severity="HIGH",
                    confidence="HIGH",
                    finding_type="SUBPROCESS_SHELL_TRUE",
                    tool_code=None,
                    description="subprocess.run with shell=True detected.",
                    suggestion="Avoid shell=True unless absolutely necessary and sanitize inputs.",
                    code_snippet=line_text,
                )
            )

        # eval() usage -> explicitly escalate to HIGH
        if "eval(" in line_text:
            findings.append(
                normalize_finding(
                    source="custom",
                    filename=filename,
                    line=idx,
                    severity="HIGH",
                    confidence="HIGH",
                    finding_type="EVAL_USAGE",
                    tool_code=None,
                    description="Use of eval() detected. This is unsafe for untrusted input.",
                    suggestion="Avoid eval(). Use safer parsing or controlled dispatch logic.",
                    code_snippet=line_text,
                )
            )

    return findings


# -------------------------
# ORCHESTRATION
# -------------------------
def analyze_python_file(file_content: str, filename: str, changed_lines: list[int]) -> dict[str, Any]:
    """
    Run all analyzers, then filter findings to changed lines only.
    """
    bandit_findings = run_bandit(file_content, filename)
    ruff_findings = run_ruff(file_content, filename)
    pylint_findings = run_pylint(file_content, filename)
    custom_findings = run_custom_checks(file_content, filename)

    all_findings = bandit_findings + ruff_findings + pylint_findings + custom_findings
    changed_line_findings = filter_findings_to_changed_lines(all_findings, changed_lines)

    return {
        "filename": filename,
        "changed_lines": changed_lines,
        "bandit_findings_count_raw": len(bandit_findings),
        "ruff_findings_count_raw": len(ruff_findings),
        "pylint_findings_count_raw": len(pylint_findings),
        "custom_findings_count_raw": len(custom_findings),
        "total_findings_count_raw": len(all_findings),
        "findings_count_changed_lines_only": len(changed_line_findings),
        "findings": changed_line_findings,
    }