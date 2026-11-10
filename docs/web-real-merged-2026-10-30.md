# 실제 전자서식의 병합 셀 출력 개선

[이전 전자서식 검사](web-real-forms-2026-10-30.md)에서 남겨 둔 빈 열 출력을 확인했습니다.
입력은 같은 [공식 원본 IRS·USCIS PDF](web-real-forms-corpus.json) 2종·6쪽이며, 새
정확도·성능 입력을 생성하거나 원본을 수정하지 않았습니다.

## 원인과 변경

`rows`는 좌표와 병합 범위를 보존하기 위한 공통 직사각형 격자입니다. 병합 셀의
글자는 시작 칸에 있고 덮인 위치는 빈 문자열로 직렬화됩니다. 이전 텍스트·Markdown
출력은 덮인 위치도 독립적인 빈 칸으로 표현했습니다. 서로 다른 행에 필드 경계가
많은 서식에서는 이 때문에 빈 구분자가 크게 늘었습니다.

새 출력은 셀의 실제 `row_span`·`column_span`을 사용합니다. 병합이 명확하면 평문에서는
덮인 칸을 중복 출력하지 않고, Markdown에는 HTML `table`의 `rowspan`·`colspan`을
사용합니다. 일반 직사각형 표는 기존 파이프 Markdown을 유지합니다. 병합 표의 첫 행을
임의로 헤더로 지정하지 않습니다. 원본의 실제 빈 입력 칸과 셀이 없는 격자 구멍은
출력에 유지합니다. HTML 문자 데이터는 이스케이프합니다.

벡터 교차점에서 발견된 빈 사각형이 앞서 소유된 셀에 완전히 포함되는 경우에는
출력용 구조에서만 중복을 생략합니다. `Table.rows`와 `Table.cells`, 원본 좌표 및
병합 메타데이터는 바꾸지 않습니다. 글자가 있는 겹침, 부분 겹침, 범위 밖·음수·중복
시작점 등 병합 관계가 불확실하면 기존 직사각형 출력으로 반환합니다.

이는 출력 표현의 개선입니다. 서식의 제목·필드 설명을 읽는 전체 순서나 입력 필드의
의미 관계, 동적 XFA·체크 상태까지 해결했다는 뜻은 아닙니다.

## 실제 원본과 거부 검사

HTML 표를 허용하는 Markdown 뷰어가 필요합니다. HTML을 표시하지 않는 소비자는
기존 구조 API인 `rows`·`cells`로 표를 구성할 수 있습니다. 일반 표의 GFM 출력은
유지되지만 병합 표의 Markdown 문자열 형식은 바뀌므로 문자열만 해석하는 소비자는
이 형식 변경을 반영해야 합니다.

IRS·USCIS 원본 6쪽의 **12개 표**가 병합 HTML로 표현됩니다. 같은 표의 원래 직사각형
표현과 비교하면 평문 구분자는 **2,424개 → 239개**입니다. 이 수는 출력의 중복 빈
슬롯 감소이며 문자 인식 정확도 상승률이 아닙니다. 기존 IRS의 독립 필드 설명 **7/7개**는
계속 온전하게 출력됩니다.

원본 기반 검사에서는 HTML 파서로 출력된 셀과 병합 속성을 다시 읽어 행 수·전체
문자·실제 빈 칸을 확인합니다. 격자 `rows`는 바뀌지 않으며 평문에서 비어 있지 않은
셀 문자가 빠지지 않습니다. 부정확한 병합·겹침 문구·특수문자도 실제 원본에서 얻은
메타데이터에 주입해 거부/보존 경로를 검사했습니다. PDF 파일 자체는 편집하지 않았고
이 주입 문자열을 독립 정확도 점수로 계산하지 않습니다.

출력용 소유 관계 비교는 표당 최대 **200,000회**로 제한하며, 한도를 넘으면 기존
표현을 유지합니다. 행·열 병합의 점유 상태는 열 수 크기의 배열 하나로 추적합니다.
두 번째 전체 격자를 만들거나 OCR·래스터화·새 런타임 의존성을 추가하지 않습니다.

브라우저의 실제 HTML 렌더링도 확인했습니다. 아래 화면은 원본 두 서식의 첫 쪽에서
추출한 **표만** 모은 것으로, 표 밖에 있는 문단을 포함하는 전체 PDF 복제 화면은
아닙니다. 원본의 모든 필드 너비·색상·배치를 재현했다고 해석하지 않습니다.

