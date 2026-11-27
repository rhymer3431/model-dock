# ModelDock 외부 클라이언트 연동

Windows에서 PowerShell을 열고 저장소 루트에서 실행한다.

```powershell
.\scripts\start.ps1
. .\scripts\use-env.ps1
.\runtime\venv\Scripts\python.exe .\examples\tts.py '안녕하세요. 로컬에서 생성한 음성입니다.' --output .\runtime\speech.wav
```

- Base URL은 `http://127.0.0.1:8080/v1`이다. 에이전트는 `MODELDOCK_API_KEY`의 추론 키를 Bearer 토큰으로 전달한다. 기존 `LOCALAI_API_KEY` 환경변수도 호환된다.
- ModelDock 콘솔은 `http://127.0.0.1:18081/app`에서 사용한다. Models, Overview, Playground, API & Access만 제공한다. 관리 키와 추론 키를 직접 입력하며 브라우저 메모리에만 보관한다. 8080 추론 API는 유지되며 18080은 독립적인 비공개 ModelDock 런타임이다.
- `GET /v1/models`에서 모델 ID `omnivoice`를 조회한다. `POST /v1/audio/speech`에서 `model=omnivoice`를 사용한다.
- `response_format`은 `wav` 또는 `mp3`를 사용한다. WAV를 생성하면서 받으려면 요청 JSON에 `stream: true`를 추가한다.
- `GET /v1/audio/voices`는 등록된 별칭을 보여 준다. 기본 프리셋 없이 시작한 경우 `voice`에 빈 문자열을 전달하면 기본 합성 음성을 사용한다. 등록된 프리셋은 해당 이름이나 별칭으로 지정한다.
- ModelDock이 요청 시 전용 로컬 HTTP 워커를 실행하고 모델 전환과 유휴 언로드를 관리한다. LocalAI 및 gRPC는 필요하지 않다. OmniVoice 프리셋은 `models/voices`에 저장한 승인된 16-bit PCM WAV와 정확한 전사 텍스트를 `configs/voices.yaml` 또는 `runtime/voices.yaml`에 지정한다. 기존 LocalAI profile_id만으로는 사용할 수 없다.

## API 목록

| Method | Path | Purpose |
| --- | --- | --- |
| GET | /v1/models | 활성 모델 목록 |
| POST | /v1/chat/completions | LLM 및 VLM |
| POST | /v1/ocr | 이미지 텍스트 추출 (VLM) |
| POST | /v1/audio/speech | TTS |
| POST | /v1/audio/transcriptions | STT (multipart) |
| GET | /v1/audio/voices | 음성 프리셋 |
| GET | /readyz | 준비 상태 |

## Python 예시

```python
import os, base64, requests
from pathlib import Path

base = "http://127.0.0.1:8080/v1"
headers = {"Authorization": "Bearer " + os.environ["MODELDOCK_API_KEY"]}
image = "data:image/png;base64," + base64.b64encode(Path("image.png").read_bytes()).decode()

r = requests.post(base + "/chat/completions", headers=headers, json={
    "model": "qwen3.8",
    "messages": [{"role":"user","content":[
        {"type":"text","text":"Describe the image."},
        {"type":"image_url","image_url":{"url":image}}
    ]}],
    "max_tokens": 256
}, timeout=600)
r.raise_for_status()
print(r.json()["choices"][0]["message"]["content"])

r = requests.post(base + "/ocr", headers=headers,
                  json={"model":"qwen3.8","image":image}, timeout=600)
r.raise_for_status()
print(r.json()["text"])

with open("speech.wav", "rb") as audio:
    r = requests.post(base + "/audio/transcriptions", headers=headers,
                      files={"file":("speech.wav",audio,"audio/wav")},
                      data={"model":"whisper-small","language":"ko"}, timeout=600)
    r.raise_for_status()
    print(r.json())
```

VLM 입력은 PNG/JPEG base64 data URL만 받는다. 이미지당 최대 8 MiB,
요청당 최대 4장 및 전체 JSON 16 MiB 제한이 적용된다. 외부 URL이나
로컬 파일 경로를 모델에 넘기지 않는다. 영상은 프레임을 추출해 전달한다.
qwen3.8은 기존 MTP 드래프트와 호환 FP16 mmproj를 함께 로드한다.
경량 모델이 필요하면 qwen3-vl-2b를 사용할 수 있다.
STT는 25 MiB 이하의 음성 파일을 받으며 FFmpeg로 16 kHz 모노 WAV를 만든다.
화자 분리 및 단어 단위 타임스탬프는 지원하지 않는다.

## 모델 관리

신뢰하는 로컬 관리자 에이전트만 별도 관리 키를 사용한다.

```powershell
. .\scripts\use-management-env.ps1
$headers = @{Authorization = "Bearer $env:MODELDOCK_MANAGEMENT_KEY"}
$base = 'http://127.0.0.1:8080/v1/manage'
Invoke-RestMethod "$base/status" -Headers $headers
Invoke-RestMethod "$base/load" -Headers $headers -Method Post -ContentType 'application/json' -Body '{"model":"qwen3-vl-2b"}'
Invoke-RestMethod "$base/unload" -Headers $headers -Method Post -ContentType 'application/json' -Body '{"model":"qwen3-vl-2b"}'
```

`POST /v1/manage/register`는 기존 로컬 체크포인트를 등록할 수 있다.
입력 필드: name, backend, model, 선택적으로 draft_model 및 mmproj,
OmniVoice의 경우 tokenizer. 모델 경로는 models 폴더 기준이다.
예를 들어 별도 VLM을 등록하려면:

```json
{"name":"custom-vlm","backend":"llama.cpp","model":"vlm/custom.gguf","mmproj":"vlm/custom-mmproj.gguf"}
```

지원 백엔드는 llama.cpp, omnivoice-cpp, whisper이며 (이전 cloud-proxy도 호환)
임의 실행 명령이나 외부 모델 URL은 등록 요청에서 받지 않는다.
`POST /v1/manage/unregister`에 `{"model":"custom-vlm"}`를 보내면
로컬 등록만 삭제한다. 모델 파일 자체는 삭제하지 않는다.
등록/해제는 HTTP 202와 apply_required=true, restart_required=false를 반환한다.
관리 상태의 pending을 확인한 후 Models 화면의 Apply changes를 누르거나
`POST /v1/manage/apply`에 빈 JSON 객체를 보내면 된다. 유휴 상태에서만
변경된 워커만 종료하고 카탈로그를 원자적으로 적용한다. 엔진, 공개
게이트웨이, 콘솔 및 변경되지 않은 모델의 워커는 재시작하지 않는다.
호스트의
`scripts/restart.ps1`도 사용할 수 있다. 기본 모델 역시 등록을 해제할 수
있고 원본 YAML 및 체크포인트는 보존된다.

## 성능과 메모리

single 모드는 단일 백엔드 활성화로 모델 전환을 관리한다.
동시에 한 요청을 추론하며 대기열 기본값은 8개, 대기 제한은 180초다.
관리 API는 로드된 모델, RAM, GPU 전체 VRAM과 대기열 상태를 반환한다.
GPU 메모리에는 ModelDock 이외의 프로세스 사용량도 포함된다.
