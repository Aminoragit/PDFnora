# Third-party notices / 제3자 라이선스 고지

이 파일은 sailing_pdf에 포함되거나 함께 쓰이는 제3자 구성 요소의 출처와 재배포 시 확인할 항목을 안내합니다. sailing_pdf의 Apache-2.0은 자체 코드에 적용되며, 아래 구성 요소에는 원래 라이선스가 적용됩니다. 내장 엔진의 라이선스 전문은 `sailing_pdf/_pdfium/licenses`에 있고 wheel에도 함께 들어갑니다.

sailing_pdf's Apache-2.0 license applies to project-owned code; the components below keep their own licenses. The engine binding layer (`sailing_pdf/_pdfium`) is adapted from pypdfium2 and lives in this repository; the engine binary is not stored here but can be bundled in wheels, with the license texts of PDFium and its linked libraries in `sailing_pdf/_pdfium/licenses`. This inventory is not a complete binary-level SBOM; check the exact distributions you ship.

| Component | Tested versions | License / authoritative source |
| --- | --- | --- |
| Engine binding layer `sailing_pdf/_pdfium` (from pypdfium2) | 5.14.0 code, package names changed | [Apache-2.0 OR BSD-3-Clause](https://github.com/pypdfium2-team/pypdfium2#licensing); texts in `sailing_pdf/_pdfium/licenses/pypdfium2` |
| sailing engine: PDFium + `pdfium/sailing-text-extraction.patch` (bundled in Windows x64 wheels) | PDFium 156.0.8076.0 (`chromium/8076`) | [PDFium LICENSE](https://pdfium.googlesource.com/pdfium/+/refs/heads/main/LICENSE) (BSD-3-Clause) plus its linked libraries (abseil, agg23, fast_float, FreeType, ICU, lcms, libjpeg-turbo, OpenJPEG, libpng, llvm-libc, simdutf, zlib) and pdfium-binaries' build patches; texts in `sailing_pdf/_pdfium/licenses/pdfium` |
| pypdfium2 (fallback engine where none is bundled) | 5.0.0, 5.14.0 | [Apache-2.0 OR BSD-3-Clause; upstream licensing](https://github.com/pypdfium2-team/pypdfium2#licensing), plus the PDFium build it ships |
| Pillow | 12.3.0 | [MIT-CMU (HPND family) and bundled component notices; upstream license](https://github.com/python-pillow/Pillow/blob/main/LICENSE) |

## Algorithm reference: pdfplumber

`sailing_pdf/tables.py`는 pdfplumber가 문서화한 표 탐지 방법(괘선 → 교차점 → 셀 → 표, 단어 정렬 기반 무괘선 표)과 기본 허용오차를 PDFium 벡터 경로 위에 다시 구현했습니다. pdfplumber는 런타임 의존성이 아니며 그 소스 파일을 포함하지 않습니다. 출처 표시를 위해 원 라이선스 고지를 남깁니다.

`sailing_pdf/tables.py` re-implements, on PDFium vector paths, the table method and default tolerances documented by pdfplumber. pdfplumber is not a runtime dependency and none of its files are included. Its notice is kept for attribution:

> The MIT License (MIT) — Copyright (c) 2015, Jeremy Singer-Vine.
> Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated documentation files (the "Software"), to deal in the Software without restriction, including without limitation the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to permit persons to whom the Software is furnished to do so, subject to the following conditions: The above copyright notice and this permission notice shall be included in all copies or substantial portions of the Software. THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.

## Internal module

`paper_columnfix`는 sailing_pdf 내부 모듈입니다. 원저작자의 PDFium 브랜치 로직을 사용자 요청으로 분리·정리했으며, 출처는 [NOTICE](NOTICE)에 기록했습니다. 외부 `paper_columnfix` 패키지를 다운로드하거나 의존성으로 등록하지 않습니다.

Redistribution with dependencies (wheels, executable bundles or containers):

1. Preserve each included distribution's copyright, LICENSE and applicable NOTICE files.
2. Include the license files for PDFium and every native component in the exact binary build. The list can differ by platform and build configuration; some builds have toolchain runtime license terms as well.
3. Review transitive dependencies resolved at release time, including PDF parser, font and image components. Do not describe the complete stack as exclusively Apache/MIT.
4. Do not bundle private input PDFs, passwords, extracted text or images in a public release.

The source-only adaptation does not bundle upstream documentation/example code or sample PDFs. Upstream pypdfium2 documentation/examples can have a different license from its runtime code; consult upstream's [REUSE metadata](https://github.com/pypdfium2-team/pypdfium2/blob/main/REUSE.toml) if redistributing them.

Future licensing changes for sailing_pdf do not modify any dependency's license or revoke rights granted for already distributed Apache-2.0 versions.
