param(
  [string]$WorkSpaceOrigin = 'http://127.0.0.1:8000',
  [int]$BackendPort = 8010,
  [int]$FrontendPort = 5176
)

$ErrorActionPreference = 'Stop'
$root = Resolve-Path (Join-Path $PSScriptRoot '..')
$config = @{}
Get-Content (Join-Path $root 'deploy/meeting-sso.env') | ForEach-Object {
  if ($_ -match '^([^=]+)=(.*)$') { $config[$Matches[1]] = $Matches[2] }
}
$frontendOrigin = "http://127.0.0.1:$FrontendPort"
$env:APP_SECRET_KEY = $config.MEETING_APP_SECRET_KEY
$env:BIZSYS_BASE_URL = $WorkSpaceOrigin
$env:BIZSYS_API_KEY = $config.MEETING_SSO_SERVICE_KEY
$env:CORS_ORIGINS = "$frontendOrigin,null"
$env:WEB_BASE_URL = $frontendOrigin
$env:LIVEKIT_URL = 'http://127.0.0.1:7880'
$env:LIVEKIT_PUBLIC_URL = 'ws://127.0.0.1:7880'
$env:LIVEKIT_API_KEY = 'devkey'
$env:LIVEKIT_API_SECRET = 'devsecret-at-least-32-characters-long'
$env:S3_ACCESS_KEY = 'entminio'
$env:S3_SECRET_KEY = 'entminio123'
$env:VITE_BACKEND_ORIGIN = "http://127.0.0.1:$BackendPort"

$backend = Start-Process -FilePath 'D:\AI\MeetingRoom\backend\.venv\Scripts\python.exe' -ArgumentList '-m','uvicorn','app.main:app','--host','127.0.0.1','--port',"$BackendPort" -WorkingDirectory 'D:\AI\MeetingRoom\backend' -WindowStyle Hidden -PassThru
$frontend = Start-Process -FilePath 'node' -ArgumentList 'node_modules/vite/bin/vite.js','--host','127.0.0.1','--port',"$FrontendPort",'--strictPort','--bypass-lock' -WorkingDirectory 'D:\AI\MeetingRoom\frontend' -WindowStyle Hidden -PassThru
Write-Host "MeetingRoom backend: http://127.0.0.1:$BackendPort (PID $($backend.Id))"
Write-Host "MeetingRoom frontend: $frontendOrigin (PID $($frontend.Id))"
Write-Host 'WorkSpace 的会议页面会通过一次性 SSO 票据进入原 MeetingRoom 完整界面。'
