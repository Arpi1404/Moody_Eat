# Link-preview picture

`og-image.html` is the source of `public/og-image-v2.png` (1200x630), the picture shown when the home page
or a guide is shared. Remake it from `frontend/`:

    python3 -I assets-src/render-og-image.py    # needs Chrome and Pillow

If you change the picture, give the file a new name (v3, ...) and update `index.html` and
`scripts/generate-guides.mjs`: WhatsApp and others cache a preview picture by its URL.
Keep city and country names off it.
