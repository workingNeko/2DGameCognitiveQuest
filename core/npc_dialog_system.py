# core/npc_dialog_system.py
"""
High-Engagement RPG Dialogue and Instruction Modal System for Cognitive Quest 2D.
Provides:
1. InstructionModal: High-fidelity popup modal displayed on map entry explaining
   objectives, customized with [Player Name] and dismissible with Fist Hold / Click / Spacebar.
2. NPCGreetingDialog: Smooth Proximity Trigger dialogue box presenting the NPC's persona
   and greeting line, prompting player to hold a closed fist for 0.9s or click to trigger
   the dynamic quiz question.
"""

import pygame
import math
import time
from .font_manager import get_font, get_scaled_font, fit_font, sanitize_text, get_ui_scale
from .vector_icons import draw_vector_star, draw_vector_lightbulb

THEME_PALETTES = {
    "forest": {
        "border": (34, 197, 94),        # Emerald Green
        "glow": (74, 222, 128),
        "header_bg": (20, 83, 45),
        "title_color": (250, 204, 21),   # Gold
        "accent": (250, 204, 21),
        "button_bg": (22, 101, 52),
        "button_hover": (34, 197, 94)
    },
    "fiesta": {
        "border": (245, 158, 11),       # Amber Gold
        "glow": (251, 191, 36),
        "header_bg": (120, 53, 15),
        "title_color": (254, 240, 138),  # Warm Cream
        "accent": (239, 68, 68),        # Fiesta Crimson
        "button_bg": (180, 83, 9),
        "button_hover": (245, 158, 11)
    },
    "desert": {
        "border": (217, 119, 6),        # Bronze Gold
        "glow": (251, 191, 36),
        "header_bg": (113, 63, 18),
        "title_color": (253, 224, 71),   # Sun Yellow
        "accent": (234, 88, 12),        # Terracotta
        "button_bg": (161, 98, 7),
        "button_hover": (217, 119, 6)
    },
    "water": {
        "border": (14, 165, 233),       # Sky Blue
        "glow": (56, 189, 248),
        "header_bg": (12, 74, 110),
        "title_color": (186, 230, 253),  # Cyan Foam
        "accent": (59, 130, 246),
        "button_bg": (3, 105, 161),
        "button_hover": (14, 165, 233)
    }
}


from core.font_manager import wrap_multiline_text as wrap_text, sanitize_text


