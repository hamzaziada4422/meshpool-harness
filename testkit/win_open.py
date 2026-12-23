"""Temporary: does a program the app opens a file with (PowerPoint, the browser, the installer) end with the app?"""
import os, subprocess, sys, tempfile, time, winreg
APP = sys.argv[1]; T = tempfile.mkdtemp(); sys.path.insert(0, APP)
prog = os.path.join(T, "viewer.py")
open(prog, "w").write("import sys,time\nfor i in range(40):\n    open(sys.argv[1]+'.beat','a').write('x'); time.sleep(0.5)\n")
def reg(k, v):
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, "Software\\Classes\\" + k) as h: winreg.SetValueEx(h, None, 0, winreg.REG_SZ, v)
reg(".mpprobe", "mpprobe"); reg("mpprobe\\shell\\open\\command", f'"{sys.executable}" "{prog}" "%1"')
HEAD = "import os,sys,time,subprocess; sys.path.insert(0, sys.argv[1]); import meshpool_harness; from meshpool_harness import winjob; f=sys.argv[2]\n"
WAYS = {
 "startfile": "os.startfile(f)",
 "startfile, door open": "winjob.door().__enter__(); os.startfile(f)",
 "startfile, silent door": "k=winjob._kernel32(); winjob._limits(k, winjob._APP['job'], 0x2000|0x800|0x1000); os.startfile(f); winjob._limits(k, winjob._APP['job'], 0x2000)",
 "explorer.exe": "subprocess.Popen(['explorer.exe', f])",
}
print("explorer running:", "explorer.exe" in subprocess.run(["tasklist"], capture_output=True, text=True).stdout)
def size(f):
    try: return os.path.getsize(f + ".beat")
    except OSError: return 0
for nested in (False, True):
    for name, code in WAYS.items():
        f = os.path.join(T, f"{abs(hash((name, nested)))}.mpprobe"); open(f, "w").write("x")
        body = HEAD + code + "\nprint('ok', flush=True); time.sleep(60)"
        if nested: body = HEAD + "p=subprocess.Popen([sys.executable,'-c'," + repr(body) + ",sys.argv[1],f]); time.sleep(60)"
        p = subprocess.Popen([sys.executable, "-c", body, APP, f], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        end = time.time() + 20
        while size(f) < 3 and time.time() < end: time.sleep(0.2)
        had = size(f); p.kill(); p.wait(); time.sleep(1); a = size(f); time.sleep(2.5); b = size(f)
        print(f"{'helper' if nested else 'app':7} {name:24} opened {had > 0}  still running after the app ended: {b > a}", flush=True)
