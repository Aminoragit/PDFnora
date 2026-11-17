# pip 설치와 기본 OCR 검증

0.5.0은 pip 설치만으로 한국어·영어 OCR을 제공합니다. Tesseract 실행 파일 설치,
PATH 설정, 언어 모델 다운로드 명령은 필요 없습니다.

```bash
python -m pip install "git+https://github.com/sailingstone-io/sailing_pdf.git@main"
```

```python
import sailing_pdf

result = sailing_pdf.extract("scan.pdf")
print(result.markdown)
```

## 설치 구성

| 구성 | 설치 방식 |
| --- | --- |
| Tesseract 5.5.3·Leptonica 1.87.0 | 필수 의존성 `tesserocr==2.12.0`의 사전 빌드 wheel을 pip가 설치 |
| 한국어·영어 모델 | 공식 tessdata_fast 원본 두 파일을 sailing_pdf wheel·sdist에 포함, 합계 5,790,503바이트 |
| 기본 언어 | API와 CLI 모두 `kor+eng` |
| 인식 실행 | 별도 Python 프로세스, CPU 한 스레드, 기존 시간·픽셀 한도 적용 |
| 실행 중 네트워크 | 사용하지 않음 |

파일 해시와 출처는 [모델 NOTICE](../sailing_pdf/tessdata/NOTICE), 라이선스는
[제3자 고지](../THIRD_PARTY_NOTICES.md)에 있습니다. 지원 플랫폼은
[설치 안내](guide.md#설치)를 참고하세요. macOS는 의존성 wheel 제공 여부를
확인했으며 아래 로컬 실행 검증에는 포함하지 않았습니다.

## 새 환경에서 직접 확인한 항목

2026-10-28, 기존 패키지를 상속하지 않는 새 가상환경에 설치했습니다. Windows는
wheel, Linux는 sdist에서 설치했고, 필요한 Python 의존성은 pip가 함께 설치했습니다.
Linux에는 시스템 Tesseract와 C 컴파일러가 없었습니다.

인식할 때 `PATH=""`, 잘못된 `TESSDATA_PREFIX`를 적용하고, `sitecustomize`로
소켓 연결을 차단했습니다. 테스트 코드가 저장소 대신 설치한 `site-packages`를
불러오는지도 확인했습니다. 한국어·영어가 함께 들어 있는 이미지 PDF 한 쪽에
`extract()`와 `extract(..., isolated=True)`를 각각 실행했습니다.

| 항목 | Windows 11 x64 · Python 3.12.10 | Linux x64 / WSL2 · Python 3.12.3 |
| --- | --- | --- |
| pip가 OCR 런타임 설치 | 통과 | 통과 |
| 두 모델의 원본 SHA-256·크기 | 일치 | 일치 |
| PATH·외부 모델 경로 없이 인식 | 통과 | 통과 |
| 네트워크 연결 차단 상태 인식 | 통과 | 통과 |
| 한글·영문 결과 | `한국어 문서 인식 English OCR 12345` | 동일 |
| 격리 처리와 일반 처리 본문 | 일치 | 일치 |
| PDF 파서 프로세스의 tesserocr import | 없음 | 없음 |

[설치·실문서 검증 원자료](pip-ocr-validation.json).

## 정확도와 비용

Windows x64·Python 3.15에서 29개 합성 PDF를 각각 새 프로세스로 3회 처리했습니다.
**87회 모두 본문 일치**, 읽기 순서 932개 항목 및 좌표 배치 81개 사례를 통과했습니다.
단어 공백·대소문자·문장부호를 비교하며 줄바꿈·연속 공백을 정규화합니다.
정답을 아는 합성 입력의 결과이며 임의 문서의 무오류를 보장하지 않습니다.

| 합성 입력 · 각 1쪽 | 0.4.2 외부 실행 파일 | 0.5.0 pip OCR | 0.5.0 최대 트리 RSS |
| --- | ---: | ---: | ---: |
| 영문 1단 | 0.528초 | 0.646초 | 128.7 MiB |
| 영문 3단 | 0.964초 | 1.083초 | 132.1 MiB |
| 한글 1단 | 1.129초 | 1.498초 | 145.3 MiB |
| 한글 2단 | 1.871초 | 2.349초 | 148.6 MiB |

각 3회 중앙값입니다. import를 제외하고 렌더링·인식 프로세스 시작·보정·읽기 순서
처리를 포함합니다. 두 버전은 같은 모델을 사용하며 Tesseract는 각각 5.4.0과
5.5.3입니다. pip OCR은 Python 작업 프로세스의 시작·메모리 비용이 추가됩니다.
원자료: [0.4.2](self-audit-0.4.2.json), [0.5.0](self-audit-0.5.0.json).

새 런타임에서 다시 발생한 한글 표 라벨과 타자기 글자 오독도 원래 픽셀로
재검사했습니다. 한국어 셀의 약한 영문 모양 후보에는 강한 신뢰도 상승을 요구하고,
작은 신뢰도 상승으로 영문을 고칠 때는 두 보간 방식의 인식 결과가 일치해야 합니다.
추가 이미지도 기존 64프레임·픽셀·시간 한도에 포함합니다. 실제 국토연구원 표의
10행×3열 및 NBSIR 73-218 대상 문단은 참조와 일치합니다. 기본 언어 `kor+eng`로
설치된 wheel에서 각 문서의 PDF 7쪽 한 쪽씩을 3회 재검사한 결과와 시간은
[원자료](pip-ocr-validation.json)의 `real_documents`에 있습니다.

전체 자동 테스트는 Windows에서 **242개 통과**, Linux에서 **238개 통과·4개 건너뜀**입니다.
Linux의 건너뛴 검사는 C 코어 전용이며, OCR 검사는 모두 실행했습니다.
wheel과 sdist의 두 모델·라이선스·NOTICE 포함 및 `twine check --strict`도 확인했습니다.

외부 실행 파일·다른 언어를 지정하는 고급 옵션과 실패 시 진단은
[OCR·격리 안내](ocr-and-isolation.md)에 있습니다.
