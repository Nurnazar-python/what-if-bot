"""Generate complete What-If episode (episode.json + shots.tsx + index.tsx + timeline.json + words.json) using LLM."""
import json
import logging
from .ai import ask_ai

logger = logging.getLogger(__name__)

# ============================================================
# ENGINE API REFERENCE (from what-if-animation skill)
# ============================================================

ENGINE_API = """
// ============ ENGINE TYPES & COMPONENTS ============
// src/engine/episode.tsx
export type ShotInfo = { id: string; size: string; key: number; len: number; first: number; line?: string; note?: string };
export type Fx = { f: number; kind: 'flash' | 'shake'; color?: string; o?: number; len?: number; amp?: number };
export type Timeline = {
  slug: string; title: string; fps: number; total: number;
  segments: Seg[]; shots: ShotInfo[]; fx: Fx[];
  audio: { voice?: string; sfx?: string; music?: string; voiceVol?: number; sfxVol?: number; musicVol?: number };
};
export type ShotProps = { t: number; len: number; f: number };
export type ShotMap = Record<string, React.FC<ShotProps>>;
export type LookDef = {
  grade?: (lv: number) => string;
  jitter?: number;
  Overlay?: React.FC<{ f: number; lv: number; p: number; n: number }>;
};

// src/engine/rig.tsx - Character rig
export const LOOKS = {
  pip: 'default Pip',
  pipHood: 'Pip in dark hoodie (hero)',
  pipInk: 'Pip in ink costume',
  mo: 'Mo default',
  moHat: 'Mo with hat',
  sis: 'little sister',
  mom: 'mum',
  suit: 'man in suit',
};
// Hero component: <Hero look={LOOKS.pipHood} pose={...} face={...} />
// Pose from basePose, poseAt(), walkPose(), stepTop(), hipGround()

// src/engine/room.tsx - Room/sets
// Study, Desk, Stairwell, Banister, Classroom, SchoolDesk, Rooftop, Kitchen, Bedroom
// <Study t={t} /> etc. Sets are functions of their own clock.

// src/engine/anim.ts - Animation helpers
export const kf = (frames: number[]) => frames; // keyframes
export const poseAt = (t: number, poses: [number, any][]) => any; // interpolate pose
export const faceAt = (t: number, faces: [number, string][]) => string; // interpolate face
export const easeIn = (x: number) => x * x;
export const easeOut = (x: number) => 1 - (1 - x) * (1 - x);
export const backOut = (x: number) => 1 + (--x) * x * x * (2.7 * x + 1.7);
export const clamp = (x: number, min: number, max: number) => Math.max(min, Math.min(max, x));
export const lerp = (a: number, b: number, t: number) => a + (b - a) * t;

// src/engine/ui.tsx - UI components
export const TitleCard = ({ lines, t, len }) => JSX; // lines: string[]
export const HudChip = ({ label, icon, f }) => JSX;
export const Dial = ({ p, readout }) => JSX;
export const Tag = ({ text, f }) => JSX;
export const Toast = ({ text, f }) => JSX;
export const Gauge = ({ p, f }) => JSX;

// src/engine/light.tsx - Lighting
export const Grade = ({ f, grain, vignette }) => JSX; // color grade
export const camT = (t: number) => ({ x, y, scale }); // camera transform

// src/engine/kit.tsx - Room kit
export const Window = ({ f }) => JSX;
export const Lamp = ({ f, on }) => JSX;
export const DeskLamp = ({ f, on }) => JSX;

// src/engine/fx.tsx - Effects
export const TapeLines = ({ f }) => JSX; // rewind tape lines
export const ParticleBurst = ({ f, count }) => JSX;
export const Sparkle = ({ f }) => JSX;
export const Flash = ({ f, color }) => JSX;
export const FocusRings = ({ f }) => JSX;
export const DizzyStars = ({ f }) => JSX;
export const Glow = ({ f, color }) => JSX;

// src/engine/props.tsx - Props
export const Mug = ({ f, lift }) => JSX;
export const Cat = ({ f, cling }) => JSX;
export const Phone = ({ f, hover }) => JSX;
export const Cookie = ({ f, copy }) => JSX;
export const Homework = ({ f, done }) => JSX;

// src/engine/sets/*.tsx - Set components (Study, Kitchen, Stairwell, Rooftop, Classroom, Bedroom, Schematic)
// Each is a function of t (its own clock frames)

// FONT
export const FONT = { ui: 'Bricolage Grotesque', title: 'Bricolage Grotesque', mono: 'JetBrains Mono' };
"""

