# Linux 설치본의 내장 OCR·네이티브 경로 검증

완료 작업: OCR-01(허용 환경의 내장 실제 인식), PKG-05(설치 후 오프라인 한글/영문 동작).
부분 근거: OCR-02·ENG-04·ISO-01/04·CORE-01/04/05·PKG-02/03/04/06.
전체 제품 완료나 모든 OS/ABI의 성공을 뜻하지 않는다.

## 실행 환경

Windows 호스트의 tesserocr DLL 차단 정책을 변경하지 않았다. 이미 설치된 Docker의
별도 Linux x64 컨테이너에서 현재 소스를 wheel로 만들어 설치했다.

- 이미지: `python:3.12-slim`, ID
  `sha256:a6e34c598f2467ed0e9a8d349809fcd8b5c603269512df273a0bb1784edc11b1`.
- Python 3.12.15, Pillow 12.3.0, pypdfium2 5.14.0, tesserocr 2.12.0.
- 내장 라이브러리: Tesseract 5.5.3·Leptonica 1.87.0.
- 검증 컨테이너: `--network none`, 메모리 512MiB·CPU 1개·프로세스 64개 제한.
  Python CPU affinity도 1개다. 컨테이너 메모리 제한을 라이브러리의 POSIX 합계
  메모리 제한 구현으로 세지 않는다.
- 준비 단계의 패키지/컴파일러 다운로드는 허용했다. 설치 자체가 오프라인이었다고
  주장하지 않는다. OCR·네이티브·프로세스 검증은 별도의 네트워크 비활성 컨테이너다.

## 내장 실제 인식

컴파일러가 없는 환경의 순수 Python 레이아웃·pypdfium2 엔진 설치본으로 수행했다.
소스 경로를 import하지 않고 `/work/site/sailing_pdf`를 사용했다. 외부 `tesseract`
실행 파일이 없음을 확인하고 `_tesseract.py` 자식과 동봉 모델만 사용했다.

| 실제 원본 | 선택 쪽/모드 | 결과 |
|---|---|---|
| NIST Handbook | 41쪽, force·eng·보정 끔, 1프레임 | 내장 모델 코드 0, 본문/TSV 확보, `journals` 확인 |
| KDI 전망 | 113쪽, force·kor+eng·보정 끔, 1프레임 | 내장 모델 코드 0, 한글 본문/TSV 확보, `소비자물가` 확인 |

실제 인식은 **2배치·2프레임**이다. 모델 해시:

- eng: `7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2`.
- kor: `6b85e11d9bbf07863b97b3523b1b112844c43e713df8b66418a081fd1060b3b2`.

각 단발 열기·추출·인식은 약 1.598초·2.098초다. 입력/동봉 모델 해시를 대조했다.
영어의 `Aecess`·`ecard`, 한글의 공백/기호 오독이 남아 **정확도 완료 검사가 아니다**.
OCR-03/06 등은 미완료다. [설치 준비](linux-ocr-install-prepare.json),
[실제 결과](linux-ocr-install-results.json), [런타임/바이너리](linux-ocr-native-runtime.json).

## Linux 계약 네 가지

[설치본 계약 검사](linux-installed-contracts.json)는 새 OCR 없이 확인했다.

1. KDI 113쪽 네이티브 공개 추출: 기존 한글 본문 참조·단어 151개 일치.
2. IRCC 1쪽: 직접/격리 결과 객체 전체 일치, XFA 미지원 진단 보존. 동적 본문이 아닌
   정적 안내 화면이다.
3. 실제 POSIX 자식/손자: 1초 제한에서 종료. 반환 약 1.002초, `/proc`에서 손자 실행이
   남지 않음을 확인. 다른 실패/취소/OS 전체 조합의 성공은 아니다.
4. 주소 공간 64MiB 제한의 자식에서 256MiB 할당 거부. 프로세스별 한도이며 전체
   트리 합계 제한이 아니다.

계약 검사의 실제 페이지 추출은 3회(KDI 1·IRCC 직접/격리 2), 프로세스 경계는 2종이다.

## 실제 C 확장 빌드

같은 이미지의 별도 일회성 빌드 컨테이너에 GCC를 설치해 현재 `_native.c`를 컴파일했다.
설치본과 결과를 컴파일러 없는 경로와 분리했다.

