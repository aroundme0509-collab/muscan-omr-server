$ErrorActionPreference='Stop'
Set-Location -LiteralPath $PSScriptRoot
$python=Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
& $python -B tools/local_setup.py setup
New-Item -ItemType Directory -Path .run -Force|Out-Null
$worker=Start-Process -FilePath $python -ArgumentList '-B','-m','muscan_server.worker' -WorkingDirectory $PSScriptRoot -WindowStyle Hidden -RedirectStandardOutput "$PSScriptRoot\.run\worker.out.log" -RedirectStandardError "$PSScriptRoot\.run\worker.error.log" -PassThru
$api=Start-Process -FilePath $python -ArgumentList '-B','-m','uvicorn','muscan_server.api:create_app','--factory','--host','127.0.0.1','--port','8443','--ssl-keyfile','.run/tls-key.pem','--ssl-certfile','.run/tls-cert.pem','--no-access-log' -WorkingDirectory $PSScriptRoot -WindowStyle Hidden -RedirectStandardOutput "$PSScriptRoot\.run\api.out.log" -RedirectStandardError "$PSScriptRoot\.run\api.error.log" -PassThru
@{worker=$worker.Id;api=$api.Id}|ConvertTo-Json|Set-Content .run/processes.json -Encoding utf8
Write-Output '로컬 HTTPS: https://localhost:8443 (개발 인증서)'
