"""The agent registry: `{agent id: Agent class}`. Empty until the first agents are written (T0.6 onward);
each adds itself here. The `agents` step of the extraction job runs every agent in it."""
from .base import Agent, Finding, fingerprint  # noqa: F401

REGISTRY = {}
from .seals import SealsAgent  # noqa: E402

REGISTRY[SealsAgent.id] = SealsAgent
