import datetime
import json
import os
import random
import re
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent


def load_json(path: Path, default):
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return default


def save_json(path: Path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def sanitize_err(text: str) -> str:
    return re.sub(r'key=[^&\s"\']+', "key=REDACTED", str(text))


def log_mistake(agent_name: str, brand_id: str, lesson: str):
    """Record a verified mistake/lesson into data/mistakes_notebook.json so no agent repeats it."""
    nb_path = ROOT / "data/mistakes_notebook.json"
    nb = load_json(nb_path, {"lessons": []})
    lesson = str(lesson or "").strip()[:240]
    if not lesson:
        return
    nb.setdefault("lessons", []).append({
        "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat()[:16],
        "agent": agent_name,
        "brand_id": brand_id,
        "lesson": lesson,
    })
    nb["lessons"] = nb["lessons"][-50:]
    save_json(nb_path, nb)


def call_gemini_json(prompt: str, model: str = "gemini-3.8-flash", fallback_models=None, temperature: float = 0.85) -> dict:
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("Missing GEMINI_API_KEY secret.")
    candidates = []
    for m in [model] + (fallback_models or ["gemini-3.8-flash", "gemini-3.5-flash-lite"]):
        m = (m or "").strip()
        if m and m not in candidates:
            candidates.append(m)

    last_err = "Unknown error"
    headers = {"x-goog-api-key": api_key, "Content-Type": "application/json"}
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": temperature, "responseMimeType": "application/json"},
    }
    for m in candidates:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent"
        for attempt, wait_s in enumerate((8, 20, 40), start=1):
            try:
                resp = requests.post(url, headers=headers, json=payload, timeout=90)
                if resp.status_code in (429, 500, 502, 503, 504):
                    last_err = f"{m} HTTP {resp.status_code}"
                    if attempt < 3:
                        time.sleep(wait_s)
                        continue
                    break
                if resp.status_code == 404:
                    last_err = f"{m} HTTP 404"
                    break
                resp.raise_for_status()
                txt = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
                s, e = txt.find("{"), txt.rfind("}")
                return json.loads(txt[s : e + 1])
            except Exception as exc:
                last_err = sanitize_err(f"{m}: {exc}")[:220]
                if attempt < 3:
                    time.sleep(wait_s)
    raise RuntimeError(f"All Gemini models failed: {last_err}")


def _pick_unused_blueprints(brand_id: str, history: dict, count: int = 3) -> list:
    bank = load_json(ROOT / "config/story_bank.json", {}).get("blueprints", {})
    pool = list(bank.get(brand_id) or [])
    if not pool:
        return []
    used_ids = {r.get("blueprint_id") for r in history.get("reels", []) if r.get("blueprint_id")}
    fresh = [bp for bp in pool if bp.get("id") not in used_ids]
    if len(fresh) < count:
        fresh = pool
    random.shuffle(fresh)
    return fresh[:count]


