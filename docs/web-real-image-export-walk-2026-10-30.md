# 이미지 내보내기 탐색량 제한과 래퍼 생성 축소

이미지 내보내기의 `page_objects()`는 PDFium 헬퍼를 통해 필터 밖의 텍스트·벡터에도
Python 래퍼를 만들고, 중첩 Form을 포함한 총 개체 수에는 한도를 두지 않았다.
이미지 수 제한은 이 탐색 이후에 적용됐으며, 깊이 한도 밖의 이미지는 경고 없이 빠졌다.

이 경로를 원시 핸들 탐색으로 바꿨다. 쪽당 **100,000개 개체·15단계**를 공유하고,
자식 개수를 가져온 즉시 예산을 예약해 초과 자식을 조회하거나 래퍼를 만들지 않는다.
필터 밖의 텍스트·벡터도 예산에는 포함하지만 래퍼는 만들지 않는다. Form의 변환과
부모 컨테이너는 유지한다. 한도 도달은 `image_object_limit_exceeded`, 잘못된 개수·핸들·
변환은 `image_extraction_failed`로 기록한다. 이미 얻은 본문·이미지를 유지하며 해당
쪽의 남은 이미지 탐색을 중단한다. 깊이 한도로 이미지가 누락됐는지도 드러난다.

## 실제 원본의 선택 결과

기존 웹 검색 코퍼스의 수정하지 않은 세 원본을 해시로 확인했다.

- [Harvard/CfA TEMPO PDF](https://www.cfa.harvard.edu/atmosphere/publications/KChance-AQAST-17jun2014.pdf): PPTX와 짝이 있는 원본의 1·19쪽. JPEG와 비 JPEG 이미지의 위치·부모 변환·해상도·필터·깊이가 이전 기록과 같았다. JPEG 원본 바이트 보존과 PNG 파일 출력을 확인했다.
- [NASA GEOS PDF](https://tempo.si.edu/presentations/August2024/Oral/D1_1610_Knowland_GEOS-CF_eDAA.pdf): 8쪽의 이미지 5개 메타데이터가 이전 기록과 같았다. 중첩 이미지 후보로 확인했으나 모두 최상위 이미지였다. 파일 이름의 `nested-before`는 후보 탐색 이력이며 실제 중첩 이미지 검증으로 세지 않는다.
- [IRS Form 1040](https://www.irs.gov/pub/irs-pdf/f1040.pdf): 1쪽의 실제 Form 핸들에 개수·순환·행렬·핸들 오류를 주입했다. 과도한 루트 개수, 잘못된 음수 개수, 여러 하위 탐색의 공유 예산, 순환 깊이, NaN 행렬, null 핸들을 소량으로 확인했다.

IRS 1쪽의 별도 메타데이터 비용 관측에서는 기존 헬퍼의 Python 개체 래퍼 생성
**1,649회가 1회로 감소**했다. 이미지가 없는 서식에서 불필요한 래퍼를 피한 결과다.
CPU affinity 1개, 작업 트리 512 MiB, 20초 제한으로 한 번 관측했다. 이는 래퍼 생성
횟수의 근거이며 전체 추출 속도나 최대 메모리의 배수 개선 주장은 아니다.

## 검증 이력과 한계

처음 대표 3건 중 이미지 내보내기 1건은 통과했고, 오류 주입 2건은 테스트 준비 코드가
IRS의 최상위 Form을 두 개로 잘못 가정해 실패했다. 실제 원본에는 하나여서 그 가정만
수정하고 두 사례만 다시 확인했다. 모두 통과한 뒤 서로 다른 남은 7건을 확인했다.
정적 검사에서 발견한 예외 클래스 이름 3곳도 해당 오류 경로 실행 전에 바로 수정했다.

최종적으로 내장 엔진의 서로 다른 **10개 사례 모두 통과**했고, 대체 `pypdfium2` 엔진의
TEMPO 19쪽 내보내기 **1건도 통과**했다. 역사상 실행은 13건으로, 통과 11건·해소된
준비 코드 실패 2건·미해결 실패 및 건너뜀 0건이다. 원본 관측은 수정 전 메타데이터
3쪽, 비용 관측 1쪽이며 전체 코퍼스·전체 테스트·OCR은 실행하지 않았다.

관련 Ruff E9/F와 diff 검사가 통과했다. 마지막 `paper_columnfix.py` 변경은 탐색
제한을 설명하는 docstring뿐이므로 통과한 검사를 반복하지 않았다. 비용 JSON에는
이 docstring 직전의 실행 해시를, 검증 목록에는 마지막 파일 해시를 구분해 기록했다.

실제 이미지가 여러 Form 안에 중첩된 원본의 픽셀·좌표 대조는 아직 확보하지 않았다.
오류 주입과 일반 원본 보존을 모든 PDF 구조나 읽기 순서·OCR 정확도의 증명으로
확대하지 않는다. 전체 목표는 미완료다.

근거: [초기 검사](web-real-image-walk-initial-tests.xml),
[준비 코드 재검증](web-real-image-walk-fixture-recheck.xml),
[다른 위험 보강](web-real-image-walk-reinforcement-tests.xml),
[대체 엔진](web-real-image-walk-alternate-test.xml),
[래퍼 생성 비용](web-real-image-walk-cost.json),
[선택 및 집계](web-real-validation-image-export-walk.json).
