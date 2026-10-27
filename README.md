<div align="center">

# sailing_pdf

**PDF 텍스트·표·이미지·OCR을 사람의 읽기 순서로 추출하는 로컬 Python 라이브러리**

[![CI](https://github.com/Aminoragit/sailing_pdf/actions/workflows/ci.yml/badge.svg)](https://github.com/Aminoragit/sailing_pdf/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/python-3.10%2B-3776AB?logo=python&logoColor=white)](pyproject.toml)
[![Version](https://img.shields.io/badge/version-0.4.0-2563eb)](CHANGELOG.md)
[![License](https://img.shields.io/badge/license-Apache--2.0-blue)](LICENSE)

**한국어** · [English](README.en.md) · [简体中文](README.zh-CN.md) · [日本語](README.ja.md)

</div>

## 특징

- **읽기 순서 복원** — 2·3단 본문, 전폭 제목, 구분선·패널·번호 조각을 구역별로 읽고, OCR이 합친 열과 나눈 문장을 좌표로 복원합니다.
- **로컬 OCR과 보정** — 한글·영문 혼합 스캔을 Tesseract로 인식합니다. 문제 단어만 묶어 재인식하고 띄어쓰기·점·쉼표는 픽셀로 점검합니다.
- **표·이미지 추출** — 괘선·무괘선 표와 병합 셀을 복원하고, Markdown·JSON·페이지 PNG·임베디드 이미지를 내보냅니다.
- **빠른 native 텍스트 처리** — PDFium 엔진과 선택적 C 레이아웃 코어, 문서별 프로세스 병렬 처리, 쪽 단위 OCR 캐시를 사용합니다.
- **프로세스 격리** — PDF 열기부터 분리하고 시간·메모리·픽셀 한도를 적용합니다. OCR은 CPU 1스레드이며 GPU·외부 API·LLM이 필요 없습니다.
- **Apache-2.0** — 자체 코드에 적용하며 PDFium·Pillow·Tesseract 등 구성 요소의 고지는 함께 유지합니다.

## 기능 비교

| 항목 | sailing_pdf 0.4.0 | PyMuPDF |
| --- | --- | --- |
| PDF 엔진 | PDFium | MuPDF |
| 텍스트·좌표 | 본문·단어·블록·쪽 좌표 | 본문·단어·블록·쪽 좌표 |
| 읽기 순서 | 좌표 기반 다단 분석 + OCR/복잡한 구역의 THR | 텍스트 정렬·레이아웃 API 제공 |
| 표·렌더링·이미지 | 표 셀·병합 정보, 페이지 PNG, 임베디드 이미지 | 표 추출·렌더링·이미지 API 제공 |
| OCR | 선택적 로컬 Tesseract + 문제 단어·문장부호·간격 보정 | OCR API와 별도 OCR 엔진 연동 |
| 격리 추출 | `extract_isolated()`, 시간·메모리 제한 | 애플리케이션에서 별도 프로세스 구성 |
| PDF 편집·주석 | 읽기 전용 | 지원 |
| 라이선스 | Apache-2.0 + 구성 요소별 고지 | AGPL-3.0 또는 상용 라이선스 |

비교 기준: [PyMuPDF 공식 API](https://pymupdf.readthedocs.io/en/latest/page.html), [OCR](https://pymupdf.readthedocs.io/en/latest/ocr/index.html), [라이선스](https://github.com/pymupdf/PyMuPDF#license-and-copyright). 속도 비교의 입력·버전·측정 조건은 [벤치마크](docs/benchmarks.md)에 있습니다.

## True Human Reading: 시선 이동 순서

**왼쪽 위 패널 완료 → 오른쪽 위 완료 → 왼쪽 아래 완료 → 오른쪽 아래.** 스캔 PDF에서 OCR로 얻은 12개 블록에 실제 THR 출력 순서대로 번호와 화살표를 표시했습니다. 색은 패널 구역, 테두리는 추출 좌표입니다.

| 원본 PDF 부분 이미지 | 실제 THR 순서·좌표를 겹친 결과 |
| --- | --- |
| <img src="docs/assets/examples/thr-panels.png" width="420" alt="구분선 위아래로 네 패널이 배치된 스캔 PDF 원본. 각 패널에는 세 문장이 있다."> | <img src="docs/assets/examples/thr-eye-path.png" width="420" alt="THR이 왼쪽 위 1·2·3, 오른쪽 위 4·5·6, 왼쪽 아래 7·8·9, 오른쪽 아래 10·11·12 순으로 읽는 경로. 번호와 화살표로 다음 패널로 이동하는 순서를 표시했다."> |

출력: `Item 101 → 102 → 103 → 104 → 105 → 106 → 107 → 108 → 109 → 110 → 111 → 112`. 그림은 `reading_order`·`reading_zone_path`·블록 좌표로 생성한 **읽기 경로 시각화**이며 사람의 안구를 측정한 자료는 아닙니다. [순서·좌표 원자료](docs/assets/examples/results.json) · [재생성 코드](tools/readme_examples.py)

## 원본 일부와 실제 추출 결과

재생성 가능한 **합성 PDF**를 직접 렌더링한 부분 이미지와 동일 PDF의 실제 추출 결과입니다. 출력은 수작업으로 고치지 않았습니다. [전체 결과·좌표](docs/assets/examples/results.json) · [재생성 스크립트](tools/readme_examples.py)

| 추출 대상 이미지 | sailing_pdf 결과 |
| --- | --- |
| **한글·영문 스캔 OCR**<br><img src="docs/assets/examples/korean-ocr.png" width="520" alt="CPU·API 약어와 한영 혼합 문장이 있는 스캔 PDF 일부"> | CPU 사용량과 API 응답을 확인합니다.<br><br>첫째, 원문을 보존하고 순서를 점검합니다.<br><br>한글과 English 문장을 함께 읽습니다. |
| **2단 읽기 순서**<br><img src="docs/assets/examples/reading-order.png" width="520" alt="왼쪽 Step 01–06과 오른쪽 Step 07–12가 나란히 배치된 PDF 일부"> | **왼쪽 열을 완료한 뒤 오른쪽 열로 이동**<br><code>Step 01 → 02 → 03 → 04 → 05 → 06</code><br><code>→ 07 → 08 → 09 → 10 → 11 → 12</code><br><br>PDF에는 오른쪽 열을 먼저 기록했지만, 출력은 시각적 열 순서를 따릅니다. |
| **표를 셀·Markdown으로 복원**<br><img src="docs/assets/examples/table.png" width="520" alt="Item·Quantity·Amount 열과 Notebook·Pen·Total 행을 가진 표"> | <code>Item &#124; Quantity &#124; Amount</code><br><code>--- &#124; --- &#124; ---</code><br><code>Notebook &#124; 12 &#124; 36.00</code><br><code>Pen &#124; 20 &#124; 10.00</code><br><code>Total &#124; 32 &#124; 46.00</code> |

## 설치

Python 3.10 이상. GitHub `main`의 0.4.0을 설치합니다.

```bash
python -m pip install "git+https://github.com/Aminoragit/sailing_pdf.git@main"
```

소스 설치는 Pillow·pypdfium2를 사용하며 C 코어는 컴파일러가 있으면 빌드됩니다. [플랫폼별 wheel](https://github.com/Aminoragit/sailing_pdf/releases)과 [설치 안내](docs/guide.md#설치)도 제공합니다. OCR에는 Tesseract 실행 파일과 `kor`·`eng` 언어 데이터가 별도로 필요합니다.

## 빠른 시작

```python
import sailing_pdf

settings = sailing_pdf.Settings(ocr_languages="kor+eng")
result = sailing_pdf.extract("document.pdf", settings=settings, isolated=True)
print(result.markdown)

with sailing_pdf.open("document.pdf", settings=settings) as doc:
    print(doc[0].get_text())
    for table in doc[0].find_tables():
        print(table.rows)
```

```bash
sailing-pdf document.pdf --format json
sailing-pdf scan.pdf --ocr-languages kor+eng --isolated -o output
```

## 주요 메서드

| 메서드·속성 | 기능 |
| --- | --- |
| `open(source, settings=...)` | 로컬 파일·PDF bytes·binary stream 열기 |
| `extract(source, output_dir=None, ...)` | 문서 전체의 텍스트·표 추출, 선택적 파일 내보내기 |
| `extract_isolated(source, ...)` | PDF 열기부터 별도 프로세스에서 제한 시간·메모리로 처리 |
| `doc[i]`, `doc.load_page(i)` | 쪽 접근; 인덱스는 0부터 |
| `page.extract(dpi=...)` | 블록·좌표·표·진단이 담긴 `PageResult` |
| `page.get_text("text" / "markdown" / "dict" / "words" / "blocks")` | 읽기 순서 본문 또는 구조화된 좌표 데이터 |
| `page.find_tables(strict=False)` | 표 목록·셀·병합 정보·경고 |
| `page.get_pixmap(dpi=...)` | 페이지 렌더링; `save()`, `tobytes()`, `to_pil()` |
| `doc.metadata`, `doc.get_toc()` | 문서 메타데이터와 목차 |
| `result.text`, `.markdown`, `.to_dict()`, `.to_json()` | 전체 추출 결과 사용·직렬화 |
| `block.reading_order`, `.reading_zone_path`, `.rect`, `.source` | 블록의 읽기 순번·구역 경로·좌표·native/OCR 출처 |
| `Settings(...)`, `engine_info()` | OCR·처리 한도 설정과 실행 엔진 확인 |

## 검증 결과

| 시험 | 결과 |
| --- | --- |
| 본문 일치 | **29개 합성 PDF × 3회, 87회 모두 일치** |
| 문자 오류율 | **0%** — 대소문자·문장부호·단어 공백 포함, 줄바꿈·연속 공백 정규화 |
| 읽기 순서 | **932개 항목** 및 **81개 좌표 배치 사례** 통과 |
| 회귀 테스트 | 전체 **193개**, 대체 엔진·순수 Python 핵심 각각 **74개** 통과 |
| 영문 스캔 1–3단 | **0.47–0.94초/쪽**, 최대 트리 RSS **105–109 MiB** |
| 한글 스캔 1–2단 | **1.11–1.76초/쪽**, 최대 트리 RSS **121–125 MiB** |

Windows x64·Python 3.15·Tesseract 5.4.0, 3회 중앙값. import 제외, 렌더링·OCR 시작·보정·THR 포함. 합성 회귀 시험의 결과이며 임의 문서의 100% 정확도를 보장하지 않습니다. [조건·원자료](docs/ocr-quality.md)

## 문서

[API·설치](docs/guide.md) · [OCR·THR·격리](docs/ocr-and-isolation.md) · [검증 보고서](docs/ocr-quality.md) · [벤치마크](docs/benchmarks.md) · [엔진 빌드](pdfium/README.md) · [변경 내역](CHANGELOG.md)

[Apache-2.0](LICENSE). 제3자 라이선스와 재배포 고지는 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)를 따릅니다.
