# 텍스트 교체 기능 추가 계획서

작성: 2026-11-18 · 구현 기준: `38edfdb` (패키지 `0.5.0`) · 상태: 구현 및 플랫폼별 빌드 검증 완료

표기: **확인**은 2026-11-18에 코드나 실행으로 직접 확인한 것, **가설**은 아직 확인하지 않아
0단계(P0)에서 확인할 것이다.

## 실행 결과

| 단계 | 결과 |
| --- | --- |
| P0 | Linux x64 배포 휠과 같은 설정으로 새로 빌드한 엔진에서 5개 문서 11쪽을 측정했다. 새 객체만 추가한 11쪽 모두 바뀐 픽셀 0개, 기존 스트림 보존, 텍스트와 글자 상자 동일. 기존 객체를 수정한 10쪽 중 `krihs-202505.pdf` 1~3쪽은 10,428 / 2,865 / 2,972 픽셀이 바뀌었다. 나머지 7쪽은 0개였다. 기준 엔진의 컴파일은 507초(중단 전 375초 + 캐시를 재사용한 재개 132초)였다. |
| P1 | Linux x64에서 추출 패치 뒤에 편집 패치를 fuzz 0으로 적용하고 내보내기 함수를 확인했다. 최초 증분 컴파일은 9초였다. 인라인 이미지와 주석을 포함한 다중 스트림의 연산자 구간 및 텍스트 전용 파싱에서의 편집 방지를 확인했다. 윤곽선 변환과 문자 간격을 복사하는 `FPDFTextObj_CopyEditStyle`을 계획한 여덟 함수에 추가했다. |
| P2 | 네 가지 텍스트 출력 연산자의 바이트 구간을 다시 쓰고 삭제된 글자의 진행 거리를 유지한다. 공유 스트림과 중복 그리기, 합자 일부 삭제, Form XObject와 `/ActualText`의 편집 거부를 검사했다. |
| P3 | 기존 글꼴 코드 재사용, 대체 글꼴, 맞춤·정렬과 새 객체의 윤곽선 변환을 구현했다. 별도의 편집용 문서에서 결과를 확인한 뒤 반영하며, 실패 시 그 사본을 버린다. 기존 `insert_text`는 그대로 두고 새 경로에서 같은 PDFium 글꼴 로딩 함수를 사용했다. |
| P4 | 네 가지 공개 메서드와 `Replacement`, `engine_info()["text_editing"]`를 추가했다. 문서 교체는 `pages=`로 0부터 시작하는 쪽을 선택한다. 교체 후 기존 `Page`에서 새 결과를 읽을 수 있다. |
| P5 | Linux x64 Docker, CPython 3.12, 0.5.0 휠에 현재 Python 소스와 새 PDFium 적용. `test_text_edit.py` 17건, `test_edit.py` 8건, `test_engine_parity.py` 105건 모두 통과했다. 실패·건너뜀은 0건이다. 대체 엔진 오류는 pypdfium2 5.14.0 하위 프로세스에서 확인했다. |
| P6 | 한·영·일·중 README와 안내서, 변경 기록, 두 엔진 워크플로의 패치 순서를 갱신했다. README 예제를 실행해 저장본의 전체 쪽을 렌더링했다. 후속 플랫폼별 빌드 검증 결과는 아래에 기록했다. |

실제 문서는 문서당 3건씩 별도 저장·재열기로 확인했다. 대상 연산자 외의 원래 스트림 데이터가
같았고 원래 문구는 찾기 결과에서 사라졌다. 새 문구는 찾기와 `get_text("raw")`에서 확인했다.
각 일치 상자를 2 pt 넓힌 범위 바깥에서 기존 글자 상자와 렌더링을 비교했다.

| 문서 | 교체 | 기존 글자 상자 최대 차이 | 범위 밖 변경 픽셀 |
| --- | ---: | ---: | ---: |
| `report.pdf` | 3 | 0.000031 pt | 0 |
| `krihs-202505.pdf` | 3 | 0 pt | 0 |
| `nist-gamma.pdf` | 3 | 0 pt | 0 |
| `nist-nepa.pdf` | 3 | 0 pt | 0 |
| `hybrid-table-debug.pdf` | 3 | 0 pt | 0 |

표준 부동소수점 연산으로 복원한 이동 거리에는 반올림이 생길 수 있다. 장평과 기울기가 있는
굵은 글씨를 같은 문자열로 교체하는 재현 문서에서 변환을 보존한 뒤 픽셀 완전 일치를 확인했다.
일부 소수 계수를 사용한 별도 실험에서는 주변 획의 안티앨리어싱 값이 1단계 달라지는 경우가 있었다.

### 후속 플랫폼별 빌드 검증

2026-11-18에 `main`의 `70cfe53`에서 편집 패치를 포함한 PDFium을 빌드하고 대표 테스트를 실행했다.

| 대상 | 환경과 빌드 산출물 | 결과 |
| --- | --- | --- |
| Windows x64 | Linux Docker에서 Windows SDK `10.0.26100.0`으로 DLL 교차 빌드. Wine에서 기존 Windows 휠에 새 DLL과 Python 소스를 적용해 실행 | 편집 함수 9개 확인, 7건 통과 |
| Linux ARM64 | Docker에서 엔진을 교차 빌드하고 ARM64 컨테이너에서 실행. manylinux ARM64 휠을 별도로 빌드하고 설치 후 엔진 로드 확인 | 편집 함수 9개 확인, 7건 통과 |
| macOS ARM64 | macOS 15 GitHub 러너에서 dylib와 ARM64 휠 빌드 후 설치 | 편집 함수 9개 확인, 5건 통과 |
| macOS x64 | macOS 15 Intel GitHub 러너에서 dylib와 x64 휠 빌드 후 설치 | 편집 함수 9개 확인, 5건 통과 |

