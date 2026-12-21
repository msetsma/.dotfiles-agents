"""The errors the tools raise on purpose; an entry point turns one into a line and exit 1."""

from __future__ import annotations


__all__ = ['CatalogError', 'RecordError', 'SyncError', 'TargetError']


class SyncError(Exception):
    """Base of every error a tool raises on purpose."""


class CatalogError(SyncError):
    """The catalog or ``catalog/local.toml`` says something that cannot be used."""


class RecordError(SyncError):
    """The ownership record cannot be read."""


class TargetError(SyncError):
    """A client's file cannot be read, or is not what a client would write there."""
