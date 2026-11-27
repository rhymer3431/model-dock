& "$PSScriptRoot/../runtime/venv/Scripts/python.exe" "$PSScriptRoot/control.py" status 
if ($LASTEXITCODE) { throw 'status failed' }
