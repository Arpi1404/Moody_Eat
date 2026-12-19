"""Render og-image.html to public/og-image-v2.png (1200x630, palette-reduced to stay small).
Needs Chrome/Chromium (CHROME env var or the macOS default) and Pillow. Run from frontend/."""
import os, subprocess, tempfile
from PIL import Image
chrome = os.environ.get("CHROME", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
raw = os.path.join(tempfile.mkdtemp(), "og.png")
subprocess.run([chrome, "--headless", "--disable-gpu", "--hide-scrollbars", "--window-size=1200,630",
    "--virtual-time-budget=15000", f"--screenshot={raw}", "file://" + os.path.abspath("assets-src/og-image.html")], check=True)
img = Image.open(raw).convert("RGB")
assert img.size == (1200, 630), img.size
img.save("public/og-image-v2.png", optimize=True)
print(os.path.getsize("public/og-image-v2.png"), "bytes")
