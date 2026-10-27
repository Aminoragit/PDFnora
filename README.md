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

wheel은 플랫폼마다 하나이고 Python 의존성은 Pillow뿐입니다. 맞는 wheel을 자동으로 고르는 스크립트와 소스 설치는 [설치 안내](docs/guide.md#설치)를 보세요. 위 설치 예시는 **릴리스 0.3.4** 기준이며, 아래 OCR·THR·격리 기능은 별도 개발본의 구현·검증 기록입니다.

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

읽기 전용이며 PyMuPDF와 완전히 호환되지는 않습니다. 편집·주석은 지원하지 않고, `get_text("dict")`는 스키마가 다릅니다. 스캔 OCR은 아래 개발본에서 지원합니다. 전체 대응표는 [사용 안내](docs/guide.md#pymupdf-대응표)에 있습니다.

## 문서

- **[사용 안내](docs/guide.md)** — 설치 옵션, API와 좌표계, CLI, 동시성, 진단 코드, 처리 제한
- **[벤치마크](docs/benchmarks.md)** — 속도·정확도 측정 방법과 문서별 결과
- **[OCR·THR·격리 안내](docs/ocr-and-isolation.md)** — 개발본의 설치 조건, API, 진단과 처리 한도
- **[최신 OCR 검증 보고서](docs/ocr-quality.md)** — 잔여 오류 개선, 29개 문서 반복 측정과 한계
- **[sailing 엔진](pdfium/README.md)** — PDFium 텍스트 추출 패치와 빌드
- **[변경 내역](CHANGELOG.md)** — 버전별 변경 사항

## 개발본: OCR·True Human Reading·격리 처리

> 아래 내용은 2026-10-27에 구현·검증한 **로컬 개발본** 기준입니다. 해당 구현 소스는 아직 GitHub `main`에 반영되지 않았으며, 배포된 0.3.4 wheel에는 포함되어 있지 않습니다. 예시 API는 그 개발본에서 사용합니다.

- **필요한 영역에 로컬 OCR** — 사용 가능한 텍스트 층이 없는 큰 스캔 이미지를 인식합니다. 긴 native 제목 아래의 스캔 본문도 처리하고, 이미 읽은 native 글자는 중복 인식하지 않도록 가립니다.
- **사람의 읽기 순서를 따르는 THR** — 큰 구역 → 전폭 제목 → 열·패널 → 본문 순서로 분해하고, 한 구역을 완료한 뒤 이동합니다. OCR이 합쳐 버린 열과 잘게 나눈 문장을 단어 좌표로 복원하고, 표·그림·번호 조각도 배치합니다.
- **이미지 근거 보정** — 낮은 신뢰도의 문제 단어만 최대 64개를 묶어 재인식하고, 한글 띄어쓰기와 점·쉼표는 실제 픽셀로 점검합니다. 정답 사전·LLM을 사용하지 않으며 원래 좌표와 결과 캐시를 유지합니다.
- **시간·자원 제한** — OCR CPU 스레드 1개, 기본 인식 이미지 800만 픽셀, 1차 인식과 재인식 합계 30초로 제한합니다. `isolated=True`는 PDF 열기부터 별도 프로세스에서 처리하며 기본 60초·512 MiB 한도와 자식 프로세스 정리를 적용합니다.

```python
# OCR·THR 개발본에서 실행
settings = sailing_pdf.Settings(ocr_languages="kor+eng", ocr_refine=True)
result = sailing_pdf.extract("scan.pdf", settings=settings, isolated=True)
print(result.markdown)
for page in result.pages:
    print(page.diagnostics.reading_order_strategy, page.diagnostics.warnings)
```

Tesseract 실행 파일과 `kor`·`eng` 언어 데이터는 별도 설치가 필요합니다. 모델을 실행 중 다운로드하지 않으며 GPU·외부 API는 필요 없습니다. 설치 경로는 `tesseract_command`와 `tessdata_dir`로 지정합니다. OCR이 없으면 `ocr_unavailable` 경고로 알립니다. 구성 요소별 라이선스와 재배포 고지는 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)를 확인하세요.

### 직접 실행한 검증 결과

| 항목 | 결과 |
| --- | --- |
| 본문 일치 | **29개 합성 회귀 PDF × 3회 = 87회 모두 일치** |
| 문자 오류율 | **0%** — 대소문자·문장부호·단어 공백 포함, 줄바꿈·연속 공백 정규화 |
| 읽기 순서 | **932개 항목**의 순서·누락·중복 검사와 **81개 좌표 배치 사례** 통과 |
| 자동 회귀 테스트 | 전체 **193개** 통과; 대체 엔진·순수 Python 핵심 테스트 각각 **74개** 통과 |
| 영문 스캔 1–3단 | 약 **0.47–0.94초/쪽**, 최대 트리 RSS 약 **105–109 MiB** |
| 한글 스캔 1–2단 | 약 **1.11–1.76초/쪽**, 최대 트리 RSS 약 **121–125 MiB** |

Windows x64·Python 3.15·Tesseract 5.4.0에서 측정했습니다. 시간은 3회 중앙값이며 import를 제외하고 렌더링·OCR 프로세스 시작·단어 보정·THR 처리를 포함합니다. 3도 기울임, 흐림, JPEG 압축, 작은 72dpi 글자, 긴 제목과 스캔 혼합, 패널, 한영 혼합 문장·약어·실제 쉼표·숫자 구분자를 시험했습니다.

기존 25개 문서 중 남았던 한글 CER **2.45–4.89%**와 저해상도 3단 CER **4.39%**를 해당 입력에서 **0%**로 개선했습니다. 상세 조건과 원자료는 [최신 검증 보고서](docs/ocr-quality.md)와 [3회 측정 JSON](docs/self-audit-quality-after.json)에 있습니다.

**검증 범위의 한계:** 이 결과는 정답을 아는 합성 회귀 문서에서 얻었습니다. 문서 앞쪽 제목·문단 경계의 재현은 본문 일치 지표에 포함하지 않습니다. 임의의 실문서, 손글씨, 심하게 손상된 글자, 자유 배치의 100% 인식을 보장하지 않습니다. 프로세스 격리는 파일·네트워크 권한을 제한하는 OS 샌드박스와 다릅니다.

## 개발

```bash
python -m pip install -e ".[test]"
python -m pytest
```

## 라이선스

[Apache-2.0](LICENSE). 내장 엔진(PDFium, BSD-3-Clause)과 그 밖의 구성 요소 고지는 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)에 있습니다. 향후 버전의 라이선스는 바뀔 수 있지만, 이미 배포된 버전의 권리는 소급해 취소하지 않습니다([자세히](docs/guide.md#라이선스)).
