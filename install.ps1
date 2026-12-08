# meshpool for the terminal, on Windows. One command installs it and starts setup (PowerShell):
#
#   irm https://raw.githubusercontent.com/hamzaziada4422/meshpool-harness/main/install.ps1 | iex
#
# To install the meshpool app itself instead, the same one the download button gives you, set MESHPOOL_APP first
# (the `irm | iex` form cannot take a switch):
#
#   $env:MESHPOOL_APP = "1"; irm https://raw.githubusercontent.com/hamzaziada4422/meshpool-harness/main/install.ps1 | iex
#
# or pass the switch:
#
#   & ([scriptblock]::Create((irm https://raw.githubusercontent.com/hamzaziada4422/meshpool-harness/main/install.ps1))) -App
#
# Remove the terminal install again (your data is kept): set MESHPOOL_UNINSTALL=1 the same way, or run `meshpool uninstall`.
#
# It installs into %USERPROFILE%\.meshpool-cli and adds the `meshpool` command to your PATH, in this window too. It uses
# your Python 3.10 or later if you have one; otherwise it downloads a private copy of Python into .meshpool-cli.
# It installs the latest release, checked against the release's SHA256SUMS.txt before anything is copied.
# Settings: MESHPOOL_REF (a branch or tag, for testing: that code as it is now, not checked against a checksum),
# MESHPOOL_DIR, MESHPOOL_NO_SETUP=1 (do not start setup), MESHPOOL_SRC (install from a local checkout instead of
# downloading).
#
# Everything runs inside one script block: under `irm | iex` this script runs in the user's own PowerShell session,
# so its settings ($ErrorActionPreference and the rest) stay local, and a failure prints a message and returns
# instead of closing the window.
& {
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
$Repo = "hamzaziada4422/meshpool-harness"
$Ref = $env:MESHPOOL_REF
# Where releases are published. Only the installer's own tests change it (they point it at a local fake release).
$Releases = if ($env:MESHPOOL_RELEASE_BASE) { $env:MESHPOOL_RELEASE_BASE } else { "https://github.com/$Repo/releases" }
$Dir = if ($env:MESHPOOL_DIR) { $env:MESHPOOL_DIR } else { Join-Path $env:USERPROFILE ".meshpool-cli" }
$PyUrl = "https://github.com/astral-sh/python-build-standalone/releases/download/20241016/cpython-3.12.7+20241016-x86_64-pc-windows-msvc-install_only.tar.gz"
$PySum = "f05531bff16fa77b53be0776587b97b466070e768e6d5920894de988bdcd547a"

$E = [char]27
$Blue = "$E[1;38;2;22;112;232m"; $Green = "$E[38;2;46;160;67m"; $Red = "$E[38;2;214;69;65m"
$Dim = "$E[2m"; $Off = "$E[0m"
function Say($t) { Write-Host $t }
function Ok($t) { Write-Host "  $Green✓$Off $t" }
function Step($t) { Write-Host "  $Blue›$Off $t" }
# Stops the install: the message is shown once, below, and the window stays open.
function Die($t) { $x = New-Object System.Exception $t; $x.Data["meshpool"] = $true; throw $x }
if ($Releases -notmatch '^https://' -and $env:MESHPOOL_INSTALL_TEST -ne "1") { Die "MESHPOOL_RELEASE_BASE must start with https://" }

# Runs a program and returns its exit code. Windows PowerShell 5.1 turns anything a program writes to stderr (a pip
# warning, say) into an error, which "Stop" would make fatal, so programs run with "Continue" and are judged by their
# exit code alone. -Quiet hides their output.
function Run {
  param([string]$Exe, [string[]]$A = @(), [switch]$Quiet)
  $eap = $ErrorActionPreference
  $ErrorActionPreference = "Continue"
  try {
    $global:LASTEXITCODE = 1
    if ($Quiet) { & $Exe @A 2>$null | Out-Null } else { & $Exe @A | Out-Host }
    return $LASTEXITCODE
  } catch {
    return 1
  } finally {
    $ErrorActionPreference = $eap
  }
}

# The file must match the line for $Name in $Sums (a SHA256SUMS.txt). A mismatch means the file is not the one
# meshpool built, so stop before anything is installed.
function Confirm-Checksum($Name, $File, $Sums) {
  $Want = (Get-Content $Sums | Where-Object { $_ -match "\s\*?$([regex]::Escape($Name))$" } |
    ForEach-Object { ($_ -split '\s+')[0] } | Select-Object -First 1)
  if (-not $Want) { Die "$Name is not listed in SHA256SUMS.txt. Nothing was installed." }
  $Got = (Get-FileHash -Algorithm SHA256 -Path $File).Hash.ToLower()
  if ($Want.ToLower() -ne $Got) {
    Die "The download does not match its checksum, so it was not installed.`n     expected $Want`n     got      $Got`n     Try again, and if it keeps happening tell us at https://github.com/$Repo/issues"
  }
}

# The tag of the latest release (vX.Y.Z): its latest.txt, or for a release made before latest.txt existed, where
# /releases/latest redirects to (.../releases/tag/vX.Y.Z). $null when neither works.
function Get-LatestTag {
  $t = ""
  $f = Join-Path $Tmp "latest.txt"
  try {
    Invoke-WebRequest -UseBasicParsing -Uri "$Releases/latest/download/latest.txt" -OutFile $f
    $t = ([string](Get-Content -Raw $f)).Trim()
  } catch { $t = "" }
  if (-not $t) {
    try {
      $r = Invoke-WebRequest -UseBasicParsing -Uri "$Releases/latest"
      $u = $null
      if ($r.BaseResponse.ResponseUri) { $u = $r.BaseResponse.ResponseUri.AbsoluteUri }                          # Windows PowerShell 5.1
      elseif ($r.BaseResponse.RequestMessage) { $u = $r.BaseResponse.RequestMessage.RequestUri.AbsoluteUri }     # PowerShell 7
      if ($u) { $t = ($u.TrimEnd("/") -split "/")[-1] }
    } catch { $t = "" }
  }
  if ($t -notmatch '^v[0-9][A-Za-z0-9._-]*$') { return $null }
  return $t
}

# ---------- the app ----------------------------------------------------------------------------------------------
# Installs the meshpool app itself, the same one the download button gives you. It is fetched with Invoke-WebRequest,
# which does not set the Mark-of-the-Web that makes Windows show "Windows protected your PC", so the installer runs
# normally. This is the stopgap until the app is signed with a certificate SmartScreen trusts (then the download
# button works on its own and this is just a second way in).
function Install-App {
  $Base = "$Releases/latest/download"
  $Name = "Meshpool-Setup.exe"

  Say ""
  Say "  ${Dim}Installing the meshpool app. This takes a minute.$Off"
  Say ""

  Step "Downloading $Name..."
  $Exe = Join-Path $Tmp $Name
  try {
    Invoke-WebRequest -UseBasicParsing -Uri "$Base/$Name" -OutFile $Exe
  } catch {
    Die "Could not download $Name. Check your internet connection."
  }
  Ok $Name

  # The checksum is published next to the download. A mismatch means the file is not the one meshpool built, so stop.
  Step "Checking the download..."
  $Sums = Join-Path $Tmp "SHA256SUMS.txt"
  try {
    Invoke-WebRequest -UseBasicParsing -Uri "$Base/SHA256SUMS.txt" -OutFile $Sums
  } catch {
    Die "Could not download SHA256SUMS.txt, so the download cannot be checked. Nothing was installed."
  }
  Confirm-Checksum $Name $Exe $Sums
  Ok "Checksum matches"

  # /S is silent, and the installer is per user, so no admin rights are needed.
  Step "Installing..."
  $Code = Run -Exe $Exe -A @("/S")
  if ($Code -ne 0) { Die "The installer stopped with code $Code. Nothing was installed." }
  Ok "meshpool"

  # Invoke-WebRequest does not set the Mark-of-the-Web, but be sure: without it Windows has nothing to warn about.
  $ExeDir = Join-Path $env:LOCALAPPDATA "Programs\meshpool"   # Windows ignores case: an older Meshpool folder too
  try { $reg = (Get-ItemProperty -Path "HKCU:\Software\Meshpool" -ErrorAction Stop).InstallDir; if ($reg -and (Test-Path $reg)) { $ExeDir = $reg } } catch {}
  if (Test-Path $ExeDir) {
    Get-ChildItem -Path $ExeDir -Recurse -File -ErrorAction SilentlyContinue |
      Unblock-File -ErrorAction SilentlyContinue
  }

  Say ""
  $App = Join-Path $ExeDir "Meshpool.exe"
  if (-not (Test-Path $App)) { Die "The installer finished, but Meshpool.exe is not in $ExeDir. Open meshpool from the Start menu, or download it again from https://github.com/$Repo/releases/latest." }
  Say ""
  Say "  ${Blue}meshpool is installed.$Off Opening it now."
  Say "  ${Dim}You can also open it from the Start menu.$Off"
  Say ""
  Start-Process $App
}

$Failed = $false
$Tmp = Join-Path $env:TEMP ("meshpool-" + [guid]::NewGuid())
try {
Say ""
Say "     $E[38;2;30;132;250m▄$E[0m$E[38;2;43;149;251m$E[48;2;6;120;255m▀$E[0m$E[38;2;25;135;253m$E[48;2;0;99;254m▀$E[0m$E[38;2;17;128;252m$E[48;2;0;91;252m▀$E[0m$E[38;2;24;130;255m$E[48;2;2;91;255m▀$E[0m$E[38;2;10;94;255m▄$E[0m   $E[38;2;112;200;252m▄$E[0m$E[38;2;141;222;252m$E[48;2;119;216;255m▀$E[0m$E[38;2;170;231;253m$E[48;2;126;214;255m▀$E[0m$E[38;2;202;245;255m$E[48;2;165;236;255m▀$E[0m$E[38;2;205;244;255m▄$E[0m"
Say "    $E[38;2;14;112;251m▄$E[0m$E[38;2;6;116;255m$E[48;2;1;89;253m▀$E[0m$E[38;2;0;87;250m$E[48;2;3;76;246m▀$E[0m$E[38;2;4;84;249m$E[48;2;3;70;239m▀$E[0m$E[38;2;4;76;245m$E[48;2;3;64;227m▀$E[0m$E[38;2;3;67;235m$E[48;2;3;57;215m▀$E[0m$E[38;2;1;66;240m$E[48;2;4;53;201m▀$E[0m$E[38;2;13;74;228m$E[48;2;0;45;197m▀$E[0m$E[38;2;61;122;224m▄$E[0m$E[38;2;96;184;251m$E[48;2;77;172;255m▀$E[0m$E[38;2;95;197;255m$E[48;2;71;167;251m▀$E[0m$E[38;2;94;187;250m$E[48;2;86;180;251m▀$E[0m$E[38;2;109;198;251m$E[48;2;100;190;251m▀$E[0m$E[38;2;131;210;250m$E[48;2;119;203;252m▀$E[0m$E[38;2;179;238;255m$E[48;2;144;215;251m▀$E[0m$E[38;2;215;245;253m$E[48;2;201;247;255m▀$E[0m$E[38;2;216;240;252m▄$E[0m"
Say "   $E[38;2;16;105;250m▄$E[0m$E[38;2;6;98;255m$E[48;2;2;80;255m▀$E[0m$E[38;2;2;71;242m$E[48;2;3;63;227m▀$E[0m$E[38;2;2;65;230m$E[48;2;3;58;211m▀$E[0m$E[38;2;2;59;216m$E[48;2;3;51;194m▀$E[0m$E[38;2;4;54;204m$E[48;2;0;35;175m▀$E[0m$E[38;2;4;48;192m$E[48;2;0;34;165m▀$E[0m$E[38;2;3;43;180m$E[48;2;0;32;156m▀$E[0m$E[38;2;5;46;172m$E[48;2;19;84;203m▀$E[0m$E[38;2;31;121;248m$E[48;2;3;91;247m▀$E[0m$E[38;2;55;152;254m$E[48;2;26;114;246m▀$E[0m$E[38;2;64;158;250m$E[48;2;58;154;253m▀$E[0m$E[38;2;74;168;251m$E[48;2;61;157;251m▀$E[0m$E[38;2;87;179;251m$E[48;2;73;168;251m▀$E[0m$E[38;2;105;192;251m$E[48;2;88;179;251m▀$E[0m$E[38;2;126;205;251m$E[48;2;109;195;252m▀$E[0m$E[38;2;163;221;252m$E[48;2;139;210;251m▀$E[0m$E[38;2;214;250;255m$E[48;2;190;236;253m▀$E[0m$E[38;2;214;241;251m▄$E[0m     ${Blue}meshpool$Off"
Say "   $E[38;2;8;91;251m$E[48;2;4;71;231m▀$E[0m$E[38;2;1;61;223m$E[48;2;1;40;171m▀$E[0m$E[38;2;3;49;186m$E[48;2;3;38;158m▀$E[0m$E[38;2;15;56;172m$E[48;2;2;35;148m▀$E[0m$E[38;2;35;85;189m$E[48;2;2;33;147m▀$E[0m$E[38;2;53;114;216m$E[48;2;26;70;174m▀$E[0m$E[38;2;23;75;194m$E[48;2;70;148;248m▀$E[0m$E[38;2;12;62;178m$E[48;2;55;141;255m▀$E[0m$E[38;2;13;91;231m$E[48;2;30;104;237m▀$E[0m$E[38;2;0;63;222m$E[48;2;8;68;212m▀$E[0m$E[38;2;6;75;224m$E[48;2;0;50;198m▀$E[0m$E[38;2;48;141;251m$E[48;2;30;106;228m▀$E[0m$E[38;2;57;153;252m$E[48;2;58;157;255m▀$E[0m$E[38;2;60;157;251m$E[48;2;74;168;251m▀$E[0m$E[38;2;79;173;251m$E[48;2;94;186;252m▀$E[0m$E[38;2;88;179;251m$E[48;2;80;173;251m▀$E[0m$E[38;2;85;176;251m$E[48;2;75;170;251m▀$E[0m$E[38;2;103;187;250m$E[48;2;72;169;250m▀$E[0m$E[38;2;187;239;255m$E[48;2;86;184;252m▀$E[0m$E[38;2;223;244;250m$E[48;2;155;218;252m▀$E[0m    ${Dim}for the terminal · meshpool.ai$Off"
Say "  $E[38;2;16;86;234m$E[48;2;11;81;242m▀$E[0m$E[38;2;2;56;212m$E[48;2;2;67;234m▀$E[0m$E[38;2;2;46;185m$E[48;2;3;57;208m▀$E[0m$E[38;2;3;43;172m$E[48;2;3;48;187m▀$E[0m$E[38;2;3;38;162m$E[48;2;2;44;176m▀$E[0m$E[38;2;4;39;160m$E[48;2;0;43;175m▀$E[0m$E[38;2;0;33;164m$E[48;2;10;70;205m▀$E[0m$E[38;2;30;87;196m▀$E[0m$E[38;2;91;165;255m▀$E[0m$E[38;2;58;130;246m$E[48;2;91;165;255m▀$E[0m$E[38;2;38;105;225m$E[48;2;57;125;242m▀$E[0m$E[38;2;13;71;202m$E[48;2;40;105;223m▀$E[0m$E[38;2;3;60;196m$E[48;2;8;76;214m▀$E[0m$E[38;2;73;163;247m$E[48;2;62;127;212m▀$E[0m$E[38;2;112;200;253m$E[48;2;129;213;255m▀$E[0m$E[38;2;94;185;251m$E[48;2;94;184;251m▀$E[0m$E[38;2;82;176;251m$E[48;2;85;179;252m▀$E[0m$E[38;2;76;171;252m$E[48;2;79;173;252m▀$E[0m$E[38;2;78;173;252m$E[48;2;80;175;251m▀$E[0m$E[38;2;83;179;251m$E[48;2;87;182;250m▀$E[0m$E[38;2;112;208;255m$E[48;2;109;202;255m▀$E[0m$E[38;2;156;225;253m$E[48;2;134;217;251m▀$E[0m"
Say "  $E[38;2;7;101;251m$E[48;2;25;129;250m▀$E[0m$E[38;2;0;82;250m$E[48;2;13;114;255m▀$E[0m$E[38;2;2;70;230m$E[48;2;11;86;245m▀$E[0m$E[38;2;2;60;208m$E[48;2;8;77;230m▀$E[0m$E[38;2;0;52;192m$E[48;2;17;91;244m▀$E[0m$E[38;2;7;70;216m$E[48;2;41;106;230m▀$E[0m$E[38;2;33;96;216m▀$E[0m   $E[38;2;88;158;253m▀$E[0m$E[38;2;66;132;242m▀$E[0m$E[38;2;51;116;227m▀$E[0m$E[38;2;7;66;188m$E[48;2;19;85;211m▀$E[0m$E[38;2;100;178;239m$E[48;2;38;112;225m▀$E[0m$E[38;2;104;195;253m$E[48;2;108;200;255m▀$E[0m$E[38;2;87;179;251m$E[48;2;92;185;251m▀$E[0m$E[38;2;83;177;252m$E[48;2;87;180;251m▀$E[0m$E[38;2;84;178;252m$E[48;2;88;182;251m▀$E[0m$E[38;2;91;186;252m$E[48;2;95;187;250m▀$E[0m$E[38;2;111;200;252m$E[48;2;119;213;255m▀$E[0m$E[38;2;137;220;251m$E[48;2;136;220;252m▀$E[0m"
Say "   $E[38;2;52;143;252m▀$E[0m$E[38;2;46;127;255m▀$E[0m$E[38;2;45;119;251m▀$E[0m$E[38;2;60;131;250m▀$E[0m          $E[38;2;58;140;238m▀$E[0m$E[38;2;105;201;255m$E[48;2;77;157;247m▀$E[0m$E[38;2;96;190;254m$E[48;2;104;193;251m▀$E[0m$E[38;2;93;187;252m$E[48;2;106;200;251m▀$E[0m$E[38;2;104;203;255m$E[48;2;112;209;253m▀$E[0m$E[38;2;118;211;253m▀$E[0m"
Say ""

# -App installs the meshpool app itself, not the terminal version.
if ($args -contains "-App" -or $args -contains "--app" -or $args -contains "-a" -or $env:MESHPOOL_APP -eq "1") {
  New-Item -ItemType Directory -Path $Tmp | Out-Null
  Install-App
  return
}
Say "  ${Dim}Installing meshpool for the terminal. This takes a minute the first time.$Off"
Say ""
if ($args -contains "-Help" -or $args -contains "--help" -or $args -contains "-h") {
  Say "meshpool installer"
  Say "  (no arguments)  install meshpool for the terminal"
  Say "  -App            install the meshpool app (or set MESHPOOL_APP=1)"
  Say "  -Uninstall      remove the terminal install (or set MESHPOOL_UNINSTALL=1); your data is kept"
  return
}

if ($args -contains "-Uninstall" -or $args -contains "--uninstall" -or $env:MESHPOOL_UNINSTALL -eq "1") {
  if ((Test-Path "$Dir\app\meshpool_launch.py") -and (Test-Path "$Dir\venv\Scripts\python.exe")) {
    $env:PYTHONPATH = "$Dir\app"
    if ((Run "$Dir\venv\Scripts\python.exe" @("$Dir\app\meshpool_launch.py", "uninstall")) -ne 0) { Die "meshpool could not remove itself. Delete $Dir by hand." }
    # The command was removed from PATH here, in this window too; the stored PATH entry goes with the folder.
    $Key = [Microsoft.Win32.Registry]::CurrentUser.CreateSubKey("Environment")
    try {
      $UserPath = [string]$Key.GetValue("Path", "", [Microsoft.Win32.RegistryValueOptions]::DoNotExpandEnvironmentNames)
      $Kept = @($UserPath -split ";" | Where-Object { $_ -and $_ -ne (Join-Path $Dir "bin") })
      $Key.SetValue("Path", ($Kept -join ";"), [Microsoft.Win32.RegistryValueKind]::ExpandString)
    } finally { $Key.Close() }
  } else {
    Say "  No meshpool terminal install was found in $Dir. Nothing was removed."
  }
  return
}

New-Item -ItemType Directory -Force -Path $Dir | Out-Null
New-Item -ItemType Directory -Path $Tmp | Out-Null

# ---------- Python ----------
$PyExe = $null; $PyArgs = @()
foreach ($c in @("py -3.13", "py -3.12", "py -3.11", "py -3.10", "python")) {
  $parts = $c.Split(" ")
  $rest = @($parts | Select-Object -Skip 1)
  $code = Run $parts[0] ($rest + @("-c", "import sys, venv; sys.exit(0 if sys.version_info >= (3, 10) else 1)")) -Quiet
  if ($code -eq 0) { $PyExe = $parts[0]; $PyArgs = $rest; break }
}
if ($PyExe) {
  Ok ("Python " + (& $PyExe @PyArgs -c "import platform; print(platform.python_version())"))
} elseif (Test-Path "$Dir\python\python.exe") {
  $PyExe = "$Dir\python\python.exe"; Ok "Python (meshpool's own copy)"
} else {
  if ($env:PROCESSOR_ARCHITECTURE -eq "ARM64" -or $env:PROCESSOR_ARCHITEW6432 -eq "ARM64") {
    Die "This computer is Windows on ARM and has no Python 3.10 or later. Install Python from python.org (the ARM64 build), then run this again. meshpool's own copy of Python is for Intel and AMD PCs only."
  }
  Step "Downloading Python (this computer does not have 3.10 or later)..."
  try { Invoke-WebRequest -UseBasicParsing $PyUrl -OutFile "$Tmp\python.tgz" } catch { Die "Could not download Python. Check your internet connection." }
  if ((Get-FileHash "$Tmp\python.tgz" -Algorithm SHA256).Hash.ToLower() -ne $PySum) { Die "The Python download did not match its checksum. Run this again." }
  if ((Run "tar" @("-xzf", "$Tmp\python.tgz", "-C", $Tmp)) -ne 0) { Die "Could not unpack Python. Run this again." }
  if (Test-Path "$Dir\python") { Remove-Item -Recurse -Force "$Dir\python" }
  Move-Item "$Tmp\python" "$Dir\python"
  $PyExe = "$Dir\python\python.exe"; Ok "Python (meshpool's own copy)"
}

# ---------- meshpool ----------
$SrcDir = Join-Path $Tmp "src"
New-Item -ItemType Directory -Force -Path $SrcDir | Out-Null
if ($env:MESHPOOL_SRC) {
  # A local checkout, for testing this installer: copied in as a folder named meshpool-harness.
  Copy-Item -Recurse $env:MESHPOOL_SRC (Join-Path $SrcDir "meshpool-harness")
} elseif ($Ref) {
  # A branch or tag, for testing: not a release, so there is no checksum to check it against.
  Step "Downloading meshpool ($Ref)..."
  Say "  ${Dim}MESHPOOL_REF is set: this is $Ref as it is now, not a release, so it is not checked against a checksum.$Off"
  try { Invoke-WebRequest -UseBasicParsing "https://codeload.github.com/$Repo/zip/$Ref" -OutFile "$Tmp\src.zip" } catch { Die "Could not download meshpool ($Ref). Check your internet connection." }
  Expand-Archive "$Tmp\src.zip" -DestinationPath $SrcDir
} else {
  # The latest release, checked against its SHA256SUMS.txt.
  Step "Finding the latest release..."
  $Tag = Get-LatestTag
  if (-not $Tag) { Die "Could not find the latest meshpool release. Check your internet connection." }
  $Base = "$Releases/download/$Tag"
  Step "Downloading meshpool ($Tag)..."
  try { Invoke-WebRequest -UseBasicParsing "$Base/Meshpool-src.tar.gz" -OutFile "$Tmp\src.tgz" } catch { Die "Could not download meshpool $Tag. Check your internet connection." }
  Step "Checking the download..."
  try { Invoke-WebRequest -UseBasicParsing "$Base/SHA256SUMS.txt" -OutFile "$Tmp\SHA256SUMS.txt" } catch { Die "Could not download SHA256SUMS.txt, so the download cannot be checked. Nothing was installed." }
  Confirm-Checksum "Meshpool-src.tar.gz" "$Tmp\src.tgz" "$Tmp\SHA256SUMS.txt"
  Ok "Checksum matches"
  if ((Run "tar" @("-xzf", "$Tmp\src.tgz", "-C", $SrcDir)) -ne 0) { Die "The download could not be unpacked. Run this again." }
}
# meshpool-harness\ in a release archive, meshpool-harness-<ref>\ from a branch or tag
$Src = Get-ChildItem $SrcDir -Directory | Where-Object Name -like "meshpool-harness*" | Select-Object -First 1
if (-not $Src) { Die "The download was incomplete. Run this again." }
if (Test-Path "$Dir\app.new") { Remove-Item -Recurse -Force "$Dir\app.new" }
Copy-Item -Recurse "$($Src.FullName)\app" "$Dir\app.new"
Copy-Item "$($Src.FullName)\THIRD_PARTY_NOTICES.md" "$Dir\app.new\"
# The package list this copy is installed from: the in-app update compares it with a new release's list.
Copy-Item "$($Src.FullName)\packaging\requirements-cli.txt" "$Dir\app.new\requirements-cli.txt"
# The command runs this file rather than `python -m`: Python then puts the app folder first on sys.path, never the
# folder the command is typed in, so a project's own json.py or argparse.py is not imported in place of Python's.
# (`python -P` does the same, but only from Python 3.11, and this installer accepts 3.10.)
Set-Content -Encoding ASCII "$Dir\app.new\meshpool_launch.py" "import runpy`r`n`r`nrunpy.run_module(`"meshpool_harness`", run_name=`"__main__`", alter_sys=True)"
Ok "meshpool"

Step "Installing its Python packages..."
# Reuse the environment only while it still works: it breaks when the Python it was made from is removed or upgraded.
$VPy = "$Dir\venv\Scripts\python.exe"
if (-not (Test-Path $VPy) -or (Run $VPy @("-c", "import sys") -Quiet) -ne 0) {
  if (Test-Path "$Dir\venv") { Remove-Item -Recurse -Force "$Dir\venv" }
  if ((Run $PyExe ($PyArgs + @("-m", "venv", "$Dir\venv"))) -ne 0 -or -not (Test-Path $VPy)) {
    Die "Could not create a Python environment with $PyExe $PyArgs."
  }
}
Run $VPy @("-m", "pip", "install", "-q", "--disable-pip-version-check", "--upgrade", "pip") -Quiet | Out-Null   # best effort
if ((Run $VPy @("-m", "pip", "install", "-q", "--disable-pip-version-check", "-r", "$($Src.FullName)\packaging\requirements-cli.txt")) -ne 0) {
  if (Test-Path "$Dir\app.new") { Remove-Item -Recurse -Force "$Dir\app.new" }
  Die "Installing the Python packages failed (see above). Run this again. Your earlier meshpool install, if any, was not changed."
}
# Only now, with the packages in, does the new app replace the old one: a failed install keeps what worked.
if (Test-Path "$Dir\app") { Remove-Item -Recurse -Force "$Dir\app" }
Move-Item "$Dir\app.new" "$Dir\app"
Ok "Packages"

# ---------- the command, on PATH now and in new windows ----------
$Bin = Join-Path $Dir "bin"
New-Item -ItemType Directory -Force -Path $Bin | Out-Null
# Paths relative to the command's own folder (%~dp0), so the file is plain ASCII whatever the profile folder is called.
Set-Content -Encoding ASCII "$Bin\meshpool.cmd" ("@echo off`r`nsetlocal`r`nset `"PYTHONPATH=%~dp0..\app`"`r`nset `"PYTHONUTF8=1`"`r`nset `"PYTHONIOENCODING=utf-8`"`r`n" +
  "`"%~dp0..\venv\Scripts\python.exe`" `"%~dp0..\app\meshpool_launch.py`" %*`r`nexit /b %ERRORLEVEL%")
# The user's Path as stored, %VARIABLES% unexpanded (reading it through [Environment] would expand them for good).
$Key = [Microsoft.Win32.Registry]::CurrentUser.CreateSubKey("Environment")
try {
  $UserPath = [string]$Key.GetValue("Path", "", [Microsoft.Win32.RegistryValueOptions]::DoNotExpandEnvironmentNames)
  $Parts = @($UserPath -split ";" | Where-Object { $_ })
  if ($Parts -notcontains $Bin) {
    $Key.SetValue("Path", (($Parts + $Bin) -join ";"), [Microsoft.Win32.RegistryValueKind]::ExpandString)
    try {   # tell Explorer, so terminals opened from now on see the new Path
      Add-Type -Namespace MeshpoolInstall -Name Win32 -MemberDefinition '[DllImport("user32.dll", CharSet = CharSet.Unicode)] public static extern IntPtr SendMessageTimeout(IntPtr hWnd, uint Msg, UIntPtr wParam, string lParam, uint flags, uint timeout, out UIntPtr result);'
      $r = [UIntPtr]::Zero
      [MeshpoolInstall.Win32]::SendMessageTimeout([IntPtr]0xffff, 0x1A, [UIntPtr]::Zero, "Environment", 2, 5000, [ref]$r) | Out-Null
    } catch {}
  }
} finally { $Key.Close() }
if (($env:Path -split ";") -notcontains $Bin) { $env:Path = "$env:Path;$Bin" }
Ok "The meshpool command"
Say ""

# Where the meshpool command keeps its settings: the same rule as config_path() in config.py, not the install folder.
function Get-SettingsFile {
  if ($env:MESHPOOL_CONFIG) { return $env:MESHPOOL_CONFIG }
  if ($env:MESHPOOL_HOME) { return (Join-Path $env:MESHPOOL_HOME "meshpool.config") }
  $Roaming = if ($env:APPDATA) { $env:APPDATA } else { Join-Path $env:USERPROFILE "AppData\Roaming" }
  $Folder = if (Test-Path (Join-Path $Roaming "Meshpool")) { "Meshpool" } else { "meshpool" }   # an older install kept "Meshpool"
  return (Join-Path (Join-Path $Roaming $Folder) "meshpool.config")
}
function Ready {
  $f = Get-SettingsFile
  # An older install kept its settings in $Dir; the first run copies them to the data folder, so they count until then.
  if (-not (Test-Path $f) -and -not $env:MESHPOOL_CONFIG -and -not $env:MESHPOOL_HOME) { $f = Join-Path $Dir "meshpool.config" }
  (Test-Path $f) -and (Select-String -Path $f -Pattern '^(MESHPOOL_API_KEY=.|OPENAI_API_KEY=.|MH_PROVIDER=chatgpt)' -Quiet)
}

# Straight into setup: pick how meshpool runs, where it works, and what it may do. Then the session starts.
if (-not $env:MESHPOOL_NO_SETUP -and -not (Ready)) {
  $env:MESHPOOL_FROM_INSTALLER = "1"
  try { & "$Bin\meshpool.cmd" setup } catch { Say "  ${Dim}Setup did not finish ($($_.Exception.Message)). Run meshpool setup to try again.$Off" }
  Remove-Item Env:\MESHPOOL_FROM_INSTALLER -ErrorAction SilentlyContinue
  Say ""
}
if (Ready) { Say "  ${Blue}meshpool is ready.$Off Go to a project folder and type ${Blue}meshpool$Off" }
else {
  Say "  ${Blue}meshpool is installed.$Off Type ${Blue}meshpool$Off to set it up and start."
  Say ""
  Say "  ${Dim}No key needed to look around. This prices an example, offline, with no model call:$Off"
  & "$Bin\meshpool.cmd" shadow --sample
  Say "  ${Dim}Price your own usage: meshpool shadow FILE.jsonl$Off"
}
Say "  ${Dim}This terminal install cannot recalculate Excel formulas or render decks. The desktop app can: run this with MESHPOOL_APP set to 1.$Off"
Say "  ${Dim}meshpool ui opens the full app in your browser. meshpool setup changes your choices.$Off"
Say ""
} catch {
  $m = if ($_.Exception.Data["meshpool"]) { $_.Exception.Message } else { "The install stopped: $($_.Exception.Message)" }
  Write-Host "  $Red✗$Off $m"
  Write-Host ""
  $global:LASTEXITCODE = 1
  $Failed = $true
} finally {
  if (Test-Path $Tmp) { Remove-Item -Recurse -Force $Tmp -ErrorAction SilentlyContinue }
}
# A failed install must not look like a successful one to `$?`: a silenced non-terminating error sets it to false
# without printing anything (the message was shown above) and without closing the user's window.
if ($Failed) { Write-Error "meshpool was not installed." -ErrorAction SilentlyContinue }
} @args
