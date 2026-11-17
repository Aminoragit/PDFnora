# SPDX-License-Identifier: Apache-2.0
"""Reused bundled-OCR helpers: language models load once, not once per recognition.

A one-shot call of the bundled helper (``_tesseract.py``) starts Python and loads
the models, about 0.15 s, before it reads a page. Here a helper serves framed
requests until it is idle, fails or its parent exits, under the bounds of
``_process.run_bounded``: the deadline kills it, the reply is bounded, there is
no console and no process survives. Each request configures the engine as a new
one would be, so results equal one-shot calls.
"""
from __future__ import annotations

import atexit
import json
import os
import signal
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import _process

_HELPER = str(Path(__file__).with_name('_tesseract.py'))
IDLE_SECONDS = 30.0  # not reused after this; the helper exits by itself after twice it
MAX_IDLE = 2
_lock = threading.Lock()
_idle: dict[tuple, list] = {}


def _forget():
    # A forked child must not share its parent's helpers; their pipes stay the parent's.
    global _lock
    _lock = threading.Lock()
    _idle.clear()


if hasattr(os, 'register_at_fork'):
    os.register_at_fork(after_in_child=_forget)


class _Helper:
    def __init__(self, prefix, env):
        self.own_group = (os.name != 'nt'
                          and os.environ.get('_SAILING_PDF_GROUP') != str(os.getpgrp()))
        self.process = subprocess.Popen(
            [*prefix, '--serve', '--idle', str(IDLE_SECONDS * 2)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            env=env, start_new_session=self.own_group,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
        self.job, self.thread, self.used = None, None, time.monotonic()
        if os.name == 'nt':
            try:
                self.job = _process._WindowsJob(self.process, None)
            except BaseException:
                self.close()
                raise

    def usable(self, now):
        return now - self.used < IDLE_SECONDS and self.process.poll() is None

    def request(self, argv, data, limit, timeout, max_bytes):
        """(code, output); 'unsent' if the helper ended before taking the request,
        None if it ended before replying."""
        header = json.dumps({'argv': argv, 'limit': limit, 'size': len(data)}).encode()
        outcome = {}

        def exchange():
            try:
                stdin = self.process.stdin
                stdin.write(struct.pack('<I', len(header)) + header)
                stdin.write(data)
                stdin.flush()
            except (OSError, ValueError):
                outcome['result'] = 'unsent'
                return
            try:
                stdout = self.process.stdout
                head = _read_exactly(stdout, 12)
                if head is None:
                    outcome['result'] = None
                    return
                code, size = struct.unpack('<iQ', head)
                if size > max_bytes:
                    outcome['error'] = ValueError('output_limit_exceeded')
                    return
                output = _read_exactly(stdout, size)
                outcome['result'] = None if output is None else (code, output)
            except (OSError, ValueError):
                outcome['result'] = None

        self.thread = threading.Thread(target=exchange, daemon=True)
        self.thread.start()
        self.thread.join(max(0.001, timeout))
        if self.thread.is_alive():
            raise TimeoutError('process_timeout')
        if 'error' in outcome:
            raise outcome['error']
        return outcome.get('result')  # None: the exchange ended without a reply

    def exit_code(self):
        try:
            code = self.process.wait(timeout=1)
        except subprocess.TimeoutExpired:
            code = None
        return code if code else 1

    def close(self):
        process = self.process
        if self.job is not None:
            job, self.job = self.job, None
            job.close()  # kills the helper and anything it started
        elif self.own_group:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass
        if process.poll() is None:
            process.kill()
        process.wait()
        if self.thread is not None:
            self.thread.join(5)  # its pipe ends with the process
        for stream in (process.stdin, process.stdout):
            try:
                stream.close()
            except (OSError, ValueError):
                pass


def _read_exactly(stream, size):
    chunks, remaining = [], size
    while remaining:
        chunk = stream.read1(min(remaining, 1 << 20))
        if not chunk:
            return None
        chunks.append(chunk)
        remaining -= len(chunk)
    return b''.join(chunks)


def _acquire(key, prefix, env):
    now, stale = time.monotonic(), []
    with _lock:
        helpers = _idle.get(key, [])
        while helpers:
            helper = helpers.pop()
            if helper.usable(now):
                break
            stale.append(helper)
        else:
            helper = None
    for old in stale:
        old.close()
    return (helper, True) if helper is not None else (_Helper(prefix, env), False)


def _release(key, helper):
    helper.used = time.monotonic()
    with _lock:
        if sum(map(len, _idle.values())) < MAX_IDLE:
            _idle.setdefault(key, []).append(helper)
            return
    helper.close()


@atexit.register
def close_all():
    """End the idle helpers (they also end when this process does)."""
    with _lock:
        helpers = [helper for group in _idle.values() for helper in group]
        _idle.clear()
    for helper in helpers:
        helper.close()


def _reusable(command):
    return (len(command) > 2 and command[0] == sys.executable and command[1] == _HELPER
            and command[2] == 'stdin' and '--version' not in command and '--serve' not in command
            and os.environ.get('SAILING_PDF_OCR_REUSE', '1') != '0')


def run(command, data, *, timeout, max_bytes, env=None, memory_mb=None):
    """``_process.run_bounded`` semantics; bundled-helper recognition reuses a helper.

    Other commands, and every command while ``_process.run_bounded`` has been
    replaced (a host's or a test's runner), go to ``_process.run_bounded``.
    """
    if (_process.run_bounded is not _process.DEFINED_RUN_BOUNDED or memory_mb is not None
            or not _reusable(command)):
        return _process.run_bounded(command, data, timeout=timeout, max_bytes=max_bytes,
                                    env=env, memory_mb=memory_mb)
    environment = dict(os.environ if env is None else env)
    try:
        limit = int(environment.pop('SAILING_PDF_OCR_PIXEL_LIMIT', '8000000'))
    except ValueError:  # the one-shot helper reports it
        return _process.run_bounded(command, data, timeout=timeout, max_bytes=max_bytes, env=env)
    deadline = time.monotonic() + timeout
    key = (tuple(command[:2]), tuple(sorted(environment.items())))
    retry = True
    while True:
        helper, reused = _acquire(key, command[:2], environment)
        try:
            result = helper.request(command[2:], data, limit, deadline - time.monotonic(), max_bytes)
        except BaseException:
            helper.close()
            raise
        if result == 'unsent' and reused and retry and time.monotonic() < deadline:
            helper.close()  # ended while idle; a new helper takes the request
            retry = False
            continue
        if result is None or result == 'unsent':
            code = helper.exit_code()
            helper.close()
            return code, b''
        code, output = result
        if code:
            helper.close()  # a helper ends after a request that did not succeed
        else:
            _release(key, helper)
        return code, output
