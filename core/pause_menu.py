# core/pause_menu.py - Universal In-Stage Pause System for Cognitive Quest
import pygame

class InGamePauseMenu:
    """
    Universal In-Stage Pause Menu component for Quarters 1-4.
    Provides:
    - On-screen pause button (compatible with gesture fist & mouse clicks).
    - Timer freezing while paused.
    - Interactive modal with Resume, Restart Level, Controls Guide, Audio Settings, and Return to Stage Select.
    - Built-in Controls Guide overlay.
    - Keyboard shortcut support (ESC, P).
    """

    def __init__(self, screen, width, height, main_menu, return_callback, restart_callback=None, state_machine=None):
        self.screen = screen
        self.width = width
        self.height = height
        self.main_menu = main_menu
        self.return_callback = return_callback
        self.restart_callback = restart_callback
        self.state_machine = state_machine
        self.is_paused = False
        self.showing_controls = False

        from .font_manager import get_ui_scale
        s = get_ui_scale(self.width, self.height)

        # Top-right Pause Button
        pause_font = self.get_font(15, bold=True)
        self.btn_w = max(int(122 * s), pause_font.size("PAUSE")[0] + int(28 * s))
        self.btn_h = max(int(38 * s), pause_font.get_height() + int(12 * s))
        self.btn_x = self.width - self.btn_w - int(20 * s)
        self.btn_y = int(18 * s)
        self.pause_btn_rect = pygame.Rect(self.btn_x, self.btn_y, self.btn_w, self.btn_h)
        self._ui_scale = s

        # Modal geometry
        self.modal_w = min(self.width - 40, int(540 * s))
        self.modal_h = min(self.height - 40, int(460 * s))
        self.modal_x = (self.width - self.modal_w) // 2
        self.modal_y = (self.height - self.modal_h) // 2

        btn_inner_w = self.modal_w - int(80 * s)
        btn_h = int(48 * s)
        btn_step = int(58 * s)
        btn_top = self.modal_y + int(78 * s)
        btn_x = self.modal_x + int(40 * s)
        self.resume_rect = pygame.Rect(btn_x, btn_top, btn_inner_w, btn_h)
        self.restart_rect = pygame.Rect(btn_x, btn_top + btn_step, btn_inner_w, btn_h)
        self.controls_rect = pygame.Rect(btn_x, btn_top + 2 * btn_step, btn_inner_w, btn_h)
        self.audio_rect = pygame.Rect(btn_x, btn_top + 3 * btn_step, btn_inner_w, btn_h)
        self.exit_rect = pygame.Rect(btn_x, btn_top + 4 * btn_step, btn_inner_w, btn_h)

        # Controls Guide Sub-modal geometry
        self.guide_w = min(self.width - 40, int(700 * s))
        self.guide_h = min(self.height - 32, int(520 * s))
        self.guide_x = (self.width - self.guide_w) // 2
        self.guide_y = (self.height - self.guide_h) // 2
        gb_w, gb_h = int(260 * s), int(48 * s)
        self.guide_back_rect = pygame.Rect(self.guide_x + (self.guide_w - gb_w) // 2, self.guide_y + self.guide_h - gb_h - int(16 * s), gb_w, gb_h)

    def get_guide_btn_rect(self):
        """Returns the [?] Guide button rect positioned safely left of the Pause button."""
        s = getattr(self, "_ui_scale", 1.0)
        gw = int(124 * s)
        return pygame.Rect(self.pause_btn_rect.left - gw - int(12 * s), self.pause_btn_rect.y, gw, self.pause_btn_rect.height)

    def update(self, dt=0.016):
        """Updates animation/state if needed."""
        pass

    def get_font(self, size, bold=False):
        from .font_manager import get_scaled_font
        return get_scaled_font("Comic Sans MS", size, bold=bold, width=self.width, height=self.height)

    def handle_event(self, event):
        """Processes keyboard toggle for pause (ESC or P)."""
        if event.type == pygame.KEYDOWN:
            if event.key in [pygame.K_ESCAPE, pygame.K_p]:
                if self.showing_controls:
                    self.showing_controls = False
                    return True
                self.toggle_pause()
                return True
        return False

    def _play_sfx(self, name):
        mgr = getattr(self.main_menu, 'audio_manager', None)
        if mgr is not None:
            try:
                mgr.play_sfx(name)
            except Exception:
                pass

    def toggle_pause(self):
        self.is_paused = not self.is_paused
        if not self.is_paused:
            self.showing_controls = False
        self._play_sfx("click")

    def open(self):
        """Opens the pause menu."""
        self.is_paused = True
        self.showing_controls = False
        return True

    def close(self):
        """Closes the pause menu."""
        self.is_paused = False
        self.showing_controls = False

    def is_hovering(self, pos):
        """Returns True if cursor is hovering over pause button or modal buttons."""
        if self.is_paused:
            return True
        if pos is None or not isinstance(pos, (tuple, list)) or len(pos) < 2 or not isinstance(pos[0], (int, float)):
            return False
        return self.pause_btn_rect.collidepoint(pos)

    def handle_click(self, pos):
        """Handles cursor or mouse clicks on pause button or modal."""
        if pos is None or not isinstance(pos, (tuple, list)) or len(pos) < 2 or not isinstance(pos[0], (int, float)):
            return self.is_paused

        # 1. Check Pause Button toggle (only when not paused)
        if not self.is_paused and self.pause_btn_rect.collidepoint(pos):
            self.toggle_pause()
            return True

        # 2. If Paused, intercept modal clicks
        if self.is_paused:
            if self.showing_controls:
                if self.guide_back_rect.collidepoint(pos):
                    self.showing_controls = False
                    self._play_sfx("click")
                return True

            if self.resume_rect.collidepoint(pos):
                self.is_paused = False
                self._play_sfx("click")
                return True

            elif self.restart_rect.collidepoint(pos):
                self.is_paused = False
                self._play_sfx("click")
                if callable(self.restart_callback):
                    self.restart_callback()
                return True

            elif self.controls_rect.collidepoint(pos):
                self.showing_controls = True
                self._play_sfx("click")
                return True

            elif self.audio_rect.collidepoint(pos):
                if hasattr(self.main_menu, 'open_audio_settings'):
                    self.main_menu.open_audio_settings()
                return True

            elif self.exit_rect.collidepoint(pos):
                self.is_paused = False
                self._play_sfx("click")
                if callable(self.return_callback):
                    try:
                        self.return_callback(completed=False)
                    except TypeError:
                        self.return_callback()
                return True

            # Intercept all clicks when paused so gameplay behind doesn't trigger
            return True

        return False

    def draw_button(self, cursor_pos=None):
        """Draws the on-screen pause button in the top corner."""
        if cursor_pos is None or not isinstance(cursor_pos, (tuple, list)) or len(cursor_pos) < 2 or not isinstance(cursor_pos[0], (int, float)):
            cursor_pos = (-1000, -1000)

        hov = self.pause_btn_rect.collidepoint(cursor_pos)
        bg = (51, 65, 85) if hov else (30, 41, 59)
        border = (255, 215, 0) if hov else (148, 163, 184)
        fg = (255, 215, 0) if hov else (241, 245, 249)

        pygame.draw.rect(self.screen, bg, self.pause_btn_rect, border_radius=8)
        pygame.draw.rect(self.screen, border, self.pause_btn_rect, 2, border_radius=8)

        font = self.get_font(15, bold=True)
        txt = font.render("PAUSE", True, fg)
        self.screen.blit(txt, txt.get_rect(center=self.pause_btn_rect.center))

    def draw_modal(self, cursor_pos=None):
        """Draws the pause modal overlay or controls guide overlay."""
        if not self.is_paused:
            return

        if cursor_pos is None or not isinstance(cursor_pos, (tuple, list)) or len(cursor_pos) < 2 or not isinstance(cursor_pos[0], (int, float)):
            cursor_pos = (-1000, -1000)

        # Semi-transparent overlay
        if not hasattr(self, '_dim_surf') or self._dim_surf is None or self._dim_surf.get_size() != (self.width, self.height):
            self._dim_surf = pygame.Surface((self.width, self.height), pygame.SRCALPHA)
            self._dim_surf.fill((0, 0, 0, 195))
        self.screen.blit(self._dim_surf, (0, 0))

        # Check if showing Controls Guide
        if self.showing_controls:
            self.draw_controls_guide(cursor_pos)
            return

        # Centered Dialog Box
        modal_rect = pygame.Rect(self.modal_x, self.modal_y, self.modal_w, self.modal_h)
        pygame.draw.rect(self.screen, (15, 23, 42), modal_rect, border_radius=16)
        pygame.draw.rect(self.screen, (255, 215, 0), modal_rect, 3, border_radius=16)

        # Title
        t_font = self.get_font(24, bold=True)
        btn_font = self.get_font(16, bold=True)

        s = getattr(self, "_ui_scale", 1.0)
        title = t_font.render("GAME PAUSED", True, (255, 215, 0))
        self.screen.blit(title, title.get_rect(center=(self.modal_x + self.modal_w // 2, self.modal_y + int(38 * s))))

        # 1. Resume Button (Green)
        r_hov = self.resume_rect.collidepoint(cursor_pos)
        r_bg = (34, 197, 94) if r_hov else (22, 163, 74)
        pygame.draw.rect(self.screen, r_bg, self.resume_rect, border_radius=10)
        pygame.draw.rect(self.screen, (134, 239, 172), self.resume_rect, 2, border_radius=10)
        r_txt = btn_font.render("Resume Game", True, (255, 255, 255))
        self.screen.blit(r_txt, r_txt.get_rect(center=self.resume_rect.center))

        # 2. Restart Level Button (Amber / Orange)
        res_hov = self.restart_rect.collidepoint(cursor_pos)
        res_bg = (234, 88, 12) if res_hov else (194, 65, 12)
        pygame.draw.rect(self.screen, res_bg, self.restart_rect, border_radius=10)
        pygame.draw.rect(self.screen, (253, 186, 116), self.restart_rect, 2, border_radius=10)
        res_txt = btn_font.render("Restart Level", True, (255, 255, 255))
        self.screen.blit(res_txt, res_txt.get_rect(center=self.restart_rect.center))

        # 3. Controls Guide Button (Indigo / Violet)
        c_hov = self.controls_rect.collidepoint(cursor_pos)
        c_bg = (99, 102, 241) if c_hov else (79, 70, 229)
        pygame.draw.rect(self.screen, c_bg, self.controls_rect, border_radius=10)
        pygame.draw.rect(self.screen, (199, 210, 254), self.controls_rect, 2, border_radius=10)
        c_txt = btn_font.render("Controls Guide", True, (255, 255, 255))
        self.screen.blit(c_txt, c_txt.get_rect(center=self.controls_rect.center))

        # 4. Audio Settings Button (Blue)
        s_hov = self.audio_rect.collidepoint(cursor_pos)
        s_bg = (59, 130, 246) if s_hov else (37, 99, 235)
        pygame.draw.rect(self.screen, s_bg, self.audio_rect, border_radius=10)
        pygame.draw.rect(self.screen, (191, 219, 254), self.audio_rect, 2, border_radius=10)
        s_txt = btn_font.render("Game & Audio Settings", True, (255, 255, 255))
        self.screen.blit(s_txt, s_txt.get_rect(center=self.audio_rect.center))

        # 5. Return to Stage Select Button (Red)
        e_hov = self.exit_rect.collidepoint(cursor_pos)
        e_bg = (239, 68, 68) if e_hov else (185, 28, 28)
        pygame.draw.rect(self.screen, e_bg, self.exit_rect, border_radius=10)
        pygame.draw.rect(self.screen, (254, 202, 202), self.exit_rect, 2, border_radius=10)
        e_txt = btn_font.render("Return to Stage Select", True, (255, 255, 255))
        self.screen.blit(e_txt, e_txt.get_rect(center=self.exit_rect.center))

        # Version watermark at bottom of pause modal
        from .version import APP_VERSION
        v_font = self.get_font(11)
        v_txt = v_font.render(f"Cognitive Quest v{APP_VERSION}", True, (100, 116, 139))
        self.screen.blit(v_txt, v_txt.get_rect(center=(self.modal_x + self.modal_w // 2, self.modal_y + self.modal_h - int(18 * s))))

    def draw_controls_guide(self, cursor_pos=None):
        """Renders the comprehensive controls guide overlay."""
        if cursor_pos is None or not isinstance(cursor_pos, (tuple, list)) or len(cursor_pos) < 2 or not isinstance(cursor_pos[0], (int, float)):
            cursor_pos = (-1000, -1000)

        card_rect = pygame.Rect(self.guide_x, self.guide_y, self.guide_w, self.guide_h)
        pygame.draw.rect(self.screen, (15, 23, 42), card_rect, border_radius=16)
        pygame.draw.rect(self.screen, (99, 102, 241), card_rect, 3, border_radius=16)

        t_font = self.get_font(22, bold=True)
        h_font = self.get_font(16, bold=True)
        b_font = self.get_font(14)

        title = t_font.render("CONTROLS GUIDE", True, (255, 215, 0))
        self.screen.blit(title, title.get_rect(center=(self.guide_x + self.guide_w // 2, self.guide_y + 32)))

        controls_data = [
            ("Open Hand Steering", "Position open hand in front of camera to steer player & guide cursor.", (100, 255, 150)),
            ("Closed Fist Action", "Close and hold fist (0.9s) over choices, NPCs, and portals to confirm / click.", (255, 215, 0)),
            ("Peace Sign Pause", "Show a peace sign (V-sign) to camera to pop up this Pause Menu anytime.", (34, 197, 94)),
            ("Speed Burst", "Move your hand further from center to accelerate into a sprint.", (147, 197, 253)),
        ]

        from .font_manager import wrap_multiline_text
        h_lh = h_font.get_linesize() + 2
        b_lh = b_font.get_linesize() + 2
        view_rect = pygame.Rect(self.guide_x + 20, self.guide_y + t_font.get_linesize() + 30, self.guide_w - 40, max(60, self.guide_back_rect.top - (self.guide_y + t_font.get_linesize() + 38)))
        prev_clip = self.screen.get_clip()
        self.screen.set_clip(view_rect)
        curr_y = view_rect.y
        for name, desc, col in controls_data:
            badge = h_font.render(name, True, col)
            self.screen.blit(badge, (self.guide_x + 30, curr_y))
            curr_y += h_lh

            desc_lines = wrap_multiline_text(desc, b_font, self.guide_w - 60)
            for dl in desc_lines:
                desc_surf = b_font.render(dl, True, (241, 245, 249))
                self.screen.blit(desc_surf, (self.guide_x + 30, curr_y))
                curr_y += b_lh
            curr_y += 10
        self.screen.set_clip(prev_clip)

        # Back Button
        b_hov = self.guide_back_rect.collidepoint(cursor_pos)
        b_bg = (79, 70, 229) if b_hov else (67, 56, 202)
        pygame.draw.rect(self.screen, b_bg, self.guide_back_rect, border_radius=10)
        pygame.draw.rect(self.screen, (199, 210, 254), self.guide_back_rect, 2, border_radius=10)
        b_txt = h_font.render("Back to Pause", True, (255, 255, 255))
        self.screen.blit(b_txt, b_txt.get_rect(center=self.guide_back_rect.center))

    def draw(self, cursor_pos=None):
        """Convenience method to draw pause button and/or modal."""
        self.draw_button(cursor_pos)
        if self.is_paused:
            self.draw_modal(cursor_pos)


PauseMenu = InGamePauseMenu

