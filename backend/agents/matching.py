"""Resume <-> JD matching. Deterministic baseline always works; if a Gemini
key is configured, the LLM refines scoring + writes the change suggestions."""
from __future__ import annotations
import json, re
from app.config import settings

STOP = set("""a an and are as at be by for from has have in into is it of on or
that the to with we you your our their this will work works working including
include includes experience years team strong skills ability knowledge""".split())

def _tokens(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-zA-Z+#.]{2,}", text.lower())
            if w not in STOP and len(w) > 1}

def baseline_match(resume_text: str, jd_text: str, core_skills: list[str]) -> dict:
    jd = _tokens(jd_text)
    res = _tokens(resume_text) | {s.lower() for s in core_skills}
    skill_like = {t for t in jd if t in res} | {s.lower() for s in core_skills if s.lower() in jd}
    jd_skills = {t for t in jd if len(t) > 2}
    overlap = jd_skills & res
    score = int(100 * len(overlap) / max(len(jd_skills), 1))
    score = min(99, int(score * 1.8))               # crude normalization
    missing = sorted(jd_skills - res)[:15]
    return {"score": score, "missing_skills": missing,
            "matched_skills": sorted(skill_like)[:20]}

LLM_PROMPT = """You are a resume-matching analyst. Compare the RESUME and the
JOB DESCRIPTION. Respond ONLY with JSON, no markdown fences:
{"score": <0-100 int, how well the resume matches>,
 "missing_skills": [<up to 10 concrete skills/requirements in the JD but absent from the resume>],
 "suggestions": [{"item": "<specific low-effort resume change>",
                  "rationale": "<why this raises the match>"}]}
Suggestions must be truthful re-framings of existing experience — never invent
experience the candidate does not have."""

def llm_match(resume_text: str, jd_text: str) -> dict | None:
    if not settings.GENAI_USE_VERTEXAI:
        return None
    try:
        from google import genai
        client = genai.Client()
        prompt = (f"{LLM_PROMPT}\n\nRESUME:\n{resume_text[:12000]}"
                  f"\n\nJOB DESCRIPTION:\n{jd_text[:12000]}")
        response = client.models.generate_content(
            model=settings.GEMINI_MODEL, contents=prompt)
        text = response.text
        return json.loads(re.sub(r"```(json)?", "", text).strip())
    except Exception as e:
        print(f"[matching] LLM unavailable, baseline only: {e}")
        return None

def match(resume_text: str, jd_text: str, core_skills: list[str]) -> dict:
    base = baseline_match(resume_text, jd_text, core_skills)
    llm = llm_match(resume_text, jd_text)
    if llm:
        base["score"] = int(llm.get("score", base["score"]))
        base["missing_skills"] = llm.get("missing_skills", base["missing_skills"])
        base["suggestions"] = llm.get("suggestions", [])
    else:
        base["suggestions"] = [
            {"item": f"Add or surface evidence of '{s}' if you genuinely have it",
             "rationale": "Appears in the JD but not in your resume text"}
            for s in base["missing_skills"][:5]]
    return base
