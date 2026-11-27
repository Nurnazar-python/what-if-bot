"""Dispatch GitHub Actions workflow for video generation + push episode.json."""
import os
import time
import base64
import logging
import requests

logger = logging.getLogger(__name__)

GITHUB_API = "https://api.github.com"
GITHUB_TOKEN = os.getenv("GITHUB_TOKEN") or os.getenv("BOT_GITHUB_PAT")

# Shots template - minimal React component to avoid missing shots.tsx
SHOTS_TSX_TEMPLATE = """// Auto-generated shot list
import {{React}} from 'react';
export const shots = {{}};
export default function Shot() {{ return null; }}
"""

INDEX_TSX_TEMPLATE = """// Auto-generated episode
import {{Composition}} from 'remotion';
import Shot from './shots';
export const id = '{id}';
export default function Index() {{
  return <Composition id="{id}" component={{Shot}} durationInFrames={{560}} fps={{30}} width={{1920}} height={{1080}} />;
}}
"""


def check_episode_exists(repo: str, slug: str) -> bool:
    """Check if episode directory exists in repo."""
    if not GITHUB_TOKEN:
        return False
    headers = {"Authorization": f"token {GITHUB_TOKEN}", "Accept": "application/vnd.github+json"}
    url = f"{GITHUB_API}/repos/{repo}/contents/src/episodes/{slug}"
    try:
        resp = requests.get(url, headers=headers, timeout=30)
        return resp.status_code == 200
    except Exception:
        return False


def dispatch_workflow(repo: str, event_type: str, client_payload: dict) -> dict:
    """Dispatch a repository_dispatch event to GitHub."""
    if not GITHUB_TOKEN:
        return {"success": False, "error": "GITHUB_TOKEN not set"}

    headers = {
        "Authorization": f"token {GITHUB_TOKEN}",
        "Accept": "application/vnd.github.everest-preview+json",
        "Content-Type": "application/json",
    }

    payload = {"event_type": event_type, "client_payload": client_payload}
    url = f"{GITHUB_API}/repos/{repo}/dispatches"
    try:
        resp = requests.post(url, headers=headers, json=payload, timeout=30)
        if resp.status_code == 204:
            return {"success": True, "workflow_run_id": time.time()}
        return {"success": False, "error": f"HTTP {resp.status_code}: {resp.text}", "status_code": resp.status_code}
    except Exception as e:
        return {"success": False, "error": str(e)}


def push_file_to_github(repo: str, path: str, content: str, message: str = "Add file", branch: str = "main") -> dict:
    """Push a file to GitHub repo via API."""
    if not GITHUB_TOKEN:
        return {"success": False, "error": "GITHUB_TOKEN not set"}

    headers = {"Authorization": f"token {GITHUB_TOKEN}", "Accept": "application/vnd.github+json", "Content-Type": "application/json"}
    url = f"{GITHUB_API}/repos/{repo}/contents/{path}"
    
    # Get SHA if file exists
    sha = None
    try:
        r = requests.get(url, headers=headers, timeout=30)
        if r.status_code == 200:
            sha = r.json().get("sha")
    except Exception:
        pass
    
    encoded = base64.b64encode(content.encode("utf-8")).decode("utf-8")
    payload = {"message": message, "content": encoded, "branch": branch}
    if sha:
        payload["sha"] = sha
    
    try:
        resp = requests.put(url, headers=headers, json=payload, timeout=30)
        if resp.status_code in (200, 201):
            return {"success": True, "commit": resp.json().get("commit", {}).get("sha")}
        return {"success": False, "error": f"HTTP {resp.status_code}: {resp.text}", "status_code": resp.status_code}
    except Exception as e:
        return {"success": False, "error": str(e)}


def push_full_episode(repo: str, slug: str, episode_files: dict) -> dict:
    """Push all 5 episode files to what-if-animation-bot repo + update index.ts registry."""
    base_path = f"src/episodes/{slug}"
    episode_id = episode_files["episode_json"].get("id", slug.replace("-", "").title())
    results = []
    
    files_to_push = [
        ("episode.json", json.dumps(episode_files["episode_json"], indent=2, ensure_ascii=False)),
        ("shots.tsx", episode_files["shots_tsx"]),
        ("index.tsx", episode_files["index_tsx"]),
        ("timeline.json", json.dumps(episode_files["timeline_json"], indent=2)),
        ("words.json", json.dumps(episode_files["words_json"], indent=2)),
    ]
    
    for filename, content in files_to_push:
        r = push_file_to_github(repo, f"{base_path}/{filename}", content, f"Add {filename} for {slug}")
        results.append((filename, r))
    
    # Update src/episodes/index.ts registry
    import_var = episode_id[0].lower() + episode_id[1:]  # GravityReversed -> gravityReversed
    index_ts = f"""// The registry: add each new episode here (one import, one entry).
import {{ rewind }} from './rewind';
import {{ copyPaste }} from './copy-paste';
import {{ gravityReversed }} from './gravity-reversed';
import {{ {import_var} }} from './{slug}';

export const EPISODES = [rewind, copyPaste, gravityReversed, {import_var}];
"""
    r = push_file_to_github(repo, "src/episodes/index.ts", index_ts, f"Add {episode_id} to registry")
    results.append(("index.ts", r))
    
    failed = [name for name, r in results if not r["success"]]
    if failed:
        return {"success": False, "error": f"Failed to push: {', '.join(failed)}", "details": results}
    return {"success": True, "details": results}


class VideoDispatcher:
    """Handles video workflow dispatch with episode generation."""

    def __init__(self, repo: str = None):
        self.repo = repo or os.getenv("GITHUB_REPO", "Nurnazar-python/what-if-animation-bot")

    def start(self, slug: str, topic: str, title: str, chat_id: int, episode_files: dict = None) -> dict:
        """Start video generation workflow. Optionally push episode first.
        
        If episode already exists in repo, skip push and just dispatch.
        """
        # Check if episode already exists
        if check_episode_exists(self.repo, slug):
            logger.info(f"Episode {slug} already exists in repo, skipping push")
        elif episode_files:
            push_result = push_full_episode(self.repo, slug, episode_files)
            if not push_result["success"]:
                logger.error(f"Failed to push episode: {push_result.get('error')}")
                return {"success": False, "error": push_result.get("error"), "push_details": push_result.get("details")}
            logger.info(f"Episode pushed for {slug}")

        payload = {
            "slug": slug,
            "topic": topic,
            "title": title,
            "chat_id": str(chat_id),
        }

        result = dispatch_workflow(self.repo, "render-video", payload)
        if result["success"]:
            logger.info(f"Workflow dispatched for {slug}")
        else:
            logger.error(f"Failed to dispatch workflow: {result.get('error')}")
        return result

    def check_status(self) -> dict:
        return {"success": True, "note": "Check GitHub Actions manually"}

    def episode_exists(self, slug: str) -> bool:
        """Check if episode template exists in repo."""
        return check_episode_exists(self.repo, slug)


# Import json
import json