from .base import JobSourceAdapter, AdapterError
import httpx

class GreenhouseAdapter(JobSourceAdapter):
    ats = "greenhouse"
    LIST = "https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true&page_size=100"

    def list_jobs(self, entry, search_text=""):
        slug = entry["config"].get("slug")
        out = []
        page = 1
        
        while True:
            url = self.LIST.format(slug=slug) + f"&page={page}"
            
            try:
                r = self._get(url)
            except (httpx.TimeoutException, httpx.ReadTimeout) as e:
                # Return what we've fetched so far on timeout
                if out:
                    print(f"[greenhouse] timeout on page {page}, returning {len(out)} jobs")
                    return out
                raise AdapterError(f"Greenhouse timeout: {e}")
            
            if r.status_code == 404:
                raise AdapterError(f"Greenhouse board not found: {slug}")
            r.raise_for_status()
            
            jobs = r.json().get("jobs", [])
            if not jobs:
                break
            
            for j in jobs:
                title = j.get("title", "")
                if search_text and search_text.lower() not in title.lower():
                    continue
                out.append({
                    "id": str(j["id"]),
                    "employer": entry["employer"],
                    "title": title,
                    "location": (j.get("location") or {}).get("name", ""),
                    "url": j.get("absolute_url", ""),
                    "posted_at": j.get("updated_at", ""),
                    "description": j.get("content", ""),
                    "raw": {},
                })
            
            # Stop if fewer than page_size returned (last page)
            if len(jobs) < 100:
                break
            
            page += 1
        
        return out