def run_boardroom_council(brand: dict, config: dict, history: dict, insights: dict, custom_topic: str = "") -> dict:
    """
    Stage 1 & 2: Kael pitches 3 real-world grounded story concepts using Soren's YouTube/Reddit Intel + Story Bank.
    Then Kael, Soren, Lyra vote & AIRA (Chief of Staff) locks the #1 winner.
    """
    model = config["global"].get("gemini_model", "gemini-3.8-flash")
    fallbacks = config["global"].get("gemini_fallback_models", ["gemini-3.5-flash-lite"])
    intel = load_json(ROOT / "data/intel_brief.json", {})
    patterns = load_json(ROOT / "config/viral_patterns.json", {}).get("rules", {})
    mistakes = load_json(ROOT / "data/mistakes_notebook.json", {"lessons": []}).get("lessons", [])[-15:]
    recent_titles = [r.get("title", "") for r in history.get("reels", []) if r.get("brand_id") == brand["id"]][-30:]

    blueprints = _pick_unused_blueprints(brand["id"], history, count=3)
    queued = brand.get("custom_topic_queue") or []
    forced_topic = custom_topic.strip() or (queued[0] if queued else "")

    prompt = f"""You are chairing the AIRA Studio OS Executive Story Council for brand '{brand['name']}' ({brand['niche']}).
MEMBERS PRESENT:
- Kael (Story Director): Pitches 3 airtight, 100% REAL-WORLD grounded concepts.
- Soren (Data & Growth Analyst): Judges Scroll-Stop Hook & User Interaction (will real viewers comment, argue, share?).
- Lyra (Visual & Audio Director): Judges Visualizability & Pacing (can 1 consistent character carry this cleanly?).
- AIRA (Chief of Staff — Supreme Approver): Reviews all 3 votes + Mistakes Notebook and selects the #1 WINNER.

BANNED AI SLOP TROPES (INSTANT VETO — NEVER USE):
{json.dumps(patterns.get('banned_tropes', []), ensure_ascii=False)}

INTERACTION TRIGGERS TO USE:
{json.dumps(patterns.get('interaction_triggers', []), ensure_ascii=False)}

CURATED AIRTIGHT BLUEPRINTS (Kael MUST adapt 2 of these OR build equally logical real-world concepts):
{json.dumps(blueprints, ensure_ascii=False)}

SOREN'S LIVE INTEL (YouTube Trending + Reddit High-Comment + Google News):
YouTube Niche/Trending: {json.dumps((intel.get('youtube_niche_shorts') or [])[:5] + (intel.get('youtube_trending_in') or [])[:4], ensure_ascii=False)}
Reddit Debates: {json.dumps((intel.get('reddit_high_interaction') or [])[:5], ensure_ascii=False)}
Trending Tags Pool: {json.dumps((intel.get('trending_tags') or [])[:12], ensure_ascii=False)}

MISTAKES NOTEBOOK (DO NOT REPEAT THESE):
{json.dumps([m.get('lesson') for m in mistakes], ensure_ascii=False)}

DO NOT REPEAT PAST TITLES:
{json.dumps(recent_titles, ensure_ascii=False)}

FOUNDER PRIORITY TOPIC (if non-empty, ALL 3 pitches must be 3 sharp real-world angles on this topic): "{forced_topic}"

Return ONLY valid JSON:
{{
  "pitches": [
    {{
      "id": "p1",
      "blueprint_id": "sus_01 or original",
      "headline": "Short title",
      "hook": "0-3s scroll-stopping opening",
      "physical_clue": "Concrete real-world physical clue planted in beats 3-5",
      "logical_twist": "100% realistic human twist that pays off the clue cleanly (ZERO clones/ghosts/sci-fi!)",
      "interaction_question": "50/50 moral split or rewatch debate question",
      "scores": {{"kael_story": 9, "soren_interaction": 9, "lyra_visual": 8}},
      "total_30": 26
    }}
  ],
  "winner_id": "p1",
  "aira_verdict": "1-sentence executive reason why AIRA approved this winner for maximum retention & comments",
  "selected_tags": ["6-8 high-reach relevant tags blending niche + trending tags"]
}}"""

    res = call_gemini_json(prompt, model, fallbacks, temperature=0.85)
    pitches = res.get("pitches") or []
    win_id = res.get("winner_id")
    winner = next((p for p in pitches if p.get("id") == win_id), pitches[0] if pitches else None)
    if not winner:
        raise RuntimeError("Boardroom council returned no valid pitches.")
    return {
        "winner": winner,
        "pitches_count": len(pitches),
        "aira_verdict": res.get("aira_verdict", "Approved by AIRA Supreme Council."),
        "selected_tags": res.get("selected_tags") or ["shorts", "story", "twist", "viral"],
    }


