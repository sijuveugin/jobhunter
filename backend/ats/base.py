"""Adapter contract. Every ATS adapter normalizes to the same JobPosting shape —
this is what makes the discovery layer pluggable."""
from __future__ import annotations
import httpx
from abc import ABC, abstractmethod

HEADERS = {
    "Accept": "application/json, text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.5",
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
}
TIMEOUT = 30.0  # Increased from 15s to handle slow APIs (Lever, Ashby, etc.)

class AdapterError(Exception): ...
class StalePathError(AdapterError):
    """Endpoint shape no longer valid (e.g. Workday 422) → re-run resolver."""

class JobSourceAdapter(ABC):
    ats: str = ""

    @abstractmethod
    def list_jobs(self, entry: dict, search_text: str = "") -> list[dict]:
        """entry = WatchlistEntry dict. Returns normalized postings:
        {id, employer, title, location, url, posted_at, description, raw}"""

    def get_job(self, entry: dict, job: dict) -> dict:
        """Enrich a posting with full description; default = already complete."""
        return job

    def verify(self, entry: dict) -> bool:
        try:
            return isinstance(self.list_jobs(entry), list)
        except AdapterError:
            return False

    @staticmethod
    def _get(url: str, **kw) -> httpx.Response:
        r = httpx.get(url, headers=HEADERS, timeout=TIMEOUT, follow_redirects=True, **kw)
        return r

    @staticmethod
    def _post(url: str, json: dict) -> httpx.Response:
        return httpx.post(url, headers={**HEADERS, "Content-Type": "application/json"},
                          json=json, timeout=TIMEOUT)
