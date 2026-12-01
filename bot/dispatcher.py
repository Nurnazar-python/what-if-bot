"""Dispatch the new Python-skill render workflow on GitHub Actions."""
import os
import time
import logging
import requests

logger = logging.getLogger(__name__)

GITHUB_API = "https://api.github.com"
GITHUB_TOKEN = os.getenv("GITHUB_TOKEN") or os.getenv("BOT_GITHUB_PAT")
DEFAULT_REPO = "Nurnazar-python/what-if-animation-bot"


def dispatch_workflow(repo: str, event_type: str, client_payload: dict) -> dict:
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
        return {"success": False, "error": f"HTTP {resp.status_code}: {resp.text}"}
    except Exception as e:
        return {"success": False, "error": str(e)}


class VideoDispatcher:
    def __init__(self, repo: str = None):
        self.repo = repo or os.getenv("GITHUB_REPO", DEFAULT_REPO)

    def start(self, slug: str, topic: str, title: str, chat_id: int, video_format: str = "short", narration: list = None) -> dict:
        payload = {
            "slug": slug,
            "topic": topic or title,
            "title": title,
            "chat_id": str(chat_id),
            "format": video_format,
            "narration": narration or [],
        }
        result = dispatch_workflow(self.repo, "render-video", payload)
        if result["success"]:
            logger.info(f"Dispatched {video_format} video for {slug}")
        else:
            logger.error(f"Dispatch failed: {result.get('error')}")
        return result
