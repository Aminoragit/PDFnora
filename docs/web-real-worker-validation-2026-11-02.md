# 실제 추출 결과의 worker JSON 검증 보완

관련 작업: ISO-02. 정상 결과의 출처·구역·셀 메타데이터 보존은 API-02/06의 선택 근거로도 재사용한다.

## 재현과 수정

격리 결과 디코더가 실제 페이지의 `width=NaN`을 정상 PageResult로 복원하던 결함을 재현했다. 픽셀 상자의 bool·잘못된 셀 span/문자·문자열 warnings도 유형 검증이 부족했다.

`_result_validation.py`에서 dataclass 생성 전에 worker JSON의 허용 필드와 자료형을 선형 검사한다. 페이지 크기·원본 박스·confidence는 유한 수, 픽셀/인덱스/span은 bool이 아닌 정수로 검증한다. 페이지 번호/회전·박스 범위·직사각형 셀 배열·셀 경계·문자열 경고·허용 source/자산 이름도 확인한다. 페이지 수와 출력 문자 한도 오류 코드는 유지한다.

기존 부모 파이프의 바이트 제한과 결과 직렬화의 JSON 한도는 그대로 사용한다. 이 변경은 OS 샌드박스나 일반적인 최대 메모리 보장이 아니다.

추가 경계 조사에서 손상 UTF-8이 `UnicodeDecodeError`로 누출되는 문제도 재현했다.
JSON 파서는 중복 키와 NaN/Infinity 상수를 거부하고, 문자열에 고립 surrogate가
있으면 결과 복원 전에 거부한다. 정상 실제 표의 공개 API 왕복은 그대로 유지한다.

## 실제 원본과 선택 실행

- TEMPO PDF 해시 `628567964c4cec8c36fc1fe2a9d10de6321b9a7dbaffd9563bdea7a03caccee7`의 23쪽을 OCR 없이 한 번 추출했다. 순차 worker 메시지 형식에 맞춰 page number만 23→1로 바꾸고, 나머지 실제 결과를 [참조 JSON](web-real-worker-result-reference.json)에 고정했다.
- 정상 JSON 왕복, NaN, bool 픽셀, 0 span, 문자열 warnings, 비문자 셀, 공개 API의 무한 크기 거부/출력 미게시, 알 수 없는 블록, 페이지 수 한도, 출력 문자 한도의 서로 다른 경우를 확인했다.
- 실제 IRCC 원본 1쪽을 격리 추출해 기존 `unsupported_xfa`·정적 안내 본문 해시를 보존했다. 동적 본문을 복원한 검사가 아니다.

pytest는 **총 18회: 통과 16회·수정 전 결함 재현 실패 2회**, 서로 다른 최종 경우 15개다. NaN 허용과 UTF-8 오류 누출의 두 결함을 수정했다. 단순 테스트 추가로 앞서 통과한 범위를 반복하지 않았고, JSON 파서 변경에 직접 영향받는 공개 무한 크기 거부 1개만 재검증했다. 실제 PDF 추출은 TEMPO 참조 1회·IRCC 격리 1회이고, 나머지는 실제 결과 JSON의 변형이다. 새 OCR·더미 PDF·다운로드·전체 스위트는 없다.

최종 변경 소스·테스트에 Ruff E9,F가 통과했고 변경 공백도 확인했다. 코드/입력/참조 해시·JUnit 집계는 [검증 JSON](web-real-validation-worker-result.json)에 기록한다.

## 남은 범위

후속 [공유 기한·게시 검사](web-real-isolated-publication-2026-11-02.md)에서 요청 DPI와
결과 DPI·포인트/픽셀 크기의 불일치 거부를 추가했다. 정상 JSON과 실제 72 DPI 공개
격리 출력도 확인했다. 이 보고서의 위 18회는 이전 단계 이력이고 후속 6회는 별도로
기록한다. 최신 검증 JSON은 두 단계의 범위와 코드 해시를 구분한다.

OS별 트리 정리·전체 메모리·출력 게시 실패 원자성·전체 API 조합은 ISO/RES/API의 별도 작업으로 남는다. 이 선택 검사를 임의 문서의 문자 정확도나 모든 손상 worker 메시지에 대한 전수 증거로 확대하지 않는다.
