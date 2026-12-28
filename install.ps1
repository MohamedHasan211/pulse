# Pulse — سطر تثبيت واحد على ويندوز
#   powershell -c "irm https://raw.githubusercontent.com/MohamedHasan211/pulse/main/install.ps1 | iex"
#
# بينزّل آخر نسخة، بيفكها في %LOCALAPPDATA%\Pulse\app، بيعمل شورت كت على الديسكتوب
# والستارت بأيقونة، وبعدين بيشغّلها. تشغيله تاني = تحديث.
# بياناته في %APPDATA%\Pulse ومش بتتمسح.

$ErrorActionPreference = "Stop"
$Repo = if ($env:PULSE_REPO) { $env:PULSE_REPO } else { "MohamedHasan211/pulse" }
$Dir  = Join-Path $env:LOCALAPPDATA "Pulse"
$App  = Join-Path $Dir "app"

Write-Host ""
Write-Host "  PULSE" -ForegroundColor Magenta
Write-Host "  -----"

New-Item -ItemType Directory -Force -Path $Dir | Out-Null
$zip = Join-Path $env:TEMP "pulse-update.zip"
if (Test-Path $zip) { Remove-Item $zip -Force }

$got = $false
foreach ($u in @("https://github.com/$Repo/releases/latest/download/pulse.zip",
                 "https://codeload.github.com/$Repo/zip/refs/heads/main")) {
  Write-Host "  بينزّل من: $u"
  try {
    Invoke-WebRequest -Uri $u -OutFile $zip -UseBasicParsing
    $got = $true
    break
  } catch {
    Write-Host "  مش متاح، بجرّب غيره..." -ForegroundColor DarkYellow
  }
}
if (-not $got) {
  Write-Host "  !! التحميل فشل. لو النت شغال، جرّب تاني. مفيش حاجة اتغيرت." -ForegroundColor Red
  exit 1
}

if (Test-Path $App) { Remove-Item $App -Recurse -Force }
New-Item -ItemType Directory -Force -Path $App | Out-Null
Expand-Archive -Path $zip -DestinationPath $App -Force
Remove-Item $zip -Force -ErrorAction SilentlyContinue

$entry = Get-ChildItem -Path $App -Recurse -Filter "run-windows.bat" -ErrorAction SilentlyContinue |
         Select-Object -First 1
if (-not $entry) {
  Write-Host "  !! الملف اللي نزل مش فيه run-windows.bat" -ForegroundColor Red
  exit 1
}
$entryPath = $entry.FullName
$icon = Join-Path $entry.DirectoryName "pulse.ico"

$ws = New-Object -ComObject WScript.Shell
foreach ($p in @([Environment]::GetFolderPath("Desktop"),
                 (Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs"))) {
  $lnk = $ws.CreateShortcut((Join-Path $p "Pulse.lnk"))
  $lnk.TargetPath = $entryPath
  $lnk.WorkingDirectory = $entry.DirectoryName
  if (Test-Path $icon) { $lnk.IconLocation = $icon }
  $lnk.Description = "Pulse"
  $lnk.Save()
}

$verFile = Join-Path $entry.DirectoryName "VERSION"
$v = if (Test-Path $verFile) { (Get-Content $verFile -Raw).Trim() } else { "?" }
Write-Host "  تم. النسخة $v" -ForegroundColor Green
Write-Host "  بياناتك في: $env:APPDATA\Pulse  (التحديث مش بيمسحها)"
Write-Host "  بشغّل..."
Start-Process -FilePath $entryPath
