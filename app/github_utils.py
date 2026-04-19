import requests
from app.config import GITHUB_TOKEN


def build_github_headers() -> dict:
    headers = {
        "Accept": "application/vnd.github+json",
    }

    if GITHUB_TOKEN:
        headers["Authorization"] = f"token {GITHUB_TOKEN}"

    return headers


def fetch_pr_files(owner: str, repo: str, pr_number: int) -> list[dict]:
    """
    Fetch all changed files in a GitHub pull request.
    Handles pagination.
    """
    all_files = []
    page = 1
    per_page = 100

    while True:
        url = f"https://api.github.com/repos/{owner}/{repo}/pulls/{pr_number}/files"
        params = {
            "page": page,
            "per_page": per_page,
        }

        response = requests.get(
            url,
            headers=build_github_headers(),
            params=params,
            timeout=30,
        )
        response.raise_for_status()

        batch = response.json()

        if not batch:
            break

        all_files.extend(batch)

        if len(batch) < per_page:
            break

        page += 1

    return all_files


def filter_python_files(files: list[dict]) -> list[dict]:
    """
    Keep only Python files from the PR file list.
    """
    python_files = []

    for file in files:
        filename = file.get("filename", "")

        if filename.endswith(".py"):
            python_files.append(
                {
                    "filename": filename,
                    "status": file.get("status"),
                    "additions": file.get("additions"),
                    "deletions": file.get("deletions"),
                    "changes": file.get("changes"),
                    "patch": file.get("patch"),
                    "contents_url": file.get("contents_url"),
                }
            )

    return python_files