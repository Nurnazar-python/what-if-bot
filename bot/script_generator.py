"""AI-written narration script for the cutout-tales renderer."""
import json
import logging

from .ai import ask_ai

logger = logging.getLogger(__name__)

SYSTEM = """You write punchy narration for narrated cutout-style story videos (Grow With Kaz style: 'What if you were born as...').

Rules:
- Output ONLY a JSON array of strings. Each string is one narration sentence (one on-screen shot).
- Short format: 14-20 sentences, each 8-16 words, total ~60-90 seconds when spoken.
- Long format: 70-95 sentences, each 8-16 words, total ~9-12 minutes when spoken.
- Second person, past tense, cinematic and specific. Build a real story with a beginning, a turn, and an open ending.
- No headings, no stage directions, no emojis. Just sentences to be spoken.
"""


def generate_script(title: str, topic: str, fmt: str) -> list:
    goal = "Shorts, 60-90 seconds" if fmt == "short" else "full YouTube video, 9-12 minutes"
    prompt = f"Title: {title}\nTopic: {topic}\nFormat: {goal}\n\nWrite the narration sentences as a JSON array of strings."
    response = ask_ai(prompt, system=SYSTEM)
    text = response.strip()
    if text.startswith("```"):
        text = text.split("```")[1]
        if text.startswith("json"):
            text = text[4:]
        text = text.strip().rstrip("```").strip()
    try:
        lines = json.loads(text)
        if not isinstance(lines, list):
            raise ValueError("not a list")
        lines = [str(x).strip() for x in lines if str(x).strip()]
    except Exception as e:
        logger.error(f"Script generation failed: {e}; raw={response[:300]}")
        lines = [
            f"This is the story of {title}.",
            topic or "Everything changes in a single moment.",
            "You wake up and the world is different.",
            "At first, it feels like a dream.",
            "Then the small details start to give it away.",
            "You learn the rules the hard way.",
            "Every choice costs something.",
            "And by the end, nothing feels quite the same.",
        ]
    if fmt == "short":
        return lines[:24]
    return lines[:110]
