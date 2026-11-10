# SPDX-License-Identifier: Apache-2.0
"""Independent content-stream image placements for one unchanged DINOv2 page."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from pypdf import PdfReader, Transformation
from pypdf.generic import ContentStream

ROOT = Path(__file__).resolve().parents[1]
DIGEST = "3add205547f3ece5fb1ac7a91720aa9fabf02d9cde29a096643ff022449f3e91"


def reference(path):
    assert hashlib.sha256(path.read_bytes()).hexdigest() == DIGEST
    reader = PdfReader(path)
    page = reader.pages[3]
    assert page.rotation == 0
    left, bottom, right, top = map(float, page.cropbox)
    images = []
    work = [20000]

    def visit(stream, resources, transform, names=()):
        assert len(names) < 15
        stack = []
        resources = resources.get_object()
        for operands, operator in ContentStream(stream, reader).operations:
            work[0] -= 1
            assert work[0] >= 0
            if operator == b"q":
                stack.append(transform)
            elif operator == b"Q":
                transform = stack.pop()
            elif operator == b"cm":
                transform = Transformation(tuple(map(float, operands))).transform(transform)
            elif operator == b"Do":
                name = str(operands[0])
                obj = resources["/XObject"][name].get_object()
                if obj["/Subtype"] == "/Form":
                    nested = Transformation(
                        tuple(map(float, obj.get("/Matrix", (1, 0, 0, 1, 0, 0))))
                    )
                    visit(
                        obj,
                        obj.get("/Resources", resources),
                        nested.transform(transform),
                        (*names, name),
                    )
                elif obj["/Subtype"] == "/Image":
                    corners = [transform.apply_on(p) for p in ((0, 0), (1, 0), (0, 1), (1, 1))]
                    xs, ys = zip(*corners)
                    images.append(
                        dict(
                            path=[*names, name],
                            box=[min(xs) - left, top - max(ys), max(xs) - left, top - min(ys)],
                            pixels=[obj["/Width"], obj["/Height"]],
                            source_rgb_sha256=hashlib.sha256(obj.get_data()).hexdigest(),
                            color_space=str(obj["/ColorSpace"]),
                            bits=obj["/BitsPerComponent"],
                            has_mask=bool(obj.get("/SMask") or obj.get("/Mask")),
                        )
                    )
        assert not stack

    visit(page.get_contents(), page["/Resources"], Transformation())
    return dict(
        source="dinov2-v2",
        input_sha256=DIGEST,
        page=4,
        page_size=[right - left, top - bottom],
        images=images,
        content_operations=20000 - work[0],
    )


if __name__ == "__main__":
    result = reference(ROOT / ".venv/web-real-corpus/dinov2-v2.pdf")
    (ROOT / "docs/web-real-nested-image-reference.json").write_text(
        json.dumps(result, indent=2) + "\n", encoding="utf-8"
    )
    print(
        json.dumps(
            dict(
                images=len(result["images"]),
                max_form_depth=max(len(i["path"]) - 1 for i in result["images"]),
                operations=result["content_operations"],
            )
        )
    )
