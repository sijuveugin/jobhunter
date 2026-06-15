from .greenhouse import GreenhouseAdapter
from .lever import LeverAdapter
from .ashby import AshbyAdapter
from .smartrecruiters import SmartRecruitersAdapter
from .workday import WorkdayAdapter
from .eightfold import EightfoldAdapter

REGISTRY = {a.ats: a() for a in (
    GreenhouseAdapter, LeverAdapter, AshbyAdapter,
    SmartRecruitersAdapter, WorkdayAdapter, EightfoldAdapter)}

def adapter_for(ats: str):
    if ats not in REGISTRY:
        raise KeyError(f"No adapter for ATS '{ats}'")
    return REGISTRY[ats]
