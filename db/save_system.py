import os
import re
import json
import time
import datetime
import copy
import threading
import pygame

_IO_SAVE_LOCK = threading.RLock()
_ASYNC_QUEUE_LOCK = threading.Lock()
_SAVE_CACHE_LOCK = threading.RLock()
_PENDING_ASYNC_SAVES = {}
_PATH_GENERATIONS = {}
_ASYNC_WORKER_RUNNING = False

def cleanup_orphaned_tmp_saves():
    """Cleans up stray temporary files left over from ungraceful power cuts."""
    saves_dir = "db/saves"
    if not os.path.exists(saves_dir):
        return
    now = time.time()
    try:
        for fname in os.listdir(saves_dir):
            if ".tmp_" in fname:
                fpath = os.path.join(saves_dir, fname)
                try:
                    if now - os.path.getmtime(fpath) > 10.0:
                        os.remove(fpath)
                except Exception:
                    pass
    except Exception:
        pass

# Clean up any leftover temporary files from previous hard power cuts
cleanup_orphaned_tmp_saves()

def atomic_save_json(path, data):
    """
    Safely writes JSON data atomically:
    Serializes once to compact UTF-8 bytes, writes to a temporary file first and replaces
    the target file, preventing corrupt/empty (0-byte) save files during crashes or interruptions.
    Maintains a verified shadow backup (.bak) for recovery against power failures.
    """
    directory = os.path.dirname(path)
    if directory:
        os.makedirs(directory, exist_ok=True)
    payload_bytes = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    with _IO_SAVE_LOCK:
        tmp_path = f"{path}.tmp_{os.getpid()}_{threading.get_ident()}_{int(time.time()*1000)}"
        try:
            with open(tmp_path, "wb") as f:
                f.write(payload_bytes)
                f.flush()
                os.fsync(f.fileno())

            # Attempt atomic replace with retries for Windows file locking
            saved_ok = False
            for attempt in range(5):
                try:
                    os.replace(tmp_path, path)
                    saved_ok = True
                    break
                except (PermissionError, OSError):
                    if attempt < 4:
                        time.sleep(0.03 * (attempt + 1))
                    else:
                        # Fallback to direct write if os.replace is repeatedly locked
                        with open(path, "wb") as target_f:
                            target_f.write(payload_bytes)
                            target_f.flush()
                            os.fsync(target_f.fileno())
                        if os.path.exists(tmp_path):
                            try:
                                os.remove(tmp_path)
                            except Exception:
                                pass
                        saved_ok = True
                        break

            if saved_ok:
                # Maintain a verified shadow backup file (.bak) atomically for power-interruption recovery
                bak_tmp = f"{path}.bak.tmp_{os.getpid()}_{threading.get_ident()}_{int(time.time()*1000)}"
                try:
                    bak_path = f"{path}.bak"
                    with open(bak_tmp, "wb") as bf:
                        bf.write(payload_bytes)
                        bf.flush()
                        os.fsync(bf.fileno())
                    os.replace(bak_tmp, bak_path)
                except Exception:
                    if os.path.exists(bak_tmp):
                        try:
                            os.remove(bak_tmp)
                        except Exception:
                            pass
                invalidate_save_cache()
                return True
        except Exception as e:
            if os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except Exception:
                    pass
            raise e


def _bump_path_generation(path):
    with _ASYNC_QUEUE_LOCK:
        gen = _PATH_GENERATIONS.get(path, 0) + 1
        _PATH_GENERATIONS[path] = gen
        return gen


def _async_save_worker():
    global _ASYNC_WORKER_RUNNING
    while True:
        with _ASYNC_QUEUE_LOCK:
            if not _PENDING_ASYNC_SAVES:
                _ASYNC_WORKER_RUNNING = False
                return
            path, item = next(iter(_PENDING_ASYNC_SAVES.items()))
            del _PENDING_ASYNC_SAVES[path]
        gen, payload = item if isinstance(item, tuple) and len(item) == 2 else (None, item)
        try:
            with _IO_SAVE_LOCK:
                with _ASYNC_QUEUE_LOCK:
                    cur_gen = _PATH_GENERATIONS.get(path, 0)
                if gen is None or gen == cur_gen:
                    atomic_save_json(path, payload)
        except Exception as e:
            print(f"[WARN] Background autosave write failed for {path}: {e}")
        time.sleep(0.002)


def flush_pending_async_saves():
    """Flushes any queued asynchronous autosaves synchronously (called on app exit)."""
    while True:
        with _ASYNC_QUEUE_LOCK:
            if not _PENDING_ASYNC_SAVES:
                break
            pending_items = list(_PENDING_ASYNC_SAVES.items())
            _PENDING_ASYNC_SAVES.clear()
        for path, item in pending_items:
            gen, payload = item if isinstance(item, tuple) and len(item) == 2 else (None, item)
            try:
                with _IO_SAVE_LOCK:
                    with _ASYNC_QUEUE_LOCK:
                        cur_gen = _PATH_GENERATIONS.get(path, 0)
                    if gen is None or gen == cur_gen:
                        atomic_save_json(path, payload)
            except Exception as e:
                print(f"[WARN] Flush pending save failed for {path}: {e}")

def _extract_student_id(student_id):
    """Safely extracts a clean string student ID from a string, int, MainMenu instance, or student dict."""
    if student_id is None:
        return None
    if isinstance(student_id, (str, int)):
        s = str(student_id).strip()
        return s if s else None
    if hasattr(student_id, 'student_id') and getattr(student_id, 'student_id'):
        s = str(getattr(student_id, 'student_id')).strip()
        return s if s else None
    if hasattr(student_id, 'selected_student') and isinstance(student_id.selected_student, dict):
        sid = student_id.selected_student.get('student_id') or student_id.selected_student.get('studentId')
        if sid:
            return str(sid).strip()
    if isinstance(student_id, dict):
        sid = student_id.get('student_id') or student_id.get('studentId') or student_id.get('id')
        if sid:
            return str(sid).strip()
    return None

def _sanitize_save_filename(raw_id):
    """Sanitize student identifier to prevent path traversal outside db/saves/."""
    if not raw_id:
        return None
    base = os.path.basename(str(raw_id).replace("\\", "/")).strip()
    cleaned = re.sub(r"[^A-Za-z0-9._-]", "_", base).strip(".")
    if not cleaned or cleaned in (".", "..") or ".." in cleaned:
        cleaned = re.sub(r"[^A-Za-z0-9_-]", "_", base).strip("_")
    return cleaned or None

def get_save_path(student_id):
    student_id = _extract_student_id(student_id)
    safe_id = _sanitize_save_filename(student_id)
    if not safe_id:
        return None
    saves_dir = os.path.realpath("db/saves")
    os.makedirs(saves_dir, exist_ok=True)
    candidate = os.path.realpath(os.path.join(saves_dir, f"{safe_id}.json"))
    if not candidate.startswith(saves_dir + os.sep):
        return None
    return f"db/saves/{safe_id}.json"

def check_save_exists(student_id):
    student_id = _extract_student_id(student_id)
    if not student_id:
        return False
    path = get_save_path(student_id)
    if not path:
        return False
    for cand in (path, f"{path}.bak"):
        if not os.path.exists(cand):
            continue
        try:
            with open(cand, "r", encoding="utf-8") as f:
                data = json.load(f)
                if not isinstance(data, dict):
                    continue
                # Verify actual gameplay progress exists (completed quarters, summatives, tutorial, or stage data)
                q = data.get("completed_quarters", {})
                has_completed_q = any(
                    (isinstance(v, dict) and v.get("completed")) or (isinstance(v, bool) and v)
                    for v in q.values()
                )
                s = data.get("completed_summatives", {})
                has_completed_s = any(
                    (isinstance(v, dict) and v.get("completed")) or (isinstance(v, bool) and v)
                    for v in s.values()
                )
                has_tutorial = bool(data.get("tutorial_completed"))
                has_stage = bool(data.get("stage_select"))
                if has_completed_q or has_completed_s or has_tutorial or has_stage:
                    return True
        except Exception:
            continue
    return False

def is_tutorial_completed(student_id):
    """Check if the given student has completed the controls/gameplay tutorial"""
    if not student_id:
        return False
    save_data = load_student_progress(student_id)
    if not save_data:
        return False
    return bool(save_data.get("tutorial_completed", False))

def set_tutorial_completed(main_menu, student_id, completed=True):
    """Marks tutorial as completed and saves the status to student's profile"""
    if not student_id:
        return
    if hasattr(main_menu, 'tutorial_completed'):
        main_menu.tutorial_completed = completed
    save_data = load_student_progress(student_id) or {}
    save_data["student_id"] = student_id
    if main_menu and getattr(main_menu, 'selected_student', None):
        save_data["selected_student"] = main_menu.selected_student
    save_data["tutorial_completed"] = completed
    save_data["timestamp"] = time.time()
    
    path = get_save_path(student_id)
    try:
        # Cancel any queued periodic autosave from before stage completion so it cannot clobber this slot
        with _ASYNC_QUEUE_LOCK:
            _PENDING_ASYNC_SAVES.pop(path, None)
            _PATH_GENERATIONS[path] = _PATH_GENERATIONS.get(path, 0) + 1
        atomic_save_json(path, save_data)
        print(f"[TUTORIAL] Tutorial completed status saved for student {student_id}: {completed}")
    except Exception as e:
        print(f"[WARN] Error saving tutorial status: {e}")

