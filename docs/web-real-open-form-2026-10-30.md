# 실제 원본의 열린 표 경계와 행 설명 복원

[병합 셀 출력 개선](web-real-merged-2026-10-30.md) 뒤 실제 IRS 서식의 읽기 순서를
추가로 점검했습니다. [공식 원본 목록](web-real-forms-corpus.json)의 PDF는 수정하지
않았습니다. 새 입력값·체크 상태를 채우거나 더미 PDF를 만들지 않았습니다.

## 원본에서 확인한 문제

IRS Form 1040 첫 쪽의 부양가족 표에는 네 열이 있습니다. 오른쪽 세로 테두리는
중간 구간에만 있고, 왼쪽 행 설명의 바깥쪽은 완전히 열린 상태입니다. 기존 탐지기는
표 끝과 닿은 짧은 테두리만 연장했기 때문에 네 번째 열 제목과 일곱 행 설명이 표 밖
문단으로 남았습니다. 문자가 존재해도 서로 떨어진 구역에서 읽히는 문제였습니다.

![독립 Poppler 렌더러로 확인한 수정하지 않은 IRS 원본](assets/web-real-open-dependents-original.png)

## 경계 복원 조건

반복 가로선에 실제로 닿은 세로 테두리를 사용합니다. 세로선이 중간에만 있으면
대표 행 간격 두 배 이상의 길이와 가로선 세 개 이상의 접촉을 추가로 요구합니다.
큰 틈, 지나치게 긴 연장과 내부 구분선의 바깥 경계 취급은 제한합니다.

테두리가 완전히 없는 쪽은 별도 경로로 검사합니다. 양 끝점이 정렬된 긴 가로선
다섯 개 이상, 일정 범위의 행 간격, 해당 구간 전체를 지나는 분리된 내부 세로선
두 개 이상이 있어야 합니다. 단순한 밑줄 문단이나 고립된 차트 축은 이 근거가 없습니다.
새로 그려진 원본 선이라고 주장하지 않으며, 확인한 격자의 논리적 바깥 경계를 추정합니다.

새 경계 추정에는 네이티브 글자 근거도 요구합니다. 바깥 칸에서 짧고 정렬된 행 설명이
다섯 행 이상이면서 전체 행의 60% 이상에 있어야 합니다. 문자·숫자 비율, 60자·4단어
이하의 길이, 줄 높이와 시작 위치를 확인합니다. 원래 단어가 후보 경계를 가로지르면
잘라서 짧은 라벨을 만들어 낼 수 있으므로 그 칸은 근거로 쓰지 않습니다. 글자 자료가
없거나 글자 요소 2만 개를 넘으면 새 추정을 생략합니다. OCR 격자의 탐지는 기존 동작을 유지합니다.

두 경로는 기존 표 탐지 단계의 **400만 작업 한도**를 공유합니다. 열린 경계 후보에는
긴 가로선 최대 2,000개, 행 간격·구간 길이·바깥 칸 너비의 제한도 적용합니다. 반복
행 포함 여부는 집합으로 검사해 불필요한 이중 탐색을 피합니다. 사전의 기대 문구·
문서명·쪽 번호·예상 필드 값은 런타임 추정 조건에 사용하지 않으며 OCR을 추가하지 않습니다.

## 실제 출력과 독립 참조

네 열의 제목과 일곱 행 설명이 같은 표 안에 모이고, 각 열의 거주·학생/장애·세액공제
문구도 함께 읽힙니다. 빈 필드 값과 체크 상태는 여전히 추정하지 않습니다.

![실제 원본에서 추출한 네 열과 행 설명의 브라우저 표시](assets/web-real-open-dependents-output.png)

같은 코드에서 바깥 경계 추정을 끄고 켠 [설정 대조](web-real-open-form-ablation.json)를
실행했습니다. 껐을 때 표 안의 제목은 3/4개, 행 설명은 0/7개이며, 켰을 때는 **4/4개·
7/7개**입니다. 독립 전사한 열 제목 → 행 설명 앵커 11개도 존재하고 순서대로 나옵니다.
두 설정의 해당 쪽 단어 문자 수는 공백을 제외하고 4,244개이며 정확한 문자 다중집합
해시도 같습니다. 문자를 새로 채워 넣은 결과가 아닙니다. 이 설정 대조는 이전 버전
전체를 다시 실행한 비교와 구분합니다.

행 수 부족·내부 선 부족/단절·양 끝점 불일치·작업 한도 초과는 원본에서 얻은 선
메타데이터에 결함을 주입해 거부 경로를 확인했습니다. PDF 원본은 바꾸지 않았으며
이 주입 데이터를 독립 정확도 점수로 계산하지 않습니다.

## 증거와 한계

최종 전체 회귀 검사는 **599개 통과**이며, 원본 PDF 기반 검사는 **183개**입니다.
이 단계에서 19개를 추가했습니다. 관련 47개는 순수 Python과 대체 pypdfium2 엔진에서도
각각 모두 통과했습니다. 관련 실행에서 선택하지 않은 154개는 전체 회귀에 포함했습니다.

