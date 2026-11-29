# Helper for the Meshpool installer and uninstaller. They unpack it to a temporary folder and run its text through
# -Command (see the WinSetup macro in installer.nsi), passing the inputs as MP_STOP, MP_ADDPATH and MP_REMOVEPATH
# environment variables, or as these parameters:
#   -Stop DIR               close every program running from DIR (the app, its Python, Node, Git), so files can go
#   -AddPath DIR            put DIR first on the user's Path, and take off every folder that would answer `meshpool`
#                           before it (one that holds Meshpool.exe: this install folder or an older one)
#   -RemovePath "A;B"       take these folders off the user's Path
# Folders are compared as Windows sees them: %VARIABLES% expanded, case and a trailing backslash ignored (the same
# rules as app/meshpool_harness/winpath.py). Windows tries .COM, .EXE and .BAT before .CMD in every Path folder, so a
# folder with Meshpool.exe in front of bin made `meshpool` (any capitalisation) open the desktop app.
# The Path is read and written as stored in the registry (%VARIABLES% stay unexpanded) and kept as REG_EXPAND_SZ.
# Keep this file plain ASCII: Windows PowerShell reads a script without a byte order mark in the ANSI code page.
param([string]$Stop = $env:MP_STOP, [string]$AddPath = $env:MP_ADDPATH, [string]$RemovePath = $env:MP_REMOVEPATH)
$ErrorActionPreference = "Continue"

function Norm([string]$p) { $p.Trim().TrimEnd("\") }
function Folder([string]$p) { ([Environment]::ExpandEnvironmentVariables($p.Trim().Trim('"'))).Replace("/", "\").TrimEnd("\").ToLower() }
function AnswersMeshpool([string]$p) {
  $f = Folder $p
  if (-not $f) { return $false }
  foreach ($ext in @(".com", ".exe", ".bat")) {
    if (Test-Path -LiteralPath ($f + "\meshpool" + $ext) -PathType Leaf) { return $true }
  }
  return $false
}

if ($Stop) {
  # Only Meshpool's own programs: the install folder may be one the user shares with other software.
  $root = (Norm $Stop) + "\"
  $ours = @("runtime\", "node\", "git\", "app\", "bin\", "uv\") | ForEach-Object { $root + $_ }
  $procs = @(Get-CimInstance Win32_Process | Where-Object {
      $exe = $_.ExecutablePath
      $exe -and (($exe -ieq ($root + "Meshpool.exe")) -or
                 @($ours | Where-Object { $exe.StartsWith($_, [StringComparison]::OrdinalIgnoreCase) }).Count) })
  foreach ($p in $procs) { Stop-Process -Id $p.ProcessId -Force -ErrorAction SilentlyContinue }
  if ($procs.Count) { Start-Sleep -Milliseconds 800 }      # let Windows release the files they held
}

if ($AddPath -or $RemovePath) {
  $key = [Microsoft.Win32.Registry]::CurrentUser.CreateSubKey("Environment")
  try {
    $cur = [string]$key.GetValue("Path", "", [Microsoft.Win32.RegistryValueOptions]::DoNotExpandEnvironmentNames)
    $drop = @($RemovePath -split ";" | Where-Object { $_.Trim() } | ForEach-Object { Folder $_ })
    $bin = if ($AddPath) { Folder $AddPath } else { "" }
    $parts = @($cur -split ";" | Where-Object {
        $_.Trim() -and ($drop -notcontains (Folder $_)) -and
        (-not $AddPath -or (((Folder $_) -ne $bin) -and -not (AnswersMeshpool $_))) })
    if ($AddPath) { $parts = @($AddPath) + $parts }
    $new = $parts -join ";"
    if ($new -ne $cur) {
      if ($new) { $key.SetValue("Path", $new, [Microsoft.Win32.RegistryValueKind]::ExpandString) }
      else { $key.DeleteValue("Path", $false) }
      try {   # tell Explorer, so terminals opened from now on see the new Path
        Add-Type -Namespace MeshpoolSetup -Name Win32 -MemberDefinition '[DllImport("user32.dll", CharSet = CharSet.Unicode)] public static extern IntPtr SendMessageTimeout(IntPtr hWnd, uint Msg, UIntPtr wParam, string lParam, uint flags, uint timeout, out UIntPtr result);'
        $r = [UIntPtr]::Zero
        [MeshpoolSetup.Win32]::SendMessageTimeout([IntPtr]0xffff, 0x1A, [UIntPtr]::Zero, "Environment", 2, 5000, [ref]$r) | Out-Null
      } catch {}
    }
  } finally { $key.Close() }
}
