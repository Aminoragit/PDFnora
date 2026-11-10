# 실제 OCR 재검사 영역의 임시 이미지 수명 — 2026-10-31

단어·영역·문맥 재검사가 OCR 호출 동안 불필요한 임시 이미지 버퍼를 보유하던
문제를 수정했다. 이는 자원 수명 개선이다. 실제 OCR 모델의 정확도, 전체 PDF의
읽기 순서, 처리량 또는 프로세스 최고 메모리 개선을 입증한 결과는 아니다.

원본은 [Harvard/CfA TEMPO 공개 PDF](https://www.cfa.harvard.edu/atmosphere/publications/KChance-AQAST-17jun2014.pdf)의
17쪽이다. 대응 PPTX를 확보한 기존 원본이며 PDF를 새로 만들거나 변형하지 않았다.
SHA-256은 `628567964c4cec8c36fc1fe2a9d10de6321b9a7dbaffd9563bdea7a03caccee7`이다.
72 dpi로 렌더링한 실제 회색조 픽셀과 네이티브 문자·좌표를 사용했다.
선택한 실제 줄은 `*Aerosol OpFcal Depth`다. `OpFcal`의 신뢰도만 60으로
통제하여 하나의 재검사 후보를 선택했다. 문맥 확인에는 `Optical` 제안을 주입하되
OCR 응답을 비워 두어 제안이 무근거로 적용되지 않게 했다. 모델 프로세스는 실행하지 않았다.

설치된 Pillow 12.3의 `Image.Image.__exit__()`는 `pass`다. 따라서 메모리 이미지에
`with image.crop(...)`를 사용해도 픽셀 버퍼가 명시적으로 닫히지 않는다.
기존 코드의 마지막 `crop`, `high` 또는 `resized` 지역 변수는 TIFF 생성과
OCR 실행 중에도 이미지를 참조했다. 영역 재검사의 이진화 `ink`도 같은 문제를 가졌다.

`_ocr_refine.refine_words`, `_ocr_regions.refine_regions`,
`_ocr_regions._context_retries`에서 소유한 crop·resize·point 결과에
`contextlib.closing`을 사용했다. 최종 TIFF 프레임은 인식 중에 열려 있고 기존
`finally`에서 닫힌다. 호출자가 제공한 원본 이미지의 수명은 그대로 유지한다.
이미지 처리 연산·보간 방식·인식 판단 조건은 변경하지 않았다.

검사는 실행 전에 네 가지로 한정했다. 먼저 단어 경로 한 건으로 실제 결함을 재현한
후 수정했고, 수정된 서로 다른 경로와 예외 정리를 확인했다.

| 경우 | 수정 후 확인 |
|---|---|
| 단어 재검사 | crop·확대 버퍼가 OCR 호출 전에 닫힘, 최종 1프레임은 호출 중 유효 |
| 영역 재검사 | 탐색용 crop·이진화와 두 보간용 crop·확대 버퍼가 호출 전에 닫힘 |
| 문맥 확인 | 두 보간의 임시 버퍼가 호출 전에 닫힘, 최종 2프레임은 호출 중 유효 |
| 문맥 확인의 OCR 시간 초과 | 시간 초과 경고와 함께 모든 최종 프레임이 닫힘 |

네 경우 모두 호출 후 최종 프레임의 닫힘, 원본 픽셀 보존, 원래 단어·좌표 보존을
확인했다. 추적 목록이 이미지 객체를 계속 참조하므로 가비지 수집에 의존한 통과가 아니다.
빈 OCR 응답을 사용했으므로 성공적인 문자 교정의 정확도 검사는 아니다.

실제 실행은 **5건: 수정 전 결함 재현 1건 실패, 수정 후 선택 4건 통과, skip 0건**이다.
전체 스위트·전체 코퍼스·추가 실제 OCR은 실행하지 않았다.

- `web-real-ocr-buffer-before.xml`: 실제 열린 임시 버퍼로 실패
- `web-real-ocr-buffer-after.xml`: 네 가지 선택 사례 통과
- `tests/test_ocr_buffer_lifetime.py`: 원본 해시 확인과 실제 픽셀·문자·좌표 사용
- `web-real-validation-ocr-buffer-lifetime.json`: 범위·실행 수·런타임 해시

변경 파일의 Ruff E9/F와 `git diff --check`도 통과했다. 다른 OCR 모듈의 모든 이미지
수명, 실제 모델을 포함한 CPU 처리량·최고 메모리, 진행 중인 Pillow 연산의 선점은
이 검사 범위에 포함하지 않았다.

## 후속 변경

[압축 후 프레임 조기 해제](web-real-encoded-frame-release-2026-11-01.md)에서는 재인식
프레임도 모델 호출 전에 닫도록 개선했다. 이 문서의 당시 검사에서 프레임은 인식 중
열려 있었으며, 후속 변경은 관련 선택 사례만 새로 확인했다.

