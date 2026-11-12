"""The agent registry: `{agent id: Agent class}`. Each agent adds itself here (T0.6 onward). The `agents` step of the
extraction job runs every agent in it."""
from .base import Agent, Finding, fingerprint  # noqa: F401
from .drawings_vs_reports import DrawingsVsReports
from .references import ReferencesAgent
from .report_citations import ReportCitations

REGISTRY = {a.id: a for a in (ReferencesAgent, DrawingsVsReports, ReportCitations)}
