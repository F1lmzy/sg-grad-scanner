"""Agentic control plane for jobscan.

The deterministic scanner and application queue remain the source of truth.
This package adds a durable task ledger, bounded opencode workers, an MCP tool
surface, and prompts that let an agent do research and portal inspection
without giving it direct write access to the queues.
"""

from __future__ import annotations

__all__ = ["config", "ledger", "opencode", "supervisor", "worker"]
