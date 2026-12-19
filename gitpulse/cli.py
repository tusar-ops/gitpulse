import argparse
import json
import os
import sqlite3
import sys

from rich.console import Console
from rich.table import Table
from rich.text import Text

from .display import Display
from .exporter import export
from .insights import TRACKS, analyze, coach, contributions, health, roadmap


def run():
    parser = argparse.ArgumentParser(description="Explore public GitHub activity")
    parser.add_argument("username", nargs="?")
    parser.add_argument("pair", nargs="*")
    parser.add_argument("-t", "--token", default=os.getenv("GITHUB_TOKEN"))
    parser.add_argument("-n", "--top", type=int, default=5)
    parser.add_argument("-e", "--export", help="Write .md, .json, .svg or .pdf")
    parser.add_argument("--location", default="India")
    parser.add_argument("--roadmap", choices=TRACKS)
    for flag in ("calendar", "jobs", "json", "health", "refresh", "ai", "dashboard"):
        parser.add_argument("--" + flag, action="store_true")
    args = parser.parse_args()
    if args.dashboard:
        import uvicorn

        uvicorn.run("gitpulse.web:app", host="127.0.0.1", port=3000)
        return
    if not args.username or args.top < 1:
        parser.error("Supply a username and a positive --top")
    console = Console()
    if args.health or args.pair:
        if args.calendar or args.export or args.jobs or args.ai or args.roadmap:
            parser.error("These options require a single user")
        if args.health and not args.pair:
            result = health(args.username, args.token)
            if args.json:
                print(json.dumps(result))
            else:
                console.print(
                    f"{args.username} · Repository checklist {result['score']}/100"
                )
                for name, ok in result["checks"].items():
                    console.print(
                        ("✓ Found · " if ok else "○ Missing · ") + name,
                        style="green" if ok else "yellow",
                    )
            return
        if args.username != "compare" or len(args.pair) != 2 or args.health:
            parser.error("Use gitpulse compare USER USER")
        reports = [analyze(name, args.token, args.refresh) for name in args.pair]
        if args.json:
            print(json.dumps(reports))
        else:
            table = Table("Public metrics", *args.pair)
            for label, field in [
                ("Stars", ("stars",)),
                ("Followers", ("profile", "followers")),
                ("Commits · 365d", ("commit_stats", "last_365_days")),
                ("Longest streak", ("streak_data", "longest")),
                ("Merged PRs", ("collaboration", "merged")),
            ]:

                def value(d, field=field):
                    for key in field:
                        d = d[key]
                    return str(d) if d is not None else "—"

                table.add_row(label, *map(value, reports))
            console.print(table)
        return
    if args.calendar and not args.token:
        parser.error("--calendar requires GITHUB_TOKEN")
    data = analyze(args.username, args.token, args.refresh)
    if args.calendar:
        data["calendar"] = contributions(args.username, args.token)
    if args.roadmap:
        data["roadmap"] = roadmap(data["languages"], args.roadmap)
    if args.ai:
        data["advice"] = coach(data, args.roadmap or "developer")
    if args.jobs:
        from .jobs import fetch_jobs

        data["jobs"] = fetch_jobs(list(data["languages"])[:3], location=args.location)
    if args.export:
        export(args.export, data, args.top)
    if args.json:
        print(json.dumps(data))
        return
    display = Display()
    display.print_banner()
    display.print_profile(data["profile"])
    display.print_language_breakdown(data["languages"])
    display.print_top_repos(data["repos"], args.top)
    display.print_commit_stats(data["commit_stats"])
    display.print_streak(data["streak_data"])
    display.print_impact_score(data["impact_score"])
    if args.calendar:
        console.print(
            "GitHub calendar ·",
            data["calendar"]["contributionCalendar"]["totalContributions"],
            "contributions",
        )
    console.print("Public originals · default branches · UTC")
    console.print(
        "Collaboration · "
        + "   ".join(
            f"{k}: {v if v is not None else '—'}"
            for k, v in data["collaboration"].items()
        )
    )
    for step in data.get("roadmap", []):
        console.print(
            ("Detected · " if step["observed"] else "Explore · ") + step["project"]
        )
    if args.ai:
        console.print(data["advice"], markup=False)
    if args.jobs:
        table = Table(
            "Role", "Company", "Location", "Via", "Posted", "Languages matched"
        )
        for job in data["jobs"]:
            table.add_row(
                *(
                    Text(str(job[k]))
                    for k in (
                        "title",
                        "company",
                        "location",
                        "via",
                        "posted",
                        "matched",
                    )
                )
            )
        console.print(table if data["jobs"] else "No matching jobs found.")
    if args.export:
        console.print(f"Report exported to {args.export}", markup=False)


def main():
    try:
        return run()
    except (ValueError, RuntimeError, OSError, sqlite3.Error) as exc:
        print(f"gitpulse: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
