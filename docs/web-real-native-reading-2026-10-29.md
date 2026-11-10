# 네이티브 분석의 가림·패널·지역별 읽기 순서 검증

후속 [겹친 획의 픽셀 차이 검증](web-real-differential-2026-10-29.md)에서 네 원본 쪽의
완전히 가려진 잔여 글자를 추가 교정했습니다. 아래 결과와 해시는 이 이전 회차의
기록이며 후속 코드의 측정값과 구분합니다.

[이전 가림·단어 API 검증](web-real-visibility-2026-10-29.md)에 남겼던 네이티브 분석
경로를 추가 점검했습니다. 입력은 웹에서 검색·수집한 공식 원본 PDF 9개·706쪽과
대응하는 원본 PPTX이며, 새 생성 PDF나 편집한 PDF를 정확도·성능 입력으로 쓰지 않았습니다.
원본 URL·SHA-256은 [목록](web-real-corpus.json)에 있습니다. IPCC·삼성전자·영란은행·
KDI의 보고서, NASA·TEMPO의 발표 자료, CERN 대형 기술 포스터, NIST 스캔을 포함합니다.

## 확인한 결함과 교정

`analyze_pdf()`는 빠른 텍스트 전용 로드로 벡터 경로를 생략합니다. 이전에는 이 경로가
불투명 배경에 가려진 날짜·번호와 반복 패널의 경계를 확인하지 못했습니다. 지역별
레이아웃도 중간 구역 순서를 반환해 최종 추출의 순서와 달랐습니다.

