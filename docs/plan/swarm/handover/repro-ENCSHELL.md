# ENCSHELL: a shell step can ruin a text file in an old encoding, and nobody is told

Found on 23 December in 121 Work sessions with a scripted model, on Linux. Failing tests: `repro-ENCSHELL-tests.py.txt` (26 fail, 7 guards pass; goes to `app/tests/test_shell_encodings_g8.py`). Rough trial of the fix: `repro-ENCSHELL-proto.py.txt`.

- A Work chat has no `write_file` or `edit`, but usually has `apply_patch`, which keeps the encoding. A spreadsheet request got only `exec_command`. The damage comes when the model picks the shell.
- `errors="replace"` or `"ignore"` and writing UTF-8: every Arabic letter is lost. Reading as latin-1 and writing UTF-8, or `sed '2s/.*/Arabic/'`: damaged. Reading right and writing UTF-8, or a heredoc: readable, but another encoding. No encoding named: fails before writing, file intact.
- The step says exit 0, the reply says done, the preview shows the damage as normal text, and the changes view shows the healthy "before" as question marks too (`Checkpoints._text` decodes as UTF-8 only).
- Undo restores the file exactly when it is in the chat's folder. A file on the Desktop is not restored: all letters are lost for good.
- `sed` that matches nothing still gives a file card marked new.

## Proposed fix

`Checkpoints.tool` (checkpoints.py) already has the bytes from before and after every shell step. It hands the changed pairs to one new function in its own module, which acts only on files that were not UTF-8 before:

- whole text, now UTF-8: written back in the old encoding with `_encode_as`, unless a conversion was meant (`text_guess.to_utf8`);
- letters replaced by U+FFFD, a wrong reading, two encodings in one file, broken UTF-16: the earlier bytes go back and the model is told which encoding to use. Only when the command names the file, the new content is text, and the folder is not a Git repository; otherwise it only says so;
- letters simply gone: it only says so.

The hook in `agent/core.py` is two lines in `_run_tool` around `cp_ctx`. Writes go through `cp.own_write`, so Undo still works. Files outside the chat's folder need a copy from before the step; at the least Undo must name them, as `_note_outside` does.

Not checked: Windows, PowerShell, the Mac `sed`, real Excel or Notepad, how often real models pick the shell.
