from .base import JobSourceAdapter, AdapterError

class SmartRecruitersAdapter(JobSourceAdapter):
    ats = "smartrecruiters"
    LIST = "https://api.smartrecruiters.com/v1/companies/{slug}/postings?limit=100"
    DETAIL = "https://api.smartrecruiters.com/v1/companies/{slug}/postings/{pid}"

    def list_jobs(self, entry, search_text=""):
        slug = entry["config"].get("slug")
        out = []
        offset = 0
        page_size = 100
        
        while True:
            url = self.LIST.format(slug=slug) + f"&offset={offset}"
            r = self._get(url)
            if r.status_code == 404:
                raise AdapterError(f"SmartRecruiters company not found: {slug}")
            r.raise_for_status()
            
            data = r.json()
            jobs = data.get("content", [])
            
            if not jobs:
                break
            
            for j in jobs:
                title = j.get("name", "")
                if search_text and search_text.lower() not in title.lower():
                    continue
                loc = j.get("location") or {}
                out.append({
                    "id": str(j.get("id", "")),
                    "employer": entry["employer"],
                    "title": title,
                    "location": ", ".join(filter(None, [loc.get("city"), loc.get("country")])),
                    "url": f"https://jobs.smartrecruiters.com/{slug}/{j.get('id')}",
                    "posted_at": j.get("releasedDate", ""),
                    "description": "",   # fetched lazily via get_job
                    "raw": {"slug": slug},
                })
            
            # Stop if fewer than page_size returned (last page)
            if len(jobs) < page_size:
                break
            
            offset += page_size
        
        return out

    def get_job(self, entry, job):
        slug = entry["config"].get("slug")
        r = self._get(self.DETAIL.format(slug=slug, pid=job["id"]))
        if r.status_code == 200:
            ad = (r.json().get("jobAd") or {}).get("sections") or {}
            job["description"] = " ".join(
                (ad.get(k) or {}).get("text", "") for k in
                ("jobDescription", "qualifications", "additionalInformation"))
        return job