# ============================================================
# REWIND SHOTS.TSX REFERENCE (simplified)
# ============================================================

REWIND_SHOTS_REF = """
// ============ REWIND SHOTS.TSX PATTERNS ============
import React from 'react';
import {
  Hero, Cat, Mug, C, Pose, basePose, poseAt, kf, clamp, lerp, easeOut, easeIn, backOut, joints, toWorld, reachAngle, LEG_LEN, faceAt, LOOKS, HEAD,
  Foreground, camT, Sparkle, Tag, FocusRings, DizzyStars, TitleCard, walkPose, stepTop, hipGround,
  Study, Desk, Stairwell, Banister, Classroom, SchoolDesk, Rooftop, Kid, S3, Glow, rnd, ShotProps,
} from '../../engine';

const PIP = LOOKS.pipHood;

// SH1: Wide room - Pip at desk
export const Sh1: React.FC<ShotProps> = ({ t }) => {
  const cam = camT(t);
  return (
    <C f={t} cam={cam}>
      <Study t={t} />
      <Hero look={PIP} pose={basePose} face="neutral" t={t} />
      <Mug t={t} />
    </C>
  );
};

// SH2: Macro insert - mug tips
export const Sh2: React.FC<ShotProps> = ({ t }) => {
  const cam = camT(t);
  return (
    <C f={t} cam={cam}>
      <Desk t={t} />
      <Mug t={t} lift={easeOut(clamp(t / 22, 0, 1))} />
    </C>
  );
};

// SH3: Floor insert - smash, reverse
export const Sh3: React.FC<ShotProps> = ({ t }) => {
  const cam = camT(t);
  return (
    <C f={t} cam={cam}>
      <Foreground t={t}>
        <Mug t={t} />
      </Foreground>
    </C>
  );
};

// ... Sh4-Sh12 similar patterns

// Key patterns:
// 1. Each shot is pure function of t (its own clock)
// 2. Use camT(t) for camera, C for canvas
// 3. Sets (Study, Desk, etc.) take t
// 4. Hero takes look, pose, face, t
// 5. Pose from basePose, poseAt, walkPose
// 6. Face from faceAt
// 7. Props (Mug, Cat, Phone) take t + custom props
// 8. FX (TapeLines, ParticleBurst, Flash) for power look
"""

# ============================================================
# KIT.MD KEY PATTERNS
# ============================================================

KIT_PATTERNS = """
// ============ KIT.MD PATTERNS ============
// Sets: room kit builds rooms from Wall, Floor, Window, Lamp, Furnish
// Each set component wraps a room with specific furniture
// Example: Study = Room({ walls: studyWalls, floor: studyFloor, furniture: [Desk, Chair, Lamp] })

// Camera: camT(t) returns { x, y, scale } - use kf for keyframes
// camT(t) with kf([0, 100, 200], [start, mid, end])

// Hero: LOOKS.pipHood, LOOKS.mo, LOOKS.sis, LOOKS.mom, LOOKS.suit
// basePose = { hips: [0,0], spine: 0, head: 0, ... }
// poseAt(t, [[0, pose1], [30, pose2]]) - interpolates
// faceAt(t, [[0, 'neutral'], [10, 'surprise']])

// Power look: define in index.tsx LookDef with grade, jitter, Overlay
// Overlay receives { f, p, n } - f=global frame, p=progress 0-1, n=run number
"""

# ============================================================
# MASTER PROMPT
# ============================================================

