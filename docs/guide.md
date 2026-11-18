# 사용 안내

[← README](../README.md) · [벤치마크](benchmarks.md) · **한국어** · [English](guide.en.md) · [简体中文](guide.zh-CN.md) · [日本語](guide.ja.md)

- [설치](#설치)
- [내보내기 결과](#내보내기-결과)
- [API](#api)
- [CLI](#cli)
- [동시성과 workers](#동시성과-workers)
- [읽기 순서](#읽기-순서)
- [진단과 경고](#진단과-경고)
- [한계와 처리 제한](#한계와-처리-제한)
- [개발](#개발)
- [라이선스](#라이선스)

## 설치

CPython **3.10–3.15**. 아직 PyPI에 공개되지 않았습니다.

**0.5.0**은 다음 한 명령으로 설치합니다. OCR 엔진과 한국어·영어 데이터도 함께 설치되며 기본 설정으로 오프라인 인식합니다.

```bash
python -m pip install "git+https://github.com/sailingstone-io/sailing_pdf.git@main"
```

자동 설치 지원: Windows x64, Linux x86_64·aarch64(glibc 2.27 이상), macOS 15 이상(Intel·Apple silicon). OCR 의존성의 사전 빌드 wheel 기준이며 Windows ARM64·32비트와 더 오래된 OS는 자동 설치 지원 대상이 아닙니다. 아래 `0.3.4` 파일명과 플랫폼 태그는 이전 릴리스의 예시입니다.

### 릴리스 wheel

[GitHub 릴리스](https://github.com/sailingstone-io/sailing_pdf/releases)에서 플랫폼에 맞는 wheel을 받아 설치합니다(SHA-256은 릴리스 페이지에 있습니다). wheel은 저장소에 두지 않습니다.

| 플랫폼 | 파일 이름에 들어간 태그 |
| --- | --- |
| Windows x64 | `win_amd64` |
| Linux x86_64 · aarch64 (glibc 2.17 이상) | `manylinux_…_x86_64` · `manylinux_…_aarch64` |
| macOS Apple silicon · Intel | `macosx_…_arm64` · `macosx_…_x86_64` |

0.3.3부터는 플랫폼마다 wheel이 하나(`cp310-abi3`)이고 CPython 3.10 이상의 모든 버전에서 동작합니다(3.10–3.15에서 시험). 0.3.2까지는 Python 버전마다 따로 있습니다(`cp312-cp312`는 3.12 전용).

```bash
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# macOS/Linux: source .venv/bin/activate
python -m pip install sailing_pdf-0.3.4-cp310-abi3-win_amd64.whl
```

### 맞는 wheel만 받기: `tools/install_wheel.py`

실행한 Python의 버전·OS·CPU(Linux는 glibc, macOS는 OS 버전까지)를 읽어 맞는 wheel **하나만** 받아 설치합니다. 표준 라이브러리만 쓰므로 아무것도 설치하지 않은 Python에서 바로 실행되고, 받은 파일은 GitHub가 알려 주는 SHA-256과 대조합니다. 저장소가 private이므로 읽기 권한이 있는 토큰을 환경 변수 `GH_TOKEN`에 넣습니다(토큰은 출력하지 않고, 다운로드가 넘어가는 저장소 서버로는 보내지 않습니다). 설치할 Python(가상환경의 python 등)으로 실행합니다.

```bash
python tools/install_wheel.py                          # 최신 릴리스에서 맞는 wheel 하나만 받아 설치
python tools/install_wheel.py --version 0.3.4 --download-only --dest wheels-cache
python tools/install_wheel.py --source wheels-cache    # 네트워크 없이 폴더에서 맞는 것 하나만 골라 설치
python tools/install_wheel.py --show                   # 이 Python이 받을 wheel의 기준(버전·OS·CPU)만 출력
```

### 소스에서

저장소를 내려받아 루트에서 `python -m pip install .`을 실행합니다.

### 엔진

현재 설치는 `Pillow>=10.0`과 `tesserocr==2.12.0`에 의존합니다. pip가 Tesseract·Leptonica를 포함한 OCR wheel을 설치하며, 한국어·영어 모델은 sailing_pdf 패키지에 포함됩니다. 별도 실행 파일 설치나 데이터 다운로드는 필요 없습니다.

- 엔진이 들어 있지 않은 설치(소스 설치, 그 밖의 플랫폼)에는 `pypdfium2`(>=5.0,<6)가 의존성으로 함께 설치되어 그 PDFium을 대체 엔진으로 씁니다. 결과는 같고 텍스트만 추출할 때만 더 느립니다.
- 사용 중인 엔진은 `sailing_pdf.engine_info()`(버전, 엔진, 내장 엔진·네이티브 코어·텍스트 전용 파서 여부)와 결과의 `engine_version`에 나타나고, `SAILING_PDF_ENGINE=bundled|pypdfium2`로 고를 수 있습니다.
- C 컴파일러가 있으면 설치 시 레이아웃 계산용 선택적 네이티브 코어(`sailing_pdf._native`)가 함께 빌드되고, 없으면 같은 결과를 내는 순수 파이썬 코드로 동작합니다(`SAILING_PDF_PURE_PYTHON=1`로 강제 가능).

엔진 빌드·패치·wheel 포함 방법은 [pdfium/README.md](../pdfium/README.md)에 있습니다.

### Python 버전

CPython 3.10–3.15는 같은 코드와 API로 동작하며 버전별로 설정할 것이 없습니다. 릴리스 wheel은 플랫폼마다 `cp310-abi3` 하나이고(C 코어가 안정 ABI 사용) 모든 버전에 설치됩니다.

- import할 때 엔진(내장 엔진, 없으면 pypdfium2)을 고르고 C 코어를 불러옵니다. C 코어를 불러오지 못하면 결과가 같은 순수 파이썬 코드로 동작합니다. `sailing_pdf.engine_info()`의 `engine`·`bundled_engine`·`text_only_parsing`·`native_core`가 그 결과입니다.
- OCR 런타임은 처음 OCR할 때 고릅니다. pip로 설치된 tesserocr를 별도 프로세스에서 쓰고, 불러오지 못하면 설치된 `tesseract` 실행 파일로 대신하며 `ocr_runtime_fallback` 경고를 남깁니다. `engine_info()`에는 나타나지 않습니다.
- `ocr_noise_words_removed`는 장식 줄무늬나 글자 모양, 기존 텍스트 마스크와의 겹침으로 잡음임을 확인한 OCR 단어를 제외했다는 뜻입니다.
- free-threaded 빌드(3.13t 이후)는 abi3 wheel을 받지 않고 abi3 C 코어도 불러오지 않습니다. 소스로 설치해 pypdfium2 엔진을 쓰고, 순수 파이썬 경로가 GIL 없이 같은 결과를 냅니다. 컴파일러가 있으면 소스 설치가 그 빌드용 C 코어를 만드는데, 결과는 같지만 불러올 때 GIL을 다시 켭니다(RuntimeWarning).
- tesserocr 2.12.0 wheel이 없는 환경: Windows ARM64, macOS 14 이하, glibc 2.27 미만, musllinux aarch64, free-threaded 3.13t. 이곳에서는 pip가 tesserocr를 소스로 빌드하므로 Tesseract·Leptonica 개발 파일과 컴파일러가 없으면 설치에 실패합니다.
- 결과는 여섯 버전에서 같습니다(2026-11-11에 비교한 문서에서 바이트 단위로 일치, [확인 기록](python-versions-2026-11-11.md)). 설계상 남는 차이: 인터프리터의 Unicode 버전보다 나중에 지정된 문자는 출력할 수 없는 문자로 보고 빼고, OCR 텍스트는 Tesseract 빌드에 따라 다릅니다.

`tools/check_python_versions.py`는 인터프리터마다 C 코어·순수 파이썬·pypdfium2 모드로 같은 추출을 실행하고 결과를 바이트 단위로 비교합니다(차이가 있으면 종료 코드 1).

```bash
python tools/check_python_versions.py        # Windows는 py -0p, 그 밖에는 python3.10 … python3.15
python tools/check_python_versions.py --python venv310/Scripts/python.exe --pdf "문서.pdf:1-3"
python tools/check_python_versions.py --installed --python venv/bin/python   # 설치된 패키지 검사
```

## 내보내기 결과

```python
result = sailing_pdf.extract("document.pdf", "output", workers=8)
```

```text
output/
  document.md          # 읽기 순서가 보정된 본문, 표, 상대 이미지 링크
  document.json        # 페이지, 블록, 좌표, 표 셀, 진단 결과
  page-0001.png        # 페이지 미리보기 (render_pages=False / --no-render로 제외)
  image-<sha256>.jpg   # 양의 축정렬·불투명 JPEG는 원본 바이트 그대로
  image-<sha256>.png   # 그 밖의 임베디드 이미지 (extract_images=False / --no-images로 제외)
```

- `output`은 새 디렉터리이거나 비어 있어야 하고(없는 상위 디렉터리는 만듭니다), 기존 파일을 덮어쓰지 않습니다. 같은 이미지는 문서 내에서 한 번만 저장합니다.
- 경로 대신 `bytes`나 바이너리 스트림도 받습니다: `sailing_pdf.open(data)`, `sailing_pdf.open(stream=data, filetype="pdf")`, `sailing_pdf.extract(data)`.
- `document_files=False`를 주면 `document.json`·`document.md`를 쓰지 않습니다. 반환된 결과를 직접 쓰고 이미지 파일만 필요할 때(서비스에 붙일 때) 씁니다.
- 블록 순서는 `dpi`와 관계없이 같고, `dpi`는 픽셀 좌표와 페이지 이미지 크기만 바꿉니다.
- `document.json`은 쪽 단위로 이어 쓰므로 JSON 전체를 메모리에 만들지 않습니다(940쪽 문서에서 JSON 쓰기의 최대 메모리 69 MiB → 1 MiB, 출력은 바이트 단위로 같음). 한도를 넘으면 즉시 멈추고 쓰던 파일을 지웁니다. 문자열을 돌려주는 `to_json()`은 전체 문자열이 필요하므로 그만큼 메모리를 씁니다.

## API

같은 `Page` 객체에서 DPI를 달리해 `extract()`를 호출하면 텍스트·표·읽기 순서 분석을
재사용하고 원본 포인트 좌표에서 픽셀 상자만 다시 계산합니다. 추출 후 `rect`·`rotation`
조회도 페이지를 다시 열지 않습니다. DPI는 캐시가 있어도 36~300의 정수만 허용합니다.
실제 이미지 렌더·파일 내보내기와 서로 다른 페이지 객체의 캐시는 별개입니다
([실제 원본 검증](web-real-dpi-cache-2026-11-02.md)).

`doc.settings`와 `page.number`는 읽기 전용입니다. 설정을 바꾸려면 새 문서를 열고,
다른 쪽은 `doc[index]`로 선택합니다. bytes-like·스트림 입력은 열 때 복사합니다.
경로 입력 파일은 문서가 열린 동안 수정하지 않아야 하며, 파일이 바뀌면 다시 엽니다
([캐시 경계·수명 검증](web-real-cache-identity-2026-11-02.md)).

내부 글리프·원시 문자 배열이 교체되면 줄 캐시도 갱신합니다. 현재 Windows의 실제
KDI 1쪽에서 첫 조회는 분석·텍스트 페이지 각1회, 같은 Page의 재조회는 추가0회였습니다.
측정 시간과 추적 메모리의 범위는 [캐시 비용 기록](web-real-prepared-cache-2026-11-02.md)에 있습니다.

| API | 동작 |
| --- | --- |
| `open(source, *, password="", settings=None)` | 경로·bytes·스트림을 여는 `Document`, `with` 권장. 편집은 아래 절 참고 |
| `doc.metadata`, `doc.get_toc()`, `doc.name` | 문서 정보, 책갈피, 경로(메모리 입력이면 빈 문자열) |
| `page.get_text("text" / "markdown" / "dict" / "blocks" / "words")` | 표 중복을 제거한 읽기 순서 텍스트와 구조 |
| `page.get_text("raw")` | 읽기 순서 분석 없이 PDF 내용 순서 그대로의 텍스트(PyMuPDF `get_text()`와 같은 조건) |
| `page.find_tables(strict=False)` | `TableList`(`Table` 튜플 + `warnings`): `rows` / `cells` / `content` / `markdown` / `bbox`. 경고가 없고 비어 있으면 표가 없는 쪽이고, `strict=True`면 일부를 찾지 못한 쪽에서 첫 경고로 `ValueError`를 냅니다 |
| `page.get_pixmap(dpi=96)` | `Pixmap`: `save()` / `tobytes(output)` / `to_pil()` / `close()` |
| `page.extract(dpi=96)` | `PageResult` |
| `extract(source, output_dir=None, *, dpi=96, workers=1, tables=True, ...)` | `DocumentResult`: `text` / `markdown` / `pages` / `to_dict()` / `to_json()` |
| `analyze_pdf(source, settings=None, password="")` | 텍스트 레이아웃만 분석(`LayoutResult`) |
| `extract_text(source, *, password="", settings=None)` | 쪽별 `get_text("raw")` 목록. 가장 빠른 텍스트 경로이며 다단·표·OCR 처리 없음 |

같은 `Page` 객체에서 부르는 메서드는 글자·줄·표 계산을 공유합니다. 개발 중인 버전의 `words`도 최종 본문·표 셀의 줄과 글자를 재사용하므로 첫 호출에서 표 탐지 비용이 들 수 있습니다. 이후 `text`·`find_tables()`·`markdown`은 같은 결과를 재사용합니다. 표 탐지가 필요 없는 빠른 네이티브 본문은 `analyze_pdf()` 또는 `extract(..., tables=False)`로 처리할 수 있습니다.

개발 중인 `analyze_pdf()`·`analyze_page()`도 가려진 네이티브 글자 확인과 지역별 최종 읽기 순서를 적용합니다. `analyze_pdf()`와 표를 끈 추출은 적은 글자·가림·반복 패널의 단서가 있는 쪽만 벡터 경로를 다시 로드합니다. 일반 본문은 텍스트 전용 파싱을 유지합니다. 네이티브 분석 API는 `Settings.ocr` 값과 관계없이 OCR을 실행하지 않으므로 스캔이나 OCR 기반 매핑 교정에는 `extract()`를 사용하세요. [원본 706쪽 검증](web-real-native-reading-2026-10-29.md)에 범위와 한계를 기록했습니다.

표의 `rows`는 병합 셀의 글자를 첫 칸에 두는 직사각형 행렬이며, 병합 범위는 `Table.cells`와 JSON `blocks[].cells`의 `row_span`·`column_span`에 있습니다. 개발 중인 텍스트 출력은 병합 셀이 덮는 칸을 중복하지 않습니다. 병합 구조를 확실히 표현할 수 있으면 Markdown에 HTML `table`의 `rowspan`·`colspan`을 사용합니다. 실제 빈 셀은 유지하며, 모호하게 겹치는 병합 구조는 기존 직사각형 출력으로 보존합니다.

```python
for table in page.find_tables():
    for cell in table.cells:
        print(cell.row, cell.column, cell.row_span, cell.column_span, cell.text)
```

### 편집 · 병합 · 주석

편집은 열린 문서의 메모리 사본만 바꾸며 입력 파일은 그대로입니다. 결과는 `doc.save(path)`나
`doc.tobytes()`로 씁니다. 위치는 추출과 같은 **표시 페이지 왼쪽 위 원점 point**이고 회전된 쪽도
같으므로 `block.rect`, `TableCell.bbox`, `get_text("words")`의 상자를 그대로 넘깁니다. 색은
`(r, g, b)`(각 0~1)입니다.

| API | 동작 |
| --- | --- |
| `doc.insert_pdf(source, *, from_page=0, to_page=-1, start_at=-1, password="")` | 다른 PDF(경로·bytes·스트림·`Document`)의 쪽을 `start_at` 앞에 복사. `from_page > to_page`면 역순 |
| `doc.new_page(pno=-1, *, width=595, height=842)` | 빈 쪽 삽입 후 그 `Page` 반환 |
| `doc.delete_page(pno=-1)`, `doc.delete_pages(pages)` | 쪽 삭제. 모든 쪽을 지울 수는 없음 |
| `doc.move_page(pno, to=-1)` | `pno`를 `to` 앞으로 이동(`-1`: 끝), PyMuPDF와 같은 의미 |
| `page.set_rotation(0/90/180/270)` | `/Rotate` 설정 |
| `page.add_highlight_annot(rects)`, `add_underline_annot`, `add_strikeout_annot`, `add_squiggly_annot` | 상자 하나 또는 여러 개(구절의 단어 상자)에 표시 주석. `content=`는 주석 메모 |
| `page.add_rect_annot(rect)`, `add_circle_annot(rect)` | 사각형·타원, `fill=`은 내부 색, `width=`는 선 두께 |
| `page.add_ink_annot([[(x, y), ...], ...])` | 자유 곡선 |
| `page.add_text_annot(point, text)` | 메모(스티키 노트) |
| `page.annots()`, `page.delete_annot(index)` | 주석 목록(`Annotation`: `index`·`type`·`rect`·`content`)과 삭제 |
| `page.insert_text(point, text, *, fontsize=11, fontfile=None, color=(0, 0, 0))` | 첫 줄 기준선이 `point`인 텍스트, `\n`으로 줄바꿈 |
| `page.insert_image(rect, *, filename=None, stream=None)` | 이미지를 `rect`에 맞춰 배치. JPEG는 다시 인코딩하지 않음 |
| `page.search_for(text, *, match_case=False, whole_word=False)` | 일치한 줄마다 표시 좌표의 `Box` 반환 |
| `page.replace_text(old, new, *, count=None, match_case=True, whole_word=False, area=None, fit="squeeze", align="start", fontfile=None)` | 현재 쪽의 일치 문구를 교체하고 `Replacement` 목록 반환 |
| `page.delete_text(target, *, match_case=True, whole_word=False)` | 문자열과 일치하거나 지정한 `Box`에 포함된 글자를 지우고 글자 수 반환 |
| `doc.replace_text(old, new, *, pages=None, **options)` | 전체 쪽 또는 선택한 쪽만 교체. `pages`는 0부터 시작하는 정수나 정수 목록이며 결과는 바뀐 쪽 번호별로 반환 |
| `doc.save(path, *, overwrite=False)`, `doc.tobytes()` | 현재 상태 저장. 기존 파일은 `overwrite=True`일 때만 원자적으로 교체하며, 열려 있는 입력 파일 자체에는 쓰지 않음(`cannot_overwrite_open_source`) |

- `engine_info()["text_editing"]`이 참인 번들 엔진에서 기존 텍스트를 편집할 수 있습니다. 쪽 내용의 원래 글자를 제거하고 뒤에 오는 글자의 위치를 유지합니다. `count`는 쪽별 교체 상한이고 `area`는 일치한 문구 전체를 포함해야 합니다.
- `fit="squeeze"`는 새 글자가 넓을 때 가로 배율을 최대 25% 줄입니다. `fit="error"`는 너비가 넘치면 오류를 내고 `fit="overflow"`는 원래 너비로 씁니다. `align`은 `start`, `center`, `end` 중 하나입니다.
- `Replacement`에는 `rect`, `old`, `new`, `font`, `fallback`, `scale`, `visible`이 들어 있습니다. 부분 포함 글꼴에 새 글자가 없으면 `fontfile`에 글꼴 파일을 지정할 수 있으며, 파일 전체가 포함됩니다.
- Form XObject, `/ActualText`, 세로쓰기, 여러 줄에 걸친 교체는 지원하지 않습니다. 메타데이터, 책갈피, 주석, 구조 트리에는 원래 문구가 남을 수 있으므로 민감 정보 가림에는 전용 도구를 사용합니다.
- 주석은 PDFium이 만든 외형(appearance) 스트림과 함께 저장되어 외형을 스스로 만들지 않는 뷰어에서도 보입니다.
- `insert_text`는 Latin-1 글자를 표준 Helvetica로 씁니다. 한글 등 다른 글자는 `fontfile=`에 TrueType/OpenType 파일이 필요하며 글꼴 전체가 포함됩니다(맑은 고딕 약 7.6 MB). 없으면 `fontfile_required_for_text`입니다.
- 편집한 뒤 같은 `Page` 객체의 추출 결과는 다시 계산됩니다. 쪽을 추가·삭제·이동한 뒤에는 이전 `Page` 객체가 `page_reference_stale`을 내므로 `doc[i]`로 다시 가져옵니다. `extract(workers=...)`와 주석 외형 병합은 편집된 현재 상태를 사용합니다.
- 병합한 쪽은 원본 문서의 객체를 계속 참조할 수 있어, `insert_pdf`는 원본의 메모리 사본을 문서가 닫힐 때까지 유지합니다. 경로로 준 원본 파일은 잠그지 않습니다.
- 내용 영구 삭제(가림, redaction)·양식 필드 입력·암호화 저장·메타데이터와 책갈피 수정은 아직 지원하지 않습니다.

### PyMuPDF 대응표

| PyMuPDF | sailing_pdf | 비고 |
| --- | --- | --- |
| `fitz.open(path)` / `fitz.open(stream=data, filetype="pdf")` | `sailing_pdf.open(path)` / `sailing_pdf.open(stream=data, filetype="pdf")` | 빈 새 문서(`fitz.open()`)는 미지원 |
| `len(doc)`, `doc.page_count`, `doc[i]`, `doc.load_page(i)` | 동일 | 음수 인덱스 지원 |
| `doc.metadata`, `doc.get_toc()` | 동일 | 같은 키 이름(`format`·`encryption`·`trapped` 제외), TOC는 `[level, title, page]` |
| `page.get_text()` | 동일 | **읽기 순서로 정렬**, 표 영역은 표 텍스트로 |
| 정렬하지 않은 `page.get_text()` | `page.get_text("raw")`, 문서 전체는 `extract_text(path)` | PDF 내용 순서 그대로 |
| `page.get_text("blocks")`, `page.get_text("words")` | 동일한 튜플 형식 | 좌표는 표시 페이지 왼쪽 위 기준 point |
| `page.get_text("dict")` | `page.get_text("dict")` | **다른 스키마**(`PageResult`) |
| `page.find_tables().tables[i].extract()` | `page.find_tables()[i].rows` | `Table.cells`(병합 셀), `Table.markdown`, `Table.bbox` 제공 |
| `page.get_pixmap(dpi=...)`, `pix.save()`, `pix.tobytes("png")` | 동일 | `save()`는 기존 파일을 덮어쓰지 않음 |
| `page.rect`, `page.rotation` | 동일 | `rect`는 `Box(x0, y0, x1, y1)` |
| 스캔 OCR | 기본 포함 한국어·영어 로컬 OCR | [OCR·THR·격리 안내](ocr-and-isolation.md) |
| `doc.insert_pdf`, `new_page`, `delete_page(s)`, `move_page`, `page.set_rotation` | 동일 | `insert_pdf`는 키워드 인수 |
| `page.add_highlight_annot` 등 `add_*_annot`, `page.annots()`, `page.delete_annot` | 비슷함 | 반환값은 주석 인덱스, `annots()`는 `Annotation` 목록 |
| `page.insert_text`, `page.insert_image`, `doc.save`, `doc.tobytes` | 비슷함 | 한글은 `fontfile=` 필요, `save`는 기본적으로 덮어쓰지 않음 |
| [`page.add_redact_annot(text=...)`와 `page.apply_redactions()`](https://pymupdf.readthedocs.io/en/latest/page.html#redactions) | `page.replace_text`, `page.delete_text` | PyMuPDF는 가림 주석을 적용합니다. sailing_pdf는 쪽의 텍스트 출력 연산자를 편집합니다. |
| 가림(redaction), 폼 입력, 서명, 암호화 저장, 다른 형식 | 미지원 | |

### 좌표와 번호

- `Page.number`는 0부터, `PageResult.number`는 1부터 시작합니다.
- JSON의 `schema_version`은 `1`입니다(0.3.4에서 표 블록의 `cells`가 추가됨).
- `blocks[].bbox`의 `{x, y, w, h}`는 **해당 DPI의 왼쪽 위 원점 픽셀**입니다.
- `blocks[].rect`, `page.rect`, `Table.bbox`, `TableCell.bbox`, `get_text("words"/"blocks")`, `LayoutResult`, `diagnostics.split_x`는 **표시 페이지 왼쪽 위 원점 point**입니다(`pixel = point × dpi / 72`).
- CropBox, `/Rotate`, Form XObject 변환을 좌표에 반영합니다.

## CLI

```bash
sailing-pdf document.pdf                         # Markdown을 stdout으로
sailing-pdf document.pdf --format text           # 일반 텍스트
sailing-pdf document.pdf --format json           # 구조화된 JSON
sailing-pdf document.pdf -o output --dpi 144     # Markdown + JSON + PNG/이미지
sailing-pdf big.pdf -o output --workers 8        # 여러 프로세스로 처리
sailing-pdf big.pdf --format text --no-tables --workers 8   # 가장 빠른 텍스트 전용
sailing-pdf protected.pdf --ask-password
sailing-pdf upload.pdf --timeout 30 --memory-mb 1024   # 격리 트리에서 문서 전체 30초·1 GiB 제한
```

- 자동화에서는 `--password-stdin`으로 UTF-8 비밀번호 한 줄을 전달합니다(명령행 인자로는 받지 않음).
- `--isolated`는 PDF 열기부터 전체 추출을 일회용 프로세스 트리에서 실행하고 기한이 지나면 트리 전체를 종료합니다(기본 60초·512 MiB). 충돌·시간·메모리를 가두는 격리이며 파일 시스템·네트워크 샌드박스는 아닙니다.
- `--timeout 초`(문서 전체 기한)와 `--memory-mb MiB`(Windows는 트리 전체 합계, POSIX는 프로세스별)는 이 격리 트리가 적용하므로 둘 중 하나만 줘도 `--isolated`가 켜집니다. 신뢰할 수 없는 업로드에 확실한 처리 시간 상한이 필요하면 이 경로를 쓰세요.
- `--worker-timeout 초`는 `--workers` 2 이상에서 worker 프로세스의 제한 시간(`Settings.worker_timeout`, 기본값은 제한 없음)입니다. worker 시작부터 재고 넘으면 `worker_timeout`으로 실패합니다. 쪽 수가 적어 worker를 쓰지 않는 문서에는 적용되지 않으며 격리를 켜지 않습니다.
- `--timeout`·`--worker-timeout`의 0 이하·`inf`·`nan`과 `--memory-mb`의 0 이하 값은 `invalid_settings`(종료 코드 `1`)로 실패합니다.
- 종료 코드는 성공 `0`, 추출 실패 `1`, 잘못된 사용 `2`입니다.
- 실패 시 stderr에는 `{"ok": false, "error": {"code": "..."}}`만 출력하며 문서 내용·비밀번호·경로를 넣지 않습니다. 내보내기 성공 시 stdout은 `{"ok": true, "pages": N}`입니다.

## 동시성과 workers

- PDFium은 문서가 달라도 스레드에 안전하지 않습니다. sailing_pdf는 모든 PDFium 호출을 프로세스 전역 락으로 직렬화하므로 스레드풀(FastAPI 등)에서 호출해도 크래시하지 않지만 병렬로 빨라지지는 않습니다. 처리량이 필요하면 `workers=N`을 쓰세요.
- 작업 프로세스는 multiprocessing이 아닌 별도 파이썬 하위 프로세스로 시작하므로 `if __name__ == "__main__":` 가드가 필요 없습니다. 쪽 수가 적으면 시작 비용을 피하려고 자동으로 순차 처리합니다.
- 같은 프로세스에서 pypdfium2를 직접 호출하는 코드는 이 락 밖에 있습니다.
- `workers`가 2 이상이면 `Settings(worker_timeout=초)`(CLI는 `--worker-timeout`)로 worker 프로세스 전체의 제한 시간을 둘 수 있습니다(기본값은 제한 없음). 넘으면 worker를 종료하고 이 호출이 만든 파일(worker가 이미 쓴 파일 포함)을 지운 뒤 `TimeoutError("worker_timeout")`을 냅니다. 실행 중 중단(Ctrl+C)도 같은 방식으로 정리합니다. worker 단계만 재므로 문서 전체 기한이 필요하면 격리 경로를 쓰세요.
- worker가 보내는 결과는 합쳐서 `max_json_bytes`를 넘을 수 없고, 넘으면 worker를 멈추고 `output_limit_exceeded`를 냅니다. 결과는 JSON의 절반 정도 크기로 전달되므로 JSON 한도 안의 결과는 모두 통과합니다.
- worker의 결과는 sailing_pdf 결과 타입만 복원하므로 worker 쪽 파서가 오염되어도 호출한 프로세스에서 코드가 실행되지 않습니다.

## 읽기 순서

- 글자별 PDFium 좌표로 행·줄·문단을 만들고, 양쪽에 반복되는 줄과 중앙 여백을 근거로 2단을 판정합니다. 넓은 제목·구분 행을 기준으로 영역을 나눠 **왼쪽 위→아래, 오른쪽 위→아래, 그다음 구분 행** 순서로 읽습니다. 문단은 세로 간격, 번호 제목, 글자 크기 변화(제목·캡션·각주)에서 나눕니다.
- 판정은 페이지마다 독립적입니다. 뒤쪽 양식·표 페이지가 앞쪽 논문 페이지에 영향을 주지 않습니다.
- `/Rotate` 페이지도 화면에서 글자가 왼쪽→오른쪽으로 읽히면 동일하게 처리합니다. 개발 버전은 똑바로 선 CJK 글자가 반복된 세로 열을 이루는 쪽에서 위쪽 띠부터, 각 띠의 오른쪽 열부터 아래로 읽습니다(`native_vertical_cjk`). 짧은 가로 머리말과 쪽 번호는 보존합니다. 방향·열 경계가 모호하거나 작업 한도를 넘으면 기존 콘텐츠 순서로 복귀합니다. 세로 표·루비와 임의의 혼합 조판까지 복원하는 기능은 아닙니다([원본 검증](web-real-cjk-vertical-2026-10-30.md)). 다른 비지원 방향은 PDFium의 콘텐츠 순서를 유지합니다.
- 가로 쪽 안의 회전된 글자(arXiv 여백 스탬프, 그래프의 세로 축 제목, 도식의 세로 라벨)는 가로 줄에 섞지 않고 쪽 끝에 온전한 문단으로 둡니다. 표 셀 안에 있으면 그 셀에 들어갑니다. 글자마다 돌려 그린 기울임체처럼 기준선이 수평인 글자는 그대로 본문에 남깁니다.
- 3단 이상 산문 쪽(IRS 안내서, 통계 보고서 등)은 `multi_column`으로 판정해 전폭 제목 아래 영역마다 왼쪽 단부터 읽습니다. 짧은 셀이 줄지어 있는 표 쪽은 행 순서를 유지합니다.
- 채워진 양식 값과 텍스트 주석은 제자리에서 읽습니다(예: "Applicant name: Jane Q Example"). PDFium의 주석 평탄화를 같은 파일의 두 번째 사본에서 수행하고, 원래 쪽의 글자가 하나라도 사라지면 평탄화 결과를 쓰지 않습니다. 원본 파일은 바뀌지 않습니다.
- 괘선 표는 PDFium 벡터 경로에서, 무괘선 표는 짧은 셀이 3행·3열 이상 정렬된 경우에만 찾습니다. 괘선 셀이 있는 쪽에서는 괘선 셀 위·아래·사이의 띠에서 무괘선 표를 찾되, 안으로 세로 괘선이 지나가거나(도식의 상자) 격자의 40% 미만만 채워진(흩어진 라벨, 짧게 끊긴 문장) 후보는 표로 보지 않습니다. 표 영역은 본문에서 빼고, 표·이미지는 단 순서를 유지하며 삽입합니다. 슬라이드 테두리·한 칸짜리 상자는 표로 보지 않습니다.

## 진단과 경고

정렬된 `•` 항목이나 짧은 라틴 문자 콜론 라벨이 반복되는 네이티브 문단은 항목별로
나누고 이어지는 줄은 유지합니다. 작은 하단 왼쪽 날짜도 별도 줄의 위치·크기 근거가
있을 때 분리합니다(`native_paragraph_boundaries_restored`). 원본 글리프와 단어 상자·
전역 순서는 보존하지만 새 문단에 따라 블록 번호가 달라질 수 있습니다. 원문이 직접
이어진 대문자 하이픈 줄바꿈은 텍스트에서 붙이며 원문 공백은 유지합니다. 작업 한도
초과 시 `native_paragraph_structure_limit_exceeded`와 함께 원래 구조를 보존합니다.
임의 목록·머리말·꼬리말의 일반 복원은 아닙니다([PDF/PPTX 원본 검증](web-real-native-paragraphs-2026-11-01.md)).

한글 가운데점 복합어가 다음 줄로 이어지고 원본 인덱스·CR/LF·크기와 위치가 확인되면
문단 구성 때 추가된 공백만 제거합니다(`native_korean_connector_joined`). 원문 공백과
글리프·단어 상자는 보존하며 단어 API의 물리적 줄 조각은 유지합니다. 한도 초과 시
`native_korean_connector_limit_exceeded`를 남깁니다. 임의 한글 어휘의 줄바꿈을 붙이는
기능은 아닙니다([KDI 원본 검증](web-real-korean-connectors-2026-11-02.md)).

개발 중인 버전은 Unicode 매핑 실패가 확인된 일부 TeX 수학 글꼴에서 내장 Encoding과
실제 글자 모양을 함께 대조해 합 기호와 프라임 등을 복원합니다(`native_math_mapping_restored`).
정상 숫자 `0`은 변경하지 않습니다. 작은 후보만 제한적으로 높은 배율로 대조하고,
조회 횟수를 제한하며 글꼴·이미지 한도를 공유합니다. 실패·불확실·한도 초과 경고가 함께 있으면 일부 후보는
복원되지 않은 상태입니다([프라임 원본 검증과 한계](web-real-math-primes-2026-11-01.md)).

부정 슬래시가 숫자 `6`으로 잘못 매핑된 경우도 글꼴·잉크·정상 등호의 겹침을 확인하면
최종 줄과 단어에서 `≠`로 표시합니다(`native_math_overlay_restored`). 두 원본 글리프와
좌표는 유지합니다. `native_math_overlay_confirmed`는 글꼴 쌍의 확인, `unapplied`·
`limit_exceeded`는 최종 표현에 적용하지 못한 상태를 뜻합니다([원본 검증](web-real-math-negation-2026-11-01.md)).

우측 번호가 명시된 일부 라틴·그리스 문자 수식은 원본 위치와 보이는 분수선을 확인해
분수·첨자·연산 범위를 `\frac{분자}{분모}`, `_{첨자}`, `^{첨자}`, `\substack{조건\\조건}`으로
표시합니다(`native_math_structure_restored`). 단어 API도 분수 등 구조화된 항을 반환하므로
수식 안의 단어 수·상자는 이전 시각 토큰과 달라질 수 있습니다. 원본 글리프는 보존합니다.
`native_math_structure_uncertain`·`native_math_structure_limit_exceeded`이면 해당 문단의
구조는 보존하며, 텍스트 전용 경로에서 필요한 선분을 다시 읽지 못하면
`native_math_geometry_needed`가 남습니다. 번호 없는 수식·중첩 분수·행렬·일반 LaTeX
렌더링은 보장하지 않습니다([실제 세 수식 검증과 한계](web-real-math-structure-2026-11-01.md)).

개발 중인 버전은 같은 본문 문단에서 원본 문자 인덱스가 직접 이어지거나 CR/LF 두
문자만 사이에 있고 크기·위치가 첨자와 일치하는 짧은 분리 줄을 해당 단어에 붙입니다(`native_inline_scripts_restored`).
텍스트·Markdown·단어 API는 `224^{2}`, `g_{θ_{s}}`처럼 첨자 관계를 표시하고,
글리프의 원문 문자·좌표는 보존합니다. 첨자에 붙어 읽히던 뒤 단어는 원문 CR/LF와
실제 가로 간격을 모두 확인할 때 분리합니다([후속 원본 검증](web-real-inline-breaks-2026-11-01.md)). 별도 수식·짧은 표 셀·원본 순서가 모호한 경우는
대상에서 제외합니다. 전체 수식 파서가 아니며 [실제 원본 검증과 한계](web-real-inline-scripts-2026-11-01.md)를 참고하세요.

반복되는 세로 구분선만 있는 가로쓰기 비교 자료도 짧은 텍스트가 세 열 이상에 반복되고
선분 끝점이 일치할 때 표로 복원할 수 있습니다(`native_vertical_rule_table`). 숫자 눈금·
문장형 다단·선을 가로지르는 글자는 이 경로에서 제외합니다. 세로쓰기 표의 일반 지원은
아닙니다([원본 검증](web-real-open-columns-2026-10-30.md)).

개발 버전은 같은 문단에서 한자 위의 작은 가나와 원본 문자 슬롯이 함께 확인되면,
해당 발음 주석을 본문 줄 뒤에 보존합니다(`native_ruby_reading_order`). 주석을 삭제하거나
원문에 없는 괄호를 만들지 않습니다. 주석 없는 가로 문서는 기존 순서를 유지하며,
모호한 대응과 작업 한도 초과는 원래 결과를 보존합니다. HTML 루비 태그나 세로 루비의
일반 복원은 아닙니다([문화청 원본 검증](web-real-cjk-ruby-2026-10-30.md)).

`native_panels`와 `native_panel_order`는 반복되는 네이티브 도형 경계를 확인해 각 패널의 제목·본문을 함께 읽었음을 뜻합니다. 가로 괘선만 있는 표는 짧은 셀의 반복 열 정렬도 확인될 때 복원합니다. 빈 열·병합 셀의 근거가 부족하면 본문으로 보존합니다. [복잡한 공개 실문서 검증](web-real-review-2026-10-29.md)을 참고하세요.

개발 중인 버전의 자동 모드는 글자 폭 불일치로 손상된 네이티브 합자 매핑이 의심되는 쪽에서 텍스트 개체의 원본 픽셀을 재검사합니다. 두 보간 OCR이 나머지 글자·숫자·문장부호를 그대로 보존하며 같은 합자 확장에 동의할 때만 반영합니다. `native_mapping_refined` 경고와 `hybrid` 블록 출처로 표시하며, 쪽당 최대 32개 개체·64프레임은 기존 OCR 시간·픽셀 한도 안에서 동작합니다. `ocr="off"` 또는 `ocr_refine=False`이면 이 재검사를 하지 않습니다. [실문서 교정·검증 결과](web-real-native-mapping-2026-10-29.md)를 참고하세요.

소문자 사이의 제어문자로 누락된 슬롯도 실제 글자 상자·중앙 잉크·두 OCR의 동일한
1~3자 결과와 정확한 주변 원문이 확인될 때만 복원합니다. 모호한 정렬은 거부하고 같은
32개 개체·64프레임 한도를 공유합니다. [제어문자 매핑의 실제 원본 검증](web-real-control-mapping-2026-10-30.md)을 참고하세요.

같은 쪽에서 내부 대문자의 폭 불일치가 확인된 글꼴·문자 조합은 짧은 단어 첫머리에서도
후보로 확인합니다. 같은 글꼴과 별도의 폭 불일치, 두 보간 OCR의 동일한 확장·주변 문자
보존이 모두 필요합니다. 정상 대문자를 일괄 치환하지 않으며 같은 객체·프레임·픽셀·기한
예산을 공유합니다([실제 PDF/PPTX 각주 검증](web-real-initial-ligature-2026-11-01.md)).

재인식용 확대 프레임은 TIFF 압축 후 모델 호출 전에 픽셀 버퍼를 해제하고 크기 정보만
남깁니다. 네이티브 문자·단어·영역·문맥·축 재인식에 적용하며, 원본 이미지와 필요한
TIFF 입력은 유지합니다. 사용한 프레임·픽셀의 예산은 계속 차감합니다. 이는 버퍼 수명
개선이며 전체 최대 메모리 절감량을 측정한 결과는 아닙니다([원본 검증](web-real-encoded-frame-release-2026-11-01.md)).

전체 페이지 OCR도 후보 판정부터 이미지 준비·인식·보정을 같은 시간 예산으로 처리합니다.
만료되면 다음 렌더·이미지 준비·모델을 시작하지 않습니다. 최초 인식 전에는 네이티브
출력을 보존하고, 선택적 보정 중에는 이미 완료한 OCR과 해당 시간 초과 경고를 남깁니다.
개별 PDFium·Pillow 연산의 선점은 보장하지 않습니다([실제 혼합 슬라이드 기한 검사](web-real-recover-deadline-2026-11-01.md)).

첫 OCR 신뢰도가 낮고 회전 보정이 없는 경우, 선택적 보정은 이미지 안의 반복·정렬된
작은 색상 글자도 확인합니다. 색 차이의 두 줄 이상이 있고 두 확대 보간의 문자·행·위치가
일치하며 모든 단어 신뢰도가 90 이상일 때만 추가합니다(`ocr_color_text_restored`). 이미
읽은 영역과 네이티브 글자는 보존하며 기존 프레임·픽셀·기한을 공유합니다. 흰 글자·한 줄
라벨·임의 그림의 일반 OCR 복원은 아닙니다([실제 원본과 한계](web-real-color-text-2026-11-02.md)).

흰 바탕의 가는 차트 선이 여러 행을 잇는 경우 분산 라벨 OCR을 선택하고, 반복된 축을 픽셀로 확인해 차트마다 눈금을 행 순서로 묶습니다. 짧은 범례 코드의 모호한 글자→숫자 교정은 반복 형식과 두 확대 OCR의 일치·신뢰도 상승을 모두 요구하며, 이미 읽힌 숫자는 바꾸지 않습니다. 기존 영역 재검사의 시간·64프레임·픽셀 한도를 공유합니다. [실제 차트의 라벨·순서 검증](web-real-chart-2026-10-29.md)에 실패한 세로 축 라벨도 함께 기록합니다.

뒤에 그려진 불투명 사각형이 네이티브 글자를 덮고 최종 픽셀에도 글자 획이 없으면 `native_occluded_text_removed`로 알리고 보이지 않는 글자만 제외합니다. 이 검사는 OCR 없이 동작하며 복잡한 중첩 Form, 큰 이미지·벡터, 부분 가림의 완전한 판정은 지원하지 않습니다. 제한에 걸리거나 픽셀 확인에 실패하면 원래 글자를 보존합니다.

겹친 차트 선·다른 라벨 때문에 판정이 어려우면 해당 텍스트 객체의 활성 상태를 메모리에서 잠시 바꿔 픽셀을 비교합니다. 원상 복구한 렌더가 최초와 같고, 비활성 상태에서도 해당 글자 영역의 픽셀이 그대로일 때만 제외합니다. 기본 검사와 합해 쪽당 64회 렌더·100만 픽셀·2초 안에서 동작하며 OCR이나 파일 저장을 하지 않습니다. API가 없으면 불확실한 글자는 보존합니다. [원본의 픽셀 대조와 실패 복구 검증](web-real-differential-2026-10-29.md)을 참고하세요.

진단 `kind`: `two_column`, `single_column`, `blank`, `multi_column`, `regional`, `native_panels`, `rotated_text`, `ocr`, `hybrid_ocr`, `unsupported_layout`, `unsupported_rotation`, `unsupported_text_direction`, `unsupported_xfa`, `unreadable`. `native_panels`·`native_panel_order`는 반복된 벡터 패널의 제목·본문 묶음을 복원한 결과입니다. `rotated_text`는 글자 각도와 진행 방향을 확인해 OCR 없이 복원한 네이티브 본문입니다. 반환 좌표는 원본 쪽 기준입니다. OCR·지역별 레이아웃은 THR 전략과 블록별 구역 경로를 반환합니다([상세](ocr-and-isolation.md)).

전체 XFA 서식은 `unsupported_xfa`와 `xfa_dynamic_content_not_extracted`로 표시합니다.
반환 텍스트·페이지 수·이미지는 정적 대체 화면일 수 있으며 동적 서식 본문을 읽었다는 뜻이 아닙니다.
XML·스크립트 기반 폼 레이아웃을 실행하지 않고, `ocr='force'`도 대체 화면 재인식은 생략합니다.
보이는 정적 텍스트는 보존하며 `find_tables(strict=True)`는 위 경고로 예외를 냅니다.
정적 PDF 페이지를 가진 XFAF 유형의 서식은 계속 추출하지만 동적 계산·필드 의미까지 검증하지는 않습니다.
완료 여부는 JSON의 `diagnostics`를 확인하십시오. 일반 텍스트 출력만으로는 경고가 전달되지 않습니다.

이미지 내보내기는 필터에서 제외되는 텍스트·벡터·Form도 포함해 쪽당 최대 100,000개 개체와 15단계 탐색을 공유합니다. 한도를 넘으면 `image_object_limit_exceeded` 경고와 함께 해당 쪽의 남은 이미지 탐색을 중단합니다. 이미 추출한 본문과 이미지 결과는 유지됩니다.

원래 비율을 유지한 정방향 비 JPEG 이미지는 원본의 정확한 픽셀 크기로 렌더링해 부동소수점 오차에 따른 확대·재표본화를 피합니다. 마스크와 클리핑은 계속 적용합니다. [실제 원본의 픽셀 보존 검증](web-real-original-image-pixels-2026-10-30.md).

이미 올바른 유니코드 문자로 풀린 `ff`·`fi` 등의 합자는 OCR 없이 보존합니다. 같은 위치의 문자를 중복으로 지우기 전에 소유 개체와 원점을 확인하며, 알 수 없는 공유 문자 조합은 남기고 겹침을 경고합니다. [정상 합자 보존 검증](web-real-native-text-clusters-2026-10-31.md).

주요 경고: `no_text_layer`, `low_column_confidence`, `more_than_two_columns`, `text_orientation_corrected`, `rotation_not_supported`, `text_direction_not_supported`, `rotated_tables_not_extracted`, `text_direction_tables_not_extracted`, `partially_clipped_table_not_extracted`, `table_detection_failed`, `vector_graphics_too_complex_for_tables`, `text_too_complex_for_tables`, `table_only_page`, `page_load_failed`, `page_not_rendered`, `image_skipped_pixel_limit`, `image_object_limit_exceeded`, `image_extraction_failed`.

이미지의 부모 Form·페이지 변환은 축 회전·반사는 픽셀 전치로, 일반 각도·기울임·비균일 배율은 한도 내 역변환으로 적용합니다. 변환된 JPEG는 PNG로 저장합니다. 디코딩 전 최종 크기 예산을 확인하고, 과도한 크기는 `image_skipped_pixel_limit`, 특이하거나 표현할 수 없는 변환은 `image_external_transform_not_applied`로 건너뜁니다. [검증 범위](web-real-image-affine-2026-10-31.md).

JPEG 원본 바이트 유지는 기본 DeviceRGB·DeviceGray로 확인된 경우에 한합니다. CMYK·ICC 등 복합 색공간이나 확인할 수 없는 색공간은 기존 PDF 렌더링을 PNG로 보존합니다. 특수 Decode·EXIF와 모든 프로파일의 색 일치를 보장하지는 않습니다. [실제 색상 검증](web-real-jpeg-color-2026-10-31.md).

## 한계와 처리 제한

- `text_scale_normalized`는 극소·대형 글자에서 내부 레이아웃 단위를 정규화했음을 뜻합니다. 본문·단어·표 셀의 반환 좌표는 원본 쪽 기준입니다. 균일한 90·180·270도 네이티브 표도 글자 각도와 진행 방향이 확인되면 OCR 없이 복원합니다.
- PDFium이 열지 못하는 손상 파일은 `pdf_open_failed`로 실패합니다. pdf.js 회귀 코퍼스 678개 중 8개가 해당하며, PyMuPDF가 내용을 복구하는 것은 그중 Brotli 압축(PDF 2.0 신규 필터) 파일 1개입니다.
- 스캔 위주의 쪽에는 기본 포함된 한국어·영어 OCR과 THR 읽기 순서 복원을 적용합니다. 엔진·데이터는 pip 설치에 포함되며 실행 중 다운로드하지 않습니다([설정](ocr-and-isolation.md)).
- 구역별 단 변화·겹친 OCR 상자·패널·번호 조각을 처리합니다. 구조가 모호한 자유 배치나 저품질 스캔의 완전한 순서는 보장하지 않으며 진단을 확인해야 합니다.
- 일반 직사각형 표의 첫 행을 Markdown 헤더로 씁니다. 병합 표의 HTML 출력은 첫 행을 임의로 헤더로 지정하지 않습니다. 실제로 빈 셀은 글자가 ""인 셀이고, 어느 셀도 덮지 않는 위치(ㄱ자 표의 빈 모서리 등)에는 셀이 없습니다. 그려진 괘선이 겹치면 셀도 겹칠 수 있습니다. CropBox에 걸친 표는 제외하고 경고합니다.
- JPEG도 픽셀 한도 내에서 렌더링해 알파를 확인합니다. 개체의 행렬이 양의 축정렬이고 불투명하면 원본 JPEG 바이트를 유지합니다. 회전·반사·기울임 또는 마스크·클리핑에 따른 투명도가 있으면 렌더링한 PNG를 저장합니다. JPEG에도 `max_image_pixels`와 디코딩 전 총 픽셀 한도를 적용하므로 종전의 무디코딩 복사보다 비용이 추가됩니다. [실제 마스크 검증](web-real-jpeg-masks-2026-10-31.md), [원본 방향 검증](web-real-jpeg-orientation-2026-10-31.md).

### 기본 제한

| 항목 | 기본값 |
| --- | --- |
| PDF 크기 · 쪽 수 | 1 GiB · 10,000쪽 |
| 페이지당 글자 | 40만 |
| 페이지 PNG · 디코딩 이미지 | 각 4천만 픽셀 |
| 내보내기 누적 | 100억 픽셀 · 10만 이미지 |
| 본문 + Markdown 누적 | 6,400만 글자 |
| JSON | 256 MiB |
| DPI | 36–300 |

- 문서 단위 한도를 넘으면 잘라내지 않고 실패합니다. 쪽 하나·이미지 하나의 문제(로드 실패, 렌더·디코딩 한도 초과, 렌더할 영역이 없는 쪽)는 그 항목만 건너뛰고 해당 쪽 경고로 알립니다.
- 표 탐지는 쪽마다 전체 페이지/Form 탐색 객체 10만 개, 중첩 깊이 15, 선분 25만 개, 괘선 교점 10만 개, 단계별(교점 검사·셀 탐색·글자 배정) 작업 400만 회로 제한합니다. 객체 예산은 텍스트·이미지·빈 Form·빈 핸들도 포함하며 자식 조회 전에 공유 예산에서 차감합니다. 넘거나 객체 수가 음수이면 부분 선 결과를 버리고 `vector_graphics_too_complex_for_tables`(무괘선 표는 `text_too_complex_for_tables`) 경고를 내며, 글자는 본문에 그대로 남습니다. 관측한 일부 문서의 여유를 모든 PDF에 대한 보장으로 해석하지 않습니다.

```python
settings = sailing_pdf.Settings(max_pages=100, max_pdf_bytes=50 * 1024 * 1024)
result = sailing_pdf.extract("document.pdf", settings=settings)
```

신뢰할 수 없는 PDF에는 `extract(..., isolated=True)` 또는 `extract_isolated()`(CLI는 `--isolated`·`--timeout`·`--memory-mb`)를 사용하세요. PDF 열기부터 별도 프로세스에서 실행하고 기본 60초·512 MiB 제한과 프로세스 트리 종료를 적용합니다. 문서 전체 처리 시간을 제한하는 설정은 이 경로의 `isolation_timeout`뿐입니다(`worker_timeout`은 worker 단계만 제한). OS 권한 샌드박스와는 다릅니다([상세](ocr-and-isolation.md)).

## 개발

```bash
python -m pip install -e ".[test]"
python setup.py build_ext --inplace   # 선택: 네이티브 코어 (엔진 바이너리가 있으면 함께 배치)
python -m pytest
SAILING_PDF_ENGINE=pypdfium2 python -m pytest   # 대체 엔진 경로
python benchmarks/reading_order.py
python benchmarks/tables.py                  # 표 탐지·구조·셀 채점 (--labels 폴더: 직접 라벨한 문서)
python benchmarks/conservation.py your.pdf   # 글자 손실·중복 검사
python tools/vendor_pdfium.py   # 엔진 바인딩 재생성 (pypdfium2 5.14.0 기준)
```

- 기존 합성 PDF 회귀 검사와 별도로 `tests/test_web_real.py`는 공식 발행처의 원본 PDF를 SHA-256으로 확인해 직접 검사합니다. `python benchmarks/web_corpus.py --download`로 원본 캐시를 준비하며 캐시가 없으면 해당 검사만 건너뜁니다. 새 실문서 정확도·성능 검증은 생성 PDF를 쓰지 않습니다. 한글 회귀 테스트의 폰트는 Windows의 맑은 고딕을 사용하며 다른 OS에서는 `SAILING_PDF_TEST_FONT`로 지정합니다.
- `tests/test_native.py`는 네이티브 코어와 순수 파이썬의 결과가 같은지 비교합니다.
- 테스트는 위 명령으로 로컬에서 실행합니다. GitHub Actions는 push·PR·예약 실행 없이 수동 실행만 지원합니다. 플랫폼별 엔진·wheel이 필요할 때 `release.yml`을 직접 실행하며, `v*` 태그를 지정해 수동 실행하면 릴리스에 첨부합니다.

## 라이선스

**sailing_pdf의 자체 소스 코드는 Apache License 2.0으로 배포합니다**(Copyright 2026 Aminoragit). 전문은 [LICENSE](../LICENSE), 출처는 [NOTICE](../NOTICE), 제3자 구성 요소는 [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md)를 확인하세요. 법률 자문이 아니므로 배포 형태별 의무는 직접 확인하세요.

**향후 버전의 자체 코드 라이선스는 변경될 수 있습니다.** 변경은 해당 버전에 명시하며, 이미 Apache-2.0으로 배포된 버전에서 부여한 권리를 소급 취소하지 않습니다. 변경 가능한 범위는 저작권자가 재라이선스할 권한을 가진 코드에 한합니다. 외부 기여 코드와 제3자 의존성은 각각의 권리와 라이선스를 따릅니다.

| 구성 요소 | 역할 | 원래 라이선스 |
| --- | --- | --- |
| sailing_pdf (내부 paper_columnfix, tables 포함) | API·레이아웃·표 탐지 | Apache-2.0 |
| sailing 엔진: [PDFium](https://pdfium.googlesource.com/pdfium/) + [텍스트 추출 패치](../pdfium/README.md) | 내장 PDF 엔진 (`sailing_pdf/_pdfium`, 릴리스 wheel) | BSD-3-Clause 및 빌드에 포함된 제3자 라이선스 (`sailing_pdf/_pdfium/licenses/pdfium`) |
| 엔진 바인딩·헬퍼 ([pypdfium2](https://github.com/pypdfium2-team/pypdfium2)에서 가져와 패키지 이름만 바꿈) | `sailing_pdf/_pdfium` | Apache-2.0 OR BSD-3-Clause (`sailing_pdf/_pdfium/licenses/pypdfium2`) |
| [pypdfium2](https://github.com/pypdfium2-team/pypdfium2) | 내장 엔진이 없는 설치의 대체 엔진 | Apache-2.0 OR BSD-3-Clause |
| [Pillow](https://github.com/python-pillow/Pillow) | 이미지 버퍼·인코딩 | MIT-CMU (HPND 계열) |

표 탐지는 pdfplumber(MIT)가 문서화한 방법을 PDFium 위에 다시 구현했으며 pdfplumber는 의존성이 아닙니다(고지는 THIRD_PARTY_NOTICES.md). 바이너리·wheel·실행 파일·컨테이너로 재배포할 때는 LICENSE/NOTICE와 `sailing_pdf/_pdfium/licenses`의 엔진 고지문을 함께 보존하세요. [pypdfium2 라이선스 안내](https://github.com/pypdfium2-team/pypdfium2#licensing)
