#!/usr/bin/env python3.11
"""
Synthetic BLS captcha tile generator — v2 (based on real screenshots).
Run:  python3.11 captcha_gen.py --preview    → 30 tiles in preview/
      python3.11 captcha_gen.py --generate   → full dataset in dataset/
"""
import os, sys, random, argparse
from PIL import Image, ImageDraw, ImageFont, ImageFilter

# ── Font candidates ────────────────────────────────────────────────────────────
# Groups match what we see in real BLS tiles:
#   • Italic serif  (like Georgia Italic / Times Italic)
#   • Bold sans     (like Arial Bold)
#   • Regular sans  (like Arial / Helvetica)
#   • Thin/light    (like Helvetica Light)

FONT_GROUPS = {
    "italic_serif": [
        "/Library/Fonts/Georgia Italic.ttf",
        "/Library/Fonts/Times New Roman Italic.ttf",
        "/System/Library/Fonts/Times.ttc",
        "/usr/share/fonts/truetype/msttcorefonts/Georgiai.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Italic.ttf",
    ],
    "bold_sans": [
        "/Library/Fonts/Arial Bold.ttf",
        "/Library/Fonts/Arial Black.ttf",
        "/Library/Fonts/Helvetica Bold.ttf",
        "/usr/share/fonts/truetype/msttcorefonts/Arialbd.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    ],
    "regular_sans": [
        "/Library/Fonts/Arial.ttf",
        "/Library/Fonts/Arial Unicode.ttf",
        "/System/Library/Fonts/Helvetica.ttc",
        "/usr/share/fonts/truetype/msttcorefonts/Arial.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    ],
    "bold_serif": [
        "/Library/Fonts/Georgia Bold.ttf",
        "/Library/Fonts/Times New Roman Bold.ttf",
        "/usr/share/fonts/truetype/msttcorefonts/Georgiab.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf",
    ],
}

def load_best_font(group: str, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for path in FONT_GROUPS.get(group, []):
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size)
            except Exception:
                continue
    # Fallback: any font we can find
    fallbacks = [p for paths in FONT_GROUPS.values() for p in paths]
    for path in fallbacks:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size)
            except Exception:
                continue
    return ImageFont.load_default()


# ── Colour schemes observed in real BLS tiles ─────────────────────────────────
# (text_color, bg_color, dot_color)
SCHEMES = [
    # Bright pink/magenta on white
    ((220,  60, 140), (255, 255, 255), (235, 200, 215)),
    # Dark maroon/brown on white
    (( 80,  20,  30), (250, 250, 250), (220, 210, 210)),
    # Dark navy blue on white (underlined)
    (( 30,  50, 140), (252, 252, 252), (210, 215, 230)),
    # Light sage/olive on white-pink
    ((160, 180, 100), (255, 240, 245), (230, 225, 220)),
    # Medium green on white-pink
    (( 60, 160,  80), (255, 242, 248), (220, 230, 215)),
    # Bright lime-green on light grey
    (( 80, 200,  80), (245, 248, 245), (210, 230, 210)),
    # Purple/violet on white-lavender
    ((140,  60, 180), (248, 248, 255), (225, 215, 235)),
    # Bright cyan/teal on mint-white
    (( 30, 175, 175), (240, 255, 255), (200, 235, 235)),
    # Tan/beige bold on light-teal
    ((200, 175, 110), (225, 248, 245), (210, 230, 220)),
    # Blue bold on white
    (( 50, 110, 220), (255, 255, 255), (210, 220, 240)),
    # Light sky-blue bold on white
    (( 80, 160, 230), (255, 255, 255), (215, 230, 245)),
    # Purple/navy bold on pink-white
    (( 90,  60, 180), (255, 240, 248), (225, 215, 235)),
    # Teal thin on white
    (( 90, 180, 170), (252, 255, 252), (210, 235, 230)),
    # Light pink on white
    ((210, 140, 165), (255, 255, 255), (240, 225, 230)),
    # Red-pink on light-pink
    ((200,  80, 110), (255, 235, 240), (235, 210, 215)),
    # Olive/army green on light-green
    (( 80, 110,  50), (240, 250, 235), (205, 220, 200)),
]

TILE_SIZE = 100


def make_tile(number: int, augment: bool = True) -> Image.Image:
    """Generate one synthetic BLS captcha tile."""

    scheme = random.choice(SCHEMES)
    text_color, bg_color, dot_color = scheme

    # Light colour jitter
    if augment:
        def jitter(c, amt=18):
            return tuple(max(0, min(255, x + random.randint(-amt, amt))) for x in c)
        text_color = jitter(text_color)
        bg_color   = jitter(bg_color, 8)
        dot_color  = jitter(dot_color, 12)

    # ── Background ────────────────────────────────────────────────────────────
    img  = Image.new("RGB", (TILE_SIZE, TILE_SIZE), bg_color)
    draw = ImageDraw.Draw(img)

    # Fine dot texture — tight regular grid (matches real BLS tiles)
    dot_spacing = random.randint(3, 5)
    for y in range(0, TILE_SIZE, dot_spacing):
        for x in range(0, TILE_SIZE, dot_spacing):
            draw.point((x, y), fill=dot_color)

    # ── Font & size ───────────────────────────────────────────────────────────
    # Match the variety seen in real screenshots:
    #   italic serif (common), bold sans (common), regular sans, bold serif
    font_group  = random.choice([
        "italic_serif", "italic_serif",
        "bold_sans",    "bold_sans",
        "regular_sans",
        "bold_serif",
    ])
    font_size = random.randint(28, 44)   # small → large variation
    font      = load_best_font(font_group, font_size)
    text      = f"{number:03d}"

    # ── Render digits ─────────────────────────────────────────────────────────
    stagger = random.random() < 0.08   # ~8% chance digits are at different heights

    if not stagger:
        # Normal: all digits on the same baseline
        bbox   = draw.textbbox((0, 0), text, font=font)
        text_w = bbox[2] - bbox[0]
        text_h = bbox[3] - bbox[1]
        tx     = (TILE_SIZE - text_w) // 2 - bbox[0]
        ty     = (TILE_SIZE - text_h) // 2 - bbox[1] - 2
        draw.text((tx, ty), text, fill=text_color, font=font)

        # Line position: below (45%), none (40%), above (10%), middle (5%)
        line_style = random.choices(
            ["bottom", "none", "top", "middle"],
            weights=[45, 40, 10, 5]
        )[0]
        if line_style == "bottom":
            ly = ty + text_h + 3
        elif line_style == "top":
            ly = ty - 4
        elif line_style == "middle":
            ly = ty + text_h // 2
        else:
            ly = None

        if ly is not None:
            draw.line([(tx, ly), (tx + text_w, ly)], fill=text_color, width=2)

    else:
        # Staggered: each digit drawn at a slightly different Y
        # Measure each digit individually
        digits = [text[0], text[1], text[2]]
        widths = []
        for d in digits:
            b = draw.textbbox((0, 0), d, font=font)
            widths.append((b[2] - b[0], b[3] - b[1]))

        total_w = sum(w for w, _ in widths) + 4   # 4px spacing between digits
        cx = (TILE_SIZE - total_w) // 2
        base_y = (TILE_SIZE - widths[0][1]) // 2

        for d, (w, h) in zip(digits, widths):
            offset_y = random.randint(-6, 6)
            b = draw.textbbox((0, 0), d, font=font)
            draw.text((cx - b[0], base_y + offset_y - b[1]), d, fill=text_color, font=font)
            cx += w + 2

    # ── Border (rounded rectangle) ────────────────────────────────────────────
    border_color = tuple(max(0, c - 25) for c in bg_color)
    draw.rounded_rectangle(
        [1, 1, TILE_SIZE - 2, TILE_SIZE - 2],
        radius=8, outline=border_color, width=2
    )

    # Optional very slight blur to soften edges
    if augment and random.random() < 0.3:
        img = img.filter(ImageFilter.GaussianBlur(radius=0.4))

    return img


# ── CLI ───────────────────────────────────────────────────────────────────────
def generate_preview(n: int = 30):
    os.makedirs("preview", exist_ok=True)
    for i in range(n):
        num = random.randint(0, 999)
        img = make_tile(num)
        img.save(f"preview/tile_{i:03d}_label{num:03d}.png")
    print(f"✓ {n} preview tiles → preview/")


def generate_dataset(n: int = 12000, out_dir: str = "dataset"):
    os.makedirs(out_dir, exist_ok=True)
    with open(f"{out_dir}/labels.csv", "w") as lf:
        lf.write("filename,number\n")
        pool = list(range(1000)) * (n // 1000 + 2)
        random.shuffle(pool)
        for idx, num in enumerate(pool[:n]):
            fname = f"{idx:06d}.png"
            make_tile(num, augment=True).save(f"{out_dir}/{fname}")
            lf.write(f"{fname},{num}\n")
            if (idx + 1) % 1000 == 0:
                print(f"  {idx+1}/{n}…")
    print(f"✓ Dataset ready → {out_dir}/  ({n} tiles + labels.csv)")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--preview",  action="store_true")
    ap.add_argument("--generate", action="store_true")
    ap.add_argument("--n", type=int, default=12000)
    args = ap.parse_args()

    if args.generate:
        generate_dataset(n=args.n)
    else:
        generate_preview()
        if not args.preview:
            print("Run with --generate to create the full dataset.")