def _write_screenplay(brand: dict, config: dict, insights: dict, council: dict, feedback: str = "") -> dict:
    model = config["global"].get("gemini_model", "gemini-3.8-flash")
    fallbacks = config["global"].get("gemini_fallback_models", ["gemini-3.5-flash-lite"])
    psych = (ROOT / "psychology.md").read_text(encoding="utf-8") if (ROOT / "psychology.md").exists() else ""
    mistakes = load_json(ROOT / "data/mistakes_notebook.json", {"lessons": []}).get("lessons", [])[-12:]
    b_ins = insights.get("brand_insights", {}).get(brand["id"], {})
    recovery = bool(b_ins.get("recovery_mode", False))
    narrator_mode = brand.get("narrator_mode", "single" if brand.get("template") != "mohalla_paradox" else "duo")
    winner = council["winner"]

    speaker_rule = (
        "STRICT SINGLE-NARRATOR LOCK: Use ONLY 'speaker_a' (Male First-Person Narrator) for ALL beats! NEVER introduce a random speaker_b female voice."
        if narrator_mode == "single"
        else "DUO DIALOGUE LOCK: Alternate naturally between speaker_a and speaker_b strictly matching the two characters in Character Bible."
    )

    lang_rule = {
        "hinglish": (
            "DUAL-SCRIPT RULE: For EVERY beat output: "
            "(1) 'caption_line' in crisp Roman Hinglish (6-13 words), AND "
            "(2) 'tts_line' in PURE HINDI DEVANAGARI SCRIPT (transliterate English words cleanly into Devanagari so Hindi voice pronounces every word naturally with zero distortion). "
            "Male speaker_a ALWAYS uses masculine Hindi verbs (main baitha tha, maine dekha, karunga)."
        ),
        "hindi": "Write both 'caption_line' and 'tts_line' in natural spoken Hindi Devanagari script.",
        "english": "Write both 'caption_line' and 'tts_line' in crisp global English.",
    }.get(brand.get("language", "hinglish"), "Write crisp Hinglish captions with Devanagari tts_line.")

    beat_count = "7 to 8" if recovery else "9 to 11"
    duration_hint = "24-28 seconds (RECOVERY PUNCHY)" if recovery else "33-42 seconds (TIGHT 4-ACT TWIST)"

    prompt = f"""You are Kael (Story Director) writing the locked screenplay approved by AIRA for '{brand['name']}'.
APPROVED COUNCIL BLUEPRINT (FOLLOW THIS EXACT CLUE & TWIST — DO NOT DRIFT):
{json.dumps(winner, ensure_ascii=False)}

CHARACTER BIBLE (STRICT VISUAL LOCK — DO NOT CHANGE FACE/GLASSES/OUTFIT):
{brand['character_bible']}

{speaker_rule}
{lang_rule}
TARGET: {duration_hint} with {beat_count} beats (2.8-3.5s each).
PROMO CALLOUT (optional subtle mention if non-empty): {brand.get('promo_callout', '')}
MISTAKES TO AVOID: {json.dumps([m.get('lesson') for m in mistakes], ensure_ascii=False)}
{f"AIRA MANDATORY REWRITE FIX (MUST RESOLVE THIS): {feedback}" if feedback else ""}

PSYCHOLOGY RULES:
{psych[:1400]}

Return ONLY valid JSON:
{{
  "title": "Punchy title (max 58 chars)",
  "summary": "1-sentence plot summary including the real-world twist",
  "logical_clue": "{winner.get('physical_clue', '')}",
  "mind_blowing_twist": "{winner.get('logical_twist', '')}",
  "debate_question": "{winner.get('interaction_question', '')}",
  "visual_lock_prefix": "Short 18-word exact protagonist appearance lock to prepend to EVERY beat image_prompt (e.g. 'Aarav, 18yo Indian boy, short curly black hair, NO glasses, olive-green hoodie, 2D flat Indian comic art')",
  "pill_tag": "2-3 word top badge",
  "hook_line1": "MAX 4 WORDS ALL CAPS (white)",
  "hook_line2": "MAX 5 WORDS ALL CAPS (yellow punchline)",
  "ui_card": {{
    "type": "bank_sms | incoming_call | cctv | none",
    "header": "Short header",
    "value": "Short concrete value"
  }},
  "bgm_mood": "suspense | comic_tense | dark_pulse",
  "caption": "Engaging social caption ending with the debate question + 6 relevant hashtags",
  "tags": {json.dumps(council.get('selected_tags', ['shorts', 'story', 'twist']))},
  "beats": [
    {{
      "speaker": "speaker_a",
      "caption_line": "6-13 words crisp caption",
      "tts_line": "Exact same line in pure Devanagari (for hinglish/hindi) or English with expressive punctuation",
      "image_prompt": "Specific real-world scene action, camera angle, and emotion matching visual_lock_prefix; NO text, NO lasers, NO glowing eyes, NO random new characters",
      "motion": "zoom_in | zoom_out | pan_right | zoom_in_fast",
      "sfx": "none | sms_ding | phone_buzz | boom | clock_tick | whoosh"
    }}
  ]
}}"""
    plan = call_gemini_json(prompt, model, fallbacks, temperature=0.8)
    plan["blueprint_id"] = winner.get("blueprint_id", "original")
    plan["topic"] = winner.get("headline", "Real-World Twist")
    plan["recovery_mode"] = recovery
    plan["narrator_mode"] = narrator_mode
    plan["council"] = {
        "aira_verdict": council["aira_verdict"],
        "winner_scores": winner.get("scores", {}),
    }

    # Enforce single-narrator speaker lock in code too (zero drift!)
    if narrator_mode == "single":
        for b in plan.get("beats", []):
            b["speaker"] = "speaker_a"
    return plan


