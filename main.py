# main.py
import os
import sys
import types

# Lightweight matplotlib stub so mediapipe.tasks.python.vision.drawing_utils
# never drags ~40 MB of matplotlib.pyplot into RAM or frozen builds on target hardware.
if "matplotlib" not in sys.modules:
    _mpl_stub = types.ModuleType("matplotlib")
    _mpl_stub.__path__ = []
    _plt_stub = types.ModuleType("matplotlib.pyplot")
    _mpl_stub.pyplot = _plt_stub
    sys.modules["matplotlib"] = _mpl_stub
    sys.modules["matplotlib.pyplot"] = _plt_stub

# Ensure matplotlib uses headless Agg backend to prevent Tk/GUI backend dependencies
os.environ["MPLBACKEND"] = "Agg"

# Low-overhead CPU thread scheduling optimized for target hardware (Dual Core / Dual Thread):
# Prevents libraries (OpenMP, BLAS, NumPy, OpenCV, XNNPACK) from spawning competing thread pools
# that starve the Pygame main game loop and cause micro-stutters.
os.environ["OMP_NUM_THREADS"] = "1"
os.environ["OPENBLAS_NUM_THREADS"] = "1"
os.environ["MKL_NUM_THREADS"] = "1"
os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
os.environ["NUMEXPR_NUM_THREADS"] = "1"
os.environ["TF_NUM_INTEROP_THREADS"] = "1"
os.environ["TF_NUM_INTRAOP_THREADS"] = "1"
os.environ["SDL_RENDER_SCALE_QUALITY"] = "0"
os.environ["SDL_VIDEO_WINDOW_POS"] = "0,0"

try:
    import cv2
    cv2.setNumThreads(1)
    if hasattr(cv2, 'ocl') and hasattr(cv2.ocl, 'setUseOpenCL'):
        cv2.ocl.setUseOpenCL(False)
except Exception:
    pass

# Force Windows kernel timer granularity to 1ms (standard is 15.625ms).
# Eliminates thread sleep jitter and scheduling latency on target hardware dual-core APU.
if sys.platform == "win32":
    try:
        import ctypes
        ctypes.windll.winmm.timeBeginPeriod(1)
    except Exception:
        pass

# Ensure current working directory is always the application's root directory.
# On Windows startup/boot, Windows launches applications with cwd = C:\Windows\System32.
if getattr(sys, "frozen", False):
    app_dir = os.path.dirname(os.path.abspath(sys.executable))
    meipass_dir = getattr(sys, "_MEIPASS", os.path.join(app_dir, "_internal"))
else:
    app_dir = os.path.dirname(os.path.abspath(__file__))
    meipass_dir = app_dir

try:
    os.chdir(app_dir)
except Exception as e:
    print(f"[WARN] Failed to set working directory to {app_dir}: {e}")

# In PyInstaller frozen builds, ensure runtime assets and data directories exist in working dir
if getattr(sys, "frozen", False):
    import shutil
    for folder_name in ("assets", "datasets", "db"):
        target_folder = os.path.join(app_dir, folder_name)
        internal_folder = os.path.join(meipass_dir, folder_name)
        if not os.path.exists(target_folder) and os.path.exists(internal_folder):
            try:
                shutil.copytree(internal_folder, target_folder, dirs_exist_ok=True)
                print(f"[AUTO-RESTORE] Restored {folder_name} from _internal bundle.")
            except Exception as e:
                print(f"[WARN] Failed to auto-restore {folder_name}: {e}")

    layout_file = os.path.join(app_dir, "layout_config.json")
    internal_layout = os.path.join(meipass_dir, "layout_config.json")
    if not os.path.exists(layout_file) and os.path.exists(internal_layout):
        try:
            shutil.copy2(internal_layout, layout_file)
        except Exception:
            pass

    # Ensure writable user save and cache directories exist
    try:
        os.makedirs(os.path.join(app_dir, "db", "saves"), exist_ok=True)
        os.makedirs(os.path.join(app_dir, "db", "cache"), exist_ok=True)
    except Exception as e:
        print(f"[WARN] Failed to create db directories in {app_dir}: {e}")

if app_dir not in sys.path:
    sys.path.insert(0, app_dir)

# Safe stdout/stderr redirection for GUI windowed executables
class NullWriter:
    def write(self, s): pass
    def flush(self): pass
    def reconfigure(self, **kwargs): pass

