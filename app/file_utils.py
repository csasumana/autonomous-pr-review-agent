import requests
from app.config import GITHUB_TOKEN


def fetch_file_content_from_contents_url(contents_url: str) -> str:
    """
    Fetch raw file content using GitHub contents_url from PR file metadata.

    We request raw content directly using:
    Accept: application/vnd.github.raw+json
    """
    if not GITHUB_TOKEN:
        raise ValueError("GitHub token not found. Please set GITHUB_TOKEN in .env")

    headers = {
        "Authorization": f"Bearer {GITHUB_TOKEN}",
        "Accept": "application/vnd.github.raw+json",
    }

    response = requests.get(contents_url, headers=headers, timeout=20)

    if response.status_code == 404:
        raise ValueError(f"File content not found for URL: {contents_url}")
    elif response.status_code == 401:
        raise ValueError("Unauthorized while fetching file content. Check your GitHub token.")
    elif response.status_code != 200:
        raise ValueError(
            f"GitHub contents API error: {response.status_code} - {response.text}"
        )

    return response.text


def attach_full_file_contents_to_python_files(python_files: list[dict]) -> list[dict]:
    """
    For each Python file from the PR files API response, fetch full file content
    and attach it.

    Returns a new list of file dicts with:
    - full_file_content
    - full_file_content_available
    """
    enriched_files = []

    for f in python_files:
        file_copy = dict(f)
        contents_url = f.get("contents_url")

        try:
            if contents_url:
                file_content = fetch_file_content_from_contents_url(contents_url)
                file_copy["full_file_content"] = file_content
                file_copy["full_file_content_available"] = True
            else:
                file_copy["full_file_content"] = None
                file_copy["full_file_content_available"] = False
        except Exception as e:
            # Don't crash whole request if one file fails
            file_copy["full_file_content"] = None
            file_copy["full_file_content_available"] = False
            file_copy["file_content_error"] = str(e)

        enriched_files.append(file_copy)

    return enriched_files