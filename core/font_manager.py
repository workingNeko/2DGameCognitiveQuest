# core/font_manager.py
"""
High-Performance Font Management and Transparent Caching Engine.
Guarantees sub-millisecond font lookups by avoiding redundant OS registry
queries and font glyph rasterization on every frame.
Safely sanitizes unsupported unicode glyphs to eliminate missing-character boxes ('tofu').
"""

import io
import os
from collections import OrderedDict
import pygame

_FONT_CACHE = {}
_FONT_META_CACHE = {}
_FONT_GEN = 0
_USER_FONT_FAMILY = None
_USER_FONT_PATH = None
_USER_FONT_OFFSET = None
_ORIG_SYSFONT = None
_ORIG_FONT = None
_ORIG_DRAW_RECT = None
_ORIG_DRAW_CIRCLE = None
_ORIG_DRAW_LINE = None
_ORIG_DRAW_LINES = None
_ORIG_DRAW_POLYGON = None
_ORIG_DRAW_ELLIPSE = None
_PATCHED = False


def _safe_draw_rect(surface, color, rect, width=0, border_radius=0,
                     border_top_left_radius=-1, border_top_right_radius=-1,
                     border_bottom_left_radius=-1, border_bottom_right_radius=-1):
    """
    Transparently catches unsupported surface bit depth errors (e.g. on APU/fullscreen/dummy drivers)
    when border_radius is supplied, smoothly falling back to standard rectangle drawing.
    """
    try:
        return _ORIG_DRAW_RECT(surface, color, rect, width, border_radius,
                               border_top_left_radius, border_top_right_radius,
                               border_bottom_left_radius, border_bottom_right_radius)
    except (ValueError, TypeError, pygame.error):
        try:
            return _ORIG_DRAW_RECT(surface, color, rect, width)
        except Exception:
            return None


def _safe_draw_circle(surface, color, center, radius, width=0, *args, **kwargs):
    """Safely catches surface bit depth or unmapped display errors during Alt+Tab."""
    try:
        return _ORIG_DRAW_CIRCLE(surface, color, center, radius, width, *args, **kwargs)
    except (ValueError, TypeError, pygame.error):
        return None


def _safe_draw_line(surface, color, start_pos, end_pos, width=1):
    """Safely catches surface bit depth or unmapped display errors during Alt+Tab."""
    try:
        return _ORIG_DRAW_LINE(surface, color, start_pos, end_pos, width)
    except (ValueError, TypeError, pygame.error):
        return None


def _safe_draw_lines(surface, color, closed, points, width=1):
    """Safely catches surface bit depth or unmapped display errors during Alt+Tab."""
    try:
        return _ORIG_DRAW_LINES(surface, color, closed, points, width)
    except (ValueError, TypeError, pygame.error):
        return None


def _safe_draw_polygon(surface, color, points, width=0):
    """Safely catches surface bit depth or unmapped display errors during Alt+Tab."""
    try:
        return _ORIG_DRAW_POLYGON(surface, color, points, width)
    except (ValueError, TypeError, pygame.error):
        return None


def _safe_draw_ellipse(surface, color, rect, width=0):
    """Safely catches surface bit depth or unmapped display errors during Alt+Tab."""
    try:
        return _ORIG_DRAW_ELLIPSE(surface, color, rect, width)
    except (ValueError, TypeError, pygame.error):
        return None


