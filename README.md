<div align="center">

<img src="docs/assets/readme-hero.webp" width="960" alt="sailing_pdf: PDF의 본문과 표를 읽기 순서에 따라 구조화하는 로컬 Python 라이브러리">

<h3>PDF를 사람이 읽는 순서 그대로, Markdown과 JSON으로</h3>

<p>본문 · 병합 셀 표 · 스캔 OCR 추출부터 텍스트 교체 · 주석 · 병합까지, 로컬 CPU 하나로.</p>

<p>
<a href="pyproject.toml"><img alt="Python 3.10–3.15" src="https://img.shields.io/badge/python-3.10%E2%80%933.15-2563eb?style=flat-square&logo=python&logoColor=white&labelColor=0f172a"></a>
<a href="CHANGELOG.md"><img alt="version 0.6.1" src="https://img.shields.io/badge/version-0.6.1-2563eb?style=flat-square&labelColor=0f172a"></a>
<a href="docs/guide.md#설치"><img alt="Windows · Linux · macOS" src="https://img.shields.io/badge/platform-Windows%20%C2%B7%20Linux%20%C2%B7%20macOS-2563eb?style=flat-square&labelColor=0f172a"></a>
<a href="LICENSE"><img alt="Apache-2.0" src="https://img.shields.io/badge/license-Apache--2.0-2563eb?style=flat-square&labelColor=0f172a"></a>
</p>

<p>
<a href="#설치"><b>설치</b></a> &nbsp;·&nbsp;
<a href="#빠른-시작"><b>빠른 시작</b></a> &nbsp;·&nbsp;
<a href="#추출"><b>추출</b></a> &nbsp;·&nbsp;
<a href="#편집"><b>편집</b></a> &nbsp;·&nbsp;
<a href="#실제-문서-결과"><b>실제 문서</b></a> &nbsp;·&nbsp;
<a href="#성능"><b>성능</b></a> &nbsp;·&nbsp;
<a href="docs/guide.md"><b>문서</b></a>
</p>

<sub><b>한국어</b> · <a href="README.en.md">English</a> · <a href="README.zh-CN.md">简体中文</a> · <a href="README.ja.md">日本語</a></sub>

</div>

<br>

**sailing_pdf**는 PDF를 사람이 읽는 순서 그대로 Markdown과 JSON으로 바꾸는 Python 라이브러리입니다.

다단 본문, 병합 셀이 있는 표, 스캔 문서를 GPU나 외부 API 없이 로컬에서 처리합니다. 추출한 좌표를 그대로 써서 텍스트 교체 · 주석 · 병합 같은 편집까지 이어 갈 수 있습니다.

<br>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/benchmark-dark.svg">
    <img src="docs/assets/benchmark-light.svg" width="680" alt="공개 PDF 12건 합계 시간: 텍스트와 표 sailing_pdf 10.7초 대 PyMuPDF 67.3초, 텍스트만 1.15초 대 1.89초, 페이지 PNG와 이미지 내보내기 2건 3.37초 대 11.3초">
  </picture>
</p>

<p align="center"><sub>공개 PDF 12건의 합계 시간, OCR 끔. PyMuPDF가 더 빠른 경우까지 포함한 전체 결과는 <a href="#성능">성능</a>에 있습니다.</sub></p>

<br>

## 주요 기능

- **사람이 읽는 순서** — 다단 본문 · 제목 · 각주 · 표를 구역으로 나누고, 한 구역을 끝까지 읽은 뒤 다음 구역으로 넘어갑니다.
- **병합 셀까지 살린 표** — `rowspan` · `colspan`을 HTML 표와 셀 단위 좌표로 그대로 보존합니다.
- **내장 OCR** — 한국어 · 영어 Tesseract 엔진과 언어 데이터가 설치에 포함되어 오프라인에서 동작합니다.
- **편집** — 기존 텍스트 교체 · 삭제, 주석, 텍스트 · 이미지 삽입, PDF 병합, 쪽 추가 · 이동 · 회전을 지원합니다.
- **빠른 속도** — 텍스트 + 표 추출은 PyMuPDF보다 6.3배, 텍스트만 뽑을 때도 1.6배 빠릅니다.
- **서버 격리** — `isolated=True` 한 줄로 별도 프로세스에서 시간 · 메모리 한도를 걸고 처리합니다.
- **로컬 전용, Apache-2.0** — 네트워크 · LLM 호출이 없고 오류 메시지에 문서 내용을 담지 않으며, 상용 제품에 그대로 쓸 수 있습니다.

> [!TIP]
> RAG · 검색 파이프라인에서 다단 문서가 뒤섞이거나 표가 한 줄로 뭉개지는 문제를 겪었다면, 바로 그 문제를 풀기 위해 만든 라이브러리입니다.

<br>

## 설치

```bash
pip install "git+https://github.com/sailingstone-io/sailing_pdf.git@main"
```

