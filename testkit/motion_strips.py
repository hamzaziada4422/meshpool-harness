"""Frame strips from a motion_audit.js run: one contact sheet per interaction, frames in reading order.

Usage: python3 testkit/motion_strips.py OUT_DIR [FPS] [COLS]
Reads OUT_DIR/marks.json and the one video in OUT_DIR/video, writes OUT_DIR/strips/<interaction>.png. Each frame is
labelled with its time from the start of the interaction, so a jump, a flash or a late layout change is visible.
"""
import json
import pathlib
import subprocess
import sys
import tempfile

from PIL import Image, ImageDraw


def main() -> None:
    out = pathlib.Path(sys.argv[1])
    fps = float(sys.argv[2]) if len(sys.argv) > 2 else 10
    cols = int(sys.argv[3]) if len(sys.argv) > 3 else 6
    video = next((out / "video").glob("*.webm"))
    marks = json.loads((out / "marks.json").read_text())
    (out / "strips").mkdir(exist_ok=True)
    for m in marks:
        dur = min(m["end"] - m["start"], float(sys.argv[4]) if len(sys.argv) > 4 else 3.0)
        with tempfile.TemporaryDirectory() as td:
            subprocess.run(["ffmpeg", "-loglevel", "error", "-ss", f"{m['start']:.2f}", "-t", f"{dur:.2f}", "-i", str(video),
                            "-vf", f"fps={fps},crop=in_w*0.8:in_h:in_w*0.2:0,scale=720:-1", f"{td}/f%03d.png"], check=True)
            frames = sorted(pathlib.Path(td).glob("f*.png"))
            if not frames:
                continue
            w, h = Image.open(frames[0]).size
            rows = (len(frames) + cols - 1) // cols
            sheet = Image.new("RGB", (cols * w, rows * (h + 18)), "white")
            for i, f in enumerate(frames):
                x, y = (i % cols) * w, (i // cols) * (h + 18)
                sheet.paste(Image.open(f), (x, y + 18))
                ImageDraw.Draw(sheet).text((x + 4, y + 3), f"{m['name']}  +{i / fps:.1f}s", fill="black")
            sheet.save(out / "strips" / f"{m['name']}.png")
    print("strips:", out / "strips")


if __name__ == "__main__":
    main()
