# 소량 공식 원본 검증: 전체 XFA의 미추출 상태 전달

차트 외의 미완료 입력을 확인하기 위해 [캐나다 정부의 IMM 5257 배포 페이지](https://www.canada.ca/en/immigration-refugees-citizenship/services/application/application-forms-guides/imm5257.html)에서
[실제 PDF](https://www.canada.ca/content/dam/ircc/documents/pdf/english/kits/forms/imm5257/01-09-2023/imm5257e.pdf)를
추가했습니다. 배포 페이지는 해당 파일을 Acrobat Reader에서 열도록 안내합니다.
PDF는 수정·변환하지 않았고, 더미 PDF를 정확도 입력으로 만들지 않았습니다.

## 확인한 문제

PDFium에서 실제 파일은 전체 XFA 유형 2, XFA 패킷 10개로 확인됐습니다.
정적 PDF 페이지는 한 쪽이며, 독립 Poppler 렌더에는 안내 화면만 보입니다.
독립적인 QA 메타데이터 조회에서는 카탈로그 `/NeedsRendering`도 참이었습니다.
아래 정적 화면을 실제 신청서 본문으로 볼 수 없습니다.

![변경하지 않은 공식 원본의 정적 대체 화면](assets/web-real-xfa-fallback-original.png)

수정 전에는 이 안내 화면 680자를 경고 없는 `single_column`으로 반환했습니다.
표가 없다는 반환도 실제 동적 서식에 표가 없는 것처럼 해석될 수 있었습니다.
일반 OCR은 렌더링되지 않은 XFA의 필드·페이지를 만들어 낼 수 없으며 같은 안내
화면을 다시 읽는 데 비용을 쓰게 됩니다.

## 변경

[PDFium의 공식 form-type API](https://pdfium.googlesource.com/pdfium/+/refs/heads/main/public/fpdf_formfill.h)는
전체 XFA 유형 2와 XFAF 유형 3을 구분합니다. 문서마다 작은 유형 조회를 한 번만
실행하고 결과를 재사용합니다. 새 경로는 XML 패킷을 읽거나 압축 해제하지 않고,
폼 환경·스크립트·XFA 레이아웃을 실행하지 않습니다. 런타임에 pypdf 의존성을 추가하지 않았습니다.

전체 XFA는 `kind='unsupported_xfa'`, 신뢰도 0과
`xfa_dynamic_content_not_extracted` 경고를 반환합니다. 정적 대체 화면의 텍스트와
단어·물리 좌표는 보존합니다. `ocr='force'`를 포함한 모든 OCR 설정에서 이 화면의
재인식은 생략합니다. 표 API도 빈 결과와 같은 경고를 반환하며 `strict=True`에서는
해당 경고로 예외를 냅니다. 네이티브 페이지/문서 분석, 작업자 결과, CLI JSON에도
진단이 전달됩니다. 반환 페이지 수는 XFA 레이아웃의 실제 페이지 수가 아닙니다.

IRS Form 1040 원본은 XFAF 유형 3·패킷 11개이며 정적 PDF 페이지가 있습니다.
이 파일과 일반 AcroForm·보고서의 추출은 그대로 유지합니다. XFAF의 동적 계산이나
필드 의미까지 검증한 것은 아닙니다. 일반 텍스트 출력은 경고를 전달하지 않으므로
완료 판단에는 JSON `diagnostics`를 확인해야 합니다. 네 언어 가이드에도 이를 명시했습니다.

## 선택 검증

먼저 원본 기반 **10개**로 OCR 세 설정, 표 API/추출 호출 순서, 엄격 표 모드,
공개 단어/JSON, 네이티브 분석, 유형 조회 재사용과 정적 서식 대조를 확인했습니다.
이때 여섯 사례가 텍스트 전용 네이티브 분석의 진단 누락으로 실패했습니다.
공개 PDFium 페이지와 경량 페이지의 문서 참조가 다른 것이 원인이었습니다.
첫 참조 보완이 실제 경량 필드와 맞지 않아 관련 여섯 사례가 다시 실패했고,
정확한 `_document` 참조로 바로잡은 뒤 집중 한 건으로 확인했습니다.

그 뒤 관련 원본 보강 **19개**가 모두 통과했습니다. 전체 문서·작업자/네이티브
문서 분석도 포함했으며, 이들 입력은 정적 한 쪽인 원본 한 개에 한정했습니다.
추가 CLI JSON 검사 한 건도 통과했습니다. 순수 Python·대체 pypdfium2에서 XFA
관련 **14개씩**, 기존 표 회귀 **18개**도 통과했습니다. 기존 생성 PDF는 회귀로만
사용하며 독립 정확도 자료로 세지 않습니다.

초기 실패·수정·보강·대체 엔진을 합친 pytest 실행은 **83사례**입니다.
300개 이하 정책에 따라 전체 스위트나 기존 712쪽 코퍼스는 재실행하지 않았습니다.

[변경 전](web-real-xfa-before.json)·[변경 후](web-real-xfa-after.json) 대조는
IMM 5257 1쪽, IRS 1040 1쪽, USCIS I-9 1쪽, IPCC 10쪽의 **4쪽씩**에 한정했습니다.
네 쪽 모두 텍스트 해시, 단어 전체 목록의 물리 좌표/순서 해시와 표 행렬이 정확히
같습니다. 목표 파일만 진단이 바뀌고 나머지 세 쪽은 진단도 그대로입니다.
다운로드된 원본의 SHA-256을 고정했고 검사 전후 파일이 변하지 않았는지도 확인했습니다.

## 자원 관측과 남은 범위

추가 원본은 1,365,471바이트입니다. 첫 urllib 다운로드는 읽기 시간 초과로 종료됐고,
그 작업이 끝난 것을 확인한 뒤 curl을 연결 10초·전체 30초·최대 8MB로 한 번만
다시 실행해 내려받았습니다. 원본의 크기·해시·URL은 [별도 목록](web-real-xfa-corpus.json)에 보존했습니다.

선택 네 쪽은 CPU 한 개·OCR 끔에서 변경 후 **0.019~0.122초**였으며,
추출 후 관측 RSS는 **34.43~50.13MiB**였습니다. 이는 피크 메모리가 아니며 작은
비독점 호스트 표본을 전체 처리 속도 개선율로 해석하지 않습니다. 유형 조회가 한
문서에서 한 번만 실행됨을 검사했고, 강제 OCR 설정에서도 OCR/XFA 실행 함수가
호출되면 실패하도록 해 불필요한 재인식을 확인했습니다.

이번 변경은 **XFA 본문 복원 기능을 구현한 것이 아닙니다**. 현재 엔진이 읽지 못한
본문을 읽었다고 표시하던 정확성 문제를 바로잡고 비용 낭비를 막았습니다. 실제 동적
필드·페이지·계산·스크립트 레이아웃은 여전히 미지원입니다. 다른 PDF의 복잡한 의미,
읽기 순서·가림·수식도 미완료이므로 전체 목표를 완료로 판정하지 않습니다.

## 증거

- [공식 원본·고정 해시](web-real-xfa-corpus.json)
- [변경 전 4쪽](web-real-xfa-before.json), [변경 후 4쪽](web-real-xfa-after.json)
- [관련 19개](web-real-xfa-related.txt), [CLI JSON](web-real-xfa-cli.txt)
- [순수 Python 14개](web-real-xfa-pure.txt), [대체 엔진 14개](web-real-xfa-pypdfium2.txt), [표 18개](web-real-xfa-tables.txt)
- [최종 코드·원본·증거 해시](web-real-validation-xfa.json)