if sys.stdout is None:
    sys.stdout = NullWriter()
else:
    try:
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass

if sys.stderr is None:
    sys.stderr = NullWriter()
else:
    try:
        sys.stderr.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass

# Handle CLI flags before Pygame display initialization
if len(sys.argv) > 1:
    arg = sys.argv[1].lower()
    if arg in ("--autostart-enable", "--enable-autostart", "-ae"):
        from core.autostart_manager import enable_autostart
        ok, msg = enable_autostart()
        print(f"[AUTOSTART] {msg}")
        sys.exit(0 if ok else 1)
    elif arg in ("--autostart-disable", "--disable-autostart", "-ad"):
        from core.autostart_manager import disable_autostart
        ok, msg = disable_autostart()
        print(f"[AUTOSTART] {msg}")
        sys.exit(0 if ok else 1)
    elif arg in ("--autostart-status", "--status-autostart", "-as"):
        from core.autostart_manager import get_status_text, is_autostart_enabled
        enabled = is_autostart_enabled()
        print(f"[AUTOSTART] Status: {get_status_text()}")
        sys.exit(0 if enabled else 1)
    elif arg in ("--help", "-h"):
        print("Cognitive Play - Educational Games Launcher")
        print("Options:")
        print("  --enable-autostart, --autostart-enable   Register game to launch on Windows boot")
        print("  --disable-autostart, --autostart-disable Remove game from Windows boot")
        print("  --status-autostart, --autostart-status  Check current Windows boot registration")
        print("  --help, -h                              Show this help message")
        sys.exit(0)

# Initialize Pygame and font system before importing any game screens
import pygame
try:
    pygame.mixer.pre_init(frequency=44100, size=-16, channels=2, buffer=512)
except Exception:
    pass
pygame.init()
pygame.font.init()

from core.font_manager import install_font_cache
install_font_cache()

from screens.main_menu import MainMenu


