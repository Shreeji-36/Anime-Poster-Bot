"""
Style 8 - "streaming home" poster (poster card + quote card + character icon, big title, play buttons,
rating row, "continue watching" cards).  1920 x 1080.

Works for anime, movies and tv shows - everything that changes with the title / type is handed in by dataset.py:

    render_poster(meta, hero, poster, icon, cards) -> PIL.Image

        meta   dict   title, synopsis, genres, rating, runtime, badge, label, quote, quote_by, brand
        hero   bytes  big blurred background picture (banner; the poster when a title has no banner)
        poster bytes  the poster card
        icon   bytes  the round icon (main character / lead actor) - used in the card AND top right
        cards  list   up to 4 pictures of the same type for the "Continue Watching" row

Colour themes: the coloured (gold) parts are the tuples C_* below.  themes.py swaps exactly those tuples
(STYLE_COLORS[8]) while the template is loaded - so keep them written as plain (r, g, b) tuples.

Free tier: pure Pillow + numpy, one 1920x1080 picture in memory, blurs are done on a half-size copy.
"""
from __future__ import annotations

import io
import math
import os

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

# ------------------------------------------------------------------------------------------------ canvas
W, H = 1920, 1080
K = W / 1672.0                      # the design was measured on a 1672 x 941 picture: every number below is in THAT size

FONT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts")
F_UI = "Inter-Variable.ttf"                 # menu, buttons, labels, synopsis (upright)
F_UI_ITALIC = "Inter-Italic-Variable.ttf"   # synopsis + quote
F_TITLE = "Poppins-Bold.ttf"                # the title: exactly the poster-3 title - Poppins Bold, upright
TITLE_SIZE = 100                            # px - the size poster 3 starts its title with (1920 x 1080 picture)
TITLE_TRACKING = -0.03                      # letter spacing in em - the same as poster 3
TITLE_SHRINK_MIN = 1.0                      # 1.0 = the title keeps its size and is cut with "...";  0.8 = may shrink to 80 % first

# ------------------------------------------------------------------------------------------------ colours
# the gold / warm parts - these are the ONLY colours the colour themes change (keep them as plain tuples)
C_GLOW = (232, 212, 190)        # the warm light on the left edge
C_GLOW2 = (226, 188, 160)       # deeper warm tone: top-left corner and the bottom haze
C_PILL = (166, 140, 124)        # the active "Home" pill
C_PILLG = (232, 190, 160)       # the glow around that pill
C_CORNER = (251, 218, 167)      # the light in the bottom-right corner

BASE = (27, 29, 37)             # the dark charcoal everything sits on
WHITE = (255, 255, 255)
SOFT = (196, 197, 204)          # secondary text
DIM = (160, 161, 169)           # synopsis
STAR = (255, 190, 32)

# ------------------------------------------------------------------------------------------------ fixed texts (edit freely)
NAV = ("Home", "About", "Contact")
BTN_PLAY = "Play Now"
BTN_LIST = "My List"
ROW_TITLE = "Continue Watching"
ROW_MORE = "See All"
FALLBACK_QUOTE = "Best Entertainment Experience"      # shown when a title has no quote / tagline
FALLBACK_BY = "Movies X Universe"                      # ... with this line under it
LABELS = {"anime": "POPULAR ANIME", "movie": "POPULAR MOVIES", "tv": "POPULAR SERIES"}


def S(v: float) -> int:
    return int(round(v * K))


# ------------------------------------------------------------------------------------------------ fonts
_fonts: dict = {}


def _font(name: str, px: float, wght: int | None = None) -> ImageFont.FreeTypeFont:
    px = max(6, int(round(px)))
    key = (name, px, wght)
    if key in _fonts:
        return _fonts[key]
    f = None
    for cand in (name, "Poppins-Bold.ttf", "Poppins-Regular.ttf"):
        path = os.path.join(FONT_DIR, cand)
        if not os.path.exists(path):
            continue
        try:
            f = ImageFont.truetype(path, px)
            if wght is not None and cand == name:
                try:
                    vals = []
                    for ax in f.get_variation_axes():
                        vals.append(min(max(wght, ax["minimum"]), ax["maximum"]) if ax["name"] in (b"Weight", "Weight") else ax["default"])
                    f.set_variation_by_axes(vals)
                except Exception:
                    pass
            break
        except Exception:
            f = None
    if f is None:                                   # last resort: DejaVu (comes with the Docker image) / Pillow's own
        for fb in ("DejaVuSans-Bold.ttf", "DejaVuSans.ttf"):
            try:
                f = ImageFont.truetype(fb, px)
                break
            except Exception:
                pass
    if f is None:
        f = ImageFont.load_default(px)
    _fonts[key] = f
    return f


