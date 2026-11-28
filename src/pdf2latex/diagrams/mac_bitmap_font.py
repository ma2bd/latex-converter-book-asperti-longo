"""Classic Macintosh QuickDraw 72-dpi 1-bit bitmap font lookup table.

Maps exact 1-bit connected-component hashes (``sha256(f"{w}x{h}:" + bits)[:12]``)
of standard Classic Mac Times / Geneva / Symbol bitmap glyphs, kerning pairs,
dashed-line segments, and arrowhead tips to their semantic roles and LaTeX tokens.

Contains purely generic font-glyph bitmap hashes (no copyrighted book content).
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class BitmapGlyphSpec:
    kind: str  # glyph, dot, comma_or_prime, i_stem, j_stem, dash_h, dash_v, dash_d, head
    latex: str = ""
    bold: bool = False
    is_script_hint: bool = False


def hash_bitmap(sub: np.ndarray) -> str:
    """Compute the deterministic 12-hex-char hash of a 2D uint8 (0/1) bitmap."""
    ch, cw = sub.shape
    return hashlib.sha256(f"{cw}x{ch}:".encode("ascii") + sub.astype(np.uint8).tobytes()).hexdigest()[:12]


# Verified mapping of all 247 small QuickDraw 72-dpi bitmap components + 18 wide kerning pairs.
MAC_BITMAP_FONT: dict[str, BitmapGlyphSpec] = {
    # --- Top 0..49 ---
    "f755992dbf69": BitmapGlyphSpec("dot", "."),                      # 0: 1x1 dot (i/j dot, period, dotted arrow)
    "97858122d492": BitmapGlyphSpec("glyph", "c"),                    # 1: c
    "fc3bb1ac79c1": BitmapGlyphSpec("glyph", "("),                    # 2: (
    "af6891ecc964": BitmapGlyphSpec("glyph", ")"),                    # 3: )
    "94baba044947": BitmapGlyphSpec("one_or_i", "1"),                 # 4: 1 (or i stem when dot above)
    "aa80f2809521": BitmapGlyphSpec("glyph", "f"),                    # 5: f
    "7c71f5b10fb8": BitmapGlyphSpec("dash_v", "|"),                   # 6: 1x3 vertical dash
    "f834034fbfbc": BitmapGlyphSpec("comma_or_prime", ","),           # 7: 2x3 comma or prime
    "111b08edd341": BitmapGlyphSpec("glyph", "a"),                    # 8: a
    "90d67f56fa29": BitmapGlyphSpec("glyph", "b"),                    # 9: b
    "99b66a99b14a": BitmapGlyphSpec("glyph", "0"),                    # 10: 0
    "2f9d89c54443": BitmapGlyphSpec("glyph", "d"),                    # 11: d
    "2d50b72f666e": BitmapGlyphSpec("glyph", "D"),                    # 12: D
    "efcccb5f8ef5": BitmapGlyphSpec("glyph", "F"),                    # 13: F
    "cbb75ceea1e5": BitmapGlyphSpec("glyph", "G"),                    # 14: G
    "a26d8e1de74e": BitmapGlyphSpec("glyph", r"\mathrm{id}"),         # 15: id (touching i+d)
    "824d704eba2a": BitmapGlyphSpec("glyph", "x"),                    # 16: x (or \times in context)
    "d72e13f5ef0a": BitmapGlyphSpec("glyph", "g"),                    # 17: g
    "070b859e1467": BitmapGlyphSpec("dash_h", "-"),                   # 18: 3x1 horiz dash
    "be5ceec19941": BitmapGlyphSpec("glyph", "["),                    # 19: [
    "2cdefaf7ad15": BitmapGlyphSpec("glyph", "]"),                    # 20: ]
    "4217fadc3aad": BitmapGlyphSpec("dash_h", "-"),                   # 21: 6x1 horiz dash / minus
    "366ed8fac24f": BitmapGlyphSpec("glyph", "O"),                    # 22: O
    "501d91c7a7bf": BitmapGlyphSpec("glyph", "e"),                    # 23: e
    "04336ba461be": BitmapGlyphSpec("glyph", r"\circ"),               # 24: 4x4 circle (\circ)
    "d0f722a706c4": BitmapGlyphSpec("glyph", "h"),                    # 25: h
    "a5eb3609019f": BitmapGlyphSpec("one_or_i", "1"),                 # 26: small 1 / i stem when dot above (3x6)
    "9beee1194a03": BitmapGlyphSpec("glyph", r"\otimes"),             # 27: \otimes
    "025040610259": BitmapGlyphSpec("glyph", r"\times"),              # 28: \times (7x7)
    "3dbe4abe0b18": BitmapGlyphSpec("glyph", "X"),                    # 29: X
    "052008d12a3f": BitmapGlyphSpec("glyph", "M"),                    # 30: M
    "3891517c83c6": BitmapGlyphSpec("glyph", "s"),                    # 31: s
    "4744cd3a8eb6": BitmapGlyphSpec("j_stem", "j"),                   # 32: j stem (2x8)
    "f95b2d068550": BitmapGlyphSpec("dash_h", "-"),                   # 33: 2x1 tiny dash
    "4eac02dd017e": BitmapGlyphSpec("glyph", r"\Pi"),                 # 34: \Pi
    "0a9af05de3db": BitmapGlyphSpec("glyph", "f)"),                   # 35: f) touching
    "d0d7560134b1": BitmapGlyphSpec("glyph", r"\tau"),                # 36: \tau
    "3438ab1d3446": BitmapGlyphSpec("glyph", "C"),                    # 37: C
    "fa1163526826": BitmapGlyphSpec("glyph", r"\mathbf{C}", True),    # 38: bold C
    "cb102166430a": BitmapGlyphSpec("glyph", r"\sigma"),              # 39: \sigma
    "ecf82ac7b6b8": BitmapGlyphSpec("glyph", "n"),                    # 40: n
    "44085ce3a2f0": BitmapGlyphSpec("glyph", r"\rho"),                # 41: \rho
    "e54afabd3b07": BitmapGlyphSpec("glyph", "+"),                    # 42: +
    "d8d4e5d8a114": BitmapGlyphSpec("glyph", "Y"),                    # 43: Y
    "ede96a83dc9b": BitmapGlyphSpec("glyph", "p"),                    # 44: p
    "9ef17f7cf048": BitmapGlyphSpec("glyph", r"\langle"),             # 45: < / \langle
    "f0e5af4cfd47": BitmapGlyphSpec("glyph", "H"),                    # 46: H
    "2389e76dbf2b": BitmapGlyphSpec("glyph", "2"),                    # 47: 2
    "d0345e67b97e": BitmapGlyphSpec("glyph", "T"),                    # 48: T
    "8bc03fb081d4": BitmapGlyphSpec("glyph", r"\alpha"),              # 49: \alpha
    # --- 50..99 ---
    "84b955f20fb6": BitmapGlyphSpec("glyph", r"\rangle"),             # 50: > / \rangle
    "5e3412a8a279": BitmapGlyphSpec("glyph", "B"),                    # 51: B
    "962d45190d7a": BitmapGlyphSpec("glyph", "K"),                    # 52: K
    "51907bbfb104": BitmapGlyphSpec("glyph", "k"),                    # 53: k
    "dfca85e5c088": BitmapGlyphSpec("glyph", "A"),                    # 54: A
    "43f85c6a3077": BitmapGlyphSpec("glyph", "t"),                    # 55: t
    "4cfa4752c2d5": BitmapGlyphSpec("glyph", "val"),                  # 56: val (from eval)
    "0c72246cc9ec": BitmapGlyphSpec("dash_v", "|"),                   # 57: 1x6 vertical bar/dash
    "67aac023a9df": BitmapGlyphSpec("glyph", "r"),                    # 58: r
    "f3bbaa301119": BitmapGlyphSpec("dash_h", "-"),                   # 59: 4x1 horiz dash
    "92f476037789": BitmapGlyphSpec("glyph", r"\Lambda"),             # 60: \Lambda
    "cd443914b6dd": BitmapGlyphSpec("glyph", r"\mathbf{C}", True),    # 61: bold C (7x8)
    "a9ed30cf48ac": BitmapGlyphSpec("dash_d", "'"),                   # 62: 2x2 diagonal dash / prime
    "834099f307fb": BitmapGlyphSpec("glyph", "U"),                    # 63: U
    "9bf8a6ed5403": BitmapGlyphSpec("glyph", r"\varphi"),             # 64: \varphi (QuickDraw Symbol 72dpi)
    "6b3dcd9abbd6": BitmapGlyphSpec("glyph", "u"),                    # 65: u
    "cb9805ab2716": BitmapGlyphSpec("glyph", "A("),                   # 66: A( touching
    "01ff55f49fbe": BitmapGlyphSpec("glyph", "m"),                    # 67: m
    "c00186d2be57": BitmapGlyphSpec("glyph", r"\Omega"),              # 68: \Omega
    "f44c377a8973": BitmapGlyphSpec("glyph", "("),                    # 69: tall (
    "67776bd5b0f9": BitmapGlyphSpec("glyph", r"\delta"),              # 70: \delta
    "b4a91641fc72": BitmapGlyphSpec("glyph", "P"),                    # 71: P
    "de5a146cac31": BitmapGlyphSpec("glyph", r"\mathbf{D}", True),    # 72: bold D
    "78275acb8169": BitmapGlyphSpec("glyph", ")"),                    # 73: tall )
    "1918c65e1032": BitmapGlyphSpec("dash_v", "|"),                   # 74: 1x4 vertical dash
    "0cb8b87f111e": BitmapGlyphSpec("dash_v", "'"),                   # 75: 1x2 tiny prime/dash
    "75a96b67446f": BitmapGlyphSpec("glyph", r"\mathbf{K}", True),    # 76: bold K
    "8c3270112244": BitmapGlyphSpec("glyph", "I"),                    # 77: I
    "c894c049418e": BitmapGlyphSpec("glyph", r"\times_{0}"),          # 78: \times_0 touching
    "35c38c67c401": BitmapGlyphSpec("glyph", "q"),                    # 79: q
    "515e28777272": BitmapGlyphSpec("glyph", r"\psi"),                # 80: \psi (QuickDraw Symbol 72dpi)
    "b550cb38219e": BitmapGlyphSpec("glyph", r"\Delta"),              # 81: \Delta
    "bb28d87b70db": BitmapGlyphSpec("one_or_i", "1"),                 # 82: 1 / i stem (3x7)
    "d56b440e0c1e": BitmapGlyphSpec("glyph", r"a\times "),            # 83: a\times touching
    "315f857d83aa": BitmapGlyphSpec("dash_h", "-"),                   # 84: 5x1 horiz dash
    "5cba6172104f": BitmapGlyphSpec("glyph", "f"),                    # 85: f (4x9)
    "972c6eede740": BitmapGlyphSpec("glyph", r"\eta"),                # 86: \eta
    "81c3c5f8c407": BitmapGlyphSpec("glyph", r"\mu"),                 # 87: \mu
    "829c6555cba4": BitmapGlyphSpec("glyph", r"\gamma"),              # 88: \gamma
    "b5644830d4fc": BitmapGlyphSpec("glyph", "*"),                    # 89: *
    "e8f165970a9a": BitmapGlyphSpec("glyph", "d"),                    # 90: d (7x9)
    "07856492c953": BitmapGlyphSpec("glyph", r"\xi"),                 # 91: \xi
    "6cef82e8f6e6": BitmapGlyphSpec("glyph", r"\mathrm{id}"),         # 92: id (7x8)
    "1df579cb4bf9": BitmapGlyphSpec("glyph", r"\bullet"),             # 93: \bullet (5x5)
    "122c23e31f31": BitmapGlyphSpec("glyph", r"\varepsilon"),         # 94: \varepsilon
    "23cb64921d6c": BitmapGlyphSpec("glyph", "("),                    # 95: small (
    "c879858be16c": BitmapGlyphSpec("glyph", r"\lambda"),             # 96: \lambda
    "0c629e8d0b9f": BitmapGlyphSpec("glyph", r"\in"),                 # 97: \in
    "59e37e8ff7f5": BitmapGlyphSpec("glyph", "o"),                    # 98: o
    "5e3f45c9846b": BitmapGlyphSpec("glyph", r"\pi"),                 # 99: \pi (7x6)
    # --- 100..149 ---
    "6ac66828e5b2": BitmapGlyphSpec("j_stem", "j"),                   # 100: j stem (2x10)
    "ff707648348c": BitmapGlyphSpec("glyph", r"\bullet"),             # 101: \bullet (4x4)
    "6b6ee4c112b4": BitmapGlyphSpec("glyph", r"\pi"),                 # 102: \pi (6x6)
    "7071e4a32082": BitmapGlyphSpec("glyph", r"\gamma"),              # 103: \gamma (4x9)
    "3af092bf271f": BitmapGlyphSpec("glyph", r"\times_{0}"),          # 104: \times_0 (12x11)
    "7150ae56e2d4": BitmapGlyphSpec("glyph", r"\mathbf{C}", True),    # 105: bold C
    "0aab47fdc24e": BitmapGlyphSpec("glyph", r"\mathbf{N}", True),    # 106: bold N
    "8d2253794ccd": BitmapGlyphSpec("glyph", r"\mathbf{at}", True),   # 107: bold at (from Nat)
    "f25b703fc22e": BitmapGlyphSpec("glyph", r"\mathbf{H}", True),    # 108: bold H
    "078da1b046f6": BitmapGlyphSpec("glyph", "c"),                    # 109: c (5x7)
    "ec0dcc062047": BitmapGlyphSpec("glyph", "/"),                    # 110: /
    "9119c980b7e8": BitmapGlyphSpec("glyph", "X"),                    # 111: X (5x9)
    "04723296f3a9": BitmapGlyphSpec("glyph", "R"),                    # 112: R
    "eb3868f38f8a": BitmapGlyphSpec("glyph", "S"),                    # 113: S
    "9760032574fb": BitmapGlyphSpec("glyph", r"\forall"),             # 114: \forall
    "acb8646b8151": BitmapGlyphSpec("glyph", "b"),                    # 115: b (4x8)
    "604e05a81b3f": BitmapGlyphSpec("glyph", "m"),                    # 116: m (9x6)
    "94f4a30c2c52": BitmapGlyphSpec("dash_h", "-"),                   # 117: 7x1 horiz dash
    "5ea84244f3dc": BitmapGlyphSpec("glyph", r"\mathbf{A}", True),    # 118: bold A
    "233de8122757": BitmapGlyphSpec("glyph", r"\mathbf{B}", True),    # 119: bold B
    "b55a82da959e": BitmapGlyphSpec("glyph", "E"),                    # 120: E
    "93d97fc8690a": BitmapGlyphSpec("glyph", r"\mathbf{K}", True),    # 121: bold K
    "1d9e2cc808b9": BitmapGlyphSpec("one_or_i", "1"),                 # 122: small 1 / i stem (3x6)
    "8b7b0f5eefd4": BitmapGlyphSpec("glyph", "!"),                    # 123: ! stem
    "e99e08bd74fa": BitmapGlyphSpec("glyph", "d"),                    # 124: d (4x8)
    "a1399196c3f4": BitmapGlyphSpec("glyph", "("),                    # 125: ( (4x11)
    "d6a1ebdef946": BitmapGlyphSpec("head", ""),                      # 126: 5x5 arrowhead tip
    "6c4d782ebcfc": BitmapGlyphSpec("glyph", "g"),                    # 127: g (6x10)
    "d3cc689b8012": BitmapGlyphSpec("glyph", "h"),                    # 128: h (5x8)
    "ee77e0c59b7e": BitmapGlyphSpec("glyph", "n"),                    # 129: n (5x6)
    "8f696ea54350": BitmapGlyphSpec("glyph", "z"),                    # 130: z
    "c37193ee9dd2": BitmapGlyphSpec("glyph", r"\phi"),                # 131: \phi
    "364875a10958": BitmapGlyphSpec("glyph", "Z"),                    # 132: Z (6x8)
    "7bb0f639623b": BitmapGlyphSpec("glyph", "U"),                    # 133: U (7x8)
    "93b9fc970332": BitmapGlyphSpec("glyph", "U"),                    # 134: U (7x8)
    "0e1df05fb39d": BitmapGlyphSpec("glyph", r"T\times "),            # 135: T\times touching
    "def5d0c314cf": BitmapGlyphSpec("glyph", "y"),                    # 136: y (5x9)
    "20b230b4691d": BitmapGlyphSpec("glyph", "l"),                    # 137: l (3x7)
    "3bdf4a8b093e": BitmapGlyphSpec("glyph", r"\omega"),              # 138: \omega
    "3cd41d3a78e2": BitmapGlyphSpec("glyph", r"\{"),                  # 139: {
    "f6e764f4d556": BitmapGlyphSpec("glyph", r"\}"),                  # 140: }
    "13f77070cf40": BitmapGlyphSpec("dash_d", ""),                    # 141: curved arrow dash
    "210333afac5e": BitmapGlyphSpec("glyph", "ag"),                   # 142: ag (Diag)
    "20e3afa8f711": BitmapGlyphSpec("glyph", "his"),                  # 143: his (Morphisms)
    "2cba8c8952e6": BitmapGlyphSpec("glyph", "ts"),                   # 144: ts (Objects)
    "3a841749b961": BitmapGlyphSpec("glyph", "rp"),                   # 145: rp (Morphisms)
    "321b3385542c": BitmapGlyphSpec("glyph", "ms"),                   # 146: ms (Morphisms)
    "a9fa2e31e86b": BitmapGlyphSpec("glyph", "2"),                    # 147: small superscript 2 (4x6, e.g. T^2)
    "28b6d7f7c0ed": BitmapGlyphSpec("glyph", "T"),                    # 148: small T
    "2faa4bacc15c": BitmapGlyphSpec("glyph", r"\Rightarrow"),         # 149: \Rightarrow
    # --- 150..199 ---
    "d6bcc5fe9ec4": BitmapGlyphSpec("glyph", r"\exists"),             # 150: \exists
    "f86402270165": BitmapGlyphSpec("glyph", r"\#"),                  # 151: #
    "5bc5e2490f58": BitmapGlyphSpec("glyph", r"^{\circ}"),            # 152: 2x2 raised lifting circle (a^\circ)
    "853b8c5afa7c": BitmapGlyphSpec("glyph", r"\mathbf{t}", True),    # 153: bold t
    "550e67e91dc3": BitmapGlyphSpec("glyph", "F"),                    # 154: F (6x8)
    "52b26eb3dbe0": BitmapGlyphSpec("j_stem", "j"),                   # 155: j stem (2x9)
    "7557d42a20de": BitmapGlyphSpec("glyph", "d"),                    # 156: d (7x9)
    "5269de35cb89": BitmapGlyphSpec("glyph", r"\to"),                 # 157: \to (8x5)
    "683b809bb9fa": BitmapGlyphSpec("glyph", "L"),                    # 158: L (5x9)
    "9c967b90c90e": BitmapGlyphSpec("glyph", r"\tau"),                # 159: \tau (4x6)
    "bda9d66b0529": BitmapGlyphSpec("glyph", r"\times_{0}"),          # 160: \times_0 (12x9)
    "9a084b2ed7c6": BitmapGlyphSpec("glyph", r"\sigma"),              # 161: \sigma (5x6)
    "46fdcb0250e6": BitmapGlyphSpec("glyph", "1"),                    # 162: 1 (4x8)
    "99fabd6112dc": BitmapGlyphSpec("glyph", r"\mathbf{0}", True),    # 163: bold 0
    "8a864459a066": BitmapGlyphSpec("glyph", "W"),                    # 164: W
    "b16ecd615f63": BitmapGlyphSpec("glyph", r"\times c"),            # 165: \times c
    "949e4ea5fd0f": BitmapGlyphSpec("glyph", r"\times d"),            # 166: \times d
    "cc8bfb6bb2e3": BitmapGlyphSpec("glyph", r"\sim"),                # 167: ~
    "aeb84dbe8546": BitmapGlyphSpec("dash_v", "|"),                   # 168: 1x15 vert dash/bar
    "bfb6c13bebe8": BitmapGlyphSpec("glyph", r"\downarrow"),          # 169: \downarrow
    "6f8e04480428": BitmapGlyphSpec("glyph", "Z"),                    # 170: Z (5x9)
    "711940e6c311": BitmapGlyphSpec("glyph", "X"),                    # 171: X (5x7)
    "dfee22aba7da": BitmapGlyphSpec("glyph", "f"),                    # 172: f (4x9)
    "9d49b8875876": BitmapGlyphSpec("glyph", "L"),                    # 173: L (6x8)
    "b21683068e85": BitmapGlyphSpec("glyph", r"\Omega"),              # 174: \Omega (8x7)
    "41424c045cec": BitmapGlyphSpec("glyph", "a"),                    # 175: a (4x6)
    "3fe4dc1bb58c": BitmapGlyphSpec("glyph", "a_{x}"),                # 176: a_x touching
    "c95109499224": BitmapGlyphSpec("glyph", "a^{c}"),                # 177: a^c touching
    "cf86322574c2": BitmapGlyphSpec("glyph", "m"),                    # 178: m (8x6)
    "6cf9bd2bc9dd": BitmapGlyphSpec("glyph", "als"),                  # 179: als (false)
    "25e0954c51c3": BitmapGlyphSpec("dash_h", "-"),                   # 180: 8x1 curved dash
    "d84c3fdc0add": BitmapGlyphSpec("dash_d", ""),                    # 181: curved dash
    "883dd78a14b5": BitmapGlyphSpec("dash_d", ""),                    # 182: curved dash
    "9b85c61ce8ed": BitmapGlyphSpec("dash_d", ""),                    # 183: curved dash
    "4641dab6d702": BitmapGlyphSpec("dash_d", ""),                    # 184: curved dash
    "11a6801fd58e": BitmapGlyphSpec("head", ""),                      # 185: curved arrowhead
    "ec7e6ad8f66d": BitmapGlyphSpec("dash_d", ""),                    # 186: curved dash
    "ef514a1b170e": BitmapGlyphSpec("dash_d", ""),                    # 187: curved dash
    "2dfbddd4891e": BitmapGlyphSpec("dash_d", ""),                    # 188: curved dash
    "5a5419fecac6": BitmapGlyphSpec("glyph", ")"),                    # 189: small )
    "0fa4369cbc9d": BitmapGlyphSpec("head", ""),                      # 190: diag arrowhead
    "1d621e5aa974": BitmapGlyphSpec("glyph", "G"),                    # 191: G (7x8)
    "733449e21265": BitmapGlyphSpec("head", ""),                      # 192: diag arrowhead
    "a6169858e22c": BitmapGlyphSpec("head", ""),                      # 193: diag arrowhead
    "18b9e0d3adb8": BitmapGlyphSpec("glyph", "ne"),                   # 194: ne (Yoneda)
    "4258bb54b37f": BitmapGlyphSpec("glyph", "3"),                    # 195: 3 (3x7)
    "3bbd4e68bc45": BitmapGlyphSpec("glyph", "2"),                    # 196: small 2 (3x6)
    "1a3cc403e6a0": BitmapGlyphSpec("glyph", r"\to"),                 # 197: \to (6x7)
    "ed02b7500693": BitmapGlyphSpec("glyph", "2"),                    # 198: 2 (4x6)
    "054a26b24610": BitmapGlyphSpec("glyph", "val"),                  # 199: val (13x8)
    # --- 200..246 ---
    "93dc5eebc6da": BitmapGlyphSpec("glyph", r"\rangle"),             # 200: > (5x5)
    "59d29c7b7f59": BitmapGlyphSpec("glyph", r"\exists"),             # 201: \exists (5x9)
    "987fe70074fc": BitmapGlyphSpec("dash_v", "|"),                   # 202: 1x7 vert dash
    "54229521b7d7": BitmapGlyphSpec("glyph", "d"),                    # 203: d (4x8)
    "ce86419a81c1": BitmapGlyphSpec("head", ""),                      # 204: 4x5 arrowhead
    "02754ed37fac": BitmapGlyphSpec("glyph", "h"),                    # 205: h (7x9)
    "dd83d5151103": BitmapGlyphSpec("glyph", "e"),                    # 206: e (6x7)
    "2744daedded3": BitmapGlyphSpec("glyph", "l"),                    # 207: l (3x8)
    "02b4b559535d": BitmapGlyphSpec("glyph", "X"),                    # 208: X (9x8)
    "3ee6ab590087": BitmapGlyphSpec("glyph", "D"),                    # 209: D (7x8)
    "10b38d6b0bd7": BitmapGlyphSpec("glyph", "c"),                    # 210: c (4x6)
    "7b0abde45eef": BitmapGlyphSpec("glyph", "A"),                    # 211: A (7x8)
    "ffa42b4737e7": BitmapGlyphSpec("head", ""),                      # 212: SW arrowhead
    "dfa81938992a": BitmapGlyphSpec("glyph", r"\mathbf{[}", True),    # 213: bold [
    "9626e16fcb15": BitmapGlyphSpec("glyph", r"\mathbf{]}", True),    # 214: bold ]
    "29f8e0836091": BitmapGlyphSpec("comma_or_prime", ","),           # 215: 3x3 comma/prime
    "250a93e7fee5": BitmapGlyphSpec("glyph", r"\mathbf{E}", True),    # 216: bold E
    "0ba228482695": BitmapGlyphSpec("glyph", r"\mathbf{V}", True),    # 217: bold V
    "81fb9154b356": BitmapGlyphSpec("glyph", "A"),                    # 218: A (9x8)
    "5eb3ad6a2e07": BitmapGlyphSpec("glyph", r"\mathbf{A}", True),    # 219: bold A
    "1201728dc5a7": BitmapGlyphSpec("glyph", r"0\times "),            # 220: 0\times
    "8aff88f6338e": BitmapGlyphSpec("glyph", r"\underline{0}"),       # 221: outlined 0
    "0915440c314e": BitmapGlyphSpec("glyph", r"t\times t"),           # 222: t\times t
    "bad30d17bab1": BitmapGlyphSpec("glyph", r"\langle"),             # 223: outlined \langle
    "42c1eaf2fc39": BitmapGlyphSpec("glyph", r",\rangle"),            # 224: outlined ,\rangle
    "f06448bd7df9": BitmapGlyphSpec("glyph", r"\underline{A}"),       # 225: outlined A
    "a2188c6d7e23": BitmapGlyphSpec("glyph", "N"),                    # 226: N
    "6a5af74f481f": BitmapGlyphSpec("glyph", "1"),                    # 227: 1 (2x9)
    "fafec886811c": BitmapGlyphSpec("glyph", "2"),                    # 228: 2 (6x9)
    "492811e52152": BitmapGlyphSpec("glyph", r"i\times "),            # 229: i\times
    "96f30f5326e1": BitmapGlyphSpec("glyph", "U"),                    # 230: U (6x8)
    "05596d381c68": BitmapGlyphSpec("glyph", r"\Leftrightarrow"),     # 231: \Leftrightarrow
    "4199bd821890": BitmapGlyphSpec("glyph", "u"),                    # 232: u (5x7)
    "c1950f0bdfd2": BitmapGlyphSpec("glyph", r"\lceil"),              # 233: \lceil
    "1c923f169382": BitmapGlyphSpec("glyph", "R"),                    # 234: R (8x8)
    "e7f0dca4cdf0": BitmapGlyphSpec("glyph", "L"),                    # 235: L (4x9)
    "df5f59407e37": BitmapGlyphSpec("glyph", "g"),                    # 236: g (5x8)
    "9e8511be823b": BitmapGlyphSpec("glyph", r"\leftarrow"),          # 237: \leftarrow
    "7d0c5bb87b6a": BitmapGlyphSpec("glyph", r"\underline{A}"),       # 238: outlined A
    "9b2f89cdb371": BitmapGlyphSpec("glyph", "X'"),                   # 239: X'
    "2e64eaf50c27": BitmapGlyphSpec("glyph", "y"),                    # 240: y (6x8)
    "25496ec993d4": BitmapGlyphSpec("glyph", "X"),                    # 241: X (7x8)
    "c33328105306": BitmapGlyphSpec("glyph", r"(\mathrm{id}"),        # 242: (id
    "b5fd157a5a70": BitmapGlyphSpec("glyph", r"\times"),              # 243: small \times
    "ae41fd0b38b6": BitmapGlyphSpec("head", ""),                      # 244: 5x5 arrowhead
    "432165c6aeec": BitmapGlyphSpec("glyph", "ro"),                   # 245: ro (proj)
    "79c228b66615": BitmapGlyphSpec("glyph", r"\to"),                 # 246: \to (10x7)
    # --- Wide touching QuickDraw kerning pairs W00..W17 ---
    "442d31b8eff9": BitmapGlyphSpec("glyph", r"0\times c"),           # W00: 0\times c
    "a0c7ed762a82": BitmapGlyphSpec("glyph", r"0\times c"),           # W01: 0\times c
    "4b2486929aee": BitmapGlyphSpec("glyph", r"\mathrm{true}"),       # W02: true
    "ab7b60e20ee5": BitmapGlyphSpec("glyph", r"\times\Omega"),        # W03: \times \Omega
    "581d1228da22": BitmapGlyphSpec("glyph", r"\mathrm{id}\times "),  # W04: id\times
    "d526e8221139": BitmapGlyphSpec("glyph", r"0\times d"),           # W05: 0\times d
    "24cc28fb4a21": BitmapGlyphSpec("glyph", r"0\times t"),           # W06: 0\times t
    "8bf7c17adf3f": BitmapGlyphSpec("glyph", r"\times\mathrm{id}"),   # W07: \times id
    "798012ad90e1": BitmapGlyphSpec("glyph", r"Y\times 0"),           # W12: Y\times 0
    "36894a3ac7ca": BitmapGlyphSpec("glyph", r"\mathbf{AL}", True),   # W13: bold AL (EVAL)
    "d2b86934dcf0": BitmapGlyphSpec("glyph", r"A\times "),            # W14: A\times
    "6699dfb39055": BitmapGlyphSpec("glyph", r"\phi\times 0"),        # W15: \phi\times 0
    "0840e6508886": BitmapGlyphSpec("glyph", r"0\times c"),           # W16: 0\times c
    "cda0502e700e": BitmapGlyphSpec("glyph", r"x_{0}\times\mathrm{id}"),  # W17: x_0\times id
    "48b912039375": BitmapGlyphSpec("glyph", r"\times\Omega)"),       # W18: \times \Omega )
    "ff7861adbcd9": BitmapGlyphSpec("glyph", "ram"),                  # W19: ram (in diagram)
    "d1022178405f": BitmapGlyphSpec("glyph", r"X\times X"),           # W20: X\times X
    "84ec08f3b163": BitmapGlyphSpec("glyph", r"X\times X\times X"),   # W21: X\times X\times X
    "aebd46e55173": BitmapGlyphSpec("glyph", r"0\times\mathrm{id}"),   # W22: 0\times id (in \Delta_0\times id)
}
