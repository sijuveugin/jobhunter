"""Optional MCP shell over the SAME adapter/resolver code, so Claude (or any
MCP client) can drive onboarding and job search interactively.
Run: pip install mcp && python -m mcp_server.server
Read-only by design: credentials and the apply pipeline are NOT exposed here."""
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

try:
    from mcp.server.fastmcp import FastMCP
except ImportError:
    raise SystemExit("pip install mcp  # to run the MCP server shell")

from app import db
from ats.registry import adapter_for
from ats.resolver import resolve

mcp = FastMCP("jobhunter-ats")

@mcp.tool()
def detect_ats(company: str, careers_url: str = "") -> dict:
    """Resolve which ATS powers a company's hiring and its verified endpoint."""
    found = resolve(company, careers_url=careers_url)
    return found or {"error": f"could not resolve an ATS for {company}"}

@mcp.tool()
def search_ats_jobs(company: str, keywords: str = "") -> list[dict]:
    """Search live postings on a company's ATS board."""
    entries = [c for c in db.watchlist.all() if c["employer"].lower() == company.lower()]
    if not entries:
        return [{"error": f"{company} is not onboarded; call detect_ats first"}]
    e = entries[0]
    jobs = adapter_for(e["ats"]).list_jobs(e, search_text=keywords)
    return [{k: j[k] for k in ("id", "title", "location", "url", "posted_at")} for j in jobs[:25]]

@mcp.tool()
def get_ats_job_detail(company: str, job_id: str) -> dict:
    """Full job description for one posting."""
    entries = [c for c in db.watchlist.all() if c["employer"].lower() == company.lower()]
    if not entries:
        return {"error": "company not onboarded"}
    e = entries[0]
    adapter = adapter_for(e["ats"])
    for j in adapter.list_jobs(e):
        if j["id"] == job_id:
            return adapter.get_job(e, j)
    return {"error": "job not found"}

if __name__ == "__main__":
    mcp.run()
