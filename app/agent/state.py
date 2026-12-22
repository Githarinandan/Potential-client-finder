"""Per-job working state shared by the tools (server-side; the model only sees compact summaries)."""
from dataclasses import dataclass, field


@dataclass
class AgentState:
    job_id: int
    brief: dict
    target: int
    candidates: dict = field(default_factory=dict)   # url -> {title, snippet, status}
    pages: dict = field(default_factory=dict)        # url -> page dict
    extracted: dict = field(default_factory=dict)    # url -> ExtractedBusiness dict
    validated: dict = field(default_factory=dict)    # url -> validation dict + lead_id
    lead_ids: list = field(default_factory=list)
    discovered: int = 0
    verified: int = 0
    qualified: int = 0
    trace: list = field(default_factory=list)
