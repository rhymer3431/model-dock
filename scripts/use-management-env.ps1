$settings = Get-Content -Raw "$PSScriptRoot/../runtime/keys.json" | ConvertFrom-Json
if (!$settings.management) { throw 'Management key not initialized; restart the service first.' }
$env:LOCALAI_MANAGEMENT_KEY = $settings.management
$env:MODELDOCK_MANAGEMENT_KEY = $settings.management
