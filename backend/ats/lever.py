from .base import JobSourceAdapter, AdapterError
import httpx

class LeverAdapter(JobSourceAdapter):
    ats = "lever"
    LIST = "https://api.lever.co/v0/postings/{slug}?mode=json&limit=100"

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
                    print(f"[lever] timeout on page {offset//100 + 1}, returning {len(out)} jobs")
                    return out
                raise AdapterError(f"Lever timeout: {e}")
            
            if r.status_code == 404:
                raise AdapterError(f"Lever board not found: {slug}")
            r.raise_for_status()
            
            jobs = r.json()
            if not jobs:
                break
            
            for j in jobs:
                title = j.get("text", "")
                if search_text and search_text.lower() not in title.lower():
                    continue
                cat = j.get("categories") or {}
                out.append({
                    "id": j.get("id", ""),
                    "employer": entry["employer"],
                    "title": title,
                    "location": cat.get("location", ""),
                    "url": j.get("hostedUrl", ""),
                    "posted_at": str(j.get("createdAt", "")),
                    "description": j.get("descriptionPlain", "") or j.get("description", ""),
                    "raw": {},
                })
            
            # Stop if fewer than limit returned (last page)
            if len(jobs) < 100:
                break
            
            offset += 100
        
        return out
