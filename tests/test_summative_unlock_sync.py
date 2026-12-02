import os
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
pygame.init()
if pygame.display.get_surface() is None:
    pygame.display.set_mode((1280, 720))

from db.connect_db import db
from db import save_system
from screens.stageselect import StageSelect


class TestSummativeUnlockAndSyncIntegrity(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.saves_dir = os.path.join(self.tmpdir.name, "saves")
        os.makedirs(self.saves_dir, exist_ok=True)
        save_system.invalidate_save_cache()

        def _tmp_save_path(student_id):
            sid = save_system._extract_student_id(student_id)
            if not sid:
                return None
            return os.path.join(self.saves_dir, f"{sid}.json")

        self.save_patch = patch("db.save_system.get_save_path", side_effect=_tmp_save_path)
        self.save_patch.start()
        self.data_dir_patch = patch.object(db, "data_dir", self.tmpdir.name)
        self.data_dir_patch.start()

        self.screen = pygame.display.get_surface()
        self.main_menu = MagicMock()
        self.main_menu.screen = self.screen
        self.main_menu.student_id = "2026-999"
        self.main_menu.student_db_id = 172  # Pre-reset stale PK
        self.main_menu.selected_student = {
            "id": 172,
            "student_id": "2026-999",
            "first_name": "Test",
            "last_name": "Student",
            "score": 0,
            "progress": 0,
        }
        self.main_menu.current_screen = "stage_select"
        self.main_menu.tutorial_completed = True
        self.main_menu.cursor_pos = (640, 360)
        self.main_menu.current_gesture = "NO HAND"
        self.main_menu.fist_start_time = 0
        self.main_menu.CLICK_HOLD_TIME = 0.9
        self.main_menu.last_stage_select_data = None
        self.main_menu.autosave_manager = None
        self.main_menu.quarter1 = None
        self.main_menu.quarter2 = None
        self.main_menu.quarter3 = None
        self.main_menu.quarter4 = None
        self.main_menu.stage_select = None
        self.main_menu.student_select = None

    def tearDown(self):
        with save_system._ASYNC_QUEUE_LOCK:
            save_system._PENDING_ASYNC_SAVES.clear()
        save_system.invalidate_save_cache()
        self.data_dir_patch.stop()
        self.save_patch.stop()
        self.tmpdir.cleanup()

    def _run_sync(self):
        with patch.dict(os.environ, {"SDL_VIDEODRIVER": "windows"}):
            return save_system.sync_student_with_cloud(
                self.main_menu.student_id,
                student_db_id=self.main_menu.student_db_id,
                main_menu=self.main_menu,
            )

    def test_stale_pk_after_reset_does_not_wipe_summative1_across_terms(self):
        """Finishing Summative 1 in Term 1/2/3 must unlock Summative 2 even after Start Activity assigns a new DB PK."""
        for term in (1, 2, 3):
            with self.subTest(term=term):
                save_system._PENDING_ASYNC_SAVES.clear()
                save_system.invalidate_save_cache()
                self.main_menu.student_db_id = 172
                self.main_menu.selected_student["id"] = 172

                save_system.mark_quarter_completed(
                    self.main_menu,
                    f"quarter{term}",
                    score=100,
                    percentage=100.0,
                    total_questions=5,
                    summative_num=1,
                    correct_answers=5,
                )

                cloud_students = [{"id": 179, "studentId": "2026-999", "fullName": "Test Student"}]
                cloud_results = [
                    {
                        "id": 6000 + term,
                        "studentId": 179,  # New PK on Vercel; studentCode omitted by API
                        "assessmentId": 9 + term - 1,
                        "score": 100,
                        "totalQuestions": 5,
                        "correctAnswers": 5,
                        "percentage": 100.0,
                        "feedback": f"Completed Term {term} - 1st Summative. [SLOT:t{term}_s1]",
                        "createdAt": "2026-12-02T03:56:07.322Z",
                    }
                ]

                with patch.object(db, "_is_offline_fast_fail", return_value=False), \
                     patch.object(db, "_count_pending_sync", return_value=0), \
                     patch.object(db, "get_students", return_value=cloud_students), \
                     patch.object(db, "get_game_results", return_value=cloud_results), \
                     patch.object(db, "get_available_summatives_for_term", return_value=[1, 2]), \
                     patch.object(db, "get_questions", return_value=[{"id": i} for i in range(5)]):
                    self._run_sync()

                    self.assertEqual(self.main_menu.student_db_id, 179)
                    ss = StageSelect(self.screen, self.main_menu)
                    ss.open_summative_modal(term)
                    self.assertTrue(ss.summative_modal_cards[0]["completed"], f"Term {term} S1 must stay completed")
                    self.assertTrue(ss.summative_modal_cards[1]["unlocked"], f"Term {term} S2 must unlock after S1")

    def test_in_flight_upload_protects_newly_completed_summative1_from_sync_wipe(self):
        """If cloud sync ticks while background result upload is still in flight, local S1 completion must survive."""
        for term in (1, 2, 3):
            with self.subTest(term=term):
                save_system.mark_quarter_completed(
                    self.main_menu,
                    f"quarter{term}",
                    score=80,
                    percentage=80.0,
                    total_questions=5,
                    summative_num=1,
                    correct_answers=4,
                )
                with patch.object(db, "_is_offline_fast_fail", return_value=False), \
                     patch.object(db, "_count_pending_sync", return_value=0), \
                     patch.object(db, "_in_flight_uploads", 1, create=True), \
                     patch.object(db, "get_students", return_value=[{"id": 172, "studentId": "2026-999"}]), \
                     patch.object(db, "get_game_results", return_value=[]), \
                     patch.object(db, "get_available_summatives_for_term", return_value=[1, 2]), \
                     patch.object(db, "get_questions", return_value=[{"id": i} for i in range(5)]):
                    self._run_sync()

                    ss = StageSelect(self.screen, self.main_menu)
                    ss.open_summative_modal(term)
                    self.assertTrue(ss.summative_modal_cards[0]["completed"])
                    self.assertTrue(ss.summative_modal_cards[1]["unlocked"])

    def test_async_autosave_cannot_overwrite_completed_summative1(self):
        """A queued 30s periodic autosave from before stage finish must never clobber mark_quarter_completed."""
        save_system.save_student_progress(self.main_menu, async_flush=True)
        save_system.mark_quarter_completed(
            self.main_menu,
            "quarter1",
            score=100,
            percentage=100.0,
            total_questions=5,
            summative_num=1,
            correct_answers=5,
        )
        save_system.flush_pending_async_saves()

        data = save_system.load_student_progress("2026-999")
        self.assertTrue(data.get("completed_summatives", {}).get("t1_s1", {}).get("completed"))

    def test_cloud_sync_does_not_mark_partial_term_complete_when_s2_exists(self):
        """When only S1 is done and S2 exists, completed_quarters['quarter1']['completed'] must stay False."""
        cloud_students = [{"id": 179, "studentId": "2026-999", "fullName": "Test Student"}]
        cloud_results = [
            {
                "id": 6100,
                "studentId": 179,
                "assessmentId": 9,
                "score": 100,
                "totalQuestions": 5,
                "correctAnswers": 5,
                "percentage": 100.0,
                "feedback": "Completed Term 1 - 1st Summative. [SLOT:t1_s1]",
                "createdAt": "2026-12-02T03:56:07.322Z",
            }
        ]
        with patch.object(db, "_is_offline_fast_fail", return_value=False), \
             patch.object(db, "_count_pending_sync", return_value=0), \
             patch.object(db, "get_students", return_value=cloud_students), \
             patch.object(db, "get_game_results", return_value=cloud_results), \
             patch.object(db, "get_available_summatives_for_term", return_value=[1, 2]):
            self._run_sync()

        data = save_system.load_student_progress("2026-999")
        self.assertTrue(data["completed_summatives"]["t1_s1"]["completed"])
        self.assertFalse(data["completed_quarters"]["quarter1"]["completed"])

    def test_sync_retry_refreshes_stale_student_roster_cache(self):
        """Forced sync retry must bypass the 8s get_students() cache so newly rotated PKs resolve."""
        path = save_system.get_save_path("2026-999")
        save_system.atomic_save_json(path, {
            "student_id": "2026-999",
            "selected_student": {"id": 172, "student_id": "2026-999"},
            "completed_quarters": {"quarter1": {"completed": False, "score": 100}},
            "completed_summatives": {"t1_s1": {"completed": True, "score": 100, "timestamp": 1.0}},
        })
        new_results = [{"id": 6200, "studentId": 179, "assessmentId": 9, "score": 100, "totalQuestions": 5, "correctAnswers": 5, "percentage": 100.0, "feedback": "Completed Term 1 - 1st Summative. [SLOT:t1_s1]"}]
        with patch.object(db, "_is_offline_fast_fail", return_value=False), \
             patch.object(db, "_count_pending_sync", return_value=0), \
             patch.object(db, "get_students", side_effect=lambda force_refresh=False: [{"id": 179 if force_refresh else 172, "studentId": "2026-999"}]), \
             patch.object(db, "get_game_results", side_effect=lambda filter_reset=True, force_refresh=False: new_results if force_refresh else []), \
             patch.object(db, "get_available_summatives_for_term", return_value=[1, 2]):
            res = self._run_sync()

        self.assertEqual(res.get("action"), "updated")
        self.assertEqual(self.main_menu.student_db_id, 179)
        self.assertTrue(save_system.load_student_progress("2026-999")["completed_summatives"]["t1_s1"]["completed"])


if __name__ == "__main__":
    unittest.main()
