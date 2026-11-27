& "$PSScriptRoot/../runtime/venv/Scripts/python.exe" "$PSScriptRoot/control.py" stop 
if ($LASTEXITCODE) { throw 'stop failed' }
