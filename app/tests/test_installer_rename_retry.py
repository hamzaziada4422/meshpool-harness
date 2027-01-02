"""The Windows installer's folder swap tries a rename again before it gives up (packaging/nsis/installer.nsi).

0.0.20 release build: the install test listed the install folder while the installer renamed it, the rename failed
and a fresh install rolled back (exit code 2). An antivirus scan of the files just unpacked holds them open the same
way on a user's computer."""
from __future__ import annotations

import re
from pathlib import Path

NSI = (Path(__file__).resolve().parents[2] / "packaging" / "nsis" / "installer.nsi").read_text(encoding="utf-8")


def _block(start: str, end: str) -> str:
    i = NSI.index(start)
    return NSI[i:NSI.index(end, i)]


def test_the_rename_function_retries_a_bounded_number_of_times_and_reports_failure():
    fn = _block("Function MpRename", "FunctionEnd")
    assert re.search(r"Rename \$0 \$1", fn)
    assert re.search(r"IntCmp \$2 (\d+) mp_rename_failed", fn)
    assert int(re.search(r"IntCmp \$2 (\d+)", fn).group(1)) * 500 <= 30_000      # no more than 30 s per folder
    assert "Sleep 500" in fn and "SetErrors" in fn
    assert fn.index("Pop $2", fn.index("mp_rename_failed:")) < fn.index("SetErrors")   # Pop does not clear it


def test_every_folder_swap_goes_through_the_retrying_rename():
    swap = _block("!macro MP_SWAP N", "!macroend")
    assert swap.count("Call MpRename") == 2
    assert not re.search(r"^\s*Rename ", swap, re.M)
    assert '${If} $R9 != "1"' in swap.splitlines()[1]          # after one failure the rest are not tried


FOLDERS = ("app", "runtime", "git", "node", "harness-docs", "bin", "uv")


def test_only_what_this_update_moved_aside_is_put_back():
    """A <name>.old left by an update that was cut off was taken for the version that was there: the rollback deleted the
    working folder and put the leftover in its place. Run for real in release.yml, job installer-test."""
    section = _block('Section "meshpool" SecMain', "SectionEnd")
    first_swap = section.index("!insertmacro MP_SWAP app\n")
    for folder in FOLDERS:
        clear, back = f"!insertmacro MP_CLEAR_OLD {folder}\n", f"!insertmacro MP_ROLLBACK {folder}\n"
        # an update that was cut off is taken back first, then leftovers go, then the new files are unpacked
        assert section.index(back) < section.index('StrCmp $R8 "1" nothing_moved') < section.index(clear)
        assert section.index(clear) < section.index('StrCmp $R9 "1" nothing_moved') < section.index('SetOutPath "$INSTDIR.new"') < first_swap
        assert section.index("  swap_failed:\n") < section.rindex(back) < section.index("  nothing_moved:\n")
    # the mark that the moving began is set when everything is unpacked, and nothing moves without it
    marked = section.index('FileOpen $0 "$INSTDIR.new\\moving" w\n  ${If} ${Errors}\n    Goto nothing_moved\n')
    assert section.index("unpacked:") < marked < first_swap
    gone = section.index('  Call MpRename\n  RMDir /r "$INSTDIR.new"\n  IfFileExists "$INSTDIR.new\\moving" swap_done\n')
    assert section.index("MP_SWAP uv\n") < gone < section.index("MP_DROP_OLD app\n")     # each .old stays as long as the mark
    assert '${ElseIf} ${FileExists} "$INSTDIR.new\\moving"\n' in _block("!macro MP_ROLLBACK N", "!macroend")
    assert "RMDir" not in _block("!macro MP_SWAP N", "!macroend")
    clear = _block("!macro MP_CLEAR_OLD N", "!macroend")       # a <name>.old beside no <name> is the only copy: it stays
    assert clear.index('${If} ${FileExists} "$INSTDIR\\${N}\\*.*"') < clear.index("RMDir /r")


def test_the_way_back_never_deletes_the_folder_and_says_when_it_failed():
    back = _block("!macro MP_ROLLBACK N", "!macroend")
    assert "RMDir" not in back and not re.search(r"^\s*Rename ", back, re.M)
    assert back.count("Call MpRename") == 3
    failed = back.index('    Call MpRename\n    ${If} ${Errors}\n      StrCpy $R8 "1"\n')
    # an old one that cannot be moved leaves the new one in its place: an app without its runtime does not start
    assert failed < back.index('StrCpy $0 "$INSTDIR.new\\${N}"') < back.rindex('StrCpy $1 "$INSTDIR\\${N}"') < back.rindex("Call MpRename")
    failed = _block("  nothing_moved:\n", "  swap_done:")
    assert failed.index('${If} $R8 == "1"') < failed.index("could not be put back") < failed.index("$R7")
    assert failed.index("could not be put back") < failed.index('RMDir /r "$INSTDIR.new"')     # the next try needs it


def test_the_launcher_is_moved_like_the_folders_and_comes_back_when_an_install_fails():
    """It was deleted first and the new one renamed without a look: a scanner that held the new one left no Meshpool.exe."""
    section, back = _block('Section "meshpool" SecMain', "SectionEnd"), _block("!macro MP_LAUNCHER_BACK", "!macroend")
    assert 'Delete "$INSTDIR\\Meshpool.exe"' not in section and not re.search(r'^\s*Rename "[^"]*Meshpool\.exe"', section, re.M)
    aside, new = section.index('StrCpy $1 "$INSTDIR.new\\launcher.old"'), section.index('StrCpy $0 "$INSTDIR.new\\Meshpool.exe"')
    assert section.index("MP_SWAP uv\n") < aside < new < section.index('StrCpy $0 "$INSTDIR.new\\moving"')
    assert section[aside:].count("    Call MpRename\n    IfErrors swap_failed\n") == 1
    assert section[new:].count("\n  Call MpRename\n  IfErrors swap_failed\n") == 1
    assert section.count("!insertmacro MP_LAUNCHER_BACK\n") == 2 and 'StrCpy $R8 "1"' in back
    for start in (section.index("!insertmacro MP_LAUNCHER_BACK"), section.rindex("!insertmacro MP_LAUNCHER_BACK")):
        assert section[:start].rstrip().endswith("!insertmacro MP_ROLLBACK uv")


def test_an_install_that_failed_says_whether_there_is_a_version():
    """"Nothing was changed" stood there after an older update had been taken back, and on a computer without meshpool."""
    section = _block('Section "meshpool" SecMain', "SectionEnd")
    there, none = section.index('StrCpy $R7 "The previous version was kept."'), section.index('StrCpy $R7 "meshpool is not installed."')
    assert section.index("MP_ROLLBACK uv\n") < section.index('${If} ${FileExists} "$INSTDIR\\app\\*.*"\n  ${AndIf} ${FileExists} "$INSTDIR\\Meshpool.exe"') < there < none < section.index("MP_CLEAR_OLD app\n")
    said = re.findall(r'MessageBox [^"]*"([^"]*)"', section)
    assert [s.endswith("$R7") for s in said if "could not be unpacked" in s or "could not be installed" in s] == [True, True]
    assert "Nothing was changed" not in section