def delete_student_progress(student_id, student_db_id=None, main_menu=None):
    """
    Deletes past progress in both the game and the database when starting a New Game:
    1. Removes all local save files for this student from db/saves/
    2. Deletes past grade records from the live Vercel database via DELETE /api/grades
    3. Cleans up pending offline sync entries in db/pending_sync.json
    4. Sets student reset timestamp in db/reset_records.json
    5. Cleans in-memory stage and quarter states on main_menu
    """
    if not student_id and not student_db_id and not main_menu:
        return

    target_ids = set()
    if student_id:
        target_ids.add(str(student_id))
    if student_db_id:
        target_ids.add(str(student_db_id))
    if main_menu:
        if getattr(main_menu, 'student_id', None):
            target_ids.add(str(main_menu.student_id))
        if getattr(main_menu, 'student_db_id', None):
            target_ids.add(str(main_menu.student_db_id))
        if getattr(main_menu, 'selected_student', None):
            sel = main_menu.selected_student
            if sel.get("id"): target_ids.add(str(sel.get("id")))
            if sel.get("student_id"): target_ids.add(str(sel.get("student_id")))
            if sel.get("studentId"): target_ids.add(str(sel.get("studentId")))

    with _ASYNC_QUEUE_LOCK:
        for tid in target_ids:
            p = get_save_path(tid)
            if p:
                _PENDING_ASYNC_SAVES.pop(p, None)
                _PATH_GENERATIONS[p] = _PATH_GENERATIONS.get(p, 0) + 1

    saves_dir = "db/saves"
    with _IO_SAVE_LOCK:
        if os.path.exists(saves_dir):
            for fname in os.listdir(saves_dir):
                if (fname.endswith(".json") or fname.endswith(".bak")) and fname != "audio_settings.json":
                    fpath = os.path.join(saves_dir, fname)
                    should_delete = False
                    base_name = fname.replace(".json.bak", "").replace(".bak", "").replace(".json", "")
                    if base_name in target_ids:
                        should_delete = True
                    else:
                        try:
                            with open(fpath, "r", encoding="utf-8") as f:
                                data = json.load(f)
                                sid = str(data.get("student_id") or "")
                                sel = data.get("selected_student") if isinstance(data.get("selected_student"), dict) else {}
                                sel_id = str(sel.get("id") or "")
                                sel_sid = str(sel.get("student_id") or "")
                                if sid in target_ids or sel_id in target_ids or sel_sid in target_ids:
                                    should_delete = True
                        except Exception:
                            pass
                    if should_delete:
                        try:
                            _bump_path_generation(fpath)
                            if os.path.exists(fpath):
                                os.remove(fpath)
                            bak_file = f"{fpath}.bak"
                            if os.path.exists(bak_file):
                                os.remove(bak_file)
                            invalidate_save_cache()
                            print(f"[DELETE] Deleted local save file: {fpath}")
                        except Exception as e:
                            print(f"[WARN] Error deleting save file {fpath}: {e}")

    # Purge past records in the live database via db.connect_db in background daemon thread
    effective_sid = student_id or (getattr(main_menu, 'student_id', None) if main_menu else None)
    effective_db_id = student_db_id or (getattr(main_menu, 'student_db_id', None) if main_menu else None)
    target_ids_copy = list(target_ids)

    def _async_cloud_purge(sid, db_id, t_ids):
        try:
            from db.connect_db import db
            if db:
                deleted_count = db.delete_student_records(
                    student_id=sid,
                    student_db_id=db_id
                )
                # Refresh student DB PK after cascade delete+recreate assigns a new auto-increment id
                if sid:
                    live_students = db.get_students(force_refresh=True) or []
                    for st in live_students:
                        st_code = str(st.get("studentId") or st.get("student_id") or "")
                        if st_code == str(sid) and st.get("id") is not None:
                            new_pk = st["id"]
                            if main_menu and str(getattr(main_menu, "student_id", "")) == str(sid):
                                main_menu.student_db_id = new_pk
                                if isinstance(getattr(main_menu, "selected_student", None), dict):
                                    main_menu.selected_student["id"] = new_pk
                            clean_p = get_save_path(sid)
                            if clean_p and os.path.exists(clean_p):
                                cur_save = load_student_progress(sid)
                                if isinstance(cur_save, dict) and isinstance(cur_save.get("selected_student"), dict):
                                    if cur_save["selected_student"].get("id") != new_pk:
                                        cur_save["selected_student"]["id"] = new_pk
                                        atomic_save_json(clean_p, cur_save)
                            break
                print(f"[DB RESET] Purged past database records ({deleted_count} deleted) for student {t_ids}")
        except Exception as e:
            print(f"[WARN] Could not purge database records: {e}")

    threading.Thread(
        target=_async_cloud_purge,
        args=(effective_sid, effective_db_id, target_ids_copy),
        daemon=True,
        name="AsyncCloudPurge"
    ).start()

    # Write a single canonical clean save file with 0 score and 0% progress (no duplicate numeric/code files)
    sel_obj = getattr(main_menu, 'selected_student', None) or {}
    canonical_sid = (
        student_id
        or (getattr(main_menu, 'student_id', None) if main_menu else None)
        or sel_obj.get("student_id")
        or sel_obj.get("studentId")
        or student_db_id
    )
    if canonical_sid:
        tid_str = str(canonical_sid)
        clean_path = get_save_path(tid_str)
        if clean_path:
            try:
                first_n = sel_obj.get("first_name") or "Student"
                resolved_pk = (
                    int(student_db_id)
                    if student_db_id and str(student_db_id).isdigit()
                    else sel_obj.get("id")
                )
                student_clean_data = {
                    "student_id": tid_str,
                    "selected_student": {
                        "id": resolved_pk,
                        "student_id": tid_str,
                        "first_name": first_n,
                        "last_name": sel_obj.get("last_name") or "",
                        "score": 0,
                        "progress": 0,
                        "level": sel_obj.get("level") or sel_obj.get("gradeLevel") or "Grade 2",
                        "gender": sel_obj.get("gender") or "male",
                        "section": sel_obj.get("section") or "A",
                        "avatarColor": sel_obj.get("avatarColor") or ""
                    },
                    "current_screen": "menu",
                    "tutorial_completed": False,
                    "completed_quarters": {},
                    "completed_summatives": {},
                    "missed_questions": [],
                    "timestamp": time.time()
                }
                _bump_path_generation(clean_path)
                atomic_save_json(clean_path, student_clean_data)
                print(f"[CLEAN SAVE] Created initialized fresh save for student {tid_str}")
            except Exception as se:
                print(f"[WARN] Error creating clean save file for {tid_str}: {se}")

    # Reset in-memory session states on main_menu
    if main_menu:
        main_menu.last_stage_select_data = None
        main_menu.tutorial_completed = False
        if hasattr(main_menu, 'completed_quarters'):
            main_menu.completed_quarters = {}
        if hasattr(main_menu, 'completed_summatives'):
            main_menu.completed_summatives = {}
        if getattr(main_menu, 'selected_student', None):
            main_menu.selected_student["score"] = 0
            main_menu.selected_student["progress"] = 0
        if getattr(main_menu, 'student_select', None) and hasattr(main_menu.student_select, 'students'):
            for s in main_menu.student_select.students:
                if str(s.get("student_id")) in target_ids or str(s.get("id")) in target_ids:
                    s["score"] = 0
                    s["progress"] = 0
        if main_menu.quarter1 and hasattr(main_menu.quarter1, 'cleanup'):
            main_menu.quarter1.cleanup()
        main_menu.quarter1 = None
        if main_menu.quarter2 and hasattr(main_menu.quarter2, 'cleanup'):
            main_menu.quarter2.cleanup()
        main_menu.quarter2 = None
        if main_menu.quarter3 and hasattr(main_menu.quarter3, 'cleanup'):
            main_menu.quarter3.cleanup()
        main_menu.quarter3 = None
        if main_menu.quarter4 and hasattr(main_menu.quarter4, 'cleanup'):
            main_menu.quarter4.cleanup()
        main_menu.quarter4 = None
        if main_menu.stage_select and hasattr(main_menu.stage_select, 'cleanup'):
            main_menu.stage_select.cleanup()
        main_menu.stage_select = None
        if hasattr(main_menu, 'setup_buttons'):
            main_menu.setup_buttons()

