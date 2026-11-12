"""The agent registry: `{agent id: Agent class}`. Empty until the first agents are written (T0.6 onward);
each adds itself here. The `agents` step of the extraction job runs every agent in it."""
from .base import Agent, Finding, fingerprint  # noqa: F401
from .drawings_vs_reports import DrawingsVsReports
from .report_citations import ReportCitations

REGISTRY = {}
REGISTRY["drawings_vs_reports"] = DrawingsVsReports
REGISTRY["report_citations"] = ReportCitations
