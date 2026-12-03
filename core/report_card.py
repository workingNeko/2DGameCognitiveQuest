# core/report_card.py - Universal 3-Star Victory Report Card for Cognitive Quest
import pygame
import math
import random
from .vector_icons import draw_vector_star, draw_vector_replay, draw_vector_arrow

_CELEB_PARTICLE_CACHE = {}


class CelebrationParticleSystem:
    """Lightweight particle system for star sparkles and celebration bursts."""
    def __init__(self):
        self.particles = []

    def spawn_burst(self, x, y, count=25, colors=None):
        if colors is None:
            colors = [
                (255, 215, 0),   # Gold
                (255, 255, 255), # White sparkle
                (245, 158, 11),  # Amber
                (59, 130, 246),  # Blue
                (34, 197, 94),   # Green
                (236, 72, 153)   # Pink
            ]
        for _ in range(count):
            angle = random.uniform(0, 2 * math.pi)
            speed = random.uniform(2.0, 7.5)
            self.particles.append({
                "x": float(x),
                "y": float(y),
                "vx": math.cos(angle) * speed,
                "vy": math.sin(angle) * speed - random.uniform(1.0, 3.0),
                "gravity": 0.15,
                "size": random.uniform(4.0, 8.0),
                "color": random.choice(colors),
                "life": 1.0,
                "decay": random.uniform(0.012, 0.024),
                "shape": random.choice(["star", "circle", "sparkle"])
            })

    def update(self, dt=0.016):
        alive = []
        for p in self.particles:
            p["x"] += p["vx"]
            p["y"] += p["vy"]
            p["vy"] += p["gravity"]
            p["life"] -= p["decay"]
            if p["life"] > 0:
                alive.append(p)
        self.particles = alive

    def draw(self, screen):
        has_disp = pygame.display.get_surface() is not None
        for p in self.particles:
            alpha = max(0, min(255, int(p["life"] * 255)))
            if alpha <= 4:
                continue
            size = max(1, int(p["size"] * p["life"]))
            px, py = int(p["x"]), int(p["y"])
            alpha_q = max(1, min(16, (alpha + 8) // 16))
            a_val = min(255, alpha_q * 16)
            c_rgb = tuple(p["color"][:3])
            shape = p["shape"]
            key = (shape, c_rgb, size, alpha_q, has_disp)
            s = _CELEB_PARTICLE_CACHE.get(key)
            if s is None:
                if shape == "circle":
                    s = pygame.Surface((size * 2, size * 2), pygame.SRCALPHA)
                    pygame.draw.circle(s, (*c_rgb, a_val), (size, size), size)
                elif shape == "star":
                    s = pygame.Surface((size * 4, size * 4), pygame.SRCALPHA)
                    c = size * 2
                    col = (*c_rgb, a_val)
                    pygame.draw.line(s, col, (c - size * 2, c), (c + size * 2, c), max(1, size // 2))
                    pygame.draw.line(s, col, (c, c - size * 2), (c, c + size * 2), max(1, size // 2))
                else:
                    s = pygame.Surface((size * 2, size * 2), pygame.SRCALPHA)
                    s.fill((*c_rgb, a_val))
                if has_disp:
                    try:
                        s = s.convert_alpha()
                    except Exception:
                        pass
                if len(_CELEB_PARTICLE_CACHE) > 512:
                    _CELEB_PARTICLE_CACHE.pop(next(iter(_CELEB_PARTICLE_CACHE)))
                _CELEB_PARTICLE_CACHE[key] = s
            half = s.get_width() // 2
            screen.blit(s, (px - half, py - half))


class VictoryReportCard:
    """
    Pedagogical 3-Star Victory Report Card Modal.
    Displays:
    - Stage Clear celebration title with star chime and victory fanfare
    - 3 Animated Stars rating based on accuracy
    - Score and accuracy percentage
    - Replay Stage and Return to Hub interactive buttons
    """
    def __init__(self, screen, width, height, main_menu, quarter_id="quarter1",
                 replay_callback=None, continue_callback=None):
        self.screen = screen
        self.width = width
        self.height = height
        self.main_menu = main_menu
        self.quarter_id = quarter_id
        self.replay_callback = replay_callback
        self.continue_callback = continue_callback

        self.active = False
        self.particles = CelebrationParticleSystem()
        self.elapsed = 0.0

        # Stats
        self.total_questions = 5
        self.correct_first_try = 5
        self.score = 100
        self.percentage = 100.0
        self.stars_earned = 3
        self.stage_title = "STAGE CLEAR!"

        # Star animation triggers
        self.star_anim_timers = [0.0, 0.0, 0.0]
        self.star_sound_played = [False, False, False]
        self.fanfare_played = False

        from .font_manager import get_ui_scale
        self._layout_rects()

    def _layout_rects(self):
        from .font_manager import get_ui_scale
        s = get_ui_scale(self.width, self.height)
        self._ui_scale = s

        # Card geometry
        self.card_w = min(self.width - 40, int(720 * s))
        self.card_h = min(self.height - 30, int(540 * s))
        self.card_x = (self.width - self.card_w) // 2
        self.card_y = (self.height - self.card_h) // 2

        # Buttons
        btn_w = int(280 * s)
        btn_h = int(52 * s)
        btn_y = self.card_y + self.card_h - int(76 * s)
        margin_x = int(48 * s)
        self.replay_rect = pygame.Rect(self.card_x + margin_x, btn_y, btn_w, btn_h)
        self.continue_rect = pygame.Rect(self.card_x + self.card_w - btn_w - margin_x, btn_y, btn_w, btn_h)

    def get_font(self, size, bold=False):
        from .font_manager import get_scaled_font
        return get_scaled_font("Comic Sans MS", size, bold=bold, width=self.width, height=self.height)

    def _play_sfx(self, name):
        mgr = getattr(self.main_menu, 'audio_manager', None)
        if mgr is not None:
            try:
                mgr.play_sfx(name)
            except Exception:
                pass

    def show(self, total_questions=5, correct_first_try=5, score=None, stage_title=None):
        """Activates and initializes the victory report card."""
        self.active = True
        self.elapsed = 0.0
        self.width = self.screen.get_width()
        self.height = self.screen.get_height()
        self._layout_rects()
        self.no_cloud_questions = (total_questions <= 0)
        if self.no_cloud_questions:
            self.total_questions = 0
            self.correct_first_try = 0
            self.percentage = 100.0
            self.score = 100 if score is None else score
            self.stars_earned = 3
        else:
            self.total_questions = total_questions
            self.correct_first_try = max(0, min(correct_first_try, self.total_questions))
            self.percentage = (self.correct_first_try / float(self.total_questions)) * 100.0

            if score is not None:
                self.score = score
            else:
                self.score = int(round(self.percentage))

            # Star calculation:
            # 3 Stars: >= 80%
            # 2 Stars: >= 60%
            # 1 Star:  < 60%  (Effort reward)
            if self.percentage >= 80.0:
                self.stars_earned = 3
            elif self.percentage >= 60.0:
                self.stars_earned = 2
            else:
                self.stars_earned = 1

        if stage_title:
            self.stage_title = stage_title
        else:
            q_names = {
                "quarter1": "Term 1: Geometry Forest",
                "quarter2": "Term 2: Barangay Kalye",
                "quarter3": "Term 3: Monetary Desert",
                "quarter4": "Remedial Stage: Water Temple"
            }
            self.stage_title = q_names.get(self.quarter_id, "STAGE CLEAR!")

        self.star_sound_played = [False, False, False]
        self.fanfare_played = False

        # Spawn initial fireworks
        self.particles.spawn_burst(self.width // 2, self.card_y + 120, count=40)

        # Play victory sound
        self._play_sfx("victory_fanfare")
        self.fanfare_played = True

    def update(self, dt=0.016):
        if not self.active:
            return
        self.elapsed += dt
        self.particles.update(dt)

        # Staggered star reveal sound
        star_delay = 0.35
        for i in range(self.stars_earned):
            trigger_time = 0.3 + (i * star_delay)
            if self.elapsed >= trigger_time and not self.star_sound_played[i]:
                self.star_sound_played[i] = True
                self._play_sfx("star_chime")
                # Spawn star burst at star location
                star_cx = self.card_x + self.card_w // 2 + (i - 1) * 110
                star_cy = self.card_y + 135
                self.particles.spawn_burst(star_cx, star_cy, count=15, colors=[(255, 215, 0), (255, 255, 255)])

    def _draw_star(self, surface, center_x, center_y, radius, filled=True, scale=1.0):
        """Draws a crisp geometric 5-point star."""
        points = []
        outer_r = radius * scale
        inner_r = outer_r * 0.42
        angle_offset = -math.pi / 2  # Point straight up

        for i in range(10):
            r = outer_r if i % 2 == 0 else inner_r
            angle = angle_offset + (i * math.pi / 5)
            x = center_x + r * math.cos(angle)
            y = center_y + r * math.sin(angle)
            points.append((x, y))

        if filled:
            # Golden star fill with bright rim
            pygame.draw.polygon(surface, (255, 215, 0), points)
            pygame.draw.polygon(surface, (255, 250, 200), points, 2)
        else:
            # Muted unfilled star outline
            pygame.draw.polygon(surface, (51, 65, 85), points)
            pygame.draw.polygon(surface, (100, 116, 139), points, 2)

    def draw(self, cursor_pos=None):
        if not self.active:
            return

        if cursor_pos is None or not isinstance(cursor_pos, (tuple, list)) or len(cursor_pos) < 2 or not isinstance(cursor_pos[0], (int, float)):
            cursor_pos = (-1000, -1000)

        # Dimmed backdrop
        if not hasattr(self, '_dim_surf') or self._dim_surf is None or self._dim_surf.get_size() != (self.width, self.height):
            self._dim_surf = pygame.Surface((self.width, self.height), pygame.SRCALPHA)
            self._dim_surf.fill((0, 0, 0, 205))
        self.screen.blit(self._dim_surf, (0, 0))

        # Main Card Panel
        card_rect = pygame.Rect(self.card_x, self.card_y, self.card_w, self.card_h)
        pygame.draw.rect(self.screen, (15, 23, 42), card_rect, border_radius=20)
        pygame.draw.rect(self.screen, (255, 215, 0), card_rect, 3, border_radius=20)

        # Title
        t_font = self.get_font(24, bold=True)
        s_font = self.get_font(15, bold=True)
        h_font = self.get_font(18, bold=True)
        b_font = self.get_font(15)

        s = getattr(self, "_ui_scale", 1.0)
        title_surf = t_font.render("VICTORY REPORT CARD", True, (255, 215, 0))
        self.screen.blit(title_surf, title_surf.get_rect(center=(self.card_x + self.card_w // 2, self.card_y + int(36 * s))))

        subtitle_surf = s_font.render(self.stage_title, True, (148, 163, 184))
        self.screen.blit(subtitle_surf, subtitle_surf.get_rect(center=(self.card_x + self.card_w // 2, self.card_y + int(70 * s))))

        # Draw the 3 Star Badges
        star_delay = 0.35
        for i in range(3):
            star_cx = self.card_x + self.card_w // 2 + (i - 1) * int(115 * s)
            star_cy = self.card_y + int(146 * s)
            earned = (i < self.stars_earned)

            # Pop-in scale animation
            scale = 1.0
            if earned:
                star_time = self.elapsed - (0.3 + i * star_delay)
                if star_time < 0:
                    earned = False  # Not popped in yet
                elif star_time < 0.2:
                    scale = 1.0 + math.sin((star_time / 0.2) * math.pi) * 0.35

            self._draw_star(self.screen, star_cx, star_cy, int(36 * s), filled=earned, scale=scale)

        # Mastery Badge
        if self.stars_earned == 3:
            badge_text = "OUTSTANDING MASTER!"
            badge_color = (255, 215, 0)
        elif self.stars_earned == 2:
            badge_text = "GREAT EFFORT - ALMOST PERFECT!"
            badge_color = (56, 189, 248)
        else:
            badge_text = "STAGE COMPLETE - KEEP PRACTICING!"
            badge_color = (251, 146, 60)

        badge_surf = h_font.render(badge_text, True, badge_color)
        badge_rect = badge_surf.get_rect(center=(self.card_x + self.card_w // 2, self.card_y + int(210 * s)))
        self.screen.blit(badge_surf, badge_rect)

        # Flank mastery badge with crisp vector stars corresponding to stars earned
        star_count = max(1, min(3, self.stars_earned))
        for s_i in range(star_count):
            offset_x = (s_i + 1) * 16
            draw_vector_star(self.screen, badge_rect.left - offset_x, badge_rect.centery, radius=6, color=badge_color)
            draw_vector_star(self.screen, badge_rect.right + offset_x, badge_rect.centery, radius=6, color=badge_color)

        s = getattr(self, "_ui_scale", 1.0)
        # Stats Card inside modal
        stat_x = self.card_x + int(44 * s)
        stat_y = self.card_y + int(242 * s)
        stat_w = self.card_w - int(88 * s)
        stat_h = max(int(144 * s), (self.replay_rect.top - stat_y - int(18 * s)))
        stat_box = pygame.Rect(stat_x, stat_y, stat_w, stat_h)
        pygame.draw.rect(self.screen, (30, 41, 59), stat_box, border_radius=12)
        pygame.draw.rect(self.screen, (51, 65, 85), stat_box, 1, border_radius=12)

        # Stat 1: Score
        score_lbl = b_font.render("Stage Score:", True, (148, 163, 184))
        score_val = h_font.render(f"{self.score} PTS", True, (255, 215, 0))
        self.screen.blit(score_lbl, (stat_box.x + 25, stat_box.y + int(18 * s)))
        self.screen.blit(score_val, (stat_box.x + stat_box.width - score_val.get_width() - 25, stat_box.y + int(16 * s)))

        # Stat 2: First-Try Accuracy (or Cloud Quiz Status when 0 cloud questions exist)
        row2_y = stat_box.y + int(56 * s)
        if getattr(self, 'no_cloud_questions', False):
            acc_lbl = b_font.render("Cloud Quiz:", True, (148, 163, 184))
            acc_val = h_font.render("No Cloud Questions Assigned", True, (56, 189, 248))
        else:
            acc_lbl = b_font.render("First-Try Accuracy:", True, (148, 163, 184))
            acc_val = h_font.render(f"{self.correct_first_try} / {self.total_questions} ({int(round(self.percentage))}%)", True, (34, 197, 94))
        self.screen.blit(acc_lbl, (stat_box.x + 25, row2_y))
        self.screen.blit(acc_val, (stat_box.x + stat_box.width - acc_val.get_width() - 25, row2_y - 2))

        # Stat 3: Pedagogical Encouragement Tip
        if getattr(self, 'no_cloud_questions', False):
            tip_msg = "No cloud quiz questions were set — stage trial completed!"
        elif self.percentage >= 80.0:
            tip_msg = "Outstanding mastery! You have unlocked the next challenges."
        elif self.percentage >= 60.0:
            tip_msg = "Good understanding! Try replaying to earn a perfect 3-star rating!"
        else:
            tip_msg = "Review the concepts and replay the stage to hone your skills!"

        from .font_manager import fit_font
        avail_tip_w = stat_box.width - 28
        tip_font = fit_font("Comic Sans MS", tip_msg, avail_tip_w, 15, min_size=12, width=self.width, height=self.height)
        tip_surf = tip_font.render(tip_msg, True, (203, 213, 225))
        self.screen.blit(tip_surf, tip_surf.get_rect(center=(stat_box.centerx, stat_box.y + stat_box.height - int(28 * s))))

        # 1. Replay Button with Vector Replay Arc Icon
        rep_hov = self.replay_rect.collidepoint(cursor_pos)
        rep_bg = (59, 130, 246) if rep_hov else (37, 99, 235)
        pygame.draw.rect(self.screen, rep_bg, self.replay_rect, border_radius=10)
        pygame.draw.rect(self.screen, (191, 219, 254), self.replay_rect, 2, border_radius=10)
        rep_txt = h_font.render("Replay Stage", True, (255, 255, 255))
        rep_content_w = rep_txt.get_width() + 20
        rep_start_x = self.replay_rect.centerx - rep_content_w // 2
        draw_vector_replay(self.screen, rep_start_x + 6, self.replay_rect.centery, radius=6, color=(255, 255, 255))
        self.screen.blit(rep_txt, (rep_start_x + 20, self.replay_rect.centery - rep_txt.get_height() // 2))

        # 2. Continue Button with Vector Arrow Icon
        con_hov = self.continue_rect.collidepoint(cursor_pos)
        con_bg = (34, 197, 94) if con_hov else (22, 163, 74)
        pygame.draw.rect(self.screen, con_bg, self.continue_rect, border_radius=10)
        pygame.draw.rect(self.screen, (134, 239, 172), self.continue_rect, 2, border_radius=10)
        con_txt = h_font.render("Continue to Hub", True, (255, 255, 255))
        con_content_w = con_txt.get_width() + 20
        con_start_x = self.continue_rect.centerx - con_content_w // 2
        self.screen.blit(con_txt, (con_start_x, self.continue_rect.centery - con_txt.get_height() // 2))
        draw_vector_arrow(self.screen, con_start_x + con_txt.get_width() + 10, self.continue_rect.centery, size=10, direction="right", color=(255, 255, 255))

        # Draw celebratory particles
        self.particles.draw(self.screen)

    def handle_click(self, pos):
        if not self.active:
            return None

        if pos is None or not isinstance(pos, (tuple, list)) or len(pos) < 2 or not isinstance(pos[0], (int, float)):
            return "handled"

        if self.replay_rect.collidepoint(pos):
            self.active = False
            self._play_sfx("click")
            if callable(self.replay_callback):
                self.replay_callback()
            return "replay"

        if self.continue_rect.collidepoint(pos):
            self.active = False
            self._play_sfx("click")
            if callable(self.continue_callback):
                self.continue_callback()
            return "continue"

        # Intercept clicks while victory card is shown
        return "handled"

    def handle_event(self, event):
        if not self.active:
            return False

        if event.type == pygame.KEYDOWN:
            if event.key in [pygame.K_SPACE, pygame.K_RETURN]:
                self.active = False
                if callable(self.continue_callback):
                    self.continue_callback()
                return True
            elif event.key == pygame.K_r:
                self.active = False
                if callable(self.replay_callback):
                    self.replay_callback()
                return True
            # Consume all other keys while Victory Report Card is active so gameplay/pause behind doesn't trigger
            return True
        return False


ReportCard = VictoryReportCard

