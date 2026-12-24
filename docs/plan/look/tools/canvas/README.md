# Canvas 2: "meshpool look: the screens"
Slug 1ffc018b-7267-42ac-a42f-6bc221b7563b, https://claude.ai/artifact/4x5MUtViVpGNBjyJXxrqVC, private. Never create another, never share, never delete.
Versions: 1798065232-4a99 first fill (core 22). 1798070503-4e5d added start 34, talk 28, whole 46 (130 boards, 68 uploads). Still to come: files, trust.

Add an area (run everything in this folder):
1. `python3 newpics.py AREA` copies new pictures and prints lists for upload_asset. Upload, look at the pictures once.
2. Write `pairs-AREA.txt` (first 8 of source_sha256, opaque_id), then `python3 addblobs.py pairs-AREA.txt`: it checks by sha256.
3. read_file project/canvas.json, save the text as `canvas-live.json`: people may have moved things. build.py keeps all that is there.
4. In areas.py add the area to AREAS (rows, titles, sticky text). A new page is put after the live ones: move files and trust before whole in `pages` by hand in build.py. Order: start "Home and first run", talk "Message box and replies", files "Files and viewer", trust "Permissions and settings", whole "Projects, code, Arabic". Prefix = area + "-" (stems are unique over the canvas). Plain titles. Run it.
5. `NODE_PATH=/opt/node-tools/node_modules /home/user/meshpool-harness/testkit/heavy.sh node draw.js project drawn`, then `python3 compare.py AREA AREA-`: all "same".
6. publish_files, mode patch, base_version from get_artifact: canvas.json and the NEW boards only, as project/NAME. Never resend old boards without reading them first: the owner may have edited them.
7. auto_look.py see. It loads only 20 uploads, so blank pictures and ticks there are no fault when list_assets shows them.

What the format forced: asset/NAME.png became /_blob/ID; the one data: address (the tick) became the upload tick.svg; Home is Main.dc.html. Nothing else.
Layout: 80 between boards, rows 420 below the last, title1 notes 240 above a row (id PAGE-rowN), green sticky core-passed at x -760.

Look at one page close up: make look/PAGE/project (only that page's boards and notes in canvas.json, see the first look), run the look once with --artifact, `uploads.py < look/req.json` gives it every picture, then `python3 -B closeups.py PAGE` twice (32 boards a run). Then no picture is missing.
Copies of the sources for the repository: docs/plan/look/boards/screens/<area>/ (system, start, talk, whole done).
