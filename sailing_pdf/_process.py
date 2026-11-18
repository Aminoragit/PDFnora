# SPDX-License-Identifier: Apache-2.0
"""Bounded pipes and process-tree lifetime, using only the standard library."""
from __future__ import annotations

import math
import os
import signal
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout


class _WindowsJob:
    """A job is inherited by descendants; closing it kills the whole tree."""

    def __init__(self, process, memory_mb: int | None):
        import ctypes as c
        from ctypes import wintypes as w

        class Basic(c.Structure):
            _fields_ = [("process_time", c.c_int64), ("job_time", c.c_int64),
                        ("flags", w.DWORD), ("min_ws", c.c_size_t),
                        ("max_ws", c.c_size_t), ("active", w.DWORD),
                        ("affinity", c.c_size_t), ("priority", w.DWORD),
                        ("scheduling", w.DWORD)]

        class IO(c.Structure):
            _fields_ = [(name, c.c_uint64) for name in
                        ("read_ops", "write_ops", "other_ops", "read", "write", "other")]

        class Extended(c.Structure):
            _fields_ = [("basic", Basic), ("io", IO), ("process_memory", c.c_size_t),
                        ("job_memory", c.c_size_t), ("peak_process", c.c_size_t),
                        ("peak_job", c.c_size_t)]

        kernel = c.WinDLL("kernel32", use_last_error=True)
        kernel.CreateJobObjectW.argtypes = [c.c_void_p, w.LPCWSTR]
        kernel.CreateJobObjectW.restype = w.HANDLE
        kernel.SetInformationJobObject.argtypes = [w.HANDLE, c.c_int, c.c_void_p, w.DWORD]
        kernel.SetInformationJobObject.restype = w.BOOL
        kernel.AssignProcessToJobObject.argtypes = [w.HANDLE, w.HANDLE]
        kernel.AssignProcessToJobObject.restype = w.BOOL
        kernel.CloseHandle.argtypes = [w.HANDLE]
        kernel.CloseHandle.restype = w.BOOL
        self.kernel, self.handle = kernel, kernel.CreateJobObjectW(None, None)
        if not self.handle:
            raise RuntimeError("process_limits_unavailable")
        info = Extended()
        info.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if memory_mb is not None:
            info.basic.flags |= 0x200  # JOB_OBJECT_LIMIT_JOB_MEMORY (aggregate)
            info.job_memory = memory_mb * 1024 * 1024
        if (not kernel.SetInformationJobObject(self.handle, 9, c.byref(info), c.sizeof(info))
                or not kernel.AssignProcessToJobObject(self.handle, int(process._handle))):
            self.close()
            raise RuntimeError("process_limits_unavailable")

    def close(self):
        if self.handle:
            handle = self.handle
            self.handle = None
            self.kernel.CloseHandle(handle)


def child_limits(memory_mb: int, timeout: float) -> None:
    """POSIX limits are set before reading or parsing the input PDF."""
    if os.name == "nt":  # Parent assigned the job before sending the input.
        return
    import resource
    import sys
    if sys.platform != "darwin":
        # macOS rejects an address-space limit (setrlimit fails with EINVAL), so the
        # memory budget is not enforced there; the time and CPU limits still are.
        size = memory_mb * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_AS, (size, size))
    seconds = max(1, math.ceil(timeout))
    resource.setrlimit(resource.RLIMIT_CPU, (seconds, seconds))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))


def run_bounded(command: list[str], data: bytes, *, timeout: float, max_bytes: int,
                env: dict | None = None, memory_mb: int | None = None) -> tuple[int, bytes]:
    """No shell, inherited console, unbounded output, or surviving child processes.

    Input is sent only after the Windows job has been attached. On POSIX the
    isolated Python launcher calls child_limits; all children share a kill group.
    """
    deadline = time.monotonic() + timeout
    own_group = os.name != "nt" and os.environ.get("_SAILING_PDF_GROUP") != str(os.getpgrp())
    process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                               stderr=subprocess.DEVNULL, env=env,
                               start_new_session=own_group,
                               creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
    job = None

    def stop():
        if job is not None:
            job.close()
        elif own_group:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass  # macOS answers EPERM when only zombies are left in the group.
        elif process.poll() is None:
            process.kill()

    def send():
        try:
            with process.stdin:
                process.stdin.write(data)
        except OSError:
            pass

    def receive():
        chunks, size = [], 0
        while chunk := process.stdout.read1(min(65536, max_bytes + 1)):
            size += len(chunk)
            if size > max_bytes:
                stop()
                raise ValueError("output_limit_exceeded")
            chunks.append(chunk)
        return b"".join(chunks)

    pool = None
    try:
        if os.name == "nt":
            job = _WindowsJob(process, memory_mb)
        # Drain stdout while writing stdin: either pipe can fill before the
        # child consumes its input, especially on short error/progress paths.
        pool = ThreadPoolExecutor(max_workers=2)
        writer = pool.submit(send)
        future = pool.submit(receive)
        try:
            output = future.result(timeout=max(0.001, deadline - time.monotonic()))
            writer.result(timeout=max(0.001, deadline - time.monotonic()))
        except FutureTimeout:
            raise TimeoutError("process_timeout") from None
        # EOF alone is insufficient: a process can close stdout and keep running.
        try:
            code = process.wait(timeout=max(0.001, deadline - time.monotonic()))
        except subprocess.TimeoutExpired:
            raise TimeoutError("process_timeout") from None
        return code, output
    finally:
        stop()
        if pool is not None:
            pool.shutdown(wait=True)
        process.wait()
        process.stdin.close()
        process.stdout.close()


# run_bounded as defined here. Reused OCR helpers (_ocr_service) apply only while
# run_bounded is this function: a replacement (a host's or a test's) gets every call.
DEFINED_RUN_BOUNDED = run_bounded
