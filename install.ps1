# One-time setup for Pistachio's Studio on Windows 10/11:   double-click install.bat   (or: install.bat [-3d] [-Yes])
# Says what it will download and install and waits for OK (Cancel changes nothing; -Yes skips the question). Then it makes a private Python
# environment in .venv and installs what the Studio needs into it. It changes nothing outside this folder. It never asks for or stores any key;
# the Studio's Setup window does that.
param([switch]$3d, [switch]$Yes)
$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot
$steps = if ($3d) { 5 } else { 4 }
# The Pythons that every package pinned in constraints.txt has a ready-made Windows build for. On a newer one pip tries to compile them,
# which needs Visual C++. Raise the upper limit only together with constraints.txt.
$inRange = "import sys; sys.exit(0 if (3, 11) <= sys.version_info[:2] <= (3, 14) and sys.maxsize > 2**32 else 1)"
$oldVenv = ".install\old-venv"
$script:made = $false

function Step($n, $text) { Write-Progress -Activity "Installing Pistachio's Studio" -Status "$text ($n of $steps)" -PercentComplete ([int](($n - 1) * 100 / $steps)); Write-Host "== $text ($n of $steps)" }

# True if this python.exe is one the Studio can use. It gets 10 seconds: a Python that never answers must not freeze the install.
function Test-Python($exe) {
  if (-not $exe -or -not (Test-Path $exe -PathType Leaf)) { return $false }
  try {
    $psi = New-Object Diagnostics.ProcessStartInfo (Resolve-Path $exe).ProviderPath, "-c `"$inRange`""
    $psi.UseShellExecute = $false; $psi.CreateNoWindow = $true
    $p = [Diagnostics.Process]::Start($psi)
    if (-not $p.WaitForExit(10000)) { $p.Kill(); return $false }
    return ($p.ExitCode -eq 0)
  } catch { return $false }
}

# A suitable Python on this computer: $env:PYTHON, one an earlier run fetched, the ones Windows has registered, then PATH. The "py" and "python"
# aliases in WindowsApps are left out: they can open the Store or hang, and the Pythons behind them are registered anyway.
function Find-Python {
  $c = @($env:PYTHON)
  $c += @(Get-ChildItem ".install\python\cpython-3.12.*\python.exe" -ErrorAction SilentlyContinue | ForEach-Object { $_.FullName })
  $c += @(Get-ItemProperty "HKCU:\Software\Python\*\*\InstallPath", "HKLM:\Software\Python\*\*\InstallPath" -ErrorAction SilentlyContinue |
          ForEach-Object { if ($_.ExecutablePath) { $_.ExecutablePath } elseif ($_."(default)") { Join-Path $_."(default)" "python.exe" } })
  $c += @($env:PATH -split ";" | Where-Object { $_ -and $_ -notmatch "\\WindowsApps" } | ForEach-Object { $_.Trim('"').TrimEnd("\") + "\python.exe" })
  foreach ($exe in ($c | Where-Object { $_ } | Select-Object -Unique)) { if (Test-Python $exe) { return $exe } }
}

function Find-Uv { $u = Get-Command uv.exe -ErrorAction SilentlyContinue | Select-Object -First 1; if ($u) { return $u.Source } }

# Say what will be downloaded and installed, and wait for OK or Cancel. True for OK.
function Confirm-Install($items) {
  $text = "Pistachio's Studio needs to download and install the following:`n`n" + (($items | ForEach-Object { "  -  $_" }) -join "`n") +
          "`n`nEverything goes into this folder; nothing else on this computer changes:`n$PSScriptRoot`n`nPress OK to go ahead, or Cancel to stop without changing anything."
  Write-Host ""; Write-Host $text; Write-Host ""
  if ($Yes) { return $true }
  Add-Type -AssemblyName System.Windows.Forms
  $top = New-Object Windows.Forms.Form -Property @{ TopMost = $true }     # so the question is not hidden behind other windows
  try { return ([Windows.Forms.MessageBox]::Show($top, $text, "Install Pistachio's Studio", "OKCancel", "Information") -eq "OK") }
  finally { $top.Dispose() }
}

# Stop with a message. A .venv made by this run is removed, so run_studio.bat never starts a half-installed Studio; the one before it is put back.
function Stop-Install($text) {
  if ($script:made) {
    Remove-Item -Recurse -Force ".venv" -ErrorAction SilentlyContinue
    if ((Test-Path $oldVenv) -and -not (Test-Path ".venv")) { Move-Item $oldVenv ".venv" -ErrorAction SilentlyContinue }
  }
  Write-Progress -Activity "Installing Pistachio's Studio" -Completed
  Write-Host ""
  Write-Host $text
  exit 1
}

# Python 3.12 for this folder only (.install\python), fetched with uv (from PATH, else downloaded into .install\uv and checked). Returns its path, or nothing.
function Get-PrivatePython {
  $uv = Find-Uv
  if (-not $uv) {
    $ver = (Select-String -Path constraints.txt -Pattern "^uv==([\d.]+)").Matches[0].Groups[1].Value
    $arch = if ($env:PROCESSOR_ARCHITECTURE -eq "ARM64") { "aarch64" } else { "x86_64" }
    $url = "https://github.com/astral-sh/uv/releases/download/$ver/uv-$arch-pc-windows-msvc.zip"
    $dir = ".install\uv"; $zip = "$dir\uv.zip"
    $ProgressPreference = "SilentlyContinue"                               # Windows PowerShell downloads many times slower with its bar on
    try {
      New-Item -ItemType Directory -Force $dir | Out-Null
      [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
      Invoke-WebRequest -UseBasicParsing $url -OutFile $zip
      Invoke-WebRequest -UseBasicParsing "$url.sha256" -OutFile "$zip.sha256"
      $want = ((Get-Content "$zip.sha256" -Raw).Trim() -split "\s+")[0]
      # .NET, not Get-FileHash and Expand-Archive: Windows PowerShell cannot load those when it is started from PowerShell 7
      $full = (Resolve-Path $zip).ProviderPath
      $sha = [BitConverter]::ToString([Security.Cryptography.SHA256]::Create().ComputeHash([IO.File]::ReadAllBytes($full))) -replace "-"
      if ($sha -ne $want) { throw "the downloaded file is damaged (wrong checksum)" }
      Add-Type -AssemblyName System.IO.Compression.FileSystem
      Remove-Item "$dir\*.exe"
      [IO.Compression.ZipFile]::ExtractToDirectory($full, (Resolve-Path $dir).ProviderPath)
      Remove-Item $zip, "$zip.sha256"
    } catch { Write-Host "uv could not be downloaded: $_"; return }
    $uv = "$dir\uv.exe"
  }
  $env:UV_PYTHON_INSTALL_DIR = Join-Path $PSScriptRoot ".install\python"
  $env:UV_PYTHON_INSTALL_BIN = "0"; $env:UV_PYTHON_INSTALL_REGISTRY = "0"; $env:UV_NO_CACHE = "1"    # nothing outside this folder
  # through cmd: uv reports on stderr, which Windows PowerShell would treat as an error
  cmd /c "`"$uv`" python install 3.12 2>&1" | Out-Host
  if ($LASTEXITCODE -ne 0) { return }
  Get-ChildItem ".install\python\cpython-3.12.*\python.exe" -ErrorAction SilentlyContinue | Select-Object -First 1 -ExpandProperty FullName
}

Step 1 "Looking for Python 3.11 to 3.14"
$vpy = ".venv\Scripts\python.exe"
$venvOk = Test-Python $vpy
$py = if (-not $venvOk) { Find-Python }
$items = @()
if (-not $venvOk -and -not $py) {
  $size = if (Find-Uv) { "about 25 MB" } else { "about 40 MB, with uv, the tool that fetches it" }
  $items += "Python 3.12, for the Studio only ($size): no Python 3.11 to 3.14 was found here"
}
if ((Test-Path ".venv") -and -not $venvOk) { $items += "A new private Python environment (.venv): the one here cannot be used and is replaced" }
elseif (-not $venvOk) { $items += "A private Python environment (.venv)" }
$items += "The Studio's packages: Kaggle, ffmpeg, Pillow and others (about 70 MB to download, 180 MB on disk; less if some are here already)"
if ($3d) { $items += "The optional 3D depth view (about 2 GB)" }
Write-Progress -Activity "Installing Pistachio's Studio" -Completed
if (-not (Confirm-Install $items)) { Write-Host "Cancelled. Nothing was changed. Run install.bat again whenever you are ready."; exit 2 }

if (-not $venvOk -and -not $py) {
  Write-Host "Getting Python 3.12 for the Studio"
  $py = Get-PrivatePython
  if (-not (Test-Python $py)) {
    Stop-Install ("Python could not be downloaded; read the messages above. Check the internet connection and run this again, or install`n" +
                  "Python 3.12 or 3.13 from https://www.python.org/downloads/windows/ and run this again. Python 3.15 is too new for now.")
  }
}
& $(if ($venvOk) { $vpy } else { $py }) --version

