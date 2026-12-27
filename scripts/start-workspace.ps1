$ErrorActionPreference = 'Stop'
$root = Resolve-Path (Join-Path $PSScriptRoot '..')
$config = @{}
Get-Content (Join-Path $root 'deploy/meeting-sso.env') | ForEach-Object {
  if ($_ -match '^([^=]+)=(.*)$') { $config[$Matches[1]] = $Matches[2] }
}
$env:MEETING_SSO_SERVICE_KEY = $config.MEETING_SSO_SERVICE_KEY
$env:DATABASE_URL = 'sqlite+aiosqlite:///./ent_dev.db'
$env:DSH_AGENT_ENABLED = 'true'
$env:DSH_BIN = 'D:/AI/CRMnKB/dsh/runtime/node_modules/.bin/dsh.cmd'
$env:DSH_HOME = 'D:/AI/ent-harness/dsh/home'
$env:DSH_PATCHES_PATH = 'D:/AI/ent-harness/dsh/patches'
$env:DSH_WORKSPACE_ROOT = "$env:LOCALAPPDATA/WorkSpace/dsh-workspace"
$env:DSH_MCP_URL = 'http://127.0.0.1:8000/api/v1/mcp'
$env:DSH_WEB_FETCH_ENABLED = 'true'
$env:DSH_WEB_SEARCH_ENABLED = 'true'
$env:LIVEKIT_URL = 'http://127.0.0.1:7880'
$env:LIVEKIT_PUBLIC_URL = 'ws://127.0.0.1:7880'
$env:LIVEKIT_API_KEY = 'devkey'
$env:LIVEKIT_API_SECRET = 'devsecret-at-least-32-characters-long'

Set-Location (Join-Path $root 'apps/backend')
& '.\.venv\Scripts\python.exe' -m uvicorn app.main:app --host 127.0.0.1 --port 8000
