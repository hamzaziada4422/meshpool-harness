"""Repro: Projects > New project > Create project with an empty name closes the dialog with no message and no project.
Run: python3 qa1_empty_project_name.py PORT. Exit 1 = bug present."""
import sys
from qa1_lib import S
s = S(int(sys.argv[1])); pg = s.pg
pg.evaluate("document.querySelector('#oDone')?.click()"); pg.click('text=Projects'); pg.wait_for_timeout(600)
pg.locator('button:has-text("New project")').first.click(); pg.wait_for_timeout(600)
pg.click('text=Create project'); pg.wait_for_timeout(800)
body = pg.inner_text('body'); s.shot('repro_empty_project')
dialog_open = pg.locator('text=Create project').count() > 0
feedback = any(w in body.lower() for w in ('name', 'enter', 'required', 'give'))
print('dialog still open:', dialog_open, 'feedback shown:', feedback); s.close()
sys.exit(0 if (dialog_open or feedback) else 1)
