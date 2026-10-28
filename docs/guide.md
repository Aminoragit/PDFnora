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
python -m pip install "git+https://github.com/Aminoragit/sailing_pdf.git@main"
```

자동 설치 지원: Windows x64, Linux x86_64·aarch64(glibc 2.27 이상), macOS 15 이상(Intel·Apple silicon). OCR 의존성의 사전 빌드 wheel 기준이며 Windows ARM64·32비트와 더 오래된 OS는 자동 설치 지원 대상이 아닙니다. 아래 `0.3.4` 파일명과 플랫폼 태그는 이전 릴리스의 예시입니다.

### 릴리스 wheel

[GitHub 릴리스](https://github.com/Aminoragit/sailing_pdf/releases)에서 플랫폼에 맞는 wheel을 받아 설치합니다(SHA-256은 릴리스 페이지에 있습니다). wheel은 저장소에 두지 않습니다.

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

## 내보내기 결과

```python
result = sailing_pdf.extract("document.pdf", "output", workers=8)
```

```text
output/
  document.md          # 읽기 순서가 보정된 본문, 표, 상대 이미지 링크
  document.json        # 페이지, 블록, 좌표, 표 셀, 진단 결과
  page-0001.png        # 페이지 미리보기 (render_pages=False / --no-render로 제외)
  image-<sha256>.jpg   # 임베디드 JPEG는 원본 바이트 그대로
  image-<sha256>.png   # 그 밖의 임베디드 이미지 (extract_images=False / --no-images로 제외)
```

- `output`은 새 디렉터리이거나 비어 있어야 하고(없는 상위 디렉터리는 만듭니다), 기존 파일을 덮어쓰지 않습니다. 같은 이미지는 문서 내에서 한 번만 저장합니다.
- 경로 대신 `bytes`나 바이너리 스트림도 받습니다: `sailing_pdf.open(data)`, `sailing_pdf.open(stream=data, filetype="pdf")`, `sailing_pdf.extract(data)`.
- `document_files=False`를 주면 `document.json`·`document.md`를 쓰지 않습니다. 반환된 결과를 직접 쓰고 이미지 파일만 필요할 때(서비스에 붙일 때) 씁니다.
- 블록 순서는 `dpi`와 관계없이 같고, `dpi`는 픽셀 좌표와 페이지 이미지 크기만 바꿉니다.
- `document.json`은 쪽 단위로 이어 쓰므로 JSON 전체를 메모리에 만들지 않습니다(940쪽 문서에서 JSON 쓰기의 최대 메모리 69 MiB → 1 MiB, 출력은 바이트 단위로 같음). 한도를 넘으면 즉시 멈추고 쓰던 파일을 지웁니다. 문자열을 돌려주는 `to_json()`은 전체 문자열이 필요하므로 그만큼 메모리를 씁니다.

## API

| API | 동작 |
| --- | --- |
| `open(source, *, password="", settings=None)` | 경로·bytes·스트림을 여는 읽기 전용 `Document`, `with` 권장 |
| `doc.metadata`, `doc.get_toc()`, `doc.name` | 문서 정보, 책갈피, 경로(메모리 입력이면 빈 문자열) |
| `page.get_text("text" / "markdown" / "dict" / "blocks" / "words")` | 표 중복을 제거한 읽기 순서 텍스트와 구조 |
| `page.find_tables(strict=False)` | `TableList`(`Table` 튜플 + `warnings`): `rows` / `cells` / `content` / `markdown` / `bbox`. 경고가 없고 비어 있으면 표가 없는 쪽이고, `strict=True`면 일부를 찾지 못한 쪽에서 첫 경고로 `ValueError`를 냅니다 |
| `page.get_pixmap(dpi=96)` | `Pixmap`: `save()` / `tobytes(output)` / `to_pil()` / `close()` |
| `page.extract(dpi=96)` | `PageResult` |
| `extract(source, output_dir=None, *, dpi=96, workers=1, tables=True, ...)` | `DocumentResult`: `text` / `markdown` / `pages` / `to_dict()` / `to_json()` |
| `analyze_pdf(source, settings=None, password="")` | 텍스트 레이아웃만 분석(`LayoutResult`) |

같은 `Page` 객체에서 부르는 메서드는 글자·줄·표 계산을 공유합니다. 호출 순서와 관계없이 결과가 같고, 쪽마다 `words`·`text`·`find_tables()`·`markdown`을 차례로 부르면 9개 문서에서 0.3.3의 0.38배 시간입니다.

표의 `rows`와 Markdown은 병합 셀을 빈 칸이 있는 직사각형 행렬로 보이고(병합 셀의 글자는 첫 칸에), 병합 범위는 `Table.cells`와 JSON `blocks[].cells`의 `row_span`·`column_span`에 있습니다.

```python
for table in page.find_tables():
    for cell in table.cells:
        print(cell.row, cell.column, cell.row_span, cell.column_span, cell.text)
