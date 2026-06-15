from .base import JobSourceAdapter, AdapterError
import httpx

class EightfoldAdapter(JobSourceAdapter):
    """Eightfold-powered career sites (e.g. explore.jobs.netflix.net).
    config = {careers_domain, company_domain}"""
    ats = "eightfold"

    def list_jobs(self, entry, search_text=""):
        cfg = entry["config"]
        out = []
        start = 0
        page_size = 50
        
        while True:
            url = (f"https://{cfg['careers_domain']}/api/apply/v2/jobs"
                   f"?domain={cfg['company_domain']}&start={start}&num={page_size}")
            if search_text:
                url += f"&query={search_text}"
            
            try:
                r = self._get(url)
            except (httpx.TimeoutException, httpx.ReadTimeout) as e:
                # Return what we've fetched so far on timeout
                if out:
                    print(f"[eightfold] timeout on page {start//page_size + 1}, returning {len(out)} jobs")
                    return out
                raise AdapterError(f"Eightfold timeout: {e}")
            
            if r.status_code != 200:
                raise AdapterError(f"Eightfold endpoint returned {r.status_code}")
            
            jobs = r.json().get("positions", [])
            if not jobs:
                break
            
            for j in jobs:
                out.append({
                    "id": str(j.get("id", "")),
                    "employer": entry["employer"],
                    "title": j.get("name", ""),
                    "location": j.get("location", ""),
                    "url": j.get("canonicalPositionUrl", ""),
                    "posted_at": str(j.get("t_create", "")),
                    "description": j.get("job_description", ""),
                    "raw": {},
                })
            
            # Stop if fewer than page_size returned (last page)
            if len(jobs) < page_size:
                break
            
            start += page_size
        
        return out
