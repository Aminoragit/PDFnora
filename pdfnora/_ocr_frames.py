# SPDX-License-Identifier: Apache-2.0
"""Retain geometry while releasing encoded OCR image buffers."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class FrameGeometry:
    size: tuple[int, int]

    @property
    def width(self):
        return self.size[0]

    @property
    def height(self):
        return self.size[1]


def release_frames(frames):
    """Snapshot ordered dimensions and consume each owned image exactly once."""
    geometry = tuple(FrameGeometry(frame.size) for frame in frames)
    while frames:
        frames.pop().close()
    return geometry
