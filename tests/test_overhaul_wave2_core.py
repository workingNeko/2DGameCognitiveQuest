import os
import tempfile
import threading
import unittest
from unittest.mock import MagicMock, patch

os.environ["SDL_VIDEODRIVER"] = "dummy"
import pygame

pygame.init()
pygame.font.init()
screen = pygame.display.set_mode((1280, 720))

from core.font_manager import install_font_cache, get_font
install_font_cache()

from core.update_manager import UpdateManager, UpdateState
from core.puzzles.jigsaw_puzzle import JigsawPuzzle
from core.puzzles.array_matrix_puzzle import ArrayMatrixPuzzle
from core.puzzles.lockbox_puzzle import LockboxPuzzle
from core.puzzles.puzzle_factory import PuzzleFactory
from core.state_machine import UIStateMachine, State, BaseState
from core.pathfinder_guide import QuestPathfinderGuide
from core.dynamic_quiz_manager import allocate_dynamic_stations
from core.hints import get_educational_hint
from core.npc_scripts import get_station_script, get_mentor_script
from core.dev_cheats import DevCheatManager
from core.quiz_dialog import RPGQuizDialog
from core.report_card import VictoryReportCard
from core.cursor_system import game_cursor, get_game_cursor
from core.minimap import MiniMap
from ui.button import Button
import core.settings_manager as settings_manager


