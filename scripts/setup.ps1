$ErrorActionPreference='Stop'
$root=Split-Path $PSScriptRoot
$run=Join-Path $root runtime
New-Item -ItemType Directory -Force $run | Out-Null
$py="$run/venv/Scripts/python.exe"
if (!(Test-Path $py)) { python -m venv "$run/venv" }
if (Get-Command uv -ErrorAction SilentlyContinue) { uv pip install --python $py -r "$root/requirements.lock" }
else { & $py -m ensurepip; & $py -m pip install -r "$root/requirements.lock" }
if ($LASTEXITCODE) { throw 'Python dependency installation failed' }
if (!(Test-Path "$run/disabled-models/qwen3.8.yaml")) {
    & $py "$PSScriptRoot/install-extra-models.py" --qwen38-vision-only
    if ($LASTEXITCODE) { throw 'Qwen3.8 vision projector installation failed' }
}
& "$PSScriptRoot/build-omni.ps1"
& $py "$PSScriptRoot/control.py" setup
if ($LASTEXITCODE) { throw 'Configuration validation failed' }


