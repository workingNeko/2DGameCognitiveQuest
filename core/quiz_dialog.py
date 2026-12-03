# core/quiz_dialog.py - High-Engagement RPG Quest Question Dialog for Cognitive Quest
import pygame
import math
import time
import re
from .font_manager import get_font, get_scaled_font, get_ui_scale, fit_font
from .vector_icons import draw_vector_star, draw_vector_lightbulb, draw_vector_gem

def clean_choice_text(choice_text):
    """
    Strips redundant leading 'A. ', 'B) ', '[C]', etc. from choice text
    since the jewel badge [A], [B], [C], [D] already displays the letter.
    """
    s = str(choice_text).strip()
    cleaned = re.sub(r'^(?:\[[A-Da-d]\]|\([A-Da-d]\)|[A-Da-d]\s*[.:\-\u2013\u2014\)])\s*', '', s)
    return cleaned if cleaned else s


class RPGQuizDialog:
    """
    Universal RPG Quest Dialogue Box for Quarters 1-4.
    Provides:
    - Live animated character portrait in ornate frame.
    - Station Gem Progress Bar showing completed, active, and upcoming stations.
    - Game-show style [A], [B], [C], [D] jewel-toned choice badges.
    - Smooth hover slide micro-animations (+8px ease-in) and glowing borders.
    - 50:50 eliminated option support with grayed-out styling.
    - Educational hint feedback banners.
    - Centralized hit-testing for mouse and gesture controllers.
    """

    BADGE_COLORS = {
        0: {"bg": (225, 29, 72), "border": (251, 113, 133), "label": "A"},   # Ruby Crimson
        1: {"bg": (37, 99, 235), "border": (96, 165, 250), "label": "B"},    # Sapphire Blue
        2: {"bg": (16, 185, 129), "border": (52, 211, 153), "label": "C"},   # Emerald Green
        3: {"bg": (217, 119, 6), "border": (251, 191, 36), "label": "D"}     # Amber Gold
    }

    def __init__(self, screen, width, height, audio_manager=None):
        self.screen = screen
        self.width = width
        self.height = height
        self.audio_manager = audio_manager

        self.ui_scale = get_ui_scale(self.width, self.height)
        s = self.ui_scale

        # Dialog Box Dimensions - Scaled proportionally for classroom & Grade 2 legibility
        self.box_w = min(self.width - 40, int(1040 * s))
        self.box_h = min(self.height - 24, int(660 * s))
        self.box_x = (self.width - self.box_w) // 2
        self.box_y = (self.height - self.box_h) // 2

        # Button Layout Geometry
        self.btn_w = min(self.box_w - int(60 * s), int(940 * s))
        self.btn_h = int(58 * s)
        self.btn_x = self.box_x + (self.box_w - self.btn_w) // 2
        self.button_y_start = self.box_y + int(250 * s)
        self.spacing = int(66 * s)
        self._last_content_bottom = self.button_y_start - 12

        # Pre-allocated transparent dim surface
        self.dim_overlay = pygame.Surface((self.width, self.height), pygame.SRCALPHA)
        self.dim_overlay.fill((8, 12, 22, 175))

        # Hover animation state: float slide offset for each choice (0.0 to 8.0)
        self.hover_offsets = [0.0, 0.0, 0.0, 0.0]
        self.last_hovered_index = -1

        # Pulse timer for active station jewel in progress bar
        self.pulse_timer = 0.0
        self.is_visible = False

    def update(self, dt=0.016):
        """Updates internal pulse and animation timers."""
        self.pulse_timer += dt

    def get_button_rect(self, index, slide_offset=0.0):
        """Calculates the rectangular hitbox for choice index (0..3)."""
        b_y = self.button_y_start + index * self.spacing
        return pygame.Rect(self.btn_x + int(slide_offset), b_y, self.btn_w, self.btn_h)

    def get_clicked_choice(self, cursor_pos, eliminated_choices=None, num_choices=None):
        """
        Returns index (0..num_choices-1) of choice button clicked, or None if none clicked.
        Respects 50:50 eliminated choices and actual choice count.
        """
        if cursor_pos is None or not isinstance(cursor_pos, (tuple, list)) or len(cursor_pos) < 2 or not isinstance(cursor_pos[0], (int, float)):
            return None

        if eliminated_choices is None:
            eliminated_choices = set()

        limit = num_choices if num_choices is not None else getattr(self, "_last_num_choices", 4)
        limit = max(0, min(4, int(limit)))

        for i in range(limit):
            if i in eliminated_choices:
                continue
            # Use base rect for hit testing to prevent flickering on slide edge
            rect = self.get_button_rect(i, slide_offset=0.0)
            if rect.collidepoint(cursor_pos):
                return i
        return None

    def wrap_text(self, text, font, max_width):
        from core.font_manager import wrap_multiline_text
        return wrap_multiline_text(text, font, max_width)

    def draw(
        self,
        cursor_pos,
        q_data,
        speaker_name,
        speaker_subtitle,
        sprite_frame=None,
        station_idx=1,
        total_stations=5,
        eliminated_choices=None,
        hint_msg=None,
        revealed_correct_idx=None
    ):
        """
        Renders the complete RPG-style Question Dialog.
        """
        if cursor_pos is None or not isinstance(cursor_pos, (tuple, list)) or len(cursor_pos) < 2 or not isinstance(cursor_pos[0], (int, float)):
            cursor_pos = (-1000, -1000)

        if not isinstance(q_data, dict):
            q_data = {"question": str(q_data or ""), "choices": []}
        self._last_num_choices = len(q_data.get("choices") or [])

        speaker_name = str(speaker_name or "")
        speaker_subtitle = str(speaker_subtitle or "")

        if eliminated_choices is None:
            eliminated_choices = set()

        # 1. Full-screen backdrop dimming
        self.screen.blit(self.dim_overlay, (0, 0))

        box_x = self.box_x
        box_y = self.box_y
        box_w = self.box_w
        box_h = self.box_h

        # 2. Outer Soft Drop Shadow
        if not hasattr(self, '_shadow_surf') or self._shadow_surf.get_size() != (box_w, box_h):
            self._shadow_surf = pygame.Surface((box_w, box_h), pygame.SRCALPHA)
            self._shadow_surf.fill((0, 0, 0, 140))
            if pygame.display.get_surface() is not None:
                try:
                    self._shadow_surf = self._shadow_surf.convert_alpha()
                except Exception:
                    pass
        self.screen.blit(self._shadow_surf, (box_x + 6, box_y + 8))

        # 3. Main Container (Midnight Slate with Dual Ornate Golden Rim)
        main_rect = pygame.Rect(box_x, box_y, box_w, box_h)
        pygame.draw.rect(self.screen, (15, 23, 42), main_rect, border_radius=18)
        # Outer Gold Rim
        pygame.draw.rect(self.screen, (217, 119, 6), main_rect, 3, border_radius=18)
        # Inner Radiant Hairline
        pygame.draw.rect(self.screen, (253, 224, 71), main_rect.inflate(-6, -6), 1, border_radius=15)

        s_ui = getattr(self, "ui_scale", 1.0)
        # 4. Top Header Banner Ribbon
        header_h = int(92 * s_ui)
        if not hasattr(self, '_header_surf') or self._header_surf.get_size() != (box_w - 12, header_h):
            self._header_surf = pygame.Surface((box_w - 12, header_h), pygame.SRCALPHA)
            self._header_surf.fill((30, 41, 59, 230))
        self.screen.blit(self._header_surf, (box_x + 6, box_y + 6))
        pygame.draw.line(self.screen, (71, 85, 105), (box_x + 6, box_y + 6 + header_h), (box_x + box_w - 6, box_y + 6 + header_h), 2)

        # 5. Live Character Portrait Frame (Top Left)
        text_x = box_x + int(30 * s_ui)
        if sprite_frame is not None:
            avatar_center_x = box_x + int(56 * s_ui)
            avatar_center_y = box_y + int(52 * s_ui)
            avatar_radius = int(34 * s_ui)

            # Deep velvet circle backdrop
            pygame.draw.circle(self.screen, (10, 15, 29), (avatar_center_x, avatar_center_y), avatar_radius + 2)
            # Golden Frame Rings
            pygame.draw.circle(self.screen, (245, 158, 11), (avatar_center_x, avatar_center_y), avatar_radius + 2, 2)
            pygame.draw.circle(self.screen, (253, 224, 71), (avatar_center_x, avatar_center_y), avatar_radius, 1)

            # Blit Live Animated Sprite (memoized per frame surface)
            try:
                orig_w, orig_h = sprite_frame.get_size()
                av_box = 60.0 * s_ui
                scale_factor = min(av_box / max(1, orig_w), av_box / max(1, orig_h))
                target_w = max(1, int(orig_w * scale_factor))
                target_h = max(1, int(orig_h * scale_factor))
                if not hasattr(self, '_avatar_cache'):
                    self._avatar_cache = {}
                av_key = (id(sprite_frame), target_w, target_h)
                scaled_avatar = self._avatar_cache.get(av_key)
                if scaled_avatar is None:
                    scaled_avatar = pygame.transform.scale(sprite_frame, (target_w, target_h))
                    if pygame.display.get_surface() is not None:
                        try:
                            scaled_avatar = scaled_avatar.convert_alpha()
                        except Exception:
                            pass
                    if len(self._avatar_cache) > 48:
                        self._avatar_cache.clear()
                    self._avatar_cache[av_key] = scaled_avatar
                dest_x = avatar_center_x - target_w // 2
                dest_y = avatar_center_y - target_h // 2
                self.screen.blit(scaled_avatar, (dest_x, dest_y))
            except Exception:
                pass
            text_x = box_x + int(108 * s_ui)

        # 7. Station Gem Progress Bar (Top Right)
        total_st = max(1, total_stations)
        gem_step = int(34 * s_ui)
        gem_start_x = box_x + box_w - int(30 * s_ui) - (total_st - 1) * gem_step
        gem_y = box_y + int(52 * s_ui)

        # Connecting quest track line
        if total_st > 1:
            pygame.draw.line(
                self.screen,
                (71, 85, 105),
                (gem_start_x, gem_y),
                (gem_start_x + (total_st - 1) * gem_step, gem_y),
                4
            )

        pulse = 0.5 + 0.5 * math.sin(time.time() * 5.0)

        for s in range(1, total_st + 1):
            gx = gem_start_x + (s - 1) * gem_step
            if s < station_idx:
                # Completed: Bright glowing emerald gem with crisp vector star
                pygame.draw.circle(self.screen, (16, 185, 129), (gx, gem_y), 11)
                pygame.draw.circle(self.screen, (255, 255, 255), (gx, gem_y), 11, 1)
                draw_vector_star(self.screen, gx, gem_y, radius=7, color=(255, 255, 255))
            elif s == station_idx:
                # Active Station: Radiant pulsing amber gem with vector sparkle diamond
                glow_r = int(12 + pulse * 3.0)
                pygame.draw.circle(self.screen, (245, 158, 11), (gx, gem_y), glow_r, 2)
                pygame.draw.circle(self.screen, (251, 191, 36), (gx, gem_y), 11)
                draw_vector_gem(self.screen, gx, gem_y, radius=7, color=(15, 23, 42), highlight_color=(254, 240, 138))
            else:
                # Locked upcoming station: Dark slate socket
                pygame.draw.circle(self.screen, (30, 41, 59), (gx, gem_y), 9)
                pygame.draw.circle(self.screen, (71, 85, 105), (gx, gem_y), 9, 1)

        # 6. Speaker Typography - Auto-fit cleanly against gem track
        max_header_w = max(140, gem_start_x - text_x - int(18 * s_ui))
        title_font = fit_font(["Comic Sans MS", "Segoe UI"], speaker_name, max_header_w, 25, min_size=18, bold=True, width=self.width, height=self.height)
        name_surf = title_font.render(speaker_name, True, (251, 191, 36))
        self.screen.blit(name_surf, (text_x, box_y + int(14 * s_ui)))

        sub_font = fit_font(["Segoe UI", "Tahoma", "Comic Sans MS"], speaker_subtitle, max_header_w, 17, min_size=13, width=self.width, height=self.height)
        sub_surf = sub_font.render(speaker_subtitle, True, (148, 163, 184))
        if sub_surf.get_width() > max_header_w:
            trunc_sub = speaker_subtitle
            while len(trunc_sub) > 4 and sub_font.size(trunc_sub + "...")[0] > max_header_w:
                trunc_sub = trunc_sub[:-1]
            sub_surf = sub_font.render(trunc_sub + "...", True, (148, 163, 184))
        self.screen.blit(sub_surf, (text_x, box_y + int(50 * s_ui)))

        # 8. Question Prompt - Extra Large & Auto-Fitted above Choice Buttons
        q_text = q_data.get("question", "")
        max_button_y = box_y + box_h - (3 * self.spacing + self.btn_h + int(14 * s_ui))
        y_text = box_y + header_h + int(16 * s_ui)
        hint_font = get_scaled_font(["Segoe UI", "Comic Sans MS"], 17, bold=True, width=self.width, height=self.height) if hint_msg else None
        hint_block_h = (hint_font.get_linesize() + 10) if hint_font else 0
        avail_q_h = max(60, max_button_y - y_text - hint_block_h - int(14 * s_ui))

        start_q_sz = 24 if len(q_text) < 130 else 22
        q_font = get_scaled_font(["Segoe UI", "Comic Sans MS"], start_q_sz, bold=True, width=self.width, height=self.height)
        wrapped_q = self.wrap_text(q_text, q_font, box_w - int(60 * s_ui))
        line_height = q_font.get_linesize() + 2
        for sz in range(start_q_sz, 15, -1):
            cand_f = get_scaled_font(["Segoe UI", "Comic Sans MS"], sz, bold=True, width=self.width, height=self.height)
            cand_lines = self.wrap_text(q_text, cand_f, box_w - int(60 * s_ui))
            cand_lh = cand_f.get_linesize() + 2
            q_font, wrapped_q, line_height = cand_f, cand_lines, cand_lh
            if len(cand_lines) * cand_lh <= avail_q_h:
                break

        for line in wrapped_q:
            txt_surf = q_font.render(line, True, (248, 250, 252))
            self.screen.blit(txt_surf, (box_x + int(30 * s_ui), y_text))
            y_text += line_height

        # 9. Pedagogical / 50:50 Hint Banner
        content_bottom = y_text
        if hint_msg:
            hint_avail = box_w - int(90 * s_ui)
            hint_text = f"Hint: {hint_msg}"
            hint_font = fit_font(["Segoe UI", "Comic Sans MS"], hint_text, hint_avail, 17, min_size=13, bold=True, width=self.width, height=self.height)
            draw_vector_lightbulb(self.screen, box_x + int(40 * s_ui), y_text + int(14 * s_ui), size=int(8 * s_ui))
            hint_surf = hint_font.render(hint_text, True, (252, 211, 77))
            self.screen.blit(hint_surf, (box_x + int(58 * s_ui), y_text + 4))
            content_bottom = y_text + hint_font.get_linesize() + 8

        self._last_content_bottom = content_bottom

        # Dynamically position choice buttons so they NEVER collide with question or hint
        desired_button_y = max(box_y + int(250 * s_ui), content_bottom + int(14 * s_ui))
        self.button_y_start = min(desired_button_y, max_button_y)

        # 10. Game-Show Style Choice Buttons ([A], [B], [C], [D])
        choices = q_data.get("choices", [])[:4]
        badge_font = get_scaled_font(["Segoe UI", "Arial"], 22, bold=True, width=self.width, height=self.height)
        choice_font = get_font(["Segoe UI", "Comic Sans MS"], 21, bold=True)

        current_hovered_index = -1

        for i, choice_text in enumerate(choices):
            is_elim = i in eliminated_choices
            base_rect = self.get_button_rect(i, slide_offset=0.0)
            is_hov = base_rect.collidepoint(cursor_pos) and not is_elim

            if is_hov:
                current_hovered_index = i

            # Smooth slide animation easing towards target
            target_offset = 8.0 if is_hov else 0.0
            self.hover_offsets[i] += (target_offset - self.hover_offsets[i]) * 0.3
            curr_slide = self.hover_offsets[i]

            btn_rect = self.get_button_rect(i, slide_offset=curr_slide)

            is_correct = (revealed_correct_idx is not None and i == revealed_correct_idx)

            # Button Card Background
            if is_correct:
                card_bg = (6, 78, 59)
                card_border = (74, 222, 128)
                text_color = (240, 253, 244)
                border_width = 2
            elif is_elim:
                card_bg = (26, 18, 24)
                card_border = (239, 68, 68)
                text_color = (148, 163, 184)
                border_width = 1
            elif is_hov:
                card_bg = (30, 41, 59)
                card_border = (255, 255, 255)
                text_color = (255, 255, 255)
                border_width = 2
            else:
                card_bg = (15, 23, 42)
                card_border = (71, 85, 105)
                text_color = (226, 232, 240)
                border_width = 1

            # Soft drop shadow for hovered card
            if is_hov:
                shadow_rect = btn_rect.move(3, 3)
                pygame.draw.rect(self.screen, (0, 0, 0, 70), shadow_rect, border_radius=12)

            pygame.draw.rect(self.screen, card_bg, btn_rect, border_radius=12)
            pygame.draw.rect(self.screen, card_border, btn_rect, border_width, border_radius=12)

            # Left Jewel-Toned Letter Badge (Enlarged)
            badge_cfg = self.BADGE_COLORS.get(i, {"bg": (100, 100, 100), "border": (150, 150, 150), "label": chr(65 + i)})
            badge_size = int(42 * s_ui)
            badge_rect = pygame.Rect(btn_rect.x + int(10 * s_ui), btn_rect.y + (btn_rect.height - badge_size) // 2, badge_size, badge_size)

            if is_correct:
                pygame.draw.rect(self.screen, (22, 163, 74), badge_rect, border_radius=10)
                pygame.draw.rect(self.screen, (74, 222, 128), badge_rect, 2, border_radius=10)
                chk_surf = badge_font.render("✓", True, (255, 255, 255))
                self.screen.blit(chk_surf, chk_surf.get_rect(center=badge_rect.center))
            elif is_elim:
                pygame.draw.rect(self.screen, (127, 29, 29), badge_rect, border_radius=10)
                pygame.draw.rect(self.screen, (239, 68, 68), badge_rect, 1, border_radius=10)
                x_surf = badge_font.render("✗", True, (248, 113, 113))
                self.screen.blit(x_surf, x_surf.get_rect(center=badge_rect.center))
            else:
                badge_bg = badge_cfg["bg"]
                badge_border = badge_cfg["border"]
                if is_hov:
                    badge_bg = (15, 23, 42)
                    badge_border = (255, 255, 255)

                pygame.draw.rect(self.screen, badge_bg, badge_rect, border_radius=10)
                pygame.draw.rect(self.screen, badge_border, badge_rect, 2, border_radius=10)
                b_lbl = badge_font.render(badge_cfg["label"], True, (255, 255, 255))
                self.screen.blit(b_lbl, b_lbl.get_rect(center=badge_rect.center))

            # Status pill indicator on the right side if correct or eliminated
            status_tag_font = get_scaled_font(["Segoe UI", "Comic Sans MS"], 13, bold=True, width=self.width, height=self.height)
            tag_reserve = 0
            if is_correct:
                tag_surf = status_tag_font.render("✓ CORRECT", True, (74, 222, 128))
                tag_rect = tag_surf.get_rect(midright=(btn_rect.right - 14, btn_rect.centery))
                self.screen.blit(tag_surf, tag_rect)
                tag_reserve = tag_rect.width + 18
            elif is_elim:
                tag_surf = status_tag_font.render("✗ INCORRECT", True, (248, 113, 113))
                tag_rect = tag_surf.get_rect(midright=(btn_rect.right - 14, btn_rect.centery))
                self.screen.blit(tag_surf, tag_rect)
                tag_reserve = tag_rect.width + 18

            # Choice text next to badge (auto-fitted smoothly to avoid clipping)
            display_text = clean_choice_text(choice_text)
            text_left_off = badge_rect.width + int(22 * s_ui)
            avail_w = max(80, btn_rect.width - text_left_off - 14 - tag_reserve)
            fitted_choice_font = fit_font(["Segoe UI", "Comic Sans MS"], display_text, avail_w, 21, min_size=14, bold=True, width=self.width, height=self.height)
            choice_surf = fitted_choice_font.render(display_text, True, text_color)
            if choice_surf.get_width() > avail_w:
                trunc = display_text
                while len(trunc) > 3 and fitted_choice_font.size(trunc + "...")[0] > avail_w:
                    trunc = trunc[:-1]
                choice_surf = fitted_choice_font.render(trunc + "...", True, text_color)
            txt_rect = choice_surf.get_rect(midleft=(btn_rect.x + text_left_off, btn_rect.centery))
            self.screen.blit(choice_surf, txt_rect)

        # Audio tick feedback when entering new hovered choice
        if current_hovered_index != self.last_hovered_index:
            if current_hovered_index != -1 and self.audio_manager:
                try:
                    self.audio_manager.play_sfx("click")
                except Exception:
                    pass
            self.last_hovered_index = current_hovered_index


QuizDialog = RPGQuizDialog

