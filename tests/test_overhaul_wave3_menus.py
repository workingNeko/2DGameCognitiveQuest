import os
import unittest
from unittest.mock import MagicMock, patch

os.environ["SDL_VIDEODRIVER"] = "dummy"
import pygame

pygame.init()
pygame.font.init()
screen = pygame.display.set_mode((1280, 720))

from core.font_manager import install_font_cache
install_font_cache()

from screens.main_menu import MainMenu
from screens.studentselect import StudentSelect
from screens.stageselect import StageSelect
from screens.leaderboard import LeaderboardScreen
from screens.tutorial import TutorialScreen
from screens.map_loader import MapLoader


class TestWave3MenusHubTutorialBugs(unittest.TestCase):
    def setUp(self):
        self.menu = MainMenu(screen, enable_camera=False)
        self.menu.selected_student = {"id": 1, "student_id": "S-1", "first_name": "Ana", "last_name": "Cruz"}
        self.menu.student_id = "S-1"

    def test_main_menu_f9_shortcut_does_not_crash_when_last_stage_select_data_none(self):
        self.menu.last_stage_select_data = None
        ev = pygame.event.Event(pygame.KEYDOWN, {"key": pygame.K_F9, "mod": 0})
        self.menu.handle_event(ev)
        self.assertIsInstance(self.menu.last_stage_select_data, dict)
        self.assertTrue(self.menu.last_stage_select_data.get("barriers_lifted"))

    def test_student_select_drag_scroll_does_not_open_modal_or_stick_dragging(self):
        ss = StudentSelect(screen, self.menu)
        ss.require_identity_confirm = True
        ss.students = [
            {"id": i, "student_id": f"S-{i}", "first_name": f"Kid{i}", "last_name": "Test", "gender": "male", "section": "A", "score": 0, "progress": 0}
            for i in range(1, 25)
        ]
        ss.apply_filter_and_sort()
        ss.show_confirm_modal = False

        # Press down inside list, drag vertically by 60px, release -> must scroll, NOT open confirm modal!
        ss.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, {"pos": (300, 300), "button": 1}))
        ss.handle_event(pygame.event.Event(pygame.MOUSEMOTION, {"pos": (300, 240), "rel": (0, -60), "buttons": (1, 0, 0)}))
        ss.handle_event(pygame.event.Event(pygame.MOUSEBUTTONUP, {"pos": (300, 240), "button": 1}))
        self.assertFalse(ss.show_confirm_modal, "Dragging student list must not open confirm modal!")
        self.assertFalse(ss.is_mouse_dragging)

        # Quick click (no drag) opens modal, and cancelling leaves is_mouse_dragging False
        ss.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, {"pos": (300, 200), "button": 1}))
        ss.handle_event(pygame.event.Event(pygame.MOUSEBUTTONUP, {"pos": (300, 200), "button": 1}))
        self.assertTrue(ss.show_confirm_modal)
        self.assertFalse(ss.is_mouse_dragging)

    def test_stageselect_term2_nudge_north_replay_knight_k_and_cache(self):
        from db.connect_db import db
        ss = StageSelect(screen, self.menu)

        # Term 2 portal is at south end (row 25) -> closing modal must nudge player NORTH (smaller y)
        ss.summative_modal_active = True
        ss.summative_modal_term = 2
        orig_y = 25 * 32
        ss.player_y = orig_y
        ss.close_summative_modal()
        self.assertLess(ss.player_y, orig_y, "Term 2 modal close must nudge player NORTH toward plaza!")

        # Knight dialogue completion clears 'K' obstacle (not '1')
        ss.npc_positions_data["K"] = [(25, 23)]
        ss.knight_dialogue_state = 1
        ss.knight_dialogue_index = len(ss.knight_dialogue_lines) - 1
        ss.dialogue_char_index = 9999.0
        with patch.object(ss, "is_quarter_completed", return_value=False), \
             patch("db.save_system.save_student_progress"):
            ss.advance_dialogue()
        self.assertEqual(ss.npc_positions_data.get("K"), [])

        # Replay from summative modal must be permitted even when term is completed
        ss.portal_transition_active = False
        with patch.object(ss, "is_quarter_completed", return_value=True), \
             patch("threading.Thread"):
            ss.enter_quarter("quarter1", summative_num=1, allow_replay=True)
        self.assertTrue(ss.portal_transition_active, "allow_replay=True must allow replaying completed term!")

        # is_quarter_completed per-frame caching: 20 calls in one frame hit db.get_available_summatives_for_term at most once
        ss._quarter_completion_cache = {}
        ss.frame_counter = 1
        with patch("db.save_system.load_student_progress", return_value={"completed_summatives": {"t1_s1": {"completed": True}}}), \
             patch("db.save_system.get_completed_quarters", return_value={}), \
             patch.object(db, "get_available_summatives_for_term", return_value=[1]) as mock_avail:
            for _ in range(20):
                self.assertTrue(ss.is_quarter_completed("quarter1"))
            self.assertLessEqual(mock_avail.call_count, 1)

        # Grand Finale active must block underlying back_button clicks
        ss.portal_transition_active = False
        ss.grand_finale_active = True
        res = ss.trigger_click(ss.back_button.center)
        self.assertNotEqual(res, "back")

    def test_leaderboard_term_accuracy_average_and_remedial_uncompleted_dict(self):
        with patch.object(LeaderboardScreen, "refresh_data"):
            lb = LeaderboardScreen(screen, self.menu)
        lb.leaderboard_data = [{
            "id": 1, "student_id": "S-1", "name": "Ana", "section": "A", "avatar_color": "#38bdf8",
            "quarters": {1: {"score": 100, "percentage": 100.0, "completed": True}, 2: None, 3: None, 4: {"score": 0, "percentage": 0.0, "completed": False}},
            "summatives": {
                "t1_s1": {"score": 100, "percentage": 100.0, "completed": True},
                "t1_s2": {"score": 60, "percentage": 60.0, "completed": True},
                "remedial": None,
            },
            "total_score": 160, "quarters_completed": 1, "average_percentage": 80.0,
        }]
        lb.active_tab = 1  # Term 1 tab
        lb.apply_filter()
        self.assertAlmostEqual(lb.filtered_data[0]["display_acc"], 80.0, places=1)
        self.assertEqual(lb.filtered_data[0]["display_score"], 160)

    def test_tutorial_idle_no_autodismiss_out_of_tries_unlocks_portal_and_esc_closes_quiz(self):
        tut = TutorialScreen(screen, self.menu)
        tut.intro_anim_active = False
        tut.demo_video_active = False
        tut.intro_dialog_open = True
        tut.hand_detected = False
        tut.mouse_steer_active = False
        orig_x = tut.player_x
        tut.update_player_movement()
        self.assertTrue(tut.intro_dialog_open, "Idle cursor without hand/mouse input must NOT dismiss Welcome Dialog!")
        self.assertEqual(tut.player_x, orig_x, "Idle hero must NOT walk on its own with no input!")

        # Out of tries (quiz_state == 4) dismissed via SPACE must unlock portal (phase = 4)
        tut.intro_dialog_open = False
        tut.phase = 3
        tut.quiz_state = 4
        tut.handle_event(pygame.event.Event(pygame.KEYDOWN, {"key": pygame.K_SPACE, "mod": 0}))
        self.assertEqual(tut.phase, 4)

        # ESC during active quiz (quiz_state == 1) must close quiz, not open Pause Menu
        tut.quiz_state = 1
        tut.pause_menu.is_paused = False
        tut.handle_event(pygame.event.Event(pygame.KEYDOWN, {"key": pygame.K_ESCAPE, "mod": 0}))
        self.assertEqual(tut.quiz_state, 0)
        self.assertFalse(tut.pause_menu.is_paused)

        # Unmodified O must NOT skip straight to phase 4
        tut.phase = 1
        tut.quiz_state = 0
        tut.handle_event(pygame.event.Event(pygame.KEYDOWN, {"key": pygame.K_o, "mod": 0}))
        self.assertEqual(tut.phase, 1)

    def test_map_loader_q4_statues_preserved_and_failed_load_resets_state(self):
        ml = MapLoader()
        self.assertTrue(ml.load_map("Quarter4Maps/map10.txt"))
        self.assertNotIn("S", ml.npc_positions, "Quarter 4 'S' statue tiles must NOT be misclassified as Skeleton NPCs!")
        replaced = ml.replace_npc_markers_with_walkable_tiles()
        self.assertTrue(any("S" in row for row in replaced), "Quarter 4 statue 'S' tiles must remain in render_map!")

        # Failed reload must clear stale map state
        self.assertFalse(ml.load_map("definitely_nonexistent_map_999.txt"))
        self.assertEqual(ml.game_map, [])
        self.assertEqual(ml.rows, 0)


if __name__ == "__main__":
    unittest.main()