대표 테스트는 총 24건이 통과했다. macOS는 검증용 워크플로에서 휠의 대상 아키텍처를
명시했다. Windows 실행 검증은 Wine 환경에서 수행했다. [macOS 빌드 및 테스트 로그](https://github.com/sailingstone-io/sailing_pdf/actions/runs/44245353599)

---

## 0. 요약

- **목표**: PDF에 이미 있는 텍스트를 찾아 바꾸거나 지우는 공개 API(`Page.search_for`,
  `Page.replace_text`, `Page.delete_text`)를 추가한다. 바뀐 원래 글자는 저장한 파일의 쪽 내용에서
  실제로 사라져야 한다(덮어쓰기가 아님).
- **핵심 설계**: 원래 콘텐츠 스트림에서는 **바뀌는 글자의 바이트만** 정밀하게 지우고 나머지 바이트는
  한 글자도 건드리지 않는다. 새 글자는 **새 텍스트 객체**로 덧붙인다.
- **이렇게 하는 이유 (확인)**: PDFium의 `FPDFPage_GenerateContent`로 기존 객체를 고친 쪽을 다시
  쓰게 하면, 한글 공공문서에서 굵은 글자가 번져 보이는 손상이 생겼다. 반면 새 객체만 추가하면
  원래 바이트가 그대로 남았고 렌더링도 변하지 않았다(1.1절).
- **필요한 것**: sailing PDFium 패치에 내보내기 함수 8개를 추가한다. 그래서 이 기능은 **번들
  엔진에서만** 동작하고, pypdfium2 대체 엔진에서는 명확한 오류를 낸다.
- **예상 기간**: 1인 기준 약 12~19 작업일. 엔진 빌드 반복 비용이 가장 큰 변수다.

---

## 1. 배경

### 1.1 PDFium 재생성 측정 (확인)

같은 PDFium 빌드(pypdfium2 5.14.0 = PDFium 156.0.8076, 번들 엔진과 같은 기준)로 두 가지를 측정했다.

- **기존 객체 수정**: 첫 텍스트 객체의 채움색을 같은 값으로 다시 설정해 "수정됨"으로 표시만 하고,
  `FPDFPage_GenerateContent` → 비증분 저장 → 다시 열어 렌더링을 비교했다.
- **새 객체만 추가**: 작은 텍스트 객체 하나만 넣고 같은 과정을 거쳤다.

| 문서 | 기존 객체 수정 후 바뀐 픽셀 (72 dpi, 1~3쪽) | 새 객체만 추가한 뒤 (1~2쪽) |
| --- | --- | --- |
| `examples/report.pdf` (1쪽 문서) | 0 | 0, 원래 스트림 바이트 그대로 |
| `nist-gamma.pdf` | 0 | 0, 그대로 |
| `nist-nepa.pdf` | 0 (쪽에 바로 놓인 텍스트 객체가 없는 2쪽은 제외) | 0, 그대로 |
| `hybrid-table-debug.pdf` (1쪽 문서) | 0 | 0, 그대로 |
| `krihs-202505.pdf` (한글 공공문서) | 10,428 / 2,865 / 2,972 (전체의 0.6~2.1%) | 0, 그대로 |

`krihs-202505.pdf` 1쪽을 자세히 보면 다음과 같다.

- 글자 2,338개의 위치와 폭은 하나도 변하지 않았다.
- 그런데 채움+윤곽선(fill+stroke)으로 그린 굵은 글자가 **모두 뭉개진 것처럼 두껍게** 렌더링됐다.
  텍스트의 윤곽선 두께가 재생성 과정에서 보존되지 않은 것으로 보인다(증상은 확인, 원인은 가설).
- 연산자 수도 바뀌었다. `Tz`(장평) 351→0개는 행렬에 합쳐져 위치가 유지됐다. `W`(클리핑)는
  285→2개로 줄었다.
- 재생성은 **수정한 객체 하나만이 아니라 그 객체가 속한 스트림 전체**를 다시 쓴다. 쪽 내용이
  스트림 하나인 문서가 대부분이므로, 한 글자를 고쳐도 쪽 전체가 다시 쓰인다.

**결론**: PDFium 공개 API만으로 기존 객체를 지우거나 고치는 방식(설계 A)은 한글 HWP 계열 문서를
손상시킨다. 이 문서들이 주 사용처이므로 설계 A는 채택하지 않는다. 새 객체를 추가하는 경로는
안전하므로 새 글자를 넣는 데에는 그대로 쓴다.

### 1.2 지금 코드에서 쓸 수 있는 것 (확인)

| 구분 | 내용 |
| --- | --- |
| PDFium 함수 (번들 바인딩에 모두 있음) | 찾기: `FPDFText_FindStart/FindNext/GetSchResultIndex/GetSchCount`, `FPDFText_GetCharBox/GetLooseCharBox/GetCharOrigin/GetMatrix`, `FPDFText_GetTextObject`(글자→객체), `FPDFText_IsGenerated`, `FPDFText_HasUnicodeMapError` |
| | 객체 정보: `FPDFTextObj_GetText/GetFont/GetFontSize/GetTextRenderMode`, `FPDFPageObj_GetMatrix/GetBounds/GetFillColor/GetStrokeColor/GetStrokeWidth`, `FPDFPageObj_CountMarks/GetMark`, `FPDFPageObjMark_GetName/GetParamStringValue` |
| | 글꼴: `FPDFFont_GetGlyphWidth/GetGlyphPath/GetIsEmbedded/GetBaseFontName/GetFamilyName/GetAscent/GetDescent`, `FPDFGlyphPath_CountGlyphSegments` |
| | 새 객체: `FPDFPageObj_CreateTextObj`, `FPDFText_SetText/SetCharcodes`, `FPDFPageObj_SetMatrix/TransformF/SetFillColor/SetStrokeColor/SetStrokeWidth`, `FPDFTextObj_SetTextRenderMode`, `FPDFPage_InsertObject`, `FPDFPage_GenerateContent` |
| 편집 진입점 | `Page._edit` ([document.py:282](../sailing_pdf/document.py)): 문서 자체의 쪽을 열고(병합용 사본 아님), 끝나면 `_changed()`로 epoch를 올리고 memo를 비운다 |
| 좌표 변환 | `_edit._Geometry` ([_edit.py:124](../sailing_pdf/_edit.py)): 화면 기준 pt(왼쪽 위 원점) ↔ PDF 원래 좌표 |
| 입력 검사 | `_edit._text/_number/_box/_color/_wide` |
| 대체 글꼴 삽입 | `_edit.insert_text` ([_edit.py:327](../sailing_pdf/_edit.py)): `FPDFText_LoadFont`로 TrueType 전체 포함 |
| 저장 | `Document._serialize`는 `FPDF_NO_INCREMENTAL`로 저장([document.py:446](../sailing_pdf/document.py)). 증분 저장이 아니므로 고친 스트림의 이전 내용이 개정판으로 남지 않는다 |
| 패치 함수 탐지 방식 | `paper_columnfix._text_only_switch()`처럼 `getattr(_engine.LIBRARY, "...", None)`으로 패치 전용 함수를 찾는다. 새 함수도 같은 방식으로 찾는다 |

주의할 점이 하나 있다. 텍스트 전용 파싱(`FPDF_SetTextOnlyParsing`)으로 연 쪽에는 경로와 색이 없다.
**편집은 반드시 전체 파싱으로 연 쪽에서만** 해야 한다. 지금 `_edit`는 `document._pdf[i]`로 새로
열기 때문에 문제가 없지만, 새 코드에는 이 조건을 확인하는 코드를 넣는다.

---

## 2. 목표와 범위

### 2.1 공개 API (안)

```python
with sailing_pdf.open("invoice.pdf") as doc:
    page = doc[0]
    boxes = page.search_for("1,000원")                  # list[Box], 화면 기준 pt
    done = page.replace_text("1,000원", "2,000원")      # list[Replacement]
    page.delete_text("내부용")                          # 글자만 지우고 자리는 비워 둠
    page.delete_text(sailing_pdf.Box(60, 400, 300, 420))  # 영역 안의 글자 지우기
    doc.replace_text("2025년", "2026년")                # 모든 쪽, {쪽 번호: [Replacement]}
    doc.save("out.pdf")
```

| API | 인자 (기본값) | 반환 |
| --- | --- | --- |
| `Page.search_for(text, *, match_case=False, whole_word=False)` | PyMuPDF `search_for`처럼 기본은 대소문자 무시 | 일치 1건이 줄마다 상자 1개 |
| `Page.replace_text(old, new, *, count=None, match_case=True, whole_word=False, area=None, fit="squeeze", align="start", fontfile=None)` | `count=None`이면 모두, `area`는 찾을 범위를 제한하는 `Box` | `list[Replacement]` |
| `Page.delete_text(target, *, match_case=True, whole_word=False)` | `target`은 문자열 또는 `Box` | 지운 글자 수 |
| `Document.replace_text(old, new, *, pages=None, **options)` | 쪽마다 `Page.replace_text` | `dict[int, list[Replacement]]` |

```python
@dataclass(frozen=True)
class Replacement:
    rect: Box          # 지운 원래 글자의 상자 (화면 기준 pt)
    old: str
    new: str
    font: str          # 새 글자에 쓴 글꼴 이름
    fallback: bool     # 원래 글꼴 대신 fontfile을 썼는지
    scale: float       # 가로 압축 비율 (1.0이면 압축 없음)
    visible: bool      # 원래 글자가 보이는 글자였는지 (투명 OCR 층이면 False)
```

**오류 코드** (지금 편집 API처럼 `ValueError("코드")`):

| 코드 | 언제 |
| --- | --- |
| `text_editing_needs_sailing_engine` | 패치 함수가 없는 엔진(pypdfium2 대체 엔진) |
| `glyph_missing` | 원래 글꼴에 새 글자가 없고 `fontfile`도 없음. 메시지에 빠진 글자를 넣음 |
| `fontfile_required_for_text` | 대체 글꼴이 필요한데 Latin-1 밖의 글자 (기존 코드 재사용) |
| `replacement_too_wide` | `fit="error"`이거나, 압축 하한(0.75)으로도 들어가지 않음 |
| `match_spans_lines` | 일치가 두 줄 이상에 걸침 |
| `vertical_text_unsupported` | 세로쓰기 글꼴 또는 세로 방향 텍스트 |
| `text_in_form_xobject_unsupported` | 일치한 글자가 공유 묶음(Form XObject) 안에 있음 |
| `actual_text_unsupported` | 일치한 글자가 `/ActualText`가 있는 표시 구역 안에 있음 |
| `type3_font_replacement_unsupported` | Type3 글꼴 글자를 바꾸려 함 (지우기는 허용) |

찾는 글자가 없으면 오류가 아니라 빈 결과를 돌려준다. 한 번의 호출 안에서 처리할 수 없는 일치가
하나라도 있으면 **아무것도 바꾸지 않고** 오류를 낸다(3.8절).

### 2.2 1차 범위

- 가로쓰기 텍스트, 회전·기울어진 텍스트 행렬과 회전된 쪽(`/Rotate`)
- 단순 글꼴, CID 글꼴(한글), 원래 글꼴이 부분 포함된 경우
- 한 줄 안에서 여러 연산자나 객체로 쪼개진 일치 (`(1,) -15 (000)`처럼)
- 채움+윤곽선 굵은 글씨, 같은 글자를 살짝 비켜 두 번 그린 굵은 글씨
- 투명 텍스트(렌더 모드 3, OCR 층): 바꿀 수는 있지만 `visible=False`로 알림

### 2.3 1차 범위 밖

- 줄바꿈 재계산, 문단 흐름 맞추기(reflow), 뒤 글자 밀기
- 세로쓰기
- Form XObject 안의 텍스트 (머리말·꼬리말을 여러 쪽이 공유하는 경우가 많음)
- 주석·양식 필드 값의 텍스트: 쪽 내용이 아니므로 찾지 않음
- 이미지나 벡터 윤곽선으로 그린 글자 (스캔 문서): 텍스트 객체가 없으므로 찾을 수 없음
- 대체 글꼴의 부분 포함(subsetting): `insert_text`처럼 글꼴 전체가 들어감 (맑은 고딕 약 7.6 MB)
- 쪽 내용 밖에 남는 원래 텍스트: 메타데이터, 책갈피, 주석 내용, 구조 트리의 `/Alt`·`/ActualText`,
  양식 값. 그래서 **가림(redaction) 도구라고 안내하지 않는다**
- 이미지·도형 가리기 (PyMuPDF `apply_redactions(images=...)`에 해당)

---

## 3. 설계

### 3.1 전체 흐름 (한 쪽, 한 번의 호출)

1. **준비**: 엔진에 패치 함수가 있는지 확인한다. 전체 파싱으로 쪽을 열고, 같은 쪽 핸들에서
   텍스트 페이지를 만든다.
2. **찾기**: `FPDFText_FindStart`로 일치하는 글자 색인 구간을 모두 구한다. `area`가 있으면 그
   안의 일치만 남기고, `count`만큼 자른다. PDFium이 만들어 넣은 공백·줄바꿈
   (`FPDFText_IsGenerated`)은 지울 대상에서 뺀다.
3. **글자 → 코드 연결**:
   - `FPDFText_GetTextObject`로 각 글자의 텍스트 객체를 얻는다.
   - 패치 함수 `FPDFTextObj_GetCodeInfo`로 그 객체의 코드별 상자와 비교해, 글자 위치가 같은 코드
     색인을 찾는다.
   - 합자(ﬁ처럼 한 코드가 여러 글자가 되는 경우)는 코드 하나로 합친다. 일치가 합자의 일부만
     덮으면 코드 전체를 대상으로 하되, 새 글자 앞뒤에 남는 글자를 붙여 넣는다.
4. **중복 그리기 찾기**: 일치 상자와 겹치는 다른 텍스트 객체 가운데, 같은 글자를 같은 순서로
   담고 0.0~1.5 pt 안쪽으로 비켜 그린 코드도 대상에 넣는다(3.7절).
5. **검사**: 아래 중 하나라도 걸리면 2.1절의 오류를 내고, 아무것도 바꾸지 않는다.
   - 객체가 Form XObject 안에 있음, `/ActualText`가 있음, 세로쓰기, 일치가 여러 줄에 걸침
   - 새 글자의 글꼴을 정할 수 없음(3.5절), 너비 맞춤에 실패함(3.6절)
6. **스트림 수술**:
   - 대상 코드를 스트림별로 모은다. 패치 함수 `FPDFTextObj_GetSourceSpan`으로 각 객체를 만든
     글자 출력 연산자의 바이트 구간을 얻는다.
   - 그 연산자만 3.4절 규칙대로 다시 쓴다. 한 스트림 안의 수정은 뒤쪽 구간부터 적용한다.
   - `FPDFPage_SetContentStream`으로 저장한다. 다른 쪽과 공유하는 스트림이면 이 쪽만 새 스트림으로
     분리한다.
7. **다시 열기**: 쪽을 닫고 다시 연다. 쪽 객체가 옛 스트림 기준이기 때문이다.
8. **새 글자 넣기**: 일치마다 새 텍스트 객체를 만든다. 글꼴·크기·행렬·색·렌더 모드·윤곽선 두께를
   원래 글자에서 가져와 원래 첫 글자의 기준선 위치에 놓고, `FPDFPage_GenerateContent`를 부른다.
   이 경로는 새 스트림만 쓰고 원래 스트림은 그대로 둔다(1.1절에서 확인).
9. **검증 (내부, 짧게)**:
   - 다시 연 쪽의 텍스트 페이지에서 각 일치 영역의 글자가 새 텍스트와 같은지 확인한다.
   - 실패하면 이 호출로 바꾼 것을 되돌린다(3.8절).

### 3.2 PDFium 패치에 추가할 함수

새 패치 파일은 `pdfium/sailing-text-editing.patch`로 하고, 기존 텍스트 추출 패치 위에 적용한다.

| 함수 | 하는 일 | PDFium 안 구현 위치 (가설) |
| --- | --- | --- |
| `int FPDF_SailingTextEditingVersion()` | 기능 탐지와 버전 (1) | 새 파일 `fpdfsdk/fpdf_sailing_edit.cpp` |
| `FPDF_BOOL FPDFTextObj_GetSourceSpan(obj, int* stream, unsigned long* start, unsigned long* end, int* op)` | 이 객체를 만든 연산자(`Tj`·`TJ`·`'`·`"`)의 바이트 구간. `stream`은 쪽 `/Contents`의 색인이고, Form XObject 안이면 -1 | `CPDF_StreamContentParser`가 연산자마다 피연산자 시작 위치를 기록하고, `AddTextObject`에서 객체에 저장. 여러 스트림을 이어 붙인 오프셋은 기존 세그먼트 오프셋으로 스트림별 오프셋으로 바꿈 |
| `int FPDFTextObj_CountCodes(obj)` | 자간 표시를 뺀 코드 개수 | `CPDF_TextObject::m_CharCodes` |
| `FPDF_BOOL FPDFTextObj_GetCodeInfo(obj, int i, uint32_t* code, FS_RECTF* box, float* advance)` | 코드 값, 쪽 좌표 상자, 그 글자 자체의 진행 거리(TJ 단위: 글자 공간의 1/1000, `Tc`·`Tw`·`Tz` 반영, TJ 배열의 자간 숫자는 제외) | `m_CharPos`, `CalcPositionData` |
| `unsigned long FPDFTextObj_GetCodeBytes(obj, int i, void* buffer, unsigned long len)` | 코드를 이 글꼴 인코딩의 바이트로 (CMap에 따라 1~4바이트) | `CPDF_Font::AppendChar` |
| `unsigned long FPDFPage_GetContentStream(page, int index, void* buffer, unsigned long len)` | `/Contents`의 index번째 스트림을 풀어 낸 바이트 | `CPDF_StreamAcc` |
| `FPDF_BOOL FPDFPage_SetContentStream(page, int index, const void* data, unsigned long len)` | 스트림 내용 교체. 다른 쪽이 같은 스트림을 참조하면 이 쪽에만 새 스트림을 만들어 연결 | `SetDataAndRemoveFilter`, 페이지 사전들의 `/Contents` 검사 |
| `FPDF_BOOL FPDFFont_GetCharcode(font, uint32_t unicode, uint32_t* code, FPDF_BOOL* has_glyph)` | 유니코드에 해당하는 이 글꼴의 코드와, 포함된 글꼴에 그 글자 모양이 실제로 있는지 | `CharCodeFromUnicode`, `GlyphFromCharCode` != 0 |

- 텍스트 전용 파싱 패치는 `TJ` 배열을 객체 없이 처리한다. 구간 기록은 전체 파싱 경로에서만
  보장하고, 텍스트 전용 파싱으로 연 쪽에서는 `GetSourceSpan`이 실패하게 한다.
- 함수는 한 번에 모두 넣는다. 엔진 빌드가 비싸므로 패치를 여러 번 고쳐 빌드하는 일을 줄인다.
- sailing_pdf 쪽에서는 `_text_only_switch()`처럼 ctypes 원형을 직접 선언해 `LIBRARY`에서 찾는다.
  바인딩 파일(`_pdfium/_raw/bindings.py`)은 vendored 파일이므로 고치지 않는다.

### 3.3 Python 모듈 구성

| 파일 | 내용 |
| --- | --- |
| `sailing_pdf/_content_ops.py` (새로) | 콘텐츠 스트림 일부의 토큰 분석(리터럴 문자열의 이스케이프와 중첩 괄호, 16진 문자열, 배열, 숫자)과 글자 출력 연산자 다시 쓰기. PDFium과 무관한 순수 함수 |
| `sailing_pdf/_text_edit.py` (새로) | 패치 함수 탐지와 ctypes 원형, 찾기, 글자→코드 연결, 중복 그리기 찾기, 검사, 스트림 수술, 새 글자 배치, `Replacement` |
| `sailing_pdf/document.py` | `Page.search_for/replace_text/delete_text`, `Document.replace_text`. 쪽을 중간에 다시 열어야 하므로, `_edit`와 같은 무효화를 하되 문서 핸들과 쪽 번호를 넘기는 `_edit_document`를 추가 |
| `sailing_pdf/__init__.py` | `Replacement` 공개 |
| `sailing_pdf/_engine.py` | `TEXT_EDITING` (패치 함수 존재 여부) 추가, `engine_info()`에 표시 |

### 3.4 연산자 다시 쓰기 규칙

원래 글자를 지울 때는 지운 글자의 진행 거리를 TJ 배열의 숫자로 대신 넣는다. 원래 배열의 자간
숫자는 그대로 두고, 이웃한 숫자는 하나로 합친다. 그래서 **같은 연산자의
뒤 글자와, 같은 텍스트 블록에서 이어지는 다음 연산자의 위치가 그대로 유지**된다. TJ의 숫자 n은
위치를 `-n/1000 × 글자 크기 × 장평`만큼 옮기므로, 진행 거리 A(TJ 단위)를 비우려면 `-A`를 넣는다.

아래 예의 숫자는 Helvetica 폭 기준이다(숫자 556, 쉼표 278 → "1,000"은 2502).

| 원래 | "1,000"을 지운 뒤 |
| --- | --- |
| `(Total: 1,000 USD) Tj` | `[(Total: ) -2502 ( USD)] TJ` |
| `[(Total: 1,) -15 (000) ( USD)] TJ` | `[(Total: ) -2517 ( USD)] TJ` (지운 폭 834·1668과 남겨 둔 자간 -15를 합침) |
| `(1,000) '` | `T* [-2502] TJ` (`'`는 `T*` 다음 출력과 같음) |
| `2 0 (1,000) "` | `2 Tw 0 Tc T* [-2502] TJ` (`"`는 `Tw`·`Tc` 설정 + `'`와 같음) |

- 숫자만 있는 `[-2502] TJ`도 올바른 연산자다. 객체 전체를 지울 때도 위치 이동을 남기기 위해
  이 형태를 쓴다.
- 남는 글자는 원래 바이트를 그대로 쓴다. 다시 인코딩하지 않으므로 글리프가 바뀔 일이 없다.
- 다시 쓴 문자열은 16진 문자열로 쓴다. 리터럴 문자열의 이스케이프 실수를 피하기 위해서다.
- 수술 뒤 바뀌는 바이트는 대상 연산자 구간뿐이다. 이것을 테스트의 불변 조건으로 둔다(5.1절).

### 3.5 새 글자의 글꼴 고르기

1. **원래 글꼴**: 새 텍스트의 모든 글자에 `FPDFFont_GetCharcode`가 코드를 주고 `has_glyph`가
   참이면 원래 글꼴을 쓴다. `FPDFPageObj_CreateTextObj(doc, 원래 글꼴, 크기)`로 객체를 만들고
   `FPDFText_SetCharcodes`로 코드를 정확히 넣는다. 유니코드를 거꾸로 찾아 넣는
   `FPDFText_SetText`는 같은 글자에 코드가 여럿인 글꼴에서 다른 모양을 고를 수 있어 쓰지 않는다.
2. **일치가 여러 조각이면** 첫 조각의 글꼴부터 차례로 시도한다.
3. **`fontfile`이 있으면** 새 텍스트 전체를 그 글꼴로 쓴다(`insert_text`의 글꼴 불러오기 재사용).
   한 객체 안에서 글꼴을 섞지 않는다.
4. **아무것도 안 되면** `glyph_missing` 오류를 내고, 빠진 글자를 알려 준다.
5. Type3 글꼴은 1번을 건너뛴다. `fontfile`이 없으면 `type3_font_replacement_unsupported`.

한글 문서의 부분 포함 글꼴에는 숫자와 이미 쓰인 음절만 들어 있다. 그래서 숫자·날짜 교체는 대부분
1번으로 되고, 새 한글 단어는 `fontfile`이 필요할 가능성이 높다. 이 점을 문서에 분명히 쓴다.

### 3.6 너비 맞춤 (`fit`, `align`)

- 빈자리 너비 W는 지운 코드들의 진행 거리 합이다. 새 글자 너비 N은 고른 글꼴의 폭으로 계산한다
  (`Tc`·`Tw`는 원래 값을 적용).
- `align`: N ≤ W이면 빈자리 안에서 `"start"`(기본), `"end"`(표의 오른쪽 정렬 숫자에 맞음),
  `"center"`로 놓는다.
- `fit`: N > W일 때
  - `"squeeze"`(기본): 가로로 W/N만큼 압축한다. 하한은 0.75이고, 더 줄여야 하면
    `replacement_too_wide`
  - `"overflow"`: 압축하지 않는다. 뒤 글자와 겹칠 수 있다
  - `"error"`: 항상 `replacement_too_wide`
- 실제로 쓴 비율은 `Replacement.scale`로 돌려준다.

### 3.7 굵은 글씨와 중복 그리기

- **채움+윤곽선 굵은 글씨**(렌더 모드 2): 새 객체에 원래 렌더 모드, 윤곽선 색, 윤곽선 두께를
  그대로 준다. P0에서 새 객체에 대한 `w` 저장은 확인했다. 원래 글꼴의 코드를 다시 사용했을
  때 단순 글꼴과 한글 CID 부분 포함 글꼴은 각각 픽셀 차이 0개였다. 가로·세로 배율이 다른
  그래픽 변환을 적용한 굵은 글씨는 518픽셀이 달랐다. 편집용 새 객체에 한해 원래 윤곽선의
  변환 행렬을 함께 저장한다.
- **비켜 그린 중복**: 같은 글자를 0.3~1 pt 비켜 여러 번 그려 굵게 보이게 하는 문서가 있다.
  0.5 pt씩 옮겨 두 번 그린 P0 문서에서 검색 결과가 1건임을 확인했다. 3.1절 4단계에서 원래
  글자의 사본을 위치로 찾아 같이 지운다. 새 글자는 한 번만 그린다.

### 3.8 원자성, 캐시, 스레드

- **원자성**: 한 쪽의 모든 일치를 1~5단계에서 먼저 검사한다. 쪽 전체 또는 문서의 선택 쪽
  작업은 편집용 사본에 적용하고 재검증이 끝나면 반영한다. 오류가 발생하면 사본을 폐기해
  원래 스트림과 자원, 쪽별 캐시를 보존한다.
- **캐시**: `_edit_document`가 기존 `_edit`처럼 `document._changed()`를 부르고, 쪽 memo를 비우고,
  epoch를 맞춘다. 쪽 구조는 바뀌지 않으므로 `layout_epoch`는 그대로 둔다.
- **스레드**: 새 공개 메서드에는 기존 편집 API처럼 `@serialized`를 붙인다.
- **한도**: 한 호출의 일치 수는 10,000개로 제한하고, 넘으면 `too_many_matches`. 입력 문자열은
  `MAX_TEXT_CHARS`로 제한한다.

### 3.9 저장과 남는 데이터

- 비증분 저장이라 스트림의 이전 내용은 개정판으로 남지 않는다(확인).
- P0의 비증분 저장에서 삭제한 쪽의 고유 스트림은 사라졌다. 공유 스트림을 분리할 때를 빼고는
  **스트림을 제자리에서 교체**한다.
- P0에서 생성한 스트림에는 `/FlateDecode`가 적용됐다. PDFium의 일반 스트림 저장기가 필터
  없는 데이터를 압축하므로 `SetDataAndRemoveFilter`에 압축을 푼 바이트를 넘긴다.
- **잔존 검사**를 테스트에 넣는다. 저장 파일의 모든 스트림을 풀어서 지운 글자의 원래 코드 바이트열이
  쪽 내용에 없는지 확인한다.

---

## 4. 단계별 작업

작업 중에는 방금 바꾼 부분의 작은 테스트만 돌리고, 모든 구현이 끝난 뒤 중간 규모 테스트를 한 번
돌린다(5절).

### P0. 확인 실험 (1~2일)

| 작업 | 완료 기준 |
| --- | --- |
| 1.1절 측정 도구를 `tools/probe_regeneration.py`로 정리하고 번들 엔진으로 다시 측정 (1.1절은 설치된 pypdfium2의 기본 PDFium으로 측정함) | 같은 표를 다시 만들 수 있음, 번들 엔진 결과도 같음 |
| 새 텍스트 객체의 채움+윤곽선 굵은 글씨가 저장 파일에 제대로 쓰이는지 확인 | 원래 굵은 글씨와 렌더링 비교 결과를 기록 |
| 원래 글꼴로 만든 새 객체(`CreateTextObj` + `SetCharcodes`)가 저장·렌더링되는지 확인 | 한글 CID 부분 글꼴 1개, 단순 글꼴 1개 |
| 압축 없이 넣은 스트림이 저장 때 다시 압축되는지 확인 | 파일 크기 비교 |
| 엔진 빌드 환경 준비: Linux Docker에서 chromium/8076 + 기존 패치 빌드를 재현 | 패치 전후 같은 DLL/so를 만들 수 있음, 한 번 빌드 시간 기록 |

**판단 지점**: 3.7절의 윤곽선 두께 처리 방식을 여기서 정한다.

### P1. 엔진 패치 (3~5일)

| 작업 | 완료 기준 |
| --- | --- |
| 3.2절 함수 8개 구현 | Linux Docker 빌드 성공 |
| 구간 기록이 여러 스트림 `/Contents`, 인라인 이미지(`BI…EI`), 주석(`%`)이 섞인 스트림에서 맞는지 C 단위 확인 | 기록한 구간을 잘라낸 바이트가 원래 연산자와 같음 |
| (P0 결과에 따라) 텍스트 객체의 윤곽선 두께 쓰기 수정 | 굵은 글씨 렌더링 비교 통과 |
| `pdfium/README.md`에 새 함수 설명 추가 | — |
| 기존 추출 결과가 그대로인지 확인 | `tests/test_engine_parity.py` 통과 |

### P2. 스트림 수술 코어 (3~4일)

| 작업 | 완료 기준 |
| --- | --- |
| `_content_ops.py`: 토큰 분석, 4가지 연산자 다시 쓰기, 진행 거리 숫자 넣기 | 순수 Python 단위 테스트 (리터럴 이스케이프, 16진, 중첩 괄호, 숫자만 있는 배열) |
| `_text_edit.py`: 찾기, 글자→코드 연결(합자 포함), 검사, 스트림별 수정 모으기와 적용 | `delete_text`가 단순 문서에서 동작 |
| 중복 그리기 찾기 | 비켜 그린 굵은 글씨 고정 문서에서 화면에 원래 글자가 남지 않음 |
| 공유 스트림 분리, 텍스트 전용 파싱 조건 확인 | 직접 만든 공유 스트림 문서에서 다른 쪽이 바뀌지 않음 |

### P3. 새 글자 배치와 글꼴 (2~3일)

| 작업 | 완료 기준 |
| --- | --- |
| 원래 글자의 상태(글꼴·크기·행렬·장평·기준선 이동·색·렌더 모드·윤곽선)를 새 객체에 복사 | 일치 영역 밖의 렌더링 차이 0 픽셀 |
| 3.5절 글꼴 고르기, 3.6절 `fit`·`align` | 숫자 교체는 원래 글꼴로 됨, 새 한글 단어는 `glyph_missing` 또는 `fontfile` 사용 |
| 내부 검증과 되돌리기 (3.1절 9단계, 3.8절) | 일부러 실패를 일으켜도 문서가 호출 전과 같음 |

### P4. 공개 API 연결 (1~2일)

| 작업 | 완료 기준 |
| --- | --- |
| `Page.search_for/replace_text/delete_text`, `Document.replace_text`, `Replacement` 공개 | 2.1절 예제가 그대로 동작 |
| 오류 코드 연결, `engine_info()`에 `text_editing` 표시 | pypdfium2 대체 엔진에서 `text_editing_needs_sailing_engine` |
| 편집 뒤 같은 `Page`의 추출 결과가 새 텍스트를 반영 | `page.get_text()`에 새 텍스트 |

### P5. 테스트 (1~2일, 5절)

### P6. 문서·CI (1~2일)

| 작업 | 완료 기준 |
| --- | --- |
| `release.yml`: 새 패치 적용 단계와 `ENGINE_KEY`의 `hashFiles`에 새 패치 추가. `engine-update.yml`의 시험 적용에도 추가 | main 실행에서 5개 대상 엔진 빌드 성공 |
| README(한·영·일·중) 편집 절: 교체 예제와 결과 그림, 지원 범위의 "기존 텍스트 수정 미지원" 문장 수정 | 예제 결과를 그대로 보여 줌, 환경·측정 문장 없음 |
| `docs/guide*.md` API 표와 PyMuPDF 비교 표에 행 추가 | — |
| `CHANGELOG.md` Unreleased 항목 | — |

버전 올리기와 태그 릴리스는 이 계획에 넣지 않는다. 별도로 결정한다.

---

## 5. 테스트 계획

### 5.1 불변 조건 (모든 교체·삭제 테스트에서 확인)

1. **바이트 보존**: 수정한 스트림에서 대상 연산자 구간 밖의 바이트가 원래와 같다.
2. **잔존 없음**: 저장 파일의 쪽 내용에 지운 글자의 코드 바이트열이 없다.
3. **위치 보존**: 일치 뒤에 오는 글자의 상자가 0.01 pt 안에서 그대로다.
4. **렌더링 보존**: 일치 상자를 2 pt 넓힌 영역 밖은 렌더링 차이가 0 픽셀이다.
5. **추출 결과**: `get_text("raw")`에서 원래 문자열은 사라지고 새 문자열이 나온다.

### 5.2 고정 문서 (reportlab과 직접 쓴 콘텐츠 스트림으로 생성, `tests/test_text_edit.py`)

- Latin 단순 글꼴 `Tj`, 자간 조정이 있는 `TJ`, `'`·`"` 연산자
- 한글 CID 부분 포함 글꼴 (reportlab의 TTF 부분 포함)
- 채움+윤곽선 굵은 글씨, 비켜 그린 중복 굵은 글씨
- `Tz` 장평, `Ts` 기준선 이동, 회전 행렬, `/Rotate 90` 쪽
- 한 일치가 여러 연산자에 걸친 경우, 합자
- 공유 콘텐츠 스트림, Form XObject 안 텍스트 (오류 확인), `/ActualText` (오류 확인)

### 5.3 마지막 중간 규모 확인 (한 번)

`examples/report.pdf`, `.venv/real-docs`의 `krihs-202505.pdf`·`nist-gamma.pdf`·`nist-nepa.pdf`·
`hybrid-table-debug.pdf`에서 문서마다 3~5개 문자열을 바꾸고 5.1절 불변 조건을 확인한다. 개인
코퍼스(`D:\insight-document-parser`)는 결과 수치만 기록하고 내용은 출력하지 않는다.

### 5.4 실행 환경

- 패치 함수가 필요하므로 번들 엔진에서 실행한다.
- 이 PC에서는 Windows 애플리케이션 제어가 번들 DLL을 막을 때가 있다. 그럴 때는 Linux Docker
  컨테이너(0.5.0 manylinux 휠 + 저장소의 `*.py` + 새로 빌드한 엔진)에서 실행한다.
- pypdfium2 대체 엔진에서는 `text_editing_needs_sailing_engine` 테스트만 돈다.

---

## 6. 위험과 대응

| 위험 | 영향 | 대응 |
| --- | --- | --- |
| 엔진 빌드 한 번이 오래 걸려 패치 수정 반복이 느림 | 일정 | 함수 8개를 한 번에 설계·구현, Docker 빌드 캐시, C 단위 확인을 먼저 |
| 텍스트 전용 파싱 패치와 구간 기록이 충돌 | 잘못된 구간 → 다른 글자 삭제 | 구간은 전체 파싱에서만 기록, 구간을 잘라낸 바이트가 연산자 형태인지 Python에서도 검사 |
| 비켜 그린 중복 사본을 놓침 | 원래 글자가 화면에 남음 | 위치 기반 재검색, 5.1절 렌더링 조건으로 확인 |
| 부분 포함 글꼴에 새 글자가 없음 (한글에서 흔함) | 교체 실패 | 명확한 오류와 `fontfile`, 문서에 안내. 글꼴 부분 포함은 2차 후보 |
| ToUnicode가 깨진 문서 | 찾기 실패 | `FPDFText_HasUnicodeMapError`면 결과에 경고, 문서에 한계로 명시 |
| 쪽 내용 밖에 남는 원래 텍스트 | 민감 정보가 남을 수 있음 | 가림 도구가 아니라고 문서에 명시 (2.3절) |
| 저장 때 압축이 안 됨 | 파일 크기 증가 | P0 확인, 필요하면 패치에서 Flate 압축 |
| PDFium 판 올림(8100 이후) 때 패치 재조정 | 유지 비용 | `engine-update.yml`의 시험 적용에 새 패치 포함, 함수를 새 파일에 모아 충돌 줄이기 |

---

## 7. 결정이 필요한 것

| 항목 | 권장안 | 다른 안 |
| --- | --- | --- |
| 번들 엔진 전용으로 제공 | 예. 대체 엔진에서는 오류 | 대체 엔진에서는 재생성 방식으로 경고와 함께 허용 (한글 굵은 글씨 손상 위험) |
| 패치 파일 | 새 파일 `sailing-text-editing.patch` | 기존 `sailing-text-extraction.patch`에 합치기 (CI 수정은 적지만 검토가 어려움) |
| `search_for` 대소문자 기본값 | PyMuPDF와 같이 무시 | 교체와 같이 구분 |
| `fit` 기본값 | `"squeeze"` (하한 0.75) | `"error"` |
| 1차에 `delete_text` 포함 | 포함 (교체와 같은 코어라 추가 비용이 작음) | 교체만 |

---

## 8. 2차 후보

- Form XObject 안의 텍스트 교체 (공유 범위를 묻는 옵션 포함)
- `/ActualText`와 구조 트리 `/Alt` 갱신
- PyMuPDF 호환 `add_redact_annot` / `apply_redactions` (텍스트만): 3.1절 코어 재사용
- 대체 글꼴 부분 포함 (fontTools 선택 의존성)으로 파일 크기 줄이기
- 같은 줄 뒤 글자 밀기 (간단한 줄 단위 reflow)
- 세로쓰기
- 새 PDFium 함수를 PDFium 본 저장소에 기여
