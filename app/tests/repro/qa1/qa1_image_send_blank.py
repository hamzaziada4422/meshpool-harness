"""Repro: attach a PNG scan, press Enter: the user's own message does not show for several seconds.
Run: python3 qa1_image_send_blank.py PORT (a mock-model app from testkit/dev_app.sh) ; needs an image path in argv[2]. Prints the seconds until the message shows (expect < 1)."""
import sys, time
from qa1_lib import S
s = S(int(sys.argv[1])); pg = s.pg
pg.evaluate("document.querySelector('#oDone')?.click()"); pg.wait_for_timeout(500)
pg.set_input_files('#fileIn', [sys.argv[2]]); pg.wait_for_timeout(1500)
pg.fill('#input', 'Extract the net income for 2025 and 2024.')
t = time.time(); pg.keyboard.press('Enter'); seen = None
while time.time() - t < 30:
    pg.wait_for_timeout(250)
    if 'Extract the net income' in pg.inner_text('body').split('Settings')[-1]: seen = time.time() - t; break
print('message visible after', seen); s.shot('repro_image_send_blank'); s.close()
sys.exit(0 if seen is not None and seen < 2 else 1)