```

### PyMuPDF 대응표

| PyMuPDF | sailing_pdf | 비고 |
| --- | --- | --- |
| `fitz.open(path)` / `fitz.open(stream=data, filetype="pdf")` | `sailing_pdf.open(path)` / `sailing_pdf.open(stream=data, filetype="pdf")` | 읽기 전용 |
| `len(doc)`, `doc.page_count`, `doc[i]`, `doc.load_page(i)` | 동일 | 음수 인덱스 지원 |
| `doc.metadata`, `doc.get_toc()` | 동일 | 같은 키 이름(`format`·`encryption`·`trapped` 제외), TOC는 `[level, title, page]` |
| `page.get_text()` | 동일 | **읽기 순서로 정렬**, 표 영역은 표 텍스트로 |
| `page.get_text("blocks")`, `page.get_text("words")` | 동일한 튜플 형식 | 좌표는 표시 페이지 왼쪽 위 기준 point |
| `page.get_text("dict")` | `page.get_text("dict")` | **다른 스키마**(`PageResult`) |
| `page.find_tables().tables[i].extract()` | `page.find_tables()[i].rows` | `Table.cells`(병합 셀), `Table.markdown`, `Table.bbox` 제공 |
| `page.get_pixmap(dpi=...)`, `pix.save()`, `pix.tobytes("png")` | 동일 | `save()`는 기존 파일을 덮어쓰지 않음 |
| `page.rect`, `page.rotation` | 동일 | `rect`는 `Box(x0, y0, x1, y1)` |
| 스캔 OCR | 기본 포함 한국어·영어 로컬 OCR | [OCR·THR·격리 안내](ocr-and-isolation.md) |
| 편집, 주석, 폼, 서명, 다른 형식 | 미지원 | |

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
```

- 자동화에서는 `--password-stdin`으로 UTF-8 비밀번호 한 줄을 전달합니다(명령행 인자로는 받지 않음).
- 종료 코드는 성공 `0`, 추출 실패 `1`, 잘못된 사용 `2`입니다.
- 실패 시 stderr에는 `{"ok": false, "error": {"code": "..."}}`만 출력하며 문서 내용·비밀번호·경로를 넣지 않습니다. 내보내기 성공 시 stdout은 `{"ok": true, "pages": N}`입니다.

## 동시성과 workers

