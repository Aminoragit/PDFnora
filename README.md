# sailing_pdf

**한국어** · [English](README.en.md) · [简体中文](README.zh-CN.md) · [日本語](README.ja.md)

sailing_pdf는 PDF에서 텍스트·표·이미지를 **읽기 순서대로** 추출하는 빠른 로컬 라이브러리입니다. 2단 논문과 회전 페이지의 읽기 순서를 페이지별로 보정하고, 괘선 표를 셀 단위로 복원하며, 페이지를 이미지로 렌더링합니다. 텍스트 추출에 맞춰 개선한 **자체 PDF 엔진**(PDFium 기반 sailing 엔진)과 C 레이아웃 코어를 함께 배포하며, 코드는 Apache-2.0입니다.

- **빠름**: 실문서 9건 합계 기준, 텍스트만 추출하면 PyMuPDF `get_text()` 시간의 **0.56배**(약 1.8배 빠름), 표를 포함한 추출은 PyMuPDF `get_text()` + `find_tables()`보다 **10.7배**(`workers=8`이면 23배), 페이지 PNG·이미지 내보내기는 **3.7배**(10.5배) 빠릅니다. [성능](#성능)
- **정확한 읽기 순서**: 콘텐츠 스트림 순서가 아닌 글자 좌표로 단을 판정합니다. 그리기 순서가 뒤섞인 합성 문서에서 읽기 순서 점수 1.00(PyMuPDF 0.23 / `sort=True` 0.55). 2단뿐 아니라 3단 이상 산문, `/Rotate` 쪽, 채워진 양식 값까지 제자리에서 읽습니다. [정확도](#정확도)
- **견고함**: pdf.js 회귀 코퍼스 678개에서 크래시·무한대기 0건. 손상된 xref는 PDFium이 복구한 대로 처리하고, 로드할 수 없는 쪽이나 거대한 이미지 하나는 경고와 함께 그 항목만 건너뜁니다. 스레드에서 호출해도 프로세스가 죽지 않고(PDFium 호출 직렬화), 문서 단위 한도를 넘으면 잘라내지 않고 실패하며, 실패 시 그 호출이 만든 파일만 정리합니다.
- **허용적 라이선스**: Apache-2.0입니다. 내장 엔진(PDFium)과 그 바인딩은 BSD-3-Clause·Apache-2.0 계열이며 고지문을 함께 배포합니다. PyMuPDF(AGPL-3.0 또는 상용 라이선스)와 달리 상용 제품에도 그대로 쓸 수 있습니다. 법률 자문이 아니므로 배포 형태별 의무는 [라이선스](#라이선스)를 확인하세요.
- **로컬 전용**: 네트워크·외부 API·LLM 호출이 없고, 오류 메시지에 문서 내용·경로·비밀번호를 넣지 않습니다.

PyMuPDF와 익숙한 `open()` / `get_text()` / `get_pixmap()` 인터페이스를 제공하지만 **PyMuPDF의 전체 기능이나 완전한 API 호환을 제공하지는 않습니다**(편집·주석·OCR 미지원). [PyMuPDF에서 옮기기](#pymupdf에서-옮기기)

## 설치

Python **3.10 이상**. 아직 PyPI에 공개되지 않았습니다.

**릴리스 wheel (권장)**: [GitHub 릴리스](https://github.com/Aminoragit/sailing_pdf/releases)에서 플랫폼에 맞는 wheel을 받아 설치합니다(SHA-256은 릴리스 페이지에 있습니다). 파일 이름으로 고릅니다. 예를 들어 Windows x64는 `win_amd64`, Linux x86_64는 `manylinux_…_x86_64`, Apple silicon Mac은 `macosx_…_arm64`가 들어간 파일입니다. 0.3.3부터는 플랫폼마다 wheel이 하나(`cp310-abi3`)이고 CPython 3.10 이상의 모든 버전에서 동작합니다. 0.3.2까지는 Python 버전마다 따로 있습니다(`cp312-cp312`는 3.12 전용). wheel은 저장소에 두지 않습니다.

```bash
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# macOS/Linux: source .venv/bin/activate
python -m pip install sailing_pdf-0.3.4-cp310-abi3-win_amd64.whl
```

**필요한 wheel만 받기**: `tools/install_wheel.py`가 실행한 Python의 버전·OS·CPU(Linux는 glibc, macOS는 OS 버전까지)를 읽어 맞는 wheel **하나만** 받아 설치합니다. 표준 라이브러리만 쓰므로 아무것도 설치하지 않은 Python에서 바로 실행되고, 받은 파일은 GitHub가 알려 주는 SHA-256과 대조합니다. 저장소가 private이므로 읽기 권한이 있는 토큰을 환경 변수 `GH_TOKEN`에 넣습니다(토큰은 출력하지 않고, 다운로드가 넘어가는 저장소 서버로는 보내지 않습니다). 설치할 Python(가상환경의 python 등)으로 실행합니다.

```bash
python tools/install_wheel.py                          # 최신 릴리스에서 맞는 wheel 하나만 받아 설치
python tools/install_wheel.py --version 0.3.4 --download-only --dest wheels-cache
python tools/install_wheel.py --source wheels-cache    # 네트워크 없이 폴더에서 맞는 것 하나만 골라 설치
python tools/install_wheel.py --show                   # 이 Python이 받을 wheel의 기준(버전·OS·CPU)만 출력
```

예전 커밋에는 0.3.1 wheel(약 112MB)이 들어 있습니다. 기록의 파일을 받지 않고 가볍게 clone하려면 `git clone --filter=blob:none https://github.com/Aminoragit/sailing_pdf.git`을 씁니다.

**소스에서**: 저장소를 내려받아 루트에서 `python -m pip install .`을 실행합니다(아래 엔진 설명 참고).

**엔진**: 릴리스 wheel(Windows x64, Linux x86_64·aarch64(glibc 2.17 이상), macOS arm64·x86_64 / CPython 3.10 이상, 3.10–3.15에서 시험)에는 sailing 엔진과 네이티브 코어가 들어 있어 의존성은 `Pillow>=10.0` 하나입니다. 엔진이 들어 있지 않은 설치(소스 설치, 그 밖의 플랫폼)에는 `pypdfium2`(>=5.0,<6)가 의존성으로 함께 설치되어 그 PDFium을 대체 엔진으로 쓰며, 결과는 같고 텍스트만 추출할 때만 더 느립니다. 사용 중인 엔진은 `sailing_pdf.engine_info()`(버전, 엔진, 내장 엔진·네이티브 코어·텍스트 전용 파서 여부)와 결과의 `engine_version`에 나타나고, `SAILING_PDF_ENGINE=bundled|pypdfium2`로 고를 수 있습니다. C 컴파일러가 있으면 설치 시 레이아웃 계산용 선택적 네이티브 코어(`sailing_pdf._native`)가 함께 빌드되고, 없으면 같은 결과를 내는 순수 파이썬 코드로 동작합니다(`SAILING_PDF_PURE_PYTHON=1`로 강제 가능).

## 빠른 시작

```python
import sailing_pdf

with sailing_pdf.open("document.pdf") as doc:
    print(doc.page_count, doc.metadata.get("title"))
    page = doc[0]                      # 0부터 시작
    print(page.get_text())             # 읽기 순서로 정렬된 텍스트
    print(page.get_text("markdown"))   # 표는 Markdown 표로
    words = page.get_text("words")     # (x0, y0, x1, y1, 단어, 블록, 줄, 단어 번호)
    tables = page.find_tables()        # 일부를 찾지 못한 쪽은 tables.warnings에 이유
    for table in tables:
        print(table.rows)              # 병합 셀의 글자는 첫 칸에, 덮인 칸은 ""
        for cell in table.cells:       # 병합 셀은 row_span·column_span으로
            print(cell.row, cell.column, cell.row_span, cell.column_span, cell.text)
    with page.get_pixmap(dpi=144) as pixmap:
        pixmap.save("page.png")        # 확장자로 형식 결정, 기존 파일은 덮어쓰지 않음
```

전체 문서를 메모리에서 추출하거나, 디렉터리를 주면 파일로 내보냅니다.

```python
result = sailing_pdf.extract("document.pdf")              # 텍스트·표, 파일 생성 없음
print(result.markdown)

result = sailing_pdf.extract("document.pdf", "output", workers=8)   # 대용량 문서 병렬 처리
```

```text
output/
  document.md          # 읽기 순서가 보정된 본문, 표, 상대 이미지 링크
  document.json        # 페이지, 블록, 좌표, 표 셀, 진단 결과
  page-0001.png        # 페이지 미리보기 (render_pages=False / --no-render로 제외)
  image-<sha256>.jpg   # 임베디드 JPEG는 원본 바이트 그대로
  image-<sha256>.png   # 그 밖의 임베디드 이미지 (extract_images=False / --no-images로 제외)
```

`output`은 새 디렉터리이거나 비어 있어야 하고(없는 상위 디렉터리는 만듭니다), 기존 파일을 덮어쓰지 않습니다. 같은 이미지는 문서 내에서 한 번만 저장합니다. 경로 대신 `bytes`나 바이너리 스트림도 받습니다: `sailing_pdf.open(data)`, `sailing_pdf.open(stream=data, filetype="pdf")`, `sailing_pdf.extract(data)`.

`document_files=False`를 주면 `document.json`·`document.md`를 쓰지 않습니다. 반환된 결과를 직접 쓰고 이미지 파일만 필요할 때(서비스에 붙일 때) 씁니다. 블록 순서는 `dpi`와 관계없이 같고, `dpi`는 픽셀 좌표와 페이지 이미지 크기만 바꿉니다.

## PyMuPDF에서 옮기기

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
| 편집, 주석, 폼, 서명, OCR, 다른 형식 | 미지원 | |

## 성능

서로 다른 실제 공공 문서 9건(비공개, 9–940쪽)에서 잰 초 단위 시간입니다. 환경: Windows 11, Python 3.15, 16 논리 코어, sailing 엔진(PDFium 156.0.8076.0 기반), PyMuPDF 1.28.2. 다른 작업과 함께 쓰는 PC라 수치에 잡음이 있어, 같은 문서의 두 엔진을 연달아 측정했고 import 시간은 뺐습니다.

- **+표**: PyMuPDF `get_text("blocks")` + `find_tables()` / sailing_pdf `extract()` (경과 시간)
- **내보내기**: 위에 더해 96 DPI 페이지 PNG와 임베디드 이미지를 파일로 저장 / sailing_pdf `extract(output_dir)`
- **×8**: `workers=8`

| 문서 | +표 PyMuPDF | +표 sailing | +표 sailing ×8 | 내보내기 PyMuPDF | 내보내기 sailing | 내보내기 sailing ×8 |
|---|---:|---:|---:|---:|---:|---:|
| 940쪽, 전 쪽 `/Rotate` | 34.98 | 3.00 | **1.08** | 92.79 | 47.07 | **14.36** |
| 651쪽, 점선 괘선 많음 | 100.13 | 7.96 | **2.40** | 122.42 | 16.57 | **5.08** |
| 213쪽 | 4.23 | **0.59** | 0.60 | 8.15 | 1.66 | **1.06** |
| 87쪽, 2단·표 | 40.87 | 3.56 | **1.30** | 42.91 | 5.65 | **1.68** |
| 29쪽, 벡터 많음 | 9.83 | 1.89 | **1.82** | 11.48 | 3.14 | **1.31** |
| 22쪽, HWP | 6.34 | 0.97 | **0.94** | 7.11 | 1.65 | **0.88** |
| 19쪽 | 0.40 | 0.15 | **0.13** | 1.62 | **1.00** | 1.33 |
| 17쪽, 슬라이드 | 0.51 | **0.20** | 0.22 | 1.54 | 1.52 | **1.03** |
| 9쪽 | 0.18 | 0.10 | **0.05** | 0.80 | **0.77** | 0.78 |
| **합계** | **197.5** | **18.4** | **8.5** | **288.8** | **79.0** | **27.5** |

- 표를 포함한 추출은 합계 기준 **10.7배**(`workers=8` 시 **23.1배**), 내보내기는 **3.7배**(**10.5배**) 빠릅니다. 벡터 괘선이 많을수록 차이가 크고, 내보내기 시간의 대부분은 PNG 인코딩입니다.
- 120초 한도를 넘기던 29쪽 문서는 표 포함 1.9초, 내보내기 3.1초(`workers=8` 1.3초)입니다(PyMuPDF 9.8초 / 11.5초).

### 텍스트만 추출

PyMuPDF `get_text()`와 sailing_pdf `analyze_pdf()`(읽기 순서 분석 포함)를 단일 프로세스·단일 워커로 비교한 CPU 초입니다. 문서마다 새 프로세스로 5회씩 번갈아 재어 가장 빠른 값을 적었습니다.

| 문서 | PyMuPDF | 순수 파이썬 (pypdfium2 엔진) | 네이티브 코어 (pypdfium2 엔진) | **sailing_pdf (내장 엔진)** |
|---|---:|---:|---:|---:|
| 940쪽, 전 쪽 `/Rotate` | 1.03 | 4.34 | 1.78 | **0.86** |
| 651쪽, 점선 괘선 많음 | 2.83 | 6.34 | 3.50 | **1.30** |
| 213쪽 | 0.27 | 0.69 | 0.39 | **0.14** |
| 87쪽, 2단·표 | 0.33 | 0.78 | 0.42 | **0.23** |
| 29쪽, 벡터 많음 | 0.30 | 0.47 | 0.33 | **0.12** |
| 22쪽, HWP | 0.17 | 0.23 | 0.19 | **0.08** |
| 19쪽 | 0.06 | 0.09 | 0.06 | **0.03** |
| 17쪽, 슬라이드 | 0.06 | 0.08 | 0.05 | **0.02** |
| 9쪽 | **0.02** | 0.03 | **0.02** | **0.02** |
| **합계** | **5.06** | **13.06** | **6.73** | **2.80** |

- **sailing_pdf (내장 엔진)**: 합계 **0.55배**(실행별 중앙값 0.56배)로 9건 모두 **PyMuPDF보다 빠르거나 같습니다**. 940쪽 문서는 0.86초 대 1.03초, 651쪽 문서는 1.30초 대 2.83초입니다. 텍스트만 필요한 호출에서는 내장 엔진이 경로·색·이미지 데이터를 건너뛰는 텍스트 전용 파싱을 씁니다([pdfium/](pdfium/README.md)).
- **pypdfium2 엔진**(내장 엔진이 없는 설치): 네이티브 코어로 PyMuPDF의 1.3배, 순수 파이썬(`SAILING_PDF_PURE_PYTHON=1` 또는 컴파일러 없는 설치)으로 2.6배 시간이며, 결과는 내장 엔진과 바이트 단위로 같습니다.
- 엔진만 비교하면(쪽 읽기와 텍스트 페이지 생성, C++) 기본 PDFium은 PyMuPDF 전체 시간의 1.14배, 내장 엔진은 0.40배입니다(메모리 입력, 중앙값). 작은 문서는 차이가 0.1초 안팎입니다.

재현: `python benchmarks/speed.py 파일.pdf --workers 8` (PyMuPDF가 설치되어 있으면 함께 측정, 문서 내용은 출력하지 않음).

## 정확도

- **읽기 순서**: `python benchmarks/reading_order.py`는 정답 순서를 아는 합성 문서(2단·전폭 제목·좁은 단 간격·3단·1단)를 두 방식으로 그려 점수(LCS 비율)를 냅니다. 열 단위로 자연스럽게 그린 경우 PyMuPDF `get_text()` 0.997, sailing_pdf 1.000이고, 그리기 순서가 뒤섞인 경우 PyMuPDF `get_text()` 0.230 / `get_text(sort=True)` 0.549, sailing_pdf 1.000입니다. 합성 문서이므로 실제 문서 전반의 정확도를 보장하지는 않습니다.
- **표**: 서로 다른 실문서 9건(1,987쪽)에서 pdfplumber 0.11.9가 찾은 461개 표 중 458개를 같은 영역(IoU 0.9 이상)으로 찾고 그중 456개가 같은 행렬 구조이며, 셀 텍스트 98.9%가 같습니다. 같은 기준에서 PyMuPDF `find_tables()`는 383개·335개·93.4%이고, pdfplumber에 없는 표를 553개 더 냅니다(sailing_pdf 2개). 남은 차이는 대부분 겹치는 셀에서 pdfplumber가 같은 글자를 여러 셀에 반복하는 경우(sailing_pdf는 한 셀에만 넣음)와 sailing_pdf가 버리는 PUA 기호 글리프입니다.
- **표 구조**: `python benchmarks/tables.py`는 정답을 아는 합성 표(괘선 격자, 병합 셀·빈 셀, 2단 머리글, 무괘선 표, 한 쪽의 괘선+무괘선 표)와 표가 아닌 쪽(2단 본문, 괘선 표 옆의 도식·흩어진 라벨)으로 탐지(정밀도·재현율), 구조(병합까지 같은 격자), 셀(위치·병합·글자)을 따로 채점합니다. 0.3.4는 8개 표 모두 1.0이고, 같은 기준에서 0.3.3은 재현율 0.875, 구조 0.5, 셀 0.72입니다. 놓친 표는 평균에서 빼지 않고 실패로 셉니다. 직접 라벨한 문서는 `--labels 폴더`로 문서 계열·분할(개발/시험)별로 채점합니다(형식은 스크립트 설명 참고). 합성 문서이므로 실제 문서 전반의 정확도를 보장하지는 않습니다.
- **글자 보존**: 위 코퍼스와 공개 실문서 9건(arXiv 논문, IRS 양식·안내서, 미국 인구조사국 보고서, Apple 10-K 등)을 합친 18건에서, 레이아웃 분석을 거친 2,343쪽 전부 표를 포함해 "PDFium 글리프 = 본문 + 표 셀"이 성립합니다(손실·중복 0). 나머지 쪽은 글자 방향 판정에 따라 PDFium 콘텐츠 순서를 그대로 씁니다. PUA 아이콘 글리프는 의도적으로 제외합니다. `python benchmarks/conservation.py 파일.pdf`로 직접 확인할 수 있습니다.
- **견고성**: mozilla/pdf.js 테스트 코퍼스(손상 xref, Type3, 회전, 아랍어, 양식, 주석 등 2MB 미만 678개)에서 크래시·무한대기 0건, 정상 처리 665건으로 PDFium 원본 경로와 같습니다. 텍스트가 있는 모든 파일에서 PDFium 원본 텍스트의 90% 이상을 내며, 양식·주석이 있는 58개 파일은 3,202자를 더 읽습니다.

글자 수를 PyMuPDF와 단순 비교하면 오해할 수 있습니다. 예를 들어 HWP 문서의 그림자 효과 제목(같은 글자를 미세하게 어긋나게 19번 겹쳐 그림)을 PyMuPDF는 19번 추출하고, PDFium은 보이는 한 번만 추출합니다.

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

자동화에서는 `--password-stdin`으로 UTF-8 비밀번호 한 줄을 전달합니다(명령행 인자로는 받지 않음). 종료 코드는 성공 `0`, 추출 실패 `1`, 잘못된 사용 `2`입니다. 실패 시 stderr에는 `{"ok": false, "error": {"code": "..."}}`만 출력하며 문서 내용·비밀번호·경로를 넣지 않습니다. 내보내기 성공 시 stdout은 `{"ok": true, "pages": N}`입니다.

## API와 좌표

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

`Page.number`는 0부터, `PageResult.number`는 1부터 시작합니다. JSON의 `schema_version`은 `1`입니다(0.3.4에서 표 블록의 `cells`가 추가됨). `blocks[].bbox`의 `{x, y, w, h}`는 **해당 DPI의 왼쪽 위 원점 픽셀**이고, `blocks[].rect`와 `page.rect`, `Table.bbox`, `TableCell.bbox`, `get_text("words"/"blocks")`, `LayoutResult`, `diagnostics.split_x`는 **표시 페이지 왼쪽 위 원점 point**입니다(`pixel = point × dpi / 72`). CropBox, `/Rotate`, Form XObject 변환을 좌표에 반영합니다.

**동시성**: PDFium은 문서가 달라도 스레드에 안전하지 않습니다. sailing_pdf는 모든 PDFium 호출을 프로세스 전역 락으로 직렬화하므로 스레드풀(FastAPI 등)에서 호출해도 크래시하지 않지만 병렬로 빨라지지는 않습니다. 처리량이 필요하면 `workers=N`을 쓰세요. 작업 프로세스는 multiprocessing이 아닌 별도 파이썬 하위 프로세스로 시작하므로 `if __name__ == "__main__":` 가드가 필요 없습니다. 쪽 수가 적으면 시작 비용을 피하려고 자동으로 순차 처리합니다. 같은 프로세스에서 pypdfium2를 직접 호출하는 코드는 이 락 밖에 있습니다.

## 읽기 순서와 진단

- 글자별 PDFium 좌표로 행·줄·문단을 만들고, 양쪽에 반복되는 줄과 중앙 여백을 근거로 2단을 판정합니다. 넓은 제목·구분 행을 기준으로 영역을 나눠 **왼쪽 위→아래, 오른쪽 위→아래, 그다음 구분 행** 순서로 읽습니다. 문단은 세로 간격, 번호 제목, 글자 크기 변화(제목·캡션·각주)에서 나눕니다.
- 판정은 페이지마다 독립적입니다. 뒤쪽 양식·표 페이지가 앞쪽 논문 페이지에 영향을 주지 않습니다.
- `/Rotate` 페이지도 화면에서 글자가 왼쪽→오른쪽으로 읽히면 동일하게 처리합니다. 세로쓰기·옆으로 누운 글자·오른쪽→왼쪽 문자가 주를 이루는 쪽은 PDFium의 콘텐츠 순서를 유지합니다.
- 가로 쪽 안의 회전된 글자(arXiv 여백 스탬프, 그래프의 세로 축 제목, 도식의 세로 라벨)는 가로 줄에 섞지 않고 쪽 끝에 온전한 문단으로 둡니다. 표 셀 안에 있으면 그 셀에 들어갑니다. 글자마다 돌려 그린 기울임체처럼 기준선이 수평인 글자는 그대로 본문에 남깁니다.
- 3단 이상 산문 쪽(IRS 안내서, 통계 보고서 등)은 `multi_column`으로 판정해 전폭 제목 아래 영역마다 왼쪽 단부터 읽습니다. 짧은 셀이 줄지어 있는 표 쪽은 행 순서를 유지합니다.
- 채워진 양식 값과 텍스트 주석은 제자리에서 읽습니다(예: "Applicant name: Jane Q Example"). PDFium의 주석 평탄화를 같은 파일의 두 번째 사본에서 수행하고, 원래 쪽의 글자가 하나라도 사라지면 평탄화 결과를 쓰지 않습니다. 원본 파일은 바뀌지 않습니다.
- 괘선 표는 PDFium 벡터 경로에서, 무괘선 표는 짧은 셀이 3행·3열 이상 정렬된 경우에만 찾습니다. 괘선 셀이 있는 쪽에서는 괘선 셀 위·아래·사이의 띠에서 무괘선 표를 찾되, 안으로 세로 괘선이 지나가거나(도식의 상자) 격자의 40% 미만만 채워진(흩어진 라벨, 짧게 끊긴 문장) 후보는 표로 보지 않습니다. 표 영역은 본문에서 빼고, 표·이미지는 단 순서를 유지하며 삽입합니다. 슬라이드 테두리·한 칸짜리 상자는 표로 보지 않습니다.

진단 `kind`: `two_column`, `single_column`, `blank`, `multi_column`, `unsupported_layout`, `unsupported_rotation`, `unsupported_text_direction`, `unreadable`.
주요 경고: `no_text_layer`, `low_column_confidence`, `more_than_two_columns`, `rotation_not_supported`, `text_direction_not_supported`, `rotated_tables_not_extracted`, `text_direction_tables_not_extracted`, `partially_clipped_table_not_extracted`, `table_detection_failed`, `vector_graphics_too_complex_for_tables`, `text_too_complex_for_tables`, `table_only_page`, `page_load_failed`, `page_not_rendered`, `image_skipped_pixel_limit`, `image_extraction_failed`.

## 한계와 처리 제한

- PDFium이 열지 못하는 손상 파일은 `pdf_open_failed`로 실패합니다. pdf.js 회귀 코퍼스 678개 중 8개가 해당하며, PyMuPDF가 내용을 복구하는 것은 그중 Brotli 압축(PDF 2.0 신규 필터) 파일 1개입니다.
- **OCR은 없습니다.** 텍스트 층이 없는 스캔 페이지는 렌더링할 수 있지만 본문이 비고 `no_text_layer`를 반환합니다.
- 그래프 라벨이 섞인 다단 쪽, 겹친 텍스트, 불규칙한 잡지 레이아웃, 여러 단에 걸친 그림·표의 복잡한 배치는 읽기 순서를 보장하지 않습니다.
- 표의 첫 행을 Markdown 헤더로 씁니다. `rows`와 Markdown은 병합 셀을 빈 칸이 있는 직사각형 행렬로 보이고, 병합 범위는 `Table.cells`와 JSON `blocks[].cells`(`row_span`·`column_span`)에 있습니다. 실제로 빈 셀은 글자가 ""인 셀이고, 어느 셀도 덮지 않는 위치(ㄱ자 표의 빈 모서리 등)에는 셀이 없습니다. 그려진 괘선이 겹치면 셀도 겹칠 수 있습니다. CropBox에 걸친 표는 제외하고 경고합니다.
- SMask가 있는 JPEG는 원본 바이트를 그대로 내보내므로 투명도가 빠집니다(PyMuPDF `extract_image()`와 같은 동작).
- 기본 제한: PDF 1 GiB, 10,000쪽, 페이지당 40만 글자, 페이지 PNG·디코딩 이미지 각 4천만 픽셀, 내보내기 누적 100억 픽셀·10만 이미지, 본문+Markdown 누적 6,400만 글자, JSON 256 MiB, DPI 36–300. 문서 단위 한도를 넘으면 잘라내지 않고 실패합니다. 쪽 하나·이미지 하나의 문제(로드 실패, 렌더·디코딩 한도 초과, 렌더할 영역이 없는 쪽)는 그 항목만 건너뛰고 해당 쪽 경고로 알립니다.
- 표 탐지는 쪽마다 선분 25만 개, 괘선 교점 10만 개, 단계별(교점 검사·셀 탐색·글자 배정) 작업 400만 회로 제한합니다. 넘으면 그 쪽의 괘선 표를 찾지 않고 `vector_graphics_too_complex_for_tables`(무괘선 표는 `text_too_complex_for_tables`) 경고를 내며, 글자는 본문에 그대로 남습니다. 몇 KB짜리 촘촘한 격자 한 쪽이 수십 초·수 GB를 쓰지 않도록 하는 장치이며, 실제 문서의 최대치보다 8배 이상 큽니다.

```python
settings = sailing_pdf.Settings(max_pages=100, max_pdf_bytes=50 * 1024 * 1024)
result = sailing_pdf.extract("document.pdf", settings=settings)
```

`workers`가 2 이상이면 `Settings(worker_timeout=초)`로 worker 프로세스 전체의 제한 시간을 둘 수 있습니다(기본값은 제한 없음). 넘으면 worker를 종료하고 이 호출이 만든 파일(worker가 이미 쓴 파일 포함)을 지운 뒤 `TimeoutError("worker_timeout")`을 냅니다. 실행 중 중단(Ctrl+C)도 같은 방식으로 정리합니다. worker가 보내는 결과는 합쳐서 `max_json_bytes`를 넘을 수 없고, 넘으면 worker를 멈추고 `output_limit_exceeded`를 냅니다. 결과는 JSON의 절반 정도 크기로 전달되므로 JSON 한도 안의 결과는 모두 통과합니다. worker의 결과는 sailing_pdf 결과 타입만 복원하므로 worker 쪽 파서가 오염되어도 호출한 프로세스에서 코드가 실행되지 않습니다.

`document.json`은 쪽 단위로 이어 쓰므로 JSON 전체를 메모리에 만들지 않습니다(940쪽 문서에서 JSON 쓰기의 최대 메모리 69 MiB → 1 MiB, 출력은 바이트 단위로 같음). 한도를 넘으면 즉시 멈추고 쓰던 파일을 지웁니다. 문자열을 돌려주는 `to_json()`은 전체 문자열이 필요하므로 그만큼 메모리를 씁니다.

크기 제한은 한 프로세스 안의 실행 시간 제한이나 네이티브 파서 샌드박스가 아닙니다. 서버에서 신뢰할 수 없는 PDF를 처리한다면 프로세스 격리와 타임아웃을 함께 적용하세요.

## 개발

```bash
python -m pip install -e ".[test]"
python setup.py build_ext --inplace   # 선택: 네이티브 코어 (엔진 바이너리가 있으면 함께 배치)
python -m pytest
SAILING_PDF_ENGINE=pypdfium2 python -m pytest   # 대체 엔진 경로
python benchmarks/reading_order.py
python benchmarks/tables.py                  # 표 탐지·구조·셀 채점 (--labels 폴더: 직접 라벨한 문서)
python benchmarks/conservation.py your.pdf   # no lost or repeated text
python tools/vendor_pdfium.py   # 엔진 바인딩 재생성 (pypdfium2 5.14.0 기준)
```

테스트는 합성 PDF만 사용합니다. 한글 테스트용 폰트는 Windows의 맑은 고딕을 자동으로 찾고, 다른 OS에서는 `SAILING_PDF_TEST_FONT`로 지정합니다(없으면 해당 테스트만 건너뜀). `tests/test_native.py`는 네이티브 코어와 순수 파이썬의 결과가 같은지 비교합니다. 변경 내역은 [CHANGELOG.md](CHANGELOG.md)에 있습니다. 엔진 빌드·패치·wheel 포함 방법은 [pdfium/README.md](pdfium/README.md)에 있습니다. 플랫폼별 엔진과 wheel은 `.github/workflows/release.yml`이 빌드하고 테스트하며, `v*` 태그를 올리면 릴리스에 첨부합니다.

## 라이선스

**sailing_pdf의 자체 소스 코드는 Apache License 2.0으로 배포합니다**(Copyright 2026 Aminoragit). 전문은 [LICENSE](LICENSE), 출처는 [NOTICE](NOTICE), 제3자 구성 요소는 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)를 확인하세요.

**향후 버전의 자체 코드 라이선스는 변경될 수 있습니다.** 변경은 해당 버전에 명시하며, 이미 Apache-2.0으로 배포된 버전에서 부여한 권리를 소급 취소하지 않습니다. 변경 가능한 범위는 저작권자가 재라이선스할 권한을 가진 코드에 한합니다. 외부 기여 코드와 제3자 의존성은 각각의 권리와 라이선스를 따릅니다.

| 구성 요소 | 역할 | 원래 라이선스 |
| --- | --- | --- |
| sailing_pdf (내부 paper_columnfix, tables 포함) | API·레이아웃·표 탐지 | Apache-2.0 |
| sailing 엔진: [PDFium](https://pdfium.googlesource.com/pdfium/) + [텍스트 추출 패치](pdfium/README.md) | 내장 PDF 엔진 (`sailing_pdf/_pdfium`, 릴리스 wheel) | BSD-3-Clause 및 빌드에 포함된 제3자 라이선스 (`sailing_pdf/_pdfium/licenses/pdfium`) |
| 엔진 바인딩·헬퍼 ([pypdfium2](https://github.com/pypdfium2-team/pypdfium2)에서 가져와 패키지 이름만 바꿈) | `sailing_pdf/_pdfium` | Apache-2.0 OR BSD-3-Clause (`sailing_pdf/_pdfium/licenses/pypdfium2`) |
| [pypdfium2](https://github.com/pypdfium2-team/pypdfium2) | 내장 엔진이 없는 설치의 대체 엔진 | Apache-2.0 OR BSD-3-Clause |
| [Pillow](https://github.com/python-pillow/Pillow) | 이미지 버퍼·인코딩 | MIT-CMU (HPND 계열) |

표 탐지는 pdfplumber(MIT)가 문서화한 방법을 PDFium 위에 다시 구현했으며 pdfplumber는 의존성이 아닙니다(고지는 THIRD_PARTY_NOTICES.md). 바이너리·wheel·실행 파일·컨테이너로 재배포할 때는 LICENSE/NOTICE와 `sailing_pdf/_pdfium/licenses`의 엔진 고지문을 함께 보존하세요. [pypdfium2 라이선스 안내](https://github.com/pypdfium2-team/pypdfium2#licensing)