GLYPH_REPLACEMENTS = {
    # Variation Selectors & Control Characters
    "\ufe0e": "",           # text presentation selector
    "\ufe0f": "",           # emoji variation selector
    "\ufeff": "",           # zero-width non-breaking space / BOM
    "\u200b": "",           # zero-width space
    "\u200c": "",           # zero-width non-joiner
    "\u200d": "",           # zero-width joiner
    "\u00ad": "",           # soft hyphen
    "\u00a0": " ",          # non-breaking space
    "\u202f": " ",          # narrow no-break space
    "\u2000": " ", "\u2001": " ", "\u2002": " ", "\u2003": " ", "\u2004": " ", "\u2005": " ",
    "\u2006": " ", "\u2007": " ", "\u2008": " ", "\u2009": " ", "\u200a": " ",

    # Smart Quotes & Apostrophes
    "\u2018": "'",          # left single curly quote
    "\u2019": "'",          # right single curly quote / apostrophe
    "\u201a": "'",          # single low-9 quote
    "\u201b": "'",          # single high-reversed-9 quote
    "\u201c": '"',          # left double curly quote
    "\u201d": '"',          # right double curly quote
    "\u201e": '"',          # double low-9 quote
    "\u201f": '"',          # double high-reversed-9 quote
    "\u00ab": '"',          # left-pointing double angle quote
    "\u00bb": '"',          # right-pointing double angle quote
    "\u2039": "'",          # single left-pointing angle quote
    "\u203a": "'",          # single right-pointing angle quote
    "\u2032": "'",          # prime (feet/minutes)
    "\u2033": '"',          # double prime (inches/seconds)
    "\u2035": "'",          # reversed prime
    "\u00b4": "'",          # acute accent
    "\u0060": "'",          # grave accent

    # Dashes & Hyphens
    "\u2014": "-",          # em dash
    "\u2013": "-",          # en dash
    "\u2015": "-",          # horizontal bar
    "\u2012": "-",          # figure dash
    "\u2010": "-",          # hyphen
    "\u2011": "-",          # non-breaking hyphen
    "\u2212": "-",          # mathematical minus sign

    # Arrows & Directional Indicators
    "\u2192": "->",         # right arrow
    "\u2190": "<-",         # left arrow
    "\u2191": "^",          # up arrow
    "\u2193": "v",          # down arrow
    "\u2794": "->",         # heavy wide-headed rightwards arrow
    "\u27a4": "->",         # black rightwards arrowhead
    "\u27a1": "->",         # black rightwards arrow
    "\u279c": "->",         # heavy round-tipped rightwards arrow
    "\u21d2": "=>",         # rightwards double arrow
    "\u21d0": "<=",         # leftwards double arrow
    "\u21ba": "",           # counterclockwise arrow
    "\u21bb": "",           # clockwise arrow
    "\u25c4": "<",          # left pointer
    "\u25ba": ">",          # right pointer
    "\u25b2": "^",          # up triangle
    "\u25bc": "v",          # down triangle
    "\u25be": ">",          # small down triangle
    "\u25b6": ">",          # black right-pointing triangle
    "\u25c0": "<",          # black left-pointing triangle
    "\u23e9": ">>",         # fast-forward
    "\u23ea": "<<",         # fast-rewind
    "\u23f8": "||",         # pause
    "\u23f5": ">",          # play button
    "\u23f4": "<",          # reverse play

    # Stars, Badges & Sparkles
    "\u2b50": "*",          # star emoji
    "\u2605": "*",          # black star
    "\u2606": "*",          # white star
    "\u2726": "+",          # 4-point star
    "\u2727": "*",          # white 4-pointed star
    "\u2728": "*",          # sparkles emoji
    "\u272a": "*",          # circled white star
    "\u2730": "*",          # shadowed star
    "\u273f": "*",          # black florette
    "\u2740": "*",          # white florette
    "\u2742": "*",          # circled open centre eight pointed star
    "\u2743": "*",          # heavy teardrop-spoked asterisk
    "\u274a": "*",          # eight teardrop-spoked asterisk
    "\U0001f31f": "*",      # glowing star
    "\U0001f320": "*",      # shooting star
    "\U0001f3c6": "[Trophy]",# trophy emoji
    "\U0001f389": "*",      # party popper emoji
    "\U0001f451": "[Crown]", # crown emoji

    # Checks, Crosses & Math Symbols
    "\u2713": "v",          # check mark
    "\u2714": "v",          # heavy check mark
    "\u2705": "[OK]",       # white heavy check mark
    "\u2715": "x",          # multiplication X
    "\u2716": "x",          # heavy multiplication X
    "\u2717": "x",          # ballot X
    "\u2718": "x",          # heavy ballot X
    "\u274c": "[X]",        # cross mark
    "\u274e": "[X]",        # negative squared cross mark
    "\u00d7": "x",          # multiplication sign
    "\u00f7": "/",          # division sign
    "\u2264": "<=",         # less-than or equal
    "\u2265": ">=",         # greater-than or equal
    "\u2260": "!=",         # not equal to
    "\u2248": "~",          # almost equal to
    "\u00b1": "+/-",        # plus-minus
    "\u221a": "sqrt",       # square root
    "\u00b2": "^2",         # superscript 2
    "\u00b3": "^3",         # superscript 3
    "\u00bd": "1/2",        # vulgar fraction 1/2
    "\u00bc": "1/4",        # vulgar fraction 1/4
    "\u00be": "3/4",        # vulgar fraction 3/4
    "\u00b0": " deg",       # degree sign
    "\u03c0": "pi",         # greek pi
    "\u221e": "inf",        # infinity
    "\u2220": "angle ",     # angle
    "\u25b3": "triangle ",  # white up-pointing triangle
    "\u2070": "^0", "\u2071": "^1", "\u2074": "^4", "\u2075": "^5",
    "\u2076": "^6", "\u2077": "^7", "\u2078": "^8", "\u2079": "^9",
    "\u2080": "0", "\u2081": "1", "\u2082": "2", "\u2083": "3", "\u2084": "4",
    "\u2085": "5", "\u2086": "6", "\u2087": "7", "\u2088": "8", "\u2089": "9",

    # Bullets, Dots & Geometric Shapes
    "\u2022": "-",          # bullet point
    "\u2023": ">",          # triangular bullet
    "\u2043": "-",          # hyphen bullet
    "\u25e6": "o",          # white bullet
    "\u25aa": "-",          # black small square
    "\u25ab": "-",          # white small square
    "\u25a0": "-",          # black square
    "\u25a1": "[]",         # white square
    "\u25cf": "*",          # black circle
    "\u25cb": "o",          # white circle
    "\u25c6": "*",          # black diamond
    "\u25c7": "*",          # white diamond
    "\u25c8": "*",          # white diamond containing black small diamond
    "\u25ca": "*",          # lozenge
    "\u2026": "...",        # ellipsis

    # Currency
    "\u20b1": "P",          # Philippine Peso
    "\u0024": "$",          # Dollar
    "\u00a2": "c",          # Cent
    "\u00a3": "GBP ",       # Pound
    "\u00a5": "JPY ",       # Yen
    "\u20ac": "EUR ",       # Euro

    # Gestures, Emojis & Icon Characters
    "\U0001f590": "",       # raised hand with fingers splayed
    "\u270b": "",           # raised hand
    "\U0001f91a": "",       # raised back of hand
    "\u270a": "",           # raised fist
    "\U0001f44a": "",       # oncoming fist
    "\U0001f91b": "",       # left-facing fist
    "\U0001f91c": "",       # right-facing fist
    "\u270c": "",           # victory hand / peace sign
    "\U0001f44d": "",       # thumbs up
    "\U0001f44e": "",       # thumbs down
    "\U0001f446": "",       # pointing up
    "\U0001f447": "",       # pointing down
    "\U0001f448": "",       # pointing left
    "\U0001f449": "",       # pointing right
    "\U0001f44b": "",       # waving hand
    "\U0001f4a1": "",       # lightbulb
    "\U0001f3af": "",       # dartboard / target
    "\U0001f5fa": "",       # map
    "\U0001f512": "",       # lock emoji
    "\U0001f513": "",       # unlock emoji
    "\U0001f4f7": "",       # camera emoji
    "\U0001f4f8": "",       # camera with flash
    "\U0001f534": "(Live)", # large red circle
    "\U0001f7e2": "(OK)",   # large green circle
    "\U0001f7e1": "(Wait)", # large yellow circle
    "\U0001f9d9": "",       # mage / wizard
    "\U0001f525": "",       # fire
    "\U0001f4da": "",       # books
    "\U0001f4d6": "",       # open book
    "\U0001f4dd": "",       # memo
    "\U0001f4c8": "",       # chart increasing
    "\U0001f4c9": "",       # chart decreasing
    "\U0001f9e9": "",       # puzzle piece
    "\U0001f91d": "",       # handshake
    "\U0001f464": "",       # bust in silhouette
    "\U0001f465": "",       # busts in silhouette
    "\U0001f308": "",       # rainbow
    "\U0001f514": "",       # bell
    "\U0001f515": "",       # bell with slash
    "\u2757": "!",          # heavy exclamation mark
    "\u2753": "?",          # heavy question mark
    "\u26a0": "[!]",        # warning sign
    "\u23f0": "",           # alarm clock
    "\u23f3": "",           # hourglass not done
    "\u231b": "",           # hourglass done
    "\u2699": "",           # gear
}


