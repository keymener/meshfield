"""Generate placeholder PNG screenshots for the MeshField presentation site.

Pure standard library (no Pillow). Produces dark placeholder images with
centered uppercase ASCII text, sized like real app screenshots:
  - PC     : 1280x800  (landscape)
  - Android:  540x1200 (portrait)

Replace the generated files with real screenshots keeping the same filenames.
Run:  python tools/make_placeholders.py
"""
import struct
import zlib
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "assets" / "img"

# 5x7 bitmap font, uppercase ASCII + a few symbols ('#' = pixel on).
FONT = {
    'A': (".###.", "#...#", "#...#", "#####", "#...#", "#...#", "#...#"),
    'B': ("####.", "#...#", "#...#", "####.", "#...#", "#...#", "####."),
    'C': (".###.", "#...#", "#....", "#....", "#....", "#...#", ".###."),
    'D': ("####.", "#...#", "#...#", "#...#", "#...#", "#...#", "####."),
    'E': ("#####", "#....", "#....", "####.", "#....", "#....", "#####"),
    'F': ("#####", "#....", "#....", "####.", "#....", "#....", "#...."),
    'G': (".###.", "#...#", "#....", "#.###", "#...#", "#...#", ".###."),
    'H': ("#...#", "#...#", "#...#", "#####", "#...#", "#...#", "#...#"),
    'I': ("#####", "..#..", "..#..", "..#..", "..#..", "..#..", "#####"),
    'J': ("..###", "...#.", "...#.", "...#.", "...#.", "#..#.", ".##.."),
    'K': ("#...#", "#..#.", "#.#..", "##...", "#.#..", "#..#.", "#...#"),
    'L': ("#....", "#....", "#....", "#....", "#....", "#....", "#####"),
    'M': ("#...#", "##.##", "#.#.#", "#.#.#", "#...#", "#...#", "#...#"),
    'N': ("#...#", "##..#", "#.#.#", "#..##", "#...#", "#...#", "#...#"),
    'O': (".###.", "#...#", "#...#", "#...#", "#...#", "#...#", ".###."),
    'P': ("####.", "#...#", "#...#", "####.", "#....", "#....", "#...."),
    'Q': (".###.", "#...#", "#...#", "#...#", "#.#.#", "#..#.", ".##.#"),
    'R': ("####.", "#...#", "#...#", "####.", "#.#..", "#..#.", "#...#"),
    'S': (".####", "#....", "#....", ".###.", "....#", "....#", "####."),
    'T': ("#####", "..#..", "..#..", "..#..", "..#..", "..#..", "..#.."),
    'U': ("#...#", "#...#", "#...#", "#...#", "#...#", "#...#", ".###."),
    'V': ("#...#", "#...#", "#...#", "#...#", "#...#", ".#.#.", "..#.."),
    'W': ("#...#", "#...#", "#...#", "#.#.#", "#.#.#", "##.##", "#...#"),
    'X': ("#...#", "#...#", ".#.#.", "..#..", ".#.#.", "#...#", "#...#"),
    'Y': ("#...#", "#...#", ".#.#.", "..#..", "..#..", "..#..", "..#.."),
    'Z': ("#####", "....#", "...#.", "..#..", ".#...", "#....", "#####"),
    '0': (".###.", "#...#", "#..##", "#.#.#", "##..#", "#...#", ".###."),
    '1': ("..#..", ".##..", "..#..", "..#..", "..#..", "..#..", ".###."),
    '2': (".###.", "#...#", "....#", "...#.", "..#..", ".#...", "#####"),
    '3': ("#####", "...#.", "..#..", "...#.", "....#", "#...#", ".###."),
    '4': ("...#.", "..##.", ".#.#.", "#..#.", "#####", "...#.", "...#."),
    '5': ("#####", "#....", "####.", "....#", "....#", "#...#", ".###."),
    '6': ("..##.", ".#...", "#....", "####.", "#...#", "#...#", ".###."),
    '7': ("#####", "....#", "...#.", "..#..", ".#...", ".#...", ".#..."),
    '8': (".###.", "#...#", "#...#", ".###.", "#...#", "#...#", ".###."),
    '9': (".###.", "#...#", "#...#", ".####", "....#", "...#.", ".##.."),
    ' ': (".....", ".....", ".....", ".....", ".....", ".....", "....."),
    '-': (".....", ".....", ".....", "#####", ".....", ".....", "....."),
    '/': ("....#", "....#", "...#.", "..#..", ".#...", "#....", "#...."),
    '(': ("...#.", "..#..", ".#...", ".#...", ".#...", "..#..", "...#."),
    ')': (".#...", "..#..", "...#.", "...#.", "...#.", "..#..", ".#..."),
    '+': (".....", "..#..", "..#..", "#####", "..#..", "..#..", "....."),
    '.': (".....", ".....", ".....", ".....", ".....", ".##..", ".##.."),
    ':': (".....", ".##..", ".##..", ".....", ".##..", ".##..", "....."),
    '?': (".###.", "#...#", "....#", "...#.", "..#..", ".....", "..#.."),
    '!': ("..#..", "..#..", "..#..", "..#..", "..#..", ".....", "..#.."),
}

