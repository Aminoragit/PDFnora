# sailing_pdf 개선 작업 이어가기 계획서

작성: 2026-11-12 · 대상 브랜치: `temp1` (재개 기준 HEAD `e07c701`, 커밋 완료) · 패키지 버전 `0.5.0`

근거: kiro 세션 `sess_201850f7-5fde-4027-a3aa-dad0c9c5efd5`
(`~/.kiro/sessions/74f81780f115c266/sess_201850f7-…/messages.jsonl`, `sub-executions/*.jsonl`),
`세션 요약.md`의 "2026-11-11 세션" 절, `.venv/defects/` 작업 폴더, 2026-11-12에 다시 실행한 비교 도구 결과.

표기: "확인"은 2026-11-12에 직접 다시 확인한 것, "기록"은 kiro 세션 로그에만 있는 것이다.

## 실행 결과 (2026-11-12)

결함 2~8 수정은 로컬 커밋에 반영됐다. 1.2~1.4절과 1~6단계의 상세 목록은 재개 당시 상태와 후보 검증을 보존한 것이다. 실제 실행 범위와 남은 제약은 아래 결과 문서에 기록했다. Stage 7 includes the completed Linux bundled-wheel follow-up.

| 단계 | 실행 결과 |
|---|---|
| 0 | 기존 커밋과 기준선 일치 확인. 커밋 상태 정정 `5685c04`. |
| 1~3 | 첨자 `127cbc4`, THR `371cdab`, OCR `72c75ba`. 모호한 OCR 단어는 보존했다. |
| 4~5 | 사이드바·차트·포스터·표·양식 `011c938`, Python별 Unicode 판정 고정 `59a3ff9`. |
| 6 | [재감사](reading-order-reaudit-2026-11-12.md). 21쪽 점수 악화 0, native 815쪽 문자 보존, OCR-auto 102쪽 비교. 전체 테스트에서 발견한 문제를 수정하고 변경 관련 사례만 재검증했다. |
| 7 | [Installation results](install-validation-2026-11-12.md) and [Linux bundled wheels](linux-bundled-wheel-validation-2026-11-12.md): Windows x64 3.10–3.15, Linux x64 bundled wheel 3.10–3.15, ARM64 3.12 under QEMU, actual English/Korean OCR and isolated CLI passed. Windows OCR policy limits remain recorded. |
| 8 | 변경 이력과 가이드·추적표를 갱신하고 주제별 로컬 커밋을 완료했다. |

---

## 1. 지금 상태

### 1.1 끝난 일 (kiro 세션 1~3차, 실제 트리에 반영됨)

검토 보고서 P0~P3와 Python 3.10~3.15 요구사항은 구현·검증 및 커밋까지 끝났다. 기존 구현은 `0b775a7`~`2f95d95`, 이 계획서는 `e07c701`에 커밋되었다.

| 항목 | 결과 |
|---|---|
| P0 병렬 픽셀 예산 | 출력·worker 시작 전에 `total_pixel_limit_exceeded`. 첫 worker 실패 시 나머지 즉시 중단 |
| P1 bytes 입력 복제 | 임시 파일 1개 공유. kdi-outlook(workers=4) stdin 93.9 MB → 4.4 KB, RSS 446 → 267 MiB |
| P1 CLI 기한 | `--timeout`·`--memory-mb`가 `--isolated`를 켬, `--worker-timeout` 추가, 오류 코드 12개 추가 |
| P1 엔진 검증 | `tests/test_engine_parity.py` (13문서·31쪽·8 API) |
| P2 퍼징·sanitizer | 차등 퍼징으로 C 버그 4건 수정, `tools/native_sanitizer.py` (ASan+UBSan) |
| P3 컴파일 경고 | 3.10~3.13 헤더 매크로 재정의 경고 0 |
| 읽기 순서 결함 1 | 한 행의 조각을 왼쪽→오른쪽으로 (Python + C). 818쪽 중 396쪽 순서 변경, 감사 악화 0 |
| 속도 (결과 동일) | `extract()` kdi −42%, ipcc −17%; `analyze_pdf` ipcc −34% |
| Python 3.10~3.15 | 6개 버전 × (C 코어, 순수 Python, pypdfium2) 결과 바이트 단위 동일 |

- 확인: 마지막 전체 테스트 로그 `build/verify/final-315.log` = **1307 passed, 2 skipped** (Python 3.15, 2026-11-11 18:15 KST).
- 확인: 그 테스트가 끝난 뒤 바뀐 파일은 문서 2개(`docs/native-core-2026-11-11.md`, `세션 요약.md`)와 이 계획서뿐이다. `sailing_pdf/`, `tests/`, `tools/`, `benchmarks/`는 그대로이므로 위 테스트 결과는 현재 트리에 유효하다.
- 재개 확인(2026-11-12): 기존 변경은 모두 커밋 완료. `git status --short` 출력 없음(깨끗한 작업 트리), HEAD `e07c701`.