**712쪽 전량**에서 본문·실제 표 셀과 단어 API의 문자 순서·다중집합이 같고 잘못된
단어 좌표가 없었습니다. 이전 단계와 정규화된 본문·셀 순서가 달라진 쪽은 IRS 첫 쪽
하나입니다. 나머지 711쪽은 해시가 같으며, IRS는 이전 경계 알고리즘을 현재 코드에서
실행해 이전 해시가 재현되는지 확인한 뒤 변경 전후의 정확한 문자 다중집합을 대조했습니다.
따라서 712쪽 모두 문자 다중집합은 보존됐습니다. 공백을 제외한 문자 검사이며 원본
전체에 대한 독립 전사 정확도나 읽기 순서 완전성을 뜻하지 않습니다.

독립 참조는 **20/20건**, 대응 원본 PPTX는 **5/5개 표·230/230셀**이 일치합니다.
PPTX 도형 문단은 132/147개로 유지됐으며, 가시 문단만의 정답 자료가 아니므로 이를
누락률로 계산하지 않습니다.

다른 기능 검사를 종료한 뒤 논리 CPU 하나·OCR 스레드 하나·문서당 512MiB/180초
제한으로 11종·712쪽을 두 번 순차 실행했습니다. **1,424쪽 모두 완료**했고 텍스트
해시와 OCR 모드 순서는 반복에서 같았습니다. 잘못된/페이지 밖 블록 상자는 없습니다.
전체 처리 시간 합계는 **137.801/124.050초**, 관측 최대 트리 RSS는 **216.43MiB**였습니다.
IRS 2쪽은 0.126/0.132초·최대 50.18MiB이며 이번 변경으로 OCR을 추가하지 않았습니다.
10ms RSS 샘플은 짧은 피크를 놓칠 수 있고 비독점 호스트의 시간 차이를 인과적인
속도 개선율로 해석하지 않습니다.

선만 보던 중간 후보에서는 IPCC 차트 5쪽과 삼성전자 2쪽의 순서도 달라졌습니다.
원본을 그려 대조해 IPCC의 차트 격자가 새 표로 넓어지는 것을 발견했습니다. 네이티브
행 설명과 단어 경계 조건을 보완한 뒤 이 일곱 쪽의 정규화된 문자 순서는 이전 단계와
정확히 같아졌고 IRS의 복원은 유지됐습니다. 이 일곱 쪽을 원본 기반 회귀 검사에 포함했습니다.
차트의 기존 표 오분류와 문자 분절은 계속 남아 있어 별도 개선 대상입니다.

중간 후보의 [단어 API](web-real-words-open-form-geometry-initial.json),
[반복 측정](web-real-benchmark-open-form-geometry-initial.json),
[다른 쪽 대조](web-real-open-other-page-review-geometry-initial.json)는 당시 코드 해시와
함께 따로 보존했습니다. 아래 최종 자료와 구분합니다.

- [독립적으로 전사한 앵커](web-real-open-form-labels.json)
- [최종 전체 회귀](web-real-open-form-pytest.txt)
- [순수 Python 관련 검사](web-real-open-form-pure-python.txt), [대체 엔진 관련 검사](web-real-open-form-pypdfium2.txt)
- [712쪽 단어 API 대조](web-real-words-open-form-all.json)
- [독립 참조 전량 대조](web-real-manual-open-form-all.json)
- [원본 대응 PPTX 대조](web-real-open-form-pptx-quality.json)
- [공식 원본 전량 반복 실행](web-real-benchmark-open-form-all.json)
- [다른 변경 쪽의 이전 알고리즘 대조](web-real-open-other-page-review.json)
- [최종 요약과 원본·코드·증거 해시](web-real-validation-open-form.json)

```powershell
$env:SAILING_PDF_TEST_TESSDATA=(Resolve-Path sailing_pdf\tessdata).Path
python -m pytest -q --durations=5 --tb=short
python benchmarks/web_word_consistency.py --output docs/web-real-open-reports-words.json
python benchmarks/web_word_consistency.py --manifest docs/web-real-forms-corpus.json --output docs/web-real-open-forms-words.json
python benchmarks/web_corpus.py --benchmark --repeats 2 --output docs/web-real-open-reports-benchmark.json
python benchmarks/web_corpus.py --manifest docs/web-real-forms-corpus.json --benchmark --repeats 2 --output docs/web-real-open-forms-benchmark.json
python benchmarks/web_quality.py --manifest docs/web-real-forms-corpus.json --references docs/web-real-open-form-labels.json --manual --output docs/web-real-open-selected-reference.json
python benchmarks/web_quality.py --ocr auto --output docs/web-real-open-form-pptx-quality.json
```

이것은 선택한 표의 구조·읽기 순서 개선입니다. 필드 의미 관계 전체, 임의 수식·차트의
의미, 실제로 가려진 글자, 중첩 Form·투명도·동적 XFA의 완전한 처리를 입증하지 않습니다.
