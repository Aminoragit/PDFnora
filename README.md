<div align="center">

# ⛵ sailing_pdf

<img src="docs/assets/readme-hero.webp" width="960" alt="sailing_pdf: PDF의 본문과 표를 읽기 순서에 따라 구조화하는 로컬 Python 라이브러리">

### PDF를 사람이 읽는 순서 그대로, Markdown과 JSON으로

본문 · 표(병합 셀 포함) · 이미지 · 스캔 OCR을 **로컬 CPU 하나로** 추출하는 Python 라이브러리

[![Python](https://img.shields.io/badge/Python-3.10–3.15-3776AB?logo=python&logoColor=white)](pyproject.toml)
[![Version](https://img.shields.io/badge/version-0.5.0-2563eb)](CHANGELOG.md)
[![License](https://img.shields.io/badge/license-Apache--2.0-blue)](LICENSE)
[![Platform](https://img.shields.io/badge/platform-Windows%20%7C%20Linux%20%7C%20macOS-555)](docs/guide.md#설치)
[![OCR](https://img.shields.io/badge/OCR-한국어%20%2B%20English%20내장-16a34a)](docs/ocr-and-isolation.md)
[![Offline](https://img.shields.io/badge/GPU·LLM·API-불필요-f59e0b)](#-특징)

**한국어** · [English](README.en.md) · [简体中文](README.zh-CN.md) · [日本語](README.ja.md)

[30초 시작](#-30초-시작) ·
[사용 예시](#-사용-예시) ·
[실제 문서 결과](#real-docs) ·
[속도](#-속도) ·
[비교](#-다른-라이브러리와의-차이) ·
[API](#-api-한눈에-보기)

</div>

---

## ✨ 특징

<table>
<tr>
<td width="33%" align="center" valign="top"><a href="#-읽기-순서-true-human-reading"><img src="docs/assets/readme-reading.webp" width="300" alt="읽기 순서 개념도: 왼쪽 열을 완료한 뒤 오른쪽 열로 이어지는 경로"></a><br><strong>📖 읽기 순서</strong><br><sub>다단 본문 · 제목 · 각주 · 표를<br>사람이 읽는 순서로 정렬</sub></td>
<td width="33%" align="center" valign="top"><a href="#3-스캔-pdf-ocr"><img src="docs/assets/readme-ocr.webp" width="300" alt="로컬 OCR 개념도: 스캔의 원래 픽셀을 살펴 글자를 인식"></a><br><strong>🔍 내장 OCR</strong><br><sub>한국어 · 영어 엔진과 언어 데이터가<br>pip 설치에 포함, 오프라인 동작</sub></td>
<td width="33%" align="center" valign="top"><a href="#2-표-셀과-병합-정보"><img src="docs/assets/readme-data.webp" width="300" alt="구조화 출력 개념도: PDF 본문과 병합 표를 데이터로 변환"></a><br><strong>🧩 구조화 출력</strong><br><sub>Markdown · JSON · 셀 병합 ·<br>원본 좌표 · 임베디드 이미지</sub></td>
</tr>
</table>

- ⚡ **표가 있는 문서에서 빠름** — 공개 문서 12건, 텍스트 + 표 추출에서 PyMuPDF 대비 **6.5배** (OCR 끔, [조건과 지는 경우](#-속도))
- 🛡️ **서버에 안전하게** — `isolated=True` 한 줄로 PDF 열기부터 별도 프로세스에서 **시간·메모리 한도** 적용
- 🔒 **완전 로컬** — 네트워크·외부 API·LLM 호출 없음, 오류 메시지에 문서 내용·경로를 넣지 않음
- ⚖️ **Apache-2.0** — 상용 제품에 그대로 사용 가능 (PyMuPDF는 AGPL/상용)

> [!TIP]
> **RAG·검색 파이프라인**에 PDF를 넣기 전, 다단 문서가 뒤섞이거나 표가 한 줄로 뭉개지는 문제를 겪었다면 바로 그 문제를 위한 라이브러리입니다.

## 🚀 30초 시작

**1. 설치** — CPython 3.10–3.15, 한국어·영어 OCR 포함 ([지원 플랫폼](docs/guide.md#설치))

```bash
python -m pip install "git+https://github.com/Aminoragit/sailing_pdf.git@main"
```

<sub>아직 PyPI에는 공개하지 않았습니다. 플랫폼별 wheel은 [GitHub 릴리스](https://github.com/Aminoragit/sailing_pdf/releases)에서 받을 수 있습니다.</sub>

**2. 추출** — 저장소의 [`examples/report.pdf`](examples/report.pdf)(2단 본문 + 병합 머리글 표)로 바로 해 볼 수 있습니다.

```python
import sailing_pdf

result = sailing_pdf.extract("examples/report.pdf")
print(result.markdown)
```

**3. 결과** — 아래 출력은 위 코드를 0.5.0에서 실제로 실행한 결과입니다.

<table>
<tr><th width="46%">📄 입력 PDF</th><th width="54%">📝 <code>result.markdown</code></th></tr>
<tr>
<td valign="top"><img src="docs/assets/readme-demo-page.png" alt="2단 본문과 2025·2026 병합 머리글이 있는 분기 매출 표가 있는 예시 PDF"></td>
<td valign="top">

```text
Quarterly Sales Report

Sales grew in every region this quarter.
The north led with strong retail demand,
… Staffing matched the seasonal forecast.

Next quarter focuses on the south region.
… Guidance is unchanged for the year.

<table>
<tr><td>Region</td><td colspan="2">2025</td>
    <td colspan="2">2026</td></tr>
<tr><td></td><td>Q1</td><td>Q2</td>
    <td>Q1</td><td>Q2</td></tr>
<tr><td>North</td><td>120</td><td>135</td>
    <td>150</td><td>171</td></tr>
…
</table>
```

</td>
</tr>
</table>

✅ 왼쪽 열을 **끝까지 읽은 뒤** 오른쪽 열로 이동합니다 (줄 단위로 섞이지 않음)<br>
✅ `2025`·`2026` 머리글이 두 열에 걸친 **병합 셀**(`colspan="2"`)로 유지됩니다<br>
✅ 페이지는 `two_column`, 신뢰도 `0.98`로 진단됩니다 (`result.pages[0].diagnostics`)

<sub>화면에 맞게 줄바꿈·생략(`…`)했습니다. 실제 출력에서 각 문단은 한 줄로 이어집니다.</sub>

## 📚 사용 예시

모든 예시는 `import sailing_pdf`를 전제로 합니다. 쪽 인덱스 `doc[i]`는 **0부터**, 결과의 `page.number`는 **1부터** 셉니다.

### 1. 문서 전체 → Markdown · 텍스트 · JSON

```python
result = sailing_pdf.extract("report.pdf")

result.markdown       # 표는 Markdown/HTML 표로, 이미지는 링크로
result.text           # 순수 텍스트 (읽기 순서)
result.to_json()      # 블록 · 좌표 · 셀 · 진단을 담은 JSON 문자열
```

<details>
<summary><b>JSON 구조 보기</b></summary>

```text
DocumentResult  dpi · engine · engine_version · schema_version · layout_version
└─ pages[]      number · width · height · width_px · height_px · rotation
                title · image_path · diagnostics
   └─ blocks[]  type · content · markdown · rect · bbox · rows · cells
                reading_order · reading_zone_path · source · image_path
```

`type`은 `text`·`table`·`image`, `source`는 텍스트 층에서 읽었으면 `native`, OCR이면 `ocr`입니다.

</details>

### 2. 표: 셀과 병합 정보

```python
with sailing_pdf.open("examples/report.pdf") as doc:
    for table in doc[0].find_tables():
        print(table.rows)                    # 셀 텍스트 격자
        for cell in table.cells:
            if cell.column_span > 1:
                print(cell.text, cell.row, cell.column, cell.column_span)
```

```text
(('Region', '2025', '', '2026', ''), ('', 'Q1', 'Q2', 'Q1', 'Q2'), ('North', '120', '135', '150', '171'), ...)
2025 0 1 2
2026 0 3 2
```

병합 셀은 `rows`에서 첫 위치에만 텍스트가 있고 나머지는 `""`입니다. `table.markdown`·`table.bbox`(원본 좌표)도 제공합니다.

### 3. 스캔 PDF (OCR)

```python
from sailing_pdf import Settings

# 기본값 ocr="auto": 텍스트 층이 없는 이미지 위주의 쪽만 인식
result = sailing_pdf.extract("scan.pdf")

# 텍스트 층이 깨진 문서는 쪽 전체를 다시 인식
result = sailing_pdf.extract("scan.pdf", settings=Settings(ocr="force"))

for page in result.pages:
    print(page.number, page.diagnostics.warnings)  # ('ocr_applied', ...) 같은 진단 코드
```

언어 기본값은 `kor+eng`이며 `Settings(ocr_languages=...)`·`tessdata_dir`로 바꿀 수 있습니다. `ocr="off"`는 OCR을 끕니다. [OCR 설정 상세](docs/ocr-and-isolation.md)

### 4. 블록 · 좌표 · 읽기 순서

```python
with sailing_pdf.open("examples/report.pdf") as doc:
    for block in doc[0].extract().blocks:
        r = block.rect                                   # Box(x0, y0, x1, y1), 단위 pt
        print(block.type, round(r.x0), round(r.y0), round(r.x1), round(r.y1),
              block.content.splitlines()[0][:30])
```

```text
text 60 54 255 74 Quarterly Sales Report
text 60 100 262 208 Sales grew in every region thi
text 320 100 530 208 Next quarter focuses on the so
table 60 300 540 410 Region | 2025 | 2026
```

`blocks`는 **출력 순서 그대로** 정렬되어 있습니다. `rect`는 DPI와 무관한 페이지 좌표(pt, 왼쪽 위 기준)라 원문 하이라이트·출처 표시에 바로 쓸 수 있습니다. `block.source`는 `native`/`ocr`이며, [THR](#-읽기-순서-true-human-reading)(True Human Reading, 구역 단위 읽기 순서)이 적용된 쪽에서는 `reading_order`·`reading_zone_path`도 채워집니다.

### 5. 서버에서 신뢰할 수 없는 PDF 처리

```python
from sailing_pdf import Settings

limits = Settings(isolation_timeout=30, isolation_memory_mb=512)

try:
    result = sailing_pdf.extract(upload_bytes, isolated=True, settings=limits)
except Exception as error:
    print("추출 실패:", error)   # 예: isolation_timeout, pdf_password_required
```

- 경로 대신 **`bytes`나 바이너리 스트림**도 받습니다.
- 오류 메시지는 `pdf_not_found` 같은 **짧은 코드**뿐이라 그대로 로그·API 응답에 써도 문서 내용이 새지 않습니다.
- 격리는 크래시·시간·메모리 제한이며 파일·네트워크 권한을 막는 OS 샌드박스는 아닙니다. [격리 상세](docs/ocr-and-isolation.md)

### 6. 파일로 내보내기 · 병렬 처리

```python
sailing_pdf.extract("report.pdf", "output", workers=4)   # 새 디렉터리 또는 빈 디렉터리
```

```text
output/
├── document.md          # 본문 · 표 · 이미지 링크
├── document.json        # 블록 · 좌표 · 셀 · 진단
├── page-0001.png        # 페이지 렌더링
└── image-<sha256>.*     # 임베디드 이미지 원본
```

텍스트만 빠르게 필요하면 `tables=False`, 이미지가 필요 없으면 `render_pages=False, extract_images=False`를 주세요.

### 7. 명령줄 (CLI)

```bash
sailing-pdf report.pdf                        # Markdown을 표준 출력으로
sailing-pdf report.pdf --format json          # JSON
sailing-pdf scan.pdf --ocr force -o output    # 강제 OCR + 파일 내보내기
sailing-pdf upload.pdf --isolated --timeout 30 --memory-mb 512
```

종료 코드는 성공 `0`, 추출 실패 `1`, 잘못된 사용 `2`입니다. 비밀번호는 명령줄 인자로 받지 않습니다. 전체 옵션은 `sailing-pdf --help`.

<details>
<summary><b>그 밖의 API: 텍스트 형식 · 렌더링 · 메타데이터</b></summary>

```python
with sailing_pdf.open("report.pdf", password="") as doc:
    page = doc[0]
    page.get_text()               # "text" (기본), "markdown", "dict", "words", "blocks"
    page.get_text("words")[:1]    # [(x0, y0, x1, y1, 'Quarterly', block, line, word)]

    with page.get_pixmap(dpi=144) as pix:
        pix.save("page.png")      # 또는 pix.to_pil(), pix.tobytes("png")

    doc.page_count, doc.metadata, doc.get_toc()

sailing_pdf.engine_info()         # 내장 엔진·C 코어 사용 여부 (배포 점검용)
```

PyMuPDF에 익숙하다면 `open`·`doc[i]`·`get_text`·`find_tables`·`get_pixmap`이 같은 이름이라 옮겨 오기 쉽습니다. [전체 사용 안내](docs/guide.md)

</details>

<a id="real-docs"></a>

## 📑 실제 문서 결과

공개된 실제 PDF의 일부와 sailing_pdf의 출력입니다. 이미지를 누르면 원본 크기로, **전체 출력** 링크로 Markdown 전문을 볼 수 있습니다.

<table>
<thead><tr><th width="50%">원본 PDF의 부분 이미지</th><th width="50%">sailing_pdf 출력</th></tr></thead>
<tbody>
<tr><td><strong>한글 음영 표</strong> · 1쪽 추출 <strong>0.046초</strong><br><a href="docs/assets/real/korean-open-table.png"><img src="docs/assets/real/korean-open-table.png" width="470" alt="전국·수도권·비수도권의 전월과 당월 지수, 오른쪽 변화폭이 있는 실제 음영 표"></a></td><td><code>전 국: 102.7 → 104.7 · +2.0p</code><br><code>수 도 권: 105.9 → 108.5 · +2.6p</code><br><code>비수도권: 99.1 → 100.3 · +1.2p</code><br><br>지역·월별 지수·국면·변화폭을 셀 단위로 반환합니다. <a href="docs/assets/real/korean-open-table.md">전체 출력</a></td></tr>
<tr><td><strong>병합 머리글과 숫자 열</strong> · 1쪽 추출 <strong>0.045초</strong><br><a href="docs/assets/real/korean-table.png"><img src="docs/assets/real/korean-table.png" width="470" alt="주요 상승지역·하락지역의 두 열 병합 머리글과 지역별 변화폭"></a></td><td><code>서울 &#124; +5.2p &#124; 세종 &#124; -11.4p</code><br><code>부산 &#124; +3.9p &#124; 인천 &#124; -3.4p</code><br><code>경북 &#124; +3.9p &#124; 충북 &#124; -2.4p</code><br><br>4행 × 4열 본문과 머리글의 <code>column_span=2</code>. <a href="docs/assets/real/korean-table.md">전체 출력</a></td></tr>
<tr><td><strong>한글 점선 표 (강제 OCR)</strong> · 1쪽 <strong>2.651초</strong><br><a href="docs/assets/real/korean-ocr-table.png"><img src="docs/assets/real/korean-ocr-table.png" width="470" alt="구분·지수 머리글, 국면별 등급과 수치가 있는 한글 점선 표"></a></td><td><code>구분 / 지수</code><br>하강 국면: <code>3단계 → 2단계 → 1단계</code><br>보합 국면: <code>약보합 → 보합 → 강보합</code><br>상승 국면: <code>1단계 → 2단계 → 3단계</code><br><br>10행 × 3열과 머리글 병합 정보. <a href="docs/assets/real/korean-ocr-table.md">전체 출력</a></td></tr>
<tr><td><strong>IRS W-9 양식</strong> · 1쪽 추출 <strong>0.030초</strong><br><a href="docs/assets/real/w9-form.png"><img src="docs/assets/real/w9-form.png" width="470" alt="왼쪽 TIN 설명·주석과 오른쪽 SSN·EIN 입력 칸이 함께 있는 W-9 양식"></a></td><td><code>Part I Taxpayer Identification Number (TIN)</code><br>설명문 → 주석 → <code>Social security number</code> → <code>Employer identification number</code><br><br>설명문을 끝낸 뒤 옆 입력 칸의 라벨을 읽습니다. <a href="docs/assets/real/w9-form.md">전체 출력</a></td></tr>
<tr><td><strong>1973년 타자기 스캔 (강제 OCR)</strong> · 1쪽 <strong>1.600초</strong><br><a href="docs/assets/real/archive-typewriter.png"><img src="docs/assets/real/archive-typewriter.png" width="470" alt="누런 종이의 타자기 문단: forces at work와 elements in the equation 문장"></a></td><td><code>forces at work during the 60's</code><br><br><code>three key elements in the equation: some highly visible environmental mishaps</code><br><br>문장부호와 문장 순서를 유지합니다. <a href="docs/assets/real/archive-typewriter.md">전체 출력</a></td></tr>
</tbody>
</table>

<sub>시간은 보이는 부분이 아닌 <b>해당 PDF 한 쪽 전체</b>의 추출 시간입니다(0.4.2, Windows x64, Python 3.15, 새 프로세스 3회 중앙값). 출처: 국토연구원 보고서, 미국 IRS Form W-9, NBSIR 73-218 (Republished courtesy of the National Institute of Standards and Technology). <a href="docs/real-document-examples.md">출처·이용 조건·측정 원자료</a></sub>

### 📖 읽기 순서: True Human Reading

먼저 큰 구역을 나누고 **한 구역의 본문·표를 끝낸 뒤 다음 구역으로** 이동합니다. 아래 한글 보고서는 왼쪽 본문과 각주를 완료하고 오른쪽 문장·표·유의사항으로 이어집니다.

<a href="docs/assets/real/korean-thr-path.png"><img src="docs/assets/real/korean-thr-path.png" width="960" alt="실제 OCR·THR 출력의 1–9번 순서: 왼쪽 조사 방법·표본수·추출방법·모집단·추정과 각주, 오른쪽 이어지는 문장·지수 단계·표·유의사항"></a>

<sub>국토연구원 「2025년 5월 부동산시장 소비자 심리조사」 7쪽, 강제 OCR 2.616초. 번호와 화살표는 실제 출력 블록의 순서·좌표로 그렸습니다(연속 블록은 묶음). <a href="docs/assets/real/korean-thr.md">Markdown 출력</a> · <a href="docs/assets/real/w9-thr-path.png">W-9 OCR 경로</a></sub>

## ⚡ 속도

> [!NOTE]
> 결과는 문서 묶음과 조건에 따라 달라지므로 **이기는 경우와 지는 경우를 모두** 적습니다.

**공개 문서 12건** · 0.5.0 릴리스 직전 소스 · 내장 엔진 + C 코어 · Windows · Python 3.15 · `workers=1` · OCR 끔 · 문서별 새 프로세스 3회 중앙값의 합 · 다른 작업과 함께 쓰던 PC(측정 중 CPU 부하 중앙값 31%) ([2026-11-11 성능 감사](docs/performance-audit-2026-11-11.md))

| 작업 | PyMuPDF 1.28.2 | sailing_pdf | 결과 |
| --- | ---: | ---: | --- |
| 텍스트 + 표 — `get_text("blocks")` + `find_tables()` / `extract()` | 71.1초 | **11.0초** | 🟢 sailing_pdf **6.5배** (문서별 2.9–9.6배, 기하평균 5.1배) |
| 페이지 PNG · 이미지 내보내기 (2건) | 14.0초 | **2.7초** | 🟢 sailing_pdf **5.3배** |
| 최대 메모리 (텍스트 + 표, 문서별 범위) | 56–382 MB | **37–74 MB** | 🟢 더 적음 |
| 텍스트만 — `get_text()` / `analyze_pdf` | **2.02초** | 7.15초 | 🔴 PyMuPDF **3.5배** (문서별 1.06–6.2배, 12건 모두) |
| 텍스트 + 표, 기본값 `ocr="auto"` | **71.1초** | 149.6초 | 🔴 이미지 위주 쪽을 OCR하므로 같은 조건 비교 아님 |

텍스트만 필요하고 읽기 순서가 중요하지 않다면 PyMuPDF가 더 빠릅니다(`analyze_pdf`는 읽기 순서 분석을 포함하고 PyMuPDF `get_text()`는 하지 않음). 기본 `ocr="auto"`는 스캔·이미지 쪽을 인식하는 만큼 시간이 늘어나므로, 텍스트 층만 필요하면 `Settings(ocr="off")`를 쓰세요. 위 측정 이후 결과를 바꾸지 않는 최적화로 `extract()`가 최대 42%, `analyze_pdf`가 최대 34% 더 빨라졌으며 12건 비교는 아직 다시 재지 않았습니다 ([변경 기록](docs/performance-changes-2026-11-11.md)).

<details>
<summary><b>비공개 문서 9건 (2026년 10월 · 0.2.0) · 8 workers 결과 포함</b></summary>

<p align="center">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/benchmark-dark.svg">
  <img src="docs/assets/benchmark-light.svg" width="680" alt="비공개 문서 9건(2026년 10월, 0.2.0)의 합계 시간: 텍스트 sailing_pdf 2.80초 대 PyMuPDF 5.06초, 텍스트와 표 18.4초 대 197.5초, 이미지 포함 내보내기 79.0초 대 288.8초">
</picture>
</p>

| 작업 (공공 문서 9건 · 1,987쪽) | PyMuPDF | sailing_pdf | sailing_pdf · 8 workers |
| --- | ---: | ---: | ---: |
| 텍스트 추출 · 읽기 순서 (CPU 시간) | 5.06초 | **2.80초** | — |
| 텍스트 + 표 (경과 시간) | 197.5초 | **18.4초** | **8.5초** |
| 텍스트·표 + 페이지 PNG·이미지 내보내기 | 288.8초 | **79.0초** | **27.5초** |

텍스트만 추출에서 앞섰던 이 결과(1.8배)는 위 공개 문서 12건에서는 재현되지 않았습니다. 16 논리 코어, OCR 속도 비교 아님. [측정 방법 · 문서별 결과](docs/benchmarks.md)

</details>

<details>
<summary><b>실제 문서 전체 처리 시간 (기본 자동 추출 vs 강제 OCR)</b></summary>

0.4.2 · Windows x64 · Python 3.15 · Tesseract 5.4.0, 새 프로세스 3회 중앙값. import·다운로드는 제외.

| 문서 | 방식 | 처리 범위 | 총시간 | 쪽당 |
| --- | --- | --- | ---: | ---: |
| 국토연구원 한글 보고서 | 기본 자동 추출 | 전체 13쪽 | **1.055초** | 0.081초 |
| IRS W-9 | 기본 자동 추출 | 전체 6쪽 | **0.084초** | 0.014초 |
| NBSIR 73-218 (스캔) | 기본 자동 추출 | 전체 46쪽 | **2.608초** | 0.057초 |
| 국토연구원 한글 보고서 | 강제 OCR + THR | 1쪽 | 2.616초 | 2.616초 |
| IRS W-9 | 강제 OCR + THR | 1쪽 | 4.435초 | 4.435초 |
| NBSIR 73-218 | 강제 OCR + THR | 1쪽 | 1.675초 | 1.675초 |

기본 자동 추출은 기존 텍스트 층을 활용하므로 모든 쪽을 새로 OCR한 시간이 아닙니다. [실행별 원자료](docs/assets/real/results.json)

</details>

## 🆚 다른 라이브러리와의 차이

| | **sailing_pdf** | [PyMuPDF](https://pymupdf.readthedocs.io/) | [pdfplumber](https://github.com/jsvine/pdfplumber) | [pypdf](https://pypdf.readthedocs.io/) | [Docling](https://github.com/docling-project/docling) |
| --- | :---: | :---: | :---: | :---: | :---: |
| 다단 읽기 순서 | ✅ | 🟡 정렬 옵션 | ❌ | ❌ | ✅ 모델 기반 |
| 표 추출 / 병합 셀 span | ✅ / ✅ | ✅ / 🟡 | ✅ / 🟡 | ❌ | ✅ / ✅ |
| 내장 OCR (pip만으로) | ✅ 한·영 | 🟡 외부 엔진 연동 | ❌ | ❌ | ✅ 모델 준비 필요 |
| 별도 프로세스 격리 + 메모리 한도 | ✅ | ❌ | ❌ | ❌ | ❌ |
| PDF 편집 · 병합 · 주석 | ❌ | ✅ | ❌ | ✅ | ❌ |
| PDF 외 문서 형식 | ❌ | 🟡 일부 | ❌ | ❌ | ✅ |
| GPU · 모델 다운로드 없이 | ✅ | ✅ | ✅ | ✅ | 🟡 |
| 라이선스 | Apache-2.0 | AGPL-3.0 / 상용 | MIT | BSD | MIT (모델 별도) |

<sub>각 라이브러리의 공식 문서 기준 기능 비교이며 속도 순위가 아닙니다. 🟡는 조건부·부분 지원입니다.</sub>

**이럴 때 sailing_pdf** — 보고서·논문·업무 양식을 RAG·검색용 Markdown/JSON으로 바꾸고, 서버에서 업로드 PDF를 안전하게 처리해야 할 때.<br>
**이럴 때 다른 도구** — PDF를 편집·병합해야 하면 PyMuPDF·pypdf, 문자·선 단위 디버깅은 pdfplumber, 여러 문서 형식을 함께 변환하려면 Docling.

## 🧭 API 한눈에 보기

| API | 용도 |
| --- | --- |
| `extract(source, output_dir=None, *, workers=1, tables=True, isolated=False, settings=None, ...)` | 문서 전체 추출 → `DocumentResult`, 선택적 파일 내보내기 |
| `extract_isolated(source, ...)` | `extract(..., isolated=True)`와 같음 |
| `open(source, *, password="", settings=None)` → `doc[i]` | 경로 · `bytes` · 바이너리 스트림으로 문서 열기 (PyMuPDF식 `stream=`·`filetype="pdf"`도 허용) |
| `page.extract()` | 한 쪽의 구조화 결과 → `PageResult` |
| `page.get_text(option)` | `"text"` · `"markdown"` · `"dict"` · `"words"` · `"blocks"` |
| `page.find_tables(strict=False)` | `Table`: `rows` · `cells` · `markdown` · `bbox` |
| `page.get_pixmap(dpi=96)` | 페이지 렌더링 → `.save()` · `.to_pil()` · `.tobytes()` |
| `doc.metadata` · `doc.get_toc()` · `doc.page_count` | 메타데이터 · 목차 · 쪽 수 |
| `analyze_pdf(source)` | 표 없이 텍스트 레이아웃만 (가장 가벼운 경로) |
| `result.to_dict()` · `result.to_json()` | 직렬화 |
| `Settings(ocr=..., ocr_languages=..., isolation_timeout=..., ...)` | OCR · 한도 · 격리 설정 |

전체 설정과 결과 필드는 [사용 안내](docs/guide.md)에 있습니다.

## 🚧 지원 범위와 한계

- 읽기 순서와 OCR 정확도는 문서 품질·레이아웃에 따라 다릅니다. 손글씨·심한 훼손·자유 배치 문서의 완전한 인식은 보장하지 않습니다.
- OCR이 실패하거나 OCR 처리 한도를 넘으면 **진단 경고**를 반환합니다. 중요한 작업은 `page.diagnostics.warnings`를 확인하세요. 문서 크기·픽셀 등 전체 한도를 넘으면 오류 코드로 실패합니다.
- PDF 편집·생성 기능은 없습니다. 추출 전용입니다.

정답이 있는 합성 PDF 29개 × 3회에서 본문·문장부호·단어 공백이 일치했고, 읽기 순서 932개 항목과 좌표 배치 81개 사례를 통과했습니다. 임의 실문서의 정확도를 뜻하지는 않습니다. [정확도 측정 범위](docs/ocr-quality.md) · [회귀 원자료](docs/self-audit-0.5.0.json)

## 📖 문서

| | |
| --- | --- |
| [사용 안내](docs/guide.md) | 설치 · 전체 API · 설정 · CLI |
| [OCR · THR · 격리](docs/ocr-and-isolation.md) | OCR 모드, 읽기 순서 전략, 격리 한도 |
| [실제 문서 예시](docs/real-document-examples.md) | 출처 · 측정 조건 · 원자료 |
| [벤치마크](docs/benchmarks.md) | 측정 방법과 전체 결과 |
| [변경 내역](CHANGELOG.md) | 버전별 변경 사항 |

## 🤝 기여 · 보안 제보

- 버그 제보와 기능 제안은 [Issues](https://github.com/Aminoragit/sailing_pdf/issues)로 보내 주세요. 가능하면 `sailing_pdf.engine_info()` 출력과 재현용 PDF(또는 재현 조건)를 함께 적어 주세요.
- 개발 환경과 테스트 실행 방법은 [사용 안내의 개발 절](docs/guide.md#개발)에 있습니다 (`pip install -e ".[test]"` 후 `pytest`).
- 악성 PDF로 인한 크래시·한도 우회 같은 **보안 문제는 재현 PDF나 세부 내용을 공개 Issue에 올리지 말고**, Issue에는 연락 요청만 남겨 주세요. 비공개 채널로 안내드립니다.

## 📄 라이선스

자체 코드는 [Apache-2.0](LICENSE)입니다. PDFium · Pillow · Tesseract 등 구성 요소와 예시 문서의 출처·재배포 조건은 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)를 확인하세요.

<div align="center"><sub>⛵ 사람이 실제로 읽는 PDF를 위해 만들었습니다.</sub></div>
