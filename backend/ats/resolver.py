"""Company name -> verified ATS endpoint. One-time onboarding activity;
result is cached in the watchlist and reused for every poll.

Ladder: slug probes (tier 1) -> Workday root-redirect scan -> careers-page
link sniff -> (optional) LLM resolver agent -> UNRESOLVED.
Every hypothesis is confirmed by a real adapter.verify() call before persisting."""
from __future__ import annotations
import re
import time
import httpx
from .base import HEADERS, TIMEOUT
from .registry import adapter_for

# Overall wall-clock budget for a single resolve() call. Keeps onboarding well
# under Cloud Run's 300s request timeout even when many probes time out.
RESOLVE_BUDGET_SECONDS = 45.0
# Per-probe HTTP timeout for the Workday root scan (shorter than base TIMEOUT to
# keep the fan-out bounded).
WORKDAY_PROBE_TIMEOUT = 8.0

WORKDAY_SHARDS = [1, 3, 5, 12, 2, 10, 103, 501]

ATS_URL_SIGNATURES = [
    ("greenhouse",      re.compile(r"(?:job-)?boards\.greenhouse\.io/(?:embed/job_board\?for=)?([A-Za-z0-9_-]+)")),
    ("lever",           re.compile(r"(?:jobs|api)\.lever\.co/(?:v\d+/postings/)?([A-Za-z0-9_-]+)")),
    ("ashby",           re.compile(r"jobs\.ashbyhq\.com/([A-Za-z0-9_-]+)")),
    ("workday",         re.compile(r"https?://([a-z0-9]+)\.wd(\d+)\.myworkdayjobs\.com/(?:[a-z]{2}-[A-Z]{2}/)?([A-Za-z0-9_]+)")),
    ("eightfold",       re.compile(r"https?://([a-z0-9.-]*eightfold\.ai|explore\.jobs\.[a-z0-9.-]+)")),
]

def _compute_api_base_url(ats: str, config: dict) -> str:
    """Compute the actual API base URL from ATS type and config."""
    if ats == "greenhouse":
        return f"https://boards-api.greenhouse.io/v1/boards/{config.get('slug', 'unknown')}"
    elif ats == "lever":
        return f"https://api.lever.co/v0/postings/{config.get('slug', 'unknown')}"
    elif ats == "ashby":
        return f"https://jobs.ashbyhq.com/{config.get('slug', 'unknown')}"
    elif ats == "workday":
        tenant = config.get("tenant", "unknown")
        shard = config.get("shard", "1")
        site = config.get("site", "unknown")
        return f"https://{tenant}.wd{shard}.myworkdayjobs.com/{site}"
    elif ats == "eightfold":
        return f"https://{config.get('careers_domain', 'eightfold.ai')}"
    return ats

def slug_candidates(company: str, domain: str = "") -> list[str]:
    """Generate slug variations from company name and domain."""
    # Clean company name
    base = re.sub(r"[^a-z0-9 ]", "", company.lower()).strip()
    
    # Generate variations
    cands = [
        base.replace(" ", ""),           # no separator: acmecorp
        base.replace(" ", "-"),          # hyphen: acme-corp
        base.replace(" ", "_"),          # underscore: acme_corp
        base.split()[0] if " " in base else "",  # first word: acme
    ]
    
    # Add domain-based slug if provided
    if domain:
        domain_slug = re.sub(r"[^a-z0-9]", "", domain.lower().split(".")[0])
        cands.insert(0, domain_slug)
    
    # Deduplicate and filter empty
    seen, out = set(), []
    for c in cands:
        if c and c not in seen and len(c) > 1:  # avoid single-char slugs
            seen.add(c)
            out.append(c)
    
    return out

def _entry(company, ats, config, careers_url="") -> dict:
    return {"employer": company, "ats": ats, "config": config,
            "careers_url": careers_url, "api_base_url": _compute_api_base_url(ats, config)}

def probe_tier1(company: str, domain: str = "", deadline: float | None = None) -> dict | None:
    """Try all Tier 1 ATSs for each slug and collect matches.
    Returns match based on priority: Ashby > Lever > Greenhouse (more specific first).
    Stops early if the resolve deadline (monotonic seconds) is exceeded.
    """
    # Try in priority order (most specific/reliable first)
    tier1_priority = ("ashby", "lever", "greenhouse", "workday")
    matches = {ats: None for ats in tier1_priority}
    
    for slug in slug_candidates(company, domain):
        if deadline is not None and time.monotonic() > deadline:
            print("[resolver] ⏱️  Tier1 budget exhausted, stopping early")
            break
        # Try all tier1 ATSs for this slug
        for ats in tier1_priority:
            if matches[ats]:  # Already found a match for this ATS
                continue
            entry = _entry(company, ats, {"slug": slug})
            try:
                if adapter_for(ats).verify(entry):
                    matches[ats] = entry
            except Exception:
                continue
    
    # Return first match in priority order
    for ats in tier1_priority:
        if matches[ats]:
            print(f"[resolver] ✓ Tier1 found: {ats}")
            return matches[ats]
    
    return None

