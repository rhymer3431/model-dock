$settings = Get-Content -Raw "$PSScriptRoot/../runtime/keys.json" | ConvertFrom-Json
$env:LOCALAI_API_KEY = $settings.inference
$env:MODELDOCK_API_KEY = $settings.inference
$env:OPENAI_BASE_URL = 'http://127.0.0.1:8080/v1'

