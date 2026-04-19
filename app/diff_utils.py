import re


def extract_added_line_numbers_from_patch(patch: str) -> list[int]:
    """
    Parse a unified diff patch and return line numbers in the NEW file
    that were added/modified.
    """
    if not patch:
        return []

    added_lines = []
    new_line_num = None

    lines = patch.splitlines()

    hunk_pattern = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@")

    for line in lines:
        hunk_match = hunk_pattern.match(line)
        if hunk_match:
            new_line_num = int(hunk_match.group(1))
            continue

        if new_line_num is None:
            continue

        if line.startswith("+") and not line.startswith("+++"):
            added_lines.append(new_line_num)
            new_line_num += 1
        elif line.startswith("-") and not line.startswith("---"):
            continue
        else:
            new_line_num += 1

    return added_lines


def build_python_file_diff_summary(python_files: list[dict]) -> list[dict]:
    """
    Build structured diff summaries for Python files from GitHub PR file objects.

    If full file content has already been attached, include metadata about it.
    """
    summaries = []

    for f in python_files:
        patch = f.get("patch", "")
        added_line_numbers = extract_added_line_numbers_from_patch(patch)

        full_file_content = f.get("full_file_content")
        full_file_content_available = f.get("full_file_content_available", False)

        summaries.append(
            {
                "filename": f.get("filename"),
                "status": f.get("status"),
                "additions": f.get("additions"),
                "deletions": f.get("deletions"),
                "changes": f.get("changes"),
                "patch_available": bool(patch),
                "changed_line_numbers": added_line_numbers,
                "changed_line_count": len(added_line_numbers),
                "patch_preview": patch[:500] if patch else None,
                "full_file_content_available": full_file_content_available,
                "full_file_content_preview": (
                    full_file_content[:500] if full_file_content else None
                ),
                "full_file_line_count": (
                    len(full_file_content.splitlines()) if full_file_content else 0
                ),
                "file_content_error": f.get("file_content_error"),
            }
        )

    return summaries