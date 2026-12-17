"""Entry point for `adk web src`: exposes the graph workflow as `root_agent`.

In the web UI type a ticket id (e.g. `T-0007`) or paste ticket text / ticket JSON.
Set TRIAGE_MOCK=1 to run without an API key.
"""
from .workflow import build_workflow

root_agent = build_workflow()
