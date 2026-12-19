"""Shared public-data report and derived metrics."""

import json
import re
import sqlite3
import time
from contextlib import closing
from datetime import timedelta
from pathlib import Path

import requests

from .analyzer import GITHUB_API, GitHubAnalyzer

TRACKS = {
    "devops": ["Shell", "Dockerfile", "HCL", "Python"],
    "backend": ["Python", "SQL", "Go", "Java"],
    "frontend": ["HTML", "CSS", "JavaScript", "TypeScript"],
    "data": ["Python", "SQL", "Jupyter Notebook", "R"],
}


PROJECTS = {
    "Shell": "Write a deployment preflight script that fails on missing configuration.",
    "Dockerfile": "Containerize a service with a non-root user and test its health check.",
    "HCL": "Define a Terraform module and validate its plan in CI.",
    "Python": "Build a GitHub data collector with retries and fixture-based tests.",
    "SQL": "Model daily activity and compare query plans before and after indexing.",
    "Go": "Build a bounded worker queue and test cancellation under load.",
    "Java": "Implement a paginated REST endpoint with integration tests.",
    "HTML": "Create a semantic profile page and test keyboard navigation.",
    "CSS": "Make a dashboard responsive at 320px and 1440px without clipping.",
    "JavaScript": "Build a searchable list with debouncing and stale request cancellation.",
    "TypeScript": "Type an API client and validate incoming JSON at runtime.",
    "Jupyter Notebook": "Publish a reproducible notebook exploring weekly activity trends.",
    "R": "Compare two activity distributions and visualize uncertainty.",
}


def roadmap(languages, role):
    return [
        {
            "skill": skill,
            "observed": skill in languages,
            "project": f"{skill} · {PROJECTS[skill]}",
        }
        for skill in TRACKS[role]
    ]


def health(slug, token=None):
    owner, _, repo = slug.partition("/")
    client = GitHubAnalyzer(owner, token)
    if not re.fullmatch(r"[\w.-]{1,100}", repo) or repo in (".", ".."):
        raise ValueError("Expected owner/repository")
    url = f"{GITHUB_API}/repos/{slug}"
    meta = client._get(url)
    if not meta or meta.get("private"):
        raise ValueError("Public repository not found")
    tree = client._get(f"{url}/git/trees/{meta['default_branch']}", {"recursive": 1})
    if not tree or tree.get("truncated"):
        raise ValueError("Complete repository tree unavailable")
    paths = [item["path"].lower() for item in tree["tree"] if item["type"] == "blob"]
    patterns = {
        "Add a README": r"^readme(\.|$)",
        "Choose a license": r"^(license|copying)(\.|$)",
        "Add automated tests": r"(^|/)(tests?/|test_|.*[._](test|spec)\.)",
        "Add a GitHub workflow": r"^\.github/workflows/.*\.ya?ml$",
        "Document vulnerability reporting": r"(^|/)security\.md$",
        "Document contribution guidelines": r"(^|/)contributing\.md$",
    }
    checks = {
        name: any(re.search(pattern, p) for p in paths)
        for name, pattern in patterns.items()
    }
    return {
        "repository": slug,
        "score": round(100 * sum(checks.values()) / len(checks)),
        "checks": checks,
    }


def collaboration(client):
    counts = {}
    for key, query in {
        "closed": "is:pr is:closed author:",
        "merged": "is:pr is:merged author:",
        "reviews": "is:pr reviewed-by:",
        "issues": "is:issue author:",
    }.items():
        try:
            result = client._get(
                GITHUB_API + "/search/issues",
                {"q": query + client.username + " is:public", "per_page": 1},
            )
            counts[key] = (
                result["total_count"]
                if result and not result.get("incomplete_results")
                else None
            )
        except RuntimeError:
            counts[key] = None
    counts["merge_percent"] = (
        round(100 * counts["merged"] / counts["closed"], 1)
        if counts["closed"] and counts["merged"] is not None
        else None
    )
    return counts


