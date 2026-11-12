# SPDX-License-Identifier: Apache-2.0
"""Cached test inputs that are not in the repository (downloaded published PDFs).

They live under the cache root: ``SAILING_PDF_TEST_CACHE`` if set, else the git-ignored
``<repo>/.venv``. Pointing ``SAILING_PDF_TEST_CACHE`` to an empty directory simulates a
fresh checkout. ``SAILING_PDF_WEB_CORPUS``, if set, still names the ``web-real-corpus``
directory itself. ``cached`` skips the calling test only when an input is absent; a
present file is returned unchecked, so a wrong SHA-256 still fails the test.
"""
from __future__ import annotations

import os
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CORPUS = "web-real-corpus"  # published PDFs, fetched by benchmarks/web_corpus.py --download


def cache_root() -> Path:
    """``$SAILING_PDF_TEST_CACHE``, else ``<repo>/.venv``; read at every call."""
    override = os.environ.get("SAILING_PDF_TEST_CACHE")
    return Path(os.path.abspath(override)) if override else ROOT / ".venv"


def cache_path(*parts: str | os.PathLike[str]) -> Path:
    """Where the cached input ``parts`` (relative to the cache root) belongs; not checked."""
    relative = Path(*parts)
    corpus = os.environ.get("SAILING_PDF_WEB_CORPUS")
    if corpus and relative.parts[0] == CORPUS:
        return Path(os.path.abspath(corpus), *relative.parts[1:])
    return cache_root() / relative


def cached(*parts: str | os.PathLike[str]) -> Path:
    """The cached file or directory ``parts`` under the cache root; skips the test if absent.

    ``cached("web-real-corpus/tempo-paired.pdf")`` and
    ``cached("web-real-corpus", "tempo-paired.pdf")`` name the same input.
    """
    __tracebackhide__ = True  # report the skip at the caller's line
    path = cache_path(*parts)
    if not path.exists():
        hint = " (fetched by benchmarks/web_corpus.py --download)" if Path(*parts).parts[0] == CORPUS else ""
        pytest.skip(f"cached test input is absent: {path}{hint}")
    return path