def mark_quarter_completed(main_menu, quarter_name, score=100, percentage=100.0, total_questions=10, summative_num=None, missed_ids=None, remediated_ids=None, correct_answers=None):
    """Marks a specific quarter or summative assessment slot as completed in persistent save data."""
    student_id = getattr(main_menu, 'student_id', None)
    if not student_id and getattr(main_menu, 'selected_student', None):
        student_id = main_menu.selected_student.get('student_id') or main_menu.selected_student.get('studentId')
    if not student_id:
        return
    save_data = load_student_progress(student_id) or {}
    if "completed_quarters" not in save_data:
        save_data["completed_quarters"] = {}
    if "completed_summatives" not in save_data:
        save_data["completed_summatives"] = {}
    
    # Resolve slot key
    try:
        from db.connect_db import parse_slot_key
        slot_key, slot_label, term_num, s_num = parse_slot_key(quarter_name, summative_num)
    except Exception:
        slot_key = quarter_name
        slot_label = quarter_name
        term_num = 1
        s_num = 1

    now_str = datetime.datetime.now().strftime("%b %d, %Y %I:%M %p")

    # Update completed_summatives (13 canonical slots)
    prev_s = save_data["completed_summatives"].get(slot_key)
    prev_s_is_completed = isinstance(prev_s, dict) and prev_s.get("completed")
    prev_s_score = int(prev_s.get("score", 0)) if prev_s_is_completed else -1
    if prev_s_is_completed:
        best_s_score = max(prev_s_score, int(score))
        best_s_pct = max(float(prev_s.get("percentage", 0.0)), round(float(percentage), 1))
        best_s_tot = int(total_questions) if int(score) >= prev_s_score else int(prev_s.get("total_questions", total_questions))
    else:
        best_s_score = int(score)
        best_s_pct = round(float(percentage), 1)
        best_s_tot = int(total_questions)

    # Determine accurate correct answers count (never downgrade below a higher prior attempt)
    if prev_s_is_completed and int(score) < prev_s_score:
        if prev_s.get("correct_answers") is not None:
            best_s_correct = int(prev_s["correct_answers"])
        elif best_s_tot > 0:
            best_s_correct = int(round((best_s_pct / 100.0) * best_s_tot))
        else:
            best_s_correct = 0
    elif correct_answers is not None:
        prev_corr = int(prev_s["correct_answers"]) if (prev_s_is_completed and prev_s.get("correct_answers") is not None and int(score) == prev_s_score) else 0
        best_s_correct = max(int(correct_answers), prev_corr)
    elif prev_s_is_completed and prev_s.get("correct_answers") is not None and int(score) <= prev_s_score:
        best_s_correct = int(prev_s["correct_answers"])
    elif best_s_score <= best_s_tot:
        best_s_correct = best_s_score
    elif best_s_tot > 0:
        best_s_correct = int(round((best_s_pct / 100.0) * best_s_tot))
    else:
        best_s_correct = 0
    best_s_correct = max(0, min(best_s_correct, best_s_tot))

    save_data["completed_summatives"][slot_key] = {
        "completed": True,
        "score": best_s_score,
        "correct_answers": best_s_correct,
        "percentage": best_s_pct,
        "total_questions": best_s_tot,
        "term": term_num,
        "summative": s_num,
        "slot": slot_key,
        "label": slot_label,
        "timestamp": time.time(),
        "recorded_date": now_str,
    }

    # Update persistent missed question pool FIRST so Quarter 4 completion checks post-remediation pool
    missed_pool = set()
    for mid in save_data.get("missed_questions", []):
        if mid is not None:
            missed_pool.add(int(mid) if str(mid).isdigit() else str(mid))
    if missed_ids:
        for mid in missed_ids:
            if mid is not None:
                missed_pool.add(int(mid) if str(mid).isdigit() else str(mid))
    if remediated_ids:
        for rid in remediated_ids:
            if rid is not None:
                norm_rid = int(rid) if str(rid).isdigit() else str(rid)
                missed_pool.discard(norm_rid)
                missed_pool.discard(str(rid))
    save_data["missed_questions"] = sorted(
        list(missed_pool),
        key=lambda x: (0, int(x)) if str(x).isdigit() else (1, str(x)),
    )

    # Determine if ALL available summatives for this term are completed before marking the whole quarter completed
    if summative_num is None:
        all_term_done = True
    elif term_num in (1, 2, 3):
        from db.connect_db import db
        available = [1]
        if db:
            try:
                available = db.get_available_summatives_for_term(term_num) or [1]
            except Exception:
                available = [1]
        all_term_done = all(
            (isinstance(save_data["completed_summatives"].get(f"t{term_num}_s{s}"), dict) and bool(save_data["completed_summatives"][f"t{term_num}_s{s}"].get("completed", False)))
            or (isinstance(save_data["completed_summatives"].get(f"t{term_num}_s{s}"), bool) and save_data["completed_summatives"][f"t{term_num}_s{s}"])
            for s in available
        )
    elif quarter_name == "quarter4":
        missed = save_data.get("missed_questions", [])
        all_term_done = (len(missed) == 0)
    else:
        all_term_done = True

    # Update completed_quarters (backwards compatibility and overall term tracker)
    prev_q = save_data["completed_quarters"].get(quarter_name)
    if isinstance(prev_q, dict) and prev_q.get("completed"):
        best_score = max(int(prev_q.get("score", 0)), int(score))
        best_pct = max(float(prev_q.get("percentage", 0.0)), round(float(percentage), 1))
        best_tot = int(total_questions) if int(score) >= int(prev_q.get("score", 0)) else int(prev_q.get("total_questions", total_questions))
    else:
        best_score = int(score)
        best_pct = round(float(percentage), 1)
        best_tot = int(total_questions)

    save_data["completed_quarters"][quarter_name] = {
        "completed": bool(all_term_done),
        "score": best_score,
        "percentage": best_pct,
        "total_questions": best_tot,
        "timestamp": time.time(),
        "recorded_date": now_str,
    }

    save_data["timestamp"] = time.time()
    save_data["last_recorded_date"] = now_str
    
    # Calculate cumulative score and progress percentage dynamically
    comp_summs = save_data["completed_summatives"]
    if comp_summs:
        cum_prog = compute_student_progress(completed_summatives=comp_summs)
        cum_score = sum(int(d.get("score", 0)) for d in comp_summs.values() if isinstance(d, dict))
    else:
        comp_qs = save_data["completed_quarters"]
        cum_score = sum(d.get("score", 0) for d in comp_qs.values() if isinstance(d, dict))
        cum_prog = compute_student_progress(completed_quarters=comp_qs)

    # Sync selected_student in save data
    if "selected_student" in save_data and isinstance(save_data["selected_student"], dict):
        save_data["selected_student"]["score"] = cum_score
        save_data["selected_student"]["progress"] = cum_prog
    elif main_menu and getattr(main_menu, 'selected_student', None):
        save_data["selected_student"] = dict(main_menu.selected_student)
        save_data["selected_student"]["score"] = cum_score
        save_data["selected_student"]["progress"] = cum_prog

    # Sync in-memory selected_student on main_menu
    if main_menu and getattr(main_menu, 'selected_student', None):
        main_menu.selected_student["score"] = cum_score
        main_menu.selected_student["progress"] = cum_prog

    # Sync student_select roster if active
    if main_menu and getattr(main_menu, 'student_select', None):
        for s in getattr(main_menu.student_select, 'students', []):
            if str(s.get('student_id')) == str(student_id) or str(s.get('id')) == str(getattr(main_menu, 'student_db_id', None)):
                s["score"] = cum_score
                s["progress"] = cum_prog
    
    path = get_save_path(student_id)
    try:
        # Cancel any queued periodic autosave from before stage completion so it cannot clobber this slot
        with _ASYNC_QUEUE_LOCK:
            _PENDING_ASYNC_SAVES.pop(path, None)
            _PATH_GENERATIONS[path] = _PATH_GENERATIONS.get(path, 0) + 1
        atomic_save_json(path, save_data)
        print(f"[STAR] Slot '{slot_key}' ({slot_label}) marked as COMPLETED for student {student_id}! ({score} pts, {percentage:.1f}%) [Total: {cum_score} pts, {cum_prog}%]")
    except Exception as e:
        print(f"[WARN] Error marking quarter completed: {e}")

def get_completed_quarters(student_id):
    """Returns dict of completed quarters for given student."""
    if not student_id:
        return {}
    save_data = load_student_progress(student_id)
    if not save_data:
        return {}
    return save_data.get("completed_quarters", {})

def get_completed_summatives(student_id):
    """Returns dict of completed summatives for given student."""
    if not student_id:
        return {}
    save_data = load_student_progress(student_id)
    if not save_data:
        return {}
    return save_data.get("completed_summatives", {})

_CACHED_REQUIRED_SLOTS = None
_CACHED_REQUIRED_SLOTS_TIME = 0.0