BG = (16, 21, 28)
BORDER = (44, 58, 77)
ACCENT = (79, 163, 224)
TEXT = (215, 224, 234)
MUTED = (147, 164, 184)


def set_px(buf, w, h, x, y, color):
    if 0 <= x < w and 0 <= y < h:
        i = (y * w + x) * 3
        buf[i:i + 3] = bytes(color)


def fill_rect(buf, w, h, x0, y0, x1, y1, color):
    for y in range(max(0, y0), min(h, y1)):
        for x in range(max(0, x0), min(w, x1)):
            set_px(buf, w, h, x, y, color)


def draw_text(buf, w, h, x, y, s, scale, color):
    for ch in s.upper():
        glyph = FONT.get(ch, FONT[' '])
        for r, row in enumerate(glyph):
            for c, px in enumerate(row):
                if px == '#':
                    fill_rect(buf, w, h, x + c * scale, y + r * scale,
                              x + (c + 1) * scale, y + (r + 1) * scale, color)
        x += 6 * scale
    return x


def text_width(s, scale):
    return len(s) * 6 * scale - scale if s else 0


def make_image(path, w, h, lines, title_scale, sub_scale):
    buf = bytearray(bytes(BG) * (w * h))
    # outer border + dashed accent inner border
    t = 8
    fill_rect(buf, w, h, 0, 0, w, t, BORDER)
    fill_rect(buf, w, h, 0, h - t, w, h, BORDER)
    fill_rect(buf, w, h, 0, 0, t, h, BORDER)
    fill_rect(buf, w, h, w - t, 0, w, h, BORDER)
    dash, gap, inset, th = 28, 20, 18, 3
    for x in range(inset, w - inset, dash + gap):
        fill_rect(buf, w, h, x, inset, min(x + dash, w - inset), inset + th, ACCENT)
        fill_rect(buf, w, h, x, h - inset - th, min(x + dash, w - inset), h - inset, ACCENT)
    for y in range(inset, h - inset, dash + gap):
        fill_rect(buf, w, h, inset, y, inset + th, min(y + dash, h - inset), ACCENT)
        fill_rect(buf, w, h, w - inset - th, y, w - inset, min(y + dash, h - inset), ACCENT)

    # layout lines vertically centered
    heights = []
    for i, (s, scale, _color) in enumerate(lines):
        heights.append(7 * scale if s else sub_scale * 3)
    gap_y = sub_scale * 4
    total = sum(heights) + gap_y * (len(lines) - 1)
    y = (h - total) // 2
    for (s, scale, color), lh in zip(lines, heights):
        if s:
            x = (w - text_width(s, scale)) // 2
            draw_text(buf, w, h, x, y, s, scale, color)
        y += lh + gap_y

    write_png(path, w, h, buf)
    print("written", path.name, f"{w}x{h}")