_SANITIZE_CACHE = OrderedDict()
_MAX_SANITIZE_CACHE = 2048
_WRAP_CACHE = OrderedDict()
_MAX_WRAP_CACHE = 1024

# Precompiled C-level str.translate table combining control-char cleanup + all 140+ glyph replacements
_COMBINED_TRANSLATE = {i: None for i in range(32)}
_COMBINED_TRANSLATE[9] = " "   # \t
_COMBINED_TRANSLATE[10] = " "  # \n
_COMBINED_TRANSLATE[13] = " "  # \r
_COMBINED_TRANSLATE[127] = None
for _k, _v in GLYPH_REPLACEMENTS.items():
    if len(_k) == 1:
        _COMBINED_TRANSLATE[ord(_k)] = _v
_MULTI_CHAR_REPLACEMENTS = tuple((_k, _v) for _k, _v in GLYPH_REPLACEMENTS.items() if len(_k) > 1)


def sanitize_text(text):
    """
    Strips unrenderable emojis, symbols, control chars, and non-ASCII characters that cause
    'missing character boxes' (tofu boxes) in Pygame fonts.
    Uses a precompiled C-level translation table for O(N) zero-loop speed on target hardware.
    """
    if text is None:
        return ""
    if not isinstance(text, str):
        text = str(text)
    if not text:
        return ""

    cached = _SANITIZE_CACHE.get(text)
    if cached is not None:
        _SANITIZE_CACHE.move_to_end(text)
        return cached

    raw_key = text

    # 1. Single-pass C translation for control characters and Unicode glyph replacements
    if _MULTI_CHAR_REPLACEMENTS:
        for seq, rep in _MULTI_CHAR_REPLACEMENTS:
            if seq in text:
                text = text.replace(seq, rep)
    text = text.translate(_COMBINED_TRANSLATE)

    # 2. Fast-path: if result is pure ASCII, all characters are guaranteed printable (32..126)
    if text.isascii():
        result = text
    else:
        # Preserve printable ASCII (32-126) and Latin-1 Supplement (160-255, e.g. ñ, é)
        result = "".join(
            ch for ch in text
            if (32 <= ord(ch) <= 126) or (160 <= ord(ch) <= 255)
        )

    _SANITIZE_CACHE[raw_key] = result
    while len(_SANITIZE_CACHE) > _MAX_SANITIZE_CACHE:
        _SANITIZE_CACHE.popitem(last=False)
    return result


