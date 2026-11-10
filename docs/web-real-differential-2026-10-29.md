# 다른 획과 겹친 가림 후보의 픽셀 차이 검증

후속 [차트 OCR·읽기 순서 검증](web-real-chart-2026-10-29.md)에서 분산 라벨 인식과
반복 축의 순서를 추가 교정했습니다. 아래 수치와 해시는 이전 회차의 기록입니다.

[앞선 네이티브 분석 검증](web-real-native-reading-2026-10-29.md)에 남겨 둔 잔여 글자
문제를 공식 원본에서 추가 확인했습니다. 입력은 같은 웹 원본 PDF 9개·706쪽과 대응
원본 PPTX입니다. 생성 PDF나 편집한 PDF를 새 정확도·성능 근거로 쓰지 않았습니다.
전체 URL·SHA-256은 [원본 목록](web-real-corpus.json)에 있습니다.

## 확인한 원인

[NASA GEOS-CF 발표 원본](https://tempo.si.edu/presentations/August2024/Oral/D1_1610_Knowland_GEOS-CF_eDAA.pdf)
8·9쪽의 차트는 이전 사무소·웹 주소 텍스트를 덮고 있습니다. 이전 단색 검사는 각 쪽의
49글자를 제외했지만, 차트 곡선이나 괘선이 교차하는 네 위치는 실제 글자 획과 구분하지
못해 `G`, `M`, `g`, `a`를 남겼습니다.

[TEMPO 발표 원본](https://www.cfa.harvard.edu/atmosphere/publications/KChance-AQAST-17jun2014.pdf)
21쪽에도 다른 라벨의 획이 숨은 날짜의 글리프 영역에 겹칩니다. 날짜의 마지막 두 글자가
남아 `1T4ransboundary`로 섞였고, 대응 PPTX의 정상 문단을 연속 문자열로 찾지 못했습니다.
이 획을 부분적으로 보이는 원래 날짜로 다루었던 이전 판정의 한계를 교정했습니다.

전량 대조에서는 [IPCC 표지](https://www.ipcc.ch/report/ar6/syr/downloads/report/IPCC_AR6_SYR_FullVolume.pdf)의
UNEP 로고 뒤에 가려진 페이지 번호 `1`도 추가 확인했습니다. 로고 획 때문에 이전
단색 검사가 보류했던 글리프이며, 원본 렌더에는 페이지 번호가 보이지 않습니다.

아래는 편집하지 않은 원본을 독립 Poppler 엔진으로 그린 확대 영역입니다. 차트의 곡선·
괘선, 뒤의 `Transboundary` 라벨과 UNEP 로고를 확인했습니다.

![독립 Poppler로 렌더링한 NASA GEOS-CF 8·9쪽, TEMPO 21쪽과 IPCC 표지의 실제 영역](assets/web-real-differential-originals.png)

## 적용한 검사와 자원 한도

기존 그리기 순서와 불투명 직사각형의 전체 가림 조건을 통과한 후보 중, 단색으로
판정하지 못한 영역만 추가 검사합니다. 원본 텍스트 객체의 활성 상태를 메모리에서
잠시 바꾸고 동일한 영역을 다시 그린 뒤 즉시 복구합니다. 파일 저장·내용 재생성은
하지 않습니다. 활성 상태는 [PDFium 공식 API](https://pdfium.googlesource.com/pdfium/+/main/public/fpdf_edit.h#291)에
따라 확인하며, [공식 렌더 테스트](https://pdfium.googlesource.com/pdfium/+/dbf74efd6b17bb39818108c838613cb34404bab3/core/fpdfapi/render/fpdf_progressive_render_embeddertest.cpp)의
객체 비활성·재활성 렌더 동작도 참고했습니다.

4배 해상도에서 최초·비활성·복구의 세 렌더를 비교합니다. 후보 글자와 여백 영역의
차이가 정확히 0이고, 복구한 전체 확대 영역도 최초와 바이트 단위로 같을 때만 해당
글자를 제외합니다. 같은 객체의 후보를 묶어 확대 영역을 재사용합니다. 보이는 대조
글자는 비활성 상태에서 실제 픽셀이 달라지는지도 같은 원본 쪽에서 확인했습니다.

기본 단색 검사와 추가 검사를 합쳐 **쪽당 64회 렌더·100만 픽셀·2초**를 공유합니다.
한도는 각 렌더 전에 확인하며, 단일 네이티브 렌더의 실행 중단을 보장하는 벽시계
타이머는 아닙니다. `_covers`의 기존 글자·벡터·개체·이미지 한도도 유지합니다.
OCR·GPU·외부 인식 API는 쓰지 않습니다. API를 사용할 수 없으면 불확실한 글자를
유지합니다. 렌더·픽셀·횟수·시간·비활성화·복구 렌더 확인의 실패에서는 객체를
복구하고 원래 글리프 전체를 보존합니다. 복구 API 자체가 반복 실패하면 명시적인
예외를 내며 정상 결과로 숨기지 않습니다.

| 원본 쪽 | 단색 검사에서 제외 | 추가로 확인한 글리프 | 합산 렌더 | 합산 픽셀 |
| --- | ---: | ---: | ---: | ---: |
| NASA GEOS-CF 8쪽 | 49 | 4 | 59 | 24,354 |
| NASA GEOS-CF 9쪽 | 49 | 4 | 59 | 24,354 |
| TEMPO 21쪽 | 5 | 2 | 10 | 6,531 |
| IPCC 표지 | 0 | 1 | 4 | 2,325 |

네 쪽에서 추가로 **11글리프**를 확인했습니다. 최초·검사 후 전체 페이지 렌더 해시는
같고, 원본 파일 해시도 같았습니다.
남은 글자의 문자열·인덱스·좌표는 보존했습니다. 같은 원본의 보이는 날짜와 제목도
보존하며, 런타임에는 원본 이름·페이지 번호·정답 문자열에 따른 치환을 넣지 않았습니다.
[차이 검사 비활성/활성 대조·가시 글자 대조·픽셀 해시](web-real-differential-evidence.json)에
근거를 저장했습니다. 비활성 대조는 새 검사를 메모리에서 끄며 입력 PDF를 바꾸지 않습니다.

## 회귀와 독립 참조

전체 회귀 검사는 **524개 통과**했습니다. 원본 PDF를 직접 읽는 검사는 **108개**이며,
이번에 추가한 11개는 원본의 가림 판정·픽셀 보존·실패 복구·API 부재를 검사합니다.
기존 생성 PDF 검사는 과거 회귀를 막는 용도로 유지하고 새 실문서 정확도로 합산하지
않습니다. 관련 검사는 순수 Python에서 **149개 통과·C 전용 4개 제외**, 대체 pypdfium2
엔진에서 **153개 통과**했습니다. 두 관련 검사에서 원본 82개는 선택 범위 밖이며,
전체 검사에서는 원본 108개 모두 실행했습니다.

대응 원본 PPTX는 **5/5개 표·230/230개 셀**이 계속 일치했습니다. 일반 도형 문단의
연속 문자열 확인 수는 131/147에서 **132/147**로 늘었습니다. 회복한 문단은 21쪽의
정상 라벨이며, 이 비율은 가시 텍스트의 누락률이 아닙니다. 새 네 참조를 포함한
지정 문구·순서·셀·가림 검사는 **15/15개 통과**했습니다. 새 검사는 단어의 실제 위치를
함께 검사하므로 다른 위치의 정상 영문 관사나 글자를 전역 금지하지 않습니다.

네이티브 분석과 OCR·표를 끈 추출은 원본 전체 **706/706쪽**에서 문자열·공백·순서가
일치했습니다. 같은 오독을 공유할 가능성이 있는 API 일관성 검사이며 전체 문자
정확도나 모든 쪽의 독립적인 사람 읽기 순서 정답과 구분합니다.

최종 본문·표 셀과 단어 API도 **706/706쪽**에서 공백을 제외한 문자 순서·문자
다중집합이 일치했습니다. 비정상 수치·면적·페이지 범위의 단어 좌표는 **0개**였습니다.

이전 네이티브 결과와 달라진 쪽은 위의 네 쪽입니다. GEOS 8쪽은 자동 OCR의 차트
문자와 배치도 함께 달라졌습니다. 가려진 네이티브 글자를 제외하면 OCR에 보내는
네이티브 마스킹 입력도 달라집니다. 작은 차트 글자의 모든 변경을 독립 정답으로
확인한 것은 아니며 해당 쪽의 `ocr_low_confidence` 경고도 남아 있습니다. 이 회차의
11글리프 교정을 차트 전체의 문자 정확도 개선율로 확대하지 않습니다.

## CPU·메모리의 최종 반복 측정

원본마다 새 자식 프로세스에서 두 번, **706쪽 × 2 = 1,412쪽을 모두 완료**했습니다.
논리 CPU 하나와 OCR 스레드 하나, 문서당 프로세스 트리 **512MiB·180초**를 적용했습니다.
두 반복의 본문 해시와 가림 위치·글리프·픽셀 작업 기록이 모두 같았습니다. 가림 처리는
각 반복에서 **16쪽·149글리프**에 적용됐으며, 이번에 확인한 11개가 포함됩니다.
비정상 수치·면적의 블록과 페이지 범위를 1pt 넘게 벗어난 블록은 **0개**였습니다.

| 원본 | 전체 처리 1회 / 2회 | 두 실행 중 최대 트리 RSS |
| --- | ---: | ---: |
| IPCC 186쪽 | 3.06 / 3.13초 | 117.34MiB |
| 삼성전자 한글 83쪽 | 13.84 / 15.09초 | 200.82MiB |
| 영란은행 100쪽 | 12.06 / 10.93초 | 180.32MiB |
| TEMPO 발표 24쪽 | 36.87 / 28.98초 | 216.95MiB |
| NASA GEOS-CF 10쪽 | 15.50 / 18.60초 | 203.41MiB |
| NASA 일식 47쪽 | 21.04 / 17.95초 | 165.95MiB |
| CERN 기술 포스터 1쪽 | 0.084 / 0.083초 | 51.12MiB |
| NIST 스캔·OCR 층 혼합 74쪽 | 45.42 / 54.38초 | 149.23MiB |
| KDI 181쪽 | 5.79 / 5.79초 | 211.21MiB |

Ryzen 7 7735HS·Windows 11·Python 3.15의 비전용 호스트에서 측정했습니다. 회귀·엔진·
PPTX·참조·단어 검사를 종료한 뒤 측정을 시작했으며, 실행 중 런타임은 수정하지 않았습니다.
GPU·외부 인식 API를 사용하지 않았습니다. 파싱·표 탐지·필요한 OCR·가림 확인·결과 구성과
추적 비용을 포함하며, 다운로드·import·원본 해시 검사·이미지 내보내기는 처리 시간에서
제외합니다. 기존 텍스트 층을 활용하는 자동 모드이며 전체 쪽을 강제 OCR한 결과는 아닙니다.

RSS는 자식 생애 동안 10ms마다 프로세스 트리를 합산합니다. 시작 비용이 포함되고 공유
메모리가 중복 계산되거나 짧은 피크가 누락될 수 있습니다. 이전 회차와 호스트 부하를
통제하지 않았으므로 시간 차이를 일반적인 개선율로 주장하지 않습니다.
[반복 원자료](web-real-benchmark-differential.json)에 쪽별 해시·경고·블록 검사·CPU 시간과
가림 작업을, [검증 요약](web-real-validation-differential.json)에 입력·코드·엔진·하네스·
검사 원출력의 SHA-256을 남겼습니다. 앞선 전체 추출과 달라진 쪽도 위 네 쪽뿐입니다.

## 재현 자료

- [전체 회귀 원출력](web-real-differential-pytest.txt)
- [순수 Python 원출력](web-real-differential-pure-python.txt)
- [대체 엔진 원출력](web-real-differential-pypdfium2.txt)
- [원본의 객체·픽셀 차이 대조](web-real-differential-evidence.json)
- [원본 PPTX 대조](web-real-quality-differential.json)
- [독립 참조 검사](web-real-manual-differential.json)
- [네이티브 분석 전량 대조](web-real-native-reading-differential.json)
- [본문·표 셀과 단어 API 전량 대조](web-real-words-differential.json)
- [최종 CPU 반복 측정](web-real-benchmark-differential.json)
- [검증 요약과 증거 해시](web-real-validation-differential.json)

```powershell
python benchmarks/web_visibility_differential.py --output docs/web-real-differential-evidence.json
python benchmarks/web_quality.py --ocr auto --output docs/web-real-quality-differential.json
python benchmarks/web_quality.py --manual --output docs/web-real-manual-differential.json
python benchmarks/web_native_reading.py --output docs/web-real-native-reading-differential.json
python benchmarks/web_word_consistency.py --output docs/web-real-words-differential.json
python benchmarks/web_corpus.py --benchmark --repeats 2 --output docs/web-real-benchmark-differential.json
$env:SAILING_PDF_TEST_TESSDATA=(Resolve-Path sailing_pdf\tessdata).Path
python -m pytest -q --durations=5 --tb=short
```

이번 교정은 뒤의 직사각형이 완전히 가린 글자에 관한 것입니다. 실제 획이 일부 보이는
부분 가림, 복잡한 중첩 Form·투명도, 지원하지 않는 문자 방향·매핑, 모호한 빈 열·병합 셀,
수식·차트의 의미는 남은 한계입니다. 전체 원본의 독립 전사·CER/WER 정답도 없으므로
모든 PDF의 완벽한 처리를 완료했다고 선언하지 않습니다.
