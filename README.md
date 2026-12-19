# GitPulse

Explore public GitHub activity in a terminal or local dashboard. Compare profiles, review project files, plan a portfolio project and export a shareable report.

## Quick start

Python 3.10+ is required. From the repository root run

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
gitpulse tusar-ops
gitpulse --dashboard
```

On Windows activate with `.venv\Scripts\Activate.ps1`. For the dashboard open `http://127.0.0.1:3000` on the same machine. It starts with Octocat. Enter a username, hover or focus a weekly bar, or select Check next to a repository. API documentation is at `/docs`. The dashboard uses anonymous GitHub requests and has no login. Keep it local.

## Commands

```sh
gitpulse compare tusar-ops octocat
gitpulse tusar-ops/gitpulse --health
gitpulse octocat --top 3 --export report.md
gitpulse octocat --export profile.svg
gitpulse octocat --export summary.pdf
gitpulse octocat --json > profile.json
gitpulse tusar-ops --roadmap devops
gitpulse tusar-ops --refresh
```

Use `--json` for machine-readable stdout, including health and comparison results. For one profile, `--export report.json` saves the full result including optional extensions. Markdown and PDF summarize the profile and respect `--top`. SVG is a compact static card suitable for a README. Existing output files are replaced.

### Optional integrations

- Set `GITHUB_TOKEN` in your shell to raise CLI quotas. Prefer the environment over the legacy `--token` argument to avoid shell history. Add `--calendar --json` for the separate authenticated GitHub GraphQL contribution calendar. Its counts can reflect nonpublic activity visible to your token. Review JSON before sharing.
- Use `--roadmap devops`, `backend`, `frontend` or `data` for practice projects. Detected means a language appeared in the sample. Absence does not imply a skill gap.
- For `--ai`, run Ollama locally with `ollama pull llama3.2` and its server on port 11434. GitPulse sends language percentages, weekly counts, stars, collaboration totals and the requested role to the local model.
- Set `SERPAPI_KEY` in the environment or a local .env file for `--jobs --location India`. This sends the primary language and location to SerpApi and sorts up to ten listings by matches to your top three languages. Provider charges may apply.

## Reading reports

- Commit counts cover the user's public non-fork repositories, default branches only. GitPulse queries by author, deduplicates SHAs and groups by UTC author date. The 30, 90 and 365 day windows include today. GitHub's date filter can miss commits with significantly different author and committer dates. A current streak can end yesterday. Weekly bars are twelve rolling seven-day periods.
- Language percentages use byte counts from up to 20 top-starred originals and show the top eight. Public repository count includes forks. Stars and forks received exclude forked projects.
- Impact is a rough public visibility measure. Round (4 × stars + 3 × forks + 2 × followers + public repos + 0.5 × annual commits) / 5 and cap at 100. It can saturate quickly. Avoid using this to rate developer ability.
- Collaboration uses public GitHub issue search across repositories. Merge rate divides merged PRs by closed PRs. Reviews count distinct PRs reviewed. Missing or incomplete searches and undefined rates display a dash.
- Repository health gives equal credit for file signals for README, license, tests, GitHub workflows, security and contributing guides. Presence alone cannot establish quality or passing builds.
- Anonymous reports use a ten-minute cache and keep one snapshot per queried user per UTC day in `~/.cache/gitpulse/public-v2.db`. History shows up to 30 previous samples. Delete this database while GitPulse is stopped to clear local history. Authenticated requests bypass snapshot reads for current results and never save them. Large accounts can exhaust GitHub's anonymous quota.

## GitHub Actions

Add this step to a Linux job with Python 3.10+ after checking out this repository. Schedule the job weekly if desired. The action writes a file in the runner workspace. Upload it as an artifact or commit it using a separate step.

```yaml
- uses: ./
  with:
    username: tusar-ops
    output: gitpulse.svg
  env:
    GITHUB_TOKEN: ${{ github.token }}
```

For tests and build instructions see [Contributing](CONTRIBUTING.md). MIT licensed.
