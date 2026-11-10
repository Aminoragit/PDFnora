# 캐시 설정·입력·동시 조회 경계

대상: CACHE-02·CACHE-04. 2026-11-02, Windows x64·CPython 3.15.

## 변경

`Document.settings`와 `Page.number`를 읽기 전용 속성으로 바꿨다. 기존에는 설정·페이지 번호를 교체해도 이미 채워진 Page 분석 결과를 반환할 수 있었다. 설정 변경은 새 Document, 다른 쪽은 새 Page로 선택한다. Settings의 불변성·기존 추출 옵션은 유지한다.

경로 입력은 문서를 연 동안 원본을 바꾸지 않는 계약이다. bytes-like·스트림은 열 때 복사한다. 자동 파일 변경 감시·문서 편집·별도 Page 사이 공유 캐시는 제공하지 않는다. 이 범위는 [판정 계약 7절](pdf-completion-contract.md)에 기록했다.

## 선택과 결과

실행 전에 테스트 수집으로 3개와 추가 2개의 서로 다른 경우를 확인했다. 입력은 고정된 실제 `tempo-paired.pdf` 23쪽, `ocr=off`, 96 DPI, 기존 Windows 엔진 경로다. 새 OCR·다운로드·생성 PDF는 없다. 선택 구간은 1초 미만이며 장시간 반복·전체 조합 검사는 실행하지 않았다.

| 경우 | 판정 |
|---|---|
| 분석 후 설정·페이지 번호 교체 | 변경 전 허용되어 실패, 수정 후 AttributeError로 거부. Settings 내부 변경도 거부. 기존 결과·표 보존 |
| 호출자 bytearray를 open 이후 변경 | 전체 버퍼를 0으로 바꿔도 Document의 원본 스냅샷 보존. 전체 페이지 결과가 기존 실제 참조와 일치 |
| 캐시 이후 잘못된 형식·닫힌 문서 조회 | 잘못된 형식 거부. text/dict/words/blocks/tables/pixmap/기하 조회가 문서 종료를 우회하지 않음 |
| 두 스레드의 같은 Page 조회 | 결과/words를 동시에 요청해 분석 1회 공유. 반환 words 수정이 다른 조회를 바꾸지 않음. Page·결과를 유지해도 close 후 매핑 입력 해제 |
| 분석 후 인위적 예외·재시도 | 불완전 결과를 results 캐시에 넣지 않음. 준비 데이터가 남은 재시도도 전체 실제 참조와 일치 |

참조는 `web-real-worker-result-reference.json`의 실제 표 페이지 전체 결과다. 번호만 단일 페이지 참조의 1로 정규화한다. JSON list/tuple 표현 차이는 JSON 왕복으로 맞춘다. 독립 문자/표 정답은 기존 TEMPO PDF/PPTX 기록을 재사용하며, 이번 검사는 새 OCR 정확도 평가가 아니다.

## 실행 수와 제한

- pytest 실행 8회: 통과 5회, 수정 전 제품 실패 1회, 검사 코드 오류 2회. 최종 서로 다른 5개 경우 통과.
- 검사 코드 오류: dict의 tuple과 JSON의 list를 직접 비교, `_load`의 닫힘 검사 앞을 대역으로 가려 잘못 실패. JSON 정규화와 실제 네이티브 로더 경계 계측으로 수정하고 해당 2개만 재실행했다.
- 실제 페이지 분석 9회, OCR 0회. 실패 후 재시도 2회를 포함한다. 같은 조건의 통과 검사는 반복하지 않았다.
- 기존 DPI·혼합 OCR 재사용과 입력 종료 검사는 소스 영향 범위를 검토해 재사용한다. source hash 변화만으로 전체 OCR·Linux 설치·패키지 검사를 반복하지 않았다.
- 동시 처리량·RSS 감소·free-threaded·OS 전체 조합은 주장하지 않는다. PDFium 공개 호출은 전역 RLock으로 직렬화한다. 다른 요청의 강제 취소나 API 전체 강제 기한은 별도 미완료다.

근거: `web-real-cache-identity-before.xml`, `web-real-cache-identity-after.xml`, `web-real-cache-identity-controls.xml`, `web-real-cache-lifetime.xml`, [해시·범위 JSON](web-real-validation-cache-identity.json).
