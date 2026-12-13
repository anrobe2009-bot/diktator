"""Tabelle der Schlüsselmuster. Neue Anbieter nur hier als Zeile ergänzen.

Reihenfolge zählt: das erste passende Muster gewinnt, spezielle vor allgemeinen.
Felder: kennung, name, muster, host (einziger Zielhost), pfad (Gültigkeitsabfrage,
GET, kostenlos), kopf ("bearer", "x-api-key", "anthropic", "google", "token"),
ablage (Dateiname unter ~/.config/diktator), genutzt (Erkennungsmotor des Diktators).
"""

import re
from typing import NamedTuple


class Anbieter(NamedTuple):
    kennung: str
    name: str
    muster: str
    host: str
    pfad: str
    kopf: str
    ablage: str
    genutzt: bool = False


ANBIETER = (
    Anbieter("openrouter", "OpenRouter", r"sk-or-v1-[A-Za-z0-9]{32,}",
             "openrouter.ai", "/api/v1/key", "bearer", "openrouter.key", True),
    Anbieter("anthropic", "Anthropic", r"sk-ant-[A-Za-z0-9_-]{20,}",
             "api.anthropic.com", "/v1/models", "anthropic", "anthropic.key"),
    Anbieter("openai", "OpenAI", r"sk-(?:proj|svcacct|admin)-[A-Za-z0-9_-]{20,}",
             "api.openai.com", "/v1/models", "bearer", "schluessel", True),
    Anbieter("deepseek", "DeepSeek", r"sk-[0-9a-f]{32}",
             "api.deepseek.com", "/models", "bearer", "deepseek.key"),
    Anbieter("openai", "OpenAI", r"sk-[A-Za-z0-9]{20,}",
             "api.openai.com", "/v1/models", "bearer", "schluessel", True),
    Anbieter("gemini", "Google Gemini", r"AIza[0-9A-Za-z_-]{35}",
             "generativelanguage.googleapis.com", "/v1beta/models", "google",
             "gemini.key"),
    Anbieter("groq", "Groq", r"gsk_[A-Za-z0-9]{20,}",
             "api.groq.com", "/openai/v1/models", "bearer", "groq.key"),
    Anbieter("xai", "xAI", r"xai-[A-Za-z0-9]{20,}",
             "api.x.ai", "/v1/models", "bearer", "xai.key"),
    Anbieter("elevenlabs", "ElevenLabs", r"sk_[0-9a-f]{32,}",
             "api.elevenlabs.io", "/v1/models", "x-api-key", "elevenlabs.key"),
    Anbieter("perplexity", "Perplexity", r"pplx-[A-Za-z0-9]{32,}",
             "api.perplexity.ai", "/models", "bearer", "perplexity.key"),
    Anbieter("huggingface", "Hugging Face", r"hf_[A-Za-z0-9]{30,}",
             "huggingface.co", "/api/whoami-v2", "bearer", "huggingface.key"),
)

# Formate ohne Vorsilbe: Mistral (32 Zeichen), AssemblyAI (32 hex) und Deepgram
# (40 hex) sind nicht eindeutig. Sie werden nur bei den vom Diktator genutzten
# Anbietern vorsichtig durchprobiert.
UNKLAR = re.compile(r"[A-Za-z0-9]{32}|[0-9a-f]{40}")
UNKLAR_BENANNT = "Mistral, AssemblyAI oder Deepgram"

# Allgemeine Plausibilität: Länge und Zeichen.
PLAUSIBEL = re.compile(r"[A-Za-z0-9._~-]{16,300}")


def nach_kennung(kennung):
    return next(a for a in ANBIETER if a.kennung == kennung)


def erkennen(schluessel):
    """Liefert den Anbieter oder None, wenn das Format nicht eindeutig ist."""
    for anbieter in ANBIETER:
        if re.fullmatch(anbieter.muster, schluessel):
            return anbieter
    return None


def genutzte():
    gesehen = {}
    for anbieter in ANBIETER:
        if anbieter.genutzt:
            gesehen.setdefault(anbieter.kennung, anbieter)
    return tuple(gesehen.values())