def analyze(name, token=None, refresh=False, db=None):
    client = GitHubAnalyzer(name, token)
    db = Path(db or Path.home() / ".cache/gitpulse/public-v2.db")
    db.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(db)) as conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS snapshots (login TEXT, day TEXT, stamp REAL, body TEXT, PRIMARY KEY(login,day))"
        )
        key = name.lower()
        day = client.now.date().isoformat()
        rows = conn.execute(
            "SELECT day, stamp, body FROM snapshots WHERE login=? ORDER BY day DESC LIMIT 30",
            (key,),
        ).fetchall()
        cached = rows and rows[0][0] == day and time.time() - rows[0][1] < 600
        if cached and not refresh and not token:
            data = json.loads(rows[0][2])
        else:
            if not client.fetch_all():
                raise ValueError("GitHub user not found")
            repos = [
                {
                    k: r.get(k)
                    for k in (
                        "name",
                        "language",
                        "stargazers_count",
                        "forks_count",
                        "description",
                        "html_url",
                    )
                }
                for r in client.repos
                if not r.get("fork")
            ]
            days = client.commit_stats["commit_days"]
            weekly = [
                sum(
                    days.get(
                        (client.now.date() - timedelta(days=i * 7 + j)).isoformat(), 0
                    )
                    for j in range(7)
                )
                for i in reversed(range(12))
            ]
            data = {
                "profile": client.profile,
                "repos": repos,
                "languages": client.languages,
                "commit_stats": client.commit_stats,
                "streak_data": client.streak_data,
                "impact_score": client.impact_score,
                "weekly": weekly,
                "stars": sum(r["stargazers_count"] for r in repos),
                "collaboration": collaboration(client),
                "generated": client.now.isoformat(),
            }
            if not token:
                with conn:
                    conn.execute(
                        "INSERT OR REPLACE INTO snapshots VALUES (?,?,?,?)",
                        (key, day, time.time(), json.dumps(data)),
                    )
        data["history"] = [
            {"day": d, "stars": json.loads(body)["stars"]}
            for d, _, body in reversed(rows)
            if d < day
        ]
        return data


def coach(data, role):
    metrics = {k: data[k] for k in ("languages", "weekly", "stars", "collaboration")}
    try:
        response = requests.post(
            "http://127.0.0.1:11434/api/generate",
            json={
                "model": "llama3.2",
                "stream": False,
                "prompt": f"Suggest three specific {role} portfolio improvements from these partial public metrics. Do not infer seniority. {json.dumps(metrics)}",
            },
            timeout=120,
        )
        response.raise_for_status()
        return response.json()["response"]
    except (requests.RequestException, ValueError, KeyError, TypeError) as exc:
        raise RuntimeError("Start Ollama locally with llama3.2 for --ai") from exc


def contributions(name, token):
    """GitHub's calendar includes contributions beyond authored commits."""
    if not token:
        raise ValueError("Set GITHUB_TOKEN to request the GraphQL calendar")
    query = """query($login:String!){
      user(login:$login){contributionsCollection{
        totalCommitContributions totalPullRequestContributions
        totalPullRequestReviewContributions totalIssueContributions
        contributionCalendar{totalContributions weeks{contributionDays{date contributionCount}}}
      }}
    }"""
    try:
        response = requests.post(
            GITHUB_API + "/graphql",
            headers={"Authorization": "Bearer " + token},
            json={"query": query, "variables": {"login": name}},
            timeout=20,
        )
        response.raise_for_status()
        body = response.json()
        if body.get("errors"):
            raise ValueError("GraphQL error")
        return body["data"]["user"]["contributionsCollection"]
    except (requests.RequestException, ValueError, KeyError, TypeError) as exc:
        raise RuntimeError(
            "Could not load the GitHub calendar. Check token permissions and quota."
        ) from exc