class InstructionModal:
    """
    RPG Map Instructions & Learning Objectives Modal shown at the start of each map.
    Explains the Grade 2 Math learning objectives and sequential quest steps.
    """
    def __init__(self, *args, **kwargs):
        if len(args) >= 3:
            self.screen = args[0]
            self.width = args[1]
            self.height = args[2]
            self.audio_manager = args[3] if len(args) > 3 else kwargs.get("audio_manager")
        elif len(args) == 2:
            self.screen = pygame.display.get_surface()
            self.width = args[0]
            self.height = args[1]
            self.audio_manager = kwargs.get("audio_manager")
        else:
            self.screen = kwargs.get("screen") or pygame.display.get_surface()
            self.width = kwargs.get("width", 1280)
            self.height = kwargs.get("height", 720)
            self.audio_manager = kwargs.get("audio_manager")

        if self.audio_manager is None:
            try:
                from .audio_manager import audio_manager as _default_am
                self.audio_manager = _default_am
            except Exception:
                pass

        self.active = False
        self.data = None
        self.theme_key = "forest"

        s = get_ui_scale(self.width, self.height)
        self._ui_scale = s

        # Dimensions - Scaled proportionally for classroom & Grade 2 legibility
        self.box_w = min(self.width - 40, int(1020 * s))
        self.box_h = min(self.height - 30, int(650 * s))
        self.box_x = (self.width - self.box_w) // 2
        self.box_y = (self.height - self.box_h) // 2

        self.btn_w = min(self.box_w - 60, int(480 * s))
        self.btn_h = int(56 * s)
        self.btn_x = self.box_x + (self.box_w - self.btn_w) // 2
        self.btn_y = self.box_y + self.box_h - self.btn_h - int(14 * s)

        self.dim_overlay = pygame.Surface((self.width, self.height), pygame.SRCALPHA)
        self.dim_overlay.fill((6, 10, 18, 200))
        self._shadow_surf = pygame.Surface((self.box_w, self.box_h), pygame.SRCALPHA)
        self._shadow_surf.fill((0, 0, 0, 160))
        self._fill_bar_surf = pygame.Surface((self.btn_w, self.btn_h), pygame.SRCALPHA)
        self._fill_bar_surf.fill((255, 255, 255, 70))
        if pygame.display.get_surface() is not None:
            try:
                self.dim_overlay = self.dim_overlay.convert_alpha()
                self._shadow_surf = self._shadow_surf.convert_alpha()
                self._fill_bar_surf = self._fill_bar_surf.convert_alpha()
            except Exception:
                pass

        self.pulse = 0.0
        self.shown_count = 0
        self.scroll_y = 0
        self.max_scroll = 0
        self.fist_hold_pct = 0.0
        self._dragging_scrollbar = False
        self._drag_start_y = 0
        self._drag_start_scroll = 0
        self._gesture_dragging = False
        self._gesture_scrolled = False
        self._gesture_mode = "content"
        self._gesture_drag_start_y = 0
        self._gesture_drag_start_scroll = 0
        self._drag_suppress_until = 0.0
        self._last_scroll_click_t = 0.0
        self._last_fist_scroll_t = 0.0
        self._card_rect = pygame.Rect(self.box_x, self.box_y, self.box_w, self.box_h)
        self._viewport_rect = None
        self._scroll_track_rect = None
        self._scroll_thumb_rect = None
        self._scroll_up_rect = None
        self._scroll_down_rect = None

    @property
    def title(self):
        return self.data.get("title", "") if self.data else ""

    @property
    def subtitle(self):
        return self.data.get("subtitle", "") if self.data else ""

    @property
    def objectives_title(self):
        return self.data.get("objectives_title", "LEARNING OBJECTIVES:") if self.data else "LEARNING OBJECTIVES:"

    @property
    def objectives_subtitle(self):
        return self.data.get("objectives_subtitle", "After this activity, you should be able to:") if self.data else "After this activity, you should be able to:"

    @property
    def objectives(self):
        return self.data.get("objectives", []) if self.data else []

    @property
    def steps(self):
        return self.data.get("steps", []) if self.data else []

    def show(self, instructions_data=None, *args, **kwargs):
        if isinstance(instructions_data, dict):
            self.data = instructions_data
        elif instructions_data is None:
            self.data = kwargs.get("instructions_data") or {}
        else:
            self.data = {"title": str(instructions_data), "instructions": []}
        self.theme_key = self.data.get("theme", kwargs.get("theme", "forest"))
        self.active = True
        self.scroll_y = 0
        self.max_scroll = 0
        self._dragging_scrollbar = False
        self._gesture_dragging = False
        self._gesture_scrolled = False
        self._drag_suppress_until = 0.0
        self._last_scroll_click_t = 0.0
        self._last_fist_scroll_t = 0.0
        self.shown_count += 1
        try:
            self._compute_scroll_layout()
        except Exception:
            pass
        if self.audio_manager:
            try:
                self.audio_manager.play_sfx("portal_transition")
            except Exception:
                pass

    def hide(self):
        if self.active:
            self.active = False
            self._dragging_scrollbar = False
            self._gesture_dragging = False
            self._gesture_scrolled = False
            if self.audio_manager:
                try:
                    self.audio_manager.play_sfx("click")
                except Exception:
                    pass

    @property
    def is_visible(self):
        return self.active

    @is_visible.setter
    def is_visible(self, val):
        self.active = bool(val)

    def is_active(self):
        return self.active

    def update(self, dt=0.016, cursor_pos=None, fist_pct=0.0, **kwargs):
        if not self.active:
            self._gesture_dragging = False
            self._gesture_scrolled = False
            return False
        self.pulse += dt * 3.0
        raw_pct = kwargs.get("fist_hold_pct", fist_pct)
        self.fist_hold_pct = raw_pct
        is_fist = kwargs.get("is_fist")
        if is_fist is None:
            is_fist = bool(raw_pct and raw_pct > 0.0)

        import time
        now = time.monotonic()
        if self.max_scroll <= 0:
            self._compute_scroll_layout()

        valid_pos = (
            cursor_pos is not None
            and isinstance(cursor_pos, (tuple, list))
            and len(cursor_pos) >= 2
            and isinstance(cursor_pos[0], (int, float))
        )

        # Camera gesture Grab-and-Drag / Scrollbar-Drag inside Guide card
        if is_fist and valid_pos and self.max_scroll > 0:
            if not self._gesture_dragging:
                in_scroll_ctrl = bool(
                    (self._scroll_track_rect and self._scroll_track_rect.inflate(20, 12).collidepoint(cursor_pos))
                    or (self._scroll_thumb_rect and self._scroll_thumb_rect.inflate(16, 12).collidepoint(cursor_pos))
                )
                in_scroll_btn = bool(
                    (self._scroll_up_rect and self._scroll_up_rect.collidepoint(cursor_pos))
                    or (self._scroll_down_rect and self._scroll_down_rect.collidepoint(cursor_pos))
                )
                in_drag_area = bool(
                    in_scroll_ctrl
                    or (self._viewport_rect and self._viewport_rect.collidepoint(cursor_pos))
                    or (self._card_rect and self._card_rect.collidepoint(cursor_pos) and not self.get_button_rect().collidepoint(cursor_pos))
                )
                if in_drag_area and not in_scroll_btn:
                    self._gesture_dragging = True
                    self._gesture_scrolled = False
                    self._gesture_mode = "thumb" if in_scroll_ctrl else "content"
                    self._gesture_drag_start_y = cursor_pos[1]
                    self._gesture_drag_start_scroll = self.scroll_y
            else:
                dy_total = cursor_pos[1] - self._gesture_drag_start_y
                threshold = 6.0 if self._gesture_mode == "thumb" else 14.0
                if abs(dy_total) > threshold or self._gesture_scrolled:
                    self._gesture_scrolled = True
                    self._drag_suppress_until = now + 0.30
                    self.fist_hold_pct = 0.0
                    if self._gesture_mode == "thumb" and self._scroll_track_rect and self._scroll_thumb_rect:
                        travel = max(1, self._scroll_track_rect.height - self._scroll_thumb_rect.height)
                        new_y = self._gesture_drag_start_scroll + int((dy_total / travel) * self.max_scroll)
                    else:
                        new_y = int(self._gesture_drag_start_scroll - dy_total * 1.45)
                    self.scroll_y = max(0, min(self.max_scroll, new_y))
                    return True
        else:
            if self._gesture_scrolled:
                self._drag_suppress_until = now + 0.25
            self._gesture_dragging = False
            self._gesture_scrolled = False
        return False

    def get_button_rect(self):
        return pygame.Rect(self.btn_x, self.btn_y, self.btn_w, self.btn_h)

    def _scroll_by(self, delta):
        self._compute_scroll_layout()
        self.scroll_y = max(0, min(self.max_scroll, self.scroll_y + int(delta)))

    def _compute_scroll_layout(self):
        if not self.data:
            self.max_scroll = 0
            return None
        s_ui = getattr(self, "_ui_scale", get_ui_scale(self.width, self.height))
        title_text = sanitize_text(self.data.get("title", "QUEST OBJECTIVES"))
        sub_text = sanitize_text(self.data.get("subtitle", ""))
        title_font = fit_font("Comic Sans MS", title_text, self.box_w - 56, 25, min_size=15, bold=True, width=self.width, height=self.height)
        sub_font = fit_font("Comic Sans MS", sub_text or " ", self.box_w - 56, 17, min_size=12, italic=True, width=self.width, height=self.height)
        hdr_h = max(int(76 * s_ui), title_font.get_linesize() + sub_font.get_linesize() + 18)
        hdr_rect = pygame.Rect(self.box_x + 14, self.box_y + 14, self.box_w - 28, hdr_h)

        content_top = hdr_rect.bottom + 14
        content_bottom = self.btn_y - 10
        viewport_h = max(60, content_bottom - content_top)
        viewport_w = self.box_w - 44
        viewport_rect = pygame.Rect(self.box_x + 22, content_top, viewport_w, viewport_h)
        self._card_rect = pygame.Rect(self.box_x, self.box_y, self.box_w, self.box_h)
        self._viewport_rect = viewport_rect

        sec_title_font = get_scaled_font("Comic Sans MS", 20, bold=True, width=self.width, height=self.height)
        sec_sub_font = get_scaled_font("Comic Sans MS", 16, italic=True, width=self.width, height=self.height)
        bullet_font = get_scaled_font("Comic Sans MS", 17, bold=True, width=self.width, height=self.height)
        step_title_font = get_scaled_font("Comic Sans MS", 18, bold=True, width=self.width, height=self.height)
        tip_font = get_scaled_font("Comic Sans MS", 15, italic=True, width=self.width, height=self.height)

        sec_hdr_lh = sec_title_font.get_linesize() + 10
        bullet_lh = bullet_font.get_linesize() + 3
        step_lh = step_title_font.get_linesize() + 3
        tip_lh = tip_font.get_linesize() + 3
        tip_text = "Tip: Walk near any NPC station and hold a CLOSED FIST for 0.9s (or Click) to open your math trial!"

        def _measure(card_w):
            inner_w = max(120, card_w - 32)
            cy = 0
            objectives_list = self.data.get("objectives", [])
            if objectives_list:
                cy += sec_hdr_lh
                for obj in objectives_list:
                    cy += len(wrap_text(f"- {obj}", bullet_font, inner_w)) * bullet_lh + 4
                cy += 20
            steps_list = self.data.get("steps", [])
            if steps_list:
                cy += sec_hdr_lh
                for step in steps_list:
                    st_title = step.get("title", "")
                    if st_title:
                        cy += len(wrap_text(st_title, step_title_font, inner_w)) * step_lh + 2
                    for bullet in step.get("bullets", []):
                        cy += len(wrap_text(f"  - {bullet}", bullet_font, inner_w)) * bullet_lh + 2
                    cy += 6
                cy += 20
            tip_lines = wrap_text(tip_text, tip_font, inner_w)
            cy += len(tip_lines) * tip_lh + 20
            return cy, tip_lines

        calc_y, tip_lines = _measure(viewport_w)
        btn_sz = max(32, int(38 * s_ui))
        track_w = max(14, int(16 * s_ui))
        thumb_w = max(18, int(22 * s_ui))
        content_card_w = viewport_w
        if calc_y > viewport_h:
            content_card_w = viewport_w - (btn_sz + 14)
            calc_y, tip_lines = _measure(content_card_w)

        self.max_scroll = max(0, calc_y - viewport_h)
        self.scroll_y = max(0, min(self.max_scroll, self.scroll_y))

        if self.max_scroll > 0:
            ctrl_x = viewport_rect.right - btn_sz
            self._scroll_up_rect = pygame.Rect(ctrl_x, content_top, btn_sz, btn_sz)
            self._scroll_down_rect = pygame.Rect(ctrl_x, content_bottom - btn_sz, btn_sz, btn_sz)
            track_y = self._scroll_up_rect.bottom + 8
            track_h = max(24, self._scroll_down_rect.top - 8 - track_y)
            self._scroll_track_rect = pygame.Rect(ctrl_x + (btn_sz - track_w) // 2, track_y, track_w, track_h)
            thumb_h = max(28, int(track_h * (viewport_h / max(1, calc_y))))
            thumb_y = track_y + int((self.scroll_y / max(1, self.max_scroll)) * max(0, track_h - thumb_h))
            self._scroll_thumb_rect = pygame.Rect(ctrl_x + (btn_sz - thumb_w) // 2, thumb_y, thumb_w, thumb_h)
        else:
            self._scroll_up_rect = None
            self._scroll_down_rect = None
            self._scroll_track_rect = None
            self._scroll_thumb_rect = None

        return {
            "title_font": title_font,
            "sub_font": sub_font,
            "hdr_rect": hdr_rect,
            "content_top": content_top,
            "content_bottom": content_bottom,
            "viewport_h": viewport_h,
            "viewport_w": viewport_w,
            "viewport_rect": viewport_rect,
            "content_card_w": content_card_w,
            "inner_w": max(120, content_card_w - 32),
            "sec_title_font": sec_title_font,
            "sec_sub_font": sec_sub_font,
            "bullet_font": bullet_font,
            "step_title_font": step_title_font,
            "tip_font": tip_font,
            "sec_hdr_lh": sec_hdr_lh,
            "bullet_lh": bullet_lh,
            "step_lh": step_lh,
            "tip_lh": tip_lh,
            "tip_lines": tip_lines,
        }

    def handle_click(self, cursor_pos):
        if not self.active:
            return False
        import time
        now = time.monotonic()
        if self._gesture_scrolled:
            return True
        if now < self._drag_suppress_until and not (cursor_pos is not None and len(cursor_pos) >= 2 and self.get_button_rect().collidepoint(cursor_pos)):
            return True
        if cursor_pos is not None and isinstance(cursor_pos, (tuple, list)) and len(cursor_pos) >= 2:
            if self._scroll_up_rect and self._scroll_up_rect.collidepoint(cursor_pos):
                self._scroll_by(-84)
                self._last_scroll_click_t = now
                return True
            if self._scroll_down_rect and self._scroll_down_rect.collidepoint(cursor_pos):
                self._scroll_by(84)
                self._last_scroll_click_t = now
                return True
            if self._scroll_thumb_rect and self._scroll_thumb_rect.inflate(10, 8).collidepoint(cursor_pos):
                self._dragging_scrollbar = True
                self._drag_start_y = cursor_pos[1]
                self._drag_start_scroll = self.scroll_y
                self._last_scroll_click_t = now
                return True
            if self._scroll_track_rect and self._scroll_track_rect.inflate(12, 6).collidepoint(cursor_pos):
                thumb = self._scroll_thumb_rect
                step = -140 if (thumb is None or cursor_pos[1] < thumb.centery) else 140
                self._scroll_by(step)
                self._last_scroll_click_t = now
                return True
            if self.get_button_rect().collidepoint(cursor_pos) or (self._card_rect and not self._card_rect.collidepoint(cursor_pos)):
                self.hide()
                return True
            return True
        self.hide()
        return True

    def handle_event(self, event):
        if not self.active:
            return False
        if event.type == pygame.MOUSEWHEEL:
            self._scroll_by(-event.y * 40)
            return True
        elif event.type == pygame.KEYDOWN:
            if event.key in (pygame.K_SPACE, pygame.K_RETURN, pygame.K_ESCAPE):
                self.hide()
                return True
            elif event.key in (pygame.K_UP, pygame.K_w):
                self._scroll_by(-40)
                return True
            elif event.key in (pygame.K_DOWN, pygame.K_s):
                self._scroll_by(40)
                return True
            elif event.key == pygame.K_PAGEUP:
                self._scroll_by(-160)
                return True
            elif event.key == pygame.K_PAGEDOWN:
                self._scroll_by(160)
                return True
            elif event.key == pygame.K_HOME:
                self._scroll_by(-999999)
                return True
            elif event.key == pygame.K_END:
                self._scroll_by(999999)
                return True
        elif event.type == pygame.MOUSEBUTTONDOWN:
            if event.button == 4:  # Scroll wheel up
                self._scroll_by(-40)
                return True
            elif event.button == 5:  # Scroll wheel down
                self._scroll_by(40)
                return True
            elif event.button == 1:
                return self.handle_click(event.pos)
        elif event.type == pygame.MOUSEBUTTONUP:
            if getattr(event, "button", 1) == 1 and self._dragging_scrollbar:
                self._dragging_scrollbar = False
                return True
        elif event.type == pygame.MOUSEMOTION:
            if self._dragging_scrollbar and self._scroll_track_rect and self._scroll_thumb_rect and self.max_scroll > 0:
                travel = max(1, self._scroll_track_rect.height - self._scroll_thumb_rect.height)
                dy = event.pos[1] - self._drag_start_y
                self.scroll_y = max(0, min(self.max_scroll, self._drag_start_scroll + int((dy / travel) * self.max_scroll)))
                return True
        return False

    def handle_fist_hold(self, is_fist, hold_time, click_hold_time, cursor_pos=None):
        if not self.active:
            return False
        import time
        now = time.monotonic()
        if self._gesture_scrolled or now < self._drag_suppress_until:
            return "scrolled"
        if is_fist and hold_time >= click_hold_time:
            if cursor_pos is not None and isinstance(cursor_pos, (tuple, list)) and len(cursor_pos) >= 2:
                if self._scroll_up_rect and self._scroll_up_rect.collidepoint(cursor_pos):
                    if now - self._last_scroll_click_t >= 0.22 and now - self._last_fist_scroll_t >= 0.22:
                        self._scroll_by(-84)
                        self._last_fist_scroll_t = now
                    return "scrolled"
                if self._scroll_down_rect and self._scroll_down_rect.collidepoint(cursor_pos):
                    if now - self._last_scroll_click_t >= 0.22 and now - self._last_fist_scroll_t >= 0.22:
                        self._scroll_by(84)
                        self._last_fist_scroll_t = now
                    return "scrolled"
                if (
                    (self._scroll_thumb_rect and self._scroll_thumb_rect.inflate(10, 8).collidepoint(cursor_pos))
                    or (self._scroll_track_rect and self._scroll_track_rect.inflate(12, 6).collidepoint(cursor_pos))
                ):
                    if now - self._last_scroll_click_t >= 0.22 and now - self._last_fist_scroll_t >= 0.22:
                        thumb = self._scroll_thumb_rect
                        step = -140 if (thumb is None or cursor_pos[1] < thumb.centery) else 140
                        self._scroll_by(step)
                        self._last_fist_scroll_t = now
                    return "scrolled"
            self.hide()
            return True
        return False

    def draw(self, *args, **kwargs):
        if not self.active or not self.data:
            return

        target_screen = self.screen
        cursor_pos = kwargs.get("cursor_pos")
        fist_hold_pct = kwargs.get("fist_hold_pct")

        for a in args:
            if hasattr(a, 'blit'):
                target_screen = a
            elif isinstance(a, (tuple, list)) and len(a) >= 2 and isinstance(a[0], (int, float)):
                cursor_pos = a
            elif isinstance(a, (int, float)):
                fist_hold_pct = float(a)

        if target_screen is None:
            target_screen = pygame.display.get_surface()
        if target_screen is None:
            return
        self.screen = target_screen

        if cursor_pos is None or not isinstance(cursor_pos, (tuple, list)) or len(cursor_pos) < 2 or not isinstance(cursor_pos[0], (int, float)):
            cursor_pos = (-1000, -1000)
        if fist_hold_pct is None:
            fist_hold_pct = getattr(self, 'fist_hold_pct', 0.0)

        theme = THEME_PALETTES.get(self.theme_key, THEME_PALETTES["forest"])
        self.screen.blit(self.dim_overlay, (0, 0))

        # Outer drop shadow (cached)
        self.screen.blit(self._shadow_surf, (self.box_x + 6, self.box_y + 8))

        # Main parchment / card surface
        card_rect = pygame.Rect(self.box_x, self.box_y, self.box_w, self.box_h)
        pygame.draw.rect(self.screen, (15, 23, 42), card_rect, border_radius=16)
        pygame.draw.rect(self.screen, theme["border"], card_rect, 3, border_radius=16)
        # Inner hairline
        pygame.draw.rect(self.screen, theme["glow"], card_rect.inflate(-6, -6), 1, border_radius=12)

        layout = self._compute_scroll_layout()
        if layout is None:
            return

        title_font = layout["title_font"]
        sub_font = layout["sub_font"]
        hdr_rect = layout["hdr_rect"]
        content_top = layout["content_top"]
        viewport_rect = layout["viewport_rect"]
        content_card_w = layout["content_card_w"]
        inner_w = layout["inner_w"]

        pygame.draw.rect(self.screen, theme["header_bg"], hdr_rect, border_radius=12)
        pygame.draw.rect(self.screen, theme["border"], hdr_rect, 2, border_radius=12)

        title_surf = title_font.render(sanitize_text(self.data.get("title", "QUEST OBJECTIVES")), True, theme["title_color"])
        t_rect = title_surf.get_rect(center=(hdr_rect.centerx, hdr_rect.top + title_font.get_linesize() // 2 + 8))
        self.screen.blit(title_surf, t_rect)

        sub_surf = sub_font.render(sanitize_text(self.data.get("subtitle", "")), True, (241, 245, 249))
        s_rect = sub_surf.get_rect(center=(hdr_rect.centerx, hdr_rect.bottom - sub_font.get_linesize() // 2 - 8))
        self.screen.blit(sub_surf, s_rect)

        sec_title_font = layout["sec_title_font"]
        sec_sub_font = layout["sec_sub_font"]
        bullet_font = layout["bullet_font"]
        step_title_font = layout["step_title_font"]
        tip_font = layout["tip_font"]

        sec_hdr_lh = layout["sec_hdr_lh"]
        bullet_lh = layout["bullet_lh"]
        step_lh = layout["step_lh"]
        tip_lh = layout["tip_lh"]

        objectives_list = self.data.get("objectives", [])
        steps_list = self.data.get("steps", [])
        tip_lines = layout["tip_lines"]

        # Render content with viewport clipping
        prev_clip = self.screen.get_clip()
        self.screen.set_clip(viewport_rect)

        cur_y = content_top - self.scroll_y

        # ----------------------------------------------------
        # 1. LEARNING OBJECTIVES CARD
        # ----------------------------------------------------
        if objectives_list:
            card_inner_h = sec_hdr_lh + 4
            for obj in objectives_list:
                lines = wrap_text(f"- {obj}", bullet_font, inner_w)
                card_inner_h += len(lines) * bullet_lh + 4
            card_inner_h += 10

            obj_card_rect = pygame.Rect(self.box_x + 22, cur_y, content_card_w, card_inner_h)
            pygame.draw.rect(self.screen, (20, 32, 54), obj_card_rect, border_radius=10)
            pygame.draw.rect(self.screen, (250, 204, 21), obj_card_rect, 2, border_radius=10)

            obj_title_surf = sec_title_font.render(sanitize_text(self.objectives_title), True, (250, 204, 21))
            self.screen.blit(obj_title_surf, (obj_card_rect.left + 14, cur_y + 8))

            sub_left = obj_card_rect.left + 14 + obj_title_surf.get_width() + 10
            if sub_left + 120 < obj_card_rect.right - 14:
                obj_sub_surf = sec_sub_font.render(sanitize_text(self.objectives_subtitle), True, (224, 242, 254))
                self.screen.blit(obj_sub_surf, (sub_left, cur_y + 10))

            card_cur_y = cur_y + sec_hdr_lh
            for obj in objectives_list:
                lines = wrap_text(f"- {obj}", bullet_font, inner_w)
                for i, line in enumerate(lines):
                    color = (254, 240, 138) if i == 0 else (241, 245, 249)
                    line_surf = bullet_font.render(sanitize_text(line), True, color)
                    self.screen.blit(line_surf, (obj_card_rect.left + 16, card_cur_y))
                    card_cur_y += bullet_lh
                card_cur_y += 4

            cur_y += card_inner_h + 12

        # ----------------------------------------------------
        # 2. QUEST INSTRUCTIONS CARD
        # ----------------------------------------------------
        if steps_list:
            steps_inner_h = sec_hdr_lh + 4
            for step in steps_list:
                st_title = step.get("title", "")
                if st_title:
                    lines = wrap_text(st_title, step_title_font, inner_w)
                    steps_inner_h += len(lines) * step_lh + 2
                for bullet in step.get("bullets", []):
                    lines = wrap_text(f"  - {bullet}", bullet_font, inner_w)
                    steps_inner_h += len(lines) * bullet_lh + 2
                steps_inner_h += 6
            steps_inner_h += 10

            step_card_rect = pygame.Rect(self.box_x + 22, cur_y, content_card_w, steps_inner_h)
            pygame.draw.rect(self.screen, (15, 23, 42), step_card_rect, border_radius=10)
            pygame.draw.rect(self.screen, theme["border"], step_card_rect, 2, border_radius=10)

            step_hdr_surf = sec_title_font.render(sanitize_text("QUEST INSTRUCTIONS & HOW TO PLAY:"), True, theme["title_color"])
            self.screen.blit(step_hdr_surf, (step_card_rect.left + 14, cur_y + 8))

            card_cur_y = cur_y + sec_hdr_lh
            for step in steps_list:
                st_title = step.get("title", "")
                if st_title:
                    lines = wrap_text(st_title, step_title_font, inner_w)
                    for line in lines:
                        line_surf = step_title_font.render(sanitize_text(line), True, theme["accent"])
                        self.screen.blit(line_surf, (step_card_rect.left + 16, card_cur_y))
                        card_cur_y += step_lh
                    card_cur_y += 2

                for bullet in step.get("bullets", []):
                    lines = wrap_text(f"  - {bullet}", bullet_font, inner_w)
                    for line in lines:
                        line_surf = bullet_font.render(sanitize_text(line), True, (226, 232, 240))
                        self.screen.blit(line_surf, (step_card_rect.left + 16, card_cur_y))
                        card_cur_y += bullet_lh
                    card_cur_y += 2
                card_cur_y += 6

            cur_y += steps_inner_h + 12

        # ----------------------------------------------------
        # 3. CONTROLS TIP BOX
        # ----------------------------------------------------
        tip_card_rect = pygame.Rect(self.box_x + 22, cur_y, content_card_w, len(tip_lines) * tip_lh + 16)
        pygame.draw.rect(self.screen, (30, 41, 59), tip_card_rect, border_radius=8)
        pygame.draw.rect(self.screen, (71, 85, 105), tip_card_rect, 1, border_radius=8)

        t_y = cur_y + 8
        for line in tip_lines:
            tip_surf = tip_font.render(sanitize_text(line), True, (203, 213, 225))
            self.screen.blit(tip_surf, (tip_card_rect.left + 12, t_y))
            t_y += tip_lh

        # Restore screen clip
        self.screen.set_clip(prev_clip)

        # ----------------------------------------------------
        # Scrollbar & Scroll Up / Down Buttons (if content overflows viewport)
        # ----------------------------------------------------
        on_scroll_ui = False
        if self.max_scroll > 0 and self._scroll_track_rect and self._scroll_thumb_rect:
            up_r = self._scroll_up_rect
            dn_r = self._scroll_down_rect
            can_up = self.scroll_y > 0
            can_dn = self.scroll_y < self.max_scroll
            up_hov = up_r.collidepoint(cursor_pos)
            dn_hov = dn_r.collidepoint(cursor_pos)
            on_scroll_ui = up_hov or dn_hov or self._scroll_track_rect.inflate(12, 6).collidepoint(cursor_pos)

            # Up button
            up_bg = (51, 65, 85) if (up_hov and can_up) else ((30, 41, 59) if can_up else (15, 23, 42))
            up_col = (255, 255, 255) if up_hov else (theme["glow"] if can_up else (71, 85, 105))
            pygame.draw.rect(self.screen, up_bg, up_r, border_radius=8)
            if up_hov and can_up and fist_hold_pct > 0.0:
                fill_h = max(2, int(up_r.height * min(1.0, fist_hold_pct)))
                pygame.draw.rect(self.screen, (250, 204, 21), pygame.Rect(up_r.x + 2, up_r.bottom - fill_h, up_r.width - 4, fill_h), border_radius=6)
            pygame.draw.rect(self.screen, up_col, up_r, 2 if up_hov else 1, border_radius=8)
            pad_x = max(8, up_r.width // 4)
            pad_y = max(9, up_r.height // 4)
            pygame.draw.polygon(self.screen, up_col, [
                (up_r.centerx, up_r.top + pad_y),
                (up_r.left + pad_x, up_r.bottom - pad_y),
                (up_r.right - pad_x, up_r.bottom - pad_y),
            ])

            # Track & Thumb
            pygame.draw.rect(self.screen, (30, 41, 59), self._scroll_track_rect, border_radius=8)
            thumb_hov = self._scroll_thumb_rect.collidepoint(cursor_pos) or self._dragging_scrollbar or self._gesture_scrolled
            thumb_col = (255, 255, 255) if thumb_hov else theme["glow"]
            pygame.draw.rect(self.screen, thumb_col, self._scroll_thumb_rect, border_radius=8)

            # Down button
            dn_bg = (51, 65, 85) if (dn_hov and can_dn) else ((30, 41, 59) if can_dn else (15, 23, 42))
            dn_col = (255, 255, 255) if dn_hov else (theme["glow"] if can_dn else (71, 85, 105))
            pygame.draw.rect(self.screen, dn_bg, dn_r, border_radius=8)
            if dn_hov and can_dn and fist_hold_pct > 0.0:
                fill_h = max(2, int(dn_r.height * min(1.0, fist_hold_pct)))
                pygame.draw.rect(self.screen, (250, 204, 21), pygame.Rect(dn_r.x + 2, dn_r.bottom - fill_h, dn_r.width - 4, fill_h), border_radius=6)
            pygame.draw.rect(self.screen, dn_col, dn_r, 2 if dn_hov else 1, border_radius=8)
            pygame.draw.polygon(self.screen, dn_col, [
                (dn_r.left + pad_x, dn_r.top + pad_y),
                (dn_r.right - pad_x, dn_r.top + pad_y),
                (dn_r.centerx, dn_r.bottom - pad_y),
            ])

        # ----------------------------------------------------
        # CTA Button at bottom
        # ----------------------------------------------------
        btn_rect = self.get_button_rect()
        is_hovered = btn_rect.collidepoint(cursor_pos)
        btn_bg = theme["button_hover"] if is_hovered else theme["button_bg"]

        # Button shadow
        pygame.draw.rect(self.screen, (0, 0, 0, 100), btn_rect.move(2, 2), border_radius=12)
        pygame.draw.rect(self.screen, btn_bg, btn_rect, border_radius=12)
        pygame.draw.rect(self.screen, (255, 255, 255) if is_hovered else theme["glow"], btn_rect, 2, border_radius=12)

        show_cta_fill = fist_hold_pct > 0.0 and not on_scroll_ui and (is_hovered or not (self._card_rect and self._card_rect.collidepoint(cursor_pos)))
        if show_cta_fill:
            fill_w = max(1, int(self.btn_w * min(1.0, fist_hold_pct)))
            self.screen.blit(self._fill_bar_surf, (self.btn_x, self.btn_y), pygame.Rect(0, 0, fill_w, self.btn_h))

        btn_font = get_scaled_font("Comic Sans MS", 16, bold=True, width=self.width, height=self.height)
        btn_text = "Let's Begin Quest! >>" if not is_hovered else "Click or Hold Fist to Begin!"
        if show_cta_fill:
            btn_text = f"Holding Fist: {int(fist_hold_pct * 100)}%"
        elif self.max_scroll > 0 and self._gesture_scrolled:
            btn_text = "Scrolling Guide..."

        btn_surf = btn_font.render(sanitize_text(btn_text), True, (255, 255, 255))
        b_rect = btn_surf.get_rect(center=btn_rect.center)
        self.screen.blit(btn_surf, b_rect)


class NPCGreetingDialog:
    """
    Proximity Trigger Dialogue Box.
    Opens smoothly when the player is within range of an active NPC.
    Displays persona name, role, greeting text, animated portrait,
    and prompts the player to hold a closed fist for 0.9s or click to begin.
    """
    def __init__(self, *args, **kwargs):
        if len(args) >= 3:
            self.screen = args[0]
            self.width = args[1]
            self.height = args[2]
            self.audio_manager = args[3] if len(args) > 3 else kwargs.get("audio_manager")
        elif len(args) == 2:
            self.screen = pygame.display.get_surface()
            self.width = args[0]
            self.height = args[1]
            self.audio_manager = kwargs.get("audio_manager")
        else:
            self.screen = kwargs.get("screen") or pygame.display.get_surface()
            self.width = kwargs.get("width", 1280)
            self.height = kwargs.get("height", 720)
            self.audio_manager = kwargs.get("audio_manager")

        if self.audio_manager is None:
            try:
                from .audio_manager import audio_manager as _default_am
                self.audio_manager = _default_am
            except Exception:
                pass

        self.active = False
        self.script_data = None
        self.sprite_frame = None
        self.target_station_idx = 1
        self.theme_key = "forest"

        s = get_ui_scale(self.width, self.height)
        self._ui_scale = s

        # Dimensions - Scaled proportionally and placed dead-center for high readability
        self.box_w = min(self.width - 40, int(1020 * s))
        self.box_h = min(int(self.height * 0.50), int(340 * s))
        self.box_x = (self.width - self.box_w) // 2
        self.box_y = (self.height - self.box_h) // 2

        self.btn_w = min(self.box_w - 60, int(580 * s))
        self.btn_h = int(56 * s)
        self.btn_x = self.box_x + (self.box_w - self.btn_w) // 2
        self.btn_y = self.box_y + self.box_h - self.btn_h - int(12 * s)

        self.dim_overlay = pygame.Surface((self.width, self.height), pygame.SRCALPHA)
        self.dim_overlay.fill((6, 10, 18, 140))
        self._fill_bar_surf = pygame.Surface((self.btn_w, self.btn_h), pygame.SRCALPHA)
        self._fill_bar_surf.fill((255, 255, 255, 90))
        if pygame.display.get_surface() is not None:
            try:
                self.dim_overlay = self.dim_overlay.convert_alpha()
                self._fill_bar_surf = self._fill_bar_surf.convert_alpha()
            except Exception:
                pass

        self.pulse = 0.0
        self.open_time = 0.0

    def show(self, *args, **kwargs):
        """
        Supports:
          show(script_data, sprite_frame=None, station_idx=1, theme="forest")
          show(speaker_name, speaker_title, greeting_text, sprite_frame=None)
        """
        if args and isinstance(args[0], dict):
            self.script_data = args[0]
            self.sprite_frame = kwargs.get("sprite_frame") or (args[1] if len(args) > 1 else None)
            self.target_station_idx = kwargs.get("station_idx", 1)
            self.theme_key = kwargs.get("theme", "forest")
            self.student_info = kwargs.get("student_info") or (args[2] if len(args) > 2 else None)
        elif args:
            speaker_name = args[0]
            speaker_title = args[1] if len(args) > 1 else ""
            greeting_text = args[2] if len(args) > 2 else ""
            self.script_data = {
                "name": speaker_name,
                "role": speaker_title,
                "greeting": greeting_text
            }
            self.sprite_frame = kwargs.get("sprite_frame") or (args[3] if len(args) > 3 else None)
            self.target_station_idx = kwargs.get("station_idx", 1)
            self.theme_key = kwargs.get("theme", "forest")
            self.student_info = kwargs.get("student_info") or (args[4] if len(args) > 4 else None)
        else:
            self.script_data = {}
            self.student_info = kwargs.get("student_info")

        self.active = True
        self.open_time = time.time()
        if self.audio_manager:
            try:
                self.audio_manager.play_sfx("menu_open")
            except Exception:
                pass

    def hide(self):
        self.active = False
        self.script_data = None

    @property
    def is_visible(self):
        return self.active

    @is_visible.setter
    def is_visible(self, val):
        self.active = bool(val)

    def is_active(self):
        return self.active

    def update(self, dt=0.016, cursor_pos=None, fist_pct=0.0, **kwargs):
        if self.active:
            self.pulse += dt * 3.5
            self.fist_hold_pct = kwargs.get("fist_hold_pct", fist_pct)

    def get_button_rect(self):
        return pygame.Rect(self.btn_x, self.btn_y, self.btn_w, self.btn_h)

    @property
    def btn_rect(self):
        return self.get_button_rect()

    def handle_click(self, cursor_pos):
        if not self.active:
            return False
        if cursor_pos is None or not isinstance(cursor_pos, (tuple, list)) or len(cursor_pos) < 2 or not isinstance(cursor_pos[0], (int, float)):
            return False
        # Clicking the CTA button or anywhere on the speech box triggers question!
        box_rect = pygame.Rect(self.box_x, self.box_y, self.box_w, self.box_h)
        if box_rect.collidepoint(cursor_pos):
            if self.audio_manager:
                try:
                    self.audio_manager.play_sfx("click")
                except Exception:
                    pass
            self.hide()
            return True
        return False

    def handle_fist_hold(self, is_fist, hold_time, click_hold_time):
        if not self.active:
            return False
        if is_fist and hold_time >= click_hold_time:
            if self.audio_manager:
                try:
                    self.audio_manager.play_sfx("click")
                except Exception:
                    pass
            self.hide()
            return True
        return False

    def draw(self, *args, **kwargs):
        if not self.active or not self.script_data:
            return

        target_screen = self.screen
        cursor_pos = kwargs.get("cursor_pos")
        fist_hold_pct = kwargs.get("fist_hold_pct")

        for a in args:
            if hasattr(a, 'blit'):
                target_screen = a
            elif isinstance(a, (tuple, list)) and len(a) >= 2 and isinstance(a[0], (int, float)):
                cursor_pos = a
            elif isinstance(a, (int, float)):
                fist_hold_pct = float(a)

        if target_screen is None:
            target_screen = pygame.display.get_surface()
        if target_screen is None:
            return
        self.screen = target_screen

        if cursor_pos is None or not isinstance(cursor_pos, (tuple, list)) or len(cursor_pos) < 2 or not isinstance(cursor_pos[0], (int, float)):
            cursor_pos = (-1000, -1000)
        if fist_hold_pct is None:
            fist_hold_pct = getattr(self, 'fist_hold_pct', 0.0)

        # ----------------------------------------------------
        # 1. DRAW USER'S PLAYER CHARACTER PORTRAIT (Layered Behind Box on Right)
        # ----------------------------------------------------
        speaker_name = self.script_data.get("name", "Guardian")
        speaker_role = self.script_data.get("role", f"Station {self.target_station_idx}")
        
        from .gba_dialogue import get_player_portrait
        student_info = getattr(self, 'student_info', None)
        p_surf = get_player_portrait(student_info, target_size=(230, 230))

        if p_surf:
            pw, ph = p_surf.get_size()
            px = self.box_x + self.box_w - pw - 24
            py = self.box_y - int(ph * 0.68)
            self.screen.blit(p_surf, (px, py))

        # ----------------------------------------------------
        # 2. DRAW GBA POKEMON STYLE DIALOGUE BOX FRAME
        # ----------------------------------------------------
        # Outer dark charcoal border (4px)
        pygame.draw.rect(self.screen, (34, 34, 38), (self.box_x, self.box_y, self.box_w, self.box_h), border_radius=8)

        # Inner crisp white canvas
        inner_x = self.box_x + 4
        inner_y = self.box_y + 4
        inner_w = self.box_w - 8
        inner_h = self.box_h - 8
        pygame.draw.rect(self.screen, (255, 255, 255), (inner_x, inner_y, inner_w, inner_h), border_radius=6)

        # Subtle inner bevel outline
        pygame.draw.rect(self.screen, (220, 224, 232), (inner_x + 1, inner_y + 1, inner_w - 2, inner_h - 2), width=1, border_radius=5)

        # Signature Left Vertical Crimson Accent Bar
        bar_w = 16
        left_bar_x = inner_x + 1
        pygame.draw.rect(self.screen, (218, 59, 59), (left_bar_x, inner_y + 1, bar_w, inner_h - 2))
        pygame.draw.line(self.screen, (34, 34, 38), (left_bar_x + bar_w, inner_y), (left_bar_x + bar_w, inner_y + inner_h), 2)
        pygame.draw.line(self.screen, (244, 114, 114), (left_bar_x + 1, inner_y + 2), (left_bar_x + 1, inner_y + inner_h - 2), 1)

        # Signature Right Vertical Crimson Accent Bar
        right_bar_x = inner_x + inner_w - bar_w - 1
        pygame.draw.rect(self.screen, (218, 59, 59), (right_bar_x, inner_y + 1, bar_w, inner_h - 2))
        pygame.draw.line(self.screen, (34, 34, 38), (right_bar_x, inner_y), (right_bar_x, inner_y + inner_h), 2)
        pygame.draw.line(self.screen, (168, 38, 38), (right_bar_x + bar_w - 1, inner_y + 2), (right_bar_x + bar_w - 1, inner_y + inner_h - 2), 1)

        # ----------------------------------------------------
        # 3. SPEAKER NAME BADGE (GBA Header Pill)
        # ----------------------------------------------------
        badge_font = get_scaled_font("Comic Sans MS", 15, bold=True, width=self.width, height=self.height)
        name_clean = sanitize_text(f"{speaker_name} ({speaker_role})" if speaker_role else speaker_name)
        text_sz = badge_font.size(name_clean)
        s_ui = getattr(self, "_ui_scale", get_ui_scale(self.width, self.height))
        tag_w = text_sz[0] + int(28 * s_ui)
        tag_h = badge_font.get_height() + 8
        tag_x = self.box_x + int(28 * s_ui)
        tag_y = self.box_y - tag_h // 2

        # Dark border pill
        pygame.draw.rect(self.screen, (34, 34, 38), (tag_x, tag_y, tag_w, tag_h), border_radius=6)
        pygame.draw.rect(self.screen, (255, 255, 255), (tag_x + 2, tag_y + 2, tag_w - 4, tag_h - 4), border_radius=4)

        name_surf = badge_font.render(name_clean, True, (56, 80, 136))
        self.screen.blit(name_surf, (tag_x + int(14 * s_ui), tag_y + 4))

        # ----------------------------------------------------
        # 4. TYPOGRAPHY (GBA Indigo Blue with Periwinkle Drop Shadow)
        # ----------------------------------------------------
        text_color = (52, 76, 136)         # Pokemon GBA Indigo Blue
        shadow_color = (164, 180, 214)     # Soft Periwinkle Lavender Drop Shadow

        text_start_x = self.box_x + int(36 * s_ui)
        text_max_w = self.box_w - int(72 * s_ui)
        avail_g_h = max(60, self.btn_y - (self.box_y + int(30 * s_ui)))

        greeting_text = self.script_data.get("greeting", "")
        body_font = get_scaled_font("Comic Sans MS", 21, bold=True, width=self.width, height=self.height)
        wrapped_lines = wrap_text(greeting_text, body_font, text_max_w)
        line_lh = body_font.get_linesize() + 2
        for cand_sz in (21, 18, 16):
            cand_f = get_scaled_font("Comic Sans MS", cand_sz, bold=True, width=self.width, height=self.height)
            cand_lines = wrap_text(greeting_text, cand_f, text_max_w)
            cand_lh = cand_f.get_linesize() + 2
            body_font, wrapped_lines, line_lh = cand_f, cand_lines, cand_lh
            if len(cand_lines[:4]) * cand_lh <= avail_g_h:
                break

        line_y = self.box_y + int(28 * s_ui)
        max_lines = max(1, avail_g_h // line_lh)
        for line in wrapped_lines[:max_lines]:
            clean_line = sanitize_text(line)
            # Drop shadow (+2, +2)
            sh_surf = body_font.render(clean_line, True, shadow_color)
            self.screen.blit(sh_surf, (text_start_x + 2, line_y + 2))
            # Main text
            txt_surf = body_font.render(clean_line, True, text_color)
            self.screen.blit(txt_surf, (text_start_x, line_y))
            line_y += line_lh

        # ----------------------------------------------------
        # 5. CTA BUTTON AT BOTTOM (Hold Fist / Click to Begin)
        # ----------------------------------------------------
        btn_rect = self.get_button_rect()
        is_hovered = btn_rect.collidepoint(cursor_pos)
        btn_bg = (239, 68, 68) if is_hovered else (220, 38, 38)

        pygame.draw.rect(self.screen, (0, 0, 0, 80), btn_rect.move(1, 2), border_radius=8)
        pygame.draw.rect(self.screen, btn_bg, btn_rect, border_radius=8)
        pygame.draw.rect(self.screen, (34, 34, 38), btn_rect, 2, border_radius=8)

        # Fist hold progress fill
        if fist_hold_pct > 0.0:
            fill_w = max(1, int(self.btn_w * min(1.0, fist_hold_pct)))
            self.screen.blit(self._fill_bar_surf, (self.btn_x, self.btn_y), pygame.Rect(0, 0, fill_w, self.btn_h))

        btn_font = get_scaled_font("Comic Sans MS", 16, bold=True, width=self.width, height=self.height)
        if fist_hold_pct > 0.0:
            c_text = f"Opening Challenge: {int(fist_hold_pct * 100)}%"
        else:
            c_text = "Hold Closed Fist (0.9s) or Click to Begin! >>" if not is_hovered else "Click or Hold Fist to Open Question!"

        c_surf = btn_font.render(sanitize_text(c_text), True, (255, 255, 255))
        c_rect = c_surf.get_rect(center=btn_rect.center)
        self.screen.blit(c_surf, c_rect)


GreetingDialogueBox = NPCGreetingDialog