### 1.2 끊긴 지점

마지막 턴의 사용자 요청은 두 가지였다.

1. "결함 해결하십시오." → 읽기 순서 감사(`docs/reading-order-audit-2026-11-11.md`)의 **결함 2~8**
2. "완료 후 docker에서 linux와 window에서 별도 조치없이 import 만으로 바로 사용가능하도록 되어 있는지 확인바랍니다."

kiro는 기준선을 고정한 뒤 서브 에이전트 4개를 병렬로 띄웠고, 약 25분 뒤(19:05 KST) 4개 모두
`Sub-agent execution failed: Invalid model ID: claude-opus-5.5` (`InvalidModelError`)로 종료됐다. 세션 상태는 `failed`다.

- 확인: **실제 트리에는 결함 2~8 관련 변경이 하나도 들어가지 않았다.**
  `diff -rq .venv/defects/baseline/sailing_pdf sailing_pdf` 결과가 비어 있다.
- 에이전트별 진행분은 각자의 작업 사본 `.venv/defects/<이름>/work/sailing_pdf`에만 있다.
- 요청 2(설치 검증)는 시작하지 않았다.

### 1.3 결함별 진행 상태

단계: 분석 → 구현 → 측정 → 테스트 → 실트리 반영 → 기록

| 결함 | 내용 | 작업 사본 | 분석 | 구현 | 측정 | 테스트 | 반영 | 기록 |
|---|---|---|---|---|---|---|---|---|
| 6 | 본문보다 큰 줄의 첨자 분리 (dino p1, tempo p9) | `scripts` | 완료 | v1 완료 | 완료 | 초안만 | 안 됨 | 안 됨 |
| 7 | THR x 분할이 OCR 그림 텍스트를 가름 (tempo p7) | `thr` | 완료 | v2 완료 | 일부 | 안 됨 | 안 됨 | 안 됨 |
| 8 | 슬라이드 배너의 OCR 잡음 (tempo 6쪽) | `ocr-banner` | 완료 | v1, 회귀 1건 | 일부 | 안 됨 | 안 됨 | 안 됨 |
| 4 | 사이드바+본문을 한 단으로 읽음 (samsung p12) | `segmentation` | 완료 | 초안, 미실행 | 안 됨 | 안 됨 | 안 됨 | 안 됨 |
| 2 | 나란한 차트를 행 단위로 읽음 (kdi p19, ipcc p33) | `segmentation` | 완료 | 안 됨 | 안 됨 | 안 됨 | 안 됨 | 안 됨 |
| 3 | 포스터 패널 여백을 넘는 줄 병합 (cern-poster) | `segmentation` | 완료 | 안 됨 | 안 됨 | 안 됨 | 안 됨 | 안 됨 |
| 5 | 양식의 행 절반·여백 주석 (irs-1040 p1) | `thr` | 감사 문서만 | 안 됨 | 안 됨 | 안 됨 | 안 됨 | 안 됨 |

### 1.4 감사 점수 기준선 (`.venv/defects/baseline-audit.json`)

| 쪽 | 결함 | regions | word-pair | line LCS | word LCS | 참고 |
|---|---|---|---|---|---|---|
| dino-p1 | 6 | 36/36 | 0.9999 | 1.0000 | 0.9787 | 확인: scripts v1에서 word LCS 1.0000 |
| tempo-s9 | 6 | 6/6 | 1.0000 | 1.0000 | 0.9811 | 확인: scripts v1에서 word LCS 1.0000 |
| tempo-s7 | 7 | 5/6 | 0.9598 | 1.0000 | 0.8889 | 확인: thr v1에서 6/6, word-pair 1.0000 |
| kdi-p19 | 2 | 74/76 | 0.9583 | 1.0000 | 1.0000 | stock PDFium은 76/76 |
| ipcc-p33 | 2 | 131/132 | 0.9630 | 0.7188 | 0.8538 | |
| cern-poster | 3 | 422/467 | 0.9113 | 0.5369 | 0.6132 | stock PDFium은 line 0.839, word 0.866 |
| samsung-p12 | 4 | 14/15 | 0.9858 | 0.8621 | 0.9592 | |
| irs-p1 | 5 | 1/1 | 0.9582 | 0.7436 | 0.8265 | stock PDFium 소득 구역 word LCS 0.991 |

결함 8은 순서가 아니라 내용 문제라 점수 대신 잡음 블록 수로 잰다: tempo 3·4·6·7·15·16쪽의 배너(y < 112 pt) 안 OCR 블록 23개, 그중 16개가 첫 native 블록보다 앞.

---

## 2. 작업 규칙

