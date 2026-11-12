"""The agent registry: `{agent id: Agent class}`. Each agent adds itself here (T0.6 onward). The `agents` step of the extraction job runs every agent in it."""
from .base import Agent, Finding, fingerprint  # noqa: F401

from .references import ReferencesAgent  # noqa: E402

REGISTRY = {ReferencesAgent.id: ReferencesAgent}
