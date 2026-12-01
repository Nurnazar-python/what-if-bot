"""AI-driven detection of video creation triggers, title, topic and format."""
import json
import logging
from typing import Dict, Any

from .ai import ask_ai

logger = logging.getLogger(__name__)

SYSTEM = """You are the brain of a Telegram video-creation bot. Analyze the user's message.

Decide:
- wants_video: true if the user wants to CREATE a video (any mention of making, generating, creating a video about an idea, "what if", "born as", a story, a short, a YouTube video). false for normal chat, questions, status checks.
- title: a short catchy video title if the user provided one OR one is clearly implied. null if no title was given.
- topic: what the video should be about. null if not clear.
- format: "short" if the user said short / Shorts / TikTok / Reels / vertical / 60-90 seconds. "long" if they said full / long / YouTube video / 9-12 minutes / 16:9. null if not specified.
- slug: a lowercase kebab-case slug derived from title or topic (max 40 chars). null if no title/topic.

Rules:
- A title is an explicit name for the video, e.g. "Born as a Cowboy in 1899", "The Last Diner". If the user just says "make a video about X" without naming it, title is null.
- Do NOT invent a title. Only extract one the user actually gave.
- Return ONLY valid JSON, no markdown.

Output: {"wants_video": true/false, "title": string|null, "topic": string|null, "format": "short"|"long"|null, "slug": string|null}"""


def detect(message: str) -> Dict[str, Any]:
    response = ask_ai(message, system=SYSTEM)
    text = response.strip()
    if text.startswith("```"):
        text = text.split("```")[1]
        if text.startswith("json"):
            text = text[4:]
        text = text.strip().rstrip("```").strip()
    try:
        result = json.loads(text)
    except json.JSONDecodeError:
        logger.warning(f"Intent JSON parse failed: {response[:300]}")
        result = {"wants_video": False}
    for key in ("wants_video", "title", "topic", "format", "slug"):
        result.setdefault(key, None)
    return result