def get_required_assessment_slots():
    """
    Returns the list of active/required summative assessment slots across Terms 1, 2, 3
    based on the assessments currently uploaded to the database.
    Defaults to ['t1_s1', 't2_s1', 't3_s1'] if offline or no summatives found.
    """
    global _CACHED_REQUIRED_SLOTS, _CACHED_REQUIRED_SLOTS_TIME
    now = time.time()
    if _CACHED_REQUIRED_SLOTS and (now - _CACHED_REQUIRED_SLOTS_TIME < 300.0):
        return list(_CACHED_REQUIRED_SLOTS)

    # Fast-check local cache files first to avoid blocking Pygame main thread
    cache_dir = "db/cache"
    if os.path.exists(cache_dir):
        disk_slots = []
        for t in (1, 2, 3):
            for s in (1, 2, 3, 4):
                slot = f"t{t}_s{s}"
                fpath = os.path.join(cache_dir, f"questions_{slot}.json")
                if os.path.exists(fpath):
                    try:
                        with open(fpath, "r", encoding="utf-8") as f:
                            qs = json.load(f)
                            if qs and len(qs) > 0:
                                disk_slots.append(slot)
                    except Exception:
                        pass
        if disk_slots:
            _CACHED_REQUIRED_SLOTS = disk_slots
            _CACHED_REQUIRED_SLOTS_TIME = now
            return list(disk_slots)

    # Fallback to db query
    try:
        from db.connect_db import db
        if db:
            slots = []
            for t in (1, 2, 3):
                avail = db.get_available_summatives_for_term(t) or [1]
                for s in avail:
                    slots.append(f"t{t}_s{s}")
            if slots:
                _CACHED_REQUIRED_SLOTS = slots
                _CACHED_REQUIRED_SLOTS_TIME = now
                return slots
    except Exception:
        pass
    return ["t1_s1", "t2_s1", "t3_s1"]

def compute_student_progress(completed_summatives=None, completed_quarters=None):
    """
    Calculates 0-100% student progress dynamically based on available assessments.
    Excludes remedial from the denominator (since remedial is an optional/support stage).
    """
    req_slots = get_required_assessment_slots()
    denom = max(1, len(req_slots))

    if completed_summatives:
        if isinstance(completed_summatives, (list, tuple, set)):
            comp_slots = set(completed_summatives)
        elif isinstance(completed_summatives, dict):
            comp_slots = {
                k for k, v in completed_summatives.items()
                if isinstance(v, dict) and v.get("completed")
            }
        else:
            comp_slots = set()

        comp_count = sum(1 for slot in req_slots if slot in comp_slots)
        extra_count = sum(1 for k in comp_slots if k not in req_slots and k != "remedial")
        total_comp = comp_count + extra_count
        return min(100, int(round((total_comp / float(max(denom, total_comp))) * 100)))

    elif completed_quarters:
        if isinstance(completed_quarters, (list, tuple, set)):
            comp_qs = set(completed_quarters)
        elif isinstance(completed_quarters, dict):
            comp_qs = {
                k for k, v in completed_quarters.items()
                if (isinstance(v, dict) and v.get("completed")) or (not isinstance(v, dict) and bool(v))
            }
        else:
            comp_qs = set()

        norm_qs = set()
        for q in comp_qs:
            if isinstance(q, int) and 1 <= q <= 3:
                norm_qs.add(q)
            elif str(q).startswith("quarter") and str(q)[7:].isdigit():
                qn = int(str(q)[7:])
                if 1 <= qn <= 3:
                    norm_qs.add(qn)
        return min(100, int(round((len(norm_qs) / 3.0) * 100)))

    return 0

def is_game_completed(student_id):
    """Returns True if all required summatives across active terms (or active quarters 1-3) are completed."""
    student_id = _extract_student_id(student_id)
    if not student_id:
        return False
    save_data = load_student_progress(student_id)
    if not save_data:
        return False
    summs = save_data.get("completed_summatives", {})
    def _entry_done(d, k):
        if not isinstance(d, dict):
            return False
        v = d.get(k)
        return bool(v.get("completed", False)) if isinstance(v, dict) else bool(v)

    req_slots = get_required_assessment_slots()
    if summs and any(_entry_done(summs, s) for s in req_slots):
        return all(_entry_done(summs, slot) for slot in req_slots)
    quarters = save_data.get("completed_quarters", {})
    req_quarters = ["quarter1", "quarter2", "quarter3"]
    return all(_entry_done(quarters, q) for q in req_quarters)

def save_student_progress(main_menu, async_flush=False):
    if not main_menu or not getattr(main_menu, 'selected_student', None):
        return False
    
    student_id = main_menu.student_id
    if not student_id and getattr(main_menu, 'selected_student', None):
        student_id = main_menu.selected_student.get('student_id') or main_menu.selected_student.get('studentId')
    if not student_id:
        return False
        
    existing_save = load_student_progress(student_id) or {}
    completed_quarters = copy.deepcopy(existing_save.get("completed_quarters", {}))
    completed_summatives = copy.deepcopy(existing_save.get("completed_summatives", {}))
    missed_questions = copy.deepcopy(existing_save.get("missed_questions", []))

    # Sync cumulative score and progress percentage dynamically
    if completed_summatives:
        cum_prog = compute_student_progress(completed_summatives=completed_summatives)
        cum_score = sum(int(d.get("score", 0)) for d in completed_summatives.values() if isinstance(d, dict))
    else:
        cum_score = sum(d.get("score", 0) for d in completed_quarters.values() if isinstance(d, dict))
        cum_prog = compute_student_progress(completed_quarters=completed_quarters)
    
    if getattr(main_menu, 'selected_student', None):
        main_menu.selected_student["score"] = cum_score
        main_menu.selected_student["progress"] = cum_prog

    save_data = {
        "student_id": str(student_id),
        "selected_student": copy.deepcopy(main_menu.selected_student),
        "current_screen": main_menu.current_screen,
        "tutorial_completed": getattr(main_menu, 'tutorial_completed', True if check_save_exists(student_id) else False),
        "completed_quarters": completed_quarters,
        "completed_summatives": completed_summatives,
        "missed_questions": missed_questions,
        "timestamp": time.time()
    }
    
    # Save Stage Select state if last_stage_select_data is present on main_menu
    # or if main_menu.stage_select is currently active
    ss_data = None
    if getattr(main_menu, 'stage_select', None):
        ss = main_menu.stage_select
        ss_data = {
            "player_x": ss.player_x,
            "player_y": ss.player_y,
            "oldman_dialogue_state": ss.oldman_dialogue_state,
            "knight_dialogue_state": ss.knight_dialogue_state,
            "skeleton_dialogue_state": ss.skeleton_dialogue_state,
            "bromen_dialogue_state": ss.bromen_dialogue_state,
            "player_following_target": ss.player_following_target,
            "barriers_lifted": getattr(ss, 'barriers_lifted', False)
        }
    elif hasattr(main_menu, 'last_stage_select_data') and main_menu.last_stage_select_data:
        ss_data = copy.deepcopy(main_menu.last_stage_select_data)
        
    if ss_data:
        save_data["stage_select"] = ss_data
        
    # Gather active Quarter progress
    q_data = None
    if getattr(main_menu, 'quarter1', None):
        q = main_menu.quarter1
        q_data = gather_quarter_data(q, "quarter1")
    elif getattr(main_menu, 'quarter2', None):
        q = main_menu.quarter2
        q_data = gather_quarter_data(q, "quarter2")
    elif getattr(main_menu, 'quarter3', None):
        q = main_menu.quarter3
        q_data = gather_quarter_data(q, "quarter3")
    elif getattr(main_menu, 'quarter4', None):
        q = main_menu.quarter4
        q_data = gather_quarter_data(q, "quarter4")
        
    if q_data:
        save_data["quarter_data"] = q_data
        # Only update completed_quarters if mark_quarter_completed hasn't already recorded an authoritative entry
        if q_data.get("completed") and q_data["quarter_name"] not in save_data["completed_quarters"]:
            save_data["completed_quarters"][q_data["quarter_name"]] = {
                "completed": True,
                "score": int(q_data.get("score", 0)),
                "percentage": float(q_data.get("percentage", 0.0)),
                "timestamp": time.time()
            }
        
    path = get_save_path(student_id)
    if not path:
        return False
    if async_flush:
        global _ASYNC_WORKER_RUNNING
        sid_str = str(student_id)
        snapshot = copy.deepcopy(save_data)
        with _SAVE_CACHE_LOCK:
            _SAVE_CACHE[sid_str] = {"mtime": -1.0, "last_check": time.time(), "data": snapshot}
        with _ASYNC_QUEUE_LOCK:
            gen = _PATH_GENERATIONS.get(path, 0) + 1
            _PATH_GENERATIONS[path] = gen
            _PENDING_ASYNC_SAVES[path] = (gen, copy.deepcopy(snapshot))
            if not _ASYNC_WORKER_RUNNING:
                _ASYNC_WORKER_RUNNING = True
                threading.Thread(target=_async_save_worker, daemon=True).start()
        if main_menu and hasattr(main_menu, 'autosave_manager') and main_menu.autosave_manager:
            main_menu.autosave_manager.notify_saved()
        return True

    try:
        with _ASYNC_QUEUE_LOCK:
            _PENDING_ASYNC_SAVES.pop(path, None)
            _PATH_GENERATIONS[path] = _PATH_GENERATIONS.get(path, 0) + 1
        atomic_save_json(path, save_data)
        print(f"[SAVE] Student progress saved successfully to: {path}")
        # Notify autosave manager for on-screen visual confirmation badge
        if main_menu and hasattr(main_menu, 'autosave_manager') and main_menu.autosave_manager:
            main_menu.autosave_manager.notify_saved()
        return True
    except Exception as e:
        print(f"[WARN] Error writing save file: {e}")
        return False

