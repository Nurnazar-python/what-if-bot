"""Read live GitHub Actions progress so the bot can report what is actually happening."""
import logging
import os

import requests

logger = logging.getLogger(__name__)

API = "https://api.github.com"


def get_progress(repo: str = None) -> str:
    """Return a short, human-readable summary of the newest workflow run and its steps."""
    token = os.getenv("GITHUB_TOKEN") or os.getenv("BOT_GITHUB_PAT")
    repo = repo or os.getenv("GITHUB_REPO", "Nurnazar-python/what-if-animation-bot")
    if not token:
        return "No GitHub token available, so I cannot read the live logs."
    headers = {"Authorization": f"token {token}", "Accept": "application/vnd.github+json"}
    try:
        runs = requests.get(f"{API}/repos/{repo}/actions/runs?per_page=3", headers=headers, timeout=15).json()
        items = runs.get("workflow_runs", [])
        if not items:
            return "There are no workflow runs yet."
        run = items[0]
        lines = [
            f"Latest Actions run: #{run.get('run_number')}",
            f"Status: {run.get('status')}",
            f"Conclusion: {run.get('conclusion') or 'still running'}",
            f"Started: {run.get('created_at')}",
        ]
        jobs = requests.get(run["jobs_url"], headers=headers, timeout=15).json().get("jobs", [])
        for job in jobs:
            lines.append(f"Job '{job.get('name')}': {job.get('status')} / {job.get('conclusion') or 'running'}")
            for step in job.get("steps", []):
                lines.append(f"  - {step.get('name')}: {step.get('conclusion') or step.get('status')}")
        return "\n".join(lines)
    except Exception as e:
        logger.warning(f"Progress read failed: {e}")
        return f"I could not read the Actions log right now ({e})."
