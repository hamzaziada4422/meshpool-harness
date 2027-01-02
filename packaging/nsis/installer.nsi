Unicode true
!include "MUI2.nsh"
!include "LogicLib.nsh"
Name "meshpool"
OutFile "Meshpool Setup.exe"
; New installs go to a lowercase folder. An existing install keeps its folder: InstallDirRegKey below reads it, and
; the in-app update passes it with /D (NTFS ignores case, so "Meshpool" and "meshpool" are the same folder anyway).
InstallDir "$LOCALAPPDATA\Programs\meshpool"
InstallDirRegKey HKCU "Software\Meshpool" "InstallDir"
RequestExecutionLevel user
SetCompressor /SOLID lzma

; The version placeholders are filled in by packaging/build_all.py from app/meshpool_harness/__init__.py.
BrandingText "meshpool @VERSION@@BETA@"
VIProductVersion "@VERSION_NUM@.0"
VIAddVersionKey "ProductName" "meshpool"
VIAddVersionKey "FileDescription" "meshpool setup"
VIAddVersionKey "FileVersion" "@VERSION@"
VIAddVersionKey "ProductVersion" "@VERSION@"
VIAddVersionKey "CompanyName" "meshpool"
VIAddVersionKey "LegalCopyright" "Copyright 2026 meshpool."

!define MUI_ICON "Meshpool\Meshpool.ico"
!define MUI_UNICON "Meshpool\Meshpool.ico"
!define MUI_ABORTWARNING
!define MUI_WELCOMEPAGE_TITLE "Install meshpool"
!define MUI_WELCOMEPAGE_TEXT "meshpool is a coding and cowork agent that runs on your computer with your meshpool API key.$\r$\n$\r$\nEverything is included: the app, the meshpool code, meshpool work, Pi and Hermes agents (LibreOffice is inside, nothing downloads later; Codex and OpenCode run on demand and download when first used), browser use, computer use, Office files, connectors for GitHub, Jira, Linear, Notion and more, and the meshpool command for your terminal. Nothing else to install, and no administrator rights needed.$\r$\n$\r$\nmeshpool is open source under the Apache 2.0 license, except the built-in slide library, which is think-cell material included with think-cell's permission and not for reuse outside meshpool. Details are in About > Third-party software."
!define MUI_FINISHPAGE_RUN "$INSTDIR\Meshpool.exe"
!define MUI_FINISHPAGE_RUN_TEXT "Open meshpool now"
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"

!include "winsetup.nsh"

; folder swap helpers for the staged install (see the main section)
; IfErrors also CLEARS the error flag, so each step records a failure in $R9 (checked once after every swap):
; relying on the flag alone lost a failed rename and left a mix of old and new folders.
; A folder cannot be renamed while anything holds a file or folder inside it open: an antivirus scan of the files
; just unpacked, a program listing the folder (the 0.0.20 release build: the install test's size check made a fresh
; install fail and roll back). MpRename tries again for up to 15 seconds. $0 = from, $1 = to; the error flag is set
; when every try failed.
Function MpRename
  Push $2
  StrCpy $2 0
  mp_rename_try:
    ClearErrors
    Rename $0 $1
    IfErrors 0 mp_rename_done
    IntOp $2 $2 + 1
    IntCmp $2 30 mp_rename_failed
    Sleep 500
    Goto mp_rename_try
  mp_rename_failed:
    Pop $2
    SetErrors
    Return
  mp_rename_done:
    Pop $2
FunctionEnd

; <name>.old can also be left over from an update that was cut off while it cleaned up. It is removed before anything is
; moved. Where the folder itself is missing, <name>.old is the only copy there is: it stays, and is put back when a swap fails.
!macro MP_CLEAR_OLD N
  ${If} ${FileExists} "$INSTDIR\${N}\*.*"
    RMDir /r "$INSTDIR\${N}.old"
    ${If} ${FileExists} "$INSTDIR\${N}.old\*.*"
      StrCpy $R9 "1"
    ${EndIf}
  ${EndIf}