kiro 세션이 에이전트들에게 준 규칙과 프로젝트 계약(`docs/pdf-completion-contract.md`)을 그대로 따른다.

- **한 번에 결함 하나.** 작업 사본에서 고치고, 기준선과 비교하고, 통과하면 실트리에 최소 편집으로 옮긴다. 반영할 때마다 기준선을 다시 고정한다(0단계의 "기준선 재고정" 참고). 순차로 하면 병렬 때 걱정하던 파일 충돌이 없다.
- **C 미러 함수는 의미를 바꾸지 않는다**: `_text_rows`, `_get_lines`, `paragraph_blocks`, `_column_split`, `_type_size`, `_word_groups`, `_split_upright`, `_reads_left_to_right`, `_wide_rows`, `_characters`. 다른 인자로 호출하는 것은 괜찮다. `_native.c`를 건드리지 않으면 재빌드·sanitizer가 필요 없다.
- **문자를 더하거나 빼지 않는다.** 결함 8(OCR 잡음 제거)만 예외다.
- 라이브러리 코드에 문서별 문자열·좌표를 넣지 않는다. 규칙마다 기하·조판 근거, 작업량 상한, 근거가 약할 때 이전 결과로 돌아가는 경로가 있어야 한다.
- CPython 3.10~3.15 동일 동작: 3.10 문법까지만, float 합은 `paper_columnfix.plain_sum`, 새로 지정된 문자의 Unicode DB 판정에 기대지 않는다.
- 고정된 기대값이 깨지면: 독립 정답이면 내 변경이 틀린 것이다. 옛 출력의 스냅샷이면 쪽 이미지를 확인한 뒤 그 기대값만 고치고 전후와 이유를 기록한다. 단언을 약하게 만들지 않는다.
- 실문서 테스트는 `from cache_files import cached`를 써서 캐시가 없으면 건너뛰게 하고 SHA-256을 고정한다.
- 전체 스위트는 통합 단계에서 한 번만 돌린다. 그 전에는 관련 모듈만.
- 광역 `git reset`/`stage`/`commit` 금지. 커밋은 8단계에서 사용자 승인 후.

### 비용 관련

- kiro 세션은 effort `max` + 서브 에이전트 16회로 돌았고, 마지막 턴 하나가 368 크레딧을 썼다(`usage_summary`). 이어서 할 때는 **순차 진행, effort `high` 이하**를 권한다.
- kiro에서 재개한다면 `kiro-cli --resume-id sess_201850f7-5fde-4027-a3aa-dad0c9c5efd5` 후 `/model`로 사용 가능한 모델을 먼저 고른다(기록된 모델 ID `claude-opus-5.5`가 거부됐다).

---

## 3. 체크리스트

권장 순서는 완성에 가까운 것부터다: **6 → 7 → 8 → 4 → 2 → 3 → 5**.
결함 5를 마지막에 두는 이유: 4·2·3이 쪽 종류(regional 등)를 바꾸면 THR로 가는 입력이 달라지고, 5는 그 THR 경로를 다시 설계하는 일이라 앞의 것이 고정된 뒤에 하는 편이 안전하다.

### 0단계. 재개 준비

- [x] `git status --short` 출력 없음. 기존 변경은 `0b775a7`~`e07c701`에 커밋 완료이며, 재개 전 작업 트리는 깨끗하다.
- [x] 기준선 사본의 Git 추적 파일 107개가 `e07c701`의 `sailing_pdf/` blob과 일치한다(텍스트 줄바꿈 정규화 포함).
- [x] 검증된 상태(1307 통과)는 이미 주제별 커밋 완료. 아래 8단계에 실제 커밋 이력을 기록했다.
- [x] 기존 1307건 통과 로그와 통합 단계의 변경 관련 스모크 확인. 아래는 재개 당시 제안 명령이다.
  `C:\Python315\python.exe -m pytest tests/test_native.py tests/test_native_differential.py tests/test_reading_order.py tests/test_human_order.py tests/test_row_order.py -q -p no:cacheprovider`
- [x] 기준선 자료 확인. `.venv/defects/baseline/`, `baseline-dump/`(native 815쪽 + TEMPO OCR-auto 3쪽), `baseline-audit.json`(21쪽), `tools/compare_dumps.py`.

**기준선 재고정 절차** (결함 하나를 실트리에 반영할 때마다):

```
robocopy D:\sailing_pdf\sailing_pdf D:\sailing_pdf\.venv\defects\baseline-N\sailing_pdf /E /XD __pycache__
C:\Python315\python.exe .venv\rowfix\scripts\dump_corpus.py D:\sailing_pdf\.venv\defects\baseline-N D:\sailing_pdf\.venv\defects\baseline-N-dump
C:\Python315\python.exe .venv\rowfix\scripts\audit_scores.py D:\sailing_pdf\.venv\defects\baseline-N D:\sailing_pdf\.venv\defects\baseline-N-audit.json
```

