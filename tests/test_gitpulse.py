import json
import sys
from datetime import datetime, timezone
from unittest.mock import Mock
from xml.etree import ElementTree

import pytest
import requests
from fastapi.testclient import TestClient

from gitpulse import cli, insights, jobs, web
from gitpulse.analyzer import GitHubAnalyzer
from gitpulse.exporter import export


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)

    def unexpected(*args, **kwargs):
        pytest.fail("unexpected network request")

    monkeypatch.setattr(requests.sessions.Session, "request", unexpected)


@pytest.fixture
def report(monkeypatch, tmp_path):
    def get(self, url, params=None):
        if url.endswith("/repos"):
            return [
                {
                    "name": "tool",
                    "html_url": "https://github.com/test/tool",
                    "languages_url": "langs",
                    "stargazers_count": 4,
                    "forks_count": 0,
                },
                {"fork": True},
                {"private": True},
            ]
        if url == "langs":
            return {"Python": 12}
        if url.endswith("/commits"):
            return []
        if url.endswith("/issues"):
            return {"total_count": 2}
        return {"login": "test", "public_repos": 2}

    monkeypatch.setattr(GitHubAnalyzer, "_get", get)
    return insights.analyze("test", db=tmp_path / "cache")


@pytest.mark.parametrize(
    "status,headers,message",
    [
        (401, {}, "rejected"),
        (403, {}, "denied"),
        (403, {"X-RateLimit-Remaining": "0"}, "Rate"),
        (429, {}, "Rate"),
    ],
)
def test_errors(monkeypatch, status, headers, message):
    monkeypatch.setattr(
        requests,
        "get",
        Mock(return_value=Mock(status_code=status, headers=headers, text="")),
    )
    with pytest.raises(RuntimeError, match=message):
        GitHubAnalyzer("test")._get("url")


def test_empty_repo(monkeypatch):
    monkeypatch.setattr(requests, "get", Mock(return_value=Mock(status_code=409)))
    assert GitHubAnalyzer("test")._get("repo/commits") == []


def test_utc_streak_and_pagination(monkeypatch):
    c = GitHubAnalyzer("test")
    c.now = datetime(2026, 4, 1, 12, tzinfo=timezone.utc)
    c.repos = [{"name": "repo"}, {"fork": True, "name": "skip"}]

    def commit(day):
        return {"sha": day, "commit": {"author": {"date": day}}}

    get = Mock(
        side_effect=[
            [commit("2026-04-01T01:00:00+02:00")] * 100,
            [
                commit("2026-03-30T01:00:00Z"),
                commit("2026-03-02T23:59:00Z"),
                commit("2025-04-01T22:00:00Z"),
                commit("bad"),
            ],
        ]
    )
    monkeypatch.setattr(c, "_get", get)
    c._fetch_commit_stats()
    c._compute_streak()
    assert get.call_count == 2
    assert c.commit_stats["last_30_days"] == 2
    assert c.commit_stats["last_365_days"] == 3
    assert c.streak_data["current"] == c.streak_data["longest"] == 2
    assert sum(n for _, n in c.streak_data["heatmap"]) == 2


def test_report(report):
    assert report["stars"] == 4 and len(report["repos"]) == 1
    assert report["languages"] == {"Python": 100}
    assert report["collaboration"]["merge_percent"] == 100
    assert len(report["streak_data"]["heatmap"]) == 30
    assert report["weekly"] == [0] * 12


def test_cache(tmp_path, report, monkeypatch):
    fetch = Mock(return_value=False)
    monkeypatch.setattr(GitHubAnalyzer, "fetch_all", fetch)
    assert insights.analyze("TEST", db=tmp_path / "cache")["stars"] == 4
    fetch.assert_not_called()
    with pytest.raises(ValueError):
        insights.analyze("test", refresh=True, db=tmp_path / "cache")
    with pytest.raises(ValueError):
        insights.analyze("test", token="dummy", db=tmp_path / "cache")
    assert fetch.call_count == 2


@pytest.mark.parametrize("suffix", ["md", "json", "svg", "pdf"])
def test_export(report, tmp_path, suffix):
    path = tmp_path / ("report." + suffix)
    export(path, report, 1)
    if suffix == "md":
        assert "@test" in path.read_text()
    if suffix == "json":
        assert json.loads(path.read_text())["stars"] == 4
    if suffix == "pdf":
        assert path.read_bytes().startswith(b"%PDF")
    if suffix == "svg":
        assert ElementTree.parse(path).getroot().tag.endswith("svg")


def test_health(monkeypatch):
    monkeypatch.setattr(
        GitHubAnalyzer,
        "_get",
        Mock(
            side_effect=[
                {"default_branch": "main"},
                {
                    "tree": [
                        {"path": s, "type": "blob"}
                        for s in [
                            "README.md",
                            "tests/test_a.py",
                            ".github/workflows/test.yml",
                        ]
                    ]
                },
            ]
        ),
    )
    assert insights.health("user/repo")["score"] == 50
    with pytest.raises(ValueError):
        insights.health("user/../repo")


def test_web(report, monkeypatch):
    client = TestClient(web.app)
    assert "GitPulse" in client.get("/").text
    assert client.get("/api/profile/bad!").status_code == 400
    monkeypatch.setattr(web, "analyze", lambda name: report)
    assert client.get("/api/profile/test").json()["tracks"]["backend"][0]["observed"]


def test_cli(report, monkeypatch, capsys):
    monkeypatch.setattr(cli, "analyze", lambda *args: report)
    monkeypatch.setattr(
        sys, "argv", ["gitpulse", "test", "--json", "--roadmap", "backend"]
    )
    cli.main()
    assert json.loads(capsys.readouterr().out)["roadmap"][0]["observed"]
    monkeypatch.setattr(sys, "argv", ["gitpulse", "compare", "a", "b"])
    cli.main()
    assert "Stars" in capsys.readouterr().out


def test_jobs(monkeypatch):
    monkeypatch.setenv("SERPAPI_KEY", "dummy")
    response = Mock()
    response.json.return_value = {
        "jobs_results": [{"title": "Google JavaScript"}, {"title": "Go + Java"}]
    }
    monkeypatch.setattr(requests, "get", Mock(return_value=response))
    assert [j["match_count"] for j in jobs.fetch_jobs(["Go", "Java"])] == [2, 0]
    monkeypatch.setattr(requests, "get", Mock(side_effect=requests.Timeout("dummy")))
    with pytest.raises(jobs.JobsFetchError) as error:
        jobs.fetch_jobs(["Go"])
    assert "dummy" not in str(error.value)


def test_optional_providers(report, monkeypatch):
    response = Mock()
    response.json.side_effect = [
        {"response": "Try CI"},
        {
            "data": {
                "user": {"contributionsCollection": {"totalCommitContributions": 1}}
            }
        },
    ]
    post = Mock(return_value=response)
    monkeypatch.setattr(requests, "post", post)
    assert insights.coach(report, "backend") == "Try CI"
    assert "profile" not in post.call_args.kwargs["json"]["prompt"]
    assert insights.contributions("test", "dummy")["totalCommitContributions"] == 1
