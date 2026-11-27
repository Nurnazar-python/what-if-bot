"""Generate episode.json for what-if-animation-bot using LLM + what-if-animation skill schema."""
import json
import logging
from .ai import ask_ai

logger = logging.getLogger(__name__)

EPISODE_SCHEMA = """{
  "id": "PascalCase",
  "slug": "kebab-case",
  "topic": "What if ...?",
  "title": ["WHAT IF YOU COULD", "...?"],
  "voice": {"id": "TX3LPaxmHKxFdv7VOQHJ", "model": "eleven_multilingual_v2", "settings": {"stability": 0.4, "similarity_boost": 0.8, "style": 0.35, "use_speaker_boost": true}},
  "script": [
    {"beat": "1 cold open, demo 1 (small and selfish)", "text": "..."},
    {"beat": "1 cold open, demo 2 (useful)", "text": "..."},
    {"beat": "1 cold open, demo 3 (a little uncanny)", "text": "..."},
    {"beat": "2 the premise (title card)", "text": "What if ...?"},
    {"beat": "4 the turn: the cost, one real fact", "text": "One catch: ... That's real."},
    {"beat": "5-7 folded into a question", "text": "..."}
  ],
  "science": [{"claim": "...", "working": "...", "source": "..."}],
  "gaps": {"pairs": {}},
  "cast": ["pipHood"],
  "shots": [{"id": "S1", "size": "wide", "set": "...", "key": 14, "note": "..."}],
  "edit": [{"shot": "S1", "at": "f:0"}],
  "end": "f:560",
  "fx": [],
  "sound": {"clips": {}, "events": [], "ambience": [], "music": {"prompt": "...", "len": 30}, "levels": {"sfx_lu": -14, "music_lu": -22, "music_duck": true, "sfx_duck": true, "target_lu": -14}}
}"""

SYSTEM_PROMPT = """You are a What-If animation script writer following the what-if-animation skill.

Seven-beat formula, 15-25 seconds, 45-65 words:
1. Cold open: three quick demos of the power (small selfish, useful, uncanny). Power word said every time.
2. Premise: title card "What if ...?" + one rule.
3. Fun: one line.
4. Turn: one real fact with a NUMBER, checked. "That's real." then cliffhanger question. Never invent numbers.
5-7. Folded into last line.

Rules:
- Second person, present tense, short sentences (3-8 words).
- Every line is a picture.
- Original characters only (Pip, Mo, sis, mom, suit). No real people, no brands, no famous characters.
- Title: two lines, capitals. Line 1 "WHAT IF YOU COULD", line 2 power in 4 words or fewer with ?
- Science field: real claims with working + source.
- Shots: 9-14 shots varying size/angle. Cast from rig.
- Edit cues: word, S1+2, f:123, s:4.2, reverse/look for power.
- Sound: clips (prompt, len), events per action, ambience, music bed, levels.

Output ONLY valid JSON matching schema. No markdown. No explanation."""


def generate_episode_json(topic: str, slug: str, title: str = None) -> dict:
    """Generate complete episode.json for a topic."""
    prompt = f"""Topic: {topic}
Slug: {slug}
Title (optional): {title or ''}

Generate episode.json matching this schema:
{EPISODE_SCHEMA}

Remember: 45-65 words, 15-25 seconds, 6 script beats, real science with number, 9-14 shots, sound design."""

    try:
        response = ask_ai(prompt, system=SYSTEM_PROMPT)
        # Clean response - remove markdown fences if present
        text = response.strip()
        if text.startswith("```"):
            text = text.split("```")[1]
            if text.startswith("json"):
                text = text[4:]
        text = text.strip().rstrip("```").strip()
        
        episode = json.loads(text)
        episode["slug"] = slug
        episode["id"] = episode.get("id", slug.replace("-", "").title())
        if title:
            episode["title"] = [title.upper().split(" ", 1)[0], title.upper().split(" ", 1)[1] if " " in title else "?"]
        return episode
    except json.JSONDecodeError as e:
        logger.error(f"LLM output not valid JSON: {e}\nRaw: {response[:500]}")
        raise ValueError(f"Failed to generate valid episode.json: {e}")
    except Exception as e:
        logger.error(f"Episode generation failed: {e}")
        raise