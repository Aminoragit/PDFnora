<div align="center">

# ⛵ sailing_pdf

<img src="docs/assets/readme-hero.webp" width="960" alt="sailing_pdf: PDF의 본문과 표를 읽기 순서에 따라 구조화하는 로컬 Python 라이브러리">

### PDF를 사람이 읽는 순서 그대로, Markdown과 JSON으로

본문 · 표(병합 셀 포함) · 이미지 · 스캔 OCR을 **로컬 CPU 하나로** 추출하고, 병합 · 주석 · 쪽 편집까지 하는 Python 라이브러리

[![Python](https://img.shields.io/badge/Python-3.10–3.15-3776AB?logo=python&logoColor=white)](pyproject.toml)
[![Version](https://img.shields.io/badge/version-0.5.0-2563eb)](CHANGELOG.md)
[![License](https://img.shields.io/badge/license-Apache--2.0-blue)](LICENSE)
[![Platform](https://img.shields.io/badge/platform-Windows%20%7C%20Linux%20%7C%20macOS-555)](docs/guide.md#설치)
[![OCR](https://img.shields.io/badge/OCR-한국어%20%2B%20English%20내장-16a34a)](docs/ocr-and-isolation.md)
[![Offline](https://img.shields.io/badge/GPU·LLM·API-불필요-f59e0b)](#-특징)

**한국어** · [English](README.en.md) · [简体中文](README.zh-CN.md) · [日本語](README.ja.md)

[30초 시작](#-30초-시작) ·
[사용 예시](#-사용-예시) ·
[편집](#8-편집--병합--주석) ·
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

- ⚡ **빠름** — 공개 문서 12건에서 텍스트 + 표 추출은 PyMuPDF 대비 **6.3배**, 같은 조건의 텍스트만 추출(`extract_text`)도 **1.6배** (OCR 끔, [조건과 지는 경우](#-속도))
- ✏️ **편집 · 병합 · 주석** — 쪽 추가·이동·삭제·회전, PDF 병합, 하이라이트·밑줄·도형·메모 주석, 텍스트·이미지 삽입. 추출 결과의 좌표를 그대로 씁니다 ([예시](#8-편집--병합--주석))
- 🛡️ **서버에 안전하게** — `isolated=True` 한 줄로 PDF 열기부터 별도 프로세스에서 **시간·메모리 한도** 적용
- 🔒 **완전 로컬** — 네트워크·외부 API·LLM 호출 없음, 오류 메시지에 문서 내용·경로를 넣지 않음
- ⚖️ **Apache-2.0** — 상용 제품에 그대로 사용 가능 (PyMuPDF는 AGPL/상용)

> [!TIP]
> **RAG·검색 파이프라인**에 PDF를 넣기 전, 다단 문서가 뒤섞이거나 표가 한 줄로 뭉개지는 문제를 겪었다면 바로 그 문제를 위한 라이브러리입니다.

## 🚀 30초 시작

**1. 설치** — CPython 3.10–3.15, 한국어·영어 OCR 포함 ([지원 플랫폼](docs/guide.md#설치))

```bash
python -m pip install "git+https://github.com/sailingstone-io/sailing_pdf.git@main"
```

<sub>PyPI에는 아직 공개하지 않았습니다. 플랫폼별 wheel은 [GitHub 릴리스](https://github.com/sailingstone-io/sailing_pdf/releases)에서 받을 수 있습니다.</sub>

**2. 추출** — 저장소의 [`examples/report.pdf`](examples/report.pdf)(2단 본문 + 병합 머리글 표)로 바로 해 볼 수 있습니다.

```python
import sailing_pdf

result = sailing_pdf.extract("examples/report.pdf")
print(result.markdown)
```

**3. 결과** — 위 코드를 실행한 `result.markdown` 전체입니다. 왼쪽 쪽 이미지의 모든 내용이 오른쪽 출력에 들어 있습니다.

<table>
<tr><th width="46%">📄 입력 PDF</th><th width="54%">📝 <code>result.markdown</code></th></tr>
<tr>
<td valign="top"><img src="docs/assets/readme-demo-page.png" alt="2단 본문과 2025·2026 병합 머리글이 있는 분기 매출 표가 있는 예시 PDF"></td>
<td valign="top">

Quarterly Sales Report

Sales grew in every region this quarter. The north led with strong retail demand, while online orders doubled year on year. Inventory stayed within planned levels. Returns fell for the third quarter in a row. Shipping costs were flat against last year. Staffing matched the seasonal forecast.

Next quarter focuses on the south region. Two new stores open in early spring. Marketing shifts toward mobile channels. The board approved the expansion budget. Supplier contracts renew in March. Hiring plans add twelve new roles. Guidance is unchanged for the year.

<table>
<tr><td>Region</td><td colspan="2">2025</td><td colspan="2">2026</td></tr>
<tr><td></td><td>Q1</td><td>Q2</td><td>Q1</td><td>Q2</td></tr>
<tr><td>North</td><td>120</td><td>135</td><td>150</td><td>171</td></tr>
<tr><td>South</td><td>98</td><td>101</td><td>110</td><td>118</td></tr>
<tr><td>Online</td><td>64</td><td>80</td><td>129</td><td>160</td></tr>
</table>

</td>
</tr>
</table>

<details>
<summary>Markdown 원문 (<code>print(result.markdown)</code> 출력)</summary>

```markdown
Quarterly Sales Report

Sales grew in every region this quarter. The north led with strong retail demand, while online orders doubled year on year. Inventory stayed within planned levels. Returns fell for the third quarter in a row. Shipping costs were flat against last year. Staffing matched the seasonal forecast.

Next quarter focuses on the south region. Two new stores open in early spring. Marketing shifts toward mobile channels. The board approved the expansion budget. Supplier contracts renew in March. Hiring plans add twelve new roles. Guidance is unchanged for the year.

<table>
<tr><td>Region</td><td colspan="2">2025</td><td colspan="2">2026</td></tr>
<tr><td></td><td>Q1</td><td>Q2</td><td>Q1</td><td>Q2</td></tr>
<tr><td>North</td><td>120</td><td>135</td><td>150</td><td>171</td></tr>
<tr><td>South</td><td>98</td><td>101</td><td>110</td><td>118</td></tr>
<tr><td>Online</td><td>64</td><td>80</td><td>129</td><td>160</td></tr>
</table>
```

</details>

✅ 왼쪽 열 7줄을 **한 문단으로 끝까지 읽은 뒤** 오른쪽 열 7줄로 이동합니다 (줄 단위로 섞이지 않음)<br>
✅ `2025`·`2026` 머리글이 두 열에 걸친 **병합 셀**(`colspan="2"`)로 유지되고, 표의 5행 × 5열이 모두 나옵니다<br>
✅ 페이지는 `two_column`, 신뢰도 `0.98`로 진단됩니다 (`result.pages[0].diagnostics`)

## 📚 사용 예시

모든 예시는 `import sailing_pdf`를 전제로 합니다. 쪽 인덱스 `doc[i]`는 **0부터**, 결과의 `page.number`는 **1부터** 셉니다. 출력이 있는 예시는 [`examples/report.pdf`](examples/report.pdf)로 실행한 실제 출력 전체입니다.

### 1. 문서 전체 → Markdown · 텍스트 · JSON

```python
result = sailing_pdf.extract("report.pdf")

result.markdown       # 표는 Markdown/HTML 표로, 이미지는 링크로
result.text           # 순수 텍스트 (읽기 순서)
result.to_json()      # 블록 · 좌표 · 셀 · 진단을 담은 JSON 문자열

sailing_pdf.extract_text("report.pdf")   # 쪽별 텍스트 목록, PDF 기록 순서 그대로 (가장 빠름)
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
        for row in table.rows:                  # 셀 텍스트 격자
            print(row)
        for cell in table.cells:
            if cell.column_span > 1:            # 병합 셀
                print(cell.text, cell.row, cell.column, cell.column_span)
```

```text
('Region', '2025', '', '2026', '')
('', 'Q1', 'Q2', 'Q1', 'Q2')
('North', '120', '135', '150', '171')
('South', '98', '101', '110', '118')
('Online', '64', '80', '129', '160')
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
    print(page.number, page.diagnostics.warnings)  # 진단 코드 튜플, 예: ('ocr_applied',)
```

언어 기본값은 `kor+eng`이며 `Settings(ocr_languages=...)`·`tessdata_dir`로 바꿀 수 있습니다. `ocr="off"`는 OCR을 끕니다. OCR 보조 프로세스는 인식 사이에 재사용되어 언어 모델을 매번 다시 읽지 않습니다. [OCR 설정 상세](docs/ocr-and-isolation.md)

### 4. 블록 · 좌표 · 읽기 순서

```python
with sailing_pdf.open("examples/report.pdf") as doc:
    for block in doc[0].extract().blocks:
        r = block.rect                                   # Box(x0, y0, x1, y1), 단위 pt
        print(block.type, round(r.x0), round(r.y0), round(r.x1), round(r.y1))
        print(block.content, end="\n\n")
```

```text
text 60 54 255 74
Quarterly Sales Report

text 60 100 262 208
Sales grew in every region this quarter. The north led with strong retail demand, while online orders doubled year on year. Inventory stayed within planned levels. Returns fell for the third quarter in a row. Shipping costs were flat against last year. Staffing matched the seasonal forecast.

text 320 100 530 208
Next quarter focuses on the south region. Two new stores open in early spring. Marketing shifts toward mobile channels. The board approved the expansion budget. Supplier contracts renew in March. Hiring plans add twelve new roles. Guidance is unchanged for the year.

table 60 300 540 410
Region | 2025 | 2026
 | Q1 | Q2 | Q1 | Q2
North | 120 | 135 | 150 | 171
South | 98 | 101 | 110 | 118
Online | 64 | 80 | 129 | 160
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

### 8. 편집 · 병합 · 주석

**주석과 텍스트 삽입** — 추출한 블록·단어의 좌표에 그대로 주석을 답니다.

```python
with sailing_pdf.open("examples/report.pdf") as doc:
    page = doc[0]
    blocks = page.extract().blocks
    page.add_highlight_annot(blocks[0].rect, content="제목 확인")     # 추출 좌표 그대로
    page.add_rect_annot(blocks[-1].rect, color=(0, 0, 1), width=2)    # 표 테두리
    words = [w[:4] for w in page.get_text("words") if w[4] in ("strong", "retail")]
    page.add_underline_annot(words, color=(1, 0, 0))                  # 단어 상자 여러 개
    page.add_text_annot((545, 60), "수치 재확인")                       # 메모
    page.insert_text((60, 450), "Reviewed: numbers match the ledger.", fontsize=13,
                     color=(0, 0.45, 0))
    doc.save("reviewed.pdf")                                          # 원본은 그대로
```

<img src="docs/assets/readme-edit.png" width="560" alt="위 코드로 저장한 reviewed.pdf: 제목 하이라이트, strong·retail 두 단어 밑줄, 표 테두리 파란 사각형, 오른쪽 위 메모 아이콘, 표 아래 녹색 삽입 문장">

<sub>위 코드로 저장한 `reviewed.pdf`를 다시 열어 렌더링한 화면입니다. 제목 하이라이트, 두 단어 밑줄, 표 테두리, 메모 아이콘, 녹색 삽입 문장이 모두 보입니다.</sub>

**기존 텍스트 교체와 삭제** — `pages=[0]`은 첫 쪽만 선택합니다. `pages`를 생략하면 모든 쪽에서 찾습니다.

```python
with sailing_pdf.open("examples/report.pdf") as doc:
    doc.replace_text("Quarterly Sales Report", "Quarterly Sales Review", pages=[0])
    doc[0].delete_text("strong ")
    doc.save("revised.pdf")
```

<img src="docs/assets/readme-text-edit.png" width="560" alt="저장한 revised.pdf 전체 쪽. 제목은 Quarterly Sales Review이고 본문에는 strong이 빠져 있습니다.">

**병합과 쪽 구성** — 다른 PDF를 붙이고 쪽을 옮기거나 회전합니다.

```python
with sailing_pdf.open("reviewed.pdf") as doc:
    doc.insert_pdf("examples/report.pdf")   # 병합: 다른 PDF의 쪽을 끝에 추가
    doc.new_page()                          # 빈 쪽을 끝에 추가
    doc.move_page(-1, 0)                    # 마지막 쪽(빈 쪽)을 맨 앞으로
    doc[2].set_rotation(90)                 # 병합한 쪽을 90도 회전
    for page in doc:
        first_line = page.get_text().partition("\n")[0] or "(빈 쪽)"
        print(page.number, page.rotation, [a.type for a in page.annots()], first_line)
    doc.save("merged.pdf")
```

```text
0 0 [] (빈 쪽)
1 0 ['highlight', 'square', 'underline', 'text'] Quarterly Sales Report
2 90 [] Quarterly Sales Report
```

| 작업 | API |
| --- | --- |
| 쪽 구성 | `doc.new_page()` · `delete_page(s)` · `move_page(pno, to)` · `page.set_rotation(90)` |
| 병합 | `doc.insert_pdf(source, from_page=, to_page=, start_at=)` — 경로 · `bytes` · `Document` |
| 주석 | `add_highlight_annot` · `add_underline_annot` · `add_strikeout_annot` · `add_squiggly_annot` · `add_rect_annot` · `add_circle_annot` · `add_ink_annot` · `add_text_annot` · `annots()` · `delete_annot(i)` |
| 내용 추가 | `page.insert_text(point, text, fontfile=...)` · `page.insert_image(rect, filename=...)` |
| 기존 텍스트 편집 | `page.search_for(text)` · `page.replace_text(old, new)` · `page.delete_text(target)` · `doc.replace_text(old, new, pages=...)` |
| 저장 | `doc.save(path, overwrite=False)` · `doc.tobytes()` |

좌표는 추출 결과와 같은 **화면 기준 pt(왼쪽 위 원점)** 단위이므로 `block.rect`·단어 상자를 그대로 넘기면 되고, 회전된 쪽에서도 같습니다. 주석에는 외형(appearance) 스트림을 함께 저장해 어느 뷰어에서나 보입니다. 한글처럼 Latin-1 밖의 글자를 넣을 때는 `fontfile=`에 TrueType/OpenType 글꼴을 지정합니다.

<details>
<summary><b>그 밖의 API: 텍스트 형식 · 렌더링 · 메타데이터</b></summary>

```python
with sailing_pdf.open("report.pdf", password="") as doc:
    page = doc[0]
    page.get_text()               # "text" (기본), "markdown", "dict", "words", "blocks", "raw"
    page.get_text("words")[:1]    # [(x0, y0, x1, y1, 'Quarterly', block, line, word)]

    with page.get_pixmap(dpi=144) as pix:
        pix.save("page.png")      # 또는 pix.to_pil(), pix.tobytes("png")

    doc.page_count, doc.metadata, doc.get_toc()

sailing_pdf.engine_info()         # 내장 엔진·C 코어 사용 여부 (배포 점검용)
```

PyMuPDF에 익숙하다면 `open`·`doc[i]`·`get_text`·`find_tables`·`get_pixmap`·`insert_pdf`·`add_*_annot`이 같은 이름이라 옮겨 오기 쉽습니다. [전체 사용 안내](docs/guide.md)

</details>

<a id="real-docs"></a>

## 📑 실제 문서 결과

공개된 실제 PDF의 일부 이미지와, **그 이미지에 보이는 모든 내용에 대한 sailing_pdf 출력 전체**입니다. 출력은 `page.extract()`가 만든 Markdown을 고치지 않고 그대로 옮겨 렌더링했습니다(병합 셀이 있는 표는 HTML 표). **Markdown 원문**을 펼치면 실제 문자열을, **쪽 전체 출력**에서 그 쪽의 전문을 볼 수 있습니다. 이미지를 누르면 원본 크기로 열립니다.

<table>
<tr><td>

**① 한글 음영 표** · 국토연구원 보고서 1쪽

<a href="docs/assets/real/korean-open-table.png"><img src="docs/assets/real/korean-open-table.png" width="760" alt="전국·수도권·비수도권의 전월과 당월 지수, 오른쪽 변화폭이 있는 실제 음영 표"></a>

</td></tr>
<tr><td>

**sailing_pdf 출력**

□ 부동산시장(주택+토지) 소비심리지수 ○ 전국 부동산시장소비자심리지수(104.7)는 전월대비 2.0p 상승, 보합국면 유지 - 수도권(108.5)은 전월대비 2.6p 상승, 보합국면 유지, 비수도권(100.3)은 전월대비 1.2p 상승, 보합국면 유지

<table>
<tr><td>지 역</td><td colspan="2">2025년 4월</td><td rowspan="4">⇨</td><td colspan="2">2025년 5월</td><td>전월대비 변화폭</td></tr>
<tr><td>전 국</td><td>102.7</td><td>보합국면</td><td>104.7</td><td>보합국면</td><td>+2.0p</td></tr>
<tr><td>수 도 권</td><td>105.9</td><td>보합국면</td><td>108.5</td><td>보합국면</td><td>+2.6p</td></tr>
<tr><td>비수도권</td><td>99.1</td><td>보합국면</td><td>100.3</td><td>보합국면</td><td>+1.2p</td></tr>
</table>

<details>
<summary>Markdown 원문</summary>

```markdown
□ 부동산시장(주택+토지) 소비심리지수 ○ 전국 부동산시장소비자심리지수(104.7)는 전월대비 2.0p 상승, 보합국면 유지 - 수도권(108.5)은 전월대비 2.6p 상승, 보합국면 유지, 비수도권(100.3)은 전월대비 1.2p 상승, 보합국면 유지

<table>
<tr><td>지 역</td><td colspan="2">2025년 4월</td><td rowspan="4">⇨</td><td colspan="2">2025년 5월</td><td>전월대비 변화폭</td></tr>
<tr><td>전 국</td><td>102.7</td><td>보합국면</td><td>104.7</td><td>보합국면</td><td>+2.0p</td></tr>
<tr><td>수 도 권</td><td>105.9</td><td>보합국면</td><td>108.5</td><td>보합국면</td><td>+2.6p</td></tr>
<tr><td>비수도권</td><td>99.1</td><td>보합국면</td><td>100.3</td><td>보합국면</td><td>+1.2p</td></tr>
</table>
```

</details>

✅ 제목과 두 줄의 설명, 표의 4행 × 7열을 모두 출력합니다. `2025년 4월`·`2025년 5월` 머리글의 두 칸 병합(`colspan="2"`)과 네 행에 걸친 `⇨` 열(`rowspan="4"`)을 유지합니다. [쪽 전체 출력](docs/assets/real/korean-open-table.md)

</td></tr>
</table>

<table>
<tr><td>

**② 병합 머리글과 숫자 열** · 국토연구원 보고서 1쪽

<a href="docs/assets/real/korean-table.png"><img src="docs/assets/real/korean-table.png" width="760" alt="주요 상승지역·하락지역의 두 열 병합 머리글과 지역별 변화폭"></a>

</td></tr>
<tr><td>

**sailing_pdf 출력**

※참고: 부동산시장 소비심리지수 주요 상승 및 하락지역

□ 부동산시장 소비심리지수

<table>
<tr><td colspan="2">주요 상승지역</td><td colspan="2">주요 하락지역</td></tr>
<tr><td>서울</td><td>+5.2p</td><td>세종</td><td>-11.4p</td></tr>
<tr><td>부산</td><td>+3.9p</td><td>인천</td><td>-3.4p</td></tr>
<tr><td>경북</td><td>+3.9p</td><td>충북</td><td>-2.4p</td></tr>
</table>

<details>
<summary>Markdown 원문</summary>

```markdown
※참고: 부동산시장 소비심리지수 주요 상승 및 하락지역

□ 부동산시장 소비심리지수

<table>
<tr><td colspan="2">주요 상승지역</td><td colspan="2">주요 하락지역</td></tr>
<tr><td>서울</td><td>+5.2p</td><td>세종</td><td>-11.4p</td></tr>
<tr><td>부산</td><td>+3.9p</td><td>인천</td><td>-3.4p</td></tr>
<tr><td>경북</td><td>+3.9p</td><td>충북</td><td>-2.4p</td></tr>
</table>
```

</details>

✅ 제목 → 소제목 → 표 순서이며 두 머리글은 각각 두 칸 병합(`column_span=2`)입니다. 표의 4행 × 4열이 모두 나옵니다. [쪽 전체 출력](docs/assets/real/korean-table.md)

</td></tr>
</table>

<table>
<tr><td>

**③ 한글 점선 표 (강제 OCR)** · 국토연구원 보고서 7쪽

<a href="docs/assets/real/korean-ocr-table.png"><img src="docs/assets/real/korean-ocr-table.png" width="760" alt="구분·지수 머리글, 국면별 등급과 수치가 있는 한글 점선 표"></a>

</td></tr>
<tr><td>

**sailing_pdf 출력**

<table>
<tr><td colspan="2">구분</td><td>지수</td></tr>
<tr><td rowspan="3">하강 국면</td><td>3단계</td><td>65 미만</td></tr>
<tr><td>2단계</td><td>65 ~ 85 미만</td></tr>
<tr><td>1단계</td><td>85 ~ 95 미만</td></tr>
<tr><td rowspan="3">보합 국면</td><td>약보합</td><td>95 ~ 100 미만</td></tr>
<tr><td>보합</td><td>100 ~ 105 미만</td></tr>
<tr><td>강보합</td><td>105 ~ 115 미만</td></tr>
<tr><td rowspan="3">상승 국면</td><td>1단계</td><td>115 ~ 135 미만</td></tr>
<tr><td>2단계</td><td>135 ~ 175 미만</td></tr>
<tr><td>3단계</td><td>175 이상</td></tr>
</table>

<details>
<summary>Markdown 원문</summary>

```markdown
<table>
<tr><td colspan="2">구분</td><td>지수</td></tr>
<tr><td rowspan="3">하강 국면</td><td>3단계</td><td>65 미만</td></tr>
<tr><td>2단계</td><td>65 ~ 85 미만</td></tr>
<tr><td>1단계</td><td>85 ~ 95 미만</td></tr>
<tr><td rowspan="3">보합 국면</td><td>약보합</td><td>95 ~ 100 미만</td></tr>
<tr><td>보합</td><td>100 ~ 105 미만</td></tr>
<tr><td>강보합</td><td>105 ~ 115 미만</td></tr>
<tr><td rowspan="3">상승 국면</td><td>1단계</td><td>115 ~ 135 미만</td></tr>
<tr><td>2단계</td><td>135 ~ 175 미만</td></tr>
<tr><td>3단계</td><td>175 이상</td></tr>
</table>
```

</details>

✅ 텍스트 층을 쓰지 않고 픽셀만으로 인식했습니다. `구분` 두 칸 병합, 국면 이름의 세 행 병합과 `지수` 열 9개 값이 모두 나옵니다. [쪽 전체 출력](docs/assets/real/korean-ocr-table.md)

</td></tr>
</table>

<table>
<tr><td>

**④ IRS W-9 양식** · W-9 1쪽

<a href="docs/assets/real/w9-form.png"><img src="docs/assets/real/w9-form.png" width="760" alt="왼쪽 TIN 설명·주석과 오른쪽 SSN·EIN 입력 칸이 함께 있는 W-9 양식"></a>

</td></tr>
<tr><td>

**sailing_pdf 출력**

Part I

Taxpayer Identification Number (TIN)

Enter your TIN in the appropriate box. The TIN provided must match the name given on line 1 to avoid backup withholding. For individuals, this is generally your social security number (SSN). However, for a resident alien, sole proprietor, or disregarded entity, see the instructions for Part I, later. For other entities, it is your employer identification number (EIN). If you do not have a number, see How to get a TIN, later.

Note: If the account is in more than one name, see the instructions for line 1. See also What Name and Number To Give the Requester for guidelines on whose number to enter.

Social security number

–

–

or

Employer identification number

–

<details>
<summary>Markdown 원문</summary>

```markdown
Part I

Taxpayer Identification Number (TIN)

Enter your TIN in the appropriate box. The TIN provided must match the name given on line 1 to avoid backup withholding. For individuals, this is generally your social security number (SSN). However, for a resident alien, sole proprietor, or disregarded entity, see the instructions for Part I, later. For other entities, it is your employer identification number (EIN). If you do not have a number, see How to get a TIN, later.

Note: If the account is in more than one name, see the instructions for line 1. See also What Name and Number To Give the Requester for guidelines on whose number to enter.

Social security number

–

–

or

Employer identification number

–
```

</details>

✅ 왼쪽 설명문과 `Note:`를 문단으로 끝낸 뒤 오른쪽 입력 칸 라벨(`Social security number`, `or`, `Employer identification number`)을 읽습니다. `–`는 입력 칸 사이의 구분 기호입니다(SSN 칸 2개, EIN 칸 1개). [쪽 전체 출력](docs/assets/real/w9-form.md)

</td></tr>
</table>

<table>
<tr><td>

**⑤ 1973년 타자기 스캔 (강제 OCR)** · NBSIR 73-218 7쪽

<a href="docs/assets/real/archive-typewriter.png"><img src="docs/assets/real/archive-typewriter.png" width="760" alt="누런 종이의 타자기 문단: forces at work와 elements in the equation 문장"></a>

</td></tr>
<tr><td>

**sailing_pdf 출력**

The opening section is an attempt to identify some of the forces at work during the 60's which helped to mold the environmental policies of the current decade. Clearly, this is not a simple task. The environmental movement evolved from a complex interplay of decision makers, institutions, critical events, mass media coverage and heightened public awareness of ecological problems. A definitive discussion of these factors is far beyond the scope of the opening section; it does, however, touch upon three key elements in the equation: some highly visible environmental mishaps, changing priorities as reflected in public opinion polls on environmental issues, and the influence exerted by prominent conservationists and the mass

media.

<details>
<summary>Markdown 원문</summary>

```markdown
The opening section is an attempt to identify some of the forces at work during the 60's which helped to mold the environmental policies of the current decade. Clearly, this is not a simple task. The environmental movement evolved from a complex interplay of decision makers, institutions, critical events, mass media coverage and heightened public awareness of ecological problems. A definitive discussion of these factors is far beyond the scope of the opening section; it does, however, touch upon three key elements in the equation: some highly visible environmental mishaps, changing priorities as reflected in public opinion polls on environmental issues, and the influence exerted by prominent conservationists and the mass

media.
```

</details>

✅ 기울어진 타자기 13행을 모두 인식해 한 문단으로 잇고 `forces`·`equation:` 같은 문장부호를 원문대로 인식합니다. 마지막 줄 `media.`는 넓은 줄 간격 때문에 별도 문단으로 나옵니다. [쪽 전체 출력](docs/assets/real/archive-typewriter.md)

</td></tr>
</table>

<sub>출처: 국토연구원 「2025년 5월 부동산시장 소비자 심리조사」(공공누리 출처표시), 미국 IRS Form W-9, NBSIR 73-218 (Republished courtesy of the National Institute of Standards and Technology). <a href="docs/real-document-examples.md">출처·이용 조건</a></sub>

### 📖 읽기 순서: True Human Reading

먼저 큰 구역을 나누고 **한 구역의 본문·표를 끝낸 뒤 다음 구역으로** 이동합니다. 아래 한글 보고서는 왼쪽 본문과 각주를 완료하고 오른쪽 문장·표·유의사항으로 이어집니다.

<a href="docs/assets/real/korean-thr-path.png"><img src="docs/assets/real/korean-thr-path.png" width="960" alt="실제 OCR·THR 출력의 1–9번 순서: 왼쪽 조사 방법·표본수·추출방법·모집단·추정과 각주, 오른쪽 이어지는 문장·지수 단계·표·유의사항"></a>

<sub>국토연구원 「2025년 5월 부동산시장 소비자 심리조사」 7쪽, 강제 OCR. 번호와 화살표는 실제 출력 블록의 순서·좌표로 그렸습니다(연속 블록은 묶음). 그림에 보이는 모든 블록의 출력은 <a href="docs/assets/real/korean-thr.md">Markdown 출력</a>에 있습니다. · <a href="docs/assets/real/w9-thr-path.png">W-9 OCR 경로</a> · <a href="docs/assets/real/w9-thr.md">W-9 OCR 출력</a></sub>

## ⚡ 속도

> [!NOTE]
> 결과는 문서 묶음과 조건에 따라 달라지므로 **이기는 경우와 지는 경우를 모두** 적습니다.

**공개 문서 12건**, OCR 끔, `workers=1` 기준 합계입니다. [측정 조건과 원자료](docs/performance-audit-2026-11-17.md)

| 작업 | PyMuPDF 1.28.2 | sailing_pdf | 결과 |
| --- | ---: | ---: | --- |
| 텍스트만, 같은 조건 — `get_text()` / `extract_text()` | 1.89초 | **1.15초** | 🟢 sailing_pdf **1.6배** (문서별 1.2–3.3배, 12건 모두) |
| 텍스트 + 표 — `get_text("blocks")` + `find_tables()` / `extract()` | 67.3초 | **10.7초** | 🟢 sailing_pdf **6.3배** (문서별 2.7–12.7배, 기하평균 5.8배) |
| 페이지 PNG · 이미지 내보내기 (2건) | 11.3초 | **3.4초** | 🟢 sailing_pdf **3.4배** |
| 최대 메모리 (텍스트 + 표, 문서별 범위) | 58–370 MB | **31–69 MB** | 🟢 더 적음 |
| 읽기 순서까지 — `get_text()` / `analyze_pdf` | **1.89초** | 7.58초 | 🔴 PyMuPDF **4.0배** (PyMuPDF `get_text()`는 순서를 분석하지 않음) |
| 텍스트 + 표, 기본값 `ocr="auto"` | **67.3초** | 82.8초 | 🔴 이미지 위주 쪽을 OCR하므로 같은 조건 비교 아님 |

PDF에 기록된 순서 그대로의 텍스트면 충분할 때는 `extract_text()`(쪽마다 `page.get_text("raw")`)를 쓰세요. PyMuPDF `get_text()`와 같은 조건이며 12건 모두 더 빠릅니다. `analyze_pdf`는 다단·제목·각주의 읽기 순서를 분석하는 비용이 더해지며, 12건 모두 문서당 3초 이내입니다. 기본 `ocr="auto"`는 스캔·이미지 쪽을 인식하는 만큼 시간이 늘어나므로, 텍스트 층만 필요하면 `Settings(ocr="off")`를 쓰세요. OCR할 쪽이 많으면 `workers=4`로 쪽을 나눠 인식할 수 있으며, 12건 합계는 62.5초입니다.

<details>
<summary><b>문서별 결과 (12건, 초)</b></summary>

| 문서 | PyMuPDF 텍스트 | `extract_text` | `analyze_pdf` | PyMuPDF 텍스트 + 표 | `extract` OCR 끔 | `extract` 기본 | 기본 · `workers=4` |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| boe-stability | 0.138 | 0.108 | 0.455 | 5.993 | 0.471 | 7.34 | 4.45 |
| dino-iccv2021 | 0.096 | 0.034 | 0.368 | 1.791 | 0.352 | 0.70 | 0.77 |
| dinov2-v2 | 0.081 | 0.065 | 0.383 | 2.925 | 0.440 | 8.77 | 5.96 |
| ipcc-synthesis | 0.527 | 0.418 | 3.001 | 31.243 | 3.561 | 4.05 | 2.04 |
| irs-1040-2025 | 0.036 | 0.011 | 0.142 | 0.893 | 0.149 | 0.36 | 0.16 |
| jp-constitution-vertical | 0.061 | 0.030 | 0.222 | 0.525 | 0.198 | 0.22 | 0.20 |
| kdi-outlook | 0.548 | 0.270 | 1.362 | 12.145 | 3.699 | 4.41 | 2.56 |
| nasa-eclipse | 0.055 | 0.024 | 0.132 | 0.987 | 0.221 | 9.28 | 5.99 |
| nist-handbook (1–24쪽) | 0.016 | 0.010 | 0.058 | 0.280 | 0.066 | 11.15 | 11.59 |
| samsung-korean | 0.210 | 0.139 | 1.170 | 8.165 | 1.231 | 11.76 | 6.38 |
| tempo-paired | 0.061 | 0.019 | 0.148 | 1.184 | 0.170 | 24.57 | 22.30 |
| uscis-i9 | 0.062 | 0.023 | 0.138 | 1.176 | 0.140 | 0.14 | 0.13 |

문서별 새 프로세스 3회 중앙값입니다. 스캔 쪽이 많은 `extract` 기본값의 시간은 대부분 Tesseract 인식이며, 쪽 단위로 나눠지는 문서일수록 `workers`의 효과가 큽니다.

</details>

## 🆚 다른 라이브러리와의 차이

| | **sailing_pdf** | [PyMuPDF](https://pymupdf.readthedocs.io/) | [pdfplumber](https://github.com/jsvine/pdfplumber) | [pypdf](https://pypdf.readthedocs.io/) | [Docling](https://github.com/docling-project/docling) |
| --- | :---: | :---: | :---: | :---: | :---: |
| 다단 읽기 순서 | ✅ | 🟡 정렬 옵션 | ❌ | ❌ | ✅ 모델 기반 |
| 표 추출 / 병합 셀 span | ✅ / ✅ | ✅ / 🟡 | ✅ / 🟡 | ❌ | ✅ / ✅ |
| 내장 OCR (pip만으로) | ✅ 한·영 | 🟡 외부 엔진 연동 | ❌ | ❌ | ✅ 모델 준비 필요 |
| 별도 프로세스 격리 + 메모리 한도 | ✅ | ❌ | ❌ | ❌ | ❌ |
| PDF 편집 · 병합 · 주석 | ✅ | ✅ | ❌ | ✅ | ❌ |
| GPU · 모델 다운로드 없이 | ✅ | ✅ | ✅ | ✅ | 🟡 |
| 라이선스 | Apache-2.0 | AGPL-3.0 / 상용 | MIT | BSD | MIT (모델 별도) |

<sub>각 라이브러리의 공식 문서 기준 기능 비교이며 속도 순위가 아닙니다. 🟡는 조건부·부분 지원입니다.</sub>

**이럴 때 sailing_pdf** — 보고서·논문·업무 양식을 RAG·검색용 Markdown/JSON으로 바꾸고, 추출한 위치에 바로 주석을 달거나 문서를 합치고, 서버에서 업로드 PDF를 안전하게 처리해야 할 때.<br>
**이럴 때 다른 도구** — 내용 영구 삭제(가림)·양식 입력·암호화 저장이 필요하면 PyMuPDF·pypdf, 문자·선 단위 디버깅은 pdfplumber.

## 🧭 API 한눈에 보기

| API | 용도 |
| --- | --- |
| `extract(source, output_dir=None, *, workers=1, tables=True, isolated=False, settings=None, ...)` | 문서 전체 추출 → `DocumentResult`, 선택적 파일 내보내기 |
| `extract_isolated(source, ...)` | `extract(..., isolated=True)`와 같음 |
| `extract_text(source)` · `page.get_text("raw")` | PDF 기록 순서 그대로의 텍스트 (가장 빠른 경로, PyMuPDF `get_text()`와 같은 조건) |
| `analyze_pdf(source)` | 표 없이 읽기 순서 텍스트 레이아웃만 |
| `open(source, *, password="", settings=None)` → `doc[i]` | 경로 · `bytes` · 바이너리 스트림으로 문서 열기 (PyMuPDF식 `stream=`·`filetype="pdf"`도 허용) |
| `page.extract()` | 한 쪽의 구조화 결과 → `PageResult` |
| `page.get_text(option)` | `"text"` · `"markdown"` · `"dict"` · `"words"` · `"blocks"` · `"raw"` |
| `page.find_tables(strict=False)` | `Table`: `rows` · `cells` · `markdown` · `bbox` |
| `page.get_pixmap(dpi=96)` | 페이지 렌더링 → `.save()` · `.to_pil()` · `.tobytes()` |
| `doc.metadata` · `doc.get_toc()` · `doc.page_count` | 메타데이터 · 목차 · 쪽 수 |
| `doc.insert_pdf(source)` · `new_page()` · `delete_page(s)` · `move_page()` · `page.set_rotation()` | 병합 · 쪽 추가·삭제·이동·회전 |
| `page.add_highlight_annot(rects)` 등 `add_*_annot` · `page.annots()` · `delete_annot()` | 하이라이트·밑줄·취소선·물결·사각형·원·잉크·메모 주석, `Annotation(index, type, rect, content)` 조회 |
| `page.insert_text(point, text)` · `page.insert_image(rect, ...)` | 텍스트 · 이미지 삽입 |
| `doc.save(path)` · `doc.tobytes()` | 편집 결과 저장 (입력 파일은 그대로) |
| `result.to_dict()` · `result.to_json()` | 직렬화 |
| `Settings(ocr=..., ocr_languages=..., isolation_timeout=..., ...)` | OCR · 한도 · 격리 설정 |

전체 설정과 결과 필드는 [사용 안내](docs/guide.md)에 있습니다.

## 🚧 지원 범위와 한계

- 읽기 순서와 OCR 정확도는 문서 품질·레이아웃에 따라 다릅니다. 손글씨·심한 훼손·자유 배치 문서의 완전한 인식은 보장하지 않습니다.
- OCR이 실패하거나 OCR 처리 한도를 넘으면 **진단 경고**를 반환합니다. 중요한 작업은 `page.diagnostics.warnings`를 확인하세요. 문서 크기·픽셀 등 전체 한도를 넘으면 오류 코드로 실패합니다.
- 기존 텍스트 교체·삭제에는 편집 기능이 포함된 번들 엔진이 필요합니다. 원래 문구가 메타데이터·책갈피·주석·구조 트리에 남을 수 있으므로 민감 정보 가림에는 별도 도구를 사용합니다. 양식 필드 입력·암호화 저장·메타데이터 수정은 지원하지 않습니다.
- Latin-1 밖의 글자(한글 등)를 삽입할 때는 글꼴 파일 전체가 PDF에 들어가 파일이 커집니다(맑은 고딕 약 7.6 MB). 주석은 글꼴 파일 없이 넣을 수 있습니다.

정답이 있는 합성 PDF 29개 × 3회에서 읽기 순서 932개 항목과 좌표 배치 81개 사례가 모두 일치했고, 본문·문장부호·단어 공백은 27개 문서가 일치했습니다. 기울어진 다단 스캔 2개는 단어는 모두 맞지만 줄 끝 마침표를 빠뜨리거나 `:`·`,`로 읽는 경우가 있습니다. 임의 실문서의 정확도를 뜻하지는 않습니다. [정확도 측정 범위](docs/ocr-quality.md) · [회귀 원자료](docs/self-audit-2026-11-18.json)

## 📖 문서

| | |
| --- | --- |
| [사용 안내](docs/guide.md) | 설치 · 전체 API · 설정 · CLI |
| [OCR · THR · 격리](docs/ocr-and-isolation.md) | OCR 모드, 읽기 순서 전략, 격리 한도 |
| [실제 문서 예시](docs/real-document-examples.md) | 출처 · 이용 조건 |
| [속도 측정](docs/performance-audit-2026-11-17.md) | 측정 조건과 문서별 원자료 |
| [변경 내역](CHANGELOG.md) | 버전별 변경 사항 |

## 🤝 기여 · 보안 제보

- 버그 제보와 기능 제안은 [Issues](https://github.com/sailingstone-io/sailing_pdf/issues)로 보내 주세요. 가능하면 `sailing_pdf.engine_info()` 출력과 재현용 PDF(또는 재현 조건)를 함께 적어 주세요.
- 개발 환경과 테스트 실행 방법은 [사용 안내의 개발 절](docs/guide.md#개발)에 있습니다 (`pip install -e ".[test]"` 후 `pytest`).
- 악성 PDF로 인한 크래시·한도 우회 같은 **보안 문제는 재현 PDF나 세부 내용을 공개 Issue에 올리지 말고**, Issue에는 연락 요청만 남겨 주세요. 비공개 채널로 안내드립니다.

## 📄 라이선스

자체 코드는 [Apache-2.0](LICENSE)입니다. PDFium · Pillow · Tesseract 등 구성 요소와 예시 문서의 출처·재배포 조건은 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)를 확인하세요.

<div align="center"><sub>⛵ 사람이 실제로 읽는 PDF를 위해 만들었습니다.</sub></div>
