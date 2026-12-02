import os
import unittest
from unittest.mock import MagicMock, patch

os.environ["SDL_VIDEODRIVER"] = "dummy"
os.environ["SDL_AUDIODRIVER"] = "dummy"

import pygame

pygame.init()
pygame.font.init()
screen = pygame.display.set_mode((1280, 720))

from core.font_manager import install_font_cache
install_font_cache()

from screens.main_menu import MainMenu
from screens.quarter1 import Quarter1
from screens.quarter2 import Quarter2
from screens.quarter3 import Quarter3
from screens.quarter4 import Quarter4


class TestWave4QuartersBugs(unittest.TestCase):
    def setUp(self):
        self.menu = MainMenu(screen, enable_camera=False)
        self.menu.selected_student = {"id": 1, "student_id": "S-1", "first_name": "Alex", "last_name": "Reyes"}
        self.menu.student_id = "S-1"

    def test_q1_space_state3_oldman_gated_default_map_and_retry_preserves_summative(self):
        q1 = Quarter1(screen, self.menu, "map1.txt", summative_num=2)
        q1.instruction_modal.hide()

        # 1. SPACE in quiz_state == 3 must advance to quiz_state == 0 and mark station answered
        q1.active_shape_id = 1
        q1.quiz_station_index = 1
        q1.quiz_state = 3
        with patch("db.save_system.save_student_progress"):
            q1.handle_event(pygame.event.Event(pygame.KEYDOWN, {"key": pygame.K_SPACE, "mod": 0}))
        self.assertEqual(q1.quiz_state, 0, "SPACE in Q1 quiz_state==3 must dismiss correct dialog!")
        self.assertTrue(q1.shape_npcs[1]["answered"])

        # 2. Clicking Old Man while quiz_state == 1 must NOT override active quiz
        q1.quiz_state = 1
        ox = int((q1.npc_oldman_x - q1.camera_x) * 1.5 + 16)
        oy = int((q1.npc_oldman_y - q1.camera_y) * 1.5 + 16)
        q1.trigger_click((ox, oy))
        self.assertEqual(q1.quiz_state, 1, "Clicking Old Man during active quiz must not overwrite quiz_state!")

        # 3. _create_default_map initializes quiz_stations safely
        del q1.quiz_stations
        q1._create_default_map()
        self.assertIsInstance(q1.quiz_stations, dict)

        # 4. complete_all_objectives_shortcut sets quiz_station_index = tot_st + 1 even for 6 questions
        q1.active_station_count = 6
        q1.quiz_state = 0
        q1.puzzle_active = False
        q1.complete_all_objectives_shortcut()
        self.assertEqual(q1.quiz_station_index, 7)

        # 5. Time's up Retry preserves summative_num == 2
        q1.time_up_dialog_active = True
        box_w, box_h = 700, 320
        box_x = (q1.width - box_w) // 2
        box_y = (q1.height - box_h) // 2
        retry_center = (box_x + 50 + 135, box_y + 225 + 26)
        q1.trigger_click(retry_center)
        self.assertIsNotNone(self.menu.quarter1)
        self.assertEqual(self.menu.quarter1.summative_num, 2)
        self.menu.quarter1.cleanup()

    def test_q2_space_state3_clears_stall_knight_uses_active_count_and_timer_pauses_on_modal(self):
        q2 = Quarter2(screen, self.menu, "map4.txt", summative_num=1)
        q2.instruction_modal.hide()

        # 1. SPACE in quiz_state == 3 must set station_npc_info[st]["cleared"] = True
        q2.quiz_station_index = 1
        q2.quiz_state = 3
        with patch("db.save_system.save_student_progress"):
            q2.handle_event(pygame.event.Event(pygame.KEYDOWN, {"key": pygame.K_SPACE, "mod": 0}))
        self.assertTrue(q2.station_npc_info[1].get("cleared", False))

        # 2. complete_all_objectives_shortcut sets cleared=True and quiz_station_index = tot_st + 1
        q2.active_station_count = 6
        q2.guardian_knight_state = 0
        q2.currency_puzzle_active = False
        q2.complete_all_objectives_shortcut()
        self.assertEqual(q2.quiz_station_index, 7)
        for s in q2.station_npc_info.values():
            self.assertTrue(s.get("cleared", False))

        # 3. Timer pauses while instruction_modal or victory_card is active
        q2.instruction_modal.is_visible = True
        q2.stage_time_remaining = 500.0
        q2.clock.tick()
        q2.update()
        self.assertEqual(q2.stage_time_remaining, 500.0)
        q2.instruction_modal.is_visible = False

        # 4. Time's up Retry preserves summative_num
        q2.summative_num = 2
        q2.time_up_dialog_active = True
        box_w, box_h = 700, 320
        box_x = (q2.width - box_w) // 2
        box_y = (q2.height - box_h) // 2
        q2.trigger_click((box_x + 50 + 135, box_y + 225 + 26))
        self.assertEqual(self.menu.quarter2.summative_num, 2)
        self.menu.quarter2.cleanup()

    def test_q3_identification_typing_letters_and_return_not_stolen_and_shortcut_marks_answered(self):
        q3 = Quarter3(screen, self.menu, "map7.txt", summative_num=3)
        q3.instruction_modal.hide()

        # 1. Identification question typing: P, E, I, SPACE, RETURN must NOT open pause/info/recenter!
        q3.quiz_questions = [{
            "question": "What is 1/2 in words?",
            "q_type": "identification",
            "correct": "one half",
            "choices": [],
        }]
        q3.quiz_state = 1
        q3.current_question_index = 0
        q3.ident_input_text = ""
        q3.pause_menu.is_paused = False
        q3.show_info = False

        for ch, key in [("p", pygame.K_p), ("i", pygame.K_i), ("e", pygame.K_e), (" ", pygame.K_SPACE), ("o", pygame.K_o)]:
            q3.handle_event(pygame.event.Event(pygame.KEYDOWN, {"key": key, "unicode": ch, "mod": 0}))
        self.assertFalse(q3.pause_menu.is_paused, "Typing 'p' in Q3 identification must NOT open pause menu!")
        self.assertFalse(q3.show_info, "Typing 'i' in Q3 identification must NOT toggle info overlay!")
        self.assertEqual(q3.ident_input_text, "pie o")

        # 2. complete_all_objectives_shortcut populates station_npcs answered & answered_stations & tot_st+1
        q3.active_station_count = 6
        q3.guardian_skeleton_state = 0
        q3.fraction_match_active = False
        q3.solar_array_puzzle_active = False
        q3.complete_all_objectives_shortcut()
        self.assertEqual(q3.quiz_station_index, 7)
        self.assertTrue(all(s.get("answered") for s in q3.station_npcs.values()))

        # 3. Time's up Retry preserves summative_num == 3
        q3.time_up_dialog_active = True
        box_w, box_h = 700, 320
        box_x = (q3.width - box_w) // 2
        box_y = (q3.height - box_h) // 2
        q3.trigger_click((box_x + 50 + 135, box_y + 225 + 26))
        self.assertEqual(self.menu.quarter3.summative_num, 3)
        self.menu.quarter3.cleanup()

    def test_q4_accepts_summative_num_portal_space_not_back_state3_marks_answered_and_raft_gated(self):
        # 1. Quarter4 accepts summative_num kwarg without TypeError
        q4 = Quarter4(screen, self.menu, "map12.txt", summative_num="remedial")
        q4.instruction_modal.hide()

        # 2. SPACE inside exit portal must NOT return "back" (which deletes Quarter4 & loses progress!)
        with patch.object(q4, "check_portal_teleport_on_hold", return_value=True):
            res = q4.handle_event(pygame.event.Event(pygame.KEYDOWN, {"key": pygame.K_SPACE, "mod": 0}))
        self.assertNotEqual(res, "back", "SPACE entering Q4 portal must return 'handled', not 'back'!")

        # 3. trigger_click in quiz_state == 3 adds quiz_station_index to answered_stations
        q4.quiz_station_index = 2
        q4.answered_stations.discard(2)
        q4.quiz_state = 3
        q4.correct_btn_rect = pygame.Rect(400, 400, 200, 50)
        with patch("db.save_system.save_student_progress"):
            q4.trigger_click(q4.correct_btn_rect.center)
        self.assertIn(2, q4.answered_stations)

        # 4. complete_all_objectives_shortcut Tier 1 on Map 12 must NOT prematurely set raft_state='ready_to_sail'
        q4.bromen_dialogue_state = 0
        q4.key_puzzle_active = False
        q4.emblem_puzzle_active = False
        q4.raft_state = "docked_west"
        q4.complete_all_objectives_shortcut()
        self.assertNotEqual(q4.raft_state, "ready_to_sail")

        # 5. Bromen click gated on quiz_state == 0
        q4.quiz_state = 1
        q4.bromen_dialogue_state = 0
        bx = int((q4.npc_bromen_x - q4.camera_x) * 1.5 + 16)
        by = int((q4.npc_bromen_y - q4.camera_y) * 1.5 + 16)
        q4.trigger_click((bx, by))
        self.assertEqual(q4.bromen_dialogue_state, 0, "Clicking Bromen behind active quiz must not open Bromen dialog!")

        q4.cleanup()


if __name__ == "__main__":
    unittest.main()