처음 기준선(`baseline/`)은 지우지 않는다. 6단계의 전체 전후 비교에 쓴다.

### 1단계. 결함 6: 큰 줄의 첨자 (가장 가까움)

현황(확인): `.venv/defects/scripts/work`에 v1이 있다.
신규 `_native_script_markers.py`(308줄), `_native_inline_scripts.py`의 `restore`가 `attach()`를 먼저 부른 뒤 기존 로직(`_prose`)을 실행.
감사 점수는 dino-p1·tempo-s9가 1.0000으로 오르고 내려간 쪽이 없다. 818쪽 중 14쪽이 바뀐다.
초안 테스트 `.venv/defects/scripts/tests/test_native_script_markers.py`는 작성만 되고 실행되지 않았다.

원인(기록): `_text_rows`의 행 허용오차(dino p1에서 3.384)보다 첨자 행이 더 떨어져(3.51) 별도 행이 된다. 기존 복구는 `1,2`·`∗` 같은 표식을 거부하고, 호스트 줄에 단어 4개·ASCII 20자 이상을 요구해 저자 줄과 `Hourly NO surface`가 탈락한다.

- [ ] 작업 사본의 두 파일 변경을 읽고 규칙별 근거·작업량 상한·fallback이 있는지 확인
- [ ] 바뀐 14쪽을 전부 렌더해서 눈으로 판정하고 표로 남긴다
  - 개선으로 보임: dino p1, tempo p6·p9·p10(`NO2`), tempo p20(`NOx`), nasa-geos p8(`NO2`), ipcc p61(`GtCO2-eq`), kdi p141(`변화1)`)
  - **확인 필요**: nist-handbook p51(`EXT DIV/SEC TITLE` → `DIV/SEC TITLE EXT`, 스캔 양식이라 오탐 가능), samsung p26(`1) 2) 재활용 전환` → `1) 재활용 전환`, `2)`가 어디로 갔는지)
  - `analyze_pdf`만 바뀜: ipcc p59, kdi p134, tempo p17·p22 → `extract()`와 왜 다른지 확인
- [ ] 14쪽 모두 문자 multiset이 전후 동일한지 확인(추가·삭제 0)
- [ ] 수식 마크업(`_{…}`, `^{…}`)은 그대로이고, 화학식은 평문(`CO2`)이라는 기존 규칙(`docs/test-failures-2026-11-11.md`)과 어긋나지 않는지 확인
- [ ] 오탐이 있으면 규칙을 좁히고 덤프·감사를 다시 실행
- [ ] 초안 테스트를 사본 기준으로 실행하고 고친 뒤 `tests/test_native_script_markers.py`로 옮긴다. 음성 대조(수식 첨자, 본문 크기 각주 번호, 이미 맞는 `∗Univ.` 줄)가 들어 있는지 확인
- [ ] 관련 기존 테스트: `test_real_inline_scripts.py`, `test_real_math_structure.py`, `test_real_math_primes.py`, `test_real_math_encoding.py`, `test_real_native_paragraphs.py`, `test_native_ruby.py`, `test_web_real.py`
- [ ] 속도: `extract()`·`analyze_pdf` 3문서(dino, kdi-outlook, tempo-paired) 전후 중앙값 3회
- [ ] 실트리 반영: 신규 파일 복사 + `_native_inline_scripts.py` 최소 편집
- [ ] 기록: `docs/defect-scripts-2026-11-12.md` (원인, 규칙, 14쪽 판정표, 테스트, 속도)
- [ ] 기준선 재고정

### 2단계. 결함 7: THR 세로 괘선 분할

현황(확인): `.venv/defects/thr/work/sailing_pdf/_human_order.py`에 +30줄.
- `_rule_edges`: 래스터 괘선 힌트가 연속된 잉크 열로 오면(채워진 그림·색 막대) 그 묶음의 양 끝만 분할 후보로 쓴다.
- 분할 조건: 양쪽에 요소 2개 이상, 양쪽이 세로로 겹치는 구간이 있고, 그 구간 안에서 괘선을 가로지르는 상자가 없을 것.

v1 감사(확인): tempo-s7 regions 5/6 → 6/6, word-pair 0.9598 → 1.0000, 내려간 쪽 없음.
v2(세로 겹침 조건 추가, 현재 사본) OCR-auto 덤프(확인): 13쪽이 목록에 오르고 그중 9쪽의 순서가 바뀐다. 문자 변화는 0.
v1에서 순서가 바뀌던 nist-handbook p53은 v2 비교 목록에 없다(기준선과 같음). 에이전트는 v2에서도 그 변경이 유지될 것으로 예상했으므로 원인을 확인해야 한다.

