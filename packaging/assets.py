"""Produce the Windows icon from the same geometry as frontend/public/favicon.svg."""

import hashlib
from pathlib import Path

from PIL import Image, ImageDraw

root = Path(__file__).resolve().parents[1]
work = root / ".local" / "packaging"
work.mkdir(parents=True, exist_ok=True)
(work / "profile-id.txt").write_text(
    hashlib.sha256(str(root).casefold().encode()).hexdigest()[:16], encoding="ascii"
)
icon = Image.new("RGBA", (512, 512))
draw = ImageDraw.Draw(icon)
draw.rounded_rectangle((0, 0, 511, 511), radius=128, fill="#081321")
for start in (0, 180):
    draw.arc((72, 72, 440, 440), start, start + 156, fill="#33dcf5", width=16)
draw.line([(152, 344), (256, 136), (360, 344)], fill="#bff8ff", width=24, joint="curve")
draw.line([(200, 272), (312, 272)], fill="#bff8ff", width=24)
icon.save(work / "Aether.ico", sizes=[(s, s) for s in (16, 24, 32, 48, 64, 128, 256)])