- PDFium은 문서가 달라도 스레드에 안전하지 않습니다. sailing_pdf는 모든 PDFium 호출을 프로세스 전역 락으로 직렬화하므로 스레드풀(FastAPI 등)에서 호출해도 크래시하지 않지만 병렬로 빨라지지는 않습니다. 처리량이 필요하면 `workers=N`을 쓰세요.
- 작업 프로세스는 multiprocessing이 아닌 별도 파이썬 하위 프로세스로 시작하므로 `if __name__ == "__main__":` 가드가 필요 없습니다. 쪽 수가 적으면 시작 비용을 피하려고 자동으로 순차 처리합니다.
- 같은 프로세스에서 pypdfium2를 직접 호출하는 코드는 이 락 밖에 있습니다.
- `workers`가 2 이상이면 `Settings(worker_timeout=초)`로 worker 프로세스 전체의 제한 시간을 둘 수 있습니다(기본값은 제한 없음). 넘으면 worker를 종료하고 이 호출이 만든 파일(worker가 이미 쓴 파일 포함)을 지운 뒤 `TimeoutError("worker_timeout")`을 냅니다. 실행 중 중단(Ctrl+C)도 같은 방식으로 정리합니다.
- worker가 보내는 결과는 합쳐서 `max_json_bytes`를 넘을 수 없고, 넘으면 worker를 멈추고 `output_limit_exceeded`를 냅니다. 결과는 JSON의 절반 정도 크기로 전달되므로 JSON 한도 안의 결과는 모두 통과합니다.
- worker의 결과는 sailing_pdf 결과 타입만 복원하므로 worker 쪽 파서가 오염되어도 호출한 프로세스에서 코드가 실행되지 않습니다.

## 읽기 순서

- 글자별 PDFium 좌표로 행·줄·문단을 만들고, 양쪽에 반복되는 줄과 중앙 여백을 근거로 2단을 판정합니다. 넓은 제목·구분 행을 기준으로 영역을 나눠 **왼쪽 위→아래, 오른쪽 위→아래, 그다음 구분 행** 순서로 읽습니다. 문단은 세로 간격, 번호 제목, 글자 크기 변화(제목·캡션·각주)에서 나눕니다.
- 판정은 페이지마다 독립적입니다. 뒤쪽 양식·표 페이지가 앞쪽 논문 페이지에 영향을 주지 않습니다.
- `/Rotate` 페이지도 화면에서 글자가 왼쪽→오른쪽으로 읽히면 동일하게 처리합니다. 세로쓰기·옆으로 누운 글자·오른쪽→왼쪽 문자가 주를 이루는 쪽은 PDFium의 콘텐츠 순서를 유지합니다.
- 가로 쪽 안의 회전된 글자(arXiv 여백 스탬프, 그래프의 세로 축 제목, 도식의 세로 라벨)는 가로 줄에 섞지 않고 쪽 끝에 온전한 문단으로 둡니다. 표 셀 안에 있으면 그 셀에 들어갑니다. 글자마다 돌려 그린 기울임체처럼 기준선이 수평인 글자는 그대로 본문에 남깁니다.
- 3단 이상 산문 쪽(IRS 안내서, 통계 보고서 등)은 `multi_column`으로 판정해 전폭 제목 아래 영역마다 왼쪽 단부터 읽습니다. 짧은 셀이 줄지어 있는 표 쪽은 행 순서를 유지합니다.
- 채워진 양식 값과 텍스트 주석은 제자리에서 읽습니다(예: "Applicant name: Jane Q Example"). PDFium의 주석 평탄화를 같은 파일의 두 번째 사본에서 수행하고, 원래 쪽의 글자가 하나라도 사라지면 평탄화 결과를 쓰지 않습니다. 원본 파일은 바뀌지 않습니다.
- 괘선 표는 PDFium 벡터 경로에서, 무괘선 표는 짧은 셀이 3행·3열 이상 정렬된 경우에만 찾습니다. 괘선 셀이 있는 쪽에서는 괘선 셀 위·아래·사이의 띠에서 무괘선 표를 찾되, 안으로 세로 괘선이 지나가거나(도식의 상자) 격자의 40% 미만만 채워진(흩어진 라벨, 짧게 끊긴 문장) 후보는 표로 보지 않습니다. 표 영역은 본문에서 빼고, 표·이미지는 단 순서를 유지하며 삽입합니다. 슬라이드 테두리·한 칸짜리 상자는 표로 보지 않습니다.

