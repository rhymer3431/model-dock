param([ValidateSet('single','dynamic','resident')][string]$Mode)
$extra = @()
if ($Mode) { $extra = @('--mode', $Mode) }
& "$PSScriptRoot/../runtime/venv/Scripts/python.exe" "$PSScriptRoot/control.py" restart @extra
if ($LASTEXITCODE) { throw 'restart failed' }
