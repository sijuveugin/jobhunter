"""ADK agent definitions (used when google-adk is installed). Exposes the same
capabilities interactively via `adk web` that the poller runs autonomously —
useful for debugging and for the chat-style management UX.
Run: pip install google-adk && adk web backend/agents"""
import sys, pathlib
# Ensure `backend/` is on sys.path so `app.*` imports work when this module is
# loaded by `adk web backend/agents` from the repo root.
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

# Import config first — it sets GOOGLE_GENAI_USE_VERTEXAI in os.environ when
# GENAI_USE_VERTEXAI=TRUE, which the ADK / google-genai SDK must see before init.
import app.config  # noqa: F401 (side-effect: env var setup)
try:
    from google.adk.agents import LlmAgent
    from google.adk.tools import FunctionTool
except ImportError:                       # keeps the repo importable without ADK
    LlmAgent = None

if LlmAgent:
    from ats.resolver import resolve as resolve_company_ats
    from agents.matching import match as match_resume_to_jd
    from agents.resume_tailor import tailor as tailor_resume
    from agents.apply_job import apply_job as apply_job

    root_agent = LlmAgent(
        name="jobhunter_root",
        model=app.config.settings.GEMINI_MODEL,
        description="JobHunter operations agent: onboard employers, match resumes, tailor and apply on behalf of you.",
        instruction=(
            "You manage a job-application pipeline. Use resolve_company_ats to "
            "onboard employers (NEVER output an ATS URL you have not verified), "
            "match_resume_to_jd to score fit, tailor_resume only with the user's "
            "approved changes. Never fabricate candidate experience."
            "Apply jobs on behalf of user"),
        tools=[FunctionTool(resolve_company_ats),
               FunctionTool(match_resume_to_jd),
               FunctionTool(tailor_resume),
               FunctionTool(apply_job)]
    )
