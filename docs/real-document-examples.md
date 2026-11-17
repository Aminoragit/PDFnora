# 실제 업무 PDF의 추출·읽기 순서·시간 검증

2026-10-28, sailing_pdf **0.4.2**, Windows x64·Python 3.15·Tesseract 5.4.0에서 다시 실행했습니다. 2026-11-12에 각 사례의 Markdown 출력(`assets/real/*.md`)과 README의 예시 출력을 현재 코드(0.5.0 이후, W-9 양식 순서·OCR 표 병합 셀 수정 포함)로 다시 만들었습니다. 아래 시간과 `results.json`은 0.4.2 측정입니다. 합성 문서 대신 공개된 한글 통계 보고서, 업무 양식, 오래된 타자기 스캔을 사용했습니다. [측정·출력·좌표 JSON](assets/real/results.json)에는 모든 실행 시간과 출력 해시, 선택 쪽의 전체 추출 블록을 보관합니다. [한글 라벨·타자기 오독 수정](ocr-label-repair.md), [이전 구조·순서 수정](real-document-fixes.md)과 각 버전 원자료도 제공합니다.

## 문서와 이용 조건

| 문서 | 실제 업무에서의 특이점 | PDF 쪽 수·이용 근거 |
| --- | --- | --- |
| 국토연구원, 「2025년 5월 부동산시장 소비자 심리조사」, 2025-06-17 | 한 PDF 쪽에 인쇄 두 면, 작은 한글·영문 괄호·번호 제목·각주·음영/점선/병합 표·지도 | **13쪽**. 원본 1쪽의 공공누리 출처표시 조건. [원본·조건](https://www.krihs.re.kr/boardDownload.es?bid=0054&list_no=397693&seq=2) |
| U.S. Internal Revenue Service, Form W-9, Rev. March 2024 | 입력 칸·체크박스·서명란, 세로 안내 문구, 2단 설명, 본문 속 조건표 | **6쪽**. 연방정부 저작물, 출처 표시. [원본](https://www.irs.gov/pub/irs-pdf/fw9.pdf) · [이용 조건](https://www.irs.gov/about-irs/use-of-content-from-irsgov) |
| Lynn G. Llewellyn and P. Clare Peiser, *NEPA and the Environmental Movement: A Brief History*, NBSIR 73-218, National Bureau of Standards, 1973 | 누런 종이·타자기·기울어진 행·넓은 문장 간격·불완전한 기존 OCR 텍스트 층 | **46쪽**. Republished courtesy of the National Institute of Standards and Technology. [원본](https://nvlpubs.nist.gov/nistpubs/Legacy/IR/nbsir73-218.pdf) · [NIST Technical Series 이용 조건](https://www.nist.gov/open/license) |

저장소에는 원본 PDF 전체를 넣지 않고 부분 렌더링과 추출 결과를 넣습니다. 2026-10-28에 원본 일부를 자르고 순서·좌표를 덧그렸습니다. 기관이 sailing_pdf를 승인·후원한다는 의미는 아닙니다. [파일 해시·출처 manifest](real-document-cases.json).

## 처리 시간과 범위

**각 3회, 새 Python 프로세스에서 측정한 경과 시간의 중앙값**입니다. import 이후 타이머를 시작해 PDF 열기부터 지정한 쪽 추출·닫기까지 포함합니다. OCR은 내부 렌더링, Tesseract 실행·보정, THR을 포함합니다. 다운로드·해시 검사·README 이미지 렌더링·파일 저장은 제외합니다. 격리 API는 이 측정에 사용하지 않았습니다. 운영체제 파일 캐시를 지우지는 않았습니다.

| 문서·작업 | 처리한 범위 | 총시간 | 처리한 1쪽당 평균 |
| --- | --- | ---: | ---: |
| 국토연구원 · 기본 자동 추출 | **전체 13쪽** | **1.055초** | **0.081초** |
| W-9 · 기본 자동 추출 | **전체 6쪽** | **0.084초** | **0.014초** |
| NBSIR 73-218 · 기본 자동 추출 | **전체 46쪽** | **2.608초** | **0.057초** |
| 국토연구원 · 본문 발췌용 기본 추출 | **PDF 7쪽 한 쪽** | **0.023초** | **0.023초** |
| 국토연구원 · 열린 테두리 표 복구 | **PDF 1쪽 한 쪽** | **0.046초** | **0.046초** |
| 국토연구원 · 병합 표 발췌용 기본 추출 | **PDF 1쪽 한 쪽** | **0.045초** | **0.045초** |
| 국토연구원 · 읽기 경로용 기본 추출 | **PDF 7쪽 한 쪽** | **0.020초** | **0.020초** |
| 국토연구원 · 강제 OCR+THR | **PDF 7쪽 한 쪽** | **2.616초** | **2.616초** |
| 국토연구원 · OCR 표 라벨 발췌 | **PDF 7쪽 한 쪽** | **2.651초** | **2.651초** |
| W-9 · 양식 기본 추출 | **PDF 1쪽 한 쪽** | **0.030초** | **0.030초** |
| W-9 · 강제 OCR+THR | **PDF 2쪽 한 쪽** | **4.435초** | **4.435초** |
| NBSIR 73-218 · 강제 OCR+THR | **PDF 7쪽 한 쪽** | **1.675초** | **1.675초** |
| NBSIR 73-218 · 타자기 오독 문단 발췌 | **PDF 7쪽 한 쪽** | **1.600초** | **1.600초** |

1쪽 시험은 그 쪽 전체를 추출한 시간이며 이미지에 보이는 작은 영역만 인식한 시간이 아닙니다. NBS 문서의 기본 추출은 기존 텍스트 층을 우선하고, 필요할 때 자동 OCR을 실행합니다. **46쪽을 모두 새로 OCR한 수치가 아닙니다.** 강제 OCR은 `ocr="force"`로 기존 텍스트 층을 인식 입력에서 제외합니다. Tesseract CPU 1스레드, 기본 800만 픽셀 한도, `ocr_refine=True`를 사용했습니다.

## 읽기 순서 시각화

번호와 화살표는 사람이 예상한 순서를 손으로 그린 것이 아니라 **실제 출력 블록 배열의 순서**입니다. native 예시는 `paper-columnfix`, 강제 OCR 예시는 `thr-hierarchical-1` 전략입니다. 그림의 가독성을 위해 연속된 블록을 같은 열·번호 제목·leaf 경로 단위로 묶었습니다. 그룹의 `output_indices`, `reading_orders`, `zone_paths`, 원래 좌표와 본문을 JSON에서 확인할 수 있습니다. 원본에 인쇄된 페이지 번호 등 표시 영역 밖 블록은 그림에서 제외했습니다. 사람의 시선을 측정한 자료는 아닙니다.

| 한국어 native 추출: 1쪽 0.020초 | 한국어 OCR+THR: 1쪽 2.616초 |
| --- | --- |
| [![한글 기본 추출의 읽기 순서](assets/real/korean-order-path.png)](assets/real/korean-order-path.png) | [![한글 OCR·THR에서 표 전체를 다음 제목보다 먼저 출력하는 순서](assets/real/korean-thr-path.png)](assets/real/korean-thr-path.png) |

왼쪽의 조사 방법·표본수·표본추출방법·조사모집단·추정을 완료한 뒤, 오른쪽의 이어지는 문장·지수 단계·표·유의사항으로 이동합니다. 0.4.1은 **표 오른쪽 숫자 열이 유의사항 제목 뒤로 밀리던 오류**를, 0.4.2는 **머리글·등급 라벨의 오독과 점선 셀 경계**를 수정했습니다.

[W-9의 실제 OCR·THR 경로](assets/real/w9-thr-path.png)는 긴 왼쪽 열을 완료하고 오른쪽 `Foreign person` 설명과 `Backup Withholding` 절로 이동합니다. OCR의 글머리표·괄호 인식 오류는 원래 결과에 유지했습니다.

## 확인한 결과와 남은 오류

| 검사 | 결과·검증 범위 |
| --- | --- |
| 한국어 본문 발췌 | `6. 조사 방법`부터 `중개업소 2,338개소`까지 **표시한 영역 전체 일치**. 줄바꿈·연속 공백만 정규화 |
| 한국어 표 | PDF 1쪽 오른쪽의 **선택한 표 4행 × 4열 전체 일치**, 두 머리글의 `column_span=2` 확인. 다른 표의 완전성을 뜻하지 않음 |
| 타자기 스캔 문단 | PDF 7쪽 마지막 문단 **본문·문장부호 일치**. `torces → forces`, `equatio: → equation:`도 복원해 해당 두 번째 문단 전체 일치 |
| 문장 내부 순서 보정 | 타자기 글자의 낮은 잉크 높이와 넓은 문장 간격을 열 경계로 오인하던 문제를 수정. 실제 단어 폭으로 간격 기준을 보완해 `threefold: (1) to trace`가 한 행에 유지됨 |
| 한글 강제 OCR | `2,338`과 첫 `(Random Sampling)`을 복원하고, OCR 표 전체를 다음 제목보다 먼저 출력. 표의 **10행 × 3열 전체 행렬·머리글 병합 일치**. 본문의 잡음·띄어쓰기 등은 남음 |
| 음영 표 | PDF 1쪽 왼쪽 표 5개에서 빠지던 **30셀을 복구**, **5/5 전체 행렬 일치**. 가까운 저작권 안내 상자는 표 밖에 유지 |
| W-9 입력 양식 | TIN 본문·주석을 완료한 뒤 옆 입력 칸의 라벨을 출력하도록 개선. 의미 단위의 키·값 복원이나 완벽한 양식 읽기를 주장하지 않음 |
| 반복 안정성 | 전체 문서·선택 쪽 시험 **13개 작업 모두 3회 출력 해시 일치**. 안정성은 정확도와 다름 |

표본 문단과 선택한 표는 사람이 원본 렌더링을 보고 적은 참조 본문/행렬과 비교합니다. 참조는 `docs/real-document-cases.json`에만 있고 인식 함수에 전달하지 않습니다. 추출 문자열에 정답 치환을 하지 않습니다. 전체 문서에 대한 CER·완전 일치율을 계산한 시험은 아니므로 **실문서 100% 정확도**로 표시하지 않습니다.

한글 본문은 텍스트 층을 그대로 읽을 때와 작은 글자·혼합 문장·표를 픽셀만으로 인식할 때의 차이가 큽니다. 따라서 기본 모드가 활용할 수 있는 native 텍스트를 강제 OCR 결과로 대체하지는 않습니다.

## 원자료와 재현

- [실문서 전체 결과·모든 실행 시간·좌표](assets/real/results.json)
- [한국어 native 전문](assets/real/korean-order.md) · [한국어 OCR 전문](assets/real/korean-thr.md) · [W-9 OCR 전문](assets/real/w9-thr.md) · [NBS OCR 전문](assets/real/archive-scan.md)
- [0.4.2 합성 29개 × 3회 회귀](self-audit-0.4.2.json)
- [이전 0.4.1 회귀](self-audit-0.4.1.json)
- [이전 타자기 간격 수정 후 회귀](self-audit-real-gap-regression.json)

전체 자동 테스트 **227개**, 대체 pypdfium2 엔진의 OCR·보정·THR·표·격리 테스트 **123개**가 통과했습니다. 순수 Python은 같은 검사 중 **122개 통과·C 전용 1개 건너뜀**입니다.

```bash
python -m pip install -e ".[test]"
python tools/real_document_examples.py --download --tessdata-dir /path/to/tessdata
```

Tesseract와 `kor`·`eng` 데이터는 별도 설치합니다. 재현 스크립트는 `--download`가 있을 때만 원본 PDF를 내려받고 SHA-256을 확인합니다. 원본이 개정돼 해시가 다르면 시험을 멈춥니다. `--font`로 그림 주석용 한글 글꼴을 지정할 수 있습니다. 글꼴은 PDF 본문 인식에 전달하지 않습니다.
