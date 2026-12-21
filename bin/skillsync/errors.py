"""The errors skill-sync raises; the entry point turns them into one line and exit 1."""

from __future__ import annotations


__all__ = ['CatalogError', 'PackError', 'RecordError', 'SkillSyncError']


class SkillSyncError(Exception):
    """Base of every error skill-sync raises on purpose."""


class CatalogError(SkillSyncError):
    """The catalog or ``catalog/local.toml`` says something that cannot be used."""


class PackError(SkillSyncError):
    """A skill pack could not be fetched, or its branch holds no skill."""


class RecordError(SkillSyncError):
    """The ownership record cannot be read."""