def probe_workday(company: str, domain: str = "", deadline: float | None = None) -> dict | None:
    slugs = slug_candidates(company, domain)
    for slug in slugs:
        for shard in WORKDAY_SHARDS:
            if deadline is not None and time.monotonic() > deadline:
                print("[resolver] ⏱️  Workday budget exhausted, stopping early")
                return None
            # Try common locale paths
            for locale in ("en-US/", ""):
                root = f"https://{slug}.wd{shard}.myworkdayjobs.com/{locale}"
                try:
                    r = httpx.get(root, headers=HEADERS, timeout=WORKDAY_PROBE_TIMEOUT, follow_redirects=True)
                except (httpx.TimeoutException, httpx.HTTPError) as e:
                    continue
                # Accept 200, 301/302 redirects (will be followed), but skip 406 (try next locale)
                if r.status_code == 406:
                    continue
                if r.status_code != 200:
                    continue
                
                # Generate site name patterns from company name
                # Examples: "NVIDIA" -> ["NVIDIAExternalCareerSite", "NVIDIA", "NVIDIA_CAREERS", ...]
                site_patterns = []
                company_clean = company.replace(" ", "")
                company_upper = company.upper().replace(" ", "_")
                company_lower = company.lower().replace(" ", "-")
                
                # Common Workday site name patterns
                site_patterns.append(f"{company_clean}ExternalCareerSite")  # Most common
                site_patterns.append(company_clean)
                site_patterns.append(company_upper)
                site_patterns.append(f"{company_upper}_CAREERS")
                site_patterns.append(company_lower)
                site_patterns.append(f"{company_lower}-careers")
                
                for site in site_patterns:
                    entry = _entry(company, "workday", {"tenant": slug, "shard": shard, "site": site}, root)
                    try:
                        if adapter_for("workday").verify(entry):
                            print(f"[resolver] ✓ Workday found for {company}: {slug} shard {shard} site {site}")
                            return entry
                    except Exception:
                        # Silently try next site pattern
                        continue
    return None

def sniff_careers_page(company: str, careers_url: str) -> dict | None:
    """Fetch a careers URL the user supplied (or LLM found) and pattern-match links."""
    try:
        r = httpx.get(careers_url, headers=HEADERS, timeout=TIMEOUT, follow_redirects=True)
    except httpx.HTTPError:
        return None
    haystack = str(r.url) + " " + r.text[:200_000]
    for ats, rx in ATS_URL_SIGNATURES:
        m = rx.search(haystack)
        if not m:
            continue
        if ats == "workday":
            cfg = {"tenant": m.group(1), "shard": int(m.group(2)), "site": m.group(3)}
        elif ats == "eightfold":
            cfg = {"careers_domain": m.group(1),
                   "company_domain": company.lower().replace(" ", "") + ".com"}
        else:
            cfg = {"slug": m.group(1)}
        entry = _entry(company, ats, cfg, careers_url)
        try:
            if adapter_for(ats).verify(entry):
                return entry
        except Exception:
            continue
    return None

def resolve(company: str, domain: str = "", careers_url: str = "",
            budget_seconds: float = RESOLVE_BUDGET_SECONDS) -> dict | None:
    """Full resolution ladder. Tries all ATS options and returns best match.
    
    Resolution priority:
    1. Careers page sniff (if URL provided) - user gave us a direct hint, check it first
    2. Tier1 slug probes (Ashby > Lever > Greenhouse) - fast, most common
    3. Workday shard scan - slow but catches enterprise ATSs
    4. LLM fallback - when all else fails

    A hard wall-clock budget (budget_seconds) bounds the total time so a single
    onboarding request can never approach Cloud Run's 300s gateway timeout.
    """
    deadline = time.monotonic() + budget_seconds
    print(f"[resolver] Starting resolution for '{company}' domain='{domain}' careers_url='{careers_url}' (budget={budget_seconds}s)")
    
    # If careers_url provided, sniff it FIRST (user gave us a direct hint)
    if careers_url:
        print(f"[resolver] Sniffing user-provided careers page: {careers_url}")
        found = sniff_careers_page(company, careers_url)
        if found:
            print(f"[resolver] ✓ Found via careers page sniff: {found['ats']}")
            return found
        else:
            print(f"[resolver] Careers URL sniff failed, trying other methods...")
    
    # Try tier 1 slug probes (fast)
    if time.monotonic() < deadline:
        found = probe_tier1(company, domain, deadline)
        if found:
            print(f"[resolver] ✓ Found via tier1: {found['ats']}")
            return found
    
    # Try Workday shard scan (slower, but important for enterprise)
    if time.monotonic() < deadline:
        print(f"[resolver] Probing Workday shards for '{company}'...")
        found = probe_workday(company, domain, deadline)
        if found:
            print(f"[resolver] ✓ Found via Workday probe: {found['ats']}")
            return found
    
    # LLM fallback if available (only if budget remains)
    if time.monotonic() < deadline:
        try:
            print(f"[resolver] Attempting LLM resolver for '{company}'...")
            from agents.resolver_agent import llm_resolve
            found = llm_resolve(company, domain, careers_url)
            if found:
                print(f"[resolver] ✓ Found via LLM: {found['ats']}")
                return found
        except Exception as e:
            print(f"[resolver] LLM resolver failed: {e}")
    else:
        print("[resolver] ⏱️  Budget exhausted before LLM fallback")
    
    print(f"[resolver] ✗ Could not resolve ATS for '{company}'")
    return None
