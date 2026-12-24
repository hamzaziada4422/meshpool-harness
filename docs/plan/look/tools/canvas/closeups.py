"""closeups.py PAGE: close-ups of look/PAGE/project with every upload shown (the ready-made look only does the first page)."""
import sys,importlib.util
P='/mnt/skills/examples/artifact-emulator/scripts/auto_look.py'
s=importlib.util.spec_from_file_location('al',P);m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
pg=sys.argv[1];R='/opt/frame-emulator/run/'
def ready(ap,a):
    a.type_files=R+'type-u1z3lvcw';a.contract='0.2.47';a.project=f'{sys.path[0]}/look/{pg}/project' if 0 else '/tmp/claude-0/s/902048073240/scratchpad/canvas2/look/%s/project'%pg
    a.uploads=R+'uploads/1ffc018b-7267-42ac-a42f-6bc221b7563b'
    a.plan=m.load_close_ups().plan(a.project,a.uploads,a.theme,'/tmp/claude-0/s/902048073240/scratchpad/canvas2/look/%s.shown'%pg);a.click=[]
m.take_ready=ready
sys.exit(m.see_cli(['--artifact','1ffc018b-7267-42ac-a42f-6bc221b7563b']))
