# Build dytool.exe (launcher C#) + dytool-Setup-<version>.exe (Inno Setup).
# Chay: powershell -ExecutionPolicy Bypass -File installer\build.ps1
# Can: Inno Setup 7 (ISCC.exe) - mac dinh C:\Tools\InnoSetup, hoac dat bien ISCC.
# Giu file nay CHI ASCII + CRLF (Windows PowerShell 5.1).
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$ver = (Select-String -Path pyproject.toml -Pattern '^version\s*=\s*"([^"]+)"').Matches[0].Groups[1].Value
Write-Host "dytool $ver"

# 1) launcher dytool.exe: csc.exe co san trong .NET Framework 4 cua Windows
$csc = "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
New-Item -ItemType Directory -Force -Path build | Out-Null
# phien ban cua dytool.exe (Properties > Details) lay theo pyproject.toml, khong ghi cung trong launcher.cs
$v4 = (($ver -split '[^0-9]+' | Where-Object { $_ -ne '' } | Select-Object -First 3) + @('0', '0', '0', '0'))[0..3] -join '.'
Set-Content -Path build\version.cs -Encoding ASCII -Value @(
    "[assembly: System.Reflection.AssemblyVersion(`"$v4`")]",
    "[assembly: System.Reflection.AssemblyFileVersion(`"$v4`")]",
    "[assembly: System.Reflection.AssemblyInformationalVersion(`"$ver`")]")
& $csc /nologo /codepage:65001 /target:winexe /optimize+ /win32icon:installer\dytool.ico `
    /reference:System.Windows.Forms.dll /out:build\dytool.exe installer\launcher.cs build\version.cs
if ($LASTEXITCODE -ne 0) { throw "Build dytool.exe that bai" }
Write-Host "[OK] build\dytool.exe"

# 2) cua so cai dat (installer\setup_ui.cs): font Be Vietnam Pro nhung vao exe
$fontRes = Get-ChildItem installer\fonts\*.ttf | ForEach-Object { "/resource:$($_.FullName),$($_.Name)" }
$uiArgs = @("/nologo", "/codepage:65001", "/target:winexe", "/optimize+", "/win32icon:installer\dytool.ico",
    "/reference:System.Windows.Forms.dll", "/reference:System.Drawing.dll") + $fontRes
#    a) ban khong nhung trinh cai loi -> {app}\dytool-setup.exe ("Cai dat lai thu vien", /repair)
& $csc @uiArgs /out:build\dytool-setup.exe installer\setup_ui.cs build\version.cs
if ($LASTEXITCODE -ne 0) { throw "Build dytool-setup.exe that bai" }
Write-Host "[OK] build\dytool-setup.exe"

# 2b) giao dien dytool Edit (kho rieng: nhanh "dytool" cua dytool-edit, canh thu muc nay, hoac dat bien DYTOOL_EDIT_SRC)
#     -> build\edit_web -> {app}\edit_web. Luon dung moi vao thu muc trong (file cu co ma bam khac ten se nam lai mai).
$editSrc = $env:DYTOOL_EDIT_SRC
if (-not $editSrc) { $editSrc = Join-Path (Split-Path -Parent $Root) "dytool-edit" }
$vite = Join-Path $editSrc "apps\web\node_modules\vite\bin\vite.js"
if (-not (Test-Path $vite)) { throw "Khong thay ma nguon dytool Edit o $editSrc (can apps\web\node_modules)" }
$node = Join-Path $Root "tools\node\node.exe"
if (-not (Test-Path $node)) { $node = "node" }
$editWeb = Join-Path $Root "build\edit_web"
Push-Location (Join-Path $editSrc "apps\web")
try {
    $ErrorActionPreference = "Continue"      # vite ghi canh bao ra stderr
    & $node $vite build --outDir $editWeb --emptyOutDir --logLevel error | Out-Host
    $rc = $LASTEXITCODE
} finally { $ErrorActionPreference = "Stop"; Pop-Location }
if ($rc -ne 0 -or -not (Test-Path (Join-Path $editWeb "index.html"))) { throw "Build dytool Edit that bai" }
Copy-Item (Join-Path $editSrc "NOTICE.md") (Join-Path $editWeb "NOTICE.txt")
Write-Host "[OK] build\edit_web ($([math]::Round((Get-ChildItem $editWeb -Recurse -File | Measure-Object Length -Sum).Sum / 1MB)) MB)"

# 3) trinh cai loi Inno (chay ngam duoi cua so cai): build\dytool-core-<ver>.exe
$iscc = $env:ISCC
if (-not $iscc) { $iscc = "C:\Tools\InnoSetup\ISCC.exe" }
if (-not (Test-Path $iscc)) { throw "Khong thay Inno Setup (ISCC.exe). Cai tu https://github.com/jrsoftware/issrc/releases" }
& $iscc /Q "/DAppVer=$ver" installer\dytool.iss
if ($LASTEXITCODE -ne 0) { throw "Build trinh cai loi that bai" }
Write-Host "[OK] build\dytool-core-$ver.exe"