- [ ] **v2로 감사 21쪽 재실행** (지금 있는 `audit-d7-1.json`은 v1 것이다)
- [ ] 순서가 바뀐 9쪽을 렌더해서 판정: boe-stability p48, eci-altona-documentation p5, nasa-eclipse p12, tempo-paired p1·p3·p7·p10·p11·p12
  - eci p5: 새 경고 `reading_order_center_split`이 붙는다. 의도한 경로인지 확인
  - boe p48: 블록 38 → 30, tempo p12: 11 → 8. 합쳐진 블록이 맞는 묶음인지 확인
- [ ] nist-handbook p53: v1 결과는 "행 우선에 더 가깝지만 PAGES 항목 위치가 의심스럽다"는 기록이 있다. v2에서 기준선으로 돌아간 이유를 추적하고 어느 쪽이 맞는지 쪽 이미지로 판정(양식 쪽이므로 결함 5에서 다시 다룰 수 있음)
- [ ] OCR 끔 818쪽 덤프도 비교: THR은 native 양식·표·regional 쪽(irs-1040, uscis-i9, ircc-imm5257e, cern-poster)에도 쓰인다
- [ ] 테스트: `test_human_order.py`, `test_web_real.py`, tempo 관련 `test_real_*` 모듈
- [ ] 회귀 테스트 추가(tempo p7 + 음성 대조: 2단 논문 쪽, 표가 있는 슬라이드)
- [ ] 실트리 반영, `docs/defect-thr-2026-11-12.md`, 기준선 재고정

### 3단계. 결함 8: 배너 OCR 잡음

현황(확인): `.venv/defects/ocr-banner/work/sailing_pdf/_ocr.py`에 +134줄.
`_noise_words`가 네 가지 근거로 OCR 단어를 버리고 `ocr_noise_words_removed` 경고를 붙인다.

| 근거 | 조건 |
|---|---|
| `stripes` | `|`·`ㅣ`가 3개 이상 일정 간격으로 연속 |
| `geometry` | 글자 수에 비해 지나치게 납작하거나 넓은 상자 + 낮은 신뢰도 |
| `native_mask` | 단어 면적의 50% 이상이 native 글리프 마스크 위 (신뢰도 90 미만) |
| `script` | native 한글도, 신뢰도 85 이상인 한글 음절 4개도 없는 쪽의 한글 단어 |

기록: nist-gamma·nist-handbook에서 지워진 단어 montage를 봤을 때 전부 잡음(회전·거울 글자의 오독, 망점)이었다.
tempo p7은 v1 뒤에도 제목 앞에 `^`, `TEMPO avaP ok ol`, `| | if ‘` 등이 남는다.

- [ ] **회귀 수정**: tempo p7에서 `…`가 이제 제목 문단에 합쳐진다(`… TEMPO footprint (GEO at 100º W)`). 낮은 신뢰도의 문장부호 단독 단어를 글리프 모양으로 거르는 규칙이 검토 중이었다. 타자기 표의 반복 부호처럼 진짜인 저신뢰 부호를 지우지 않는지 nist 쪽으로 확인
- [ ] 믿을 만한 이웃 단어 예외 규칙 수정(tempo p10의 `ra` 사례, 기록)
- [ ] 남은 배너 잡음(`^`, `TEMPO avaP ok ol`, `| | if ‘`)을 더 줄일 근거가 있는지 판단. 근거가 약하면 남기고 그렇게 기록한다(불확실한 단어는 유지가 원칙)
- [ ] tempo 3·4·6·7·15·16쪽 배너 잡음 블록 수 전후 표(기준 23개, 제목 앞 16개)
- [ ] PPTX 정답 대조: 지워진 단어 중 슬라이드 텍스트와 일치하는 것이 0인지
- [ ] 한글 스캔 회귀: kdi-outlook, samsung-korean, KRIHS p7(`ocr="force"`), NIST p41(`ocr="force"`)에서 실제 단어 손실 0
- [ ] OCR-auto 102쪽(13개 PDF, `ocr_pages.json`) 전후 비교(`scripts/compare_ocr.py`), 지워진 단어 전수 montage 검토(`scripts/removed_montage.py`)
- [ ] 새 경고 이름이 worker JSON 검증(`_result_validation.py`), CLI, guide 4개 언어의 경고 목록에 필요한 만큼 반영됐는지 확인
- [ ] 테스트: 기존 OCR TSV 재생 테스트 + 신규 `tests/test_ocr_noise.py`(각 근거별 단위 테스트, 실쪽 회귀, 한글 문서 음성 대조)
- [ ] 실제 OCR 실행은 `C:\Python315\python.exe`로 한다. 이 PC의 3.10·3.12 venv는 애플리케이션 제어 정책이 tesserocr DLL을 막아 외부 tesseract로 대체되므로 결과가 다를 수 있다
- [ ] 실트리 반영, `docs/defect-ocr-noise-2026-11-12.md`, 기준선 재고정