class TestWave2CoreAndUIBugs(unittest.TestCase):
    def test_safe_font_cache_resets_mutated_alpha(self):
        f = get_font("Comic Sans MS", 20, bold=True)
        s1 = f.render("KEY COLLECTED WAVE2", True, (255, 215, 0))
        s1.set_alpha(0)
        s2 = f.render("KEY COLLECTED WAVE2", True, (255, 215, 0))
        self.assertEqual(s2.get_alpha(), 255)
        self.assertTrue(bool(s2.get_flags() & pygame.SRCALPHA), "Cached text must retain SRCALPHA transparency!")
        # Verify blitting onto a colored background preserves transparent corners (not a solid opaque box!)
        canvas = pygame.Surface((s2.get_width() + 4, s2.get_height() + 4))
        canvas.fill((0, 0, 255))
        canvas.blit(s2, (0, 0))
        self.assertEqual(canvas.get_at((0, 0))[:3], (0, 0, 255))

    def test_update_manager_fast_path_no_deadlock_and_path_sanitization(self):
        mgr = UpdateManager(local_version="2.5.3")
        mgr.latest_version = "2.5.4"
        mgr.installer_asset_name = "../../evil_traversal.exe"
        mgr.installer_download_url = "https://github.com/workingNeko/2DGameCognitiveQuest/releases/download/v2.5.4/evil.exe"

        tmp = tempfile.TemporaryDirectory()
        try:
            # Verify path sanitization and non-deadlocking fast-path callback
            fake_exe = os.path.join(tmp.name, "CognitiveMazeUpdates", "evil_traversal.exe")
            os.makedirs(os.path.dirname(fake_exe), exist_ok=True)
            with open(fake_exe, "wb") as f:
                f.write(b"MZ" + b"\x00" * 4096)

            callback_done = threading.Event()
            ready_seen = []

            def on_done(m):
                ready_seen.append(m.is_ready_to_install())
                callback_done.set()

            def runner():
                with patch("tempfile.gettempdir", return_value=tmp.name):
                    mgr.start_download(on_complete=on_done, auto_install=False)

            t = threading.Thread(target=runner, daemon=True)
            t.start()
            t.join(timeout=2.0)
            self.assertFalse(t.is_alive(), "start_download deadlocked when on_complete acquired self._lock!")
            self.assertTrue(callback_done.is_set())
            self.assertEqual(ready_seen, [True])
            self.assertTrue(os.path.realpath(mgr.installer_path).startswith(os.path.realpath(tmp.name)))

            # Verify elevated cmd script quoting handles spaces in Program Files cleanly
            script_path = UpdateManager._write_windows_auto_update_script(
                fake_exe, 1234, app_dir=r"C:\Program Files\Cognitive Maze",
                exe_path=r"C:\Program Files\Cognitive Maze\CognitiveMaze.exe",
                needs_elevation=True,
            )
            with open(script_path, "r", encoding="utf-8") as sf:
                content = sf.read()
            # Must not contain unescaped inner double quote splitting -Command "..." at /DIR="
            self.assertNotIn('/DIR="C:\\Program Files', content.split("powershell")[1].splitlines()[0])
        finally:
            tmp.cleanup()

    def test_jigsaw_and_base_puzzle_edge_cases_and_double_open(self):
        sm = UIStateMachine()
        # 1-row jigsaw and empty config puzzles must not crash
        jp = JigsawPuzzle(config={"rows": 1, "cols": 3}, state_machine=sm)
        self.assertEqual(len(jp.pieces), 3)
        jp.open()
        jp.open()  # Double open must not push twice
        jp.close()
        self.assertEqual(sm.current_state, State.Exploration)

        ap = ArrayMatrixPuzzle(config=None, state_machine=sm)
        self.assertGreater(len(ap.cells), 0)
        lp = LockboxPuzzle(config={}, state_machine=sm)
        self.assertGreater(len(lp.keys), 0)

    def test_puzzle_factory_none_type_and_copy(self):
        with self.assertRaises(ValueError):
            PuzzleFactory.create_puzzle({"type": None})

    def test_pathfinder_toggle_on_and_ragged_map_and_nonlinear_station(self):
        mock_q = MagicMock()
        mock_q.game_map = ["#####", "#GGG#", "#G#", "#####"]  # Ragged shorter row 2!
        mock_q.WALKABLE_TILES = {"G", "#"}
        mock_q.player_x = 32
        mock_q.player_y = 32
        mock_q.active_station_count = 3
        mock_q.quiz_station_index = 4  # Advanced past 3, yet station 1 is still unanswered!
        mock_q.quiz_stations = {1: (1, 1), 2: (2, 1), 3: (3, 1)}
        mock_q.answered_stations = {2, 3}
        mock_q.shape_npcs = None
        mock_q.station_npc_info = None
        mock_q.station_npcs = None

        with patch("core.pathfinder_guide.is_objective_finder_enabled", return_value=False):
            guide = QuestPathfinderGuide(mock_q)
            self.assertFalse(guide.active)

        with patch("core.pathfinder_guide.is_objective_finder_enabled", return_value=True):
            guide.update(0.016)
            self.assertTrue(guide.active, "QuestPathfinderGuide.active must become True when toggled ON mid-stage!")
            path = guide.find_walkable_path((1, 1), (3, 1))
            self.assertTrue(len(path) >= 2)
            target = guide.get_active_hierarchy_target()
            self.assertIsNotNone(target)
            self.assertEqual((target[0], target[1]), (1, 1))

    def test_dynamic_stations_handles_lists_string_keys_and_no_unreachable_fallback(self):
        # Two disconnected islands separated by walls
        game_map = [
            "WWWWWWWWW",
            "WGGWWGGGW",
            "WGGWWGGGW",
            "WWWWWWWWW",
        ]
        # 1 existing station on left island as list [1, 1] -> only 3 remaining tiles on left island
        res = allocate_dynamic_stations(game_map, [[1, 1]], 10, walkable_chars={"G"})
        for x, y in res:
            self.assertLessEqual(x, 2, f"Station {(x, y)} placed on unreachable right island!")

        # String keys dict must not crash with TypeError
        res_dict = allocate_dynamic_stations(game_map, {"1": [1, 1]}, 3, walkable_chars={"G"})
        self.assertGreaterEqual(len(res_dict), 2)

    def test_educational_hints_no_single_letter_hijack(self):
        h_perim = get_educational_hint("quarter2", "Find the perimeter of a 5 meter square")
        self.assertIn("perimeter", h_perim.lower())
        h_div = get_educational_hint("quarter3", "Divide six apples equally into 2 baskets")
        self.assertNotIn("multiplication", h_div.lower())

    def test_npc_scripts_braces_in_name_and_q2_challenge_field(self):
        st = get_station_script("quarter1", "map1.txt", 99, "{Alex}")
        self.assertIn("{Alex}", st["greeting"])
        mentor = get_mentor_script("quarter2", "map4.txt", "Ana")
        self.assertIsNotNone(mentor.get("challenge"))

    def test_dev_cheats_auto_answer_string_correct_and_unlock_all_cards(self):
        cheats = DevCheatManager.get_instance()
        mock_menu = MagicMock()
        mock_menu.current_screen = "quarter3"
        mock_menu.quarter3 = MagicMock()
        mock_menu.quarter3.quiz_state = 1
        mock_menu.quarter3.current_question_index = 0
        mock_menu.quarter3.quiz_questions = [{"question": "Name shape", "correct": "Circle", "q_type": "identification"}]
        mock_menu.quarter3.eliminated_choices = set()
        self.assertTrue(cheats.auto_answer_quiz(mock_menu))

        mock_menu.stage_select = MagicMock()
        mock_menu.stage_select.summative_modal_cards = [{"unlocked": False}]
        cheats.unlock_all(mock_menu)
        self.assertTrue(mock_menu.stage_select.summative_modal_cards[0]["unlocked"])

    def test_quiz_dialog_no_phantom_choices_for_2_options(self):
        qd = RPGQuizDialog(screen, 1280, 720)
        q_data = {"question": "Is 2+2=4?", "choices": ["True", "False"], "correct": 0}
        qd.draw((0, 0), q_data, "Sage", "Station 1")
        choice3_rect = qd.get_button_rect(2)
        self.assertIsNone(qd.get_clicked_choice(choice3_rect.center))

    def test_report_card_consumes_non_confirm_keys_when_active(self):
        rc = VictoryReportCard(screen, 1280, 720, MagicMock())
        rc.show(total_questions=5, correct_first_try=5, score=100)
        ev_p = pygame.event.Event(pygame.KEYDOWN, {"key": pygame.K_p, "mod": 0})
        self.assertTrue(rc.handle_event(ev_p))

    def test_button_ignores_right_click_and_scroll(self):
        fired = []
        btn = Button((10, 10, 100, 40), "Go", action=lambda: fired.append(True))
        btn.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, {"pos": (50, 25), "button": 3}))
        btn.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, {"pos": (50, 25), "button": 4}))
        self.assertEqual(fired, [])
        btn.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, {"pos": (50, 25), "button": 1}))
        self.assertEqual(fired, [True])

    def test_lazy_cursor_proxy_setattr_and_minimap_top_right_pill(self):
        orig = get_game_cursor().click_hold_time
        try:
            game_cursor.click_hold_time = 0.77
            self.assertAlmostEqual(get_game_cursor().click_hold_time, 0.77)
        finally:
            get_game_cursor().click_hold_time = orig

        mm = MiniMap(["GGG", "GGG"], screen_width=1280, screen_height=720, position="top_right")
        self.assertLess(mm.pill_y, 200)

    def test_state_machine_respects_custom_handler_flags(self):
        class FrozenExploration(BaseState):
            allows_movement = False
        sm = UIStateMachine()
        sm.register_state_handler(State.Exploration, FrozenExploration())
        self.assertFalse(sm.allows_movement())


if __name__ == "__main__":
    unittest.main()