def gather_quarter_data(q, quarter_name):
    # Base progress data
    data = {
        "quarter_name": quarter_name,
        "summative_num": getattr(q, 'summative_num', 1),
        "map_name": getattr(q, 'current_map_name', getattr(q, 'map_name', 'map1.txt')),
        "player_x": q.player_x,
        "player_y": q.player_y,
        "player_dir": getattr(q, 'player_dir', 'down'),
        "quiz_state": getattr(q, 'quiz_state', 0),
        "quiz_station_index": getattr(q, 'quiz_station_index', 1),
        "current_question_index": getattr(q, 'current_question_index', 0),
        "stage_time_remaining": getattr(q, 'stage_time_remaining', 600.0),
        "completed": getattr(q, 'completed', False)
    }

    # Collect answered stations / stalls across all quarters
    if hasattr(q, 'answered_stations') and isinstance(q.answered_stations, (set, list)):
        data["answered_stations"] = list(q.answered_stations)

    # Collect cognitive puzzle flags
    for flag in ('addition_puzzle_solved', 'key_puzzle_solved', 'puzzle_solved', 'oldman_riddle_answered', 'raft_unlocked'):
        if hasattr(q, flag):
            data[flag] = bool(getattr(q, flag))

    if hasattr(q, 'raft_state'):
        data["raft_state"] = getattr(q, 'raft_state')
    
    # Store first attempt correctness tracker (handles all quarters)
    if hasattr(q, 'first_attempt_correct') and q.first_attempt_correct:
        # JSON keys must be string
        data["first_attempt_correct"] = {str(k): v for k, v in q.first_attempt_correct.items()}
        
    # Store attempt counts per station
    if hasattr(q, 'station_attempts') and q.station_attempts:
        data["station_attempts"] = {str(k): v for k, v in q.station_attempts.items()}
    elif hasattr(q, 'question_attempts') and q.question_attempts:
        data["station_attempts"] = {str(k): v for k, v in q.question_attempts.items()}
        
    # Quarter 1 specific Shape NPCs answered state
    if hasattr(q, 'shape_npcs') and q.shape_npcs:
        shape_data = {}
        for k, v in q.shape_npcs.items():
            shape_data[str(k)] = {"answered": v.get("answered", False)}
        data["shape_npcs"] = shape_data
        
    return data

_SAVE_CACHE = {}

def invalidate_save_cache(student_id=None):
    """Invalidates the in-memory save cache thread-safely."""
    with _SAVE_CACHE_LOCK:
        if student_id is not None:
            sid = _extract_student_id(student_id)
            if sid:
                _SAVE_CACHE.pop(sid, None)
                _SAVE_CACHE.pop(str(student_id), None)
        else:
            _SAVE_CACHE.clear()

def load_student_progress(student_id):
    student_id = _extract_student_id(student_id)
    if not student_id:
        return None
    path = get_save_path(student_id)
    if not path:
        return None
    with _ASYNC_QUEUE_LOCK:
        pending_item = _PENDING_ASYNC_SAVES.get(path)
    if pending_item is not None:
        pending_payload = pending_item[1] if isinstance(pending_item, tuple) and len(pending_item) == 2 else pending_item
        return copy.deepcopy(pending_payload)
    bak_path = f"{path}.bak"
    if not os.path.exists(path) and not os.path.exists(bak_path):
        with _SAVE_CACHE_LOCK:
            _SAVE_CACHE.pop(str(student_id), None)
        return None
    try:
        now = time.time()
        sid_str = str(student_id)
        with _SAVE_CACHE_LOCK:
            cached = _SAVE_CACHE.get(sid_str)
            if cached is not None and (now - cached.get("last_check", 0) < 0.2):
                return copy.deepcopy(cached.get("data"))

        if os.path.exists(path):
            mtime = os.path.getmtime(path)
            with _SAVE_CACHE_LOCK:
                cached = _SAVE_CACHE.get(sid_str)
                if cached is not None and cached.get("mtime") == mtime:
                    cached["last_check"] = now
                    return copy.deepcopy(cached.get("data"))

            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
                if not isinstance(data, dict) or not data:
                    raise ValueError("Save file empty or malformed")
                with _SAVE_CACHE_LOCK:
                    _SAVE_CACHE[sid_str] = {"mtime": mtime, "last_check": now, "data": copy.deepcopy(data)}
                return data
        else:
            raise FileNotFoundError(f"{path} missing, falling back to backup")
    except Exception as e:
        print(f"[WARN] Error reading save file {path}: {e}")
        # Power-interruption recovery: attempt to load from verified shadow backup
        if os.path.exists(bak_path):
            try:
                with open(bak_path, "r", encoding="utf-8") as bf:
                    bak_data = json.load(bf)
                if isinstance(bak_data, dict) and bak_data:
                    print(f"[AUTOSAVE RECOVERY] Restored save data from power-safe backup: {bak_path}")
                    atomic_save_json(path, bak_data)
                    return copy.deepcopy(bak_data)
            except Exception as be:
                print(f"[WARN] Backup recovery also failed: {be}")
        return None

