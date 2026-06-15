"""Workday CXS adapter. POST-only list endpoint; per-tenant {tenant, shard, site}
must be DISCOVERED (resolver), never guessed.
Error semantics learned the hard way:
  400 -> malformed body        422 -> stale tenant/site path -> StalePathError"""
from .base import JobSourceAdapter, AdapterError, StalePathError

class WorkdayAdapter(JobSourceAdapter):
    ats = "workday"

    @staticmethod
    def _base(cfg) -> str:
        return (f"https://{cfg['tenant']}.wd{cfg['shard']}.myworkdayjobs.com"
                f"/wday/cxs/{cfg['tenant']}/{cfg['site']}")

    def list_jobs(self, entry, search_text=""):
        cfg = entry["config"]
        url = self._base(cfg) + "/jobs"
        out, offset, total = [], 0, None
        while total is None or offset < min(total, 100):   # cap pages per poll
            r = self._post(url, {"appliedFacets": {}, "limit": 20,
                                 "offset": offset, "searchText": search_text})
            if r.status_code == 422:
                raise StalePathError(f"Workday path stale for {entry['employer']}")
            if r.status_code == 400:
                raise AdapterError("Workday rejected request body")
            r.raise_for_status()
            data = r.json()
            total = data.get("total", 0)
            for j in data.get("jobPostings", []):
                ext = j.get("externalPath", "")
                out.append({
                    "id": ext.rsplit("_", 1)[-1] or ext,
                    "employer": entry["employer"],
                    "title": j.get("title", ""),
                    "location": j.get("locationsText", ""),
                    "url": (f"https://{cfg['tenant']}.wd{cfg['shard']}.myworkdayjobs.com"
                            f"/{cfg['site']}{ext}"),
                    "posted_at": j.get("postedOn", ""),
                    "description": "",                    # lazy via get_job
                    "raw": {"externalPath": ext},
                })
            offset += 20
            if not data.get("jobPostings"):
                break
        return out

    def get_job(self, entry, job):
        cfg = entry["config"]
        ext = job.get("raw", {}).get("externalPath", "")
        if ext:
            r = self._get(self._base(cfg) + ext)
            if r.status_code == 200:
                info = r.json().get("jobPostingInfo") or {}
                job["description"] = info.get("jobDescription", "")
        return job
