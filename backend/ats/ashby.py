from .base import JobSourceAdapter, AdapterError
import httpx

class AshbyAdapter(JobSourceAdapter):
    ats = "ashby"
    LIST = "https://api.ashbyhq.com/posting-api/job-board/{slug}?includeCompensation=true&limit=50"

    def list_jobs(self, entry, search_text=""):
        slug = entry["config"].get("slug")
        out = []
        offset = 0
        
        while True:
            url = self.LIST.format(slug=slug)
            if offset > 0:
                url += f"&offset={offset}"
            
            try:
                r = self._get(url)
            except (httpx.TimeoutException, httpx.ReadTimeout) as e:
                # Return what we've fetched so far on timeout
                if out:
                    print(f"[ashby] timeout on page {offset//50 + 1}, returning {len(out)} jobs")
                    return out
                raise AdapterError(f"Ashby timeout: {e}")
            
            if r.status_code == 404:
                raise AdapterError(f"Ashby board not found: {slug}")
            r.raise_for_status()
            
            data = r.json()
            jobs = data.get("jobs", [])
            
            if not jobs:
                break
            
            for j in jobs:
                title = j.get("title", "")
                if search_text and search_text.lower() not in title.lower():
                    continue
                out.append({
                    "id": j.get("id", ""),
                    "employer": entry["employer"],
                    "title": title,
                    "location": j.get("location", ""),
                    "url": j.get("jobUrl", "") or j.get("applyUrl", ""),
                    "posted_at": j.get("publishedAt", ""),
                    "description": j.get("descriptionPlain", ""),
                    "raw": {},
                })
            
            # Stop if fewer than limit returned (last page)
            if len(jobs) < 50:
                break
            
            offset += 50
        
        return out