![실제 원본에서 추출한 병합 표의 브라우저 표시](assets/web-real-merged-preview.png)

## 증거

최종 전체 회귀 검사는 **580개 통과**이며 그중 수정하지 않은 원본 PDF 기반 검사는
**164개**입니다. 이 단계에서 11개를 추가했습니다. 관련 27개 검사는 순수 Python과
대체 pypdfium2 엔진에서도 각각 모두 통과했습니다. 두 관련 실행은 나머지 155개를
선택하지 않았고 전체 회귀에서 관련 원본을 모두 실행했습니다.

확장 코퍼스 **712쪽 전체**에서 본문·실제 표 셀과 단어 API의 문자 순서·다중집합이
일치했고 잘못된 단어 상자는 없었습니다. 이전 전자서식 단계와 대조한 712쪽의 실제
본문·셀 문자 시퀀스 해시도 공백을 제외하면 모두 같습니다. 이것은 문자 보존과 API 일치 증거이며,
서식의 전체 읽기 순서가 독립 정답과 일치했다는 뜻은 아닙니다.

다른 기능 검사를 종료한 뒤 논리 CPU 하나·OCR 스레드 하나·문서당 512MiB/180초
제한으로 11종·712쪽을 두 번 순차 실행했습니다. **1,424쪽 모두 완료**했고 쪽별
텍스트 해시·OCR 모드 순서는 반복에서 같습니다. 잘못된/페이지 밖 블록 상자는 없습니다.
전체 문서 처리 시간 합계는 **140.209/140.380초**, 관측 최대 트리 RSS는 **217.42MiB**입니다.
IRS 2쪽은 0.119/0.120초·최대 50.04MiB, USCIS 4쪽은 0.140/0.140초·최대 64.00MiB였습니다.

이번 출력 형식 변화로 원본 코퍼스의 **81쪽**에서 평문 문자열 해시가 달라졌습니다.
본문·실제 셀 문자 시퀀스는 그대로이며 변경 쪽 목록은 원자료에 남겼습니다. 대응 원본
PPTX는 계속 **5/5개 표·230/230셀**이 일치합니다. 도형 문단은 132/147개로 유지됐으며
가시 문단만의 정답 자료가 아니므로 이 수를 누락률로 계산하지 않습니다.

10ms 간격의 트리 RSS 샘플은 짧은 피크를 놓칠 수 있습니다. 비독점 호스트에서
측정했으므로 이전 회차와의 시간 차이를 인과적인 개선·회귀율로 해석하지 않습니다.

- [원본 6쪽의 출력 형식·문자 보존 대조](web-real-merged-form-probe.json)
- [최종 회귀 검사](web-real-merged-final-pytest.txt)
- [순수 Python 관련 검사](web-real-merged-pure-python.txt), [대체 엔진 관련 검사](web-real-merged-pypdfium2.txt)
- [단어 API 전량 검사](web-real-words-merged-all.json)
- [원본 전량 반복 실행](web-real-benchmark-merged-all.json)
- [최종 원본 서식 대조](web-real-merged-form-quality.json)
- [원본 대응 PPTX 검사](web-real-merged-pptx-quality.json)
- [최종 요약·원본/코드/증거 해시](web-real-validation-merged.json)

```powershell
$env:SAILING_PDF_TEST_TESSDATA=(Resolve-Path sailing_pdf\tessdata).Path
python -m pytest -q --durations=5 --tb=short
python benchmarks/web_form_quality.py --output docs/web-real-merged-form-quality.json
python benchmarks/web_word_consistency.py --output docs/web-real-words-merged-reports.json
python benchmarks/web_word_consistency.py --manifest docs/web-real-forms-corpus.json --output docs/web-real-words-merged-forms.json
python benchmarks/web_corpus.py --benchmark --repeats 2 --output docs/web-real-benchmark-merged-reports.json
python benchmarks/web_corpus.py --manifest docs/web-real-forms-corpus.json --benchmark --repeats 2 --output docs/web-real-benchmark-merged-forms.json
python benchmarks/web_quality.py --ocr auto --output docs/web-real-merged-pptx-quality.json
```

기존 전체 정확도 한계는 유지됩니다. 가려진 날짜는 보충하지 않으며 임의 차트·수식의
의미, 복잡한 중첩 Form, 모호한 표 구조와 서식의 전체 읽기 순서는 계속 개선 대상입니다.