def wrap_multiline_text(text, font, max_width):
    """
    Universal, robust text wrapping engine that handles explicit newlines,
    paragraphs, long words, and font size constraints without text overflow.
    Guarantees that every returned line fits within max_width.
    """
    if text is None:
        return []
    if not isinstance(text, str):
        text = str(text)
    if not text.strip():
        return []

    cache_key = (text, id(font), int(max_width))
    cached_entry = _WRAP_CACHE.get(cache_key)
    if cached_entry is not None and cached_entry[0] is font:
        _WRAP_CACHE.move_to_end(cache_key)
        return list(cached_entry[1])

    # Split into paragraphs by explicit linebreaks
    raw_paragraphs = text.replace('\r\n', '\n').replace('\r', '\n').split('\n')
    lines = []

    for para in raw_paragraphs:
        para_clean = para.strip()
        if not para_clean:
            continue

        words = para_clean.split(' ')
        current_line = []

        for word in words:
            if not word:
                continue

            # Check if a single unbroken word exceeds max_width
            word_w = font.size(word)[0] if font else len(word) * 10
            if word_w > max_width:
                if current_line:
                    lines.append(" ".join(current_line))
                    current_line = []
                # Sub-chunk the long word by characters
                chunk = ""
                for char in word:
                    test_chunk = chunk + char
                    test_w = font.size(test_chunk)[0] if font else len(test_chunk) * 10
                    if test_w <= max_width:
                        chunk = test_chunk
                    else:
                        if chunk:
                            lines.append(chunk)
                        chunk = char
                if chunk:
                    current_line = [chunk]
                continue

            # Standard word wrapping
            test_line = " ".join(current_line + [word])
            test_w = font.size(test_line)[0] if font else len(test_line) * 10
            if test_w <= max_width:
                current_line.append(word)
            else:
                if current_line:
                    lines.append(" ".join(current_line))
                current_line = [word]

        if current_line:
            lines.append(" ".join(current_line))

    _WRAP_CACHE[cache_key] = (font, tuple(lines))
    while len(_WRAP_CACHE) > _MAX_WRAP_CACHE:
        _WRAP_CACHE.popitem(last=False)
    return lines


