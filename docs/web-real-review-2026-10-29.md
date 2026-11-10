# 복잡한 공개 실문서의 파싱·OCR 검증 - 2026-10-29

이 문서는 최초 실문서 수정 회차의 측정 기록입니다. 여기서 남겼던 NIST 좌표·`Access`
오독과 TEMPO 문단 분리는 [후속 교정 보고서](web-real-followup-2026-10-29.md)에서
수정·재검증했습니다. 아래 최초 수치와 실패 이력은 당시 상태로 보존합니다.

사용자 요청에 따라 **이번 새 검증에는 생성·더미 PDF를 사용하지 않았습니다.** 웹 검색으로
공식 발행처에서 받은 원본 PDF 9개, 합계 706쪽을 대상으로 했습니다. 별도로 동일 발표의
원본 PPTX를 확보해 PDF로 바뀐 표·도형·문자를 대조했습니다. 기존 합성 테스트는 코드
회귀 방지용으로만 실행했으며 아래 실문서 정확도·성능 결과에 합산하지 않았습니다.

모든 원본을 처리했지만 **완벽한 판독으로 판정하지 않습니다.** 수동 참조는 10개 중
9개가 통과했고, 원본 PPTX의 230개 셀 중 222개 문자열이 일치했습니다. 아래 실패와
미검증 범위가 남아 있으므로 전체 목표를 완료로 표시하지 않습니다.

## 원본 선정과 실제 복잡도