def write_png(path, w, h, buf):
    raw = b"".join(b"\x00" + bytes(buf[y * w * 3:(y + 1) * w * 3]) for y in range(h))

    def chunk(typ, data):
        return (struct.pack(">I", len(data)) + typ + data
                + struct.pack(">I", zlib.crc32(typ + data) & 0xFFFFFFFF))

    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
           + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))
    path.write_bytes(png)


PC = (1280, 800, 7, 4)
ANDROID = (540, 1200, 5, 3)
PLACEHOLDER = "(PLACEHOLDER - IMAGE A REMPLACER)"

IMAGES = [
    # (filename, size, lines[(text, scale, color)])
    ("pc-main.png", PC, [
        ("MESHFIELD - PC", 7, TEXT),
        ("VUE PRINCIPALE", 5, ACCENT),
        ("CARTE + NOEUDS + MESSAGES", 4, MUTED),
        ("", 4, MUTED),
        (PLACEHOLDER, 3, MUTED),
    ]),
    ("pc-radio.png", PC, [
        ("MESHFIELD - PC", 7, TEXT),
        ("CONNEXION RADIO", 5, ACCENT),
        ("SERIAL / BLUETOOTH - SCAN BLE", 4, MUTED),
        ("", 4, MUTED),
        (PLACEHOLDER, 3, MUTED),
    ]),
    ("pc-objects.png", PC, [
        ("MESHFIELD - PC", 7, TEXT),
        ("OBJETS TACTIQUES", 5, ACCENT),
        ("POINT / ZONE / CHEMIN", 4, MUTED),
        ("", 4, MUTED),
        (PLACEHOLDER, 3, MUTED),
    ]),
    ("pc-campaign.png", PC, [
        ("MESHFIELD - PC", 7, TEXT),
        ("CAMPAGNES", 5, ACCENT),
        ("SELECTEUR + PARTAGER + EFFACER", 4, MUTED),
        ("", 4, MUTED),
        (PLACEHOLDER, 3, MUTED),
    ]),
    ("pc-tools.png", PC, [
        ("MESHFIELD - PC", 7, TEXT),
        ("MENU TOOLS", 5, ACCENT),
        ("CACHE TUILES / JOURNAL / REGLAGES", 4, MUTED),
        ("", 4, MUTED),
        (PLACEHOLDER, 3, MUTED),
    ]),
    ("android-pairing.png", ANDROID, [
        ("MESHFIELD", 6, TEXT),
        ("ANDROID", 5, ACCENT),
        ("APPARIAGE BLE", 4, MUTED),
        ("", 3, MUTED),
        ("(PLACEHOLDER)", 3, MUTED),
    ]),
    ("android-map.png", ANDROID, [
        ("MESHFIELD", 6, TEXT),
        ("ANDROID", 5, ACCENT),
        ("CARTE + BARRE DU BAS", 4, MUTED),
        ("", 3, MUTED),
        ("(PLACEHOLDER)", 3, MUTED),
    ]),
    ("android-pose.png", ANDROID, [
        ("MESHFIELD", 6, TEXT),
        ("ANDROID", 5, ACCENT),
        ("FEUILLE POSE", 4, MUTED),
        ("POINT / ZONE / CHEMIN", 3, MUTED),
        ("", 3, MUTED),
        ("(PLACEHOLDER)", 3, MUTED),
    ]),
    ("android-tools.png", ANDROID, [
        ("MESHFIELD", 6, TEXT),
        ("ANDROID", 5, ACCENT),
        ("FEUILLE TOOLS", 4, MUTED),
        ("CANAL / OBJETS / NOEUDS / LOG", 3, MUTED),
        ("", 3, MUTED),
        ("(PLACEHOLDER)", 3, MUTED),
    ]),
    ("android-node-card.png", ANDROID, [
        ("MESHFIELD", 6, TEXT),
        ("ANDROID", 5, ACCENT),
        ("CARTE DE NOEUD", 4, MUTED),
        ("", 3, MUTED),
        ("(PLACEHOLDER)", 3, MUTED),
    ]),
]


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for name, (w, h, ts, ss), lines in IMAGES:
        make_image(OUT / name, w, h, lines, ts, ss)


if __name__ == "__main__":
    main()