# 4) Microsoft Visual C++ Runtime AIO (github.com/abbodi1406/vcredist, Unlicense; ben trong la goi MSI cua Microsoft):
#    pyclipper (RapidOCR), onnxruntime, torch can MSVCP140.dll -> may Windows moi bao "DLL load failed ... _pyclipper".
#    Ban phat hanh moi nhat, BAT BUOC khop SHA256 GitHub cong bo (asset.digest); giu ban da tai o build\vcredist
$vcDir = "build\vcredist"
New-Item -ItemType Directory -Force -Path $vcDir | Out-Null
$rel = Invoke-RestMethod "https://api.github.com/repos/abbodi1406/vcredist/releases/latest" -Headers @{ "User-Agent" = "dytool-build" }
$asset = $rel.assets | Where-Object { $_.name -eq "VisualCppRedist_AIO_x86_x64.exe" } | Select-Object -First 1
if (-not $asset) { throw "Khong thay VisualCppRedist_AIO_x86_x64.exe trong ban $($rel.tag_name)" }
if ($asset.digest -notmatch '^sha256:([0-9a-f]{64})$') { throw "Ban $($rel.tag_name) khong co ma SHA256 -> khong nhung" }
$vcSha = $Matches[1].ToUpper()
$vcExe = Join-Path $vcDir "VisualCppRedist_AIO_x86_x64-$($rel.tag_name).exe"
if (-not ((Test-Path $vcExe) -and (Get-FileHash $vcExe -Algorithm SHA256).Hash -eq $vcSha)) {
    Write-Host "Tai $($asset.name) $($rel.tag_name) ($([math]::Round($asset.size / 1MB, 1)) MB)..."
    Invoke-WebRequest $asset.browser_download_url -OutFile $vcExe -UseBasicParsing
    if ((Get-FileHash $vcExe -Algorithm SHA256).Hash -ne $vcSha) { Remove-Item $vcExe -Force; throw "VC++ AIO tai ve sai SHA256 -> da xoa" }
}
Write-Host "[OK] VC++ Runtime AIO $($rel.tag_name) (SHA256 khop)"

#    b) file cai phat hanh = cua so cai + trinh cai loi + VC++ Runtime nhung ben trong (resource "core.exe", "vcredist.exe")
New-Item -ItemType Directory -Force -Path dist | Out-Null
& $csc @uiArgs "/resource:build\dytool-core-$ver.exe,core.exe" "/resource:$vcExe,vcredist.exe" "/out:dist\dytool-Setup-$ver.exe" installer\setup_ui.cs build\version.cs
if ($LASTEXITCODE -ne 0) { throw "Build dytool-Setup.exe that bai" }
Get-Item "dist\dytool-Setup-$ver.exe" | Select-Object Name, @{n = "MB"; e = { [math]::Round($_.Length / 1MB, 1) } }

# 5) goi cap nhat nhanh dist\dytool-app-<ver>.zip (dytool/updates.py): app dang cai tai goi nay thay vi trinh cai,
#    thay dytool\ scripts\ edit_web\ pyproject.toml uv.lock dytool.exe... roi uv sync (scripts\apply_update.ps1).
#    Ten file trong zip dung "/" (Compress-Archive cua PS 5.1 ghi "\"). Dang len release cung trinh cai.
Add-Type -AssemblyName System.IO.Compression, System.IO.Compression.FileSystem
$zipPath = Join-Path $Root "dist\dytool-app-$ver.zip"
if (Test-Path $zipPath) { Remove-Item $zipPath -Force }
$entries = @()
foreach ($d in @("dytool", "scripts")) {
    Get-ChildItem $d -Recurse -File | Where-Object { $_.FullName -notmatch '__pycache__' -and $_.Extension -ne ".pyc" } |
        ForEach-Object { $entries += , @($_.FullName, $_.FullName.Substring($Root.Length + 1).Replace('\', '/')) }
}
Get-ChildItem $editWeb -Recurse -File |
    ForEach-Object { $entries += , @($_.FullName, ("edit_web/" + $_.FullName.Substring($editWeb.Length + 1).Replace('\', '/'))) }
foreach ($f in @("pyproject.toml", "uv.lock", "config.example.yaml", "README.md")) { $entries += , @((Join-Path $Root $f), $f) }
$entries += , @((Join-Path $Root "installer\dytool.ico"), "installer/dytool.ico")
$entries += , @((Join-Path $Root "build\dytool.exe"), "dytool.exe")
$entries += , @((Join-Path $Root "build\dytool-setup.exe"), "dytool-setup.exe")
$zip = [System.IO.Compression.ZipFile]::Open($zipPath, [System.IO.Compression.ZipArchiveMode]::Create)
try {
    foreach ($e in $entries) {
        [void][System.IO.Compression.ZipFileExtensions]::CreateEntryFromFile($zip, $e[0], $e[1], [System.IO.Compression.CompressionLevel]::Optimal)
    }
} finally { $zip.Dispose() }
Get-Item $zipPath | Select-Object Name, @{n = "MB"; e = { [math]::Round($_.Length / 1MB, 1) } }
Write-Host "Release: gh release create v$ver dist\dytool-Setup-$ver.exe dist\dytool-app-$ver.zip"