def main():
    # Get display info for fullscreen
    display_info = pygame.display.Info()
    screen_width = display_info.current_w
    screen_height = display_info.current_h

    # Robust multi-tiered display initialization to support various school monitors/GPUs
    screen = None
    flags_attempts = [
        (pygame.NOFRAME, (screen_width, screen_height)),
        (pygame.FULLSCREEN | pygame.SCALED, (screen_width, screen_height)),
        (pygame.FULLSCREEN | pygame.DOUBLEBUF, (screen_width, screen_height)),
        (pygame.FULLSCREEN, (screen_width, screen_height)),
        (pygame.RESIZABLE, (1280, 720)),
        (0, (1280, 720)),
        (0, (1024, 768)),
        (0, (800, 600)),
    ]
    for flags, (w, h) in flags_attempts:
        if w <= 0 or h <= 0:
            continue
        try:
            screen = pygame.display.set_mode((w, h), flags)
            screen_width, screen_height = screen.get_size()
            break
        except Exception:
            continue

    if screen is None:
        screen = pygame.display.set_mode((1280, 720))
        screen_width, screen_height = 1280, 720

    pygame.display.set_caption("Cognitive Maze - Educational Games")

    # Set application window icon (check app_dir, _internal, and paths)
    from core.paths import get_asset_path
    icon_candidates = [
        os.path.join(app_dir, "assets", "images", "icon.png"),
        get_asset_path("images", "icon.png"),
        os.path.join(meipass_dir, "assets", "images", "icon.png"),
    ]
    for icon_path in icon_candidates:
        if icon_path and os.path.exists(icon_path):
            try:
                icon_surf = pygame.image.load(icon_path)
                pygame.display.set_icon(icon_surf)
                break
            except Exception:
                pass

    # Set up clock for FPS
    clock = pygame.time.Clock()

    # Render instant branded splash screen so user has immediate feedback while assets load
    screen.fill((15, 23, 42))
    splash_font = pygame.font.SysFont("Comic Sans MS", 46, bold=True)
    sub_font = pygame.font.SysFont("Comic Sans MS", 20)
    t_surf = splash_font.render("Cognitive Maze", True, (255, 255, 255))
    s_surf = sub_font.render("Loading adventure...", True, (148, 163, 184))
    screen.blit(t_surf, t_surf.get_rect(center=(screen_width // 2, screen_height // 2 - 25)))
    screen.blit(s_surf, s_surf.get_rect(center=(screen_width // 2, screen_height // 2 + 35)))
    pygame.display.flip()
    pygame.event.pump()

    # Create the main menu
    main_menu = MainMenu(screen)

    # In-game screenshot toast notification state (pre-baked on capture to avoid per-frame allocations)
    toast_panel_surf = None
    toast_panel_pos = (0, 20)
    toast_until = 0

    # Game loop
    running = True
    is_minimized = False
    is_active = True

    while running:
        # Handle events
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                from db.save_system import save_student_progress, flush_pending_async_saves
                save_student_progress(main_menu)
                flush_pending_async_saves()
                running = False
            elif event.type == getattr(pygame, 'WINDOWMINIMIZED', -999):
                is_minimized = True
                main_menu.clear_input_states()
            elif event.type == getattr(pygame, 'WINDOWRESTORED', -999):
                is_minimized = False
                main_menu.clear_input_states()
                pygame.key.set_mods(0)
                cur_screen = pygame.display.get_surface()
                if cur_screen is not None and cur_screen is not screen:
                    screen = cur_screen
                    if hasattr(main_menu, 'set_screen'):
                        main_menu.set_screen(screen)
                    else:
                        main_menu.screen = screen
                    screen_width, screen_height = screen.get_size()
            elif event.type == getattr(pygame, 'WINDOWFOCUSLOST', -999):
                is_active = False
                main_menu.clear_input_states()
            elif event.type == getattr(pygame, 'WINDOWFOCUSGAINED', -999):
                is_active = True
                main_menu.clear_input_states()
                pygame.key.set_mods(0)
                pygame.event.pump()
                cur_screen = pygame.display.get_surface()
                if cur_screen is not None and cur_screen is not screen:
                    screen = cur_screen
                    if hasattr(main_menu, 'set_screen'):
                        main_menu.set_screen(screen)
                    else:
                        main_menu.screen = screen
                    screen_width, screen_height = screen.get_size()
            elif event.type == pygame.ACTIVEEVENT:
                # event.state bitmask: 1=mouse focus, 2=input focus, 4=app active (minimized/restored)
                if getattr(event, 'state', 0) & 4:
                    is_minimized = (event.gain == 0)
                    if event.gain == 0:
                        main_menu.clear_input_states()
                    else:
                        pygame.key.set_mods(0)
                        cur_screen = pygame.display.get_surface()
                        if cur_screen is not None and cur_screen is not screen:
                            screen = cur_screen
                            if hasattr(main_menu, 'set_screen'):
                                main_menu.set_screen(screen)
                            else:
                                main_menu.screen = screen
                            screen_width, screen_height = screen.get_size()
                if getattr(event, 'state', 0) & 2:
                    is_active = (event.gain != 0)
                    if event.gain == 0:
                        main_menu.clear_input_states()
                    else:
                        pygame.key.set_mods(0)
                        pygame.event.pump()
            elif event.type == pygame.KEYDOWN and event.key == pygame.K_f:
                _q3 = getattr(main_menu, 'quarter3', None)
                _q3_typing = False
                if getattr(main_menu, 'current_screen', '') == "quarter3" and _q3 is not None and getattr(_q3, "quiz_state", 0) == 1:
                    _qs = getattr(_q3, "quiz_questions", None) or []
                    _qidx = getattr(_q3, "current_question_index", 0)
                    if 0 <= _qidx < len(_qs) and isinstance(_qs[_qidx], dict) and _qs[_qidx].get("q_type") == "identification":
                        _q3_typing = True
                _ss_typing = (
                    getattr(main_menu, 'current_screen', '') == "student_select"
                    and getattr(main_menu, 'student_select', None) is not None
                    and getattr(main_menu.student_select, "search_active", False)
                )
                if _q3_typing or _ss_typing:
                    main_menu.handle_event(event)
                else:
                    pygame.display.toggle_fullscreen()
                    cur_screen = pygame.display.get_surface()
                    if cur_screen is not None and cur_screen is not screen:
                        screen = cur_screen
                        if hasattr(main_menu, 'set_screen'):
                            main_menu.set_screen(screen)
                        else:
                            main_menu.screen = screen
                        screen_width, screen_height = screen.get_size()
            elif event.type == pygame.KEYDOWN and event.key in (pygame.K_F12, pygame.K_PRINT, pygame.K_F2):
                from core.screenshot_manager import capture_screenshot
                filepath, ok = capture_screenshot(screen)
                if ok:
                    toast_font = pygame.font.SysFont("Comic Sans MS", 13, bold=True)
                    t_surf = toast_font.render("📸 Screenshot Saved & Copied to Clipboard!", True, (255, 255, 255))
                    pad_x, pad_y = 16, 8
                    panel_w = t_surf.get_width() + pad_x * 2
                    panel_h = t_surf.get_height() + pad_y * 2
                    toast_panel_surf = pygame.Surface((panel_w, panel_h), pygame.SRCALPHA)
                    pygame.draw.rect(toast_panel_surf, (15, 23, 42, 225), (0, 0, panel_w, panel_h), border_radius=8)
                    pygame.draw.rect(toast_panel_surf, (56, 189, 248), (0, 0, panel_w, panel_h), 2, border_radius=8)
                    toast_panel_surf.blit(t_surf, (pad_x, pad_y))
                    toast_panel_surf = toast_panel_surf.convert_alpha()
                    toast_panel_pos = (screen_width - panel_w - 20, 20)
                    toast_until = pygame.time.get_ticks() + 3000
                    if hasattr(main_menu, 'audio_manager') and main_menu.audio_manager:
                        main_menu.audio_manager.play_sfx("click")
            else:
                main_menu.handle_event(event)

        # Skip rendering when window is minimized or display surface inactive (conserve AMD APU & prevent surface loss crashes)
        display_active = pygame.display.get_active()
        if is_minimized or not display_active:
            clock.tick(15)
            continue

        # Update
        try:
            main_menu.update()
        except Exception as e:
            print(f"[WARN] Error during main_menu.update: {e}")

        # Draw
        try:
            main_menu.draw()

            # Render on-screen screenshot confirmation toast if active
            if toast_until > pygame.time.get_ticks() and toast_panel_surf is not None:
                screen.blit(toast_panel_surf, toast_panel_pos)

            # Update display
            pygame.display.flip()
        except (pygame.error, ValueError, TypeError):
            # Gracefully absorb transient display/surface bit-depth loss during Alt+Tab
            pass

        # Control frame rate
        clock.tick(60)  # 60 FPS

    # Quit the game cleanly: stop camera worker thread before releasing DirectShow capture handle
    try:
        if hasattr(main_menu, 'camera_running'):
            main_menu.camera_running = False
        cam_thread = getattr(main_menu, 'camera_thread', None)
        if cam_thread is not None and cam_thread.is_alive():
            cam_thread.join(timeout=1.0)
        cap = getattr(main_menu, 'cap', None)
        if cap is not None:
            cap.release()
            main_menu.cap = None
    except Exception:
        pass
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.winmm.timeEndPeriod(1)
        except Exception:
            pass
    pygame.quit()
    sys.exit()


if __name__ == '__main__':
    try:
        main()
    except Exception as e:
        import traceback
        import tempfile
        tb = traceback.format_exc()

        # 1. Log crash to application directory if writable
        try:
            crash_log_path = os.path.join(app_dir, "crash_log.txt")
            with open(crash_log_path, "w", encoding="utf-8") as f:
                f.write(tb)
        except Exception:
            pass

        # 2. Log crash to %TEMP% directory (guaranteed writable)
        try:
            temp_log_path = os.path.join(tempfile.gettempdir(), "cognitive_maze_crash.log")
            with open(temp_log_path, "w", encoding="utf-8") as f:
                f.write(tb)
        except Exception:
            pass

        # 3. Native Windows graphical error dialog
        if sys.platform == "win32":
            try:
                import ctypes
                error_summary = str(e) if str(e) else type(e).__name__
                dialog_msg = (
                    f"Cognitive Maze encountered an unexpected error on startup:\n\n"
                    f"{error_summary}\n\n"
                    f"A crash log has been saved to:\n"
                    f"{os.path.join(app_dir, 'crash_log.txt')}"
                )
                ctypes.windll.user32.MessageBoxW(0, dialog_msg, "Cognitive Maze - Startup Error", 0x10)
            except Exception:
                pass
        sys.exit(1)