### 4단계. 결함 4 → 2 → 3: native 쪽 영역 분할 (설계 작업)

현황(확인): `.venv/defects/segmentation/work`에 `_native_regions.py`(233줄)와 `paper_columnfix.py` 편집 3건(`_two_column_blocks(segment=)`, `_gutter_columns`, `_upright_layout` 연결)이 있다.
**중단 직전 2분 사이에 쓰인 코드이고 한 번도 실행되지 않았다.** ruff `E9,F`만 통과한다. 초안으로 취급한다.

설계 방향(기록): 글리프 수준에서 세로 여백 통로(channel)를 찾아 분할 후보로 삼고 → 그 위치로 줄을 다시 만들고(`_get_lines(..., column_splits=, gutter_gap=)`는 이미 있다) → 줄 상자 위에서 근거가 있을 때만 XY 분할을 받아들인다. 근거가 없으면 이전 결과를 유지한다.

분석에서 나온 수치(`segmentation/progress.md`):

| 쪽 | 관찰 |
|---|---|
| samsung p12 | split 547. 왼쪽 = 사이드바(57–227) + 본문(302–540). 227–302에 쪽 전체를 관통하는 75 pt 통로 |
| samsung p13 | 같은 템플릿. 단 사이 여백이 12.3 pt뿐이라 `_get_lines`가 두 단을 한 줄로 합친다. 글리프 통로 280–302 (y 45–433) |
| kdi p19 | y 193–396 구간에 30 pt 통로. single_column 경로가 쪽 전체를 `paragraph_blocks` 한 번으로 처리 |
| cern-poster | 통로 1173–1213(40 pt), 13–120행(y 620–3275). 줄 분할 기준이 62.7 pt라 합쳐진다. 하위 단 통로 576–600, 589–628 |
| 대조군 | dino p3 단 여백 288–308. **boe p5 목차는 번호 | 제목 | 쪽번호 사이에도 통로가 있다** → 행 단위로 짝을 이루는 라벨·값 구조는 분할을 거부해야 한다 |

- [ ] 초안 코드를 읽고 살릴지 다시 쓸지 정한다. 먼저 사본에서 import와 samsung p12 한 쪽이 도는지부터 확인
- [ ] **결함 4** (2단 쪽의 한쪽 안에서 사이드바 분리)
  - [ ] 통로 검출: 열린 행 수와 양쪽에 글이 있는 행 수를 따로 센다(사이드바는 줄이 적어 한 가지 지표로는 탈락한다)
  - [ ] samsung p12·p13·p19 개선, 나머지 samsung 2단 쪽(83쪽 중 47쪽) 회귀 없음
  - [ ] boe p5 목차와 표가 분할되지 않는지 확인
- [ ] **결함 2** (single_column 쪽의 나란한 차트·표)
  - [ ] kdi p19, ipcc p33 개선. samsung p56–64(Facts & Figures, 쪽마다 나란한 표 2개)도 같은 패턴이다
  - [ ] 본문만 있는 single_column 쪽(코퍼스 815쪽 중 588쪽)의 순서가 그대로인지 확인
- [ ] **결함 3** (포스터)
  - [ ] cern-poster 줄 병합 해소. 전역 `line_gap_factor`(4.7)는 낮추지 않는다
  - [ ] 줄을 다시 만드는 호출이 기존 줄 캐시(`memo["lines"]`, `largest_kept_gap`)를 오염시키지 않는지 확인
  - [ ] 포스터가 코퍼스에 1건뿐이라 과적합 위험이 있다. 큰 글자 슬라이드(tempo)로 일반화를 본다
- [ ] 결함마다: 감사 21쪽 악화 0, 818쪽 diff 전 쪽 분류, 바뀐 비대상 쪽 표본 렌더 확인, 문자 변화 0
- [ ] 테스트: `test_reading_order.py`, `test_human_order.py`, `test_row_order.py`, `test_tables.py`, `test_extraction.py`, `test_native.py`, `test_native_text_clusters.py`, `test_real_native_paragraphs.py`, `test_real_nested_lists.py`, `test_web_real.py`, `test_cjk_vertical.py`, `test_native_ruby.py`
- [ ] 신규 `tests/test_native_segmentation.py`(실쪽 회귀 + 음성 대조: 2단 논문, 슬라이드, 본문 쪽)
- [ ] 속도: kdi-outlook, ipcc-synthesis, samsung-korean 전후. 통로 검출에 작업량 상한(`MAX_CHANNEL_WORK`)이 걸려 있는지 확인
- [ ] 결함 하나씩 실트리 반영 → 기준선 재고정. `docs/defect-segmentation-2026-11-12.md`
- [ ] 약 3시간 분량으로 검증할 수 없는 설계는 억지로 넣지 않는다. 기제·실패한 시도·측정을 기록하고 미해결로 남긴다