def _aira_hard_script_gate(plan: dict, brand: dict, config: dict) -> dict:
    model = config["global"].get("gemini_model", "gemini-3.8-flash")
    fallbacks = config["global"].get("gemini_fallback_models", ["gemini-3.5-flash-lite"])
    beats = [{"i": i + 1, "speaker": b.get("speaker"), "line": b.get("caption_line")} for i, b in enumerate(plan.get("beats", []))]
    prompt = f"""You are AIRA, Chief of Staff & Supreme Quality Gate for '{brand['name']}'.
Audit this screenplay brutally honestly (viewer will swipe in 2s if weak!):
TITLE: {plan.get('title')}
CLUE: {plan.get('logical_clue')}
TWIST: {plan.get('mind_blowing_twist')}
DEBATE: {plan.get('debate_question')}
BEATS: {json.dumps(beats, ensure_ascii=False)}

Score 1-10 on EACH:
- hook_score: Does beat 1-2 stop the scroll immediately?
- logic_score: Does the twist 100% logically pay off the clue? (SCORE <= 4 if ANY clone/duplicate/ghost/dream/disconnected ending!)
- interaction_score: Will real humans comment, argue, or share?
- rewatch_score: Does the ending make viewers rewind to verify the clue?

Return ONLY valid JSON:
{{
  "hook_score": 9,
  "logic_score": 9,
  "interaction_score": 9,
  "rewatch_score": 8,
  "overall_score": 9,
  "approved": true,
  "reason": "1 sharp sentence explaining verdict",
  "rewrite_fix": "If overall_score < 8, exact fix Kael must make; else empty string"
}}"""
    res = call_gemini_json(prompt, model, fallbacks, temperature=0.25)
    overall = int(res.get("overall_score", 7))
    return {
        "hook_score": int(res.get("hook_score", overall)),
        "logic_score": int(res.get("logic_score", overall)),
        "interaction_score": int(res.get("interaction_score", overall)),
        "rewatch_score": int(res.get("rewatch_score", overall)),
        "overall_score": max(1, min(10, overall)),
        "approved": overall >= 8,
        "reason": str(res.get("reason", ""))[:200],
        "rewrite_fix": str(res.get("rewrite_fix", ""))[:260],
    }


def create_approved_script(brand: dict, config: dict, history: dict, insights: dict, custom_topic: str = "") -> dict:
    """Full Department 1 pipeline: Council Vote -> Screenplay -> AIRA Hard >= 8/10 Gate (max 3 rewrites)."""
    print(f"[STORY ROOM] Convening AIRA × Kael × Soren × Lyra Council for {brand['id']}...")
    council = run_boardroom_council(brand, config, history, insights, custom_topic)
    print(f"[COUNCIL WINNER] {council['winner'].get('headline')} | AIRA: {council['aira_verdict']}")

    feedback = ""
    best_plan = None
    best_audit = None

    for attempt in range(1, 4):
        plan = _write_screenplay(brand, config, insights, council, feedback=feedback)
        audit = _aira_hard_script_gate(plan, brand, config)
        print(f"[AIRA SCRIPT GATE] Attempt {attempt}/3 -> {audit['overall_score']}/10 (Hook {audit['hook_score']}, Logic {audit['logic_score']}, Interact {audit['interaction_score']}, Rewatch {audit['rewatch_score']}) | {audit['reason']}")
        if best_audit is None or audit["overall_score"] > best_audit["overall_score"]:
            best_plan, best_audit = plan, audit
        if audit["approved"]:
            break
        log_mistake("Kael", brand["id"], f"Script scored {audit['overall_score']}/10 on '{plan.get('title')}': {audit['reason']}")
        feedback = audit.get("rewrite_fix") or audit.get("reason")

    if not best_audit["approved"]:
        raise RuntimeError(
            f"AIRA Hard Gate ABORTED render after 3 attempts (max score {best_audit['overall_score']}/10): {best_audit['reason']}"
        )

    best_plan["aira_audit"] = best_audit
    # Persist approved script record
    ap_path = ROOT / "data/approved_scripts.json"
    ap = load_json(ap_path, {"scripts": []})
    ap.setdefault("scripts", []).append({
        "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat()[:16],
        "brand_id": brand["id"],
        "title": best_plan.get("title"),
        "overall_score": best_audit["overall_score"],
        "scores": {
            "hook": best_audit["hook_score"],
            "logic": best_audit["logic_score"],
            "interaction": best_audit["interaction_score"],
            "rewatch": best_audit["rewatch_score"],
        },
        "aira_verdict": council["aira_verdict"],
    })
    ap["scripts"] = ap["scripts"][-60:]
    save_json(ap_path, ap)
    return best_plan
