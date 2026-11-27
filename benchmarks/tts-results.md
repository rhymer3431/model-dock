# OmniVoice Windows CUDA 벤치마크

2026년 11월 27일, Windows 11 빌드 26200과 NVIDIA 드라이버 610.88에서 측정했다. GPU는 RTX 5070 Ti이며 NVIDIA 도구에서 조회한 총 VRAM은 16,303 MiB다. Windows 네이티브 프로세스에서 엔진을 한 번에 하나씩 실행했다.

| 측정 항목 | omnivoice.cpp CUDA | PyTorch CUDA |
|---|---:|---:|
| 새 프로세스에서 모델 초기화 | 2.304초 | 2.705초 |
| 레퍼런스 인코딩 | 0.276초 | 0.395초 |
| 레퍼런스 인코딩 후 첫 합성 | 1.017초 | 1.501초 |
| 반복 합성 P50 | 0.961초 | 1.269초 |
| 반복 합성 P95 | 0.983초 | 1.365초 |
| RTF 중앙값 | 0.166 | 0.215 |
| 후처리된 출력 길이 | 5.78초 | 5.89초 |
| 모델 로드 직후 전용 VRAM | 1,114 MiB | 2,156 MiB |
| 반복 합성 중 프로세스 전용 VRAM 최고 관측치 | 1,370 MiB | 2,502 MiB |
| 반복 합성 중 전체 GPU VRAM 최고 관측치 | 5,330 MiB | 6,460 MiB |

이 구성에서 C++의 반복 합성 중앙값은 PyTorch보다 24% 짧았고, 프로세스 전용 VRAM 최고 관측치는 45% 낮았다. RTF는 합성 시간 ÷ 실제 출력 음성 길이다.

## 측정 조건

- 두 엔진에 “해가 저물 무렵, 우리는 강가에 앉아 조용히 흐르는 물소리를 들었습니다.”를 입력했다. 한국어, 32스텝, 시드 42, 목표 길이 6초를 사용했다. 두 엔진의 목표 프레임은 모두 150개였다.
- Windows의 Microsoft Heami Desktop으로 “오늘 아침에는 따뜻한 차를 마시고 천천히 산책을 했습니다.”를 합성했다. 두 엔진에 동일한 5.228초 24 kHz 모노 PCM16 WAV와 전사를 전달했다. 두 엔진 모두 116개 레퍼런스 프레임을 만들었다.
- 레퍼런스는 각 엔진에서 한 번만 인코딩했다. 워밍업 3회 뒤 10회 측정했다. P95는 최근접 순위 방식이므로 10회에서 가장 긴 관측값이다. 모델 초기화 시간에는 Python 모듈 임포트가 빠져 있으며 파일 시스템 캐시는 운영체제 상태를 따랐다.
- 프로세스 전용 VRAM은 Windows WDDM의 GPU Process Memory Dedicated Usage 카운터로, 전체 GPU 메모리는 NVML로 샘플링했다. 샘플 간격의 목표는 25 ms였다. 전체 GPU 시작 기준은 각각 3,959 MiB와 3,960 MiB였다.
- C++는 커밋 `a650381a67905fd6ad08b323ed026b042a07b623`, GGML `ef4555b7aede4467a5de803b103615e0a5f30dd8`, CUDA 12.8 sm_120, Q8_0 본체 및 코덱, Flash Attention을 사용했다. 빌드에서 CUDA Graph를 활성화했다.
- PyTorch는 `2.11.0+cu128`, Transformers `5.3.0`, OmniVoice 코드 `4d5ed0f0621507e8aebd4560bde316549e85c553`, 공식 체크포인트 리비전 `3fc979d1cd72492cd679c5ac2611e0d7ac047ba1`을 사용했다. 본체는 FP16, 코덱은 FP32였고 attention은 PyTorch SDPA였다. 이 측정은 두 배포 구성의 차이를 포함한다. FlashInfer 적용 PyTorch에는 별도 실측이 필요하다.

## 파일

- [회차별 원본과 VRAM 관측값](tts-results.json)
- [측정 코드](tts_compare.py)
- [Windows VRAM 계측 코드](tts_vram.py)
- 입력과 생성 WAV는 `runtime/tts-bench/reference.wav`, `runtime/tts-bench/cpp.wav`, `runtime/tts-bench/pytorch.wav`에 있다.