CPython 3.10–3.15, Windows · Linux · macOS를 지원합니다. 한국어 · 영어 OCR 모델이 함께 설치되므로 따로 받을 것이 없습니다.

소스 설치는 `pypdfium2`를 PDF 엔진으로 씁니다. 결과는 같지만, 텍스트 전용 추출이 더 빠른 번들 엔진과 기존 텍스트 편집은 [GitHub 릴리스](https://github.com/sailingstone-io/sailing_pdf/releases)의 플랫폼별 wheel에서 쓸 수 있습니다. 자세한 내용은 [설치 안내](docs/guide.md#설치)에 있습니다.

<br>

## 빠른 시작

저장소의 [`examples/report.pdf`](examples/report.pdf)는 2단 본문과 병합 머리글 표가 있는 한 쪽짜리 문서입니다.

```python
import sailing_pdf

result = sailing_pdf.extract("examples/report.pdf")
print(result.markdown)
```

아래 오른쪽은 위 코드가 출력한 `result.markdown` 전체를 렌더링한 것입니다.

<table>
<tr><th width="46%">입력 PDF</th><th width="54%"><code>result.markdown</code></th></tr>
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
<summary>Markdown 원문 보기</summary>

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

- 왼쪽 열 7줄을 한 문단으로 끝까지 읽은 뒤 오른쪽 열로 넘어갑니다. 줄 단위로 섞이지 않습니다.
- `2025` · `2026` 머리글은 두 열에 걸친 병합 셀(`colspan="2"`)로 남고, 표의 5행 × 5열이 모두 나옵니다.
- 쪽 진단은 `two_column`, 신뢰도 `0.98`입니다(`result.pages[0].diagnostics`).

<br>

## 추출

> [!NOTE]
> 모든 예시는 `import sailing_pdf`를 전제로 합니다. 쪽 인덱스 `doc[i]`는 **0부터**, 결과의 `page.number`는 **1부터** 셉니다. 출력이 있는 예시는 `examples/report.pdf`로 실행한 실제 출력 전체입니다.

### Markdown · 텍스트 · JSON

```python
result = sailing_pdf.extract("report.pdf")

result.markdown       # 표는 Markdown/HTML 표로, 이미지는 링크로
result.text           # 순수 텍스트 (읽기 순서)
result.to_json()      # 블록 · 좌표 · 셀 · 진단을 담은 JSON 문자열

sailing_pdf.extract_text("report.pdf")   # 쪽별 텍스트 목록, PDF 기록 순서 그대로 (가장 빠름)
```

<details>
<summary>JSON 구조 보기</summary>

```text
DocumentResult  dpi · engine · engine_version · schema_version · layout_version
└─ pages[]      number · width · height · width_px · height_px · rotation
                title · image_path · diagnostics
   └─ blocks[]  type · content · markdown · rect · bbox · rows · cells
                reading_order · reading_zone_path · source · image_path
```

`type`은 `text` · `table` · `image`이고, `source`는 텍스트 층에서 읽었으면 `native`, OCR이면 `ocr`입니다.

</details>

### 표와 병합 셀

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

병합 셀은 `rows`의 첫 위치에만 텍스트가 있고 나머지는 `""`입니다. `table.markdown`과 원본 좌표 `table.bbox`도 함께 제공합니다.

### 스캔 PDF (OCR)

```python
from sailing_pdf import Settings

# 기본값 ocr="auto": 텍스트 층이 없는 이미지 위주의 쪽만 인식
result = sailing_pdf.extract("scan.pdf")

# 텍스트 층이 깨진 문서는 쪽 전체를 다시 인식
result = sailing_pdf.extract("scan.pdf", settings=Settings(ocr="force"))

for page in result.pages:
    print(page.number, page.diagnostics.warnings)  # 진단 코드 튜플, 예: ('ocr_applied',)
```

언어 기본값은 `kor+eng`이며 `Settings(ocr_languages=...)` · `tessdata_dir`로 바꿀 수 있고, `ocr="off"`는 OCR을 끕니다. OCR 보조 프로세스는 인식 사이에 재사용되어 언어 모델을 매번 다시 읽지 않습니다. → [OCR 설정 상세](docs/ocr-and-isolation.md)

### 블록 좌표와 읽기 순서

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

`blocks`는 출력 순서 그대로 정렬되어 있습니다. `rect`는 DPI와 무관한 페이지 좌표(pt, 왼쪽 위 기준)라 원문 하이라이트나 출처 표시에 바로 쓸 수 있고, [편집](#편집) API에도 그대로 넘길 수 있습니다. 구역 단위 읽기 순서([THR](#읽기-순서))가 적용된 쪽에서는 `reading_order` · `reading_zone_path`도 채워집니다.

### 신뢰할 수 없는 PDF 격리

```python
from sailing_pdf import Settings

limits = Settings(isolation_timeout=30, isolation_memory_mb=512)

try:
    result = sailing_pdf.extract(upload_bytes, isolated=True, settings=limits)
except Exception as error:
    print("추출 실패:", error)   # 예: isolation_timeout, pdf_password_required
```

- 경로 대신 `bytes`나 바이너리 스트림도 받습니다.
- 오류 메시지는 `pdf_not_found` 같은 짧은 코드뿐이라, 로그나 API 응답에 그대로 써도 문서 내용이 새지 않습니다.
- 격리는 크래시 · 시간 · 메모리를 제한합니다(macOS는 운영체제가 주소 공간 제한을 받지 않아 메모리 한도 제외). 파일 · 네트워크 권한을 막는 OS 샌드박스는 아닙니다. → [격리 상세](docs/ocr-and-isolation.md)

### 파일로 내보내기 · 병렬 처리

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

### 명령줄 (CLI)

```bash
sailing-pdf report.pdf                        # Markdown을 표준 출력으로
sailing-pdf report.pdf --format json          # JSON
sailing-pdf scan.pdf --ocr force -o output    # 강제 OCR + 파일 내보내기
sailing-pdf upload.pdf --isolated --timeout 30 --memory-mb 512
```

종료 코드는 성공 `0`, 추출 실패 `1`, 잘못된 사용 `2`입니다. 비밀번호는 명령줄 인자로 받지 않으며, 전체 옵션은 `sailing-pdf --help`로 볼 수 있습니다.

<br>

## 편집

편집은 추출과 같은 좌표계(화면 기준 pt, 왼쪽 위 원점)를 씁니다. `block.rect`나 단어 상자를 그대로 넘기면 되고, 회전된 쪽에서도 같습니다.

모든 편집은 메모리의 문서에 적용되고 `doc.save()`로 새 파일에 저장합니다. 열어 둔 원본 파일은 바뀌지 않습니다.

### 기존 텍스트 교체 · 삭제

PDF에 이미 있는 문구를 찾아 바꾸거나 지웁니다. 쪽 내용 스트림에서 해당 글자만 정밀하게 고쳐 쓰므로 나머지 내용은 손대지 않고, 새 글자는 원래 글꼴과 스타일을 이어받으며, 뒤따르는 글자도 제자리에 남습니다.

```python
with sailing_pdf.open("examples/report.pdf") as doc:
    page = doc[0]
    [change] = page.replace_text("Quarterly Sales Report", "Quarterly Sales Review")
    page.replace_text("120", "125")        # 표 안의 숫자
    page.delete_text("strong ")            # 지운 글자 수 7을 반환
    doc.save("revised.pdf")

print(change.font, round(change.scale, 2), change.visible)
```

```text
Helvetica-Bold 0.98 True
```

<table>
<tr><th>원본 <code>report.pdf</code></th><th>저장한 <code>revised.pdf</code></th></tr>
<tr>
<td><img src="docs/assets/readme-text-edit-before.png" width="380" alt="원본 쪽의 제목 Quarterly Sales Report, 본문 줄 The north led with strong retail demand, 표의 North 120 칸. 바뀔 Report, strong, 120이 빨간색으로 표시됨"></td>
<td><img src="docs/assets/readme-text-edit-after.png" width="380" alt="저장한 쪽의 제목 Quarterly Sales Review, strong이 빠진 본문 줄, 표의 North 125 칸. 새로 쓴 Review, 125와 지운 자리가 초록색으로 표시됨"></td>
</tr>
</table>

빨간 칸은 바뀌기 전 글자, 초록 칸은 새로 쓴 글자와 지운 자리입니다. `Review`는 `Report`보다 넓어서 원래 폭에 맞게 가로로 2% 좁혀졌고(`scale` 0.98), `strong`을 지운 뒤에도 `retail demand,`는 원래 위치에 있습니다.

여러 쪽을 한 번에 바꿀 때는 `doc.replace_text`를 씁니다.

```python
with sailing_pdf.open("contract.pdf") as doc:
    changes = doc.replace_text("2025", "2026", whole_word=True)      # 모든 쪽
    changes = doc.replace_text("Draft", "Final", pages=[0, 2])       # 1쪽과 3쪽만
    doc.save("contract-final.pdf")
```

- 반환값은 바뀐 쪽의 인덱스(0부터)를 키로 하는 `Replacement` 목록입니다.
- 한 쪽에서라도 교체가 실패하면 문서 전체가 호출 전 상태로 남습니다.
- 바꾸기 전에 `page.search_for(text)`로 일치하는 위치를 `Box` 목록으로 미리 확인할 수 있습니다.

<details>
<summary><b>교체 옵션과 반환값</b></summary>

<br>

`page.replace_text(old, new, **options)`와 `doc.replace_text(old, new, pages=None, **options)`는 같은 옵션을 받습니다.

| 옵션 | 기본값 | 설명 |
| --- | --- | --- |
| `count` | `None` | 쪽마다 바꿀 최대 개수 |
| `match_case` | `True` | 대소문자 구분. `search_for`는 PyMuPDF처럼 기본값이 `False`입니다 |
| `whole_word` | `False` | 단어 단위로만 일치 |
| `area` | `None` | 이 `Box` 안에 완전히 들어간 일치만 바꿈 |
| `fit` | `"squeeze"` | 새 글자가 원래 폭보다 넓으면 가로로 최대 25%까지 좁힘. `"error"`는 오류, `"overflow"`는 그대로 넘치게 씀 |
| `align` | `"start"` | 원래 폭 안에서의 정렬: `"start"` · `"center"` · `"end"` |
| `fontfile` | `None` | 원래 글꼴에 없는 글자를 쓸 TrueType/OpenType 파일. 파일 전체가 PDF에 포함됨 |

`Replacement`에는 다음 값이 들어 있습니다.

| 필드 | 뜻 |
| --- | --- |
| `rect` | 원래 문구의 표시 좌표(`Box`) |
| `old` · `new` | 바꾸기 전 · 후 문구 |
| `font` | 새 글자에 쓴 글꼴 이름 |
| `fallback` | `fontfile` 글꼴을 썼으면 `True` |
| `scale` | 가로 배율. `fit="squeeze"`로 좁혔으면 1보다 작음 |
| `visible` | 보이는 글자인지. 스캔 PDF의 보이지 않는 OCR 텍스트 층이면 `False` |

`page.delete_text(target)`는 문자열 대신 `Box`를 받으면 그 영역 안의 글자를 모두 지우고, 지운 글자 수를 돌려줍니다.

</details>

> [!IMPORTANT]
> - 기존 텍스트 편집은 sailing_pdf 번들 엔진에서 동작합니다. `sailing_pdf.engine_info()["text_editing"]`이 `True`인지 확인하세요. `pypdfium2` 엔진에서는 `text_editing_needs_sailing_engine` 오류가 납니다.
> - 문서에 포함된 부분 글꼴에 새 글자가 없으면 `glyph_missing` 오류가 납니다. 한글처럼 글자 종류가 많은 문서는 `fontfile=`로 글꼴을 지정하세요.
> - 가림(redaction) 도구가 아닙니다. 원래 문구가 메타데이터 · 책갈피 · 주석 · 구조 트리에 남을 수 있으므로 민감 정보 제거에는 전용 도구를 쓰세요.
> - Form XObject 안의 텍스트, `/ActualText`, 세로쓰기, 여러 줄에 걸친 문구는 바꿀 수 없습니다.

### 주석과 텍스트 · 이미지 삽입

추출한 블록과 단어의 좌표에 그대로 주석을 답니다.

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
    doc.save("reviewed.pdf")
```

<p align="center">
<img src="docs/assets/readme-edit.png" width="560" alt="위 코드로 저장한 reviewed.pdf: 제목 하이라이트, strong·retail 두 단어 밑줄, 표 테두리 파란 사각형, 오른쪽 위 메모 아이콘, 표 아래 녹색 삽입 문장">
</p>

<p align="center"><sub>위 코드로 저장한 <code>reviewed.pdf</code>를 다시 열어 렌더링한 화면</sub></p>

주석은 외형(appearance) 스트림과 함께 저장되어 어느 뷰어에서나 보입니다. `insert_text`로 한글처럼 Latin-1 밖의 글자를 넣을 때는 `fontfile=`에 TrueType/OpenType 글꼴을 지정합니다.

### 병합과 쪽 구성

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

### 편집 API

| 작업 | API |
| --- | --- |
| 텍스트 교체 · 삭제 | `page.search_for(text)` · `page.replace_text(old, new)` · `page.delete_text(target)` · `doc.replace_text(old, new, pages=...)` |
| 주석 | `add_highlight_annot` · `add_underline_annot` · `add_strikeout_annot` · `add_squiggly_annot` · `add_rect_annot` · `add_circle_annot` · `add_ink_annot` · `add_text_annot` · `annots()` · `delete_annot(i)` |
| 내용 추가 | `page.insert_text(point, text, fontfile=...)` · `page.insert_image(rect, filename=...)` |
| 병합 | `doc.insert_pdf(source, from_page=, to_page=, start_at=)` — 경로 · `bytes` · `Document` |
| 쪽 구성 | `doc.new_page()` · `delete_page(s)` · `move_page(pno, to)` · `page.set_rotation(90)` |
| 저장 | `doc.save(path, overwrite=False)` · `doc.tobytes()` |

PyMuPDF에 익숙하다면 `open` · `doc[i]` · `get_text` · `search_for` · `insert_pdf` · `add_*_annot`이 같은 이름이라 옮겨 오기 쉽습니다. 전체 시그니처는 [사용 안내](docs/guide.md#편집--병합--주석)에 있습니다.

<br>

## 읽기 순서

sailing_pdf는 쪽을 먼저 큰 구역으로 나누고, **한 구역의 본문과 표를 끝낸 뒤 다음 구역으로** 넘어갑니다. 이 방식을 True Human Reading(THR)이라 부릅니다.

아래 한글 보고서는 왼쪽 본문과 각주를 마친 뒤 오른쪽의 문장 · 표 · 유의사항으로 이어집니다.

<a href="docs/assets/real/korean-thr-path.png"><img src="docs/assets/real/korean-thr-path.png" width="960" alt="실제 OCR·THR 출력의 1–9번 순서: 왼쪽 조사 방법·표본수·추출방법·모집단·추정과 각주, 오른쪽 이어지는 문장·지수 단계·표·유의사항"></a>

<sub>국토연구원 「2025년 5월 부동산시장 소비자 심리조사」 7쪽, 강제 OCR. 번호와 화살표는 실제 출력 블록의 순서와 좌표로 그렸습니다(연속 블록은 묶음). 그림에 보이는 모든 블록의 출력은 <a href="docs/assets/real/korean-thr.md">Markdown 출력</a>에 있습니다. · <a href="docs/assets/real/w9-thr-path.png">W-9 OCR 경로</a> · <a href="docs/assets/real/w9-thr.md">W-9 OCR 출력</a></sub>

<br>

## 실제 문서 결과

공개된 실제 PDF의 일부와, **그 이미지에 보이는 모든 내용에 대한 sailing_pdf 출력 전체**입니다. 출력은 `page.extract()`가 만든 Markdown을 고치지 않고 렌더링했습니다(병합 셀이 있는 표는 HTML 표). 이미지를 누르면 원본 크기로 열립니다.

### 한글 음영 표

국토연구원 보고서 1쪽 — 두 칸 병합 머리글과 네 행에 걸친 화살표 열

<a href="docs/assets/real/korean-open-table.png"><img src="docs/assets/real/korean-open-table.png" width="760" alt="전국·수도권·비수도권의 전월과 당월 지수, 오른쪽 변화폭이 있는 실제 음영 표"></a>

<table>
<tr><th align="left" width="760">sailing_pdf 출력</th></tr>
<tr><td>

□ 부동산시장(주택+토지) 소비심리지수 ○ 전국 부동산시장소비자심리지수(104.7)는 전월대비 2.0p 상승, 보합국면 유지 - 수도권(108.5)은 전월대비 2.6p 상승, 보합국면 유지, 비수도권(100.3)은 전월대비 1.2p 상승, 보합국면 유지

<table>
<tr><td>지 역</td><td colspan="2">2025년 4월</td><td rowspan="4">⇨</td><td colspan="2">2025년 5월</td><td>전월대비 변화폭</td></tr>
<tr><td>전 국</td><td>102.7</td><td>보합국면</td><td>104.7</td><td>보합국면</td><td>+2.0p</td></tr>
<tr><td>수 도 권</td><td>105.9</td><td>보합국면</td><td>108.5</td><td>보합국면</td><td>+2.6p</td></tr>
<tr><td>비수도권</td><td>99.1</td><td>보합국면</td><td>100.3</td><td>보합국면</td><td>+1.2p</td></tr>
</table>

</td></tr>
</table>

제목과 설명 두 줄, 표의 4행 × 7열이 모두 나옵니다. `2025년 4월` · `2025년 5월` 머리글의 두 칸 병합(`colspan="2"`)과 네 행에 걸친 `⇨` 열(`rowspan="4"`)도 유지됩니다.

<details>
<summary>Markdown 원문 · <a href="docs/assets/real/korean-open-table.md">쪽 전체 출력</a></summary>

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

### 한글 점선 표 · 강제 OCR

국토연구원 보고서 7쪽 — 텍스트 층 없이 픽셀만으로 인식

<a href="docs/assets/real/korean-ocr-table.png"><img src="docs/assets/real/korean-ocr-table.png" width="760" alt="구분·지수 머리글, 국면별 등급과 수치가 있는 한글 점선 표"></a>

<table>
<tr><th align="left" width="760">sailing_pdf 출력</th></tr>
<tr><td>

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

</td></tr>
</table>

`구분`의 두 칸 병합, 국면 이름의 세 행 병합, `지수` 열의 값 9개가 모두 나옵니다.

<details>
<summary>Markdown 원문 · <a href="docs/assets/real/korean-ocr-table.md">쪽 전체 출력</a></summary>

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

### 1973년 타자기 스캔 · 강제 OCR

NBSIR 73-218 7쪽 — 기울어진 타자기 13행

<a href="docs/assets/real/archive-typewriter.png"><img src="docs/assets/real/archive-typewriter.png" width="760" alt="누런 종이의 타자기 문단: forces at work와 elements in the equation 문장"></a>

<table>
<tr><th align="left" width="760">sailing_pdf 출력</th></tr>
<tr><td>

The opening section is an attempt to identify some of the forces at work during the 60's which helped to mold the environmental policies of the current decade. Clearly, this is not a simple task. The environmental movement evolved from a complex interplay of decision makers, institutions, critical events, mass media coverage and heightened public awareness of ecological problems. A definitive discussion of these factors is far beyond the scope of the opening section; it does, however, touch upon three key elements in the equation: some highly visible environmental mishaps, changing priorities as reflected in public opinion polls on environmental issues, and the influence exerted by prominent conservationists and the mass

media.

</td></tr>
</table>

13행을 모두 인식해 한 문단으로 잇고, `forces` · `equation:` 같은 문장부호도 원문대로 읽습니다. 마지막 줄 `media.`는 넓은 줄 간격 때문에 별도 문단으로 나옵니다.

<details>
<summary>Markdown 원문 · <a href="docs/assets/real/archive-typewriter.md">쪽 전체 출력</a></summary>

```markdown
The opening section is an attempt to identify some of the forces at work during the 60's which helped to mold the environmental policies of the current decade. Clearly, this is not a simple task. The environmental movement evolved from a complex interplay of decision makers, institutions, critical events, mass media coverage and heightened public awareness of ecological problems. A definitive discussion of these factors is far beyond the scope of the opening section; it does, however, touch upon three key elements in the equation: some highly visible environmental mishaps, changing priorities as reflected in public opinion polls on environmental issues, and the influence exerted by prominent conservationists and the mass

media.
```

</details>

<details>
<summary><b>결과 더 보기</b> — 병합 머리글과 숫자 열 · IRS W-9 양식</summary>

### 병합 머리글과 숫자 열

국토연구원 보고서 1쪽 — 두 머리글이 각각 두 칸 병합

<a href="docs/assets/real/korean-table.png"><img src="docs/assets/real/korean-table.png" width="760" alt="주요 상승지역·하락지역의 두 열 병합 머리글과 지역별 변화폭"></a>

<table>
<tr><th align="left" width="760">sailing_pdf 출력</th></tr>
<tr><td>

※참고: 부동산시장 소비심리지수 주요 상승 및 하락지역

□ 부동산시장 소비심리지수

<table>
<tr><td colspan="2">주요 상승지역</td><td colspan="2">주요 하락지역</td></tr>
<tr><td>서울</td><td>+5.2p</td><td>세종</td><td>-11.4p</td></tr>
<tr><td>부산</td><td>+3.9p</td><td>인천</td><td>-3.4p</td></tr>
<tr><td>경북</td><td>+3.9p</td><td>충북</td><td>-2.4p</td></tr>
</table>

</td></tr>
</table>

제목 → 소제목 → 표 순서이며, 두 머리글은 각각 두 칸 병합(`column_span=2`)입니다. 표의 4행 × 4열이 모두 나옵니다.

<details>
<summary>Markdown 원문 · <a href="docs/assets/real/korean-table.md">쪽 전체 출력</a></summary>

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

### IRS W-9 양식

W-9 1쪽 — 왼쪽 설명문과 오른쪽 입력 칸

<a href="docs/assets/real/w9-form.png"><img src="docs/assets/real/w9-form.png" width="760" alt="왼쪽 TIN 설명·주석과 오른쪽 SSN·EIN 입력 칸이 함께 있는 W-9 양식"></a>

<table>
<tr><th align="left" width="760">sailing_pdf 출력</th></tr>
<tr><td>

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

</td></tr>
</table>

왼쪽 설명문과 `Note:`를 문단으로 끝낸 뒤 오른쪽 입력 칸 라벨(`Social security number`, `or`, `Employer identification number`)을 읽습니다. `–`는 입력 칸 사이의 구분 기호입니다(SSN 칸 2개, EIN 칸 1개).

<details>
<summary>Markdown 원문 · <a href="docs/assets/real/w9-form.md">쪽 전체 출력</a></summary>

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

</details>

<sub>출처: 국토연구원 「2025년 5월 부동산시장 소비자 심리조사」(공공누리 출처표시), 미국 IRS Form W-9, NBSIR 73-218 (Republished courtesy of the National Institute of Standards and Technology). <a href="docs/real-document-examples.md">출처 · 이용 조건</a></sub>

<br>

## 성능

공개 문서 12건의 합계 시간입니다(OCR 끔, `workers=1`). 결과는 문서 묶음과 조건에 따라 달라지므로, PyMuPDF가 더 빠른 경우도 함께 적습니다. → [측정 조건과 원자료](docs/performance-audit-2026-11-17.md)

| 작업 | PyMuPDF 1.28.2 | sailing_pdf | 차이 |
| --- | ---: | ---: | --- |
| 텍스트 + 표 | 67.3초 | **10.7초** | **6.3배 빠름** |
| 텍스트만, PDF 기록 순서 | 1.89초 | **1.15초** | **1.6배 빠름** |
| 페이지 PNG · 이미지 내보내기 (2건) | 11.3초 | **3.37초** | **3.4배 빠름** |
| 최대 메모리, 텍스트 + 표 | 58–370 MB | **31–69 MB** | 더 적음 |
| 텍스트, 읽기 순서 분석 포함 | **1.89초** | 7.58초 | PyMuPDF 4.0배 빠름 ¹ |
| 텍스트 + 표, 기본값 `ocr="auto"` | **67.3초** | 82.8초 | 같은 작업이 아님 ² |

<sub>비교한 API — 텍스트 + 표: <code>get_text("blocks")</code> + <code>find_tables()</code> / <code>extract()</code> (문서별 2.7–12.7배) · 텍스트만: <code>get_text()</code> / <code>extract_text()</code> (12건 모두 더 빠름) · 읽기 순서: <code>get_text()</code> / <code>analyze_pdf()</code>. 메모리는 문서별 범위입니다.<br>
¹ PyMuPDF <code>get_text()</code>는 읽기 순서를 분석하지 않습니다. &nbsp; ² sailing_pdf는 이미지 위주의 쪽을 OCR로 인식합니다.</sub>

**작업에 맞는 API 고르기**

- PDF에 기록된 순서의 텍스트로 충분하면 `extract_text()`를 쓰세요. PyMuPDF `get_text()`와 같은 조건이며 12건 모두 더 빠릅니다.
- 다단 · 제목 · 각주의 읽기 순서가 필요하면 `analyze_pdf()`나 `extract()`를 씁니다. 12건 모두 문서당 3초 이내입니다.
- 텍스트 층만 필요하면 `Settings(ocr="off")`를 주세요. OCR할 쪽이 많으면 `workers=4`로 쪽을 나눠 인식할 수 있습니다(12건 합계 62.5초).

<details>
<summary><b>문서별 결과 (12건, 초)</b></summary>

<br>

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

스캔 쪽이 많은 문서에서 `extract` 기본값의 시간은 대부분 Tesseract 인식이며, 쪽 단위로 나눠지는 문서일수록 `workers`의 효과가 큽니다.

</details>

<br>

## 다른 라이브러리와 비교

| | **sailing_pdf** | [PyMuPDF](https://pymupdf.readthedocs.io/) | [pdfplumber](https://github.com/jsvine/pdfplumber) | [pypdf](https://pypdf.readthedocs.io/) | [Docling](https://github.com/docling-project/docling) |
| --- | :---: | :---: | :---: | :---: | :---: |
| 다단 읽기 순서 | ✅ | 🟡 정렬 옵션 | ❌ | ❌ | ✅ 모델 기반 |
| 표 추출 / 병합 셀 span | ✅ / ✅ | ✅ / 🟡 | ✅ / 🟡 | ❌ | ✅ / ✅ |
| 내장 OCR (pip만으로) | ✅ 한 · 영 | 🟡 외부 엔진 연동 | ❌ | ❌ | ✅ 모델 준비 필요 |
| 별도 프로세스 격리 + 메모리 한도 | ✅ | ❌ | ❌ | ❌ | ❌ |
| 기존 텍스트 교체 · 삭제 | ✅ | 🟡 가림 후 다시 쓰기 | ❌ | ❌ | ❌ |
| 주석 · 병합 · 쪽 편집 | ✅ | ✅ | ❌ | ✅ | ❌ |
| GPU · 모델 다운로드 없이 | ✅ | ✅ | ✅ | ✅ | 🟡 |
| 라이선스 | Apache-2.0 | AGPL-3.0 / 상용 | MIT | BSD | MIT (모델 별도) |

<sub>각 라이브러리의 공식 문서를 기준으로 한 기능 비교이며 속도 순위가 아닙니다. 🟡는 조건부 · 부분 지원입니다.</sub>

- **sailing_pdf가 맞는 경우** — 보고서 · 논문 · 업무 양식을 RAG · 검색용 Markdown/JSON으로 바꾸고, 추출한 위치에서 바로 문구를 고치거나 주석을 달고, 서버에서 업로드 PDF를 안전하게 처리해야 할 때.
- **다른 도구가 맞는 경우** — 내용 영구 삭제(가림) · 양식 입력 · 암호화 저장이 필요하면 PyMuPDF나 pypdf, 문자 · 선 단위 디버깅은 pdfplumber.

<br>

## API 요약

| API | 용도 |
| --- | --- |
| `extract(source, output_dir=None, *, workers=1, tables=True, isolated=False, settings=None, ...)` | 문서 전체 추출 → `DocumentResult`, 선택적으로 파일 내보내기 |
| `extract_isolated(source, ...)` | `extract(..., isolated=True)`와 같음 |
| `extract_text(source)` · `page.get_text("raw")` | PDF 기록 순서 그대로의 텍스트 (가장 빠른 경로) |
| `analyze_pdf(source)` | 표 없이 읽기 순서 텍스트 레이아웃만 |
| `open(source, *, password="", settings=None)` → `doc[i]` | 경로 · `bytes` · 바이너리 스트림으로 문서 열기 (PyMuPDF식 `stream=` · `filetype="pdf"`도 허용) |
| `page.extract()` | 한 쪽의 구조화 결과 → `PageResult` |
| `page.get_text(option)` | `"text"` · `"markdown"` · `"dict"` · `"words"` · `"blocks"` · `"raw"` |
| `page.find_tables(strict=False)` | `Table`: `rows` · `cells` · `markdown` · `bbox` |
| `page.get_pixmap(dpi=96)` | 페이지 렌더링 → `.save()` · `.to_pil()` · `.tobytes()` |
| `doc.metadata` · `doc.get_toc()` · `doc.page_count` | 메타데이터 · 목차 · 쪽 수 |
| 편집 | 텍스트 교체 · 삭제, 주석, 삽입, 병합, 쪽 구성, 저장 → [편집 API](#편집-api) |
| `result.to_dict()` · `result.to_json()` | 직렬화 |
| `Settings(ocr=..., ocr_languages=..., isolation_timeout=..., ...)` | OCR · 한도 · 격리 설정 |
| `engine_info()` | 번들 엔진 · C 코어 · 텍스트 편집 지원 여부 (배포 점검용) |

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

sailing_pdf.engine_info()         # 내장 엔진 · C 코어 · 텍스트 편집 사용 여부
```

</details>

전체 설정과 결과 필드는 [사용 안내](docs/guide.md)에 있습니다.

<br>

## 지원 범위와 한계

- 읽기 순서와 OCR 정확도는 문서 품질과 레이아웃에 따라 다릅니다. 손글씨 · 심한 훼손 · 자유 배치 문서의 완전한 인식은 보장하지 않습니다.
- OCR이 실패하거나 OCR 처리 한도를 넘으면 진단 경고를 반환합니다. 중요한 작업은 `page.diagnostics.warnings`를 확인하세요. 문서 크기 · 픽셀 등 전체 한도를 넘으면 오류 코드로 실패합니다.
- 편집에서 양식 필드 입력 · 암호화 저장 · 메타데이터 수정은 지원하지 않습니다. 기존 텍스트 편집의 조건은 [편집](#기존-텍스트-교체--삭제)에 정리되어 있습니다.
- Latin-1 밖의 글자(한글 등)를 새로 넣을 때는 글꼴 파일 전체가 PDF에 들어가 파일이 커집니다(맑은 고딕 약 7.6 MB). 주석은 글꼴 파일 없이 넣을 수 있습니다.

정답이 있는 합성 PDF 29개 × 3회에서 읽기 순서 932개 항목과 좌표 배치 81개 사례가 모두 일치했고, 본문 · 문장부호 · 단어 공백은 27개 문서가 일치했습니다. 기울어진 다단 스캔 2개는 단어는 모두 맞지만 줄 끝 마침표를 빠뜨리거나 `:` · `,`로 읽는 경우가 있습니다. 임의의 실문서 정확도를 뜻하지는 않습니다. → [정확도 측정 범위](docs/ocr-quality.md) · [회귀 원자료](docs/self-audit-2026-11-18.json)

<br>

## 문서

| | |
| --- | --- |
| [사용 안내](docs/guide.md) | 설치 · 전체 API · 설정 · CLI |
| [OCR · THR · 격리](docs/ocr-and-isolation.md) | OCR 모드, 읽기 순서 전략, 격리 한도 |
| [실제 문서 예시](docs/real-document-examples.md) | 출처 · 이용 조건 |
| [속도 측정](docs/performance-audit-2026-11-17.md) | 측정 조건과 문서별 원자료 |
| [변경 내역](CHANGELOG.md) | 버전별 변경 사항 |

## 기여 · 보안 제보

- 버그 제보와 기능 제안은 [Issues](https://github.com/sailingstone-io/sailing_pdf/issues)로 보내 주세요. `sailing_pdf.engine_info()` 출력과 재현용 PDF(또는 재현 조건)를 함께 적어 주시면 빠르게 확인할 수 있습니다.
- 개발 환경과 테스트 실행 방법은 [사용 안내의 개발 절](docs/guide.md#개발)에 있습니다(`pip install -e ".[test]"` 후 `pytest`).
- 악성 PDF로 인한 크래시 · 한도 우회 같은 **보안 문제는 재현 PDF나 세부 내용을 공개 Issue에 올리지 마세요.** Issue에는 연락 요청만 남겨 주시면 비공개 채널로 안내드립니다.

## 라이선스

자체 코드는 [Apache-2.0](LICENSE)입니다. PDFium · Pillow · Tesseract 등 구성 요소와 예시 문서의 출처 · 재배포 조건은 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)를 확인하세요.

<br>

<div align="center"><sub>⛵ 사람이 실제로 읽는 PDF를 위해 만들었습니다.</sub></div>
