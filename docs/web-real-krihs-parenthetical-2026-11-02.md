# 과거 괄호 영문 실패의 현재 상태 — OCR-04

**완료:** 국토연구원 원본 7쪽의 첫 `(Random Sampling)` 구절이 현재 소스·내장 실제 OCR에서
정확히 복원된다. 이 판정은 해당 실패의 해결이며 전체 한글 페이지 정확도 완료가 아니다.

## 기존 근거와 선택

`adversarial-real-regression.json`과 `adversarial-review.md`의 과거 첫 구절 실패 뒤,
`quality-real-2026-10-29.json`·`quality-units-real-2026-10-29.json`은
`first_parenthesized_english_restored=true`로 해결을 기록했다. 과거 실패를 현재 결함으로
복사하지 않았다. 그 뒤 OCR 기한·프레임 수명·선택/진단 코드가 변경돼 현재 적용 범위를
확인하기 위해 해당 원본 **7쪽만 한 번** 추가로 인식했다. 나머지9개 과거 사례와
전체 스위트는 반복하지 않았다.

실행 전 `benchmarks/ocr_residual_probe.py`가 force/kor+eng/refine=True·1쪽·CPU1개·
OCR10초·최대8배치/32프레임·예상5초를 명시했다. 이 상한은 목표 수량이 아니다.
실제는 **3배치·15프레임(1+6+8), 4.952초**였다.

## 현재 실제 결과

| 항목 | 판정 |
|---|---|
| 최초 모델의 첫 구절 | `등 록 된 중개업소) 내 무작위 추 출0《600001 Sampling)` |
| 현재 보정 뒤 | `등록된 중개업소) 내 무작위 추출(Random Sampling)` |
| 독립 원문 | pypdf로 읽은 원본 PDF 텍스트의 위 한 줄과 정확히 일치. 파서 버전은 JSON에 기록 |
| 주변 내용·좌표 | `중개업소)`·`내`·`무작위`·`Sampling)`의 문자와4좌표 수치 동일 |
| 교체 단어 좌표 | `0《600001`의 원래 좌표를 `(Random`에 유지 |
| 두 번째 같은 구절 | 기존 정상 `(Random Sampling)`도 유지, 최종2회 등장 |
| 경고 | `ocr_applied`, `ocr_script_refined`, `ocr_parenthetical_refined`, `ocr_region_refined`, `ocr_tables_reconstructed` |

첫 TSV의 오류와 보정 프레임의 `(Random` TSV를 같은 실제 실행에서 기록했다. 수기 정답이나
위 원문을 제품 교체 규칙에 넣지 않았다. 한글의 분리된 글자/단어 결합은 기존 보정 동작이며,
이번 확인을 위해 새 제품 알고리즘은 추가하지 않았다. 다른 문장의 띄어쓰기·잡음 오독은
남아 전체 페이지 CER/WER 통과로 세지 않는다.

## 출처와 실행 환경

- 입력: `krihs-202505.pdf`, SHA `a38cec21fe94208e6653ae6d97b08582e51461432015a73fa3551107b7021eef`.
- 독립 참조: 기존 발행처 원본·수기 검사와 현재 `pypdf`의 원본 텍스트를 대조. 파서 버전·
  정확한 참조·보존 좌표·입력 해시는 [실제 결과 JSON](web-real-krihs-parenthetical-current.json)에 있다.
- Linux x64·Python3.12.15·현재 소스·pypdfium2 5.14.0·C 코어 없음. 기존 `/work/site`의
  tesserocr2.12.0/Tesseract5.5.3 의존성을 사용한 실행이며 wheel 재빌드가 아니다.
- Docker source/root 읽기 전용·네트워크none·512MiB·CPU1개·PID64. 명령이 현재 소스의
  내장 `_tesseract.py`임을 매 배치 확인했다. 외부 실행 파일로 대체하지 않았다.
- 모델 SHA와 각 배치의 실제 TSV·프레임 크기·픽셀 SHA·현재 소스 SHA를 저장했다.
- 실제 새 페이지 추출1회·OCR3배치/15프레임·다운로드0·생성 PDF0. 독립 텍스트 조회는
  인식·성능 측정과 구분한다. 신규 pytest/재생 검사는 추가하지 않았다.

전체 제품은 미완료다. NIST OCR-03·일반 OCR 정확도/언어/구조·자원·플랫폼 범위는 남는다.
