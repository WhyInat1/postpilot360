"""One exception root for the whole package.

Every error PostPilot raises on purpose derives from :class:`PostPilotError`, so callers
(the CLI, the MCP server, your own scripts) can catch PostPilot's own failures with one
``except`` without swallowing unrelated bugs. Module errors keep their old built-in base
as well (``ValueError``, ``PermissionError``...), so existing ``except`` clauses still work.
"""

from __future__ import annotations


class PostPilotError(Exception):
    """Base class for every error PostPilot raises on purpose. The message is safe to show."""


class RightsError(PostPilotError, PermissionError):
    """Rights are missing, unknown, revoked or not cleared for this use (ledger and memes)."""


class ToolFailure(PostPilotError):
    """User-facing MCP tool error; the MCP client shows the message as a tool error."""


__all__ = ["PostPilotError", "RightsError", "ToolFailure"]
