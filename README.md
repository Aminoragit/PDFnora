<div align="center">

# sailing_pdf

**PDF의 텍스트·표·이미지를 읽기 순서대로 뽑아내는 빠른 로컬 라이브러리**

[![CI](https://github.com/Aminoragit/sailing_pdf/actions/workflows/ci.yml/badge.svg)](https://github.com/Aminoragit/sailing_pdf/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/python-3.10%2B-3776AB?logo=python&logoColor=white)](pyproject.toml)
[![Platform](https://img.shields.io/badge/platform-Windows%20%7C%20Linux%20%7C%20macOS-555)](https://github.com/Aminoragit/sailing_pdf/releases)
[![License](https://img.shields.io/badge/license-Apache--2.0-blue)](LICENSE)

**한국어** · [English](README.en.md) · [简体中文](README.zh-CN.md) · [日本語](README.ja.md)

</div>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/benchmark-dark.svg">
    <img alt="실문서 9건 합계 시간: 텍스트 추출 2.80초(PyMuPDF 5.06초), 텍스트+표 18.4초(197.5초), 내보내기 79.0초(288.8초)" src="docs/assets/benchmark-light.svg" width="640">
  </picture>
</p>

<p align="center"><sub>실제 공공 문서 9건(9–940쪽)의 합계 시간, 짧을수록 좋습니다. <a href="docs/benchmarks.md">측정 방법과 문서별 결과 →</a></sub></p>

## 특징

- ⚡ **빠름** — 텍스트만 추출하면 PyMuPDF보다 1.8배, 표까지 포함하면 10.7배(`workers=8`이면 23배) 빠릅니다.
- 📖 **정확한 읽기 순서** — 2단·3단 논문, 회전된 쪽, 채워진 양식 값을 글자 좌표로 판정해 제자리에서 읽습니다.
- 📊 **표 복원** — 괘선·무괘선 표를 셀 단위로 복원하고, 병합 셀은 `row_span`·`column_span`으로 돌려줍니다.
- 🛡️ **견고함** — pdf.js 회귀 코퍼스 678개에서 크래시·무한대기 0건. 스레드에서 불러도 안전합니다.
- 🔒 **로컬 전용** — 네트워크·외부 API·LLM 호출이 없고, 오류에 문서 내용이나 경로를 남기지 않습니다.
- ⚖️ **Apache-2.0** — PyMuPDF(AGPL)와 달리 상용 제품에도 그대로 쓸 수 있습니다.

텍스트 추출에 맞춰 패치한 자체 PDF 엔진(PDFium 기반)과 C 레이아웃 코어를 함께 배포합니다.

## 설치

Python 3.10 이상이 필요합니다. 아직 PyPI에는 없으므로 [릴리스](https://github.com/Aminoragit/sailing_pdf/releases)에서 플랫폼에 맞는 wheel을 받아 설치합니다.

```bash
python -m pip install sailing_pdf-0.3.4-cp310-abi3-win_amd64.whl
```

wheel은 플랫폼마다 하나이고 의존성은 Pillow뿐입니다. 맞는 wheel을 자동으로 고르는 스크립트와 소스 설치는 [설치 안내](docs/guide.md#설치)를 보세요.

## 빠른 시작

```python
import sailing_pdf

with sailing_pdf.open("document.pdf") as doc:
    page = doc[0]
    print(page.get_text())              # 읽기 순서로 정렬된 텍스트
    print(page.get_text("markdown"))    # 표는 Markdown 표로

    for table in page.find_tables():
        print(table.rows)               # 셀 텍스트 행렬

    with page.get_pixmap(dpi=144) as pix:
        pix.save("page.png")
```

문서 전체를 메모리에서 추출하거나, 폴더를 주면 파일로 내보냅니다.

```python
result = sailing_pdf.extract("document.pdf")              # 텍스트·표만, 파일 생성 없음
print(result.markdown)

sailing_pdf.extract("document.pdf", "output", workers=8)  # 큰 문서는 병렬로
```

```text
output/
├── document.md          # 읽기 순서 본문 + 표 + 이미지 링크
├── document.json        # 페이지·블록·좌표·표 셀·진단
├── page-0001.png        # 페이지 렌더링
└── image-<sha256>.png   # 임베디드 이미지 (JPEG는 원본 그대로)
```

명령행에서도 씁니다.

```bash
sailing-pdf document.pdf                          # Markdown을 stdout으로
sailing-pdf document.pdf --format json            # 구조화된 JSON
sailing-pdf document.pdf -o output --workers 8    # 파일로 내보내기
```

## PyMuPDF에서 옮기기

`open()` / `get_text()` / `find_tables()` / `get_pixmap()`을 PyMuPDF와 같은 모양으로 씁니다.

```diff
- import fitz
- doc = fitz.open("document.pdf")
- rows = doc[0].find_tables().tables[0].extract()
+ import sailing_pdf
+ doc = sailing_pdf.open("document.pdf")
+ rows = doc[0].find_tables()[0].rows
```

읽기 전용이며 PyMuPDF와 완전히 호환되지는 않습니다. 편집·주석·OCR은 지원하지 않고, `get_text("dict")`는 스키마가 다릅니다. 전체 대응표는 [사용 안내](docs/guide.md#pymupdf-대응표)에 있습니다.

## 문서

- **[사용 안내](docs/guide.md)** — 설치 옵션, API와 좌표계, CLI, 동시성, 진단 코드, 처리 제한
- **[벤치마크](docs/benchmarks.md)** — 속도·정확도 측정 방법과 문서별 결과
- **[sailing 엔진](pdfium/README.md)** — PDFium 텍스트 추출 패치와 빌드
- **[변경 내역](CHANGELOG.md)** — 버전별 변경 사항

## 한계

- **OCR이 없습니다.** 텍스트 층이 없는 스캔 쪽은 렌더링은 되지만 본문이 비어 있습니다.
- 불규칙한 잡지 레이아웃이나 겹친 텍스트는 읽기 순서를 보장하지 않습니다.
- 신뢰할 수 없는 PDF를 서버에서 처리한다면 프로세스 격리와 타임아웃을 함께 쓰세요.

## 개발

```bash
python -m pip install -e ".[test]"
python -m pytest
```

## 라이선스

[Apache-2.0](LICENSE). 내장 엔진(PDFium, BSD-3-Clause)과 그 밖의 구성 요소 고지는 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)에 있습니다. 향후 버전의 라이선스는 바뀔 수 있지만, 이미 배포된 버전의 권리는 소급해 취소하지 않습니다([자세히](docs/guide.md#라이선스)).
