"""6 Locked Vertical Story TV Anime Categories + 3 Flavors for Anime Studio v2.0."""

CATEGORIES = {
    "underdog_action": {
        "label": "Underdog Action",
        "emoji": "⚡",
        "tagline": "Weak-to-God Leveling · Brutal Comeback",
        "art_style": (
            "2D ink-lined flat cel-shaded dark manhwa anime key visual, sharp ink linework, "
            "electric cobalt-blue and obsidian shadows, dramatic rim lighting, high-contrast glow, "
            "centered composition, zero text, zero watermark"
        ),
        "accent_rgb": [55, 165, 255],
        "speaker_colors": {"A": [85, 195, 255, 255], "B": [255, 95, 110, 255]},
        "voices": {"A": "Fenrir", "B": "Charon"},
        "edge_voices": {"A": "hi-IN-MadhurNeural", "B": "hi-IN-SwaraNeural"},
        "fx_mode": "embers_blue",
        "bgm_mode": "action_drone",
        "tropes": (
            "Bottom-rank humiliated underdog unlocks a hidden glitching status/awakening system, "
            "brutal survival trials, hidden dungeon secrets, overwhelming aura comeback against arrogant elites."
        ),
    },
    "action_romance": {
        "label": "Action + Forbidden Romance",
        "emoji": "❤️‍🔥",
        "tagline": "Dark Protector · Rain & Loyalty",
        "art_style": (
            "2D ink-lined flat cel-shaded dark anime key visual, rain-drenched gothic neon city at midnight, "
            "dramatic chiaroscuro crimson and cold teal rim lighting, sharp ink linework, "
            "centered composition, zero text, zero watermark"
        ),
        "accent_rgb": [235, 45, 75],
        "speaker_colors": {"A": [255, 85, 105, 255], "B": [245, 200, 110, 255]},
        "voices": {"A": "Fenrir", "B": "Aoede"},
        "edge_voices": {"A": "hi-IN-MadhurNeural", "B": "hi-IN-SwaraNeural"},
        "fx_mode": "rain_embers",
        "bgm_mode": "romance_action",
        "tropes": (
            "Dangerous scarred protector and fiercely loyal rival-syndicate heroine, "
            "intense emotional tension amidst lethal ambushes, secret blood oaths, painful sacrifices, hidden family betrayal."
        ),
    },
    "revenge_regression": {
        "label": "Revenge Regression",
        "emoji": "⏳",
        "tagline": "10-Year Time Rewind · Savage Payback",
        "art_style": (
            "2D ink-lined flat cel-shaded manhwa anime key visual, molten gold and midnight indigo lighting, "
            "fractured golden hourglass motifs, sharp ink linework, cinematic chiaroscuro, "
            "centered composition, zero text, zero watermark"
        ),
        "accent_rgb": [245, 185, 45],
        "speaker_colors": {"A": [255, 195, 55, 255], "B": [210, 180, 255, 255]},
        "voices": {"A": "Fenrir", "B": "Charon"},
        "edge_voices": {"A": "hi-IN-MadhurNeural", "B": "hi-IN-SwaraNeural"},
        "fx_mode": "gold_embers",
        "bgm_mode": "regression_brass",
        "tropes": (
            "Betrayed and killed by closest ally, protagonist regresses 10 years earlier with future knowledge, "
            "turns every trap upside down, dismantles traitors with cold foresight and savage checkmates."
        ),
    },
    "mind_game": {
        "label": "Psycho Mind-Game Thriller",
        "emoji": "🧠",
        "tagline": "Deadly Rules · High-IQ Checkmate",
        "art_style": (
            "2D ink-lined flat cel-shaded dark psychological thriller anime key visual, eerie emerald-cyan spotlight "
            "and deep obsidian shadows, Dutch angles, razor-sharp ink linework, intense eye reflections, "
            "centered composition, zero text, zero watermark"
        ),
        "accent_rgb": [0, 220, 200],
        "speaker_colors": {"A": [70, 235, 220, 255], "B": [245, 190, 90, 255]},
        "voices": {"A": "Orus", "B": "Kore"},
        "edge_voices": {"A": "hi-IN-MadhurNeural", "B": "hi-IN-SwaraNeural"},
        "fx_mode": "dust_thriller",
        "bgm_mode": "thriller_tick",
        "tropes": (
            "Zero-fight high-IQ survival game governed by strict deadly rules, biometric traps, "
            "masked game masters, hidden loopholes, psychological bluffs, shocking reversals."
        ),
    },
    "mythic_cyberpunk": {
        "label": "Mythic Cyberpunk",
        "emoji": "🔥",
        "tagline": "Ancient Astras × Neon Future",
        "art_style": (
            "2D ink-lined flat cel-shaded cyberpunk mythology anime key visual, rain-slicked futuristic Indian megacity, "
            "blazing saffron-gold sacred energy against neon violet and obsidian skyscrapers, sharp ink linework, "
            "centered composition, zero text, zero watermark"
        ),
        "accent_rgb": [255, 145, 35],
        "speaker_colors": {"A": [255, 175, 55, 255], "B": [160, 210, 255, 255]},
        "voices": {"A": "Fenrir", "B": "Kore"},
        "edge_voices": {"A": "hi-IN-MadhurNeural", "B": "hi-IN-SwaraNeural"},
        "fx_mode": "rain_embers",
        "bgm_mode": "action_drone",
        "tropes": (
            "Ancient dormant elemental astras awaken inside ordinary youth in a dystopian 2099 megacity, "
            "rogue corporate titans vs. forgotten mythic guardians, colossal cinematic awakenings."
        ),
    },
    "emotional_romance": {
        "label": "Emotional Anime Romance",
        "emoji": "💔",
        "tagline": "Bittersweet Love · Heart-Melting Twists",
        "art_style": (
            "2D hand-drawn ink-lined anime manhwa key visual, flat twilight cel-shading, glowing golden station lanterns, "
            "sunset rose-gold and starry lavender sky, drifting sakura petals, luminous emotional eyes, "
            "crisp anime linework, centered composition, zero text, zero watermark"
        ),
        "accent_rgb": [245, 175, 200],
        "speaker_colors": {"A": [165, 210, 255, 255], "B": [255, 185, 210, 255]},
        "voices": {"A": "Puck", "B": "Leda"},
        "edge_voices": {"A": "hi-IN-MadhurNeural", "B": "hi-IN-SwaraNeural"},
        "fx_mode": "sakura_petals",
        "bgm_mode": "piano_romance",
        "tropes": (
            "Deeply tender enemies-to-lovers or supernatural bittersweet romance, secret sacrifices, "
            "fading memories, haunting emotional mystery twists that drive massive saves and shares."
        ),
    },
}

FLAVORS = {
    "savage_fast": "Hyper-fast punchy pacing, savage mic-drop comebacks, bold cliffhangers, zero hesitation.",
    "dark_gritty": "Mature moody atmosphere, moral dilemmas, heavy consequences, ruthless antagonists.",
    "emotional_deep": "Heart-wrenching character bonds, poignant silences, bittersweet reveals, goosebump moments.",
}

COPYRIGHT_GUARD_RULE = (
    "STRICT COPYRIGHT SAFETY: Create 100% ORIGINAL characters, original world names, original organizations, "
    "and original power/artifact names. NEVER use any real anime, manga, manhwa, movie, or comic names "
    "(no Naruto, Solo Leveling, Death Note, Jujutsu Kaisen, Demon Slayer, Attack on Titan, etc.)."
)
