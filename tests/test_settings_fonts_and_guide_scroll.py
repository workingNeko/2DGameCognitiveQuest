import os
import sys
import unittest
import tempfile
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
os.environ.setdefault("MPLBACKEND", "Agg")

import pygame


class MockMainMenu:
    def __init__(self, screen):
        self.screen = screen
        self.cursor_pos = (900, 200)
        self.fist_start_time = 0
        self.CLICK_HOLD_TIME = 0.9
        self.current_gesture = "NONE"
        self.selected_student = {
            "first_name": "Maria",
            "last_name": "Santos",
            "username": "maria_s",
            "student_id": "S-2024-001",
        }
        self.current_screen = "stage_select"
        self.last_stage_select_data = None
        self.save_data = {}
        from core.audio_manager import audio_manager
        self.audio_manager = audio_manager


class TestSettingsFontsAndGuideScroll(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        pygame.font.init()
        cls.screen_720 = pygame.display.set_mode((1280, 720))

    def setUp(self):
        self._tmp_dir = tempfile.TemporaryDirectory()
        self._tmp_settings = os.path.join(self._tmp_dir.name, "audio_settings.json")
        self._patcher = patch("core.settings_manager._get_settings_path", return_value=self._tmp_settings)
        self._patcher.start()
        import core.settings_manager as sm
        import core.font_manager as fm
        sm._CACHED_SETTINGS = None
        sm.load_settings(force_reload=True)
        fm.clear_font_cache()

    def tearDown(self):
        import core.settings_manager as sm
        import core.font_manager as fm
        self._patcher.stop()
        sm._CACHED_SETTINGS = None
        sm.load_settings(force_reload=True)
        fm.clear_font_cache()
        self._tmp_dir.cleanup()

    def test_01_settings_font_preferences_persist_and_clear_cache(self):
        import core.settings_manager as sm
        import core.font_manager as fm

        self.assertEqual(sm.get_font_family(), "Comic Sans MS")
        self.assertEqual(sm.get_font_size_offset(), 0)

        gen0 = fm.get_font_generation()
        base_h = fm.get_font("Comic Sans MS", 16).get_height()
        tiny_base_h = fm.get_font("Arial", 9, bold=True).get_height()

        choices = sm.get_font_choices()
        seen = [sm.get_font_family()]
        for _ in range(len(choices) - 1):
            seen.append(sm.cycle_font_family(1))
        self.assertEqual(seen, choices)
        self.assertGreater(fm.get_font_generation(), gen0)

        sm.set_font_family("Verdana")
        sm.set_font_size_offset(0)
        tiny_base_h = fm.get_font("Arial", 9, bold=True).get_height()
        sm.set_font_size_offset(3)
        sm._CACHED_SETTINGS = None
        self.assertEqual(sm.get_font_family(), "Verdana")
        self.assertEqual(sm.get_font_size_offset(), 3)

        big_h = fm.get_font("Comic Sans MS", 16).get_height()
        self.assertGreater(big_h, base_h)
        # Tiny <=10pt badge numerals stay compact so minimap pins never overflow
        self.assertEqual(fm.get_font("Arial", 9, bold=True).get_height(), tiny_base_h)

        # Clamping checks
        self.assertEqual(sm.set_font_size_offset(99), sm.FONT_SIZE_OFFSET_MAX)
        self.assertEqual(sm.set_font_size_offset(-99), sm.FONT_SIZE_OFFSET_MIN)
        self.assertEqual(sm.set_font_family("UnknownFont"), "Comic Sans MS")
        print("G1_PASS")

    def test_02_main_menu_settings_font_controls_work(self):
        import core.settings_manager as sm
        from screens.main_menu import MainMenu

        mm = MainMenu(self.screen_720, enable_camera=False)
        mm.open_audio_settings()
        mm.draw_audio_popup()

        self.assertIsNotNone(getattr(mm, "font_next_rect", None))
        self.assertIsNotNone(getattr(mm, "font_plus_rect", None))

        start_gen = mm._font_gen
        mm.handle_popup_click(mm.font_next_rect.center)
        self.assertEqual(sm.get_font_family(), sm.FONT_CHOICES[1])
        self.assertGreater(mm._font_gen, start_gen)

        mm.handle_popup_click(mm.font_prev_rect.center)
        self.assertEqual(sm.get_font_family(), sm.FONT_CHOICES[0])

        mm.handle_popup_click(mm.font_plus_rect.center)
        self.assertEqual(sm.get_font_size_offset(), 1)
        mm.handle_popup_click(mm.font_minus_rect.center)
        self.assertEqual(sm.get_font_size_offset(), 0)

        mm.draw_audio_popup()
        mm.handle_popup_click(mm.audio_done_rect.center)
        self.assertIsNone(mm.popup_state)
        print("G2_PASS")

    def test_03_guide_scroll_up_and_down_quarters_1_to_4(self):
        from screens.quarter1 import Quarter1
        from screens.quarter2 import Quarter2
        from screens.quarter3 import Quarter3
        from screens.quarter4 import Quarter4

        mock_mm = MockMainMenu(self.screen_720)
        quarters = [
            Quarter1(self.screen_720, mock_mm, "map1.txt"),
            Quarter2(self.screen_720, mock_mm, "map4.txt"),
            Quarter3(self.screen_720, mock_mm, "map7.txt"),
            Quarter4(self.screen_720, mock_mm, "map10.txt"),
        ]

        long_guide = {
            "title": "TEST GUIDE SCROLLABILITY",
            "subtitle": "Verify scrolling down and scrolling back up works cleanly!",
            "theme": "forest",
            "objectives": [f"Objective {i}: Practice Grade 2 math puzzles thoroughly." for i in range(1, 8)],
            "steps": [
                {
                    "title": f"Step {i}: Explore and Solve",
                    "bullets": ["Move around with open hand.", "Hold fist 0.9s to confirm."],
                }
                for i in range(1, 6)
            ],
        }

        for q in quarters:
            q.instruction_modal.show(long_guide)
            q.instruction_modal.draw((10, 10))
            self.assertGreater(q.instruction_modal.max_scroll, 0, f"{type(q).__name__} guide should require scrolling")

            # 1. Mouse wheel down -> scroll_y increases
            wheel_dn = pygame.event.Event(pygame.MOUSEWHEEL, {"y": -2})
            q.handle_event(wheel_dn)
            self.assertGreater(q.instruction_modal.scroll_y, 0)
            mid_scroll = q.instruction_modal.scroll_y

            # 2. Mouse wheel UP -> scroll_y decreases cleanly back up!
            wheel_up = pygame.event.Event(pygame.MOUSEWHEEL, {"y": 2})
            q.handle_event(wheel_up)
            self.assertLess(q.instruction_modal.scroll_y, mid_scroll)
            self.assertEqual(q.instruction_modal.scroll_y, 0)

            # 3. Legacy button 5 (down) & button 4 (up)
            q.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, {"button": 5, "pos": (640, 360)}))
            self.assertGreater(q.instruction_modal.scroll_y, 0)
            q.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, {"button": 4, "pos": (640, 360)}))
            self.assertEqual(q.instruction_modal.scroll_y, 0)

            # 4. Keyboard Down / Up arrows
            q.handle_event(pygame.event.Event(pygame.KEYDOWN, {"key": pygame.K_DOWN}))
            self.assertGreater(q.instruction_modal.scroll_y, 0)
            q.handle_event(pygame.event.Event(pygame.KEYDOWN, {"key": pygame.K_UP}))
            self.assertEqual(q.instruction_modal.scroll_y, 0)

            # 5. Click visible Scroll Down / Scroll Up buttons (must NOT close modal!)
            q.instruction_modal.draw((10, 10))
            self.assertIsNotNone(q.instruction_modal._scroll_down_rect)
            self.assertIsNotNone(q.instruction_modal._scroll_up_rect)
            q.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, {"button": 1, "pos": q.instruction_modal._scroll_down_rect.center}))
            self.assertTrue(q.instruction_modal.is_visible)
            self.assertGreater(q.instruction_modal.scroll_y, 0)

            q.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, {"button": 1, "pos": q.instruction_modal._scroll_up_rect.center}))
            self.assertTrue(q.instruction_modal.is_visible)
            self.assertEqual(q.instruction_modal.scroll_y, 0)

            # 6. Scrollbar thumb drag down and back up
            q.instruction_modal.draw((10, 10))
            thumb = q.instruction_modal._scroll_thumb_rect
            q.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, {"button": 1, "pos": thumb.center}))
            q.handle_event(pygame.event.Event(pygame.MOUSEMOTION, {"pos": (thumb.centerx, thumb.centery + 90), "rel": (0, 90), "buttons": (1, 0, 0)}))
            q.handle_event(pygame.event.Event(pygame.MOUSEBUTTONUP, {"button": 1, "pos": (thumb.centerx, thumb.centery + 90)}))
            self.assertGreater(q.instruction_modal.scroll_y, 0)

            # 7. Fist-hold on Scroll Up button scrolls UP without closing modal
            import time as _t
            q.instruction_modal.draw((10, 10))
            q.instruction_modal._last_scroll_click_t = 0.0
            q.instruction_modal._last_fist_scroll_t = 0.0
            q.cursor_pos = q.instruction_modal._scroll_up_rect.center
            q.current_gesture = "FIST"
            q.fist_closed = True
            q.fist_start_time = _t.time() - 1.0
            before_fist_up = q.instruction_modal.scroll_y
            q.update()
            self.assertTrue(q.instruction_modal.is_visible)
            self.assertLess(q.instruction_modal.scroll_y, before_fist_up)
            q.current_gesture = "NONE"
            q.fist_closed = False
            q.update()

            # 7b. Camera fist-drag inside Guide viewport scrolls down & back up without closing modal
            q.instruction_modal.scroll_y = 0
            vp_center = q.instruction_modal._viewport_rect.center
            q.cursor_pos = vp_center
            q.current_gesture = "FIST"
            q.fist_closed = True
            q.fist_start_time = _t.time() - 0.1
            q.update()
            self.assertTrue(q.instruction_modal.is_visible)
            q.fist_start_time = _t.time() - 1.0  # even if fist duration passes 0.9s while dragging, must NOT dismiss
            q.cursor_pos = (vp_center[0], vp_center[1] - 80)
            q.update()
            self.assertTrue(q.instruction_modal.is_visible)
            self.assertGreater(q.instruction_modal.scroll_y, 0)
            q.cursor_pos = (vp_center[0], vp_center[1] + 20)
            q.update()
            self.assertTrue(q.instruction_modal.is_visible)
            self.assertEqual(q.instruction_modal.scroll_y, 0)
            q.current_gesture = "NONE"
            q.fist_closed = False
            q.update()

            # 8. Clicking CTA button closes cleanly
            btn_rect = q.instruction_modal.get_button_rect()
            q.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, {"button": 1, "pos": btn_rect.center}))
            self.assertFalse(q.instruction_modal.is_visible)

        print("G3_PASS")

    def test_04_font_variations_and_sizes_fit_without_overlap(self):
        import core.settings_manager as sm
        from screens.main_menu import MainMenu
        from screens.leaderboard import LeaderboardScreen
        from screens.studentselect import StudentSelect
        from screens.stageselect import StageSelect
        from core.quiz_dialog import RPGQuizDialog
        from core.pause_menu import InGamePauseMenu
        from core.report_card import VictoryReportCard

        # Widest bundled system font + maximum user font size adjustment
        sm.set_font_family("Verdana")
        sm.set_font_size_offset(3)

        for w, h in ((1280, 720), (1920, 1080)):
            surf = pygame.display.set_mode((w, h))
            mm = MainMenu(surf, enable_camera=False)
            mm.draw()
            mm.open_audio_settings()
            mm.draw_audio_popup()
            self.assertGreaterEqual(mm.audio_dialog_rect.top, 0)
            self.assertLessEqual(mm.audio_dialog_rect.bottom, h)
            self.assertTrue(mm.audio_dialog_rect.contains(mm.font_prev_rect))
            self.assertTrue(mm.audio_dialog_rect.contains(mm.font_plus_rect))
            self.assertTrue(mm.audio_dialog_rect.contains(mm.audio_done_rect))
            mm.popup_state = None

            lb = LeaderboardScreen(surf, mm)
            lb.draw()
            ss = StudentSelect(surf, mm)
            ss.draw()
            st = StageSelect(surf, mm)
            st.open_summative_modal(1)
            st.draw()
            self.assertGreaterEqual(st._summ_modal_frame_rect.top, 0)
            self.assertLessEqual(st._summ_modal_frame_rect.bottom, h)

            dlg = RPGQuizDialog(surf, w, h)
            dlg.draw(
                (w // 2, h // 2),
                {
                    "question": "Which coin or bill is worth twenty Philippine pesos?",
                    "choices": ["Twenty Pesos (20)", "Ten Pesos (10)", "Five Pesos (5)", "One Peso (1)"],
                    "correct_idx": 0,
                },
                "Mang Pedring",
                "Station 1 Guardian",
                hint_msg="Look closely at the number printed on the note!",
            )

            pm = InGamePauseMenu(surf, w, h, mm, lambda: None, lambda: None)
            pm.open()
            pm.showing_controls = True
            pm.draw(None)

            rc = VictoryReportCard(surf, w, h, mm, quarter_id="quarter1")
            rc.show(total_questions=5, correct_first_try=5, score=100, stage_title="TERM 1 COMPLETE!")
            rc.elapsed = 2.0
            rc.draw()
            card_rect = pygame.Rect(rc.card_x, rc.card_y, rc.card_w, rc.card_h)
            self.assertTrue(card_rect.contains(rc.replay_rect))
            self.assertTrue(card_rect.contains(rc.continue_rect))

        print("G4_PASS")

    def test_05_dynamic_custom_font_file_discovery_and_rendering(self):
        import shutil
        import core.settings_manager as sm
        import core.font_manager as fm
        from core.paths import get_asset_path

        pixel_src = get_asset_path("fonts", "Pixelfont.otf")
        self.assertTrue(os.path.isfile(pixel_src))

        with tempfile.TemporaryDirectory() as fonts_dir:
            custom_file = os.path.join(fonts_dir, "Classroom-Friendly.otf")
            shutil.copy2(pixel_src, custom_file)
            shutil.copy2(pixel_src, os.path.join(fonts_dir, "Pixelfont.otf"))

            with patch("core.settings_manager._get_custom_font_dirs", return_value=[fonts_dir]):
                choices = sm.get_font_choices()
                self.assertIn("Classroom Friendly", choices)
                self.assertNotIn("Pixelfont", choices)

                self.assertEqual(sm.set_font_family("Classroom Friendly"), "Classroom Friendly")
                self.assertEqual(sm.get_custom_font_path("Classroom Friendly"), custom_file)

                f1 = fm.get_font("Comic Sans MS", 18)
                f2 = pygame.font.SysFont("Segoe UI", 16)
                self.assertGreater(f1.render("Grade 2 Math", True, (255, 255, 255)).get_width(), 0)
                self.assertGreater(f2.render("Grade 2 Math", True, (255, 255, 255)).get_width(), 0)

                # Removing custom file gracefully falls back to Comic Sans MS
                os.remove(custom_file)
                fm.clear_font_cache()
                self.assertNotIn("Classroom Friendly", sm.get_font_choices())
                self.assertEqual(sm.get_font_family(), "Comic Sans MS")

        # Verify uppercase-only bundled custom fonts (e.g. Kids Magazine.ttf) render lowercase text visibly & fit bounds
        kids_src = get_asset_path("fonts", "Kids Magazine.ttf")
        if os.path.isfile(kids_src):
            self.assertIn("Kids Magazine", sm.get_font_choices())
            sm.set_font_family("Kids Magazine")
            sm.set_font_size_offset(sm.FONT_SIZE_OFFSET_MAX)
            kf = fm.get_font("Comic Sans MS", 20)
            self.assertEqual(kf.size("hello world"), kf.size("HELLO WORLD"))
            surf = kf.render("hello", True, (255, 255, 255))
            bbox = surf.get_bounding_rect()
            self.assertGreater(bbox.width, 0)
            self.assertGreater(bbox.height, 0)
            self.assertLessEqual(kf.size("Game & Sound Settings")[0], 320)
        print("G7_PASS")


if __name__ == "__main__":
    unittest.main()