def _tw(font, s: str, tracking: float = 0.0) -> float:
    if not tracking:
        return font.getlength(s)
    return sum(font.getlength(c) for c in s) + tracking * max(0, len(s) - 1)


# ------------------------------------------------------------------------------------------------ small drawing kit
def _open(data) -> Image.Image | None:
    if data is None:
        return None
    if isinstance(data, Image.Image):
        return data.convert("RGB")
    try:
        im = Image.open(io.BytesIO(data))
        im.draft("RGB", (W, H))
        return ImageOps.exif_transpose(im).convert("RGB")
    except Exception:
        return None


def _cover(im: Image.Image, w: int, h: int, fx: float = 0.5, fy: float = 0.5) -> Image.Image:
    """fill w x h completely (like CSS cover); fx / fy = which part stays (0 = left/top, 1 = right/bottom)"""
    sc = max(w / im.width, h / im.height)
    nw, nh = max(w, math.ceil(im.width * sc)), max(h, math.ceil(im.height * sc))
    im = im.resize((nw, nh), Image.LANCZOS)
    x, y = int((nw - w) * fx), int((nh - h) * fy)
    return im.crop((x, y, x + w, y + h))


def _tile(w: int, h: int, paint, ss: int = 4) -> Image.Image:
    """a smooth RGBA shape: paint(draw, ss) draws on a ss-times bigger canvas which is then shrunk"""
    t = Image.new("RGBA", (w * ss, h * ss), (0, 0, 0, 0))
    paint(ImageDraw.Draw(t), ss)
    return t.resize((w, h), Image.LANCZOS)


def _put(bg: Image.Image, tile: Image.Image, x: int, y: int) -> None:
    """alpha-paste an RGBA tile on the RGB picture (clips at the edges)"""
    bg.paste(tile.convert("RGB"), (x, y), tile.getchannel("A"))


def _mask_round(w: int, h: int, r: int, corners=(True, True, True, True), ss: int = 4) -> Image.Image:
    m = Image.new("L", (w * ss, h * ss), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, w * ss - 1, h * ss - 1), radius=r * ss, fill=255, corners=corners)
    return m.resize((w, h), Image.LANCZOS)


def _mask_circle(d: int, ss: int = 4) -> Image.Image:
    m = Image.new("L", (d * ss, d * ss), 0)
    ImageDraw.Draw(m).ellipse((0, 0, d * ss - 1, d * ss - 1), fill=255)
    return m.resize((d, d), Image.LANCZOS)


def _shadow(bg: Image.Image, box, radius: int, blur: int, alpha: int, dy: int = 0, circle: bool = False) -> None:
    x0, y0, x1, y1 = box
    pad = blur * 3
    w, h = x1 - x0 + 2 * pad, y1 - y0 + 2 * pad
    m = Image.new("L", (w, h), 0)
    d = ImageDraw.Draw(m)
    if circle:
        d.ellipse((pad, pad, w - pad, h - pad), fill=alpha)
    else:
        d.rounded_rectangle((pad, pad, w - pad, h - pad), radius=radius, fill=alpha)
    m = m.filter(ImageFilter.GaussianBlur(blur))
    bg.paste(Image.new("RGB", (w, h), (0, 0, 0)), (x0 - pad, y0 - pad + dy), m)


def _text(bg, xy, s, font, fill, anchor="ls", tracking=0.0, alpha: int = 255) -> None:
    d = ImageDraw.Draw(bg, "RGBA")
    col = tuple(fill[:3]) + (alpha,)
    if not tracking:
        d.text(xy, s, font=font, fill=col, anchor=anchor)
        return
    x, y = xy
    total = _tw(font, s, tracking)
    if anchor[0] == "m":
        x -= total / 2
    elif anchor[0] == "r":
        x -= total
    for c in s:
        d.text((x, y), c, font=font, fill=col, anchor="l" + anchor[1])
        x += font.getlength(c) + tracking


