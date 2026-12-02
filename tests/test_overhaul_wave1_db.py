import importlib
import json
import os
import tempfile
import unittest
from unittest.mock import MagicMock, patch

connect_db_mod = importlib.import_module("db.connect_db")
Database = connect_db_mod.Database
infer_quarter_from_text = connect_db_mod.infer_quarter_from_text
parse_slot_key = connect_db_mod.parse_slot_key
map_cloud_questions = connect_db_mod.map_cloud_questions

import db.save_system as save_system


class TestWave1DatabaseAndSyncBugs(unittest.TestCase):
    def test_infer_quarter_and_parse_slot_for_term_summative_labels(self):
        self.assertEqual(infer_quarter_from_text("Term 1 - 1st Summative"), 1)
        self.assertEqual(infer_quarter_from_text("Completed Term 2 - 2nd Summative (Barrio)"), 2)
        self.assertEqual(infer_quarter_from_text("Cognitive Maze - Term 3 (1st Summative)"), 3)
        self.assertEqual(infer_quarter_from_text("Summative"), 4)
        self.assertEqual(infer_quarter_from_text("Summative Assessment"), 4)
        self.assertEqual(infer_quarter_from_text("Remedial"), 4)

        self.assertEqual(parse_slot_key("Term 1 - 2nd Summative"), ("t1_s2", "Term 1 - 2nd Summative", 1, 2))
        self.assertEqual(parse_slot_key("Term 2 - 1st Summative"), ("t2_s1", "Term 2 - 1st Summative", 2, 1))
        self.assertEqual(parse_slot_key("Remedial"), ("remedial", "Remedial", 4, 1))

    def test_map_cloud_questions_am_answer_not_misclassified_as_choice_a(self):
        raw = [{
            "id": 99,
            "prompt": "Morning time uses which abbreviation?",
            "optionA": "P.M.",
            "optionB": "A.M.",
            "optionC": "Noon",
            "optionD": "Midnight",
            "correctAnswer": "A.M.",
        }]
        mapped = map_cloud_questions(raw)
        self.assertEqual(len(mapped), 1)
        self.assertEqual(mapped[0]["correct"], 1)

    def test_get_save_path_blocks_path_traversal_and_none(self):
        saves_root = os.path.realpath("db/saves")
        trav_path = save_system.get_save_path("../pending_sync")
        self.assertTrue(os.path.realpath(trav_path).startswith(saves_root + os.sep))
        self.assertNotIn("..", os.path.basename(trav_path))
        self.assertIsNone(save_system.get_save_path(None))

    def test_load_student_progress_returns_deep_copy_and_check_save_exists_checks_bak(self):
        sid = "TEST_WAVE1_COPY_BAK"
        path = save_system.get_save_path(sid)
        bak = f"{path}.bak"
        try:
            data = {
                "student_id": sid,
                "tutorial_completed": True,
                "completed_quarters": {"quarter1": {"completed": True, "score": 80}},
            }
            save_system.atomic_save_json(path, data)
            first = save_system.load_student_progress(sid)
            first["completed_quarters"]["quarter1"]["score"] = 0
            second = save_system.load_student_progress(sid)
            self.assertEqual(second["completed_quarters"]["quarter1"]["score"], 80)

            # Remove main .json leaving intact .bak
            os.remove(path)
            save_system.invalidate_save_cache(sid)
            self.assertTrue(save_system.check_save_exists(sid))
        finally:
            for p in (path, bak):
                if p and os.path.exists(p):
                    os.remove(p)
            save_system.invalidate_save_cache(sid)

    def test_mark_quarter_completed_remedial_clears_missed_before_completion_and_preserves_best_correct(self):
        sid = "TEST_WAVE1_MARK_COMP"
        path = save_system.get_save_path(sid)
        bak = f"{path}.bak"
        mock_menu = MagicMock()
        mock_menu.student_id = sid
        mock_menu.selected_student = {"student_id": sid}
        mock_menu.student_select = None
        try:
            # First complete t1_s1 with 5/5 (100), then replay with 3/5 (60) -> correct_answers must stay 5
            save_system.mark_quarter_completed(
                mock_menu, "quarter1", score=100, percentage=100.0, total_questions=5,
                summative_num=1, correct_answers=5, missed_ids=[10, "20"],
            )
            save_system.mark_quarter_completed(
                mock_menu, "quarter1", score=60, percentage=60.0, total_questions=5,
                summative_num=1, correct_answers=3,
            )
            loaded = save_system.load_student_progress(sid)
            self.assertEqual(loaded["completed_summatives"]["t1_s1"]["score"], 100)
            self.assertEqual(loaded["completed_summatives"]["t1_s1"]["correct_answers"], 5)

            # Remediating all missed questions (mixed int/str IDs) must mark quarter4 completed=True
            save_system.mark_quarter_completed(
                mock_menu, "quarter4", score=100, percentage=100.0, total_questions=2,
                summative_num=1, correct_answers=2, remediated_ids=[10, "20"],
            )
            loaded_q4 = save_system.load_student_progress(sid)
            self.assertEqual(loaded_q4["missed_questions"], [])
            self.assertTrue(loaded_q4["completed_quarters"]["quarter4"]["completed"])
        finally:
            for p in (path, bak):
                if p and os.path.exists(p):
                    os.remove(p)
            save_system.invalidate_save_cache(sid)

    def test_delete_student_progress_does_not_hardcode_pk_9(self):
        sid = "TEST_WAVE1_NO_PK9"
        path = save_system.get_save_path(sid)
        bak = f"{path}.bak"
        try:
            with patch("threading.Thread"):
                save_system.delete_student_progress(student_id=sid, student_db_id=None, main_menu=None)
            loaded = save_system.load_student_progress(sid)
            self.assertIsNotNone(loaded)
            self.assertIsNone(loaded["selected_student"]["id"])
        finally:
            for p in (path, bak):
                if p and os.path.exists(p):
                    os.remove(p)
            save_system.invalidate_save_cache(sid)

    def test_sync_student_with_cloud_protects_pending_offline_queue_and_calls_setup_buttons(self):
        sid = "TEST_WAVE1_SYNC_GUARD"
        path = save_system.get_save_path(sid)
        bak = f"{path}.bak"
        try:
            save_system.atomic_save_json(path, {
                "student_id": sid,
                "completed_quarters": {"quarter1": {"completed": True, "score": 80}},
                "completed_summatives": {"t1_s1": {"completed": True, "score": 80}},
                "missed_questions": [55],
            })
            mock_db = MagicMock()
            mock_db._is_offline_fast_fail.return_value = False
            mock_db._count_pending_sync.return_value = 1
            mock_db._is_syncing_offline = True
            mock_db.get_game_results.return_value = []
            mock_db.get_students.return_value = [{"id": 500, "studentId": sid}]
            mock_db._same_student_id.side_effect = lambda a, b: str(a) == str(b)
            mock_db.normalize_quarter_number.side_effect = connect_db_mod.normalize_quarter_number
            mock_db.infer_quarter_from_text.side_effect = connect_db_mod.infer_quarter_from_text

            with patch.object(connect_db_mod, "db", mock_db):
                res = save_system.sync_student_with_cloud(sid, student_db_id=500)
            self.assertTrue(os.path.exists(path), "Local save must NOT be wiped while pending offline queue exists!")
            self.assertNotEqual(res.get("action"), "reset_all")

            # Now queue is empty and cloud genuinely wiped everything -> should wipe and call setup_buttons
            mock_db._count_pending_sync.return_value = 0
            mock_db._is_syncing_offline = False
            mock_menu = MagicMock()
            mock_menu.selected_student = {"score": 80, "progress": 33}
            with patch.object(connect_db_mod, "db", mock_db):
                res2 = save_system.sync_student_with_cloud(sid, student_db_id=500, main_menu=mock_menu)
            self.assertEqual(res2.get("action"), "reset_all")
            mock_menu.setup_buttons.assert_called_once()
        finally:
            for p in (path, bak):
                if p and os.path.exists(p):
                    os.remove(p)
            save_system.invalidate_save_cache(sid)

    def test_save_game_result_dedup_multiple_rows_and_distinct_slots(self):
        tmp = tempfile.TemporaryDirectory()
        try:
            temp_db = Database(data_dir=tmp.name, base_url="https://mock-vercel.test/api")
            temp_db._offline_until = 0.0
            # Two existing rows for t1_s1 (scores 60 and 80) -> replaying with score 70 must be skipped!
            existing = [
                {"studentId": 18, "assessmentId": 101, "score": 60, "feedback": "Completed Term 1 - 1st Summative [SLOT:t1_s1]"},
                {"studentId": 18, "assessmentId": 101, "score": 80, "feedback": "Completed Term 1 - 1st Summative [SLOT:t1_s1]"},
            ]
            with patch.dict(os.environ, {"LIVE_CLOUD_TEST": "1"}), \
                 patch.object(temp_db, "get_assessment_id", return_value=101), \
                 patch.object(temp_db, "get_game_results", return_value=existing), \
                 patch.object(temp_db, "_post_clean_game_result_direct", return_value=True) as mock_post:
                ok = temp_db.save_game_result(
                    18, 70, 5, 3, 70.0,
                    "Completed Term 1 - 1st Summative [SLOT:t1_s1]", "Grade 2",
                    quarter=1, summative=1,
                )
                self.assertTrue(ok)
                mock_post.assert_not_called()

                # Submitting t1_s2 with score 70 even if fallback assessmentId matches 101 must NOT be skipped!
                ok2 = temp_db.save_game_result(
                    18, 70, 5, 3, 70.0,
                    "Completed Term 1 - 2nd Summative [SLOT:t1_s2]", "Grade 2",
                    quarter=1, summative=2,
                )
                self.assertTrue(ok2)
                mock_post.assert_called_once()
        finally:
            tmp.cleanup()

    def test_sync_offline_results_resolves_summative_slot_and_preserves_inflight_upgrade(self):
        tmp = tempfile.TemporaryDirectory()
        try:
            temp_db = Database(data_dir=tmp.name)
            temp_db._offline_until = 0.0
            temp_db.queue_offline_result({
                "studentId": 18,
                "assessmentId": 1,
                "score": 60,
                "feedback": "Completed Term 1 - 2nd Summative [SLOT:t1_s2]",
                "_quarter": 1,
                "_slot": "t1_s2",
                "_needs_assessment_resolve": True,
            })

            resolved_calls = []
            def fake_get_aid(quarter=1, summative=None, auto_provision=True):
                resolved_calls.append((quarter, summative))
                return 202

            # While posting item 0, another call upgrades the queued score to 100 in place
            def fake_post(item, timeout=5):
                temp_db.queue_offline_result({
                    "studentId": 18,
                    "assessmentId": 1,
                    "score": 100,
                    "feedback": "Completed Term 1 - 2nd Summative [SLOT:t1_s2]",
                    "_quarter": 1,
                    "_slot": "t1_s2",
                })
                return True

            with patch.object(temp_db, "get_assessment_id", side_effect=fake_get_aid), \
                 patch.object(temp_db, "_post_clean_game_result_direct", side_effect=fake_post):
                synced = temp_db.sync_offline_results()

            self.assertEqual(synced, 1)
            self.assertEqual(resolved_calls, [(1, 2)])
            # The in-flight upgraded score=100 must NOT have been lost when sync finalized!
            remaining = temp_db._read_json_file(temp_db._pending_sync_path(), [])
            self.assertEqual(len(remaining), 1)
            self.assertEqual(remaining[0]["score"], 100)
        finally:
            tmp.cleanup()

    def test_leaderboard_does_not_mark_incomplete_local_save_completed_or_overwrite_higher_summative(self):
        tmp = tempfile.TemporaryDirectory()
        try:
            temp_db = Database(data_dir=tmp.name)
            saves_dir = os.path.join(tmp.name, "saves")
            os.makedirs(saves_dir, exist_ok=True)
            with open(os.path.join(saves_dir, "S-1.json"), "w", encoding="utf-8") as f:
                json.dump({
                    "student_id": "S-1",
                    "selected_student": {"id": 10, "student_id": "S-1"},
                    "quarter_data": {
                        "quarter_name": "quarter1",
                        "completed": False,
                        "first_attempt_correct": {"1": True},
                    },
                }, f)

            students = [{"id": 10, "studentId": "S-1", "fullName": "Ana Santos", "section": "A", "gender": "Female"}]
            api_results = [
                {"studentId": 10, "assessmentId": 1, "score": 100, "percentage": 100.0, "totalQuestions": 5, "correctAnswers": 5, "feedback": "Completed Term 1 - 1st Summative [SLOT:t1_s1]"},
                {"studentId": 10, "assessmentId": 1, "score": 60, "percentage": 60.0, "totalQuestions": 5, "correctAnswers": 3, "feedback": "Completed Term 1 - 1st Summative [SLOT:t1_s1]"},
            ]
            lb = temp_db.get_leaderboard_data(students_api=students, api_grades=[], api_results=api_results)
            self.assertEqual(len(lb), 1)
            self.assertEqual(lb[0]["summatives"]["t1_s1"]["score"], 100)

            # With no API results, incomplete 1-question local save must NOT be marked completed
            lb_local = temp_db.get_leaderboard_data(students_api=students, api_grades=[], api_results=[])
            self.assertIsNone(lb_local[0]["quarters"][1])
            self.assertEqual(lb_local[0]["quarters_completed"], 0)
        finally:
            tmp.cleanup()


if __name__ == "__main__":
    unittest.main()
