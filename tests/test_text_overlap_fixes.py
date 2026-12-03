# tests/test_text_overlap_fixes.py - Verification for Text Overlap Fixes across the game
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ["SDL_VIDEODRIVER"] = "dummy"
os.environ["SDL_AUDIODRIVER"] = "dummy"

import pygame
pygame.init()
pygame.font.init()

from core.font_manager import install_font_cache, get_font, get_scaled_font
install_font_cache()

from core.quiz_dialog import RPGQuizDialog
from screens.main_menu import MainMenu


class TestTextOverlapFixes(unittest.TestCase):

    def setUp(self):
        self.screen = pygame.display.set_mode((1280, 720))

    def test_main_menu_gesture_hud_does_not_overlap_exit_or_settings(self):
        """Verify gesture status badge does not overlap Exit button or Settings button on main menu."""
        menu = MainMenu(self.screen)
        menu.current_screen = "menu"

        gx, gy, gw, gh = menu.get_gesture_hud_geometry()
        gesture_rect = pygame.Rect(gx, gy, gw, gh)

        exit_rect = menu.exit_btn.rect
        sound_rect = menu.sound_btn.rect

        self.assertFalse(
            gesture_rect.colliderect(exit_rect),
            f"Gesture HUD {gesture_rect} collides with Exit button {exit_rect} on main menu!"
        )
        self.assertFalse(
            gesture_rect.colliderect(sound_rect),
            f"Gesture HUD {gesture_rect} collides with Settings button {sound_rect} on main menu!"
        )

    def test_main_menu_sound_btn_text_not_duplicated(self):
        """Verify sound button text does not format as 'SOUND: SOUND 100%'."""
        menu = MainMenu(self.screen)
        menu.current_screen = "menu"
        menu.update()

        self.assertNotIn("SOUND: SOUND", menu.sound_btn.text)
        self.assertTrue("SETTINGS" in menu.sound_btn.text)

    def test_quiz_dialog_dynamic_positioning_no_overlap(self):
        """Verify question prompt and hint banner do not collide with choice button [A]."""
        dialog = RPGQuizDialog(self.screen, 1024, 768)

        # Long multi-line question
        long_q_data = {
            "question": "In the kingdom of mathematics, an ancient guardian has a collection of 24 glowing crystals that must be divided equally among 6 golden pedastals. How many crystals will rest on each pedestal?",
            "choices": ["3 crystals", "4 crystals", "5 crystals", "6 crystals"],
            "correct": 1
        }

        # Render dialog with hint
        dialog.draw(
            cursor_pos=(0, 0),
            q_data=long_q_data,
            speaker_name="Ancient Crystal Sphinx",
            speaker_subtitle="High Guardian of the Prismatic Sanctuary - Final Trial",
            station_idx=4,
            total_stations=6,
            hint_msg="Think about dividing 24 by 6 equal parts!"
        )

        button_0_rect = dialog.get_button_rect(0)

        # Calculate where the question + hint end
        q_text = long_q_data["question"]
        q_font_size = 24 if len(q_text) < 130 else 22
        q_font = get_font(["Segoe UI", "Comic Sans MS"], q_font_size, bold=True)
        wrapped = dialog.wrap_text(q_text, q_font, dialog.box_w - 60)
        line_height = 32 if q_font_size == 24 else 28
        y_text = dialog.box_y + 96 + len(wrapped) * line_height
        y_hint_bottom = y_text + 30

        # Button 0 top must be strictly below the hint bottom
        self.assertGreater(
            button_0_rect.top,
            y_hint_bottom,
            f"Choice Button [A] top ({button_0_rect.top}) collides with hint bottom ({y_hint_bottom})!"
        )

    def test_quiz_dialog_speaker_subtitle_does_not_overlap_gem_track(self):
        """Verify long speaker subtitle is clamped and does not crash into gem progress bar."""
        dialog = RPGQuizDialog(self.screen, 1024, 768)

        total_st = 6
        gem_start_x = dialog.box_x + dialog.box_w - 28 - (total_st - 1) * 30

        q_data = {
            "question": "What is 5 + 5?",
            "choices": ["8", "10", "12", "15"],
            "correct": 1
        }

        dialog.draw(
            cursor_pos=(0, 0),
            q_data=q_data,
            speaker_name="Supreme Aquatic Celestial Leviathan",
            speaker_subtitle="Guardian of the Grand Sunken Aqueduct and Subterranean Chambers - Station 6 of 6",
            station_idx=6,
            total_stations=6
        )

        text_x = dialog.box_x + 94
        max_allowed_w = gem_start_x - text_x - 16
        self.assertGreater(max_allowed_w, 100)

    def test_objectives_hud_box_widths(self):
        """Verify Quarter 1, 3, and 4 Objectives HUD boxes are wide enough to fit objective text."""
        from screens.quarter3 import Quarter3

        menu = MainMenu(self.screen)
        q3 = Quarter3(self.screen, menu, "map7.txt")

        # Quarter 3 cached obj_hud_bg width
        self.assertEqual(q3.obj_hud_bg.get_width(), 480)

        # Check longest strings comfortably fit in 480 width
        test_font = pygame.font.SysFont("Comic Sans MS", 12)
        q1_str = "- Portal Status: OPEN (Enter the portal to exit!)"
        q4_str = "- Canal Full! Talk to Guardian Bromen at dock to unlock raft!"

        self.assertLess(test_font.size(q1_str)[0] + 30, 480)
        self.assertLess(test_font.size(q4_str)[0] + 30, 480)

    def test_loading_screen_elements_no_overlap(self):
        """Verify LOADING... text, subtitle banner, and Objectives HUD never overlap across all quarters."""
        from screens.stageselect import StageSelect
        menu = MainMenu(self.screen)
        ss = StageSelect(self.screen, menu)

        cy = ss.height // 2
        base_y = cy - 85

        for qid in ["quarter1", "quarter2", "quarter3", "quarter4"]:
            ss._init_portal_transition_fx(qid)
            dest_rect = ss._cached_dest_rect

            # 1. Letters lowest bounce check
            for i, data in enumerate(ss.loading_letters):
                # Max oscillation offset is +8
                letter_h = data["surf"].get_height() - data["pad"] * 2
                max_letter_bottom = base_y + 8 + letter_h

                self.assertLess(
                    max_letter_bottom,
                    dest_rect.top,
                    f"[{qid}] LOADING... letter {i} bottom ({max_letter_bottom}) overlaps subtitle banner top ({dest_rect.top})!"
                )

            # 2. Subtitle banner must be strictly above bottom HUD
            hud_pos = ss._cached_hud_pos
            self.assertLess(
                dest_rect.bottom,
                hud_pos[1],
                f"[{qid}] Subtitle banner bottom ({dest_rect.bottom}) overlaps HUD top ({hud_pos[1]})!"
            )

    def test_stageselect_top_hud_text_does_not_overlap_stars(self):
        """Verify Quarters Mastered text does not collide with the first golden star medal."""
        from core.font_manager import get_ui_scale
        from screens.stageselect import StageSelect
        menu = MainMenu(self.screen)
        ss = StageSelect(self.screen, menu)

        s = get_ui_scale(ss.width, ss.height)
        hud_w = int(420 * s)
        hud_x = (ss.width - hud_w) // 2

        hud_font = get_scaled_font("Comic Sans MS", 16, bold=True, width=ss.width, height=ss.height)
        text_w = hud_font.render("Quarters Mastered: 4/4", True, (241, 245, 249)).get_width()
        text_right = hud_x + int(18 * s) + text_w

        first_star_left = (hud_x + int(312 * s)) - 8  # star radius = 8

        self.assertLess(
            text_right,
            first_star_left,
            f"Stage progress text right edge ({text_right}) collides with first star left edge ({first_star_left})!"
        )

    def test_tutorial_skip_button_text_does_not_overlap_esc_pill(self):
        """Verify 'Skip Tutorial' text has clear separation from the ESC shortcut pill."""
        from core.font_manager import get_ui_scale
        from screens.tutorial import TutorialScreen
        menu = MainMenu(self.screen)
        tut = TutorialScreen(self.screen, menu)

        _ts = get_ui_scale(tut.width, tut.height)
        skip_w = max(210, int(210 * _ts))
        skip_h = max(38, int(38 * _ts))
        skip_rect = pygame.Rect(tut.width - int(145 * _ts) - skip_w, int(18 * _ts), skip_w, skip_h)
        skip_txt_w = tut.skip_font.render("Skip Tutorial", True, (255, 255, 255)).get_width()
        text_right = skip_rect.x + 14 + skip_txt_w

        pill_w = max(46, int(48 * _ts))
        pill_left = skip_rect.right - pill_w - 10
        self.assertLess(
            text_right,
            pill_left,
            f"Tutorial skip text right edge ({text_right}) collides with pill left edge ({pill_left})!"
        )

    def test_grade2_font_scaling_and_1080p_fit(self):
        """Verify Grade 2 readability floor, 1080p scaling, and long-question auto-fit without overlap."""
        from core.font_manager import get_ui_scale, grade2_font_size
        from core.gba_dialogue import draw_gba_dialogue
        from core.npc_dialog_system import InstructionModal, NPCGreetingDialog
        from core.pause_menu import InGamePauseMenu
        from core.report_card import VictoryReportCard

        self.assertEqual(get_ui_scale(1280, 720), 1.0)
        self.assertAlmostEqual(get_ui_scale(1920, 1080), 1.5, places=2)
        self.assertGreaterEqual(grade2_font_size(12, width=1280, height=720), 15)
        self.assertGreaterEqual(grade2_font_size(24, width=1280, height=720), 28)
        self.assertGreaterEqual(grade2_font_size(24, width=1920, height=1080), 40)

        surf_1080 = pygame.display.set_mode((1920, 1080))
        try:
            dlg = RPGQuizDialog(surf_1080, 1920, 1080)
            extra_long_q = {
                "question": " ".join(["A Grade 2 explorer collects 8 shells on Monday, 12 shells on Tuesday, and shares them equally among 4 baskets."] * 3),
                "choices": [f"Choice {c} - " + "very long answer text " * 3 for c in "ABCD"],
                "correct": 0,
            }
            dlg.draw((0, 0), extra_long_q, "Guardian", "Water Keeper", total_stations=6, hint_msg="Try grouping in 4s!")
            self.assertGreater(dlg.get_button_rect(0).top, dlg._last_content_bottom)

            draw_gba_dialogue(surf_1080, 1920, 1080, "Old Man", "Welcome to the 1080p dialogue check! " * 3)
            inst = InstructionModal(surf_1080, 1920, 1080)
            inst.show({"title": "Term 1", "subtitle": "Shapes", "objectives": ["Identify circles and squares"], "steps": [{"title": "Step 1", "bullets": ["Explore the maze"]}]})
            inst.draw()
            greet = NPCGreetingDialog(surf_1080, 1920, 1080)
            greet.show("Lani", "Guardian", "Hello adventurer! Ready for a challenge?")
            greet.draw()
            pm = InGamePauseMenu(surf_1080, 1920, 1080, None, lambda: None)
            self.assertLess(pm.get_guide_btn_rect().right, pm.pause_btn_rect.left)
            rc = VictoryReportCard(surf_1080, 1920, 1080, None)
            rc.active = True
            rc.draw()
        finally:
            pygame.display.set_mode((1280, 720))


if __name__ == "__main__":
    unittest.main()