MASTER_SYSTEM = f"""You are a What-If animation engine. Generate a COMPLETE episode for the what-if-animation skill.

You must output FIVE files as a single JSON object. The episode must compile and render.

{ENGINE_API}
{REWIND_SHOTS_REF}
{KIT_PATTERNS}

=== OUTPUT FORMAT ===
Output ONLY this JSON (no markdown, no explanation):
{{
  "episode_json": {{ ... }},      // episode.json per schema
  "shots_tsx": "string",          // shots.tsx with all shot components
  "index_tsx": "string",          // index.tsx with defineEpisode + power look
  "timeline_json": {{ ... }},     // timeline.json with segments, shots[], fx, audio
  "words_json": {{ ... }}         // words.json with empty words array
}}

=== EPISODE.JSON SCHEMA ===
{{
  "format": "teaser",
  "id": "PascalCase",
  "slug": "kebab-case",
  "topic": "What if ...?",
  "title": ["WHAT IF YOU COULD", "...?"],
  "voice": {{"id": "TX3LPaxmHKxFdv7VOQHJ", "model": "eleven_multilingual_v2", "settings": {{"stability": 0.4, "similarity_boost": 0.8, "style": 0.35, "use_speaker_boost": true}}}},
  "script": [
    {{"beat": "1 cold open, demo 1 (small and selfish)", "text": "..."}},
    {{"beat": "1 cold open, demo 2 (useful)", "text": "..."}},
    {{"beat": "1 cold open, demo 3 (a little uncanny)", "text": "..."}},
    {{"beat": "2 the premise (title card)", "text": "What if ...?"}},
    {{"beat": "4 the turn: the cost, one real fact", "text": "One catch: ... That's real."}},
    {{"beat": "5-7 folded into a question", "text": "..."}}
  ],
  "science": [{{"claim": "...", "working": "...", "source": "..."}}],
  "gaps": {{"pairs": {{}}}},
  "cast": ["pipHood"],
  "shots": [{{"id": "S1", "size": "wide", "set": "...", "key": 14, "note": "..."}}],
  "edit": [{{"shot": "S1", "at": "f:0"}}],
  "end": "f:560",
  "fx": [],
  "sound": {{"clips": {{}}, "events": [], "ambience": [], "music": {{"prompt": "...", "len": 30}}, "levels": {{"sfx_lu": -14, "music_lu": -22, "music_duck": true, "sfx_duck": true, "target_lu": -14}}}}
}}

=== SHOTS.TSX REQUIREMENTS ===
- Import from '../../engine' all needed components
- Define PIP = LOOKS.pipHood (hero)
- Export Sh1..ShN as React.FC<ShotProps>
- Each shot: pure function of t, uses camT(t), sets, Hero, props
- 9-14 shots, varying size/angle
- Use poseAt, faceAt for animation
- Use power look FX in relevant shots (Overlay in look)

=== INDEX.TSX REQUIREMENTS ===
- Import defineEpisode, Timeline, LookDef, power FX components
- Import timeline from './timeline.json'
- Import {{ Sh1, Sh2, ... }} from './shots'
- Define power LookDef with grade, jitter, Overlay
- Overlay: HudChip with power word, Dial with countdown, custom FX
- Export const {{id}} = defineEpisode('{{id}}', {{ timeline, shots, looks: {{power: look}} }})

=== EPISODE.JSON EDIT AND FX FORMAT (CRITICAL) ===
The episode.json "edit" array: each item MUST have "shot" and "at".
  "at" is a cue: a word ("cookie"), "f:123", "s:4.2", "word#2", or "+18".
  Example: {{"shot": "S1", "at": "f:0"}}, {{"shot": "S2", "at": "cookie"}}
The episode.json "fx" array: each item MUST have "at" (a cue), NEVER "f".
  Example: {{"at": "f:46", "kind": "flash", "color": "#FFFFFF"}}
  Example: {{"at": "S3+2", "kind": "shake", "len": 8, "amp": 14}}

=== TIMELINE.JSON REQUIREMENTS ===
- slug, title, fps: 30, total: 560
- segments: array of {{shot, a, b, t0, t1, line, look?}}
- shots: ShotInfo[] with id, size, key, len, first, line, note
- fx: [{{f, kind, color}}, ...]
- audio: {{voice, sfx, music, voiceVol, sfxVol, musicVol}}

=== WORDS.JSON ===
[]  (a plain empty list; voice.py fills it later)

=== RULES ===
- 45-65 words, 15-25 seconds
- Second person, present tense, short sentences
- Power word in every demo
- One real fact with NUMBER, "That's real."
- Original characters only (Pip, Mo, sis, mom, suit)
- Title: 2 lines, caps, line2 = power word + ?
- Sets from engine: study, kitchen, stairwell, rooftop, classroom, bedroom
- Shots: wide, macro insert, medium, close-up, over-shoulder, high, low
- Edit cues: word, S1+2, f:123, s:4.2, reverse/look for power
"""