# Universal alias
wrap_text = wrap_multiline_text


if not pygame.font.get_init():
    try:
        pygame.font.init()
    except Exception:
        pass

_ORIG_FONT = pygame.font.Font
_TEXT_SURF_CACHE = OrderedDict()
_TEXT_SIZE_CACHE = OrderedDict()
_MAX_TEXT_CACHE = 3000


def _metrics_empty(metrics_list):
    """Returns True if FreeType reports no visible bounding box for all sample chars."""
    if not metrics_list:
        return True
    for m in metrics_list:
        if m is not None and (m[0] != m[1] or m[2] != m[3]):
            return False
    return True


class SafeFont(_ORIG_FONT):
    """
    Drop-in subclass of pygame.font.Font that sanitizes unrenderable glyphs
    before rendering or size calculation, preventing missing character tofu boxes.
    Features high-performance text surface and metric caching to eliminate repeated TrueType
    vector glyph rasterization at 60 FPS on dual-core CPUs (target hardware).
    """
    def __init__(self, filename_or_fileobj=None, size=16, bold=False, italic=False):
        super().__init__(filename_or_fileobj, size)
        try:
            self._force_uppercase = _metrics_empty(self.metrics("az")) and not _metrics_empty(self.metrics("AZ"))
        except Exception:
            self._force_uppercase = False
        if bold:
            try:
                self.set_bold(True)
            except Exception:
                pass
        if italic:
            try:
                self.set_italic(True)
            except Exception:
                pass

    def _prepare_text(self, text):
        clean = sanitize_text(text)
        if clean and self._force_uppercase:
            clean = clean.upper()
        return clean

    def render(self, text, antialias, color, background=None):
        clean = self._prepare_text(text)
        if not clean:
            h = max(1, self.get_height()) if hasattr(self, 'get_height') else 16
            return pygame.Surface((0, h), pygame.SRCALPHA)

        c_key = tuple(color) if hasattr(color, '__iter__') else color
        bg_key = tuple(background) if hasattr(background, '__iter__') and background is not None else background
        has_display = pygame.display.get_surface() is not None
        cache_key = (id(self), clean, bool(antialias), c_key, bg_key, has_display)
        cached = _TEXT_SURF_CACHE.get(cache_key)
        if cached is not None:
            _TEXT_SURF_CACHE.move_to_end(cache_key)
            if background is None:
                # Preserve per-pixel SRCALPHA transparency; set_alpha(None) strips SDL_SRCALPHA in Pygame/SDL2
                if cached.get_alpha() != 255:
                    cached.set_alpha(255)
            elif cached.get_alpha() is not None:
                cached.set_alpha(None)
            return cached

        try:
            if background is not None:
                surf = super().render(clean, antialias, color, background)
                if has_display:
                    try:
                        surf = surf.convert()
                    except Exception:
                        pass
            else:
                surf = super().render(clean, antialias, color)
                if has_display:
                    try:
                        surf = surf.convert_alpha()
                    except Exception:
                        pass
        except pygame.error:
            h = max(1, self.get_height()) if hasattr(self, 'get_height') else 16
            surf = pygame.Surface((0, h), pygame.SRCALPHA)

        _TEXT_SURF_CACHE[cache_key] = surf
        while len(_TEXT_SURF_CACHE) > _MAX_TEXT_CACHE:
            _TEXT_SURF_CACHE.popitem(last=False)
        return surf

    def size(self, text):
        clean = self._prepare_text(text)
        if not clean:
            h = max(1, self.get_height()) if hasattr(self, 'get_height') else 16
            return (0, h)

        cache_key = (id(self), clean)
        cached = _TEXT_SIZE_CACHE.get(cache_key)
        if cached is not None:
            _TEXT_SIZE_CACHE.move_to_end(cache_key)
            return cached

        try:
            s = super().size(clean)
        except pygame.error:
            h = max(1, self.get_height()) if hasattr(self, 'get_height') else 16
            s = (0, h)

        _TEXT_SIZE_CACHE[cache_key] = s
        while len(_TEXT_SIZE_CACHE) > _MAX_TEXT_CACHE:
            _TEXT_SIZE_CACHE.popitem(last=False)
        return s


