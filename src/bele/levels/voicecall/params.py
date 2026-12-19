"""Limits of the in-app voice call. Each one is an assumption for the prototype, said so here."""

SESSIONS_PER_HOUR = 6  # assumed: more calls than this in an hour from one farmer is a fault or abuse, and spends credits
SESSION_MINUTES = 15  # assumed: a room Bele has not been told is over is treated as over after this long
SAID_MAX_CHARS = 4000  # the farmer's own lines from one call, as sent back to fill a sale
LYZR_VOICE_BASE = "https://voice-livekit.studio.lyzr.ai"  # Lyzr's voice session service (Studio, Deploy tab)
TIMEOUT_S = 20.0
