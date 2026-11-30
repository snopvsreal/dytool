# Ap ban dytool moi da tai + kiem tra SHA256 (dytool/updates.py, "cap nhat nhanh" - khong qua trinh cai).
# Chay tach rieng: dytool tu thoat, script nay:
#   1) cho dytool thoat han (toi da 90 s), roi dong moi tien trinh con chay tu .venv / .python / vendor / tools
#   2) chuyen ban cu (dytool\, scripts\, pyproject.toml, uv.lock, dytool.exe...) vao data\updates\backup
#   3) dat ban moi tu data\updates\stage
#   4) uv sync --frozen --extra <cpu|gpu> (thu vien khong doi -> vai giay)
#   5) loi o buoc 3 / 4 -> tra ban cu ve cho (+ uv sync lai ban cu)
#   6) ghi data\updates\result.json, mo lai dytool.exe
# Giu file nay CHI ASCII + CRLF: Windows PowerShell 5.1 doc file khong BOM theo bang ma ANSI.
param([Parameter(Mandatory = $true)][string]$Plan)

# KHONG dat "Stop" cho ca script: Windows PowerShell 5.1 coi moi dong chu lenh ngoai (uv, taskkill) in ra stderr
# ("Building dytool @ ...") la loi -> 0.6.9 dung giua uv sync, khong tra ban cu, khong mo lai app.
# Cho nao can dung khi loi thi ghi -ErrorAction Stop rieng.
$ErrorActionPreference = "Continue"
$p = Get-Content -LiteralPath $Plan -Raw | ConvertFrom-Json
$Root = $p.root
$Stage = $p.stage
$Upd = Join-Path $Root "data\updates"
$Backup = Join-Path $Upd "backup"
try { Start-Transcript -LiteralPath (Join-Path $Upd "apply.log") -Force | Out-Null } catch {}

function Write-Result($ok, $code) {
    $r = [ordered]@{ ok = $ok; code = $code; version = $p.version; from = $p.from
                     at = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds() }
    $r | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $Upd "result.json") -Encoding UTF8
    Write-Host "RESULT ok=$ok code=$code"
}

function Start-App {
    if ($p.relaunch -and (Test-Path (Join-Path $Root "dytool.exe"))) {
        Start-Process -FilePath (Join-Path $Root "dytool.exe") -WorkingDirectory $Root
    }
}

function Invoke-Sync {
    $env:UV_PYTHON_INSTALL_DIR = Join-Path $Root ".python"
    $env:UV_PYTHON_INSTALL_BIN = "0"
    Remove-Item Env:VIRTUAL_ENV -ErrorAction SilentlyContinue
    Push-Location $Root
    try {
        $ErrorActionPreference = "Continue"
        & $p.uv sync --frozen --python 3.12 --extra $p.variant 2>&1 | ForEach-Object { "   $_" } | Out-Host
        return $LASTEXITCODE
    } finally { Pop-Location }
}

$moved = @()
$placed = @()
$done = $false

# Loi bat ngo bat ky dau (sau khi da doi file) -> tra ban cu, ghi ket qua, mo lai app. Khong bao gio de app nam im.
trap {
    Write-Host "UNEXPECTED: $($_.Exception.Message)"
    if (-not $script:done) {
        $script:done = $true
        if ($script:moved.Count -or $script:placed.Count) { Restore-Old; Invoke-Sync | Out-Null }
        Write-Result $false "error"
        Start-App
    }
    try { Stop-Transcript | Out-Null } catch {}
    exit 1
}

Write-Host "dytool update $($p.from) -> $($p.version)  $(Get-Date -Format s)"

# ---------- 1. cho dytool thoat ----------
$waited = 0
while ((Get-Process -Id $p.pid -ErrorAction SilentlyContinue) -and $waited -lt 90) {
    Start-Sleep -Seconds 1; $waited++
}
$dirs = @("\.venv\", "\.python\", "\vendor\", "\tools\")
$run = Get-CimInstance Win32_Process | Where-Object { $x = $_; $x.ProcessId -ne $PID -and $x.ExecutablePath -and
    ($dirs | Where-Object { $x.ExecutablePath -like ($Root + $_ + "*") }) }
if ($run) {
    Write-Host "Closing $(@($run).Count) leftover process(es)"
    $run | ForEach-Object { taskkill /PID $_.ProcessId /T /F 2>$null | Out-Null }
    Start-Sleep -Seconds 2
}
if (Get-Process -Id $p.pid -ErrorAction SilentlyContinue) {
    Write-Result $false "timeout"; Start-App; exit 1
}

# ---------- 2 + 3. thay file ----------
$items = @(Get-ChildItem -LiteralPath $Stage -Force | Select-Object -ExpandProperty Name)
if (-not ($items -contains "dytool") -or -not ($items -contains "pyproject.toml")) {
    Write-Result $false "missing"; Start-App; exit 1
}
if (Test-Path $Backup) { Remove-Item -LiteralPath $Backup -Recurse -Force -ErrorAction Stop }
New-Item -ItemType Directory -Force -Path $Backup -ErrorAction Stop | Out-Null

function Restore-Old {
    foreach ($n in $placed) {
        Remove-Item -LiteralPath (Join-Path $Root $n) -Recurse -Force -ErrorAction SilentlyContinue
    }
    foreach ($n in $moved) {
        try { Move-Item -LiteralPath (Join-Path $Backup $n) -Destination (Join-Path $Root $n) -Force -ErrorAction Stop }
        catch { Write-Host "RESTORE FAILED $n : $($_.Exception.Message)" }
    }
}

try {
    foreach ($n in $items) {
        $dst = Join-Path $Root $n
        if (Test-Path -LiteralPath $dst) {
            Move-Item -LiteralPath $dst -Destination (Join-Path $Backup $n) -Force -ErrorAction Stop
            $moved += $n
        }
        Move-Item -LiteralPath (Join-Path $Stage $n) -Destination $dst -Force -ErrorAction Stop
        $placed += $n
    }
} catch {
    Write-Host "MOVE FAILED: $($_.Exception.Message)"
    $done = $true
    Restore-Old
    Write-Result $false "move_failed"; Start-App; exit 1
}

# ---------- 4. thu vien ----------
$rc = Invoke-Sync
if ($rc -ne 0) {
    Write-Host "uv sync failed ($rc) - restoring old version"
    $done = $true
    Restore-Old
    Invoke-Sync | Out-Null
    Write-Result $false "sync_failed"; Start-App; exit 1
}

$done = $true
Remove-Item -LiteralPath $Stage -Recurse -Force -ErrorAction SilentlyContinue
Write-Result $true "ok"
Start-App
try { Stop-Transcript | Out-Null } catch {}
exit 0
