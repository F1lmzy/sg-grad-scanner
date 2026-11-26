"""Task handler registry."""

from __future__ import annotations

from .apply import ApplyHandler
from .base import Handler, Prepared, TaskContext
from .search import SearchHandler

HANDLERS: dict[str, Handler] = {
    SearchHandler.kind: SearchHandler(),
    ApplyHandler.kind: ApplyHandler(),
}


def get_handler(kind: str) -> Handler:
    handler = HANDLERS.get(kind)
    if handler is None:
        raise KeyError(f"no agent handler for task kind: {kind}")
    return handler


__all__ = [
    "HANDLERS",
    "ApplyHandler",
    "Handler",
    "Prepared",
    "SearchHandler",
    "TaskContext",
    "get_handler",
]
