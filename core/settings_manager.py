# core/settings_manager.py
"""
Game & System Settings Manager for Cognitive Quest 2D.
Manages persistent options such as:
- Objective Finder Guide (Visual trail & compass indicators - default: False / Disabled)
- Music & SFX audio settings synchronization
"""

import os
import sys
import json
import threading
from .paths import get_base_dir, get_asset_path

FONT_CHOICES = ["Comic Sans MS", "Segoe UI", "Arial", "Verdana", "Tahoma", "Georgia"]
FONT_SIZE_OFFSET_MIN = -2
FONT_SIZE_OFFSET_MAX = 3
FONT_SIZE_LABELS = {
    -2: "Small (-2)",
    -1: "Compact (-1)",
    0: "Normal (0)",
    1: "Large (+1)",
    2: "Larger (+2)",
    3: "Max (+3)",
}

_SETTINGS_LOCK = threading.RLock()
_CACHED_SETTINGS = None


_INTERNAL_FONT_FILES = {"pixelfont.otf"}


def _get_custom_font_dirs():
    dirs = []
    primary = get_asset_path("fonts")
    if primary:
        dirs.append(primary)
    if getattr(sys, "frozen", False):
        exe_fonts = os.path.join(os.path.dirname(os.path.abspath(sys.executable)), "assets", "fonts")
        if exe_fonts not in dirs:
            dirs.append(exe_fonts)
    return dirs


def _format_custom_font_name(filename):
    stem = os.path.splitext(filename)[0]
    cleaned = " ".join(stem.replace("_", " ").replace("-", " ").split())
    return cleaned or stem


def get_custom_font_map():
    """Dynamically discovers .ttf/.otf font files in assets/fonts/ -> {display_name: abs_path}."""
    found = {}
    builtin_lower = {f.lower() for f in FONT_CHOICES}
    for font_dir in _get_custom_font_dirs():
        if not font_dir or not os.path.isdir(font_dir):
            continue
        try:
            entries = sorted(os.listdir(font_dir), key=str.lower)
        except OSError:
            continue
        for fname in entries:
            lower = fname.lower()
            if lower in _INTERNAL_FONT_FILES or not (lower.endswith(".ttf") or lower.endswith(".otf")):
                continue
            full_path = os.path.join(font_dir, fname)
            if not os.path.isfile(full_path):
                continue
            label = _format_custom_font_name(fname)
            if label.lower() in builtin_lower:
                label = f"{label} (Custom)"
            found.setdefault(label, full_path)
    return found


def get_font_choices():
    """Returns built-in system fonts plus any custom .ttf/.otf fonts in assets/fonts/."""
    custom = sorted(get_custom_font_map().keys(), key=str.lower)
    return list(FONT_CHOICES) + custom


def get_custom_font_path(family=None):
    """Returns the resolved file path if the given/active font is a custom font file."""
    target = get_font_family() if family is None else family
    return get_custom_font_map().get(target)


def _sanitize_font_family(val):
    choices = get_font_choices()
    return val if val in choices else "Comic Sans MS"


def _sanitize_font_offset(val):
    try:
        num = int(round(float(val)))
    except Exception:
        num = 0
    return max(FONT_SIZE_OFFSET_MIN, min(FONT_SIZE_OFFSET_MAX, num))


def _get_settings_path():
    base_dir = get_base_dir()
    return os.path.join(base_dir, "db", "saves", "audio_settings.json")


def load_settings(force_reload=False):
    """Load settings from disk with robust caching and defaults."""
    global _CACHED_SETTINGS
    with _SETTINGS_LOCK:
        if _CACHED_SETTINGS is not None and not force_reload:
            return dict(_CACHED_SETTINGS)

        defaults = {
            "music_volume": 0.5,
            "sfx_volume": 0.7,
            "music_muted": False,
            "sfx_muted": False,
            "objective_finder": False,  # Optional in settings, removed by default
            "font_family": "Comic Sans MS",
            "font_size_offset": 0,
        }

        path = _get_settings_path()
        if os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    disk_data = json.load(f)
                    if isinstance(disk_data, dict):
                        defaults.update(disk_data)
            except Exception as e:
                print(f"[WARN] SettingsManager: Error reading settings from {path}: {e}")

        # Ensure strict field normalization
        defaults["objective_finder"] = bool(defaults.get("objective_finder", False))
        defaults["font_family"] = _sanitize_font_family(defaults.get("font_family", "Comic Sans MS"))
        defaults["font_size_offset"] = _sanitize_font_offset(defaults.get("font_size_offset", 0))
        _CACHED_SETTINGS = defaults
        return dict(_CACHED_SETTINGS)


