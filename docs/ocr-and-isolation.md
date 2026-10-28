# OCR, True Human Reading, 격리 처리

버전 0.5.0은 pip 설치에 OCR 엔진과 한국어·영어 데이터를 기본 포함합니다.

스캔 PDF의 글자는 로컬 Tesseract로 인식하고, 인식한 요소의 순서는 **True Human
Reading(THR)의 계층 구역화**로 복원합니다. 일반 텍스트 PDF에는 OCR을 실행하지
않습니다. GPU, 외부 API, 모델 서버는 필요 없습니다.

## 설치와 사용

```bash
python -m pip install "git+https://github.com/Aminoragit/sailing_pdf.git@main"
```

pip가 `tesserocr==2.12.0`의 Tesseract·Leptonica 포함 wheel을 함께 설치합니다.
공식 [tessdata_fast](https://github.com/tesseract-ocr/tessdata_fast)의 한국어·영어
데이터는 sailing_pdf의 wheel과 소스 패키지에 들어 있습니다. 기본 언어는
`kor+eng`이며 설치 후 오프라인으로 인식합니다. 별도 실행 파일 설치, PATH 설정,
언어 데이터 다운로드는 필요 없습니다. [지원 플랫폼](guide.md#설치).

```python
import sailing_pdf

result = sailing_pdf.extract("scan.pdf", isolated=True)
print(result.markdown)
for page in result.pages:
    print(page.diagnostics.reading_order_strategy, page.diagnostics.warnings)
    for block in page.blocks:
        print(block.reading_order, block.reading_zone_path, block.source)
```

`sailing_pdf.extract_isolated()`도 같은 인자와 결과를 지원합니다. 열린 문서의
`page.get_text()` / `page.extract()` / `page.get_text("words")`에도 OCR을 적용하며,
한 `Page` 객체에서 DPI를 바꾸거나 단어 좌표를 요청해도 인식 결과를 재사용합니다.
`analyze_pdf()`는 기존의 네이티브 텍스트 레이아웃 API입니다. 스캔에는 `extract()`를
사용하세요. PDF 원본에 검색용 텍스트 층을 쓰거나 파일을 수정하지는 않습니다.

```bash
sailing-pdf scan.pdf --isolated
sailing-pdf scan.pdf -o output --isolated
sailing-pdf document.pdf --ocr off --no-tables
```

기본 `tesseract_command="auto"`는 pip의 OCR 런타임을 별도 프로세스에서 실행하며
외부 `TESSDATA_PREFIX` 대신 패키지 데이터를 사용합니다. 호스트 정책 등으로 해당
런타임을 로드하지 못하면 이미 설치된 시스템 Tesseract를 같은 시간 한도 안에서
시도하고 `ocr_runtime_fallback` 경고를 남깁니다. 엔진이 모두 없으면
`ocr_unavailable`, 데이터 로드·인식에 실패하면 `ocr_failed`를 반환합니다.

고급 설정에서만 `tesseract_command` / `--tesseract`로 다른 실행 파일을,
`tessdata_dir` / `--tessdata-dir`로 다른 언어 데이터를 지정할 수 있습니다.
영문 전용 작업은 `Settings(ocr_languages="eng")`로 언어를 좁힐 수 있습니다.
설치·오프라인 검증은 [pip 설치 검증](pip-ocr-installation.md), 구성 요소별 라이선스는
[제3자 고지](../THIRD_PARTY_NOTICES.md)에 있습니다.

## 필요한 쪽만 인식

| 설정 | 동작 |
| --- | --- |
| `ocr="auto"` (기본) | 쪽의 20% 이상인 래스터 이미지에 충분한 네이티브 텍스트 층이 없는 경우 인식. 긴 native 제목과 스캔 본문이 섞인 쪽도 처리 |
| `ocr="off"` | OCR을 실행하지 않음 |
| `ocr="force"` | 전체 쪽을 OCR 결과로 읽음. 엔진 부재·인식 실패를 예외로 보고 |

자동 모드는 네이티브 텍스트를 그대로 유지하며 해당 글자의 렌더링 픽셀을 가려
중복 인식을 막습니다. 이미지 안에 native 글자가 64자 이상이고 그 경계가 이미지
면적의 35% 이상에 걸치면 사용 가능한 텍스트 층으로 간주합니다. 이 기준도 문서의
진실성을 보증하지는 않으므로 잘못된 텍스트 층을 강제로 다시 읽을 때는 `force`를
선택할 수 있습니다. 이때 기존 텍스트까지 다시 인식하므로 정확도와 비용이 달라집니다.
텍스트 전용 경로에서는 이미지의 종류·좌표만 먼저 검사해 작은 로고 때문에 벡터
경로까지 다시 파싱하지 않으며, 이미지가 Form 안에 들어 있어도 변환 좌표를 적용합니다.

자동 모드에서 엔진이 없거나 OCR이 실패하면 원래 본문과 함께 명시적인 쪽 경고를
반환합니다. 빈 본문을 성공적인 인식으로 간주해서는 안 됩니다. `ocr_applied`가
있는지 확인하세요. OCR이 필수인 작업은 `force`나 경고 검사를 사용하세요.

## THR에서 적용한 부분

0.4.2는 낮은 신뢰도의 한글 표 셀과 저해상도 영문 단어를 원래 픽셀로 재검사합니다.
셀은 주변 괘선과 분리하고, 영문 단어는 인접 단어의 중간 지점까지 여백을 확인해
잘린 글자 획을 포함합니다. 보정된 단어도 원래 줄·좌표를 유지합니다. 시간·픽셀 한도와
신뢰도·숫자 보존 조건을 통과한 결과만 채택합니다. [실제 라벨·타자기 오독 수정](ocr-label-repair.md).

0.4.1은 벡터 괘선 또는 축소 래스터에서 확인한 격자에 OCR 단어 좌표를 배정합니다.
표를 하나의 블록으로 읽고 셀에 배정한 단어만 본문에서 제거해 중복을 막습니다.
`page.find_tables()`와 `get_text("words")`도 같은 인식 캐시와 셀 순서를 사용합니다.
강제 OCR에서는 기존 텍스트 층의 셀 본문을 가져오지 않습니다. 흐린 점선은 확인된
표 범위 안에서만 보완하며, 괘선이 없거나 심하게 훼손된 표의 구조 복원을 보장하지
않습니다. [실문서 수정 전후·원자료](real-document-fixes.md)를 확인하세요.

참조는 사용자가 연결한 `true_human_reading_paper`의 `e1cd329`입니다. 논문 4.2–4.6절,
부록 A와 `experiments/run_eval.py`의 통제된 배치 사례를 확인했습니다. 그 저장소의
평가 코드가 참조하는 운영용 `reading_order` 모듈은 저장소에 포함되어 있지 않습니다.
따라서 운영 코드를 그대로 옮겼다는 의미가 아니라, 확인 가능한 설계와 사례를
PDF의 글자·줄·블록 구조에 맞게 구현한 것입니다. 출처는 [NOTICE](../NOTICE)에 있습니다.

처리 흐름은 다음과 같습니다.

1. OCR 단어 좌표로 원문 줄을 만들고 네이티브 본문과 합칩니다. OCR 엔진이 여러
   열을 한 줄로 합쳤으면 큰 단어 간격에서 나누고, 같은 문장을 조각냈으면 가까운
   조각을 다시 연결합니다. 엔진의 line ID를 읽기 순서의 정답으로 취급하지 않습니다.
2. 긴 수평 구분선으로 큰 구역을 나누고, 전폭 제목을 별도 띠로 분리합니다.
3. 세로선·패널 경계·여백으로 열을 나눕니다. 상자가 겹쳐 여백이 없어도 반복되는
   열 중심 간격으로 구분합니다. 약한 중심 절단은 교차 상자 비율 20% 이하로 제한합니다.
4. 구역과 열을 완료한 뒤 다음 구역으로 이동하고, leaf 안에서는 시각 행을 좌→우로
   읽습니다. 작은 번호 조각은 옆 제목에 붙여 순서가 갈라지지 않게 합니다.
   번호 값은 위치가 같은 경우의 보조 키이며 문서의 시각 배치를 뒤집지 않습니다.
5. 표·그림 블록은 통째로 배치하고, 전체 쪽 스캔 이미지는 배경으로 분리합니다.
6. 입력 ID가 하나도 추가·누락·중복되지 않았는지, 완료한 leaf 구역으로 재진입하지
   않는지 검증합니다. Markdown과 본문은 같은 정렬 블록에서 생성합니다.

THR의 번호·제목 처리는 원래 요소들의 위치 관계를 묶는 방식입니다. 내용을 추측해서
수정하거나 LLM으로 문장을 생성하지 않습니다. 스캔된 표의 셀 구조 인식은 별도의
문제이며, 이 변경이 스캔 표를 네이티브 PDF의 괘선 표와 동일하게 복원한다는 뜻은 아닙니다.

인식 뒤에는 `ocr_refine=True`로 픽셀 근거 보정을 수행합니다. 한글 문장 속 낮은
신뢰도의 영문/숫자 오독과 저해상도 단어를 원본 영역에서 다시 읽습니다. 대상 영역은
최대 64개, 합계 픽셀 한도 안에서 TIFF 프레임으로 묶어 **추가 프로세스 한 번**에
인식합니다. 전체 쪽을 다시 읽지는 않습니다. 원래 좌표를 유지하며 신뢰도 상승·문자
종류·길이 검사를 통과한 후보만 반영합니다. 단어 사전이나 평가 정답은 사용하지 않습니다.

저해상도의 점·쉼표는 실제 잉크 성분과 기준선을 검사합니다. 실제 쉼표의 꼬리,
내림획, 여러 숫자 구분자의 대응이 모호하면 유지합니다. 한글 조각 사이의 띄어쓰기는
실제 빈 픽셀 열의 폭으로 판단합니다. 이 휴리스틱도 다른 글꼴·문서에서 완전함을
보증하지는 않으므로 필요하면 `ocr_refine=False` / `--no-ocr-refine`로 끌 수 있습니다.

OCR 및 복잡한 구역 페이지의 진단 전략은 `thr-hierarchical-1`입니다. 블록의
`reading_order`는 1부터 시작하고 `reading_zone_path`는 계층 구역 경로입니다.
`source`는 `native`, `ocr`, 또는 두 출처가 섞인 문단의 `hybrid`입니다. 기존 스키마 1에 선택적 필드를 추가했으며
일반 네이티브 쪽은 기존 `paper-columnfix` 전략을 유지합니다.

## 시간과 자원 제한

| 설정 | 기본값과 의미 |
| --- | --- |
| `ocr_dpi` | 최대 300. 보통 원본 스캔 해상도에 맞추며, 120dpi 미만의 작은 글자에 한해 한도 내에서 2배 Bicubic 보간 |
| `max_ocr_pixels` | 800만 픽셀. `max_page_pixels`와 함께 렌더링 전에 제한 |
| `ocr_timeout` | 1차 인식과 선택적 단어 재인식이 공유하는 30초 deadline. 넘으면 프로세스 트리 종료 |
| `ocr_psm` | 0: 일반 문서는 잉크 분포로 6/3 선택. `kor`가 포함되면 6으로 단어를 인식한 뒤 THR이 열을 복원. 3/4/6/11/13 직접 지정 가능 |
| `ocr_min_confidence` | 60. 미만이면 `ocr_low_confidence`; 값은 정확도 확률이 아님 |
| `ocr_refine` | 기본 True. 문제 단어만 한 번 묶어서 재인식하고, 점·쉼표·한글 간격은 픽셀에서 검사 |
| CPU | Tesseract OpenMP 스레드 1개. 네이티브 PDF에는 OCR 미실행 |
| THR | 재귀 깊이 8, 요소 1만 개. 선택적 번호·패널 탐색에도 별도 크기 상한 |
| `isolation_timeout` | 문서 추출 전체의 wall-clock 제한 60초 |
| `isolation_memory_mb` | 512 MiB. Windows는 Job 전체 합계, POSIX는 프로세스별 주소 공간 제한 |

OCR은 쪽 단위로 처리하고 이미지·버퍼는 사용 후 닫습니다. 출력 DPI와 인식용 DPI는
독립적입니다. 기존 PDF·글자·누적 출력·이미지 제한도 그대로 적용합니다.

`isolated=True`에서는 PDF를 여는 단계부터 자식 프로세스 안에서 실행합니다. 쪽 수가
적어도 격리를 생략하지 않습니다. Windows Job Object, POSIX process group과
`RLIMIT_AS`/`RLIMIT_CPU`를 사용하며, 타임아웃·중단 시 자식 OCR까지 종료합니다.
부모는 크기가 제한된 JSON으로만 결과를 복원하고 출력 파일은 임시 공간에서 작업한
후 배포합니다. 실패 시 최종 출력 폴더에 불완전한 결과를 남기지 않습니다.

이는 충돌·시간·메모리의 **프로세스 격리**입니다. 파일 접근 권한과 네트워크를
제한하는 OS 샌드박스는 아닙니다. 서비스의 권한 격리는 컨테이너/제한 계정 등으로
구성해야 합니다. `open()`으로 이미 연 문서는 그 호출 시점에 현재 프로세스에서
파싱되므로, 불신 입력에는 `extract(..., isolated=True)`를 직접 사용하세요.

## 진단

- OCR: `ocr_applied`, `ocr_unavailable`, `ocr_failed`, `ocr_timeout`, `ocr_no_text`,
  `ocr_low_confidence`, `ocr_pixel_limit_exceeded`, `ocr_low_resolution`, `ocr_upscaled`,
  `ocr_object_limit_exceeded`, `ocr_object_scan_failed`.
- 보정: `ocr_script_refined`, `ocr_word_refined`, `ocr_punctuation_refined`,
  `ocr_refinement_timeout`, `ocr_refinement_failed`, `ocr_refinement_limit_exceeded`.
  보정 실패 시 원래 인식 결과를 유지하고 경고합니다. 평균 신뢰도는 1차 인식 값이며
  보정 후 문자가 옳다는 확률이나 검증 인증이 아닙니다.
- 읽기 순서: `reading_order_center_split`, `reading_order_relaxed_split`,
  `reading_order_budget_exceeded`, `duplicate_text_removed`, `overlapping_text`.
- 격리 실패 예외: `isolation_timeout`, `isolated_process_failed`,
  `process_limits_unavailable`, `worker_result_invalid` 및 기존 처리 한도 코드.

낮은 해상도, 손글씨, 심하게 기운 스캔과 구조가 모호한 자유 배치에서는 인식과
읽기 순서의 완전성을 보장할 수 없습니다. 실제로 다른 두 글자가 같은 위치에
겹치면 삭제하지 않고 `overlapping_text`로 알립니다. THR은 식별 가능한 시각적
구역을 전제하며, 사람 사이에서도 모호한 순서까지 유일한 정답으로 만들지는 않습니다.

## 검증과 재현

[실측 JSON](resilience-benchmark.json)은 Windows x64/Python 3.15, Tesseract 5.4.0,
공식 한국어 fast 모델과 로컬 영문 모델로 생성한 합성 PDF를 측정한 결과입니다.
처리 시간은 import를 제외하되 OCR 하위 프로세스의 시작 비용은 포함합니다.
메모리는 전체 프로세스 트리의 RSS를 10ms마다 샘플링한 최대값입니다. 짧은 샘플의
CER은 공백과 대소문자를 제외한 문자 편집거리이므로 실문서의 일반 정확도를 뜻하지 않습니다.

```bash
python -m pip install psutil             # 벤치마크 계측 전용
python benchmarks/resilience.py --tesseract /path/to/tesseract --tessdata-dir /path/to/tessdata --font /path/to/korean-font.ttf
python -m pytest -q
```

실제 OCR 테스트는 엔진이 설치된 경우 실행합니다. 한국어 통합 테스트에는
`SAILING_PDF_TEST_TESSDATA`로 `kor.traineddata`와 `eng.traineddata`가 있는 폴더를
지정합니다. THR의 겹친 열·제목·구분선·패널·번호·표/그림 ID 보존 테스트와
타임아웃·메모리·자식 프로세스 정리 테스트는 별도로 포함되어 있습니다.

더 넓은 입력에 대한 실패 발견·수정과 25개 PDF/81개 배치 변형의 검증은
[자가 테스트 보고서](self-audit.md)에 있습니다. 항목 순서, 문장 보존, 문자 오류를
따로 측정하므로 번호만 맞고 본문이 손상된 결과를 완전한 성공으로 취급하지 않습니다.
후속 [문자 정확도 개선 보고서](ocr-quality.md)에는 기존 25개와 추가 4개의 문서를
3회씩 측정한 결과가 있습니다. 29개 모두 대소문자·문장부호·단어 공백을 포함한 본문이
일치했고(줄바꿈만 정규화), 일반 문서 전체에 대한 100% 보장은 하지 않습니다.

## 라이선스

Tesseract와 공식 tessdata_fast는 Apache-2.0입니다. 기존 PDFium/Pillow 및 OCR
실행 파일의 Leptonica·코덱 등은 각자의 라이선스와 고지를 유지합니다.
외부 배포물의 고지는 [THIRD_PARTY_NOTICES](../THIRD_PARTY_NOTICES.md)를 따르세요.
평가 코드에서 사용한 PyMuPDF/NumPy, OLMOCR 서버, VLM은 제품의 의존성에 추가하지
않았습니다. 모델·실행 파일을 포함해 재배포할 때는 정확히 포함한 빌드의 고지도 함께
배포해야 합니다.
