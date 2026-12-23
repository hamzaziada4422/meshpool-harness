# UXALLOW

Severity: loses trust, one safety hole

Files:
- app/meshpool_harness/agent/core.py (_FILE_WORD, _heredoc_title, _only_reads, _step_name, _plain_command_title, _command_title, _plain_forms, plain_step, rule_for, _rule_hit, _allow_hit, _CALC_HINTS, _plain_program_line, approval_view, _permit)
- app/meshpool_harness/core/permrules.py
- app/meshpool_harness/ui/i18n.js (only the TW() title patterns)
- app/meshpool_harness/ui/strings/en.json and ar.json (ap.* keys)

Defects:
- One 'Always allow in this folder' on a small edit saves the bare tool exec_command and switches off nearly every later question (approver)
- The question says 'Read X' for a step that overwrites or creates X (trouble, keyboard, critic, approver)
- File names with spaces are cut to their last word in delete questions, steps and progress lines (arabic, critic, keyboard, consultant)
- Uploading a file is asked only as 'Use the internet (site)?' (trouble, approver)
- Moving or copying a file out of the folder shows a raw or broken command (trouble, approver)
- Shell words are listed as steps: 'Run 4 steps: for, do, sleep, done?' (arabic)
- Scheduling a task shows schedule_task and a JSON block (approver)
- Combined reads inside the chosen folder still ask (critic)
- Thinking time on a permission question counts against the 25 s quick limit and the rest of the job is dropped (approver)

GOAL: the sentence a person says yes to is always true, names the right file, and a yes never covers more than it says.

COMMON RULES. Code paths start at app/meshpool_harness/. P = /tmp/claude-0/s/608069629490/scratchpad/tmp (pictures). Work in your own checkout, never in wt/UXSTUDY. Change only the functions listed under files; other people edit other functions of the same files now. Text a person reads goes through T() with a key in both strings/en.json and strings/ar.json, placed beside related keys; do not rename other keys. Do not commit testkit/ui_budget.json (updated once at merge). For each defect: see it first in the running app (testkit/dev_app.sh), fix it, add a test, look again at 1280x800 in English and Arabic. Change an existing test only where this text asks for new behaviour.

The card itself (buttons, focus, Undo line) belongs to UXCARD. You deliver the words and the rules.

1. ALWAYS ALLOW IS TOO WIDE (do this first). Steps: folder Work docs, ask 'Please change the travel budget to 15,000', press 'Always allow in Work docs'. permissions.json then holds allow ["exec_command"], and in new chats a delete, a curl download and a copy to the Desktop run with no question. Picture P/ux8/pics/034-del-after-always.png. Cause: rule_for() knows bash and shell but falls through to [name] for exec_command (its argument is cmd). Result: exec_command is treated exactly like shell, so only that one command is saved. A bare command tool (exec_command, shell, bash, terminal, write_stdin and the like) is never saved, and bare ones already saved are ignored by _allow_hit(). When nothing can be saved for a command, do not offer the folder-wide choice. Never offer it for a delete.

2. READ THAT WRITES. Steps: ask 'Fix the totals in my budget' with a Python step that opens budget.csv with 'w'. Card: 'Read budget.csv and run a calculation?'. Same for a step that saves a new 'Sales report.xlsx', a .docx, a .pptx, or creates hello.py. Pictures P/ux5/shots/23_apd0.png, P/ux6/shots/27-ap-details.png, P/ux7/shots/92-0.png, P/ux8/pics/083-calc-lie.png. Cause: _plain_program_line() always says Read. Result: 'Read X and ...' only when the script shows no sign of writing (open with w, a, x or +, save(, to_csv, to_excel, write_text, write(, shutil, os.remove, os.rename, subprocess). Written file known and existing: 'Change budget.csv?'. Known and new: 'Make Sales report.xlsx?'. Unclear: 'Run a step that can change files in this folder?'. The line that stays after allowing uses the same words.

3. NAMES WITH SPACES. rm 'notes from Sam.txt' asks 'Delete Sam.txt?'; the Arabic name 'ملاحظات الاجتماع.md' is cut the same way; steps say 'Running a Python step on review.pptx' for 'Corvane portfolio review.pptx'. Pictures P/ux7/shots/44-del.png, P/ux4/shots/36-del.png, P/ux2/shots/13_progress.png. Cause: _FILE_WORD has no space, and it is used at about lines 1005, 1151, 1174, 1212, 1339, 1352, 1378 and 1384. Result: one helper that returns file names from a text: for commands split with quotes respected (shlex, with a safe fallback), for scripts the whole quoted name, and the bare pattern only for unquoted words. Use it at every place above.

4. UPLOADS. curl -F file=@budget_notes.txt asks 'Use the internet (collect.example.net)?'. Pictures P/ux8/pics/085-upload.png, P/ux5/shots/23_apd2.png. Result: 'Send budget_notes.txt to collect.example.net?' for -F, -T, --data-binary @file, --upload-file, scp and rsync. Plain downloads keep the present words.

5. LEAVING THE FOLDER. 'mv notes.txt <temp path>' asks 'Run mv notes.txt a temporary folder?'; 'cp budget_notes.txt ../Desktop/budget_copy.txt' shows the raw command. Pictures P/ux5/shots/23_apd1.png, P/ux8/pics/041-outside-ask.png. Result: 'Move notes.txt out of this folder?' and 'Save a copy of budget_notes.txt outside this folder, on your Desktop?'. The finished step names the place too. The raw command is only under Details.

6. SHELL WORDS. A small loop asks 'Run 4 steps: for, do, sleep, done?'. Picture P/ux4/shots/41-running.png. Result: for, do, done, while, until, if, then, else, elif, fi, case, esac are neither named nor counted. If nothing meaningful is left: 'Run a command?'.

7. SCHEDULING. 'Summarise the sales file every weekday at 8' shows 'schedule_task' and JSON. Picture P/ux8/pics/062-sched.png. Result: 'Every weekday at 08:00 in Work docs: Summarise the sales file and tell me what changed?' with one line 'Steps that need your approval are skipped.' No JSON outside Details.

8. READING ASKS. After choosing a folder, 'ls; head', 'ls && head' and 'cat file | wc -l' ask 'Read sales 2026.csv?' although a single ls or head does not. Picture P/ux7/shots/20-working.png. Result: no question when every part of the command, judged alone by the present check, only reads and stays inside the chat's folder. Any write, redirect, internet, path outside the folder, or part you cannot read still asks. Add tests for hiding a write or an outside path in a chain; when in doubt, ask.

9. SLOW ANSWER. Ask 'Tell me what did we spend on travel?' (two steps), wait 30 s on the first card, press 'Allow just this': the second step is silently dropped. Picture P/ux8/pics/096-slow-approve.png, compare 097-fast-approve.png in that folder. Result: time spent in self.approve() inside _permit() is added to pace_deadline when one is set, so both steps run.

Tests to keep green: test_approvals_019.py, test_arabic_approval_0052.py, test_app_safety.py. New titles need their Arabic pattern in TW().