def _normalize_name(name):
    if isinstance(name, (list, tuple)):
        return tuple(str(x) for x in name)
    elif name is None:
        return ""
    return str(name)


def get_font_generation():
    """Monotonic counter incremented whenever user font settings clear the cache."""
    return _FONT_GEN


def _get_user_font_prefs():
    global _USER_FONT_FAMILY, _USER_FONT_PATH, _USER_FONT_OFFSET
    if _USER_FONT_FAMILY is None or _USER_FONT_OFFSET is None:
        try:
            from .settings_manager import get_font_family, get_custom_font_path, get_font_size_offset
            _USER_FONT_FAMILY = get_font_family()
            _USER_FONT_PATH = get_custom_font_path(_USER_FONT_FAMILY)
            _USER_FONT_OFFSET = get_font_size_offset()
        except Exception:
            _USER_FONT_FAMILY = "Comic Sans MS"
            _USER_FONT_PATH = None
            _USER_FONT_OFFSET = 0
    return _USER_FONT_FAMILY, _USER_FONT_PATH, _USER_FONT_OFFSET


def _resolve_sysfont_names(name):
    pref_family, _, _ = _get_user_font_prefs()
    if isinstance(name, (list, tuple)):
        base = [str(x) for x in name if x]
    elif name:
        base = [str(name)]
    else:
        base = []
    if pref_family:
        out = [pref_family] + [n for n in base if n.lower() != pref_family.lower()]
        for fb in ("Segoe UI", "Arial"):
            if all(x.lower() != fb.lower() for x in out):
                out.append(fb)
        return out
    return base or ["Comic Sans MS", "Segoe UI", "Arial"]


def _resolve_eff_size_and_bold(size, bold):
    raw_sz = int(size)
    _, _, offset = _get_user_font_prefs()
    if raw_sz <= 10:
        eff_size = max(8, raw_sz)
    else:
        eff_size = max(10, raw_sz + offset)
    eff_bold = bool(bold) or (eff_size >= 11)
    return eff_size, eff_bold


def get_ui_scale(width=None, height=None):
    """Scale factor (>= 1.0) so scaled fonts and panels stay proportional above 720p."""
    if width is None or height is None:
        surf = pygame.display.get_surface() if pygame.display.get_init() else None
        w, h = surf.get_size() if surf is not None else (1280, 720)
    else:
        w, h = width, height
    return max(1.0, min(1.5, min(w / 1280.0, h / 720.0)))


def grade2_font_size(size, width=None, height=None):
    """Maps raw sizes to a Grade 2 readable baseline and scales with viewport size."""
    s = max(8, int(round(size)))
    if s <= 10:
        base = s
    elif s <= 12:
        base = 15
    elif s <= 15:
        base = s + 3
    elif s <= 24:
        base = s + 4
    elif s <= 35:
        base = s + 3
    else:
        base = s
    return max(8, int(round(base * get_ui_scale(width, height))))


def get_scaled_font(name="Comic Sans MS", size=16, bold=False, italic=False, width=None, height=None):
    """Returns a Grade 2 scaled SafeFont for containers that also scale with viewport."""
    return get_font(name, grade2_font_size(size, width=width, height=height), bold=bold, italic=italic)


def fit_font(name, text, max_width, start_size, min_size=14, bold=False, italic=False, scaled=True, width=None, height=None):
    """Returns the largest cached font <= start_size that fits text within max_width."""
    clean = sanitize_text(text)
    _, _, offset = _get_user_font_prefs()
    eff_min = max(8, int(min_size) - max(0, offset))
    getter = (lambda sz: get_scaled_font(name, sz, bold=bold, italic=italic, width=width, height=height)) if scaled else (lambda sz: get_font(name, sz, bold=bold, italic=italic))
    for sz in range(int(start_size), eff_min - 1, -1):
        font = getter(sz)
        if font is not None and font.size(clean)[0] <= max_width:
            return font
    return getter(eff_min)


