# PostToolUse hook: format a Python file Claude just edited with ruff.
# Reads the hook JSON from stdin. Never blocks: always exits 0.
# Skips silently when the file is not .py or the project venv (with ruff) does not exist yet.
$ErrorActionPreference = 'SilentlyContinue'
try {
    $payload = [Console]::In.ReadToEnd() | ConvertFrom-Json
    $file = $payload.tool_input.file_path
    if (-not $file -or $file -notmatch '\.py$' -or -not (Test-Path $file)) { exit 0 }

    $projectDir = if ($env:CLAUDE_PROJECT_DIR) { $env:CLAUDE_PROJECT_DIR } else { Split-Path -Parent (Split-Path -Parent $PSScriptRoot) }
    $ruff = Join-Path $projectDir '.venv\Scripts\ruff.exe'
    if (-not (Test-Path $ruff)) { exit 0 }

    & $ruff format --quiet $file | Out-Null
    & $ruff check --fix --quiet $file | Out-Null
} catch { }
exit 0