- 확장 포함 wheel은 `cp310-abi3-linux_x86_64`다.
- 네트워크를 끈 새 컨테이너에서 `native_core=True`와 별도 설치 경로를 확인했다.
- KDI 113쪽 본문·단어 151개, TEMPO 23쪽 텍스트/표/셀/좌표/진단 전체가 기존 실제
  참조와 일치했다. worker 참조의 쪽 번호 정규화 23→1만 동일 적용했다.
- 실제 페이지 추출 2회·새 OCR 0회. C/Python 전체 경로·플랫폼으로 일반화하지 않는다.
  [컴파일러·소스·wheel](linux-native-build.json), [실행 바이너리·결과](linux-native-installed-results.json).

## wheel 태그 수정

컴파일러가 없어 선택 C 확장이 만들어지지 않아도 기존 설정은
`cp310-abi3-linux_x86_64` wheel을 생성했다. 구성은 Python 모듈과 언어 데이터뿐인데
Python ABI·플랫폼 제약이 불필요하게 남는 문제였다.

`setup.py`의 wheel 명령이 빌드 후 실제 C 확장을 확인한다. 확장도 내장 엔진도 없으면
`py3-none-any`, 내장 엔진만 있으면 플랫폼별 `py3-none`, C 확장이 있으면 기존 ABI
정책을 따른다. 실패한 선택 C 빌드를 성공한 확장으로 표시하지 않는다.

컴파일러 없는 경로를 한 번 재빌드해 `py3-none-any`·`Root-Is-Purelib: true`를 확인했다.
이전 OCR 설치본과 수정 wheel의 패키지 내부 **105개 멤버가 바이트 단위로 같아** 인식을
반복하지 않고 근거를 재사용했다. C 빌드 한 번에서 abi3 태그와 확장 포함도 확인했다.
내장 엔진만 포함된 경로는 정적 검토뿐이며 실행 검증으로 세지 않는다.
[태그·내용 대조](linux-wheel-fallback-tag.json).

## 소스 배포본 확인

현재 `MANIFEST.in`을 적용해 소스 배포본을 한 번 만들고 C 소스·새 모듈·언어 모델·
LICENSE/NOTICE와 모델 출처를 현재 파일 해시로 대조했다. 플랫폼 바이너리는 포함되지
않았다. 별도 `sdist` 모드는 소스 배포본에 필요한 README·검사·도구·매니페스트도 복사한다.
처음 wheel 전용 준비에서는 `MANIFEST.in`을 복사하지 않았으나 wheel의 105개 패키지
멤버와 라이선스는 확인했다. 이 누락을 원래 wheel 실행의 숨은 검증 근거로 보충하지 않는다.

그 소스 배포본에서 컴파일러 없이 `py3-none-any` wheel을 만들었다. 최초 변환 시도는
읽기 전용 컨테이너의 `/root/.cache`에 pip가 쓰려고 해 실패했다. `--no-cache-dir`로
실패한 변환 단계만 네트워크 없이 재개했다. 소스 배포본 생성과 실제 OCR을 반복하지
않았다. 재생성 wheel의 패키지 멤버도 기존 fallback과 같다.
[소스 배포본 구성](linux-sdist-inventory.json), [변환 기록](linux-sdist-build.json).

## 실행 범위와 남은 작업

실제 OCR **2배치·2프레임**, 실제 페이지 추출 합계 **7회**다. 패키지 빌드는 기존 문제
관측·태그 수정 후 fallback·C 빌드·sdist 변환 각 1회의 성공 4회다. sdist 변환의 도구
설정 실패 1회는 별도 기록했다. 소스 배포본 생성은 1회다. 전체 스위트·전체 원본·전체 ABI
조합은 실행하지 않았다. 새 PDF 다운로드·더미 PDF는 없다.

도구: [linux_install_probe.py](../benchmarks/linux_install_probe.py). 준비·실제 OCR·계약·
C 빌드·C 선택 검증을 분리했다. 완료한 컨테이너는 `--rm`으로 종료했다.

Windows DLL 정책 차단, macOS/arm64/다른 Python, 내장 PDFium과 C의 전체 조합,
손상/취소/충돌 정리, POSIX 합계 메모리·일반 정확도/성능은 미완료다. 오프라인 완료는
설치 후 선택 한글/영문 내장 OCR 실행의 근거이며 모든 문서의 정확도 완성이 아니다.