def _get_custom_font_meta(font_path):
    """Loads custom font bytes once and computes safe width/bold scaling against baseline UI metrics."""
    meta = _FONT_META_CACHE.get(font_path)
    if meta is not None:
        return meta
    with open(font_path, "rb") as fh:
        raw = fh.read()
    size_scale = 1.0
    allow_bold = True
    try:
        probe = _ORIG_FONT(io.BytesIO(raw), 20)
        upper_only = _metrics_empty(probe.metrics("az")) and not _metrics_empty(probe.metrics("AZ"))
        sample = "GAME & SOUND SETTINGS" if upper_only else "Game & Sound Settings"
        custom_w = probe.size(sample)[0]
        base_font = _ORIG_SYSFONT("Comic Sans MS", 20, bold=True) if _ORIG_SYSFONT else None
        base_w = base_font.size("Game & Sound Settings")[0] if base_font else 229
        if custom_w > 0 and base_w > 0:
            ratio = custom_w / float(base_w)
            if ratio > 1.18:
                size_scale = max(0.55, (1.12 * base_w) / float(custom_w))
            if ratio > 1.25:
                # Wide display fonts already have heavy stroke weights; synthetic bold smears small text
                allow_bold = False
    except Exception:
        pass
    meta = (raw, size_scale, allow_bold)
    _FONT_META_CACHE[font_path] = meta
    return meta


def _load_custom_safefont(font_path, eff_size, eff_bold, italic):
    raw, size_scale, allow_bold = _get_custom_font_meta(font_path)
    scaled_size = max(10 if eff_size > 10 else 8, int(round(eff_size * size_scale)))
    use_bold = bool(eff_bold) if allow_bold else False
    return SafeFont(io.BytesIO(raw), scaled_size, bold=use_bold, italic=italic)


def get_font(name="Comic Sans MS", size=16, bold=False, italic=False):
    """
    Retrieves a cached Pygame SafeFont instance.
    If not cached, constructs it safely and caches it.
    """
    if isinstance(name, (int, float)) and not isinstance(name, bool):
        size = int(name)
        name = "Comic Sans MS"

    if not pygame.font.get_init():
        try:
            pygame.font.init()
        except Exception:
            pass

    is_file_font = isinstance(name, str) and (name.endswith('.ttf') or name.endswith('.otf'))
    _, custom_path, _ = _get_user_font_prefs()
    active_custom_path = custom_path if (not is_file_font and custom_path and os.path.isfile(custom_path)) else None
    eff_names = name if is_file_font else (active_custom_path or _resolve_sysfont_names(name))
    eff_size, eff_bold = _resolve_eff_size_and_bold(size, bold)
    key = (_normalize_name(eff_names), eff_size, eff_bold, bool(italic))
    font = _FONT_CACHE.get(key)
    if font is not None:
        return font

    # Construct font
    try:
        if is_file_font:
            font = SafeFont(name, eff_size, bold=eff_bold, italic=italic)
        elif active_custom_path:
            font = _load_custom_safefont(active_custom_path, eff_size, eff_bold, italic)
        elif name is not None:
            font = _cached_sysfont(eff_names, eff_size, bold=eff_bold, italic=italic, _pre_resolved=True)
        else:
            font = SafeFont(None, eff_size, bold=eff_bold, italic=italic)
    except Exception:
        try:
            font = _cached_sysfont(_resolve_sysfont_names(name), eff_size, bold=eff_bold, italic=italic, _pre_resolved=True)
        except Exception:
            try:
                font = SafeFont(None, eff_size, bold=eff_bold, italic=italic)
            except Exception:
                font = None

    if font is not None:
        _FONT_CACHE[key] = font
    return font