Step 2 "Making the private Python environment (.venv)"
if ((Test-Path ".venv") -and -not $venvOk) {
  Write-Host "The .venv here was made with a Python the Studio cannot use: making it again."
  try {
    if (Test-Path $oldVenv) { Remove-Item -Recurse -Force $oldVenv }
    New-Item -ItemType Directory -Force ".install" | Out-Null
    Move-Item ".venv" $oldVenv
  } catch { Stop-Install "The old .venv could not be replaced. Close the Studio (and anything else using this folder), then run this again." }
}
if (-not (Test-Path $vpy)) {
  $script:made = $true
  & $py -m venv .venv
  if ($LASTEXITCODE -ne 0) { Stop-Install "The private Python environment could not be made; read the messages above." }
}
& $vpy -m pip install --quiet --upgrade pip
if ($LASTEXITCODE -ne 0) { Stop-Install "pip could not be set up inside .venv. Check the internet connection, then run this again." }

Step 3 "Installing the Studio's requirements"
# constraints.txt pins the versions that were tested together
& $vpy -m pip install --quiet -r requirements.txt -c constraints.txt
if ($LASTEXITCODE -ne 0) { Stop-Install "Installing the requirements failed; read the messages above." }

if ($3d) {
  Step 4 "Installing the optional 3D depth view (large; this can take several minutes)"
  & $vpy -m pip install --quiet -r requirements-3d.txt
  if ($LASTEXITCODE -ne 0) { Stop-Install "Installing the 3D depth view failed; read the messages above. To install the Studio without it, run install.bat on its own." }
}

Step $steps "Checking the Studio starts"
& $vpy -X utf8 scripts\studio.py --help | Out-Null
if ($LASTEXITCODE -ne 0) { Stop-Install "The Studio does not start; read the messages above." }
if (Test-Path $oldVenv) { Remove-Item -Recurse -Force $oldVenv -ErrorAction SilentlyContinue }
Write-Progress -Activity "Installing Pistachio's Studio" -Completed
Write-Host ""
Write-Host "Done. Start the Studio by double-clicking run_studio.bat"
Write-Host "The first time it opens, the Setup window asks for your free Kaggle API token (kaggle.com > Settings > API)."
exit 0