| 원본 발행처·자료 | 쪽 | 확인한 구조 |
| --- | ---: | --- |
| [IPCC AR6 Synthesis Report](https://www.ipcc.ch/report/ar6/syr/downloads/report/IPCC_AR6_SYR_FullVolume.pdf) | 186 | 지도·다중 패널·다단 본문·작은 주석. 벡터 경로 구간 합계 649,657개, 한 쪽 최대 260,424개 |
| [삼성전자 2024 한글 지속가능경영보고서](https://www.samsung.com/sec/sustainability/digital-library/sustainability-report/) | 83 | InDesign 발행, 한글·영문·위첨자, 수평 괘선 표, 빈 열·병합 셀과 작은 단위 |
| [영란은행 Financial Stability Report, July 2025](https://www.bankofengland.co.uk/financial-stability-report/2025/july-2025) | 100 | 브라우저/Skia PDF, 차트 이미지·하이퍼링크 본문·각주·목록 |
| [TEMPO Status, June 2014](https://tempo.si.edu/presentations.html) | 24 | PowerPoint에서 Quartz로 출력한 PDF. 원본 PPTX와 대응하며 지도·사진·기술 표 포함 |
| [NASA GEOS-CF 발표](https://tempo.si.edu/presentations/August2024/Oral/D1_1610_Knowland_GEOS-CF_eDAA.pdf) | 10 | PowerPoint/Quartz 발행, 사진·지도·다중 차트·표와 설명문 혼합 |
| [NASA Eclipse Essentials](https://science.nasa.gov/resource/total-solar-eclipse-training/) | 47 | Google/Quartz 발행, 사진 위 텍스트와 도형 패널. 한 행에 다섯 제목·설명 패널 |
| [CERN LHCC 2024 포스터](https://indico.cern.ch/event/1474681/contributions/6219670/attachments/2967301/5220954/LHCC_2024_print.pdf) | 1 | 제목 메타데이터가 `LHCC_2024.pptx`인 실제 포스터 PDF. 2383×3370pt, 작은 글자·연결선·검사 사진·중첩 도식 |
| [NIST/NBS Research Information Center Handbook](https://nvlpubs.nist.gov/nistpubs/Legacy/IR/nbsir86-3394.pdf) | 74 | 오래된 스캔과 기존 OCR 층 혼합. 선택한 원본 스캔 쪽은 강제 OCR로 별도 검사 |
| [KDI 경제전망 2024 상반기](https://www.kdi.re.kr/research/economy?pub_no=18331) | 181 | Hancom PDF, 한글 작은 글꼴·표·통계 그래프, 벡터 경로 구간 합계 825,782개 |

이는 검색·확보한 코퍼스 안에서 확인한 복잡도이며, 웹 전체에서 절대적으로 가장 복잡한
PDF라는 주장은 아닙니다. 경로 구간 수는 파일의 벡터 복잡도 지표이지 모두 표 탐지에
사용됐다는 뜻은 아닙니다. 처리 한도를 넘는 도식은 본문을 유지하며 표 탐지에서 제외할 수 있습니다.

TEMPO의 [공식 발표 목록](https://tempo.si.edu/presentations.html)이 같은 발표의 PPTX와 PDF를
함께 제공합니다. PPTX는 24개 슬라이드, 표 5개, 그림 개체 41개, 일반 도형 82개,
미디어 36개 중 EMF 3개, OLE 개체 2개를 포함합니다. PDF도 24쪽이고 `Creator=PowerPoint`,
제목이 원본 `.pptx` 이름입니다. PPTX를 새로 만든 뒤 변환한 입력으로 대체하지 않았습니다.
PPTX 애니메이션 타이밍은 PDF에서 동작하는 기능이 아니므로 정적 내보내기에 대해 검사했습니다.

CERN ATLAS의 다른 검색 후보는 PDF 대신 HTML 응답을 반환해 제외했고, 이를 파싱 성공이나
통과 사례로 계산하지 않았습니다. 원본 다운로드 결과와 SHA-256은 아래 자료에 남겼습니다.

## 전체 원본의 CPU·메모리 측정

각 원본을 새 프로세스에서 **2회**, 프로세스 affinity를 **CPU 한 코어**에 고정해 실행했습니다.
OCR 스레드도 1개이며 GPU·외부 인식 API를 쓰지 않았습니다. 문서별 프로세스 트리에
512MiB와 180초를 적용했습니다. 합계 **1,412쪽 실행이 모두 완료**됐고 706쪽 모두에서
반복 간 본문 SHA-256이 일치했습니다. 이것은 일관성과 자원 한도 검증이며 정확도 보증은 아닙니다.

| 원본 | 전체 처리 중앙값 | 두 실행 중 최대 트리 RSS |
| --- | ---: | ---: |
| IPCC 186쪽 | 2.98초 | 116.21MiB |
| 삼성전자 한글 83쪽 | 16.90초 | 200.44MiB |
| 영란은행 100쪽 | 11.34초 | 179.82MiB |
| TEMPO 발표 24쪽 | 33.54초 | 216.90MiB |
| NASA GEOS-CF 10쪽 | 13.72초 | 202.85MiB |
| NASA 일식 47쪽 | 39.55초 | 165.66MiB |
| CERN 대형 포스터 1쪽 | 0.050초 | 51.66MiB |
| NIST 스캔·OCR 층 혼합 74쪽 | 75.93초 | 148.30MiB |
| KDI 181쪽 | 8.06초 | 210.03MiB |

열기·파싱·표 탐지·필요한 OCR과 결과 구성을 포함하고, import·다운로드·인벤토리·파일
내보내기는 제외했습니다. RSS는 자식 OCR을 포함해 10ms마다 합산하므로 공유 메모리가
중복 계산되거나 짧은 피크를 놓칠 수 있습니다. 전용 장비 측정이 아니며 KDI 두 실행은
4.05초와 12.06초로 변동했습니다. 반복이 두 번뿐이므로 일반적인 속도 개선율이나
분위수 지연을 주장하지 않습니다. 네이티브 본문이 많은 문서는 기본 자동 모드에서
그 텍스트 층을 사용하며 모든 쪽을 강제로 OCR한 성능이 아닙니다.

## 정확도와 읽기 순서

- **원본 렌더링의 수동 참조:** 9개 PDF에서 선택한 10개 쪽/영역을 검사해 9개 통과.
  지도 패널·표 숫자·하이퍼링크 목록·발표 패널·포스터 구역 순서·한국어 목록을 포함합니다.
  선택한 문구와 셀만 검증했으며 전체 706쪽의 문장을 전사한 정답은 없습니다.
- **PPTX 표 대조:** 시각적 행·열 구조는 5/5, 정규화한 셀 문자열은 **222/230** 일치.
  표 전체의 모든 셀이 맞은 것은 **1/5**입니다. 7쪽의 마지막 PPTX 행은 PDF에서 표 밖의
  주석으로 배치돼 있어, 보이는 9×4 그리드와 주석 보존을 나눠 검사했습니다. 정규화는
  Unicode NFKC와 공백 제거이며 대소문자·숫자·문장부호는 임의로 고치지 않았습니다.
- **PPTX 일반 도형 문단:** 147개 중 네이티브 추출 127개, 자동 OCR 포함 126개에서
  전체 문단이 연속 문자열로 확인됐습니다. 숨김·내보내기·줄 분할의 영향도 있으므로
  이 비율을 문자 정확도나 실제 누락률로 환산하지 않습니다. 자동 모드에서 긴 원본
  문단에 다른 요소가 끼는 사례가 있어 추가 확인이 필요합니다.
- **좌표 검사:** 비정상 수치·면적의 블록은 0개였습니다. 다만 NIST 39·51·60·72쪽의
  블록 하나씩은 쪽 위쪽 경계를 벗어납니다. 기존 OCR 층의 글자 상자에서 재현됐으며
  올바른 경계 좌표로 판정하지 않았습니다.

수동 전사 중 NASA 패널에 원본에 없는 구절을 더 적었던 오류는, 확대 및 독립 Poppler
렌더링으로 확인해 참조에서 제거했습니다. 영란은행·CERN의 몇몇 표기 전사도 원본과
맞춰 정정했습니다. 수정 이력은 참조 파일에 있고, NIST의 실제 오독을 제거하거나
기대 문구를 인식 결과에 맞춰 바꾸지는 않았습니다.

## 실제 결함 수정

1. **슬라이드 제목과 표 분리:** TEMPO 19쪽의 큰 제목 띠가 첫 행으로 포함돼 31행이던
   결과를 원본의 30행으로 복원했습니다. 제목 셀 크기와 글자 크기가 작은 본문 그리드와
   현저히 다를 때만 분리하며, 본문과 단어 API에 제목을 보존합니다.
2. **Unicode 하이픈 별칭:** Quartz의 한 글자 매핑이 하이픈·soft hyphen·U+2010으로
   확장된 경우를 확인했습니다. 인접한 서로 다른 별칭의 사각형이 사실상 동일할 때만
   하나로 읽습니다. 좌표가 다른 연속 하이픈과 수학적 마이너스를 통합하지 않습니다.
3. **네이티브 패널 순서:** NASA 일식 17쪽의 여러 열이 같은 줄로 합쳐지던 문제를
   반복되는 채워진 닫힌 도형과 제목 상자의 배치로 분리했습니다. 각 제목과 그 설명을
   완료한 다음 다음 패널로 이동하며, 단어 API도 같은 캐시를 사용합니다. OCR이나
   본문 문자열에 지정한 정답은 필요하지 않습니다.
4. **수평 괘선 표:** 삼성전자 62쪽의 온실가스·에너지 표를 실제 가로선과 반복되는
   짧은 셀 정렬로 복원했습니다. 비어 있는 연도 열·병합 셀의 배치가 충분히 확인되지
   않는 나머지 영역은 잘못된 셀을 만들지 않고 본문으로 유지합니다.
5. **사진 OCR:** 큰 연속 잉크 띠와 높은 점유율을 가진 사진·도표를 단일 문단 PSM 6에
   강제하지 않고 자동 배치 PSM 3으로 넘깁니다. TEMPO 사진 쪽에서 질감이 대량의
   문자로 바뀌는 현상이 줄었으며 제목·보이는 로고·꼬리말은 유지됐습니다. 사진 속의
   모든 문자나 허구 문자의 완전 제거를 보장하지 않습니다.

새 검증은 해시가 고정된 원본 PDF를 직접 여는 회귀 테스트 7개입니다. 전체 기존 회귀
테스트는 **423개 통과**, 순수 Python의 관련 검사 44개 통과·C 전용 1개 제외,
대체 pypdfium2 엔진의 관련 검사 45개가 통과했습니다. 문법·미정의 이름 검사와
`git diff --check`도 통과했습니다. 새 런타임 의존성이나 GPU 요구 사항은 추가하지 않았습니다.

## 남은 실패와 다음 검증 대상

- NIST 41쪽 강제 OCR에서 `Access`를 `Aecess`로 읽습니다. 신뢰도는 약 92이며,
  PSM 3과 6 모두 같은 오독입니다. 이 때문에 해당 수동 참조는 실패입니다.
- TEMPO의 실제 표에 `Optical → OpFcal`, `Description → DescripFon` 같은 글꼴
  Unicode 매핑 오독이 있습니다. 같은 글자가 화면에서는 정상으로 보입니다.
  단순 사전 치환이나 원본 PPTX의 정답을 런타임에 넣어 덮어쓰지 않았습니다.
- 자동 OCR에서 원본 네이티브 문단 사이로 다른 그림 요소가 끼어드는 순서, NIST의
  경계 밖 좌표, 빈 연도 열과 병합 셀의 완전한 구조 복원은 추가 작업이 필요합니다.
- 차트의 데이터 의미·연결선의 의미·표현식의 수학적 정확성까지 독해한 것은 아닙니다.
  복잡한 그림을 텍스트로 모두 복원했다고 주장하지 않습니다.

## 재현과 자료

원본의 다운로드 URL·SHA-256·메타데이터·구조와 코드 해시를 함께 저장했습니다.
원본 PDF/PPTX는 `.venv/web-real-corpus`의 로컬 캐시에 있으며 저장소에 재배포하지 않습니다.
`benchmarks/web_corpus.py --download`는 고정된 공식 URL만 받으며 실행 중 OCR 모델을
다운로드하지 않습니다. 인벤토리의 클리핑 API 실패값 -1은 확인 불가로 구분합니다.

- [원본 목록](web-real-corpus.json), [다운로드 기록](web-real-downloads.json), [실제 구조 인벤토리](web-real-inventory.json)
- [전체 반복 실행 원자료](web-real-benchmark-after.json), [요약](web-real-summary.json), [초기 1회 측정](web-real-benchmark.json)
- [수동 참조](web-real-reference-cases.json), [수동 검사 결과](web-real-manual.json)
- [PPTX 네이티브 대조](web-real-quality-after.json), [자동 OCR 대조](web-real-quality-auto.json), [초기 대조](web-real-quality-before.json)
- [잔여 NIST 오독 탐색](web-real-residual-probes.json)

```powershell
python benchmarks/web_corpus.py --download
python benchmarks/web_corpus.py --inspect --output docs/web-real-inventory.json
python benchmarks/web_corpus.py --benchmark --repeats 2 --output docs/web-real-benchmark-after.json
python benchmarks/web_quality.py --manual --output docs/web-real-manual.json
python benchmarks/web_quality.py --output docs/web-real-quality-after.json
python benchmarks/web_quality.py --ocr auto --output docs/web-real-quality-auto.json
python -m pytest -q tests/test_web_real.py
```

`--download` 없이 라이브러리 자체가 원본이나 모델을 찾으러 네트워크에 접속하지 않습니다.
전체 파싱 완료·반복 일관성·선택 영역의 정확도를 구분한 상태로, 확인된 실패를 계속 추적합니다.