def sync_student_with_cloud(student_id, student_db_id=None, main_menu=None, force_cloud_refresh=False):
    """
    Authoritative inbound synchronization from Vercel Web App to local game:
    - If student records/grades/game results were deleted on the web app,
      automatically purges or removes those completed stages from the local save file.
    - If cloud data has higher/updated stage scores, hydrates them locally.
    - If all records for the student were wiped on the web app (and no pending offline queue),
      resets local save so student starts fresh with 'START ACTIVITY' and 0 score.
    Returns:
        dict with {'synced': bool, 'action': str, ...}
    """
    if not student_id and not student_db_id:
        return {"synced": False}

    try:
        from db.connect_db import db, parse_slot_key as module_parse_slot_key, infer_slot_from_text as module_infer_slot_from_text
    except ImportError:
        return {"synced": False}

    if not db or db._is_offline_fast_fail():
        return {"synced": False}

    # Skip live network sync in automated headless dummy runs unless db is explicitly mocked for testing
    if os.environ.get("SDL_VIDEODRIVER") == "dummy" and not (hasattr(db, "_mock_return_value") or type(db).__name__ in ("MagicMock", "Mock")):
        return {"synced": False}

    try:
        # Flush pending offline sync items first so cloud has latest data before we compare
        if db._count_pending_sync() > 0 and not getattr(db, '_is_syncing_offline', False):
            if threading.current_thread() is threading.main_thread():
                threading.Thread(target=db.sync_offline_results, daemon=True, name="CloudSyncThread").start()
            else:
                db.sync_offline_results()

        cloud_results = db.get_game_results(filter_reset=True, force_refresh=force_cloud_refresh)
        if cloud_results is None or db._is_offline_fast_fail():
            return {"synced": False}

        sid_str = str(student_id or "")
        db_id = student_db_id

        # Collect all student aliases (code, pre-reset DB ID, and live DB primary key)
        target_sids = set()
        if sid_str:
            target_sids.add(sid_str)
        if db_id is not None:
            target_sids.add(str(db_id))

        st_list = db.get_students() or []
        matched_live_student = None
        for s in st_list:
            s_pk = str(s.get("id") or "")
            s_code = str(s.get("studentId") or s.get("student_id") or "")
            if (sid_str and sid_str == s_code) or (db_id is not None and str(db_id) == s_pk) or (sid_str and sid_str == s_pk):
                if s_pk:
                    target_sids.add(s_pk)
                if s_code:
                    target_sids.add(s_code)
                if sid_str and sid_str == s_code and s.get("id") is not None:
                    matched_live_student = s
                elif not db_id and s.get("id") is not None:
                    matched_live_student = s
        if matched_live_student and matched_live_student.get("id") is not None:
            # Always prefer live PK when cascade reset recreated the student row with a new id
            db_id = matched_live_student["id"]
            if main_menu and getattr(main_menu, "student_id", None) == sid_str:
                main_menu.student_db_id = db_id
                if isinstance(getattr(main_menu, "selected_student", None), dict):
                    main_menu.selected_student["id"] = db_id

        saves_dir = "db/saves"
        matching_save_paths = set()
        for tsid in target_sids:
            p = get_save_path(tsid)
            if os.path.exists(p) or os.path.exists(f"{p}.bak"):
                matching_save_paths.add(p)

        if os.path.exists(saves_dir):
            for fname in os.listdir(saves_dir):
                if (fname.endswith(".json") or fname.endswith(".bak")) and fname != "audio_settings.json":
                    clean_name = fname.replace(".bak", "").replace(".json", "")
                    if clean_name in target_sids:
                        matching_save_paths.add(os.path.join(saves_dir, f"{clean_name}.json"))
                    else:
                        fp = os.path.join(saves_dir, fname if fname.endswith(".json") else fname.replace(".bak", ""))
                        try:
                            with open(fp, "r", encoding="utf-8") as f:
                                d = json.load(f)
                                sel = d.get("selected_student") or {}
                                sel_pk = str(sel.get("id") or "")
                                sel_code = str(sel.get("student_id") or sel.get("studentId") or "")
                                d_sid = str(d.get("student_id") or "")
                                if (db_id is not None and sel_pk == str(db_id)) or (sel_code in target_sids) or (d_sid in target_sids):
                                    matching_save_paths.add(fp)
                        except Exception:
                            pass

        ass_to_q = db._build_assessment_to_quarter_lookup() if hasattr(db, "_build_assessment_to_quarter_lookup") else {}
        cloud_stages = {}
        cloud_summatives = {}
        cloud_missed_ids = set()
        cloud_remediated_ids = set()

        for r in cloud_results:
            r_sid = r.get("studentId") if r.get("studentId") is not None else r.get("student_id")
            match = False
            if (
                (r_sid is not None and str(r_sid).strip() in target_sids)
                or (db_id is not None and db._same_student_id(r_sid, db_id))
                or (sid_str and db._same_student_id(r_sid, sid_str))
                or (sid_str and str(r.get("studentCode") or "") == sid_str)
            ):
                match = True

            if match:
                fb = str(r.get("feedback") or "")
                raw_slot = None
                if 'module_infer_slot_from_text' in locals() and module_infer_slot_from_text:
                    raw_slot = module_infer_slot_from_text(fb)
                elif hasattr(db, "infer_slot_from_text") and not type(db.infer_slot_from_text).__name__.startswith("MagicMock"):
                    raw_slot = db.infer_slot_from_text(fb)

                slot_key, slot_label, term_num, s_num = None, None, None, None
                if raw_slot and 'module_parse_slot_key' in locals() and module_parse_slot_key:
                    res = module_parse_slot_key(raw_slot)
                    if isinstance(res, (tuple, list)) and len(res) == 4:
                        slot_key, slot_label, term_num, s_num = res
                elif raw_slot and hasattr(db, "parse_slot_key") and not type(db.parse_slot_key).__name__.startswith("MagicMock"):
                    res = db.parse_slot_key(raw_slot)
                    if isinstance(res, (tuple, list)) and len(res) == 4:
                        slot_key, slot_label, term_num, s_num = res

                q_num = db._resolve_record_quarter(r, ass_to_q) if hasattr(db, "_resolve_record_quarter") else term_num
                if slot_key is None and q_num in (1, 2, 3, 4):
                    slot_key = "remedial" if q_num == 4 else f"t{q_num}_s1"
                    term_num = 4 if q_num == 4 else q_num
                    s_num = 1

                # Extract missed and remediated IDs
                miss_match = re.search(r"\[MISSED:([0-9, ]+)\]", fb)
                if miss_match:
                    for mid in miss_match.group(1).split(","):
                        if mid.strip().isdigit():
                            cloud_missed_ids.add(int(mid.strip()))
                rem_match = re.search(r"\[REMEDIATED:([0-9, ]+)\]", fb)
                if rem_match:
                    for rid in rem_match.group(1).split(","):
                        if rid.strip().isdigit():
                            cloud_remediated_ids.add(int(rid.strip()))

                score = int(r.get("score") or 0)
                pct = float(r.get("percentage") if r.get("percentage") is not None else score)
                tot = int(r.get("totalQuestions") or r.get("total_questions") or 10)
                cloud_date = r.get("createdAt") or r.get("created_at") or r.get("updatedAt") or datetime.datetime.now().strftime("%b %d, %Y %I:%M %p")
                corr = int(r.get("correctAnswers") or r.get("correct_answers") or (round((pct / 100.0) * tot) if tot > 0 else score))
                corr = max(0, min(corr, tot if tot > 0 else corr))

                # Slot tracking (skip unknown/None slots)
                if slot_key is not None:
                    prev_s = cloud_summatives.get(slot_key)
                    if prev_s is None or score >= int(prev_s.get("score", -1)):
                        cloud_summatives[slot_key] = {
                            "completed": True,
                            "score": score,
                            "correct_answers": corr,
                            "percentage": round(pct, 1),
                            "total_questions": tot,
                            "term": term_num,
                            "summative": s_num,
                            "slot": slot_key,
                            "label": slot_label,
                            "timestamp": time.time(),
                            "recorded_date": cloud_date,
                        }

                # Legacy quarter tracking: Term 1-3 only count as completed when ALL available summatives are done
                if q_num in (1, 2, 3, 4):
                    prev = cloud_stages.get(q_num)
                    if prev is None or score >= int(prev.get("score", -1)):
                        cloud_stages[q_num] = {
                            "completed": True,
                            "score": score,
                            "percentage": round(pct, 1),
                            "total_questions": tot,
                            "timestamp": time.time(),
                            "recorded_date": cloud_date,
                        }

        for q_num, qinfo in list(cloud_stages.items()):
            if q_num in (1, 2, 3):
                avail_s = [1]
                try:
                    avail_s = db.get_available_summatives_for_term(q_num) or [1]
                except Exception:
                    avail_s = [1]
                qinfo["completed"] = all(
                    isinstance(cloud_summatives.get(f"t{q_num}_s{s}"), dict) and cloud_summatives[f"t{q_num}_s{s}"].get("completed")
                    for s in avail_s
                )

        target_sid = sid_str or str(db_id)
        save_path = get_save_path(target_sid)
        local_save = load_student_progress(target_sid)
        if not local_save and matching_save_paths:
            for p in matching_save_paths:
                try:
                    with open(p, "r", encoding="utf-8") as f:
                        local_save = json.load(f)
                        save_path = p
                        break
                except Exception:
                    pass

        net_missed = sorted(list(cloud_missed_ids - cloud_remediated_ids))

        # Cloud has data, but local save is missing -> hydrate local save from cloud!
        if not local_save and (cloud_stages or cloud_summatives):
            sel_obj = getattr(main_menu, 'selected_student', None) or {}
            first_n = sel_obj.get("first_name") or "Student"
            if cloud_summatives:
                cum_s = sum(c["score"] for c in cloud_summatives.values())
                cum_p = compute_student_progress(completed_summatives=cloud_summatives)
            else:
                cum_s = sum(c["score"] for c in cloud_stages.values())
                cum_p = compute_student_progress(completed_quarters=cloud_stages)
            local_save = {
                "student_id": target_sid,
                "selected_student": {
                    "id": db_id,
                    "student_id": target_sid,
                    "first_name": first_n,
                    "last_name": sel_obj.get("last_name") or "",
                    "score": cum_s,
                    "progress": cum_p,
                    "level": sel_obj.get("level") or "Grade 2",
                    "gender": sel_obj.get("gender") or "male",
                    "section": sel_obj.get("section") or "A",
                    "avatarColor": sel_obj.get("avatarColor") or ""
                },
                "current_screen": "menu",
                "tutorial_completed": True,
                "completed_quarters": {f"quarter{qn}": dict(info) for qn, info in cloud_stages.items()},
                "completed_summatives": copy.deepcopy(cloud_summatives),
                "missed_questions": net_missed,
                "timestamp": time.time()
            }
            atomic_save_json(save_path, local_save)
            invalidate_save_cache(target_sid)
            return {"synced": True, "action": "hydrated", "stages": list(cloud_stages.keys()), "summatives": list(cloud_summatives.keys())}

        if not local_save:
            return {"synced": True, "action": "none"}

        comp_dict = local_save.get("completed_quarters", {})
        summ_dict = local_save.get("completed_summatives", {})
        local_q_nums = set()
        for k, v in comp_dict.items():
            if isinstance(v, dict) and v.get("completed"):
                try:
                    qn = db.normalize_quarter_number(k) or db.infer_quarter_from_text(k) or 1
                except Exception:
                    qn = 1
                local_q_nums.add(qn)

        cloud_q_nums = set(cloud_stages.keys())
        cloud_summ_keys = set(cloud_summatives.keys())
        deleted_q_nums = local_q_nums - cloud_q_nums

        # Protect local progress from destructive deletion while offline uploads, background POSTs, or cloud purges are in flight
        has_pending_offline = False
        try:
            in_flight_up = getattr(db, '_in_flight_uploads', 0)
            in_flight_prg = getattr(db, '_in_flight_purges', 0)
            has_pending_offline = (
                (db._count_pending_sync() > 0)
                or bool(getattr(db, '_is_syncing_offline', False))
                or (isinstance(in_flight_up, int) and not isinstance(in_flight_up, bool) and in_flight_up > 0)
                or (isinstance(in_flight_prg, int) and not isinstance(in_flight_prg, bool) and in_flight_prg > 0)
            )
        except Exception:
            has_pending_offline = False

        # Never wipe a summative finished within the last 20s while background upload may still be settling
        now_ts = time.time()
        if not has_pending_offline and isinstance(summ_dict, dict):
            if any(
                isinstance(sv, dict) and sv.get("completed") and (now_ts - float(sv.get("timestamp") or 0) < 20.0)
                for sk, sv in summ_dict.items()
                if sk not in cloud_summ_keys
            ):
                has_pending_offline = True

        # Before wiping/purging anything local, bypass the 5s game_results memory cache cleanly once
        if not has_pending_offline and not force_cloud_refresh and (
            (len(cloud_q_nums) == 0 and len(cloud_summ_keys) == 0 and (len(local_q_nums) > 0 or len(summ_dict) > 0))
            or (cloud_summ_keys and any(sk not in cloud_summ_keys for sk in summ_dict))
        ):
            return sync_student_with_cloud(student_id, student_db_id=db_id, main_menu=main_menu, force_cloud_refresh=True)

        # Heal stale selected_student.id in local_save when live DB PK changed
        if db_id is not None and isinstance(local_save.get("selected_student"), dict):
            if local_save["selected_student"].get("id") != db_id:
                local_save["selected_student"]["id"] = db_id
                updated_pk_only = True
            else:
                updated_pk_only = False
        else:
            updated_pk_only = False

        # CASE 1: Cloud has ZERO records for this student, but local has completed stages
        # -> Student's progress was wiped / deleted on the webapp (ONLY when no offline sync is pending)!
        if not has_pending_offline and len(cloud_q_nums) == 0 and len(cloud_summ_keys) == 0 and (len(local_q_nums) > 0 or len(summ_dict) > 0):
            with _IO_SAVE_LOCK:
                for p in (matching_save_paths or {save_path}):
                    if p:
                        _bump_path_generation(p)
                    if p and os.path.exists(p):
                        try:
                            os.remove(p)
                        except Exception:
                            pass
                    bak = f"{p}.bak" if p else None
                    if bak and os.path.exists(bak):
                        try:
                            os.remove(bak)
                        except Exception:
                            pass
            for tsid in target_sids:
                invalidate_save_cache(tsid)

            if main_menu:
                if getattr(main_menu, 'selected_student', None):
                    main_menu.selected_student["score"] = 0
                    main_menu.selected_student["progress"] = 0
                if hasattr(main_menu, 'completed_quarters'):
                    main_menu.completed_quarters = {}
                if hasattr(main_menu, 'completed_summatives'):
                    main_menu.completed_summatives = {}
                if hasattr(main_menu, 'setup_buttons'):
                    main_menu.setup_buttons()

            print(f"[CLOUD SYNC] Web app deleted all data for student {target_sid}. Local saves cleared.")
            return {"synced": True, "action": "reset_all", "deleted_stages": list(local_q_nums)}

        # CASE 2: Specific stage(s) deleted on webapp, or higher scores present on cloud
        updated = bool(updated_pk_only)
        deleted_keys = []
        if not has_pending_offline and deleted_q_nums:
            for qn in deleted_q_nums:
                k = f"quarter{qn}"
                if k in comp_dict:
                    comp_dict.pop(k, None)
                    deleted_keys.append(k)
            # Also purge any summatives for deleted terms
            for sk in list(summ_dict.keys()):
                for qn in deleted_q_nums:
                    if sk.startswith(f"t{qn}_") or (qn == 4 and sk == "remedial"):
                        summ_dict.pop(sk, None)
            updated = True

        # Also purge individually deleted summatives when cloud has authoritative summative slots
        if not has_pending_offline and cloud_summ_keys:
            deleted_summs = [sk for sk in list(summ_dict.keys()) if sk not in cloud_summ_keys]
            if deleted_summs:
                for sk in deleted_summs:
                    summ_dict.pop(sk, None)
                    deleted_keys.append(sk)
                updated = True

        for qn, qinfo in cloud_stages.items():
            k = f"quarter{qn}"
            prev = comp_dict.get(k)
            if not isinstance(prev, dict) or bool(qinfo.get("completed")) != bool(prev.get("completed")) or int(qinfo["score"]) != int(prev.get("score", -1)):
                comp_dict[k] = dict(qinfo)
                updated = True

        for sk, sinfo in cloud_summatives.items():
            if sk is None:
                continue
            prev_s = summ_dict.get(sk)
            if not isinstance(prev_s, dict) or not prev_s.get("completed") or int(sinfo["score"]) != int(prev_s.get("score", -1)):
                summ_dict[sk] = dict(sinfo)
                updated = True

        if updated or cloud_missed_ids or cloud_remediated_ids:
            if summ_dict:
                new_score = sum(int(d.get("score", 0)) for d in summ_dict.values() if isinstance(d, dict))
                new_prog = compute_student_progress(completed_summatives=summ_dict)
            else:
                new_score = sum(int(d.get("score", 0)) for d in comp_dict.values() if isinstance(d, dict))
                new_prog = compute_student_progress(completed_quarters=comp_dict)

            local_save["completed_quarters"] = comp_dict
            local_save["completed_summatives"] = summ_dict
            if cloud_missed_ids or cloud_remediated_ids:
                local_save["missed_questions"] = net_missed
            local_save["timestamp"] = time.time()
            if isinstance(local_save.get("selected_student"), dict):
                local_save["selected_student"]["score"] = new_score
                local_save["selected_student"]["progress"] = new_prog
            for p in (matching_save_paths or {save_path}):
                if p:
                    _bump_path_generation(p)
                    atomic_save_json(p, local_save)
            for tsid in target_sids:
                invalidate_save_cache(tsid)

            if main_menu:
                if getattr(main_menu, 'selected_student', None):
                    main_menu.selected_student["score"] = new_score
                    main_menu.selected_student["progress"] = new_prog
                if hasattr(main_menu, 'setup_buttons'):
                    main_menu.setup_buttons()

            print(f"[CLOUD SYNC] Synced student {target_sid} with web app: {len(deleted_keys)} deleted stage(s), score={new_score}, progress={new_prog}%.")
            return {"synced": True, "action": "updated", "deleted_stages": deleted_keys, "total_score": new_score, "progress": new_prog}

        return {"synced": True, "action": "in_sync"}
    except Exception as e:
        print(f"[CLOUD SYNC ERROR] {e}")
        return {"synced": False, "error": str(e)}