def _cached_sysfont(name, size, bold=False, italic=False, *args, **kwargs):
    """Cached drop-in replacement for pygame.font.SysFont using SafeFont."""
    pre_resolved = bool(kwargs.pop("_pre_resolved", False))
    _, custom_path, _ = _get_user_font_prefs()
    active_custom_path = custom_path if (not pre_resolved and custom_path and os.path.isfile(custom_path)) else None
    eff_names = list(name) if pre_resolved else (active_custom_path or _resolve_sysfont_names(name))
    if pre_resolved:
        eff_size = int(size)
        eff_bold = bool(bold) or (eff_size >= 11)
    else:
        eff_size, eff_bold = _resolve_eff_size_and_bold(size, bold)
    key = (_normalize_name(eff_names), eff_size, eff_bold, bool(italic))
    font = _FONT_CACHE.get(key)
    if font is None:
        try:
            if active_custom_path:
                font = _load_custom_safefont(active_custom_path, eff_size, eff_bold, italic)
            elif _ORIG_SYSFONT is not None:
                font = _ORIG_SYSFONT(eff_names, eff_size, bold=eff_bold, italic=italic, constructor=SafeFont)
            else:
                font = SafeFont(None, eff_size, bold=eff_bold, italic=italic)
        except Exception:
            font = SafeFont(None, eff_size, bold=eff_bold, italic=italic)
        _FONT_CACHE[key] = font
    return font


def install_font_cache():
    """
    Transparently installs the caching wrapper and SafeFont onto pygame.font,
    and installs the bit-depth safe wrapper for pygame.draw.rect.
    Safe to call multiple times.
    """
    global _ORIG_SYSFONT, _ORIG_DRAW_RECT, _ORIG_DRAW_CIRCLE, _ORIG_DRAW_LINE, _ORIG_DRAW_LINES, _ORIG_DRAW_POLYGON, _ORIG_DRAW_ELLIPSE, _PATCHED
    if _PATCHED:
        return

    if not pygame.font.get_init():
        try:
            pygame.font.init()
        except Exception:
            pass

    _ORIG_SYSFONT = pygame.font.SysFont
    pygame.font.SysFont = _cached_sysfont
    pygame.font.Font = SafeFont

    if hasattr(pygame, 'draw'):
        if hasattr(pygame.draw, 'rect') and _ORIG_DRAW_RECT is None:
            _ORIG_DRAW_RECT = pygame.draw.rect
            pygame.draw.rect = _safe_draw_rect
        if hasattr(pygame.draw, 'circle') and _ORIG_DRAW_CIRCLE is None:
            _ORIG_DRAW_CIRCLE = pygame.draw.circle
            pygame.draw.circle = _safe_draw_circle
        if hasattr(pygame.draw, 'line') and _ORIG_DRAW_LINE is None:
            _ORIG_DRAW_LINE = pygame.draw.line
            pygame.draw.line = _safe_draw_line
        if hasattr(pygame.draw, 'lines') and _ORIG_DRAW_LINES is None:
            _ORIG_DRAW_LINES = pygame.draw.lines
            pygame.draw.lines = _safe_draw_lines
        if hasattr(pygame.draw, 'polygon') and _ORIG_DRAW_POLYGON is None:
            _ORIG_DRAW_POLYGON = pygame.draw.polygon
            pygame.draw.polygon = _safe_draw_polygon
        if hasattr(pygame.draw, 'ellipse') and _ORIG_DRAW_ELLIPSE is None:
            _ORIG_DRAW_ELLIPSE = pygame.draw.ellipse
            pygame.draw.ellipse = _safe_draw_ellipse

    _PATCHED = True
    print("[OPTIMIZATION] Global Pygame Font Caching & SafeFont System installed successfully.")


def clear_font_cache():
    """Clears all cached font instances and memoized text caches."""
    global _FONT_GEN, _USER_FONT_FAMILY, _USER_FONT_PATH, _USER_FONT_OFFSET
    _FONT_GEN += 1
    _USER_FONT_FAMILY = None
    _USER_FONT_PATH = None
    _USER_FONT_OFFSET = None
    _FONT_CACHE.clear()
    _FONT_META_CACHE.clear()
    _TEXT_SURF_CACHE.clear()
    _TEXT_SIZE_CACHE.clear()
    _SANITIZE_CACHE.clear()
    _WRAP_CACHE.clear()


def trim_transient_font_caches(keep_surfaces=512):
    """Trims older rendered text surfaces during stage transitions to bound RAM on 4GB APUs."""
    keep = max(64, int(keep_surfaces))
    while len(_TEXT_SURF_CACHE) > keep:
        _TEXT_SURF_CACHE.popitem(last=False)


# Automatically initialize on module import
install_font_cache()
