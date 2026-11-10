# 실제 전자서식의 배경 경계·필드 문구 교정

[차트 축 교정](web-real-axis-2026-10-29.md) 다음으로, 공식 웹사이트의 실제 전자서식
두 종을 추가했습니다. [IRS Form 1040](https://www.irs.gov/pub/irs-pdf/f1040.pdf) 2쪽과
[USCIS Form I-9](https://www.uscis.gov/sites/default/files/document/forms/i-9.pdf) 4쪽입니다.
웹 도구의 USCIS 열기는 403이었지만 같은 공식 URL의 다운로드는 성공했고 PDF 형식과
원본 해시를 확인했습니다. 파일을 편집하거나 새 입력값을 채우지 않았습니다.

[원본 목록·SHA-256](web-real-forms-corpus.json)을 기존 보고서·발표 자료 9종 목록과
분리해 이전 결과를 재현할 수 있게 했습니다. 이번 확장으로 원본 PDF는 **11종·712쪽**이며
기존 대응 PPTX도 유지합니다. 생성 PDF는 기존 회귀 검사 용도로만 사용했습니다.

## 새로 확인한 결함

Form 1040에는 페이지 대부분을 덮는 연한 배경 사각형이 있습니다. 일부가 나중에
그려진 흰 필드에 덮여 있는데, 기존 표 탐지기는 원래 사각형의 수직 가장자리를 전체
높이의 표 구분선으로 받아들였습니다. 실제로는 선이 없는 위치에서 `Your first name
and middle initial` 같은 라벨을 셀 둘로 잘랐습니다. 원본 그림과 벡터 개체를 함께
확인한 원인으로, OCR의 문자 인식 실패가 아니었습니다.

![원본의 필드 설명을 독립 Poppler 렌더러로 확인한 화면](assets/web-real-forms-field-labels.png)

배경 교정을 끈 동일 코드와 켠 코드를 원본에서 대조했습니다.
[독립적으로 옮긴 필드 설명 7개](web-real-forms-labels.json)는 **0/7 → 7/7**로 온전하게
출력됩니다. 첫 이름 필드는 원래 위치인 x=36~252pt의 한 셀에 남습니다. 실제 필드의
빈 공간·병합 셀을 포함하는 구조는 유지하며, 전체 서식의 의미나 필드 상태를 완벽히
복원했다는 점수로 해석하지 않습니다.

## 교정 조건과 상한

표 탐지에 이미 로드한 네이티브 글자를 사용합니다. 최상위 개체 중 축에 평행한 닫힌
사각형이고, 채움만 있으며 선 테두리는 없고 완전 불투명한 경우만 검사합니다. 너비·높이가
각각 페이지의 30% 이상, 면적이 25% 이상인 큰 배경에만 적용합니다. 특정 색상이나
문서명·필드 이름·예상 문자열은 교정 조건에 들어가지 않습니다.

사각형의 해당 가장자리를 실제 영숫자 글자 상자 세 개 이상이 가로질러야 하며,
교차 위치가 충분히 떨어져 있어야 합니다. 그 채움 개체가 제공한 가장자리만 제외합니다.
같은 좌표에 다른 개체가 그린 선이 있으면 별도로 보존합니다. 작은 필드·체크박스·실제
선 테두리·투명/확인 불가 채움·교차 글자가 없는 배경은 이 경로로 제거하지 않습니다.

최상위 개체 **2,000개**, 글자 **20,000개**, 큰 배경 후보 **16개**까지 검사합니다.
한도를 넘으면 선택 검사를 포기하고 기존 선을 그대로 유지합니다. 중첩 Form 내부의
배경은 이 새 검사 대상에 넣지 않았습니다. 래스터화·OCR·새 의존성은 추가하지 않았습니다.
변경된 쪽에는 `table_background_edges_ignored` 경고를 남깁니다.

동일 좌표의 별도 선 보존, 알파/색상 조회 실패, 교차 글자 없음, 후보·글자·개체 수
초과도 원본에서 가져온 개체/글자로 실패를 주입해 검사했습니다. 새 가짜 PDF는 만들지
않았습니다. 원본 PDF 파일의 바이트·해시는 검사 전후 같습니다.

## 검사 범위와 남은 한계

IRS 원본에는 XFA 패킷과 AcroForm이 있고, 필드 사전 229개·위젯 199개가 있습니다.
USCIS 원본에는 AcroForm 필드 사전 133개·위젯 130개가 있으며 XFA 패킷은 없습니다.
계층 사전과 실제 위젯 수를 구분한 값입니다. 두 원본의 배포 상태 그대로 검사했으며
입력된 개인정보·체크 상태·스크립트·동적 XFA 레이아웃을 새로 채우거나 실행하지 않았습니다.
따라서 이번 결과로 그런 상태의 처리를 입증하지 않습니다.

서식의 불규칙한 병합 셀을 평평한 표로 표현할 때 생기는 많은 빈 열, 일부 제목·필드의
상대 순서, 입력 필드와 설명 사이의 의미 관계는 남아 있습니다. 배경 경계 하나를 고친
결과로 전체 양식 정확도나 인간과 같은 전체 읽기를 완료했다고 선언하지 않습니다.

## 재현과 증거

다른 기능 검사를 종료한 뒤 논리 CPU 하나·OCR 스레드 하나·문서당 512MiB/180초
제한으로 11종·712쪽을 두 번 순차 실행했습니다. **1,424쪽 모두 완료**, 반복별
쪽 텍스트 해시와 OCR 모드가 같았고 잘못된/페이지 밖 블록 상자는 없었습니다.
기존 706쪽의 추출 텍스트는 축 교정 단계와 그대로 같았습니다.

전체 처리 시간 합계는 **114.865/112.559초**, 관측된 프로세스 트리 최대 RSS는
**216.21MiB**였습니다. IRS 2쪽은 0.107/0.109초·최대 49.89MiB, USCIS 4쪽은
0.126/0.128초·최대 63.45MiB였고 두 서식에서는 OCR 호출이 없었습니다.
10ms 간격의 RSS 샘플은 짧은 피크를 놓칠 수 있습니다. 비독점 호스트이므로 이전
회차와의 시간 차이를 교정 코드의 인과적인 속도 개선율로 해석하지 않습니다.

최종 코드에서 차트 설정 대조도 다시 두 번 실행했습니다. 자동 설정의 기존 선택
라벨 점수 **51/52개**·차트별 날짜 순서 **2/2쪽**은 유지됐고, 단일 문단 강제 설정은
26/52개·0/2쪽이었습니다. 자동 설정은 8쪽 2.237/2.275초, 9쪽 2.328/2.250초였습니다.
남은 날짜 한 곳은 원본 강조 테두리에 숫자가 가려져 계속 실패로 집계합니다.

전체 회귀 **569개 통과**에는 수정하지 않은 원본 PDF 검사 **153개**가 포함됩니다.
이번 전자서식 단계에서 원본 기반 검사 15개를 추가했습니다. 관련 검사에서는 순수
Python **255개 통과·C 전용 6개 제외**, 대체 pypdfium2 엔진 **261개 통과**했습니다.
관련 6개 파일에서 359개를 수집해 261개를 선택했고 원본 검사 98개는 전체 회귀에서
별도로 실행했습니다. 기존 생성 PDF 검사는 회귀 통과 수에만 포함합니다.

확장한 **712쪽 모두**에서 단어 API와 본문·실제 표 셀의 문자 순서·다중집합이 같고
잘못된 단어 상자가 없습니다. 네이티브 분석도 표·OCR을 끈 추출과 712쪽 모두 같으며
기존 706쪽의 네이티브 문자열 해시는 이전과 같습니다. API 일치는 독립 정확도와 구분합니다.
독립 참조는 기존 18건과 이번 7개 문구 묶음 한 건을 합쳐 **19/19건** 통과했습니다.
원본 대응 PPTX의 표는 **5/5개·230/230셀**이며 도형 문단은 계속 132/147개입니다.
가시 문단만의 정답 자료가 아니므로 이 문단 수를 누락률로 해석하지 않습니다.

```powershell
python benchmarks/web_form_quality.py --output docs/web-real-forms-quality.json
python benchmarks/web_corpus.py --manifest docs/web-real-forms-corpus.json --benchmark --repeats 2 --output docs/web-real-forms-benchmark.json
python benchmarks/web_word_consistency.py --manifest docs/web-real-forms-corpus.json --output docs/web-real-forms-words.json
python benchmarks/web_native_reading.py --manifest docs/web-real-forms-corpus.json --output docs/web-real-forms-native.json
python benchmarks/web_quality.py --manifest docs/web-real-forms-corpus.json --references docs/web-real-forms-labels.json --manual --output docs/web-real-forms-manual.json
$env:SAILING_PDF_TEST_TESSDATA=(Resolve-Path sailing_pdf\tessdata).Path
python -m pytest -q --durations=5 --tb=short
```

- [배경 교정을 끄고 켠 대조·문자 보존·단어 API 결과](web-real-forms-quality.json)
- [원본 내부 구조와 교정 전 최초 실행](web-real-forms-initial.json)
- [최종 전체 회귀 출력](web-real-forms-pytest.txt)
- [순수 Python 검사](web-real-forms-pure-python.txt), [대체 엔진 검사](web-real-forms-pypdfium2.txt)
- [712쪽 단어 API](web-real-words-forms-all.json), [712쪽 네이티브 API](web-real-native-reading-forms-all.json)
- [독립 참조 19건](web-real-manual-forms-all.json), [원본 PPTX 대조](web-real-quality-forms-all.json)
- [확장 코퍼스 전량 반복](web-real-benchmark-forms-all.json), [차트 라벨 재검증](web-real-chart-forms-quality.json)
- [최종 검증·원본/코드/증거 해시](web-real-validation-forms.json)