!macroend
; once one swap failed, the rest are not tried (each would wait out its retries); swap_failed puts back what moved
!macro MP_SWAP N
  ${If} $R9 != "1"
    ${If} ${FileExists} "$INSTDIR\${N}\*.*"
      StrCpy $0 "$INSTDIR\${N}"
      StrCpy $1 "$INSTDIR\${N}.old"
      Call MpRename
      ${If} ${Errors}
        StrCpy $R9 "1"
      ${EndIf}
    ${EndIf}
    ${If} $R9 != "1"
      StrCpy $0 "$INSTDIR.new\${N}"
      StrCpy $1 "$INSTDIR\${N}"
      Call MpRename
      ${If} ${Errors}
        StrCpy $R9 "1"
      ${EndIf}
    ${EndIf}
  ${EndIf}
!macroend
!macro MP_DROP_OLD N
  RMDir /r "$INSTDIR\${N}.old"
!macroend
; <name>.old is the version that was there when the folder is missing, or when its new one has left the staging folder after
; the moving began ("moving" stands there from then on; before that a folder can be missing because it is not unpacked yet).
; In every other case <name>.old is an older leftover.
!macro MP_ROLLBACK N
  StrCpy $0 "0"
  ${If} ${FileExists} "$INSTDIR\${N}.old\*.*"
    ${IfNot} ${FileExists} "$INSTDIR\${N}\*.*"
      StrCpy $0 "1"
    ${ElseIf} ${FileExists} "$INSTDIR.new\moving"
    ${AndIfNot} ${FileExists} "$INSTDIR.new\${N}\*.*"
      StrCpy $0 "1"
    ${EndIf}
  ${EndIf}
  ${If} $0 == "1"
    ; moved away whole, not deleted in place: a file that is open would leave half a folder in the way
    ${If} ${FileExists} "$INSTDIR\${N}\*.*"
      StrCpy $0 "$INSTDIR\${N}"
      StrCpy $1 "$INSTDIR.new\${N}"
      Call MpRename
    ${EndIf}
    StrCpy $0 "$INSTDIR\${N}.old"
    StrCpy $1 "$INSTDIR\${N}"
    Call MpRename
    ${If} ${Errors}
      StrCpy $R8 "1"
      ; the old one cannot be moved now: the new one takes the free place, so that there is always one. The mark and the
      ; empty place in the staging folder tell the next try to put the old one back.
      ${If} ${FileExists} "$INSTDIR.new\moving"
      ${AndIf} ${FileExists} "$INSTDIR.new\${N}\*.*"
        StrCpy $0 "$INSTDIR.new\${N}"
        StrCpy $1 "$INSTDIR\${N}"
        Call MpRename
      ${EndIf}
    ${EndIf}
  ${EndIf}
!macroend

; the launcher that was moved aside, when there is none in its place
!macro MP_LAUNCHER_BACK
  ${If} ${FileExists} "$INSTDIR.new\launcher.old"
  ${AndIfNot} ${FileExists} "$INSTDIR\Meshpool.exe"
    StrCpy $0 "$INSTDIR.new\launcher.old"
    StrCpy $1 "$INSTDIR\Meshpool.exe"
    Call MpRename
    ${If} ${Errors}
      StrCpy $R8 "1"
    ${EndIf}
  ${EndIf}
!macroend

