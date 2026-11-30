"""Fetch live numbers for the profile from the GitHub API and save them to data/stats.json.

Run by the daily workflow. Needs a token in GITHUB_TOKEN (the workflow's own
token is enough: everything read here is public).
"""

from __future__ import annotations

import json
import os
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

USER = "leahweldon"
API = "https://api.github.com"
OUT = Path(__file__).resolve().parent.parent / "data" / "stats.json"

# Notebook bytes are mostly saved outputs, not code, so they would swamp the chart.
IGNORED_LANGUAGES = {"Jupyter Notebook"}


def get(path: str) -> dict | list:
    request = urllib.request.Request(
        API + path,
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": f"{USER}-profile",
        },
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def main() -> int:
    repos = [
        r
        for r in get(f"/users/{USER}/repos?per_page=100&type=owner&sort=pushed")
        if not r["fork"] and not r["private"] and r["name"].lower() != USER
    ]
    if not repos:
        print("no repositories returned; keeping the existing stats", file=sys.stderr)
        return 1

    latest = max(repos, key=lambda r: r["pushed_at"])

    languages: dict[str, int] = {}
    for repo in repos:
        for language, size in get(f"/repos/{repo['full_name']}/languages").items():
            if language not in IGNORED_LANGUAGES:
                languages[language] = languages.get(language, 0) + size

    year = datetime.now(timezone.utc).year
    commits = get(f"/search/commits?q=author:{USER}+committer-date:>={year}-01-01&per_page=1")

    stats = {
        "public_repos": len(repos),
        "stars": sum(r["stargazers_count"] for r in repos),
        "latest_repo": latest["name"],
        "latest_push": latest["pushed_at"],
        "year": year,
        "commits_this_year": commits["total_count"],
        "languages": dict(sorted(languages.items(), key=lambda kv: -kv[1])),
    }
    OUT.write_text(json.dumps(stats, indent=2) + "\n")
    print(json.dumps({k: v for k, v in stats.items() if k != "languages"}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
