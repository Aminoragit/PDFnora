<div align="center">

# sailing_pdf

<img src="docs/assets/readme-hero.png" width="960" alt="sailing_pdf: PDF의 본문과 표를 읽기 순서에 따라 구조화하는 로컬 Python 라이브러리">

**PDF의 텍스트·표·이미지를 읽기 순서대로 추출하는 로컬 Python 라이브러리**

[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](pyproject.toml)
[![Version](https://img.shields.io/badge/version-0.5.0-2563eb)](CHANGELOG.md)
[![License](https://img.shields.io/badge/license-Apache--2.0-blue)](LICENSE)

**한국어** · [English](README.en.md) · [简体中文](README.zh-CN.md) · [日本語](README.ja.md)

[빠른 시작](#빠른-시작) · [속도 비교](#속도-비교) · [읽기 순서](#true-human-reading-실제-문서의-읽기-순서) · [실제 결과](#실제-pdf-부분-이미지와-추출-결과) · [API](#주요-api)

</div>

## 목적과 특징

sailing_pdf는 보고서·논문·업무 양식의 내용을 **검색·RAG·문서 분석에 사용할 Markdown과 JSON**으로 변환합니다. 본문과 표의 읽기 순서, 원본 좌표, 셀 병합 정보를 함께 제공해 추출한 내용의 위치를 확인할 수 있습니다.

<table>
<tr>
<td width="33%" align="center" valign="top"><a href="#true-human-reading-실제-문서의-읽기-순서"><img src="docs/assets/readme-reading.webp" width="300" alt="읽기 순서 개념도: 왼쪽 열을 완료한 뒤 오른쪽 열로 이어지는 경로"></a><br><strong>읽기 순서</strong><br>다단 본문 · 제목<br>각주 · 표</td>
<td width="33%" align="center" valign="top"><a href="#실제-pdf-부분-이미지와-추출-결과"><img src="docs/assets/readme-ocr.webp" width="300" alt="로컬 OCR 개념도: 스캔의 원래 픽셀을 살펴 글자를 인식"></a><br><strong>로컬 OCR</strong><br>한글 · 영문<br>단어 · 셀 재인식</td>
<td width="33%" align="center" valign="top"><a href="#주요-api"><img src="docs/assets/readme-data.webp" width="300" alt="구조화 출력 개념도: PDF 본문과 병합 표를 데이터로 변환"></a><br><strong>구조화 출력</strong><br>Markdown · JSON<br>셀 · 좌표 · 이미지</td>
</tr>
</table>

**CPU 기반 · 외부 API·LLM 불필요 · Apache-2.0.** PDFium과 선택적 C 코어, 쪽 단위 캐시와 프로세스 병렬 처리를 사용합니다. `isolated=True`로 PDF 열기부터 시간·메모리 한도를 적용할 수 있습니다.

## 설치

CPython **3.10–3.15**에서 같은 코드·API로 동작합니다([Python 버전](docs/guide.md#python-버전)). 현재 버전은 GitHub에서 설치합니다.

```bash
python -m pip install "git+https://github.com/Aminoragit/sailing_pdf.git@main"
```

**pip 설치에 한국어·영어 OCR 엔진과 언어 데이터가 함께 포함됩니다.** 설치 후 기본 설정으로 오프라인 인식이 가능합니다. [지원 플랫폼](docs/guide.md#설치)

## 빠른 시작

```python
import sailing_pdf

result = sailing_pdf.extract("report.pdf")
print(result.markdown)
```

<details>
<summary><strong>한글 OCR·서버 격리·표·좌표·파일 내보내기</strong></summary>

### 한글 스캔과 서버 처리

```python
result = sailing_pdf.extract("scan.pdf", isolated=True)
print(result.markdown)

for page in result.pages:
    print(page.diagnostics.warnings)
```

기본 `ocr="auto"`는 사용할 수 있는 텍스트 층을 우선하고 필요한 스캔 영역만 인식합니다. `ocr="force"`는 쪽 전체를 다시 인식하고, `ocr="off"`는 OCR을 끕니다. [OCR 설정](docs/ocr-and-isolation.md)

### 표·좌표와 파일 내보내기

```python
with sailing_pdf.open("report.pdf") as doc:
    page = doc[0]  # 쪽 인덱스는 0부터
    for table in page.find_tables():
        print(table.rows)
        for cell in table.cells:
            print(cell.row, cell.column, cell.row_span, cell.column_span)

    for block in page.extract().blocks:
        print(block.reading_order, block.rect, block.content)

# 새 디렉터리에 Markdown·JSON·페이지 PNG·임베디드 이미지 저장
sailing_pdf.extract("report.pdf", "output", workers=4)
```

```bash
sailing-pdf report.pdf --format json
sailing-pdf scan.pdf --isolated -o output
```

파일 내보내기는 새 디렉터리에 다음 결과를 만듭니다.

```text
output/
├── document.md          # 본문·표·이미지 링크
├── document.json        # 블록·좌표·셀·진단
├── page-0001.png        # 페이지 렌더링
└── image-<sha256>.*     # 임베디드 이미지
```

</details>

## 속도 비교

문서 묶음과 측정 조건에 따라 결과가 다르므로, 수치마다 출처와 조건을 함께 적습니다.

**공개 문서 12건** ([2026-11-11 성능 감사](docs/performance-audit-2026-11-11.md)): 0.5.0 작업 트리·내장 엔진·C 코어, Windows·Python 3.15, `workers=1`, OCR 끔. 문서마다 새 프로세스 3회 경과 시간의 중앙값을 더했습니다. 다른 작업과 함께 쓰던 PC에서 같은 날의 속도 개선 전에 쟀습니다.

| 작업 (PyMuPDF 1.28.2 / sailing_pdf) | PyMuPDF | sailing_pdf | 결과 |
| --- | ---: | ---: | --- |
| 텍스트만: `get_text()` / `analyze_pdf` | **2.02초** | 7.15초 | 12건 모두 PyMuPDF가 빠름 |
| 텍스트 + 표: `get_text("blocks")`·`find_tables()` / `extract()` | 71.1초 | **11.0초** | sailing_pdf 6.5배 |
| 페이지 PNG·이미지 내보내기 (2건) | 14.0초 | **2.7초** | sailing_pdf 5.3배 |
| 최대 메모리(프로세스 트리 RSS), 텍스트 + 표 | 56–382 MB | **37–74 MB** | 문서별 범위 |

`analyze_pdf`는 읽기 순서를 분석하고 PyMuPDF `get_text()`는 하지 않습니다. 기본값 `ocr="auto"`는 이미지 위주 쪽을 OCR하므로 텍스트 + 표 합계가 149.6초입니다(PyMuPDF는 OCR하지 않음). 그 뒤 결과를 바꾸지 않는 속도 개선으로 `extract()`는 kdi-outlook에서 42%, `analyze_pdf`는 ipcc-synthesis에서 34% 줄었으며([변경 기록](docs/performance-changes-2026-11-11.md)), 12건 비교는 다시 재지 않았습니다.

**비공개 문서 9건** (이전 기록, 2026년 10월·0.2.0): 공개하지 않은 공공 문서 9건·1,987쪽의 합계 초이며 아래 그림의 배수도 이 묶음의 값입니다. 텍스트만 추출할 때 PyMuPDF보다 빨랐던 결과(1.8배)는 위 공개 문서 12건에서 재현되지 않았습니다.

<p align="center">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/benchmark-dark.svg">
  <img src="docs/assets/benchmark-light.svg" width="680" alt="비공개 문서 9건(2026년 10월, 0.2.0)의 합계 시간: 텍스트 sailing_pdf 2.80초 대 PyMuPDF 5.06초, 텍스트와 표 18.4초 대 197.5초, 이미지 포함 내보내기 79.0초 대 288.8초">
</picture>
</p>

| 작업 | 시간 기준 | PyMuPDF | sailing_pdf | sailing_pdf · 8 workers |
| --- | --- | ---: | ---: | ---: |
| 텍스트 추출·읽기 순서 | CPU 시간 | 5.06초 | **2.80초** | — |
| 텍스트 + 표 | 경과 시간 | 197.5초 | **18.4초** | **8.5초** |
| 텍스트·표 + 페이지 PNG·이미지 내보내기 | 경과 시간 | 288.8초 | **79.0초** | **27.5초** |

Windows 11·Python 3.15·16 논리 코어·내장 PDFium 엔진과 C 코어, PyMuPDF 1.28.2에서 측정했습니다. 텍스트는 새 프로세스 5회 중 최소 CPU 시간, 표·내보내기는 경과 시간입니다. OCR 속도 비교가 아니며, 소스 설치의 pypdfium2 대체 엔진은 성능이 다릅니다. [측정 방법·전체 결과](docs/benchmarks.md)

<details>
<summary><strong>비공개 문서 9건의 문서별 속도: 텍스트 + 표</strong></summary>

| 문서 | PyMuPDF | sailing_pdf | sailing_pdf · 8 workers |
| --- | ---: | ---: | ---: |
| 940쪽 · 회전 페이지 | 34.98초 | 3.00초 | **1.08초** |
| 651쪽 · 점선 괘선 | 100.13초 | 7.96초 | **2.40초** |
| 213쪽 | 4.23초 | **0.59초** | 0.60초 |
| 87쪽 · 2단·표 | 40.87초 | 3.56초 | **1.30초** |
| 29쪽 · 벡터 그래픽 | 9.83초 | 1.89초 | **1.82초** |
| 22쪽 · HWP에서 만든 PDF | 6.34초 | 0.97초 | **0.94초** |
| 19쪽 | 0.40초 | 0.15초 | **0.13초** |
| 17쪽 · 슬라이드 | 0.51초 | **0.20초** | 0.22초 |
| 9쪽 | 0.18초 | 0.10초 | **0.05초** |

</details>

## True Human Reading: 실제 문서의 읽기 순서

먼저 큰 구역을 나누고 **한 구역의 본문·표를 읽은 뒤 다음 구역으로 이동**합니다. 아래 한글 보고서는 왼쪽 본문과 각주를 완료하고 오른쪽 문장·표·유의사항으로 이어집니다.

<a href="docs/assets/real/korean-thr-path.png"><img src="docs/assets/real/korean-thr-path.png" width="960" alt="실제 OCR·THR 출력의 1–9번 순서: 왼쪽 조사 방법·표본수·추출방법·모집단·추정과 각주, 오른쪽 이어지는 문장·지수 단계·표·유의사항"></a>

[국토연구원 「2025년 5월 부동산시장 소비자 심리조사」](https://www.krihs.re.kr/boardDownload.es?bid=0054&list_no=397693&seq=2), **PDF 7쪽 한 쪽 강제 OCR: 2.616초**. 번호와 화살표는 실제 출력 블록의 순서와 좌표로 생성했으며, 가독성을 위해 연속 블록을 묶었습니다. 안구의 움직임을 측정한 자료는 아닙니다. [원본 이미지](docs/assets/real/korean-thr.png) · [Markdown](docs/assets/real/korean-thr.md) · [기본 추출 경로](docs/assets/real/korean-order-path.png) · [W-9 OCR 경로](docs/assets/real/w9-thr-path.png)

## 실제 PDF 부분 이미지와 추출 결과

이미지를 누르면 원본 크기로 볼 수 있습니다. 각 예시는 같은 쪽에서 추출한 본문·표·라벨과 함께 제공합니다.

<table>
<thead><tr><th width="50%">원본 PDF의 부분 이미지</th><th width="50%">sailing_pdf 출력</th></tr></thead>
<tbody>
<tr><td width="50%"><strong>한글 보고서 본문</strong><br>PDF 7쪽 · 기본 추출 1쪽 <strong>0.023초</strong><br><a href="docs/assets/real/korean-native.png"><img src="docs/assets/real/korean-native.png" width="470" alt="국토연구원 보고서의 조사 방법과 표본수 원문"></a></td><td width="50%"><code>6. 조사 방법</code><br>훈련된 조사원을 통한 전화조사<br><br><code>7. 표본수</code><br>전국 152개 기초자치단체의 지역거주가구 6,680인, 중개업소 2,338개소<br><br><a href="docs/assets/real/korean-native.md">전체 출력</a></td></tr>
<tr><td width="50%"><strong>한글 음영 표</strong><br>PDF 1쪽 · 기본 추출 1쪽 <strong>0.046초</strong><br><a href="docs/assets/real/korean-open-table.png"><img src="docs/assets/real/korean-open-table.png" width="470" alt="전국·수도권·비수도권의 전월과 당월 지수, 오른쪽 변화폭이 있는 실제 음영 표"></a></td><td width="50%"><code>전 국: 102.7 → 104.7 · +2.0p</code><br><code>수 도 권: 105.9 → 108.5 · +2.6p</code><br><code>비수도권: 99.1 → 100.3 · +1.2p</code><br><br>지역·월별 지수·국면·변화폭을 셀로 반환합니다. 위 표시는 값의 요약이며 <a href="docs/assets/real/korean-open-table.md">전체 행렬과 본문</a>도 확인할 수 있습니다.</td></tr>
<tr><td width="50%"><strong>병합 머리글과 숫자 열</strong><br>PDF 1쪽 · 기본 추출 1쪽 <strong>0.045초</strong><br><a href="docs/assets/real/korean-table.png"><img src="docs/assets/real/korean-table.png" width="470" alt="주요 상승지역·하락지역의 두 열 병합 머리글과 지역별 변화폭"></a></td><td width="50%"><code>서울 &#124; +5.2p &#124; 세종 &#124; -11.4p</code><br><code>부산 &#124; +3.9p &#124; 인천 &#124; -3.4p</code><br><code>경북 &#124; +3.9p &#124; 충북 &#124; -2.4p</code><br><br>4행 × 4열의 본문과 머리글의 <code>column_span=2</code>를 제공합니다. <a href="docs/assets/real/korean-table.md">전체 출력</a></td></tr>
<tr><td width="50%"><strong>한글 점선·병합 표</strong><br>PDF 7쪽 · 강제 OCR 1쪽 <strong>2.651초</strong><br><a href="docs/assets/real/korean-ocr-table.png"><img src="docs/assets/real/korean-ocr-table.png" width="470" alt="구분·지수 머리글, 국면별 등급과 수치가 있는 한글 점선 표"></a></td><td width="50%"><code>구분 / 지수</code><br>하강 국면: <code>3단계 → 2단계 → 1단계</code><br>보합 국면: <code>약보합 → 보합 → 강보합</code><br>상승 국면: <code>1단계 → 2단계 → 3단계</code><br><br>10행 × 3열과 머리글 병합 정보를 반환합니다. <a href="docs/assets/real/korean-ocr-table.md">숫자 범위를 포함한 전체 출력</a></td></tr>
<tr><td width="50%"><strong>IRS W-9: 설명문과 입력 칸</strong><br>PDF 1쪽 · 기본 추출 1쪽 <strong>0.030초</strong><br><a href="docs/assets/real/w9-form.png"><img src="docs/assets/real/w9-form.png" width="470" alt="왼쪽 TIN 설명·주석과 오른쪽 SSN·EIN 입력 칸이 함께 있는 W-9 양식"></a></td><td width="50%"><code>Part I Taxpayer Identification Number (TIN)</code><br>본문 설명 → 주석 → <code>Social security number</code> → <code>Employer identification number</code><br><br>설명문을 완료한 뒤 옆 입력 칸의 라벨을 읽습니다. <a href="docs/assets/real/w9-form.md">전체 출력</a> · <a href="docs/assets/real/w9-thr-path.png">2쪽 OCR 읽기 경로</a></td></tr>
<tr><td width="50%"><strong>1973년 타자기 스캔</strong><br>PDF 7쪽 · 강제 OCR 1쪽 <strong>1.600초</strong><br><a href="docs/assets/real/archive-typewriter.png"><img src="docs/assets/real/archive-typewriter.png" width="470" alt="누런 종이의 타자기 문단: forces at work와 elements in the equation 문장"></a></td><td width="50%"><code>forces at work during the 60's</code><br><br><code>three key elements in the equation: some highly visible environmental mishaps</code><br><br>문장부호와 문장 내 순서를 유지한 텍스트를 반환합니다. <a href="docs/assets/real/archive-typewriter.md">전체 출력</a></td></tr>
</tbody>
</table>

시간은 보이는 부분만이 아닌 **해당 PDF 한 쪽 전체의 추출 시간**입니다. 한글 자료는 국토연구원 보고서, 양식은 미국 IRS W-9, 타자기 자료는 NBSIR 73-218입니다. Republished courtesy of the National Institute of Standards and Technology. [출처·이용 조건·예시 범위](docs/real-document-examples.md)

## 성능

**0.4.2 · Windows x64 · Python 3.15 · Tesseract 5.4.0**, 새 프로세스에서 3회 실행한 시간의 중앙값입니다. PDF 열기·추출과 OCR 내부 렌더링·보정·읽기 순서를 포함하고, import·다운로드·예시 이미지 생성은 제외합니다.

| 문서 | 방식 | 실제 처리 범위 | 총시간 | 처리한 쪽당 평균 |
| --- | --- | --- | ---: | ---: |
| 국토연구원 한글 보고서 | 기본 자동 추출 | 전체 **13쪽** | **1.055초** | **0.081초** |
| IRS W-9 | 기본 자동 추출 | 전체 **6쪽** | **0.084초** | **0.014초** |
| NBSIR 73-218 | 기본 자동 추출 | 전체 **46쪽** | **2.608초** | **0.057초** |
| 국토연구원 한글 보고서 | 강제 OCR + THR | PDF 7쪽 **한 쪽** | **2.616초** | **2.616초** |
| IRS W-9 | 강제 OCR + THR | PDF 2쪽 **한 쪽** | **4.435초** | **4.435초** |
| NBSIR 73-218 | 강제 OCR + THR | PDF 7쪽 **한 쪽** | **1.675초** | **1.675초** |

기본 자동 추출은 기존 텍스트 층을 활용합니다. 전체 문서 수치는 모든 쪽을 새로 OCR한 시간이 아닙니다. OCR은 CPU 한 스레드·기본 800만 픽셀 한도이며, 격리 API의 시작 비용은 이 측정에 포함하지 않았습니다. [실행별 시간·모델·소스 해시](docs/assets/real/results.json) · [엔진·병렬 처리 벤치마크](docs/benchmarks.md)

## 다른 라이브러리와의 차이

| 라이브러리 | 주로 제공하는 기능 | OCR·실행 방식 | 코드 라이선스 |
| --- | --- | --- | --- |
| **sailing_pdf** | **PDF 읽기 순서·표·이미지 → Markdown·JSON**, 좌표·병합 정보, 격리 추출 | PDFium·좌표 기반 분석 + 기본 포함된 한글·영문 OCR. GPU·LLM 불필요 | Apache-2.0 |
| [PyMuPDF](https://pymupdf.readthedocs.io/en/latest/about.html) | PDF 추출·렌더링·편집·주석·표 등 범용 처리 | MuPDF 기반. [OCR 엔진 연동](https://pymupdf.readthedocs.io/en/latest/ocr/index.html) 지원 | [AGPL-3.0 / 상용](https://pymupdf.io/licensing) |
| [pdfplumber](https://github.com/jsvine/pdfplumber) | 문자·선·영역의 상세 분석, 표 추출과 시각적 디버깅 | pdfminer.six 기반. OCR은 별도 구성 | MIT |
| [pypdf](https://pypdf.readthedocs.io/en/stable/) | PDF 병합·분할·변환·메타데이터와 텍스트 추출 | 순수 Python. [스캔은 별도 OCR 필요](https://pypdf.readthedocs.io/en/stable/user/extract-text.html) | [BSD](https://github.com/py-pdf/pypdf/blob/main/LICENSE) |
| [Docling](https://github.com/docling-project/docling) | PDF·DOCX·PPTX 등 여러 형식의 레이아웃·표·구조화 변환 | OCR·모델 기반 파이프라인. [모델 사전 준비로 오프라인 실행 가능](https://docling-project.github.io/docling/usage/advanced_options/) | MIT, 모델별 별도 조건 |

sailing_pdf는 **PDF 추출을 로컬 CPU 환경의 서비스에 연결할 때** 읽기 순서·표·좌표·처리 한도를 함께 제공합니다. PDF 편집은 지원하지 않습니다. 표의 개별 선·문자 분석이나 여러 파일 형식의 통합 변환이 필요한 경우에는 위 도구의 해당 기능을 함께 비교하세요. 표는 기능·실행 방식의 비교이며 속도 순위가 아닙니다. 각 구성 요소의 라이선스는 별도로 적용됩니다.

## 주요 API

| 메서드·속성 | 반환·용도 |
| --- | --- |
| `open(source, settings=...)`, `doc[i]` | 경로·bytes·binary stream으로 문서 열기와 쪽 접근 |
| `extract(source, output_dir=None, ...)` | 문서 전체 추출과 선택적 파일 내보내기 |
| `extract_isolated(source, ...)` | PDF 열기부터 별도 프로세스에서 시간·메모리 제한 적용 |
| `page.extract()`, `page.get_text(format)` | 구조화된 블록 또는 `text`·`markdown`·`dict`·`words`·`blocks` |
| `page.find_tables()` | 표 본문·셀 좌표·`row_span`·`column_span` |
| `page.get_pixmap(dpi=...)` | 페이지 렌더링과 이미지 저장 |
| `doc.metadata`, `doc.get_toc()` | 메타데이터와 목차 |
| `result.to_dict()`, `result.to_json()` | 추출 결과 직렬화 |
| `block.reading_order`, `.reading_zone_path`, `.rect`, `.source` | 읽기 순번·구역 경로·원본 좌표·native/OCR 출처 |

블록 배열은 출력 순서입니다. `reading_order`·`reading_zone_path`는 THR 적용 시 채워집니다.

## 지원 범위

- 읽기 순서와 OCR 정확도는 문서 품질·레이아웃에 따라 달라집니다. 손글씨·심한 훼손·자유 배치의 완전한 인식을 보장하지 않습니다.
- OCR이 실패하거나 처리 한도를 넘으면 진단 경고를 반환합니다. 중요한 추출 작업은 `page.diagnostics.warnings`를 확인하세요.
- `isolated=True`의 기본 한도는 60초·512 MiB입니다. 프로세스·자원 격리이며 파일·네트워크 권한을 제한하는 OS 샌드박스는 아닙니다.

정답이 있는 합성 PDF 29개 × 3회에서 본문·문장부호·단어 공백이 일치했고, 읽기 순서 932개 항목·좌표 배치 81개 사례를 통과했습니다. 이 수치는 임의 실문서의 정확도를 뜻하지 않습니다. [정확도 측정 범위](docs/ocr-quality.md) · [회귀 원자료](docs/self-audit-0.5.0.json) · [pip OCR 검증](docs/pip-ocr-installation.md)

## 문서와 라이선스

[설치·사용 안내](docs/guide.md) · [OCR·THR·격리](docs/ocr-and-isolation.md) · [실제 문서와 측정 조건](docs/real-document-examples.md) · [벤치마크](docs/benchmarks.md) · [변경 내역](CHANGELOG.md)

자체 코드는 [Apache-2.0](LICENSE)입니다. PDFium·Pillow·Tesseract 등 구성 요소와 예시 문서의 출처·재배포 조건은 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)를 확인하세요.
