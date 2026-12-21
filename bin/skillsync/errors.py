"""The errors skill-sync raises; the entry point turns them into one line and exit 1."""

from __future__ import annotations

from agentkit.errors import CatalogError, RecordError, SyncError as SkillSyncError


__all__ = ['CatalogError', 'PackError', 'RecordError', 'SkillSyncError']


class PackError(SkillSyncError):
    """A skill pack could not be fetched, or its branch holds no skill."""
