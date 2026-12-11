# SPDX-License-Identifier: Apache-2.0
"""Process-wide serialization of PDFium calls.

PDFium keeps global state and is not thread-safe, even across separate
documents. Concurrent calls from a thread pool can deadlock or crash the
interpreter, so every public entry point that reaches PDFium holds this lock.
Use separate processes for parallel throughput.
"""
from __future__ import annotations

import functools
import threading

PDFIUM_LOCK = threading.RLock()


def serialized(function):
    @functools.wraps(function)
    def wrapper(*args, **kwargs):
        with PDFIUM_LOCK:
            return function(*args, **kwargs)
    return wrapper