def _text_shadow(bg, xy, s, font, fill, anchor="ls", tracking=0.0, blur=6, dy=4, alpha=120) -> None:
    pad = blur * 3
    wd, ht = int(_tw(font, s, tracking)) + 2 * pad + 20, int(font.size * 1.6) + 2 * pad
    ox, oy = int(xy[0]) - pad - 10, int(xy[1]) - int(font.size * 1.15) - pad
    m = Image.new("L", (wd, ht), 0)
    d = ImageDraw.Draw(m)
    sx, sy = xy[0] - ox, xy[1] - oy
    if tracking:
        x = sx
        for c in s:
            d.text((x, sy), c, font=font, fill=255, anchor="ls")
            x += font.getlength(c) + tracking
    else:
        d.text((sx, sy), s, font=font, fill=255, anchor=anchor)
    m = m.filter(ImageFilter.GaussianBlur(blur)).point(lambda v: v * alpha // 255)
    bg.paste(Image.new("RGB", (wd, ht), (0, 0, 0)), (ox, oy + dy), m)
    _text(bg, xy, s, font, fill, anchor, tracking)


def _ellipsize(font, s: str, max_w: float, tracking: float = 0.0) -> str:
    s = " ".join(s.split())
    if _tw(font, s, tracking) <= max_w:
        return s
    while s and _tw(font, s + "...", tracking) > max_w:
        s = s[:-1]
    return s.rstrip(" ,.:;-–—") + "..."


def _wrap(font, text: str, max_w: float, max_lines: int) -> list[str]:
    """greedy word wrap; when the text does not fit in max_lines the last line ends with ..."""
    words, lines, cur, i = text.split(), [], "", 0
    while i < len(words):
        t = (cur + " " + words[i]).strip()
        if not cur or font.getlength(t) <= max_w:
            cur, i = t, i + 1
            continue
        lines.append(cur)
        cur = ""
        if len(lines) == max_lines:
            lines[-1] = _ellipsize(font, lines[-1] + " " + " ".join(words[i:]), max_w)
            return lines
    if cur:
        lines.append(cur)
    return lines


# ------------------------------------------------------------------------------------------------ background
def _background(hero: Image.Image | None) -> Image.Image:
    """charcoal + the blurred hero picture on the right + the warm light on the left / bottom corner"""
    xs = np.linspace(0.0, 1.0, W, dtype=np.float32)[None, :]
    ys = np.linspace(0.0, 1.0, H, dtype=np.float32)[:, None]
    base = np.empty((H, W, 3), np.float32)
    base[:] = BASE

    if hero is not None:
        small = _cover(hero, W // 2, H // 2, 0.5, 0.30)
        small = small.filter(ImageFilter.GaussianBlur(3.0))
        h = np.asarray(small.resize((W, H), Image.BICUBIC), np.float32)
        gray = h.mean(axis=2, keepdims=True)
        h = (h * 0.18 + gray * 0.82) * 0.50                      # almost grey, dimmed
        h = h * min(1.0, 78.0 / max(float(h.mean()), 1.0))       # a very bright picture (a pastel poster) is dimmed more: the text must stay readable
        a = np.interp(xs, [0.0, 0.30, 0.55, 0.80, 1.0], [0.0, 0.30, 0.72, 0.74, 0.55]).astype(np.float32)[..., None]
        base = base * (1 - a) + h * a

    # warm light from the left edge (strong) fading out by ~65 % of the width; reaches further along the bottom
    xp = [0.0, 0.036, 0.09, 0.15, 0.21, 0.27, 0.33, 0.39, 0.45, 0.51, 0.57, 0.63, 0.72, 1.0]
    ag = np.interp(xs, xp, [0.84, 0.84, 0.78, 0.65, 0.59, 0.52, 0.44, 0.35, 0.24, 0.16, 0.10, 0.06, 0.03, 0.0]).astype(np.float32)
    ab = np.interp(xs, xp, [0.88, 0.87, 0.80, 0.67, 0.59, 0.51, 0.42, 0.36, 0.35, 0.31, 0.22, 0.10, 0.03, 0.0]).astype(np.float32)
    ag = ag + np.maximum(ab - ag, 0) * _smooth(0.55, 0.85, ys)
    edge = 1.0 - _smooth(0.0, 0.3, xs)                                   # the left edge is brightest in the middle of the picture
    mid_y = _smooth(0.0, 0.3, ys) * (1.0 - _smooth(0.82, 1.0, ys))
    ag = np.minimum(ag * (1.0 + 0.15 * edge * mid_y), 0.97)
    top = np.array(C_GLOW2, np.float32)
    mid = np.array(C_GLOW, np.float32)
    k = _smooth(0.0, 0.45, ys)[..., None]
    glow = top * (1 - k) + mid * k
    base = base * (1 - ag[..., None]) + glow * ag[..., None]

    # light in the bottom-right corner
    cx, cy, rx = 1.02 * W, 0.965 * H, 0.215 * W
    dist = np.sqrt(((xs * W - cx) ** 2 + (ys * H - cy) ** 2)).astype(np.float32) / rx
    ac = (np.clip(1.15 * np.clip(1 - dist, 0, 1) ** 1.35, 0, 1))[..., None]
    base = base * (1 - ac) + np.array(C_CORNER, np.float32) * ac

    return Image.fromarray(np.clip(base, 0, 255).astype(np.uint8), "RGB")


def _smooth(a: float, b: float, x):
    t = np.clip((x - a) / (b - a), 0.0, 1.0)
    return t * t * (3 - 2 * t)


# ------------------------------------------------------------------------------------------------ pieces
def _brand_lines(brand: str) -> list[str]:
    words = (brand or "").upper().split()
    if not words:
        words = ["ANIME", "GALAXY"]
    if len(words) == 1:
        lines = [words[0]]
    else:                                    # two lines of about the same length (the lockup of the design)
        total, best, cut = len(" ".join(words)), 10 ** 9, 1
        for i in range(1, len(words)):
            run = len(" ".join(words[:i]))
            if abs(run - total / 2) < best:
                best, cut = abs(run - total / 2), i
        lines = [" ".join(words[:cut]), " ".join(words[cut:])]
    if not lines[-1].endswith((".", "!", "?")):
        lines[-1] += "."                     # the full stop of the original lockup
    return lines


def _logo(bg: Image.Image, brand: str) -> None:
    # the three rounded bars
    for (x0, y0, x1, y1) in ((77, 43, 136, 55), (64, 61, 131, 73), (69, 79, 119, 91)):
        w, h = S(x1 - x0), S(y1 - y0)
        t = _tile(w, h, lambda d, s, w=w, h=h: d.rounded_rectangle((0, 0, w * s - 1, h * s - 1), radius=h * s // 2, fill=(255, 255, 255, 255)))
        _shadow(bg, (S(x0), S(y0), S(x0) + w, S(y0) + h), h // 2, 6, 60, 3)
        _put(bg, t, S(x0), S(y0))
    lines = _brand_lines(brand)
    size = 28.6 if len(lines) == 2 else 32
    f = _font(F_UI, S(size), 720)
    while max(_tw(f, ln) for ln in lines) > S(270) and size > 17:         # a long name must not run into the menu
        size -= 0.5
        f = _font(F_UI, S(size), 720)
    ys = (62, 90.5) if len(lines) == 2 else (76,)
    for ln, y in zip(lines, ys):
        _text_shadow(bg, (S(158), S(y)), ln, f, WHITE, blur=5, dy=2, alpha=70)


def _nav(bg: Image.Image, icon: Image.Image | None) -> None:
    f = _font(F_UI, S(20), 600)
    # Home (active, warm glow)
    x0, y0, x1, y1 = 1007, 41, 1129, 87
    w, h = S(x1 - x0), S(y1 - y0)
    glow = Image.new("L", (w + 80, h + 80), 0)
    ImageDraw.Draw(glow).rounded_rectangle((40, 40, 40 + w, 40 + h), radius=h // 2, fill=110)
    glow = glow.filter(ImageFilter.GaussianBlur(10))
    bg.paste(Image.new("RGB", glow.size, C_PILLG), (S(x0) - 40, S(y0) - 40), glow)
    t = _tile(w, h, lambda d, s: (d.rounded_rectangle((0, 0, w * s - 1, h * s - 1), radius=h * s // 2, fill=C_PILL + (214,)),
                                  d.rounded_rectangle((s, s, w * s - s - 1, h * s - s - 1), radius=h * s // 2, outline=(255, 235, 220, 70), width=s)))
    _put(bg, t, S(x0), S(y0))
    _text(bg, (S((x0 + x1) / 2), S(70)), NAV[0], _font(F_UI, S(20), 650), WHITE, "ms")
    # About (outlined)
    x0, x1 = 1152, 1273
    w = S(x1 - x0)
    t = _tile(w, h, lambda d, s: (d.rounded_rectangle((0, 0, w * s - 1, h * s - 1), radius=h * s // 2, fill=(30, 32, 40, 70)),
                                  d.rounded_rectangle((0, 0, w * s - 1, h * s - 1), radius=h * s // 2, outline=(255, 255, 255, 36), width=s)))
    _put(bg, t, S(x0), S(y0))
    _text(bg, (S((x0 + x1) / 2), S(70)), NAV[1], f, WHITE, "ms")
    # Contact (soft grey)
    x0, x1 = 1296, 1430
    w = S(x1 - x0)
    t = _tile(w, h, lambda d, s: d.rounded_rectangle((0, 0, w * s - 1, h * s - 1), radius=h * s // 2, fill=(255, 255, 255, 34)))
    _put(bg, t, S(x0), S(y0))
    _text(bg, (S((x0 + x1) / 2), S(70)), NAV[2], f, WHITE, "ms")
    # divider, search, avatar
    d = ImageDraw.Draw(bg, "RGBA")
    d.rectangle((S(1473.5), S(40), S(1474.5) + 1, S(90)), fill=(255, 255, 255, 215))
    sw, sh = S(34), S(34)

    def _search(dr, s):
        k = s * K
        dr.ellipse((2 * k, 2 * k, 23 * k, 23 * k), outline=WHITE + (255,), width=int(2.4 * k))
        dr.line((20.5 * k, 20.5 * k, 31 * k, 31 * k), fill=WHITE + (255,), width=int(2.6 * k))
    _put(bg, _tile(sw, sh, _search), S(1513), S(47))
    _avatar(bg, icon, S(1606), S(64), S(27), ring=S(2.2))


def _avatar(bg, icon, cx, cy, r, ring):
    """round picture with a white ring, centre cx, cy and OUTER radius r"""
    d = 2 * r
    ph = Image.new("RGB", (d, d), (60, 60, 70))
    if icon is not None:
        ph = _cover(icon, d - 2 * ring, d - 2 * ring, 0.5, 0.22)
        base = Image.new("RGB", (d, d), WHITE)
        base.paste(ph, (ring, ring), _mask_circle(d - 2 * ring))
        ph = base
    else:
        ph = Image.new("RGB", (d, d), WHITE)
    bg.paste(ph, (cx - r, cy - r), _mask_circle(d))


def _label(bg, text: str) -> None:
    f = _font(F_UI, S(16.5), 300)
    nat = _tw(f, text)
    tr = max(0.0, (S(216) - nat) / max(1, len(text) - 1))              # letter-spaced to the width of the design
    x = S(848)
    _text(bg, (x, S(245)), text, f, (206, 207, 214), tracking=tr)
    end = x + _tw(f, text, tr)
    d = ImageDraw.Draw(bg, "RGBA")
    d.ellipse((S(827), S(243), S(830) + 1, S(246) + 1), fill=(255, 255, 255, 120))
    x0, x1 = int(end) + S(16), S(1195)                                    # thin line that fades out
    for x in range(x0, x1, 2):
        a = int(110 * (1 - (x - x0) / max(1, x1 - x0)) ** 1.2)
        d.line((x, S(244), x + 2, S(244)), fill=(255, 255, 255, a), width=1)


def _title(bg, title: str) -> None:
    size = TITLE_SIZE
    f = _font(F_TITLE, size)
    tr = TITLE_TRACKING * size
    text = (title or "UNTITLED").upper()
    while TITLE_SHRINK_MIN < 1.0 and _tw(f, text, tr) > S(772) and size > TITLE_SIZE * TITLE_SHRINK_MIN:
        size -= 2
        f, tr = _font(F_TITLE, size), TITLE_TRACKING * size
    t = _ellipsize(f, text, S(772), tr)                                     # ONE line - cut with "..." when it is too long
    _text_shadow(bg, (S(829), S(368)), t, f, WHITE, tracking=tr, blur=8, dy=6, alpha=110)


def _synopsis(bg, text: str) -> None:
    f = _font(F_UI_ITALIC, S(22.2), 300)
    for i, ln in enumerate(_wrap(f, text or "", S(512), 3)):
        _text(bg, (S(829), S(428 + 30.6 * i)), ln, f, DIM)


def _buttons(bg) -> None:
    # Play Now: white pill, soft left->right grey
    x0, y0, w, h = 829, 541, 222, 70
    _shadow(bg, (S(x0), S(y0), S(x0 + w), S(y0 + h)), S(35), 12, 90, S(8))
    grad = Image.fromarray(np.tile(np.linspace(255, 221, S(w), dtype=np.float32)[None, :, None], (S(h), 1, 3)).astype(np.uint8), "RGB")
    bg.paste(grad, (S(x0), S(y0)), _mask_round(S(w), S(h), S(h) // 2))
    tri = _tile(S(26), S(28), lambda d, s: d.polygon([(0, 0), (s * S(26) / 1, s * S(14)), (0, s * S(28))], fill=(17, 17, 20, 255)))
    _put(bg, tri, S(870), S(562))
    _text(bg, (S(915), S(584)), BTN_PLAY, _font(F_UI, S(20.4), 700), (17, 17, 20))
    # My List: glass pill with a white outline
    x0, w = 1079, 198
    t = _tile(S(w), S(h), lambda d, s: (d.rounded_rectangle((0, 0, S(w) * s - 1, S(h) * s - 1), radius=S(h) * s // 2, fill=(40, 40, 48, 90)),
                                       d.rounded_rectangle((s, s, S(w) * s - s - 1, S(h) * s - s - 1), radius=S(h) * s // 2, outline=(255, 255, 255, 190), width=int(s * 1.6))))
    _put(bg, t, S(x0), S(y0))
    d = ImageDraw.Draw(bg, "RGBA")
    cx, cy = S(1136), S(576)
    d.line((cx - S(12), cy, cx + S(12), cy), fill=WHITE + (255,), width=max(2, S(2.4)))
    d.line((cx, cy - S(12), cx, cy + S(12)), fill=WHITE + (255,), width=max(2, S(2.4)))
    _text(bg, (S(1163), S(584)), BTN_LIST, _font(F_UI, S(19.6), 600), WHITE)


def _meta_row(bg, rating, runtime, badge, genres) -> None:
    f = _font(F_UI, S(19.4), 400)
    fb = _font(F_UI, S(19.6), 700)
    d = ImageDraw.Draw(bg, "RGBA")
    y_base = S(680)
    x = S(829)

    def divider(px):
        d.line((px, S(662), px, S(686)), fill=(255, 255, 255, 80), width=max(1, S(1.4)))

    first = True
    if rating:
        def star(dr, s):
            pts = []
            for i in range(10):
                ang = -math.pi / 2 + i * math.pi / 5
                rad = (12 if i % 2 == 0 else 5.2) * s * K
                pts.append((12 * s * K + rad * math.cos(ang), 12.5 * s * K + rad * math.sin(ang)))
            dr.polygon(pts, fill=STAR + (255,))
        _put(bg, _tile(S(25), S(25), star), x, S(661))
        txt = f"{rating}/10"
        _text(bg, (x + S(35), y_base), txt, fb, WHITE)
        x += S(35) + int(_tw(fb, txt)) + S(19)
        first = False
    if runtime:
        if not first:
            divider(x)
            x += S(19)

        def clock(dr, s):
            c = 12 * s * K
            dr.ellipse((c - 10.5 * s * K, c - 10.5 * s * K, c + 10.5 * s * K, c + 10.5 * s * K), outline=(205, 206, 212, 255), width=int(s * 1.7))
            dr.line((c, c - 6.3 * s * K, c, c, c + 5.2 * s * K, c), fill=(205, 206, 212, 255), width=int(s * 1.7), joint="curve")
        _put(bg, _tile(S(25), S(25), clock), x, S(662))
        txt = f"{int(runtime)} min"
        _text(bg, (x + S(33), y_base), txt, f, (222, 223, 229))
        x += S(33) + int(_tw(f, txt)) + S(19)
        first = False
    if badge:
        if not first:
            divider(x)
            x += S(19)
        fp = _font(F_UI, S(18.4), 500)
        bw = int(_tw(fp, badge)) + S(34)
        t = _tile(bw, S(32), lambda dr, s: dr.rounded_rectangle((0, 0, bw * s - 1, S(32) * s - 1), radius=S(16) * s, outline=(255, 255, 255, 170), width=int(s * 1.4)))
        _put(bg, t, x, S(657))
        _text(bg, (x + bw / 2, S(679)), badge, fp, WHITE, "ms")
        x += bw + S(18)
        first = False
    if genres:
        if not first:
            divider(x)
            x += S(20)
        for i, g in enumerate(genres[:3]):
            if i:
                d.ellipse((x + S(2), y_base - S(8), x + S(6), y_base - S(4)), fill=(255, 255, 255, 190))
                x += S(15)
            _text(bg, (x, y_base), g, f, SOFT)
            x += int(_tw(f, g)) + S(11)


def _quote_card(bg, meta, icon, poster_box) -> None:
    X0, Y0, X1, Y1 = S(456), S(219), S(757), S(680)
    w, h = X1 - X0, Y1 - Y0
    _shadow(bg, (X0, Y0, X1, Y1), S(34), 18, 120, S(16))
    # glass: the (blurred) background under the card, darkened
    region = bg.crop((X0, Y0, X1, Y1)).filter(ImageFilter.GaussianBlur(14))
    region = Image.blend(region, Image.new("RGB", region.size, (44, 41, 45)), 0.80)
    m = _mask_round(w, h, S(34))
    bg.paste(region, (X0, Y0), m)
    rim = _tile(w, h, lambda d, s: d.rounded_rectangle((0, 0, w * s - 1, h * s - 1), radius=S(34) * s, outline=(255, 255, 255, 34), width=s))
    _put(bg, rim, X0, Y0)

    # the quote
    quote = " ".join((meta.get("quote") or "").split()).strip(" \"'“”‘’") or FALLBACK_QUOTE
    by = meta.get("quote_by") or (FALLBACK_BY if not meta.get("quote") else meta.get("title") or "")
    for size in (26.5, 25, 24, 22.5, 21):                          # the biggest size that gives at most 2 lines
        qf = _font(F_UI_ITALIC, S(size), 400)
        lines = _wrap(qf, quote, S(238), 3)
        if len(lines) <= 2 and not lines[-1].endswith("..."):
            break
    n = len(lines)
    step = S((0, 36, 34, 31)[n])
    cx = S(607)
    first_y = S((0, 368, 350, 326)[n])                              # 1 line = exactly the design; more lines move up
    for i, ln in enumerate(lines):
        _text(bg, (cx, first_y + i * step), ln, qf, WHITE, "ms")
    bf = _font(F_UI, S(17), 400)
    by_txt = _ellipsize(bf, "\u2014 " + by.strip(), S(250))
    _text(bg, (cx, first_y + (n - 1) * step + S(50 if n == 1 else 46)), by_txt, bf, (232, 232, 236), "ms")
    _quote_mark(bg, "\u201C", S(497), S(257))
    _quote_mark(bg, "\u201D", S(695), S(448))


def _quote_mark(bg, ch: str, x: int, y: int) -> None:
    """a heavy curly quote mark that fills exactly 30 x 24 (design pixels) with its top-left at x, y"""
    f = _font("Lora-Variable.ttf", 160, 700)
    m = Image.new("L", (400, 400), 0)
    ImageDraw.Draw(m).text((60, 60), ch, font=f, fill=255)
    box = m.getbbox()
    if not box:
        return
    m = m.crop(box).resize((S(30), S(24)), Image.LANCZOS)
    bg.paste(Image.new("RGB", m.size, WHITE), (x, y), m)


def _cards(bg, cards: list[Image.Image]) -> None:
    d = ImageDraw.Draw(bg, "RGBA")
    d.line((S(64), S(770), S(130), S(770)), fill=(255, 255, 255, 235), width=max(2, S(2)))
    _text(bg, (S(65), S(823)), ROW_TITLE, _font(F_UI, S(27.4), 700), WHITE)
    d.line((S(348), S(815), S(1495), S(815)), fill=(255, 255, 255, 52), width=1)
    fm = _font(F_UI, S(22.2), 400)
    _text(bg, (S(1516), S(822)), ROW_MORE, fm, (214, 215, 221))
    ax, ay = S(1600), S(814)                                              # the arrow
    d.line((ax, ay, ax + S(21), ay), fill=(230, 231, 236, 255), width=max(2, S(2)))
    d.line((ax + S(13), ay - S(8), ax + S(21), ay, ax + S(13), ay + S(8)), fill=(230, 231, 236, 255), width=max(2, S(2)), joint="curve")

    xs = (64, 586, 1108, 1631)
    cw, top = S(500), S(855)
    ch = H - top + S(40)
    for x, im in zip(xs, cards):
        tile = _cover(im, cw, int(cw * 0.62), 0.5, 0.0)                    # the top of the picture is what shows
        tile = tile.crop((0, 0, cw, min(tile.height, H - top)))
        m = _mask_round(cw, tile.height, S(26), corners=(True, True, False, False))
        bg.paste(tile, (S(x), top), m)
        rim = _tile(cw, tile.height, lambda dd, s, th=tile.height: dd.rounded_rectangle((0, 0, cw * s - 1, th * s + S(40) * s), radius=S(26) * s, outline=(255, 255, 255, 40), width=s))
        _put(bg, rim, S(x), top)


# ------------------------------------------------------------------------------------------------ public
def render_poster(meta: dict, hero=None, poster=None, icon=None, cards=()) -> Image.Image:
    hero_im, poster_im, icon_im = _open(hero), _open(poster), _open(icon)
    if poster_im is None:
        poster_im = hero_im or Image.new("RGB", (400, 580), (60, 60, 70))
    if hero_im is None:
        hero_im = poster_im
    if icon_im is None:                                              # no character / cast photo: the top of the poster
        icon_im = _cover(poster_im, 400, 400, 0.5, 0.18)
    card_ims = [c for c in (_open(c) for c in (cards or ())) if c is not None]
    base_for_cards = [hero_im, poster_im]
    i = 0
    while len(card_ims) < 4:                                          # not enough pictures: other parts of the ones we have
        src = base_for_cards[i % 2]
        card_ims.append(_cover(src, src.width, src.height, 0.5, 0.0) if i < 2 else _cover(src, max(1, src.width // 2), src.height, (i % 3) / 2, 0.2))
        i += 1

    bg = _background(hero_im)

    # poster card + quote card + character icon
    _quote_card(bg, meta, icon_im, None)
    px0, py0, pw, ph = 80, 175, 400, 551
    _shadow(bg, (S(px0), S(py0), S(px0 + pw), S(py0 + ph)), S(28), 22, 150, S(22))
    pc = _cover(poster_im, S(pw), S(ph), 0.5, 0.35)
    bg.paste(pc, (S(px0), S(py0)), _mask_round(S(pw), S(ph), S(28)))
    # round icon (white ring)
    _shadow(bg, (S(512), S(510), S(728), S(726)), 0, 14, 140, S(10), circle=True)
    _avatar(bg, icon_im, S(620), S(618), S(108), ring=S(6))

    _logo(bg, meta.get("brand") or "")
    _nav(bg, icon_im)
    _label(bg, meta.get("label") or LABELS["anime"])
    _title(bg, meta.get("title") or "")
    _synopsis(bg, meta.get("synopsis") or "")
    _buttons(bg)
    _meta_row(bg, meta.get("rating"), meta.get("runtime"), meta.get("badge"), meta.get("genres") or [])
    _cards(bg, card_ims)
    return bg
