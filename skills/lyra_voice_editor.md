# LYRA — EXPRESSIVE VOICE ACTING & PRO EDITOR SKILL (v12.0)

## VOICE ACTING ENGINE
1. **Primary (Gemini Native TTS with 3-Key Rotation):**
   - Rotate across ALL configured keys (`GEMINI_API_KEY`, `GEMINI_API_KEY_2`, `GEMINI_API_KEY_3`) before falling back.
   - Inject per-beat emotion acting direction (`hook_shock`, `sarcastic`, `angry`, `comic`, `warning`, `suspense`, `twist`, `explaining`, `cta`) so every line carries real human feeling and vocal contrast.
2. **Fallback (Devanagari Multi-Voice Edge-TTS):**
   - Always feed Devanagari `tts_line` (auto-guarded by `_fix_hinglish_pronunciation`) so Indian words never mispronounce.
   - Distinct speaker casting for dialogue (`speaker_a`: `hi-IN-MadhurNeural`, `speaker_b`: `hi-IN-SwaraNeural` or `en-IN-PrabhatNeural`).
   - True dynamic prosody contrast: Hook (`+13%`, `+3Hz`), Suspense (`-6%`, `-4Hz`), Warning/Angry (`+7%`, `-3Hz`), Comic/Sarcastic (`+10%`, `+4Hz`), Twist (`+11%`, `-3Hz`).

## PRO EDITOR VISUAL LAWS
- **Zero 2-BG Ping-Pong:** Match each beat's `visual_tags` against the Hugging Face Studio Vault to switch BGs & HD vertical B-roll per beat.
- **Zero Caption Cutoff:** Auto-fit font size (`50px -> 44px -> 38px`) so 100% of spoken words render cleanly without ever truncating line 4.
- **Power-Word Pop:** Highlight impact words (SCAM, FREEZE, POLICE, TOLL, FREE, CRORE, LAKH, RULE, TWIST, BAN, TRAP, numbers) in vivid crimson/gold.
- **Non-Overlapping Speaker Badge:** Dynamically anchor the speaker pill above the caption block height.
