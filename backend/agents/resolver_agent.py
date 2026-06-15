"""Optional LLM fallback for ATS resolution (the messy tail: custom careers
front-ends, non-obvious slugs). Uses Gemini + Google Programmable Search if
configured; ALWAYS verified by a real adapter probe before being trusted.
This file is intentionally small — the deterministic ladder in ats/resolver.py
handles the majority; see conversation design notes in README."""
from __future__ import annotations

def llm_resolve(company: str, domain: str = "", careers_url: str = "") -> dict | None:
    # Wire your preferred search tool here (Google CSE, SerpAPI, ADK google_search).
    # Flow: search "{company} careers" -> fetch top result -> hand HTML to
    # ats.resolver.sniff_careers_page() -> verified entry or None.
    from app.config import settings
    if not settings.GENAI_USE_VERTEXAI:
        return None
    # Left as an integration point: depends on which search API you enable.
    return None