def apply_student_progress(main_menu, save_data):
    if not save_data:
        return

    # Restore student identifiers and object references
    if save_data.get("student_id"):
        main_menu.student_id = str(save_data["student_id"])
    if save_data.get("selected_student"):
        main_menu.selected_student = save_data["selected_student"]
        if save_data["selected_student"].get("id"):
            main_menu.student_db_id = save_data["selected_student"]["id"]

    # Reconcile student_db_id with true database primary key if available
    try:
        from db.connect_db import db, parse_slot_key as module_parse_slot_key, infer_slot_from_text as module_infer_slot_from_text
        if db:
            cached_students = db.get_students() or []
            target_code = str(main_menu.student_id or (main_menu.selected_student and (main_menu.selected_student.get("student_id") or main_menu.selected_student.get("studentId"))))
            for s in cached_students:
                s_code = str(s.get("studentId") or s.get("student_id") or "")
                if s_code == target_code and s.get("id"):
                    main_menu.student_db_id = s.get("id")
                    if isinstance(main_menu.selected_student, dict):
                        main_menu.selected_student["id"] = s.get("id")
                    break
    except Exception:
        pass
        
    current_screen = save_data.get("current_screen")
    main_menu.current_screen = current_screen
    
    # Restore Stage Select data reference
    if "stage_select" in save_data:
        main_menu.last_stage_select_data = save_data["stage_select"]
        
    # Re-instantiate appropriate screen
    if current_screen == "stage_select":
        from screens.stageselect import StageSelect
        ss = StageSelect(main_menu.screen, main_menu)
        main_menu.stage_select = ss
        
        # Apply StageSelect coordinates and dialogue states
        ss_data = save_data.get("stage_select", {})
        ss.player_x = ss_data.get("player_x", ss.player_x)
        ss.player_y = ss_data.get("player_y", ss.player_y)
        ss.oldman_dialogue_state = ss_data.get("oldman_dialogue_state", 0)
        ss.knight_dialogue_state = ss_data.get("knight_dialogue_state", 0)
        ss.skeleton_dialogue_state = ss_data.get("skeleton_dialogue_state", 0)
        ss.bromen_dialogue_state = ss_data.get("bromen_dialogue_state", 0)
        ss.player_following_target = ss_data.get("player_following_target", None)
        ss.barriers_lifted = ss_data.get("barriers_lifted", False)
        
        # Re-center Camera to player position
        ss.camera_x = ss.player_x + 16 - (ss.width // 2) / 1.50
        ss.camera_y = ss.player_y + 16 - (ss.height // 2) / 1.50
        
        print("[MAP] Stage Select screen state resumed.")
        
    elif current_screen in ["quarter1", "quarter2", "quarter3", "quarter4"]:
        comp_qs = save_data.get("completed_quarters", {})
        q_data = save_data.get("quarter_data", {})
        cur_q_entry = comp_qs.get(current_screen)
        cur_q_done = (isinstance(cur_q_entry, dict) and cur_q_entry.get("completed", False)) or (isinstance(cur_q_entry, bool) and cur_q_entry)
        if cur_q_done or q_data.get("completed", False):
            # Quarter was already completed - resume in Stage Select hub instead of completed quarter
            from screens.stageselect import StageSelect
            main_menu.current_screen = "stage_select"
            ss = StageSelect(main_menu.screen, main_menu)
            main_menu.stage_select = ss
            ss_data = save_data.get("stage_select", {})
            if ss_data:
                ss.player_x = ss_data.get("player_x", ss.player_x)
                ss.player_y = ss_data.get("player_y", ss.player_y)
                ss.oldman_dialogue_state = ss_data.get("oldman_dialogue_state", 0)
                ss.knight_dialogue_state = ss_data.get("knight_dialogue_state", 0)
                ss.skeleton_dialogue_state = ss_data.get("skeleton_dialogue_state", 0)
                ss.bromen_dialogue_state = ss_data.get("bromen_dialogue_state", 0)
                ss.player_following_target = ss_data.get("player_following_target", None)
                ss.barriers_lifted = ss_data.get("barriers_lifted", False)
                ss.camera_x = ss.player_x + 16 - (ss.width // 2) / 1.50
                ss.camera_y = ss.player_y + 16 - (ss.height // 2) / 1.50
            print(f"[GAME] {current_screen} already completed. Resumed activity in Stage Select hub.")
            return
        map_name = q_data.get("map_name", "map1.txt")
        
        q = None
        s_num = q_data.get("summative_num", 1)
        if current_screen == "quarter1":
            from screens.quarter1 import Quarter1
            q = Quarter1(main_menu.screen, main_menu, map_name, summative_num=s_num)
            main_menu.quarter1 = q
        elif current_screen == "quarter2":
            from screens.quarter2 import Quarter2
            q = Quarter2(main_menu.screen, main_menu, map_name, summative_num=s_num)
            main_menu.quarter2 = q
        elif current_screen == "quarter3":
            from screens.quarter3 import Quarter3
            q = Quarter3(main_menu.screen, main_menu, map_name, summative_num=s_num)
            main_menu.quarter3 = q
        elif current_screen == "quarter4":
            from screens.quarter4 import Quarter4
            q = Quarter4(main_menu.screen, main_menu, map_name, summative_num=s_num)
            main_menu.quarter4 = q
            
        if q:
            # Apply Quarter coordinate states
            q.player_x = q_data.get("player_x", q.player_x)
            q.player_y = q_data.get("player_y", q.player_y)
            q.player_dir = q_data.get("player_dir", "down")
            
            # Apply Quiz progression variables
            q.quiz_state = q_data.get("quiz_state", 0)
            q.quiz_station_index = q_data.get("quiz_station_index", 1)
            q.current_question_index = q_data.get("current_question_index", 0)
            q.stage_time_remaining = q_data.get("stage_time_remaining", 600.0)
            q.completed = q_data.get("completed", False)
            
            # Restore first attempt correct tracking (all quarters)
            if "first_attempt_correct" in q_data and hasattr(q, 'first_attempt_correct'):
                correct_dict = q_data["first_attempt_correct"]
                q.first_attempt_correct = {int(k) if str(k).isdigit() else k: v for k, v in correct_dict.items()}
                
            # Restore station/question attempts tracking
            if "station_attempts" in q_data:
                att_dict = q_data["station_attempts"]
                if hasattr(q, 'station_attempts'):
                    q.station_attempts = {int(k) if str(k).isdigit() else k: v for k, v in att_dict.items()}
                if hasattr(q, 'question_attempts'):
                    q.question_attempts = {int(k) if str(k).isdigit() else k: v for k, v in att_dict.items()}
                
            # Quarter 1 specific Shape NPC answered states
            if current_screen == "quarter1" and "shape_npcs" in q_data and hasattr(q, 'shape_npcs'):
                shape_npcs_save = q_data["shape_npcs"]
                for k, v in shape_npcs_save.items():
                    k_key = int(k) if str(k).isdigit() else k
                    if k_key in q.shape_npcs:
                        q.shape_npcs[k_key]["answered"] = v.get("answered", False)

            # Restore answered stations across Quarters (Quarter 4, Quarter 3, etc.)
            if "answered_stations" in q_data and hasattr(q, 'answered_stations'):
                q.answered_stations = set(q_data["answered_stations"])

            # Restore cognitive puzzle completion flags
            for flag in ('addition_puzzle_solved', 'key_puzzle_solved', 'puzzle_solved', 'oldman_riddle_answered', 'raft_unlocked'):
                if flag in q_data and hasattr(q, flag):
                    setattr(q, flag, q_data[flag])

            if "raft_state" in q_data and hasattr(q, 'raft_state'):
                q.raft_state = q_data["raft_state"]
                        
            # Reposition companion/NPC pathfinding coordinates based on quiz_station_index
            if current_screen == "quarter2":
                if q.quiz_station_index in q.quiz_stations:
                    q.npc_knight_tile_x, q.npc_knight_tile_y = q.quiz_stations[q.quiz_station_index]
                    q.npc_knight_x = q.npc_knight_tile_x * 32
                    q.npc_knight_y = q.npc_knight_tile_y * 32
            elif current_screen == "quarter3":
                if q.quiz_station_index in q.quiz_stations:
                    q.npc_skeleton_tile_x, q.npc_skeleton_tile_y = q.quiz_stations[q.quiz_station_index]
                    q.npc_skeleton_x = q.npc_skeleton_tile_x * 32
                    q.npc_skeleton_y = q.npc_skeleton_tile_y * 32
            elif current_screen == "quarter4":
                if q.quiz_station_index in q.quiz_stations:
                    q.npc_bromen_tile_x, q.npc_bromen_tile_y = q.quiz_stations[q.quiz_station_index]
                    q.npc_bromen_x = q.npc_bromen_tile_x * 32
                    q.npc_bromen_y = q.npc_bromen_tile_y * 32
            
            # Re-center Camera to player position
            ZOOM_FACTOR = 1.50
            q.camera_x = q.player_x + 16 - (q.width // 2) / ZOOM_FACTOR
            q.camera_y = q.player_y + 16 - (q.height // 2) / ZOOM_FACTOR
            
            print(f"[GAME] Resumed {current_screen} state at Question {q.current_question_index + 1}.")
    else:
        # Fallback: When saved screen is 'menu' or anything else, continuing activity enters Stage Select hub!
        from screens.stageselect import StageSelect
        main_menu.current_screen = "stage_select"
        ss = StageSelect(main_menu.screen, main_menu)
        main_menu.stage_select = ss
        
        ss_data = save_data.get("stage_select", {})
        if ss_data:
            ss.player_x = ss_data.get("player_x", ss.player_x)
            ss.player_y = ss_data.get("player_y", ss.player_y)
            ss.oldman_dialogue_state = ss_data.get("oldman_dialogue_state", 0)
            ss.knight_dialogue_state = ss_data.get("knight_dialogue_state", 0)
            ss.skeleton_dialogue_state = ss_data.get("skeleton_dialogue_state", 0)
            ss.bromen_dialogue_state = ss_data.get("bromen_dialogue_state", 0)
            ss.player_following_target = ss_data.get("player_following_target", None)
            ss.barriers_lifted = ss_data.get("barriers_lifted", False)
            
            ss.camera_x = ss.player_x + 16 - (ss.width // 2) / 1.50
            ss.camera_y = ss.player_y + 16 - (ss.height // 2) / 1.50
        print("[MAP] Continued activity into Stage Select screen.")

def show_saving_and_exit(main_menu, target_screen="menu"):
    # Intercept return to Main Menu
    screen = main_menu.screen
    font = main_menu.small_font if hasattr(main_menu, 'small_font') else pygame.font.SysFont("Comic Sans MS", 22)
    
    # Renders centered card on screen
    def render_popup(msg):
        overlay = pygame.Surface(screen.get_size(), pygame.SRCALPHA)
        overlay.fill((0, 0, 0, 150))
        screen.blit(overlay, (0, 0))
        
        # Center message text
        txt_surf = font.render(msg, True, (255, 255, 255))
        rect = txt_surf.get_rect(center=(screen.get_width() // 2, screen.get_height() // 2))
        
        # Beautiful slate card
        card_rect = rect.inflate(120, 50)
        pygame.draw.rect(screen, (30, 41, 59), card_rect, border_radius=12)
        pygame.draw.rect(screen, (255, 215, 0), card_rect, 3, border_radius=12)
        screen.blit(txt_surf, rect)
        
        pygame.display.flip()

    # Step 1: Show "Saving Progress..."
    print("Saving student progress...")
    render_popup("Saving Progress...")
    pygame.time.delay(600)
    
    # Step 2: Do write
    save_student_progress(main_menu)
    
    # Step 3: Show "Progress Saved!"
    render_popup("Progress Saved!")
    pygame.time.delay(600)
    
    # Step 4: Perform cleanup and state change
    # Safely clear screen objects in main_menu
    for _attr in ('quarter1', 'quarter2', 'quarter3', 'quarter4', 'stage_select', 'tutorial'):
        _obj = getattr(main_menu, _attr, None)
        if _obj is not None and hasattr(_obj, 'cleanup'):
            try:
                _obj.cleanup()
            except Exception:
                pass
        if hasattr(main_menu, _attr):
            setattr(main_menu, _attr, None)
    
    # Reset states
    main_menu.current_screen = target_screen
    main_menu.popup_state = None
    
    # Refresh buttons to reflect save state (e.g. if they exited back to menu, check if we need to show Continue Activity)
    if hasattr(main_menu, 'setup_buttons'):
        main_menu.setup_buttons()
        
    print("[DOOR] Returned to menu screen.")