def save_settings(data=None):
    """Persist settings to disk atomically."""
    global _CACHED_SETTINGS
    with _SETTINGS_LOCK:
        current = load_settings()
        if data and isinstance(data, dict):
            current.update(data)

        current["objective_finder"] = bool(current.get("objective_finder", False))
        current["font_family"] = _sanitize_font_family(current.get("font_family", "Comic Sans MS"))
        current["font_size_offset"] = _sanitize_font_offset(current.get("font_size_offset", 0))
        _CACHED_SETTINGS = current

        path = _get_settings_path()
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            temp_path = f"{path}.tmp_{os.getpid()}"
            with open(temp_path, "w", encoding="utf-8") as f:
                json.dump(current, f, indent=4)
            os.replace(temp_path, path)
        except Exception as e:
            print(f"[WARN] SettingsManager: Error saving settings to {path}: {e}")
            try:
                with open(path, "w", encoding="utf-8") as f:
                    json.dump(current, f, indent=4)
            except Exception:
                pass


def is_objective_finder_enabled():
    """Returns True if the Objective Finder guide (trail and compass) is enabled. Default: False."""
    settings = load_settings()
    return bool(settings.get("objective_finder", False))


def set_objective_finder_enabled(enabled):
    """Sets whether the Objective Finder guide is enabled and saves to disk."""
    val = bool(enabled)
    with _SETTINGS_LOCK:
        settings = load_settings()
        settings["objective_finder"] = val
        save_settings(settings)
    return val


def toggle_objective_finder():
    """Toggles the Objective Finder guide on/off and returns the new state."""
    curr = is_objective_finder_enabled()
    return set_objective_finder_enabled(not curr)


def _refresh_font_cache():
    try:
        from .font_manager import clear_font_cache
        clear_font_cache()
    except Exception:
        pass


def get_font_family():
    """Returns the selected UI font family name."""
    return _sanitize_font_family(load_settings().get("font_family", "Comic Sans MS"))


def set_font_family(family):
    """Persists the selected UI font family and clears cached font surfaces."""
    val = _sanitize_font_family(family)
    with _SETTINGS_LOCK:
        settings = load_settings()
        settings["font_family"] = val
        save_settings(settings)
    _refresh_font_cache()
    return val


def cycle_font_family(step=1):
    """Cycles forward or backward through available built-in and custom font choices."""
    choices = get_font_choices()
    curr = get_font_family()
    idx = choices.index(curr) if curr in choices else 0
    nxt = choices[(idx + int(step)) % len(choices)]
    return set_font_family(nxt)


def get_font_size_offset():
    """Returns the user font size offset (-2 to +3)."""
    return _sanitize_font_offset(load_settings().get("font_size_offset", 0))


def set_font_size_offset(offset):
    """Persists the clamped font size offset and clears cached font surfaces."""
    val = _sanitize_font_offset(offset)
    with _SETTINGS_LOCK:
        settings = load_settings()
        settings["font_size_offset"] = val
        save_settings(settings)
    _refresh_font_cache()
    return val


def adjust_font_size_offset(delta):
    """Increments or decrements the font size offset within bounds."""
    return set_font_size_offset(get_font_size_offset() + int(delta))


def get_font_size_label(offset=None):
    """Returns a friendly label for the current font size offset."""
    val = get_font_size_offset() if offset is None else _sanitize_font_offset(offset)
    return FONT_SIZE_LABELS.get(val, f"{val:+d}")

