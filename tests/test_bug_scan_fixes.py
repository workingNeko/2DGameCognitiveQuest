import os
import sys
import io
import json
import tempfile
import time
import urllib.error
import unittest
from unittest.mock import MagicMock, patch

os.environ["SDL_VIDEODRIVER"] = "dummy"
os.environ["SDL_AUDIODRIVER"] = "dummy"

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pygame
pygame.init()
pygame.display.set_mode((1280, 720))


class TestBugScanFixes(unittest.TestCase):
    def test_sync_offline_fk_recovery_and_no_upgrade_duplicate(self):
        from db.connect_db import Database

        db = Database()
        with tempfile.TemporaryDirectory() as tmpdir:
            q_path = os.path.join(tmpdir, "pending_sync.json")
            item = {
                "_qid": "q1",
                "_rev": 1,
                "studentId": 10,
                "student_id": 10,
                "assessmentId": 1,
                "score": 80,
                "feedback": "Completed Term 1",
                "_student_code": "S-10",
            }
            with open(q_path, "w", encoding="utf-8") as f:
                json.dump([item], f)

            fk_err = urllib.error.HTTPError(
                "http://x", 400, "Bad Request", {}, io.BytesIO(b"violates foreign key constraint")
            )
            calls = []

            def fake_post(payload, timeout=5):
                calls.append(payload.get("studentId"))
                if payload.get("studentId") == 10:
                    raise fk_err
                return True

            with patch.object(db, "_pending_sync_path", return_value=q_path), \
                 patch.object(db, "_recover_pending_restores"), \
                 patch.object(db, "_resolve_updated_student_pk", return_value=99), \
                 patch.object(db, "_post_clean_game_result_direct", side_effect=fake_post):
                synced = db.sync_offline_results()

            self.assertEqual(synced, 1)
            self.assertEqual(calls, [10, 99])
            self.assertFalse(os.path.exists(q_path))

            # Now test retryable failure + concurrent in-place upgrade doesn't duplicate _qid
            with open(q_path, "w", encoding="utf-8") as f:
                json.dump([dict(item, _rev=1, score=70)], f)

            def fail_and_upgrade(payload, timeout=5):
                db.queue_offline_result(dict(item, score=95))
                return False

            with patch.object(db, "_pending_sync_path", return_value=q_path), \
                 patch.object(db, "_recover_pending_restores"), \
                 patch.object(db, "_post_clean_game_result_direct", side_effect=fail_and_upgrade):
                db.sync_offline_results()

            with open(q_path, "r", encoding="utf-8") as f:
                left = json.load(f)
            self.assertEqual(len(left), 1)
            self.assertEqual(left[0]["score"], 95)

    def test_save_key_normalization_and_apply_progress_restores_tutorial_and_keeps_npc_pos(self):
        from db import save_system

        fwd = "db/saves/TEST_NORM_KEY.json"
        bwd = "db\\saves\\TEST_NORM_KEY.json"
        with save_system._ASYNC_QUEUE_LOCK:
            save_system._PENDING_ASYNC_SAVES[fwd] = (1, {"student_id": "TEST_NORM_KEY"})
            save_system._PATH_GENERATIONS[fwd] = 1
        save_system._cancel_pending_async_save(bwd)
        with save_system._ASYNC_QUEUE_LOCK:
            self.assertNotIn(fwd, save_system._PENDING_ASYNC_SAVES)
            self.assertEqual(save_system._PATH_GENERATIONS.get(fwd), 2)

        mm = MagicMock()
        mm.screen = pygame.display.get_surface()
        mm.tutorial_completed = False
        q3 = MagicMock()
        q3.npc_skeleton_tile_x, q3.npc_skeleton_tile_y = 20, 15
        q3.npc_skeleton_x, q3.npc_skeleton_y = 640, 480
        q3.quiz_stations = {1: (2, 3), 2: (4, 5)}
        q3.quiz_station_index = 2
        mm.quarter3 = q3

        with patch("screens.quarter3.Quarter3", return_value=q3):
            save_system.apply_student_progress(mm, {
                "student_id": "S-1",
                "tutorial_completed": True,
                "current_screen": "quarter3",
                "quarter_data": {"map_name": "map7.txt", "quiz_station_index": 2, "player_x": 100, "player_y": 100},
            })

        self.assertTrue(mm.tutorial_completed)
        self.assertEqual((q3.npc_skeleton_tile_x, q3.npc_skeleton_tile_y), (20, 15))

    def test_state_machine_and_dev_cheats_safety(self):
        from core.state_machine import UIStateMachine, State
        from core.dev_cheats import DevCheatManager

        sm = UIStateMachine()
        sm.push(State.CognitivePuzzle)
        self.assertTrue(sm.is_world_paused())
        self.assertTrue(sm.should_dim_world())
        sm.pop()
        self.assertFalse(sm.is_world_paused())
        self.assertFalse(sm.should_dim_world())

        dc = DevCheatManager()
        with patch("pygame.display.get_surface", return_value=None):
            dc.show_toast(MagicMock(w=1280), "Toast")
        mm = MagicMock()
        mm.selected_student = {"student_id": "NONE_CHECK", "progress": 50}
        with patch("db.save_system.save_student_progress"):
            dc.reset_progress(mm)
        self.assertIsInstance(mm.selected_student["progress"], int)
        self.assertEqual(mm.selected_student["progress"], 0)

    def test_q3_early_fraction_match_and_q4_drag_pathfinder_cleanup_and_stageselect(self):
        from db.connect_db import Database
        from screens.quarter2 import Quarter2
        from screens.quarter3 import Quarter3
        from screens.quarter4 import Quarter4
        from screens.stageselect import StageSelect

        screen = pygame.display.get_surface()
        mm = MagicMock()
        mm.screen = screen
        mm.selected_student = {"first_name": "Hero"}
        mm.audio_manager = MagicMock()
        mm.dev_noclip = False

        mock_6 = [
            {"prompt": f"Q{i}", "optionA": "A", "optionB": "B", "optionC": "C", "optionD": "D", "correctAnswer": "A"}
            for i in range(1, 7)
        ]

        # Q3 early Fraction Match stays solved after final station
        with patch.object(Database, "get_questions", return_value=mock_6):
            q3 = Quarter3(screen, mm, map_name="map7.txt")
        q3.fraction_match_solved = True
        q3.answered_stations = set(q3.quiz_stations.keys())
        with patch.object(q3, "complete_fraction_match_trial") as mock_fin:
            q3.advance_station_progress()
            mock_fin.assert_called_once()
        q3.cleanup()
        self.assertIsNone(q3._fg_trees_surface)

        # Q2 cleanup
        q2 = Quarter2(screen, mm, map_name="map5.txt")
        q2.cleanup()
        self.assertIsNone(q2._fg_walls_surface)

        # Q4 unplaced piece starts drag without auto-placing via trigger_click + station_npcs sync + cleanup
        with patch.object(Database, "get_questions", return_value=mock_6):
            q4 = Quarter4(screen, mm, map_name="map10.txt")
        q4.instruction_modal.hide()
        q4._mark_station_answered(1)
        self.assertTrue(q4.station_npcs[1]["answered"])
        q4.init_key_puzzle()
        q4.key_puzzle_active = True
        q4.sync_ui_state()
        p0 = q4.key_puzzle_pieces[0]
        ev = pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=(p0["x"] + 5, p0["y"] + 5))
        q4.handle_event(ev)
        self.assertIs(q4.dragged_key, p0)
        self.assertFalse(p0["is_placed"])
        q4.cleanup()
        self.assertIsNone(q4._fg_trees_surface)

        # StageSelect modal fist cooldown & barriers_lifted Q4 portal access
        with patch("db.save_system.get_completed_quarters", return_value={}), \
             patch("db.save_system.load_student_progress", return_value=None):
            ss = StageSelect(screen, mm)
        ss.summative_modal_active = True
        ss.summative_modal_cooldown = 0.0
        ss.hand_detected = True
        ss.current_gesture = "FIST"
        ss.fist_start_time = time.time() - 1.0
        ss.CLICK_HOLD_TIME = 0.3
        with patch.object(ss, "handle_summative_modal_click") as mock_click:
            ss.update()
            ss.update_gesture(ss.cursor_pos, ss.fist_start_time, ss.CLICK_HOLD_TIME, "FIST")
            ss.update()
            self.assertEqual(mock_click.call_count, 1)

        ss.summative_modal_active = False
        ss.barriers_lifted = True
        ss.enter_quarter("quarter4")
        self.assertTrue(ss.portal_transition_active)


if __name__ == "__main__":
    unittest.main()
