# Flush — Brand Kit

Direction **C**: monogram **F** (cream) + downward **download arrow** (orange) on an **ink** tile.

## Palette

| Name | Hex | Use |
|------|-----|-----|
| Ink / tile | `#14141a` | icon tile, dark surfaces |
| Flush orange | `#e04a1f` | primary accent / download arrow / badge |
| Orange light | `#ff7a4d` | gradient top, secondary accent / tagline |
| Cream / surface | `#f5f1ea` | light surface, mark on dark |
| White | `#ffffff` | light surface, mark on orange |

(These match the extension popup CSS variables in `extension/popup.css`.)

## Geometry (one module)

All geometry lives in `source/make.js` — the single source of truth. Do not hand-edit the PNGs.

- **512 grid (mark 32px+):** F = three cream rects (top bar `205×64` @ `140,132`; mid bar `165×60` @ `140,258`; stem `64×248` @ `140,132`) on an ink tile `rx=112`. Arrow = orange shaft `34×66` + head triangle `(300,368)-(410,368)-(355,442)`.
- **64 grid (32 / 48px):** same construction, rounded up for mid sizes.
- **16 grid (16px): SIMPLIFIED to a bold orange down-arrow only.** The F is dropped at 16px — a two-element F+arrow collapses into an orange "speck" at 16px (verified by vision QA). A single arrow is unmistakable and legible in the toolbar. Full F+arrow returns from 32px up.

## Files

| File | Size | Placement |
|------|------|-----------|
| `icon16.png` | 16×16 | extension toolbar / favicon (arrow-only) |
| `icon32.png` | 32×32 | hi-dpi toolbar |
| `icon48.png` | 48×48 | extensions management page |
| `icon128.png` | 128×128 | **Chrome Web Store icon [REQUIRED]** + install dialog |
| `mark-1024.png` | 1024×1024 | master mark (store / print / source) |
| `mark.svg`, `mark-small.svg` | vector | source mark (512 grid) + 16px source |
| `avatar-800.png` | 800×800 | circular avatar (safe-zone verified) |
| `lockup-dark.png` | 1100×360 | mark + wordmark on ink |
| `lockup-light.png` | 1100×360 | mark + wordmark on white |
| `small-promo-440x280.png` | 440×280 | CWS small promo tile |
| `marquee-1400x560.png` | 1400×560 | CWS marquee promo |
| `brand-sheet.png` | 1240×1000 | one-page brand sheet |
| `icons-contact.png` | 860×560 | QA: sizes on light + dark toolbar, 16px ×6 zoom |

Full F+arrow is used at **≥32px**; **16px is arrow-only** (intentional, see above).

## Rebuild

No ImageMagick / sharp / puppeteer on this PC — rasterise via headless Edge:

```bash
cd brand/source && node make.js
```

Then re-install the icons into the extension and repackage:

```bash
cp brand/icon16.png brand/icon48.png brand/icon128.png extension/
cd .. && bash package-extension.sh
```

## Manual steps only the owner can do

- Host `privacy-policy.md` at a public URL and paste it into `CHROMEWEBSTORE.md` → Privacy Policy URL.
- Fill the contact email in `CHROMEWEBSTORE.md` → Developer Info.
- Produce the required 1280×800 store screenshot (popup over a real video page).

## QA notes (vision-verified)

- 16px: 8/10 (bold simplified arrow, clean pixel shape).
- Full icon set: 8/10 (dark tile is low-contrast at 16px on a `#35363a` toolbar — acceptable; arrow still reads).
- Brand sheet: dark lockup tile gets a subtle `#2f2f3b` edge so it reads on ink panels; size row shows 128/64/48/32/16 each labeled.
- Avatar: 9/10, fully inside the circular crop safe zone.
