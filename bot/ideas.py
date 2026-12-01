"""Creative idea suggestions for the bot."""
from .ai import ask_ai

SYSTEM = """You are a wildly creative story idea generator for short narrated 'What if you were born as...' cutout-animation videos.

Give exactly 3 specific, vivid, original ideas. Each idea is ONE short line (max 12 words) containing a title in quotes and a 3-6 word hook.
Avoid famous characters, brands, and anything clones another channel's episode.
Output as a plain numbered list, no markdown, no intro."""


def suggest_ideas(seed: str = "") -> str:
    prompt = "Suggest 3 story ideas." + (f" The user is interested in: {seed}." if seed else "")
    try:
        return ask_ai(prompt, system=SYSTEM).strip()
    except Exception:
        return (
            '1. "Born as a Lighthouse Keeper" — a storm, a light, a choice\n'
            '2. "Born as a Racing Driver" — one lap, everything on the line\n'
            '3. "Born as a Street Magician" — the trick that changed the city'
        )