- [TEMPO 공식 발표](https://tempo.si.edu/presentations.html)의 19쪽은 표 배경 뒤에
  숨은 날짜가 `J. Kim`과 함께 남았습니다. 최종 렌더 픽셀로 가림을 확인해 제외하고,
  같은 문서의 13쪽에 보이는 날짜는 보존합니다.
- [IPCC 원본](https://www.ipcc.ch/report/ar6/syr/downloads/report/IPCC_AR6_SYR_FullVolume.pdf)의
  11개 쪽에서는 가려진 이전 페이지 번호를 확인합니다. 본문 글자가 8개뿐인 179쪽도
  포함하며, 번호 문자열을 전역 삭제하지 않고 실제 위치와 글리프 인덱스를 검사합니다.
- [NASA 일식 발표](https://science.nasa.gov/resource/total-solar-eclipse-training/) 17쪽의
  다섯 패널은 각 제목 다음에 해당 본문을 읽습니다. 세로 열을 먼저 잇던 네이티브 분석과
  달리, 독립적으로 확인한 10개 문구의 순서를 지킵니다.
- [CERN 원본 포스터](https://indico.cern.ch/event/1474681/contributions/6219670/attachments/2967301/5220954/LHCC_2024_print.pdf)의
  일곱 구역 제목을 확인하고, 같은 글자 수라도 문단 순서가 다르던 결과를 수정했습니다.
  IPCC 177쪽의 지역별 문단에도 같은 최종 정렬을 적용합니다.

적은 글자, 먼저 기록된 하단 글자, 반복 패널의 단서가 있는 쪽에서만 벡터 경로를
다시 읽습니다. 일반적인 두 단 본문은 텍스트 전용 경로를 유지합니다. 이 후보 판단은
모든 종류의 가림을 탐지하는 보장이 아닙니다. 가림 필터의 글자·개체·픽셀·시간 한도와
불확실하면 원래 글자를 보존하는 정책은 그대로 유지합니다.

`analyze_page()`도 완전히 로드된 페이지에 가림 확인과 최종 지역별 순서를 적용합니다.
두 네이티브 분석 API는 `Settings.ocr`가 `auto`나 `force`여도 OCR을 시작하지 않습니다.
따라서 네이티브 매핑 자체가 잘못된 `OpFcal`은 이 API에 그대로 남습니다. OCR 기반
합자 교정, 스캔 인식, 표 셀 복원은 `extract()`의 기능입니다.

## 전량 대조의 의미

원본 전체에서 `analyze_pdf(..., Settings(ocr="off"))`의 `markdown`을 OCR·표를 끈
추출 본문과 바이트 단위로 비교합니다. 공백도 무시하지 않습니다. 교정 전 **697/706쪽**,
교정 후 **706/706쪽**이 일치했습니다. 두 번 모두 일치했고, 두 실행 사이의 본문
해시도 모두 같았습니다. 각 쪽의 문자 수·해시·종류·경고를 저장하며,
OCR 프로세스가 시작되면 검증을 실패시키도록 했습니다.

이 비교는 API 일관성 검증입니다. 두 경로가 같은 오독이나 빈 스캔 결과를 공유할 수
있으므로 전체 706쪽의 문자 정확도·완전한 사람 읽기 순서를 증명하지 않습니다.
독립적으로 확인한 발표·포스터 문구와 가림 위치, 원본 PPTX 셀 대조는 별도로 검사합니다.

최종 코드로 대응 원본 PPTX의 OOXML 셀 문자열과 PDF 결과를 다시 대조해 **5/5개 표의
구조·전체 셀 배열, 230/230개 격자 셀**이 일치했습니다. NFKC와 공백만 정규화하며,
7쪽 격자 밖 주석의 보존과 19쪽 제목이 표 밖에 남는 것도 확인합니다. 일반 도형 문단은
131/147개가 연속 문자열로 검색됩니다. 가려진 도형 문단도 포함된 수이므로 이 비율을
가시 텍스트 누락률로 해석하지 않습니다. 독립 참조의 지정 문구·순서·셀·가림 검사는
**11/11개 통과**했습니다.

- [현재 코드의 원본 PPTX 대조](web-real-quality-native-reading.json)
- [현재 코드의 독립 참조 검사](web-real-manual-native-reading.json)

현재 코드의 본문·표 셀과 단어 API도 원본 전체를 다시 대조해 **706/706쪽의 문자 순서·
문자 다중집합이 일치**했습니다. 공백만 제외하고 실제 셀의 숫자·문장부호·대소문자를
그대로 비교합니다. 비정상 수치·면적·페이지 범위의 단어 좌표는 **0개**였습니다.
이 역시 독립 문자 정확도와 구분하는 API 일관성 검사입니다.
[전량 원자료](web-real-words-native-reading.json)와 [검증 요약·해시](web-real-validation-native-reading.json)에
입력·런타임·하네스·검사 원출력의 해시를 기록했습니다.

## 회귀와 엔진 대조

최종 전체 회귀 검사는 **513개 통과**했으며, 공식 원본을 직접 읽는 검사는 **97개**
포함됩니다. 이번 네이티브 경로에 추가한 검사는 15개입니다. 기존 생성 PDF 검사는
과거 회귀 방지용이며 새 실문서 정확도의 근거로 합산하지 않습니다.

네이티브 코어·좌표·읽기 순서·표와 이번 원본 15개 검사를 따로 대조해 순수 Python은
**138개 통과·C 전용 4개 제외**, 대체 pypdfium2 엔진은 **142개 통과**했습니다.
두 실행에서 나머지 원본 82개 검사는 선택 범위 밖이며, 전체 회귀 검사의 원본 97개는
모두 실행됐습니다. 문법·미정의 이름과 diff 공백 검사도 통과했습니다.

- [전체 회귀 원출력](web-real-native-reading-pytest.txt)
- [순수 Python 원출력](web-real-native-reading-pure-python.txt)
- [대체 엔진 원출력](web-real-native-reading-pypdfium2.txt)
- [교정 전 전량 대조](web-real-native-reading-before.json)
- [교정 후 전량 대조](web-real-native-reading-after.json), [반복 대조](web-real-native-reading-repeat.json)

## CPU·메모리 반복 측정

최종 코드를 고정하고 원본마다 새 자식 프로세스로 두 번 실행해 **9개·706쪽 × 2 =
1,412쪽을 모두 완료**했습니다. 논리 CPU 하나, OCR 스레드 하나, 문서당 프로세스 트리
512MiB·180초 제한을 적용했습니다. GPU·외부 인식 API는 사용하지 않았습니다.

| 원본 | 전체 처리 1회 / 2회 | 두 실행 중 최대 트리 RSS |
| --- | ---: | ---: |
| IPCC 186쪽 | 3.52 / 3.56초 | 116.02MiB |
| 삼성전자 한글 83쪽 | 18.13 / 19.83초 | 199.57MiB |
| 영란은행 100쪽 | 25.90 / 12.78초 | 179.68MiB |
| TEMPO 발표 24쪽 | 47.53 / 35.30초 | 216.63MiB |
| NASA GEOS-CF 10쪽 | 18.86 / 18.77초 | 203.41MiB |
| NASA 일식 47쪽 | 26.10 / 23.79초 | 166.16MiB |
| CERN 기술 포스터 1쪽 | 0.088 / 0.094초 | 51.69MiB |
| NIST 스캔·OCR 층 혼합 74쪽 | 65.78 / 54.10초 | 152.91MiB |
| KDI 181쪽 | 6.04 / 12.80초 | 212.67MiB |

모든 쪽의 본문 해시가 반복 사이에 같았고, 앞선 전체 추출 결과와도 모두 같았습니다.
비정상 수치·면적의 블록과 페이지 경계를 1pt 넘게 벗어난 블록은 **0개**였습니다.
이 항목은 블록 좌표 검사이며 엄격한 단어 좌표 검사와 구분합니다.

Ryzen 7 7735HS·Windows 11·Python 3.15의 비전용 호스트에서 측정했습니다. 회귀 검사와
엔진 대조를 종료한 뒤 실행했으며, 이후의 PPTX·참조·단어 검사는 이 측정을 마친 뒤
시작했습니다. 실제 사용자 시스템 부하는 통제하지 않았습니다. 실행별 시간 차이가 커
통제된 개선율이나 모든 CPU에서의 성능 보장으로 해석하지 않습니다.

처리 시간에는 파싱·표 탐지·필요한 OCR·가림 확인·결과 구성과 추적 비용이 들어갑니다.
다운로드·import·원본 해시 검사와 이미지 내보내기는 처리 시간에서 제외합니다. RSS는
자식 생애 동안 10ms마다 프로세스 트리를 합산해, 시작 비용이 포함되고 공유 메모리가
중복 계산되거나 짧은 피크가 누락될 수 있습니다. 자동 모드의 성능이며 모든 쪽을
강제 OCR한 측정은 아닙니다. [반복 측정 원자료](web-real-benchmark-native-reading.json)에
쪽별 해시·블록 검사·CPU 시간과 가림·매핑 처리 기록을 남겼습니다.

## 재현

```powershell
python benchmarks/web_native_reading.py --output docs/web-real-native-reading-after.json
python benchmarks/web_native_reading.py --output docs/web-real-native-reading-repeat.json
python benchmarks/web_corpus.py --benchmark --repeats 2 --output docs/web-real-benchmark-native-reading.json
python benchmarks/web_word_consistency.py --output docs/web-real-words-native-reading.json
python benchmarks/web_quality.py --ocr auto --output docs/web-real-quality-native-reading.json
python benchmarks/web_quality.py --manual --output docs/web-real-manual-native-reading.json
$env:SAILING_PDF_TEST_TESSDATA=(Resolve-Path sailing_pdf\tessdata).Path
python -m pytest -q --durations=5 --tb=short
```

실행 중에는 런타임을 수정하지 않습니다. 네이티브·단어 대조의 부모와 자식은 시작·종료
코드 해시를 확인합니다. 전체 처리 하네스도 이번부터 같은 변경 감지를 추가했습니다.
원본은 SHA-256을 검사하고, 자식 프로세스에는 논리 CPU 하나·512MiB의 한도를 적용합니다.
네이티브 대조의 RSS는 분석 직후 값이므로 피크 메모리로 인용하지 않습니다. 같은 자식에서
후속 실행하는 표 없는 추출의 시간도 독립된 콜드 실행과 동일한 조건이 아닙니다.

네이티브 대조의 두 실행에서도 IPCC 분석 시간은 2.30초와 6.91초로 차이가 났습니다.
비전용 호스트이므로 한 실행의 최솟값이나 이전 회차 대비 비율을 일반적인 속도 향상으로
주장하지 않습니다. 가림 확인과 패널 복원에는 추가 작업이 필요합니다.

부분 가림의 남은 글자 조각, 중첩 Form·투명도, 잘못된 문자 매핑, 빈 열·병합 셀,
수식·차트의 의미는 여전히 한계입니다. 이 회차 통과로 모든 PDF의 완벽한 처리를
선언하지 않습니다. 자동 모드는 기존 텍스트 층을 활용하므로 그 층의 오독까지 전부
재인식하지 않으며, 스캔의 강제 OCR은 비용과 결과가 달라집니다. 전체 코퍼스의 독립적인
문자 전사·CER/WER 정답은 구축하지 않았습니다.
