param([ValidateSet('single','dynamic','resident')][string]$Mode)
$extra = @()
if ($Mode) { $extra = @('--mode', $Mode) }
& "$PSScriptRoot/../runtime/venv/Scripts/python.exe" "$PSScriptRoot/control.py" start @extra
if ($LASTEXITCODE) { throw 'start failed' }