## 진단과 경고

진단 `kind`: `two_column`, `single_column`, `blank`, `multi_column`, `regional`, `ocr`, `hybrid_ocr`, `unsupported_layout`, `unsupported_rotation`, `unsupported_text_direction`, `unreadable`. OCR·지역별 레이아웃은 THR 전략과 블록별 구역 경로를 반환합니다([상세](ocr-and-isolation.md)).

주요 경고: `no_text_layer`, `low_column_confidence`, `more_than_two_columns`, `rotation_not_supported`, `text_direction_not_supported`, `rotated_tables_not_extracted`, `text_direction_tables_not_extracted`, `partially_clipped_table_not_extracted`, `table_detection_failed`, `vector_graphics_too_complex_for_tables`, `text_too_complex_for_tables`, `table_only_page`, `page_load_failed`, `page_not_rendered`, `image_skipped_pixel_limit`, `image_extraction_failed`.

## 한계와 처리 제한

- PDFium이 열지 못하는 손상 파일은 `pdf_open_failed`로 실패합니다. pdf.js 회귀 코퍼스 678개 중 8개가 해당하며, PyMuPDF가 내용을 복구하는 것은 그중 Brotli 압축(PDF 2.0 신규 필터) 파일 1개입니다.
- 스캔 위주의 쪽에는 기본 포함된 한국어·영어 OCR과 THR 읽기 순서 복원을 적용합니다. 엔진·데이터는 pip 설치에 포함되며 실행 중 다운로드하지 않습니다([설정](ocr-and-isolation.md)).
- 구역별 단 변화·겹친 OCR 상자·패널·번호 조각을 처리합니다. 구조가 모호한 자유 배치나 저품질 스캔의 완전한 순서는 보장하지 않으며 진단을 확인해야 합니다.
- 표의 첫 행을 Markdown 헤더로 씁니다. 실제로 빈 셀은 글자가 ""인 셀이고, 어느 셀도 덮지 않는 위치(ㄱ자 표의 빈 모서리 등)에는 셀이 없습니다. 그려진 괘선이 겹치면 셀도 겹칠 수 있습니다. CropBox에 걸친 표는 제외하고 경고합니다.
- SMask가 있는 JPEG는 원본 바이트를 그대로 내보내므로 투명도가 빠집니다(PyMuPDF `extract_image()`와 같은 동작).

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
- 표 탐지는 쪽마다 선분 25만 개, 괘선 교점 10만 개, 단계별(교점 검사·셀 탐색·글자 배정) 작업 400만 회로 제한합니다. 넘으면 그 쪽의 괘선 표를 찾지 않고 `vector_graphics_too_complex_for_tables`(무괘선 표는 `text_too_complex_for_tables`) 경고를 내며, 글자는 본문에 그대로 남습니다. 몇 KB짜리 촘촘한 격자 한 쪽이 수십 초·수 GB를 쓰지 않도록 하는 장치이며, 실제 문서의 최대치보다 8배 이상 큽니다.

```python
settings = sailing_pdf.Settings(max_pages=100, max_pdf_bytes=50 * 1024 * 1024)
result = sailing_pdf.extract("document.pdf", settings=settings)
```

신뢰할 수 없는 PDF에는 `extract(..., isolated=True)` 또는 `extract_isolated()`를 사용하세요. PDF 열기부터 별도 프로세스에서 실행하고 기본 60초·512 MiB 제한과 프로세스 트리 종료를 적용합니다. OS 권한 샌드박스와는 다릅니다([상세](ocr-and-isolation.md)).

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

- 테스트는 합성 PDF만 사용합니다. 한글 테스트용 폰트는 Windows의 맑은 고딕을 자동으로 찾고, 다른 OS에서는 `SAILING_PDF_TEST_FONT`로 지정합니다(없으면 해당 테스트만 건너뜀).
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