### 5단계. 결함 5: 양식 (미착수)

감사 문서의 진단: 양식 규칙이 ColumnFix 문단을 THR에 넘기는데, 2단 문단이 이미 여러 행의 왼쪽 절반과 여백 상자를 합쳐 놓았다. THR은 블록 순서만 바꿀 수 있고, 이 블록들은 어떤 순서로 놓아도 맞지 않는다.

- [ ] irs-1040 p1에서 진단 재현(블록 42–49가 한 THR leaf, 블록 44 높이 93.6 pt)
- [ ] 설계: THR 양식 쪽에서는 문단 대신 줄(또는 괘선으로 나뉜 셀)을 요소로 넘기고, 정렬 뒤 같은 leaf의 연속 줄을 다시 문단으로 묶는다
- [ ] 손댈 곳: `_human_order.py`, `extraction.py`의 `extract_page` human 전략 부분, 필요하면 `_ocr_tables.ordered_words`
- [ ] 대상·일반화: irs-1040 p1·p2, uscis-i9(4쪽), ircc-imm5257e. 여백 주석 `Attach Form(s) W-2 here. …`이 한 덩어리로 나오는지
- [ ] 양식이 아닌 THR 쪽(tempo 슬라이드, cern-poster, 표 쪽)의 블록 구성이 바뀌지 않는지 확인
- [ ] 감사·diff·테스트·속도·반영·기록은 앞 단계와 같다

### 6단계. 통합 검증

- [ ] 처음 기준선(`.venv/defects/baseline-dump`) 대비 최종 트리 818쪽 + OCR-auto 전체 diff. 문서별·분류별 쪽 수 표
- [ ] 감사 21쪽: 모든 쪽·모든 점수에서 악화 0. 1.4절 표의 전후 값 채우기
- [ ] 전체 테스트 1회: `C:\Python315\python.exe -m pytest tests -q -p no:cacheprovider -rfE` (약 5분, 기준 1307 통과 + 신규)
- [ ] `C:\Python315\python.exe tools\check_python_versions.py` (3.10~3.15 × C 코어·순수 Python·pypdfium2)
- [ ] `tests/test_engine_parity.py`, `tests/test_perf_equivalence.py`
- [ ] `benchmarks/reading_order.py`, `benchmarks/tables.py`(합성 점수 1.0 유지), 바뀐 문서에 `benchmarks/conservation.py`
- [ ] `_native.c`를 건드렸다면: `python setup.py build_ext --inplace` → `test_native.py`·`test_native_differential.py` → `python tools/native_sanitizer.py`
- [ ] `python -m ruff check --select E9,F <바뀐 .py>`, `git -c core.safecrlf=false diff --check`

### Stage 7. Installed-package verification (completed for the selected matrix)

Results: [Windows and Linux installation](install-validation-2026-11-12.md),
[Linux bundled-engine wheels](linux-bundled-wheel-validation-2026-11-12.md),
and [machine-readable Linux evidence](linux-bundled-wheel-validation-2026-11-12.json).

- [x] Build the current `0.5.0` sdist and Windows `cp310-abi3` wheel.
- [x] Install the Windows wheel into clean environments outside the repository;
  check the bundled engine, C core, native extraction/tables, actual OCR and CLI
  on CPython 3.10–3.15. Record DLL-policy rejection and external OCR fallback.
- [x] Install the Linux fallback wheel offline on x64 Python 3.11/3.12; verify
  native extraction, actual OCR and isolated CLI without a system Tesseract.
- [x] Build current Linux x86_64/aarch64 `cp310-abi3` bundled-engine wheels in
  official manylinux 2.28 images. Reuse the actual released engines only after
  verifying their GitHub digests and matching current release engine keys.
- [x] Verify x64 Python 3.10–3.15 and ARM64 Python 3.12 under QEMU using new venvs,
  offline wheel installation, actual loaded engine/C-core paths, native tables,
  text-only parsing, render pixels, isolated extraction and isolated JSON CLI.
- [x] Run actual English and Korean native OCR on each architecture in minimal
  runtime images with no compiler, system Tesseract or pypdfium2. Four OCR frames
  total passed; native payloads and extracted OCR text matched across architectures.
- [x] Verify wheel RECORD hashes, ELF architecture, stable ABI, source/binary
  correspondence, models and licenses. Compare three PDFs through eight APIs
  against stock PDFium: 24 paired comparisons passed exactly.
