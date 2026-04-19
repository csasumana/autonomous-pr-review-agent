import re


def parse_github_pr_url(pr_url: str) -> tuple[str, str, int]:
    """
    Parse GitHub PR URL like:
    https://github.com/owner/repo/pull/42

    Returns:
        owner, repo, pr_number
    """
    pattern = r"^https?://github\.com/([^/]+)/([^/]+)/pull/(\d+)/?$"
    match = re.match(pattern, pr_url)

    if not match:
        raise ValueError(
            "Invalid GitHub PR URL. Expected format: https://github.com/owner/repo/pull/42"
        )

    owner, repo, pr_number = match.groups()
    return owner, repo, int(pr_number)