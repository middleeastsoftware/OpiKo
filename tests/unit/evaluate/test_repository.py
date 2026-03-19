"""Tests for PgEvalLogRepo."""

from __future__ import annotations

from unittest.mock import MagicMock

from opiko.evaluate.repository import PgEvalLogRepo
from opiko.ingest.repositories.pg_base import PgRepoBase


def test_repo_inherits_pg_repo_base():
    repo = PgEvalLogRepo(MagicMock())
    assert isinstance(repo, PgRepoBase)