- [x] Record artifact hashes and validation limits. Physical ARM hardware,
  additional ARM Python versions, macOS and free-threaded runtime validation
  remain outside this selected matrix. No remote release was published.

### 8단계. 기록과 커밋

- [x] `CHANGELOG.md` Unreleased에 결함별 항목과 전후 수치 추가.
- [x] 원 감사 6절·8절에서 [재감사 문서](reading-order-reaudit-2026-11-12.md)로 연결.
- [x] `세션 요약.md` 맨 위에 2026-11-12 실행 결과 추가.
- [x] `docs/pdf-completion-tracker.json`의 ORD-01·ORD-02, PKG-02에 근거와 남은 범위 추가.
- [x] 가이드 4개 언어에 `ocr_noise_words_removed` 설명 추가.
- [x] 기존 작업의 주제별 분할 커밋 완료. `0b775a7` 테스트 캐시, `bd11e0b` worker 자원, `c11a99a` CLI, `3b10c3d` C 코어, `f43071a` 엔진 동등성, `840ba72` 행 순서, `ab41754` Python 호환, `6e117cd` 속도, `d286e98` 화학식·기대값, `2f95d95` 문서, `e07c701` 계획서.
- [x] 신규 결함 수정 주제별 로컬 커밋 완료. `127cbc4`, `371cdab`, `72c75ba`, `011c938`, `59a3ff9`.
- [x] `0.5.0` 검증용 sdist 및 wheel 빌드. 릴리스 번호 결정과 `release.yml` 실행은 배포 시 결정한다.
- [x] Linux x86_64/aarch64 bundled `0.5.0` wheels built and verified locally;
  hashes, source/ABI correspondence and the selected offline runtime results
  recorded in the Linux follow-up report. PKG-02 is complete for that matrix.

---

## 4. 이번 요청 범위 밖의 남은 일 (참고)

마지막 요청에 들어 있지 않다. 위 단계가 끝난 뒤 사용자가 고른다.

- **텍스트 전용 속도**: 공개 12건에서 `analyze_pdf`가 PyMuPDF보다 느리다(7.15초 대 2.02초, 속도 개선 전 측정이고 이후 재측정 안 함). 성능 감사 5절의 후보 5(재로드 판정 순서, ipcc −12%), 8(반복 스캔 메모이즈), 13(메모리 −45% RSS)이 미구현
- **OCR 보조 프로세스**: 실행마다 약 0.19초(후보 4, 상주 helper). OCR 문서에서 −10~−27% 예상, 위험 중간
- tesserocr wheel이 없는 환경용 의존성 marker(제안만 있고 미적용)
- free-threaded 정책(`Py_mod_gil`) 미정
- 릴리스 wheel: `release.yml` 수동 실행 필요, 바이너리 기록 없음
- 143개 추적표: 완료 23, 진행 중 15, 미착수 105

---

## 5. 도구 모음

```
# 패키지 사본으로 코퍼스 덤프 (8 프로세스, 15~60초)
C:\Python315\python.exe .venv\rowfix\scripts\dump_corpus.py <사본 루트 절대경로> <출력 폴더> [문서.pdf ...]

# 두 덤프 비교 (쪽별 분류: same / order / grouping / text)
C:\Python315\python.exe .venv\defects\tools\compare_dumps.py <이전> <이후> [out.json] [--show N]

# 감사 21쪽 점수와 비교
C:\Python315\python.exe .venv\rowfix\scripts\audit_scores.py <사본 루트 절대경로> <out.json>
C:\Python315\python.exe .venv\rowfix\scripts\compare_audit.py <이전.json> <이후.json>

# 사본 기준으로 테스트 (cwd = 사본 루트, 테스트 경로는 절대경로)
cd <사본 루트>; C:\Python315\python.exe -m pytest D:\sailing_pdf\tests\<모듈>.py -q -p no:cacheprovider
#   먼저 sailing_pdf.__file__이 사본을 가리키는지 확인한다

# OCR-auto 쪽 비교 (THR 작업 폴더의 도구)
cd .venv\defects\thr; C:\Python315\python.exe tools\diff_pages.py baseline-ocr-a <새 덤프 폴더>
```

- 실문서: `.venv/web-real-corpus/`(SHA-256은 `docs/web-real-corpus.json`), `.venv/real-docs/`
- 감사 도구: `.venv/reading-audit/`(`evaluate.py`, `specs.py`, `dump_page.py`, `overlay.py`, `row_gaps.py`)
- 주의: `.venv`는 가상환경이 아니라 버전 관리하지 않는 캐시·작업 폴더다. 지우면 기준선과 작업 사본이 사라진다.
- PowerShell에서 한글 출력이 깨지면 `[Console]::OutputEncoding = [System.Text.Encoding]::UTF8`, Python은 `PYTHONIOENCODING=utf-8`.