Section "meshpool" SecMain
  InitPluginsDir
  File "/oname=$PLUGINSDIR\winsetup.ps1" "winsetup.ps1"
  ; close a running copy (the app and everything it started from this folder) so its files can be replaced
  nsExec::Exec 'taskkill /F /IM Meshpool.exe'
  Pop $0
  ; WinSetup's Stop step closes the app's own Python, Node and Git (they hold files in runtime and node open): only
  ; programs in the install folder, never this installer or the update helper (taskkill /T could reach those). It
  ; gets the folder in an environment variable, so a folder name with an apostrophe is safe (PA-packaging-20: an
  ; inline PowerShell command with '$INSTDIR\' in quotes broke on one).
  !insertmacro WinSetup "$INSTDIR" "" ""
  ; Stage the new program files beside the install folder first, then swap folder by folder (the old one is kept as
  ; <name>.old until every swap worked, and put back if one fails). A failure halfway (power loss, a locked file, a full
  ; disk) therefore leaves a working install instead of a half-deleted one. The user's settings live in %APPDATA%\Meshpool.
  StrCpy $R9 "0"     ; 1: this update cannot go on
  StrCpy $R8 "0"     ; 1: a folder could not be put back
  ; Put back first what an update that was cut off had moved aside, so that this one starts from a whole version and
  ; leaves one when it fails too.
  !insertmacro MP_ROLLBACK app
  !insertmacro MP_ROLLBACK runtime
  !insertmacro MP_ROLLBACK git
  !insertmacro MP_ROLLBACK node
  !insertmacro MP_ROLLBACK harness-docs
  !insertmacro MP_ROLLBACK bin
  !insertmacro MP_ROLLBACK uv
  !insertmacro MP_LAUNCHER_BACK
  StrCmp $R8 "1" nothing_moved
  ${If} ${FileExists} "$INSTDIR\app\*.*"
  ${AndIf} ${FileExists} "$INSTDIR\Meshpool.exe"          ; it comes last: without it a first install was cut off
    StrCpy $R7 "The previous version was kept."
  ${Else}
    StrCpy $R7 "meshpool is not installed."
  ${EndIf}
  !insertmacro MP_CLEAR_OLD app
  !insertmacro MP_CLEAR_OLD runtime
  !insertmacro MP_CLEAR_OLD git
  !insertmacro MP_CLEAR_OLD node
  !insertmacro MP_CLEAR_OLD harness-docs
  !insertmacro MP_CLEAR_OLD bin
  !insertmacro MP_CLEAR_OLD uv
  StrCmp $R9 "1" nothing_moved
  RMDir /r "$INSTDIR.new"
  SetOutPath "$INSTDIR.new"
  !if /FileExists "7zr.exe"
    ; The release build appends the program files, as one 7z archive, to the end of this installer file (the NSIS
    ; stub reads only its own part: "you can tack stuff on the end and it'll still work"). They are not inside
    ; NSIS's data block: a 700 MB block made NSIS hang (solid compression decompresses it to a temp file) and
    ; makensis run out of memory. 7-Zip's 7zr.exe (LGPL, see THIRD_PARTY_NOTICES.md) unpacks them straight from
    ; this file, so nothing is copied to a temporary folder first.
    File "/oname=$PLUGINSDIR\7zr.exe" "7zr.exe"
    DetailPrint "Unpacking meshpool. This takes a minute or two."
    nsExec::ExecToLog '"$PLUGINSDIR\7zr.exe" x -y -bso0 -bsp0 -t7z "-o$INSTDIR.new" "$EXEPATH"'
    Pop $0
    StrCmp $0 "0" unpacked
    StrCmp $0 "1" unpacked        ; 1 is a warning only, for example the signature a signed installer carries after the archive
      SetOutPath "$PLUGINSDIR"         ; Windows keeps the folder a program works in
      RMDir /r "$INSTDIR.new"
      MessageBox MB_OK|MB_ICONSTOP "meshpool could not be unpacked (code $0). The disk may be full. $R7" /SD IDOK
      Abort
    unpacked:
  !else
    File /r "Meshpool\*.*"
  !endif
  SetOutPath "$INSTDIR"
  ClearErrors
  FileOpen $0 "$INSTDIR.new\moving" w
  ${If} ${Errors}
    Goto nothing_moved
  ${EndIf}
  FileClose $0
  !insertmacro MP_SWAP app
  !insertmacro MP_SWAP runtime
  !insertmacro MP_SWAP git
  !insertmacro MP_SWAP node
  !insertmacro MP_SWAP harness-docs
  !insertmacro MP_SWAP bin
  !insertmacro MP_SWAP uv
  StrCmp $R9 "1" swap_failed
  ${If} ${FileExists} "$INSTDIR\Meshpool.exe"
    StrCpy $0 "$INSTDIR\Meshpool.exe"
    StrCpy $1 "$INSTDIR.new\launcher.old"
    Call MpRename
    IfErrors swap_failed
  ${EndIf}
  StrCpy $0 "$INSTDIR.new\Meshpool.exe"
  StrCpy $1 "$INSTDIR\Meshpool.exe"
  Call MpRename
  IfErrors swap_failed
  ; older installs had the terminal command next to Meshpool.exe; it now lives in bin
  Delete "$INSTDIR\meshpool.cmd"
  Delete "$INSTDIR\Meshpool.ico"
  Delete "$INSTDIR\LICENSE.txt"
  Rename "$INSTDIR.new\Meshpool.ico" "$INSTDIR\Meshpool.ico"
  IfFileExists "$INSTDIR.new\LICENSE.txt" 0 +2
    Rename "$INSTDIR.new\LICENSE.txt" "$INSTDIR\LICENSE.txt"
  ; All is in place. Without the mark a <name>.old is a leftover and can go; while the mark cannot be taken away (a virus
  ; scanner has it open), the next install would put each <name>.old back, so they stay whole until then.
  StrCpy $0 "$INSTDIR.new\moving"
  GetTempFileName $1 "$INSTDIR.new"      ; a name that is free: the one an earlier update used may still be open
  Delete $1
  Call MpRename
  RMDir /r "$INSTDIR.new"
  IfFileExists "$INSTDIR.new\moving" swap_done
  !insertmacro MP_DROP_OLD app
  !insertmacro MP_DROP_OLD runtime
  !insertmacro MP_DROP_OLD git
  !insertmacro MP_DROP_OLD node
  !insertmacro MP_DROP_OLD harness-docs
  !insertmacro MP_DROP_OLD bin
  !insertmacro MP_DROP_OLD uv
  Goto swap_done
  swap_failed:
    !insertmacro MP_ROLLBACK app
    !insertmacro MP_ROLLBACK runtime
    !insertmacro MP_ROLLBACK git
    !insertmacro MP_ROLLBACK node
    !insertmacro MP_ROLLBACK harness-docs
    !insertmacro MP_ROLLBACK bin
    !insertmacro MP_ROLLBACK uv
    !insertmacro MP_LAUNCHER_BACK
  nothing_moved:
    ${If} $R8 == "1"            ; the staging folder stays: the next try sees from it what has to be put back
      MessageBox MB_OK|MB_ICONSTOP "meshpool could not be updated, and a part of the previous version could not be put back: a file in $INSTDIR is in use. Restart the computer and run this installer again." /SD IDOK
      Abort
    ${EndIf}
    RMDir /r "$INSTDIR.new"
    MessageBox MB_OK|MB_ICONSTOP "meshpool could not be installed: a file in $INSTDIR is in use or the disk is full. $R7" /SD IDOK
    Abort
  swap_done:
  ; The uninstaller is written and signed on the build machine (packaging/nsis/uninstaller.nsi) and shipped here, so
  ; it carries a signature. Without the Azure account the build falls back to WriteUninstaller, which writes it on the
  ; user's machine and leaves it unsigned.
  !ifdef MP_SIGNED_UNINSTALLER
    File "/oname=Uninstall Meshpool.exe" "${MP_SIGNED_UNINSTALLER}"
  !else
    WriteUninstaller "$INSTDIR\Uninstall Meshpool.exe"
  !endif
  ; The shortcuts are named "meshpool". Each old one is deleted first (Delete ignores case, so it also takes an older
  ; "Meshpool.lnk"): a file that is overwritten keeps its old spelling, and an update would still show "Meshpool".
  Delete "$SMPROGRAMS\meshpool.lnk"
  CreateShortcut "$SMPROGRAMS\meshpool.lnk" "$INSTDIR\Meshpool.exe" "" "$INSTDIR\Meshpool.ico"
  ; a silent install is an update (or a managed install): it must not bring back a Desktop shortcut the user deleted,
  ; so it only renames one that is there
  ${If} ${Silent}
    ${If} ${FileExists} "$DESKTOP\meshpool.lnk"
      Delete "$DESKTOP\meshpool.lnk"
      CreateShortcut "$DESKTOP\meshpool.lnk" "$INSTDIR\Meshpool.exe" "" "$INSTDIR\Meshpool.ico"
    ${EndIf}
  ${Else}
    Delete "$DESKTOP\meshpool.lnk"
    CreateShortcut "$DESKTOP\meshpool.lnk" "$INSTDIR\Meshpool.exe" "" "$INSTDIR\Meshpool.ico"
  ${EndIf}
  WriteRegStr HKCU "Software\Meshpool" "InstallDir" "$INSTDIR"
  ; the meshpool terminal command: only its own folder goes on the user's PATH, first. Windows tries .EXE before .CMD
  ; in each Path folder, so any folder in front of bin with Meshpool.exe (this install folder, an older install, an
  ; unexpanded %LOCALAPPDATA% spelling of it) opened the app for `meshpool`: winsetup.ps1 takes every such folder off.
  !insertmacro WinSetup "" "$INSTDIR\bin" "$INSTDIR"
  !define UNINST "Software\Microsoft\Windows\CurrentVersion\Uninstall\Meshpool"
  WriteRegStr HKCU "${UNINST}" "DisplayName" "meshpool"
  WriteRegStr HKCU "${UNINST}" "DisplayVersion" "@VERSION@"
  WriteRegStr HKCU "${UNINST}" "Publisher" "meshpool"
  WriteRegStr HKCU "${UNINST}" "DisplayIcon" "$INSTDIR\Meshpool.ico"
  WriteRegStr HKCU "${UNINST}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${UNINST}" "UninstallString" '"$INSTDIR\Uninstall Meshpool.exe"'
  WriteRegDWORD HKCU "${UNINST}" "NoModify" 1
  WriteRegDWORD HKCU "${UNINST}" "NoRepair" 1
  ; meshpool's AppUserModelID (ui/desktop.py WIN_AUMID): toasts sent with it show as "meshpool", not "Windows
  ; PowerShell". The app writes the same key at run time; an unregistered ID makes Windows drop the toast.
  WriteRegStr HKCU "Software\Classes\AppUserModelId\Meshpool.Desktop" "DisplayName" "meshpool"
  WriteRegStr HKCU "Software\Classes\AppUserModelId\Meshpool.Desktop" "IconUri" "$INSTDIR\Meshpool.ico"
SectionEnd

Section "Uninstall"
  InitPluginsDir
  File "/oname=$PLUGINSDIR\winsetup.ps1" "winsetup.ps1"
  ; close the app and everything running from this folder (its Python, Node, Git), or their files stay locked
  nsExec::Exec 'taskkill /F /IM Meshpool.exe'
  Pop $0
  ; WinSetup's Stop step closes the app's own Python, Node and Git (they hold files in runtime and node open): only
  ; programs in the install folder, never this installer or the update helper (taskkill /T could reach those). It
  ; gets the folder in an environment variable, so a folder name with an apostrophe is safe (PA-packaging-20: an
  ; inline PowerShell command with '$INSTDIR\' in quotes broke on one).
  !insertmacro WinSetup "$INSTDIR" "" ""
  Delete "$SMPROGRAMS\meshpool.lnk"
  Delete "$DESKTOP\meshpool.lnk"
  RMDir /r "$INSTDIR\app"
  RMDir /r "$INSTDIR\runtime"
  RMDir /r "$INSTDIR\git"
  RMDir /r "$INSTDIR\node"
  RMDir /r "$INSTDIR\harness-docs"
  RMDir /r "$INSTDIR\bin"
  RMDir /r "$INSTDIR\uv"
  ; what a failed update can leave behind (see the swap in the install section)
  RMDir /r "$INSTDIR.new"
  RMDir /r "$INSTDIR\app.old"
  RMDir /r "$INSTDIR\runtime.old"
  RMDir /r "$INSTDIR\git.old"
  RMDir /r "$INSTDIR\node.old"
  RMDir /r "$INSTDIR\harness-docs.old"
  RMDir /r "$INSTDIR\bin.old"
  RMDir /r "$INSTDIR\uv.old"
  Delete "$INSTDIR\Meshpool.exe"
  Delete "$INSTDIR\meshpool.cmd"
  Delete "$INSTDIR\Meshpool.ico"
  Delete "$INSTDIR\LICENSE.txt"
  Delete "$INSTDIR\Uninstall Meshpool.exe"
  RMDir "$INSTDIR"
  !insertmacro WinSetup "" "" "$INSTDIR\bin;$INSTDIR"
  DeleteRegKey HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\Meshpool"
  DeleteRegKey HKCU "Software\Meshpool"
  DeleteRegKey HKCU "Software\Classes\AppUserModelId\Meshpool.Desktop"
  ; settings and sessions in %APPDATA%\Meshpool are kept on purpose
SectionEnd