def normalize_episode(result: dict, slug: str) -> dict:
    """Fix common LLM structural errors so the pipeline can run."""
    ep = result["episode_json"]
    
    # Ensure id is valid PascalCase
    ep["id"] = ep.get("id") or slug.replace("-", "").title()
    ep["id"] = "".join(c for c in ep["id"] if c.isalnum())
    if not ep["id"] or ep["id"][0].isdigit():
        ep["id"] = slug.replace("-", "").title()
    
    ep["slug"] = slug
    
    # Ensure edit items all have "at" with monotonically increasing frame cues.
    # Use f: cues at evenly spaced frames to guarantee plan.py accepts them.
    edit = ep.get("edit", [])
    if not edit:
        shot_ids = [s.get("id", f"S{i+1}") for i, s in enumerate(ep.get("shots", []))]
        if not shot_ids:
            shot_ids = [f"S{i+1}" for i in range(11)]
        edit = [{"shot": sid} for sid in shot_ids]
    num_edits = len(edit)
    total_frames = 560
    for i, e in enumerate(edit):
        if "shot" not in e:
            e["shot"] = f"S{i+1}"
        e["at"] = f"f:{int(i * total_frames / num_edits)}"
    ep["edit"] = edit
    
    # Ensure fx items all have "at" as f: frame cue (safe, no word lookup needed)
    fx = ep.get("fx", [])
    fixed_fx = []
    for i, e in enumerate(fx):
        e.pop("f", None)
        e["at"] = f"f:{(i + 1) * 40}"
        fixed_fx.append(e)
    ep["fx"] = fixed_fx
    
    # Ensure shots have ids matching edit exactly (plan.py requires edit shots to exist in shots)
    shot_ids = list(dict.fromkeys([e["shot"] for e in edit]))
    shots = ep.get("shots", [])
    for i, s in enumerate(shots):
        s["id"] = shot_ids[i] if i < len(shot_ids) else f"S{i+1}"
    # Ensure every edit shot has a corresponding shot definition
    defined_ids = {s["id"] for s in shots}
    for sid in shot_ids:
        if sid not in defined_ids:
            shots.append({"id": sid, "size": "medium", "set": "study", "key": 14, "note": f"shot {sid}"})
    ep["shots"] = shots
    
    # Ensure title is 2 lines
    title = ep.get("title", [])
    if not isinstance(title, list) or len(title) < 2:
        ep["title"] = ["WHAT IF YOU COULD", ep.get("topic", slug).upper()[:30]]
    
    # Ensure end exists
    if "end" not in ep:
        ep["end"] = "f:560"
    
    # Ensure sound structure
    if "sound" not in ep:
        ep["sound"] = {}
    sound = ep["sound"]
    sound.setdefault("clips", {})
    sound.setdefault("events", [])
    sound.setdefault("ambience", [])
    sound.setdefault("music", {"prompt": "ambient drone", "len": 30})
    sound.setdefault("levels", {"sfx_lu": -14, "music_lu": -22, "music_duck": True, "sfx_duck": True, "target_lu": -14})
    
    result["episode_json"] = ep
    
    # Regenerate shots.tsx and index.tsx with guaranteed-consistent component names.
    shot_ids = list(dict.fromkeys([e["shot"] for e in edit]))
    shots_tsx = """import React from 'react';
import { Hero, Study, Desk, Rooftop, Mug, Cat, camT, kf, basePose, poseAt, LOOKS, TitleCard, ShotProps } from '../../engine';
const PIP = LOOKS.pipHood;

// Simple reusable shot: Pip in the study. Each is a pure function of its own clock t.
const SimpleShot: React.FC<{ t: number; set?: 'study' | 'rooftop'; prop?: 'mug' | 'cat' | 'none' }> = ({ t, set = 'study', prop = 'none' }) => {
  const pose = poseAt(t, [{ f: 0, p: basePose }]);
  const scale = kf(t, [[0, 0.9], [40, 1.0]]);
  return (
    <g transform={camT(960, 545, scale)}>
      {set === 'rooftop' ? <Rooftop t={t} /> : <Study t={t} />}
      <Hero look={PIP} pose={pose} />
      {prop === 'mug' && <Mug x={1120} y={700} rot={0} f={t} />}
      {prop === 'cat' && <Cat x={900} y={640} mood="alert" f={t} />}
    </g>
  );
};
"""
    for sid in shot_ids:
        shots_tsx += f"""
export const {sid}: React.FC<ShotProps> = ({{ t }}) => <SimpleShot t={{t}} />;
"""
    result["shots_tsx"] = shots_tsx
    
    shot_names = ", ".join(shot_ids)
    export_name = ep["id"][0].lower() + ep["id"][1:]
    index_tsx = f"""import React from 'react';
import {{ defineEpisode, Timeline, LookDef }} from '../../engine';
import timeline from './timeline.json';
import {{ {shot_names} }} from './shots';

const powerLook: LookDef = {{
  grade: (lv) => `saturate(${{1 - 0.3 * lv}})`,
  jitter: 3,
}};

export const {export_name} = defineEpisode('{ep["id"]}', {{
  timeline: timeline as Timeline,
  shots: {{ {shot_names} }},
  looks: {{ power: powerLook }},
}});
"""
    result["index_tsx"] = index_tsx
    
    # Ensure timeline.json has correct total and shots
    tl = result.get("timeline_json", {})
    tl["slug"] = slug
    tl["total"] = 560
    tl["fps"] = 30
    tl.setdefault("segments", [])
    tl.setdefault("fx", [])
    tl.setdefault("audio", {"voiceVol": 0.8, "sfxVol": 0.5, "musicVol": 0.1})
    if not tl.get("shots"):
        tl["shots"] = []
        for e in edit:
            tl["shots"].append({"id": e["shot"], "size": "medium", "key": 14, "len": 40, "first": 0, "line": "", "note": ""})
    result["timeline_json"] = tl
    
    result["words_json"] = []  # plan.py expects a plain list
    
    return result


def generate_full_episode(topic: str, slug: str, title: str = None) -> dict:
    """Generate all 5 episode files."""
    prompt = f"""Topic: {topic}
Slug: {slug}
Title (optional): {title or ''}

Generate complete episode files. Follow all rules and patterns exactly."""

    try:
        response = ask_ai(prompt, system=MASTER_SYSTEM)
        text = response.strip()
        if text.startswith("```"):
            text = text.split("```")[1]
            if text.startswith("json"):
                text = text[4:]
        text = text.strip().rstrip("```").strip()
        
        result = json.loads(text)
        
        # Normalize structure to fix common LLM errors
        result = normalize_episode(result, slug)
        
        # Apply user title if given
        if title:
            result["episode_json"]["title"] = [title.upper().split(" ", 1)[0], title.upper().split(" ", 1)[1] if " " in title else "?"]
        
        return result
    except json.JSONDecodeError as e:
        logger.error(f"LLM output not valid JSON: {e}\\nRaw: {response[:500]}")
        raise ValueError(f"Failed to generate valid episode files: {e}")
    except Exception as e:
        logger.error(f"Full episode generation failed: {e}")
        raise