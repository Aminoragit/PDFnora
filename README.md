# pdfnora

<img src="docs/assets/pdfnora-cover.webp" width="960" alt="pdfnora. 두 단으로 된 PDF를 본문과 표로 구조화하는 모습">

**PDF의 본문과 표를 읽는 순서대로 꺼내고, 원문 좌표에서 편집하는 로컬 Python 라이브러리입니다.**

여러 단의 본문, 병합 셀이 있는 표, 스캔 문서를 Markdown과 JSON으로 변환합니다. 추출한 좌표로 원문에 주석을 달고, 번들 PDFium 엔진으로 기존 텍스트를 교체할 수 있습니다. 추출과 OCR은 로컬 CPU에서 실행됩니다.

[English](README.en.md) · [日本語](README.ja.md) · [简体中文](README.zh-CN.md)

## 설치

### Node.js (npm)

Nora는 검증된 PDFium 엔진을 포함합니다. Node.js 22 이상에서 PDF 파일이나 바이트를 읽어 페이지별 텍스트를 반환하며, Python이나 wheel 설치가 필요 없습니다.

```bash
npm install nora-pdf
```

```js
import { extractText } from 'nora-pdf';

const [firstPage] = extractText('report.pdf');
console.log(firstPage);
```

[npm 패키지](https://www.npmjs.com/package/nora-pdf) · [Node.js API와 지원 환경](npm/README.md)

### Python

Windows, Linux, macOS의 CPython 3.10–3.15를 지원합니다. 비공개 저장소에 접근할 수 있는 Git 인증을 준비한 뒤 설치합니다.

```bash
python -m pip install "git+https://github.com/Aminoragit/PDFnora.git@main"
```

소스 설치에는 `pypdfium2`가 포함됩니다. 한국어와 영어 OCR 모델은 패키지에 함께 들어 있습니다. 기존 PDF 텍스트 교체·삭제에는 [번들 PDFium 엔진](pdfium/README.md)이 필요합니다. `pdfnora.engine_info()["text_editing"]`으로 현재 설치에서 해당 기능을 사용할 수 있는지 확인할 수 있습니다.

## PDF를 Markdown과 JSON으로 추출

[`examples/report.pdf`](examples/report.pdf)에는 두 단의 본문과 2025·2026년 병합 머리글이 있는 표가 들어 있습니다. 아래 이미지는 예시 PDF를 `pdfnora`로 렌더링한 결과입니다.

<img src="docs/assets/readme-demo-page.png" width="660" alt="pdfnora로 렌더링한 Quarterly Sales Report. 두 단 본문과 연도별 병합 머리글 표가 보임">

```python
import pdfnora

result = pdfnora.extract("examples/report.pdf", render_pages=False, extract_images=False)
print(result.markdown)
print(result.to_json())
```

왼쪽 단을 끝까지 읽은 다음 오른쪽 단으로 넘어갑니다. 병합 머리글은 Markdown에 포함된 HTML 표의 `colspan`으로 유지됩니다. JSON에는 읽기 순서, 블록과 셀의 좌표, 페이지별 진단 정보가 포함됩니다.

```python
with pdfnora.open("examples/report.pdf") as doc:
    table = doc[0].find_tables()[0]
    print(table.rows[0])
    print(table.bbox)
```

스캔한 PDF는 텍스트 층을 확인한 뒤 필요한 페이지에만 OCR을 적용합니다. 모든 페이지에 OCR을 적용하려면 `Settings(ocr="force")`를 사용합니다. [OCR 설정과 격리](docs/ocr-and-isolation.md)

```bash
pdfnora examples/report.pdf --format json
pdfnora scan.pdf --ocr force -o output
pdfnora upload.pdf --isolated --timeout 30 --memory-mb 512
```

`-o`는 Markdown, JSON, 페이지 이미지와 추출한 이미지를 폴더에 저장합니다. `--isolated`는 별도 프로세스로 실행해 시간과 메모리 한도를 적용합니다. macOS에서는 주소 공간 메모리 한도를 지원하지 않습니다.

## 주석과 텍스트 편집

`search_for()`와 추출 결과의 좌표를 편집에도 쓸 수 있습니다. 좌표 단위는 PDF 포인트(pt)이고 원점은 페이지 왼쪽 위입니다.

```python
with pdfnora.open("examples/report.pdf") as doc:
    page = doc[0]
    page.add_highlight_annot(page.search_for("Quarterly Sales Report"))
    page.add_rect_annot(page.find_tables()[0].bbox, color=(0.12, 0.44, 0.4))
    page.insert_text((60, 450), "Reviewed with pdfnora", fontsize=11)
    doc.save("annotated.pdf")
```

<img src="docs/assets/readme-edit.png" width="660" alt="pdfnora로 저장한 annotated.pdf. 제목 하이라이트, 표 테두리, 하단 삽입 문구가 보임">

번들 엔진을 사용하면 이미 문서에 있는 문구와 표 안의 값을 교체하거나 삭제할 수 있습니다. 아래 이미지는 같은 예시에서 제목을 `Review`로, 표 안의 값을 `125`로 바꾸고 본문의 `strong `을 지운 결과입니다.

```python
with pdfnora.open("examples/report.pdf") as doc:
    page = doc[0]
    page.replace_text("Quarterly Sales Report", "Quarterly Sales Review")
    page.replace_text("120", "125")
    page.delete_text("strong ")
    doc.save("revised.pdf")
```

<table>
  <tr><th>편집 전</th><th>편집 후</th></tr>
  <tr>
    <td><img src="docs/assets/readme-text-edit-before.png" width="380" alt="원본의 Report, strong, 120을 표시한 세 영역"></td>
    <td><img src="docs/assets/readme-text-edit-after.png" width="380" alt="저장 후의 Review, 삭제된 자리, 125를 표시한 세 영역"></td>
  </tr>
</table>

페이지 추가·회전, 파일 병합, 이미지 삽입은 [사용 가이드](docs/guide.md)에서 확인할 수 있습니다. 텍스트 삭제를 민감정보 가림 처리에 쓰려면 별도의 검증된 가림 도구를 사용하세요.

## 성능

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/benchmark-dark.svg">
  <img src="docs/assets/benchmark-light.svg" width="680" alt="공개 PDF 측정 결과. pdfnora와 PyMuPDF의 본문·표 추출, 텍스트 추출, 이미지 내보내기 시간 비교">
</picture>

공개 PDF에서 OCR을 끄고 측정한 기존 벤치마크입니다. 본문과 표 추출은 12건에서 총 10.7초, PDF 내부 순서 그대로의 텍스트 추출은 총 1.15초였습니다. [측정 조건과 원자료](docs/benchmarks.md)

## 문서

- [설치, 추출, 편집 사용 가이드](docs/guide.md)
- [OCR, 파일 처리 격리, 리소스 한도](docs/ocr-and-isolation.md)
- [PDFium 번들 엔진과 빌드](pdfium/README.md)
- [변경 이력](CHANGELOG.md) · [이슈 등록](https://github.com/Aminoragit/PDFnora/issues)

프로젝트 코드는 [Apache-2.0](LICENSE)으로 배포합니다. 번들 구성 요소의 라이선스와 출처는 [NOTICE](NOTICE)와 [제3자 고지](THIRD_PARTY_NOTICES.md)에 있습니다.
