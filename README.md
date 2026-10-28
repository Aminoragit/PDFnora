<div align="center">

# sailing_pdf

**PDF 텍스트·표·이미지·OCR을 사람의 읽기 순서로 추출하는 로컬 Python 라이브러리**

[![CI](https://github.com/Aminoragit/sailing_pdf/actions/workflows/ci.yml/badge.svg)](https://github.com/Aminoragit/sailing_pdf/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/python-3.10%2B-3776AB?logo=python&logoColor=white)](pyproject.toml)
[![Version](https://img.shields.io/badge/version-0.4.2-2563eb)](CHANGELOG.md)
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

| 항목 | sailing_pdf 0.4.2 | PyMuPDF |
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

## 실제 한글 업무 문서: 읽기 순서

[국토연구원 「2025년 5월 부동산시장 소비자 심리조사」](https://www.krihs.re.kr/boardDownload.es?bid=0054&list_no=397693&seq=2)의 <strong>PDF 7쪽(인쇄 13–14쪽)</strong>입니다. 작은 한글 본문·번호 제목·각주·점선 표가 있는 두 면을 **왼쪽 끝까지 읽고 오른쪽으로 이동**합니다. 기본 추출 1쪽 **0.020초**.

<a href="docs/assets/real/korean-order-path.png"><img src="docs/assets/real/korean-order-path.png" width="900" alt="실제 추출 순서를 1–9번과 화살표로 표시. 왼쪽 조사 방법부터 추정과 각주를 완료하고 오른쪽 문장, 지수 단계 표, 유의사항으로 이동"></a>

번호는 **연속된 출력 블록을 묶은 순서**입니다. 이미지를 클릭하면 확대됩니다. 이 예시는 native 좌표 분석(`paper-columnfix`)이며, OCR·THR의 실제 결과는 아래와 같습니다. [주석 없는 원본 이미지](docs/assets/real/korean-order.png) · [추출된 1쪽 전문](docs/assets/real/korean-order.md) · [블록·순서·좌표 원자료](docs/assets/real/results.json)

## True Human Reading: 실제 문서의 OCR 경로

같은 한글 보고서와 [IRS W-9 안내서](https://www.irs.gov/pub/irs-pdf/fw9.pdf)에 `ocr="force"`를 적용해 **텍스트 층 대신 페이지 픽셀을 인식**했습니다. 실제 `reading_order`·`reading_zone_path`·좌표로 생성한 그림이며, 안구를 측정한 자료는 아닙니다.

| 한글 보고서 원본 · PDF 7쪽 | 실제 OCR+THR 경로 · 한 쪽 **2.616초** |
| --- | --- |
| <a href="docs/assets/real/korean-thr.png"><img src="docs/assets/real/korean-thr.png" width="420" alt="국토연구원 한글 보고서의 작은 글자, 각주, 표가 포함된 실제 원본"></a> | <a href="docs/assets/real/korean-thr-path.png"><img src="docs/assets/real/korean-thr-path.png" width="420" alt="0.4.2의 실제 OCR·THR 경로. 왼쪽 열을 마친 후 오른쪽 열로 이동하고 표 전체를 유의사항 제목보다 먼저 출력"></a> |

**0.4.2에서 개선:** 한글 표의 `구분`·`지수`·등급 라벨과 타자기의 `forces`·`equation:`을 원본 픽셀에서 복원했습니다. 한글 OCR 표 **10행 × 3열 전체**, 두 타자기 오독을 포함한 **문단 전체**가 참조와 일치합니다. 기존 표의 순서·중복 수정도 유지합니다. [실제 W-9 THR 경로](docs/assets/real/w9-thr-path.png) · [한글 OCR 전문](docs/assets/real/korean-thr.md) · [라벨·타자기 수정 전후](docs/ocr-label-repair.md)

| 발견한 문제 | 0.4.0 | 0.4.1 재검사 |
| --- | --- | --- |
| 열린 테두리의 한글 음영 표 5개 | 행 이름·증감 **30셀**이 표 밖으로 빠짐 | **30셀 복구**, 5개 표의 전체 행렬 일치 |
| 숫자·영문 괄호 | `2338`, `《600001 Sampling)` | 픽셀 재인식으로 `2,338`, `(Random Sampling)` |
| OCR 표와 다음 제목 | 제목 뒤에 표 숫자 열 출력 | **표 전체 → 다음 제목**, 원래 단어 한 번씩 배치 |
| W-9 설명과 입력 칸 | 설명 문장 사이에 입력 라벨 혼입 | **설명 완료 → 입력 라벨** 순서; 단어 API도 동일하게 적용 |

| 남았던 오독 | 0.4.1 | 0.4.2 재검사 |
| --- | --- | --- |
| 한글 표 머리글·등급 | `7 분`, `스 지1 수`, `단계`, `강보합 그` 등 | `구분`, `지수`, `1단계`, `강보합`. **표 전체 일치·머리글 병합 유지** |
| 낡은 타자기 | `torces`, `equatio:` | `forces`, `equation:`. **해당 문단 전체 일치·단어 순서 유지** |

## 실제 PDF 부분 이미지와 추출 결과

<table>
<thead><tr><th width="50%">원본 부분 이미지</th><th width="50%">sailing_pdf의 실제 출력·검증 범위</th></tr></thead>
<tbody>
<tr><td width="50%"><strong>한글 보고서 · PDF 7쪽 · 1쪽 0.023초</strong><br><a href="docs/assets/real/korean-native.png"><img src="docs/assets/real/korean-native.png" width="470" alt="국토연구원 원본의 6. 조사 방법과 7. 표본수"></a></td><td width="50%"><code>6. 조사 방법</code><br>훈련된 조사원을 통한 전화조사<br><br><code>7. 표본수</code><br>전국 152개 기초자치단체의 지역거주가구 6,680인, 중개업소 2,338개소<br><br>표시한 발췌 본문은 원문과 일치합니다.</td></tr>
<tr><td width="50%"><strong>한글 음영 표 복구 · PDF 1쪽 · 1쪽 0.046초</strong><br><a href="docs/assets/real/korean-open-table.png"><img src="docs/assets/real/korean-open-table.png" width="470" alt="수정한 실제 음영 표: 전 국, 수 도 권, 비수도권 행 이름과 오른쪽 변화폭 열"></a></td><td width="50%"><code>전 국 … +2.0p</code><br><code>수 도 권 … +2.6p</code><br><code>비수도권 … +1.2p</code><br><br>빠졌던 양끝 셀을 복구했습니다. 같은 형태의 <strong>5개 표 전체 행렬 일치</strong>. 줄임표는 가운데 열 생략 표시이며 <a href="docs/assets/real/korean-open-table.md">실제 전체 출력</a>을 확인할 수 있습니다.</td></tr>
<tr><td width="50%"><strong>한글 병합 표 · PDF 1쪽 · 1쪽 0.045초</strong><br><a href="docs/assets/real/korean-table.png"><img src="docs/assets/real/korean-table.png" width="470" alt="주요 상승지역과 하락지역의 병합 머리글, 서울·부산·경북과 세종·인천·충북의 증감 수치"></a></td><td width="50%"><code>서울 &#124; +5.2p &#124; 세종 &#124; -11.4p</code><br><code>부산 &#124; +3.9p &#124; 인천 &#124; -3.4p</code><br><code>경북 &#124; +3.9p &#124; 충북 &#124; -2.4p</code><br><br>선택한 표의 <strong>4행 × 4열 전체 일치</strong>, 머리글 두 셀의 <code>column_span=2</code> 확인.</td></tr>
<tr><td width="50%"><strong>한글 OCR 표 라벨 · PDF 7쪽 · 강제 OCR 1쪽 2.651초</strong><br><a href="docs/assets/real/korean-ocr-table.png"><img src="docs/assets/real/korean-ocr-table.png" width="470" alt="구분과 지수 머리글, 하강·보합·상승 국면의 등급과 수치가 있는 실제 점선 표"></a></td><td width="50%"><code>구분 / 지수</code><br>하강 국면: <code>3단계 → 2단계 → 1단계</code><br>보합 국면: <code>약보합 → 보합 → 강보합</code><br>상승 국면: <code>1단계 → 2단계 → 3단계</code><br><br><strong>10행 × 3열 전체 일치</strong>. 숫자 범위와 머리글 병합도 확인했습니다. <a href="docs/assets/real/korean-ocr-table.md">실제 출력</a>.</td></tr>
<tr><td width="50%"><strong>1973년 NBS 타자기 오독 복구 · PDF 7쪽 · 강제 OCR 1쪽 1.600초</strong><br><a href="docs/assets/real/archive-typewriter.png"><img src="docs/assets/real/archive-typewriter.png" width="470" alt="forces at work와 elements in the equation 문장이 있는 실제 타자기 문단"></a></td><td width="50%"><code>forces at work</code><br><code>elements in the equation: some highly</code><br><br>기존 <code>torces</code>·<code>equatio:</code>를 복원했습니다. 두 단어를 포함한 <strong>문단 전체가 문장부호·순서까지 일치</strong>합니다. <a href="docs/assets/real/archive-typewriter.md">실제 출력</a>.</td></tr>
</tbody>
</table>

## 문서별 처리 시간

| 문서·방식 | 실제 처리 범위 | 총시간 | 처리한 1쪽당 평균 |
| --- | --- | ---: | ---: |
| 국토연구원 한글 보고서 · 기본 추출 | **전체 13쪽** | **1.055초** | **0.081초** |
| IRS W-9 · 기본 추출 | **전체 6쪽** | **0.084초** | **0.014초** |
| NBSIR 73-218 · 기본 추출(기존 OCR 텍스트 포함) | **전체 46쪽** | **2.608초** | **0.057초** |
| 국토연구원 · OCR+THR | PDF 7쪽 **한 쪽만** | **2.616초** | **2.616초** |
| IRS W-9 · OCR+THR | PDF 2쪽 **한 쪽만** | **4.435초** | **4.435초** |
| NBSIR 73-218 · OCR+THR | PDF 7쪽 **한 쪽만** | **1.675초** | **1.675초** |

2026-10-28, Windows x64·Python 3.15·Tesseract 5.4.0. **각 3회 중앙값**, PDF 열기·추출·OCR 내부 렌더링·인식·보정·읽기 순서 포함. import·다운로드·README 이미지 생성은 제외. 기본 추출과 강제 OCR은 별도 측정이며 전체 문서의 무오류를 뜻하지 않습니다. [전체 측정값·조건](docs/assets/real/results.json) · [출처·이용 조건·재현](docs/real-document-examples.md)

## 설치

Python 3.10 이상. GitHub `main`의 0.4.2를 설치합니다.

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
| 회귀 테스트 | 전체 **227개** 통과 |
| 실문서 | 위 **3개 문서·13개 작업**의 처리 범위·시간·수정 전후 결과를 공개 |

합성 회귀 문서의 본문 일치 수치는 실문서 정확도와 구분합니다. [0.4.2 회귀 원자료](docs/self-audit-0.4.2.json) · [조건·과거 측정](docs/ocr-quality.md) · [실문서 오독 수정 검증](docs/ocr-label-repair.md)

## 문서

[API·설치](docs/guide.md) · [실문서 예시·시간·오류](docs/real-document-examples.md) · [OCR·THR·격리](docs/ocr-and-isolation.md) · [검증 보고서](docs/ocr-quality.md) · [벤치마크](docs/benchmarks.md) · [엔진 빌드](pdfium/README.md) · [변경 내역](CHANGELOG.md)

[Apache-2.0](LICENSE). 제3자 라이선스와 재배포 고지는 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)를 따릅니다.
