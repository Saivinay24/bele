"""Limits of the in-app voice call. Each one is an assumption for the prototype, said so here."""

SESSIONS_PER_HOUR = 6  # assumed: more calls than this in an hour from one farmer is a fault or abuse, and spends credits
SESSION_MINUTES = 15  # assumed: a room Bele has not been told is over is treated as over after this long
SAID_MAX_CHARS = 4000  # the farmer's own lines from one call, as sent back to fill a sale
LYZR_VOICE_BASE = "https://voice-livekit.studio.lyzr.ai"  # Lyzr's voice session service (Studio, Deploy tab)
TIMEOUT_S = 20.0
# The Studio agent's engine, sent back with the farmer's language on each call. Measured 19 Dec: sessions/start takes
# an agentConfig override only as a whole engine ("kind" is required), and with no language it falls back to the
# Studio one (kn), which made the call write his Telugu in Kannada letters. Keep this in step with Studio.
VOICE_ENGINE = {"kind": "realtime", "llm": "openai/gpt-realtime-2.1", "voice": "sage"}
VOICE_LANGS = ("kn", "te", "hi", "en")
