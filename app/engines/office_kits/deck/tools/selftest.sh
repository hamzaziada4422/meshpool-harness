#!/usr/bin/env bash
# Self-test for the deck kit: run once in a new environment before building anything.
# Usage: bash tools/selftest.sh            (from the kit folder)
# Needs: python-pptx, lxml, Pillow, LibreOffice, pdftoppm, and the pptx skill's scripts.
set -e
KIT="$(cd "$(dirname "$0")/.." && pwd)"
K="$KIT/tools/deckkit.py"
S="${PPTX_SKILL_DIR:-$KIT/third_party/pptx}/scripts"
[ -f "$S/add_slide.py" ] || S="/mnt/skills/public/pptx/scripts"
if [ ! -f "$S/add_slide.py" ]; then
  S="$(dirname "$(find / -path /proc -prune -o -name add_slide.py -path '*pptx*' -print 2>/dev/null | head -1)")"
fi
[ -f "$S/add_slide.py" ] || { echo "FAIL: pptx skill scripts not found; set PPTX_SKILL_DIR"; exit 1; }
# LibreOffice: SOFFICE, the meshpool app's bundled copy, /Applications/LibreOffice.app, then PATH (tools/kitenv.py)
eval "$(python3 "$KIT/tools/kitenv.py" --shell)"
PYTHONDONTWRITEBYTECODE=1 python3 "$KIT/tools/kitenv.py" >/dev/null || { echo "FAIL: LibreOffice not found; install it or set SOFFICE"; exit 1; }
W="$(mktemp -d "${TMPDIR:-/tmp}/kit.XXXXXX")"; cd "$W"
echo "== work dir $W, pptx scripts $S"
python3 "$KIT/tests/make_template.py" >/dev/null
python3 -c "import zipfile; zipfile.ZipFile('template.pptx').extractall('un')"
python3 "$S/add_slide.py" un/ slide2.xml --after slide2.xml >/dev/null
python3 "$S/clean.py" un/ >/dev/null
(cd un && zip -qXrDy ../structured.pptx .)
python3 "$K" profile structured.pptx -o profile.json
python3 "$K" fill structured.pptx "$KIT/tests/spec.json" -o out.pptx | grep "chart part was shared, copied first" >/dev/null && echo "ok   fill (shared chart copied)"
python3 "$K" fitcheck out.pptx | grep "OVERFLOW" >/dev/null && echo "ok   fitcheck flags the planted overflow"
python3 "$K" leftovers template.pptx out.pptx >/dev/null && echo "ok   leftovers"
python3 "$K" integrity template.pptx out.pptx | grep "^OK" >/dev/null && echo "ok   integrity"
python3 "$K" numbers out.pptx >/dev/null && echo "ok   numbers"
python3 "$K" place out.pptx "$KIT/house/library/slides/house_neutral/s010.pptx" --slide 3 --x 0 --y 0 --w 13.333 --h 7.5 --clear -o placed.pptx | grep "native chart" >/dev/null && echo "ok   place (house slide with native charts)"
python3 "$K" overlaps placed.pptx --slides 3 --baseline "$KIT/house/library/slides/house_neutral/s010.pptx" --baseline-slide 1 | grep "^0 new" >/dev/null && echo "ok   overlaps against baseline"
python3 "$K" search --kb "$KIT/house/library" --category chart --limit 4 --sheet sheet.jpg >/dev/null && [ -s sheet.jpg ] && echo "ok   search with thumbnail sheet"
python3 "$S/office/validate.py" placed.pptx --original template.pptx | grep "PASSED" >/dev/null && echo "ok   validate.py"
python3 "$S/office/soffice.py" --headless --convert-to pdf placed.pptx >/dev/null 2>&1 && pdftoppm -jpeg -r 40 -f 3 -l 3 placed.pdf r >/dev/null && echo "ok   render"
echo "== Path B: no template"
H="$KIT/house"
python3 -c "import sys; sys.path.insert(0,'$KIT/tools'); import make_house as m; m.keep_slides('$H/house_neutral.pptx',[1,5,11,19],'hb.pptx')"
python3 "$K" fill hb.pptx "$KIT/tests/house_spec.json" -o hout.pptx | grep "value axis bounds" >/dev/null && echo "ok   fill on the house template (fixed chart axis freed)"
python3 "$K" fitcheck hout.pptx --baseline hb.pptx | grep -E "OVERFLOW|TIGHT" >/dev/null && { echo "FAIL fitcheck on house test"; exit 1; } || echo "ok   fitcheck --baseline"
python3 "$K" leftovers hb.pptx hout.pptx | grep "^0 line" >/dev/null && echo "ok   leftovers: no Xxxx text, Logo or Flag slot left"
python3 "$K" integrity hb.pptx hout.pptx | grep "^OK" >/dev/null && echo "ok   integrity on the house template"
python3 "$K" search --kb "$H/library" --text arrow --scope shape --limit 4 | grep '"tier": "house"' >/dev/null && echo "ok   house library search"
python3 "$K" place hout.pptx "$H/library/components/shape_basic/house_neutral_s006_c18.pptx" --slide 3 --x 8.4 --y 4.6 --w 0.6 --h 0.7 -o hplaced.pptx >/dev/null && echo "ok   place a house piece on another slide"
python3 "$S/office/validate.py" hplaced.pptx --original hb.pptx | grep "PASSED" >/dev/null && echo "ok   validate.py on the house deck"
unzip -p "$H/house_neutral.pptx" docProps/app.xml | grep -q "<TitlesOfParts>" && { echo "FAIL house template keeps a slide-title list"; exit 1; }
unzip -l "$H/house_neutral.pptx" | grep -qE "comments|changesInfos|tags/" && { echo "FAIL house template keeps comments, edit history or think-cell tags"; exit 1; }
echo "ok   house template carries no comments, edit history, tags or title list"
echo "== fonts: check the template's fonts with: python3 $K profile <template.pptx> -o p.json"
echo "SELFTEST PASSED ($W)"
