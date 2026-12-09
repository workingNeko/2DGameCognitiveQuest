# Changelog — Cognitive Maze

All notable **Changes & Improvements** and **Bug Fixes** for each version of **Cognitive Maze** are documented in this file.

---

## [v2.6.1] — 2026-12-09
### Bug Fixes
- **Uppercase-Only & Wide Custom Font Support (`Kids Magazine.ttf`)**: Updated `SafeFont` in `core/font_manager.py` to detect custom fonts whose lowercase glyph outlines are empty (`minx==maxx==0, miny==maxy==0`) while uppercase glyphs exist, automatically normalizing text to uppercase across both `.render()` and `.size()`. Also normalizes wide cartoon/display custom font scaling against baseline UI widths and disables synthetic SDL bold smear so labels stay sharp and never overflow containers.
- **Camera Gesture Guide Scrolling (Quarters 1–4)**: Added closed-fist grab-and-drag scrolling across `InstructionModal` viewport and scrollbar, enlarged Scroll Up/Down buttons (`38×38 × ui_scale`) with direct fist-hold progress indicators, fixed double-fire / premature modal dismissal during gesture scrolling, and guarded active Guide modals from top-right cloud badge click fallthrough.

---

## [v2.6.0] — 2026-12-09
### Changes & Improvements
- **Settings Font Family & Size Customization**: Added interactive **Text Font Style** (`Comic Sans MS`, `Segoe UI`, `Arial`, `Verdana`, `Tahoma`, `Georgia`) and **Text Font Size** (`Smaller -2`, `Small -1`, `Normal`, `Large +1`, `Larger +2`, `Max +3`) controls in the Main Menu Settings modal, persisted to `db/saves/audio_settings.json` with instant font-cache invalidation (`_FONT_GEN`) and live refresh across menus and in-game UI without text overlap.
- **Dynamic Custom Font Support (`assets/fonts/`)**: Automatically discovers `.ttf` and `.otf` font files dropped into `assets/fonts/` (and `<exe_dir>/assets/fonts/` in frozen builds), exposes them alongside built-in presets in Settings, and loads them from memory (`io.BytesIO`) without OS file-handle locking while preserving explicit asset fonts like `Pixelfont.otf`.

### Bug Fixes
- **Scrollable In-Game Guide (Quarters 1–4)**: Fixed `InstructionModal` event routing in `Quarter1`–`Quarter4` so players can scroll both **up** and **down** cleanly via mouse wheel, keyboard (`Up`/`Down`/`W`/`S`/`PageUp`/`PageDown`/`Home`/`End`), clickable Scroll Up/Down buttons, scrollbar track click, thumb dragging, and hand-gesture fist-hold—without accidentally dismissing the Guide card.
- **Pause Controls Guide Bounds**: Expanded `InGamePauseMenu.draw_controls_guide()` modal height dynamically and clipped scrollable instructions above the Back button to eliminate bottom text overflow.
- **Settings Layout & Test Stability**: Added dynamic Settings popup layout helpers (`_get_settings_layout()`, `autostart_toggle_rect`) and updated `tests/test_autostart.py` to click live layout coordinates cleanly.

---

## [v2.5.6] — 2026-12-03
### Changes & Improvements
- **Grade 2 Readability & Bold Typography**: Increased baseline font legibility for Grade 2 students (`grade2_font_size()`, `fit_font()`, and default bold weight for `>= 11pt` text in `core/font_manager.py`) across quizzes, dialogues, instructions, HUDs, cards, and settings while preserving crisp `< 11pt` badge digits.
- **Responsive Scaled Containers (720p–1080p+)**: Added `get_ui_scale()` (`1.0×` at `1280×720` up to `1.5×` at `1920×1080`) paired with opt-in `get_scaled_font()` in `RPGQuizDialog`, `GBADialogueBox`, `InstructionModal`, `NPCGreetingDialog`, `InGamePauseMenu`, `VictoryReportCard`, `StageSelect` summative modal, `TutorialScreen` skip button, and Quarters 1–4 exploration HUDs so containers and fonts scale together without overflowing.

### Bug Fixes
- **Window & Container Overlap Prevention**: Kept default unscaled `get_font()` / `SysFont()` dimensions exact for fixed-pixel menu/table screens (`MainMenu`, `Settings`, `LeaderboardScreen`, `StudentSelect`, and puzzle boards), fixed `VictoryReportCard.show()` overwriting scaled button bounds with fixed `230px` rects, right-aligned the `MainMenu` `"Make fist to continue..."` prompt dynamically inside the dialogue box, and bounded `LeaderboardScreen` sync status text cleanly between the subtitle and Refresh button.

---

## [v2.5.5] — 2026-12-02
### Changes & Improvements
- **Offline Sync Recovery & Deduplication**: Added automatic student PK re-resolution on foreign-key errors during `Database.sync_offline_results()` without mutating snapshot signatures, and eliminated duplicate `_qid` entries when queued scores are upgraded in place.
- **Main-Thread UI Sync & Reuse**: Deferred `StudentSelect` cloud sync list sorting and menu button rebuilding to `StudentSelect.update()` on the main thread, reused cached `get_ui_font()` inside `Quarter4.draw_key_award_animation()`, and wired `UIStateMachine` to honor `is_world_paused` and `should_dim_world` handler attributes.

### Bug Fixes
- **Summative 1 -> 2 Sequential Unlock & Save Integrity**: Preserved Summative 1 completion across cloud PK resets and background uploads across Terms 1–3, normalized `/` vs `\` async save queue cancellation keys on Windows, guarded `get_save_path()` `None` returns, restored `tutorial_completed` per student on load, and stopped overwriting guardian NPC coordinates when resuming Quarters 2–4.
- **Quarter 3 & Quarter 4 Progression / Drag Fixes**: Prevented completing the final station in Q3 from re-locking an already-solved Fraction Match portal, fixed Q4 Station 5 permanently showing unanswered when Station 6 is absent, synced Q4 `station_npcs["answered"]` for the Pathfinder Guide, and prioritized unplaced puzzle piece dragging over click-to-place on `MOUSEBUTTONDOWN`.
- **StageSelect, HUD & Memory Cleanup**: Fixed `StageSelect` summative modal fist-hold cooldown (`summative_modal_cooldown`), allowed `barriers_lifted` dev cheat to enter Q4 portal, fixed Q2/Q3 out-of-order HUD/minimap counts, fixed `DevCheatManager` headless `.convert_alpha()` and `reset_progress()` integer `progress`, and cleared Q2–Q4 foreground map surfaces (`_fg_walls_surface`, `_fg_trees_surface`) in `cleanup()`.

---

## [v2.5.4] — 2026-12-02
### Changes & Improvements
- **AMD A4-6300 Puzzle 60 FPS Optimization (3.9×–5.0× Faster Puzzle Rendering)**: Eliminated puzzle lag on dual-core school lab APUs (`1MB L2 / 0MB L3`) by capturing a single dimmed `.convert()` frozen world backdrop snapshot when any puzzle opens, skipping 100% of background map/NPC/HUD redraws and eliminating double full-screen `3.68 MB` software alpha blends across Quarters 1–4.
- **Pre-Baked Puzzle Panels, Slots & Zero-Allocation Dragging**: Pre-baked static puzzle modal panels, currency denomination cards, jigsaw/shape boards, lockbox rune rings, and addition rune tablets into `.convert_alpha()` surfaces with zero `pygame.Surface` allocations during active hand-gesture or mouse dragging.
- **Dual-Core Camera Thread Yield Tuning**: Tuned `camera_loop` thread sleep to `3 ms` (`0.003s`) so continuous `320×240` MediaPipe hand tracking cleanly yields shared FPU and L2 cache slices to the Pygame main render thread.
- **Full 4-Wave Reliability & Edge-Case Overhaul**: Hardened cloud/offline queue synchronization, non-regressive best-score persistence, atomic file writes, SafeFont alpha caching, universal pause handling, auto-updater state guards, tutorial/hub navigation, and Quarters 1–4 keyboard/click/timer state transitions.

### Bug Fixes
- **Cached Font Transparency Preservation**: Fixed `SafeFont.render()` stripping `SDL_SRCALPHA` on `_TEXT_SURF_CACHE` hits by restoring per-surface alpha to `255` instead of `None`, preventing solid background boxes behind cached UI labels.
- **Per-Frame Surface Allocation Leaks in Quarter 4**: Replaced per-frame `glow_surf` creation in the Lotus Raft Addition Puzzle and 4-tuple RGBA circle/rect draws in the Ancient Key Lock Puzzle with memoized `.convert_alpha()` surfaces.
- **Modal & Warning Toast Layering Polish**: Ensured exploration HUD cards sit cleanly behind dimmed puzzle modals in Quarters 3–4 and suppressed in-world exploration warning toasts from overlapping active puzzle headers.
- **Sequential Summative Unlock & Cloud Sync Protection (Terms 1–3)**: Fixed cloud sync wiping newly completed Summative 1 slots when cascade resets assign a new student DB PK or while background result uploads are still in flight, cancelled stale 30s async autosaves on slot completion, and kept partial-term `completed_quarters` flags `False` until all available summatives are mastered so Assessment 2–4 unlock and resume reliably across Terms 1, 2, and 3.

---

## [v2.5.3] — 2026-11-17
### Changes & Improvements
- **Alt+Tab Focus Resilience & Borderless Fullscreen**: Re-engineered display initialization to prioritize borderless fullscreen (`pygame.NOFRAME` at native resolution), preventing exclusive Direct3D device resets and eliminating screen flicker during Alt+Tab.
- **Low-Power Background Idle Throttling (AMD APU Optimization)**: Integrated window state tracking (`WINDOWMINIMIZED`, `WINDOWRESTORED`, `WINDOWFOCUSLOST`, `WINDOWFOCUSGAINED`, and `ACTIVEEVENT`) that pauses drawing and throttles frame execution to 15 FPS while minimized, reducing CPU usage to near 0% on target dual-core hardware (AMD A4-6300 APU).
- **Automatic Portal Entry on Final Puzzle Completion**: After finishing the final puzzle in any quarter, the player character automatically walks into the exit portal, eliminating navigation confusion for Grade 2 students.
- **Player Movement Speed Tuning**: Tuned base character movement speed to 2.5 across all quarters and hub exploration for smooth and responsive navigation.
- **Dynamic Assessment Sequential Gating**: Updated assessment modal logic across all terms so newly added teacher assessments (Assessment 2, 3, 4) unlock strictly sequentially after completing prior assessments.

### Bug Fixes
- **Alt+Tab Crash Resolution**: Fixed `ValueError: unsupported surface bit depth (41) for drawing` by installing safe drawing wrappers for all primitives (`rect`, `circle`, `line`, `lines`, `polygon`, `ellipse`), wrapping render/flip calls in exception boundaries, and resynchronizing surface pointers via `set_screen()`.
- **Key Modifier & Gesture State Reset**: Cleared hold timers, gesture states, click-to-move destinations, and middle-mouse camera dragging upon focus loss, resetting `KMOD_ALT` and modifier bits (`pygame.key.set_mods(0)`) to eliminate stuck movement keys.
- **Assessment Selection Score Precision ("20/5" Fix)**: Separated the display of questions answered correctly (e.g. `1/5`) from the 100-point scaled score (e.g. `20 PTS`), eliminating misleading fractional score formatting.
- **Star Tier Rating Normalization**: Dynamically mapped performance star badges to percentage mastery thresholds (3 stars for >= 80%, 2 stars for >= 60%, 1 star for < 60%).

---

## [v2.5.2] — 2026-11-17
### Changes & Improvements
- **Multi-Assessment Quarter Progression Gating**: Enforced that subsequent terms (Term 2, Term 3, Term 4) only unlock once the student has completed *all* available active summative assessments in the current term (e.g. both Assessment 1 & 2 in Term 1), accurately reflecting curriculum pacing and teacher lesson plans.
- **Dynamic Bridge Gating & Adaptive Construction**: Added adaptive bridge construction scaling supporting 1 to 15 questions in Quarter 3 (`Quarter3Maps/map8.txt`), guaranteeing that all aqueduct bridge segments cleanly materialize upon answering mainland challenges.
- **Universal Island/Bridge Reachability Verification**: Integrated a BFS connected-component reachability verification inside `core/dynamic_quiz_manager.py` ensuring newly assigned dynamic question stations are always pathfindable from the initial player starting component.

### Bug Fixes
- **Term 1 & Term 3 Bridge Softlock Fix**: Added strict spatial exclusion bounds on `Quarter1Maps/map1.txt` (`x >= 36, y <= 8`) and `Quarter3Maps/map8.txt` (`x >= 40, y <= 14`) so question NPCs can never spawn across unbuilt bridges or on isolated islands.
- **Startup Indentation Error Resolved**: Fixed an unexpected indentation syntax anomaly in `screens/stageselect.py` (`is_quarter_completed` / `is_quarter_unlocked`).
- **Surface Bit-Depth Crash Prevention**: Fixed 4-tuple RGBA drawing crashes on 16/24-bit displays across all quarter screens by using cached `pygame.SRCALPHA` surfaces.
- **Cloud Sync Thread Isolation**: Hardened background cloud sync workers against wiping local saves in headless test environments.

---

## [v2.5.1] — 2026-11-17
### Changes & Improvements
- **Enlarged Tactical Mini-Map Display (2.45× Area)**: Expanded radar widget container to $280 \times 180\text{ px}$ (with an active internal map display of $256 \times 96\text{ px}$), providing $+145\%$ more visible terrain area, enhanced pathway clarity, and enlarged minimized pill ($124 \times 32\text{ px}$).
- **High-Visibility Question NPC Visual Badges**: Integrated high-contrast pre-rendered solid badges showing station numbers (`1` to `10`) for every question NPC across the map. Active stations feature pulsing golden aura rings, upcoming stations feature vibrant amber-orange badges that never camouflage into dark terrain, and cleared stations feature emerald green checkmark badges.
- **Story & Mentor NPC Indicators**: Added rose-red exclamation mark (`!`) badges on the mini-map for all story and mentor NPCs (Old Man, Bromen, Skeleton Guardian, Knight Guardian).
- **Zero-Allocation Cache Pipeline**: Pre-rendered all font glyphs into `_badge_cache` during level setup, guaranteeing zero heap allocations or GC stalls in the 60 FPS hot loop on low-spec dual-core hardware (AMD A4-6300 APU).

---

## [v2.5.0] — 2026-11-16
### Changes & Improvements
- **Zero-Allocation Tactical Radar Mini-Map**: Built and deployed a high-performance, hardware-accelerated tactical radar mini-map across the Hub World (Stage Select) and Quarters 1–4. Pre-bakes map layout into a hardware surface once on level load ($0.04\text{ms}$ draw time at 60 FPS), featuring camera viewport wireframe, pulsing player hero beacon, real-time question station beacons (active, completed, upcoming), key NPC pins, and exit portal indicators. Supports instant toggle between expanded radar card and minimized pill via `[M]` key or fist gesture/mouse click. Automatically suppresses during modal dialogs and quizzes to eliminate visual overlap.
- **Redesigned Kid-Friendly Assessment Selection Window**: Completely redesigned the Summative Assessment selection window with playful, rounded golden card borders, animated hover glows, native vector iconography (stars, padlocks, checkmarks), large readable typography, and keyboard shortcuts (1–4, Space/Enter, Esc).
- **Celebratory Student Confirmation Box**: Rebuilt the student sign-in confirmation modal with friendly Grade 2 card styling, star medals, avatar icon, and triumphant fanfare audio.
- **Remedial Corridor Barricade & 3-Term Progression**: Disabled the remedial portal and cleanly blocked the northern corridor with authentic wooden barricades, allowing the game to naturally complete and celebrate 100% mastery across the 3 core Terms.
- **Dynamic Summative Progress Denominator**: Updated progress tracking to dynamically compute mastery percentage based on active assigned cloud summatives.

### Bug Fixes
- **Strict Quarter Tag Partitioning**: Ensured questions partition strictly by explicit quarter tag, preventing Term 2 questions from leaking into Term 1 assessments.
- **Replay Loop Prevention**: Allowed replaying completed terms without loop-locking portals.
- **Question Number Clamping**: Safely clamps stages to teacher-assigned question counts without phantom stations.

---

## [v2.0.1] — 2026-11-12
### Changes & Improvements
- **Authentic NPC Randomization Across Stations (Quarters 2, 3 & Summative Assessment)**: Stations scaling up to 15 questions now dynamically randomize NPC guardians from authentic character rosters with no adjacent duplicates (Barrio Vendors in Quarter 2, Number Guardians in Quarter 3, and Water Guardians in Summative Assessment). Proximity greetings, dialogue scripts, portraits, and 8-frame animations resolve cleanly to the assigned guardian, while Quarter 1 retains its authentic original shape sequence.
- **Instant Non-Blocking Student Loading**: Re-engineered student selection screen to read local cached save data instantaneously while initiating authoritative cloud synchronization asynchronously in the background. Completely eliminates main-thread frame drops, stalls, or freezes when browsing the student roster.
- **Accurate Completion Timestamp Cloud Sync**: Ensured quarter grade records retain their exact recorded completion timestamps when synchronizing with cloud endpoints.

### Bug Fixes
- **Ghost Grade & Multi-Alias Save Resolution**: Fixed recurring ghost grades (e.g., student code vs numeric primary key mismatch) by auditing and purging all identifier formats (`18.json`, `2026-001.json`, etc.) across local save files and cloud database sync.
- **Headless Test Guard**: Added environment safeguards preventing automated test suites (`SDL_VIDEODRIVER=dummy`) from inadvertently submitting dummy 100% test scores to production cloud database.

---

## [v2.0.0] — 2026-11-11
### Changes & Improvements
- **Dynamic 15-Question Scaling & Capacity**: Expanded question loading from static 5/6 stations to dynamically support up to 15 questions per quarter/assessment. Integrated a question overflow handler safely clamping inputs exceeding 15, while dynamically adjusting scoring, percentage calculations, 3-star report card evaluations, and `/api/game-results` submissions.
- **Universal NPC Question Mark (`?`) Beacons**: Removed cluttered overhead text badges (`Station X: Name`, `Elder Sage`, etc.) across all quarters. Every unanswered station NPC now features a clean floating question mark beacon (`?`), with gold highlighting for the active target and amber for remaining stations.
- **Answer Status Beacons (`✓` & `✗`)**: Correctly answered stations display a green checkmark beacon (`✓`), while stations answered incorrectly on first try display a red cross beacon (`✗`).
- **Wrong Answer Indicators in Objectives HUD**: Added a prominent crimson indicator pill `[ ✗ {wrong_count} Wrong ]` in the Objectives window header, red status pills with embedded `✗` in the question progress track, and live `{correct_count}✓ {wrong_count}✗` breakdown in the top-left completion status card.
- **Clean Static Corridor Barricades in Stage Select**: Replaced animated sci-fi plasma forcefields, scrolling scanlines, and pulsating crystals with clean, top-down wooden/slate barricades featuring anchor posts and a golden padlock icon (`🔒`). Surfaces are pre-rendered and cached with zero per-frame allocation for smooth 60 FPS performance.
- **Quarter 2 Dialog Anti-Overlap Layout**: Restructured Filipino character stall dialogs and interaction windows in Quarter 2 with non-overlapping bounds, dedicated margins, and a single-dialog controller ensuring NPC greeting boxes and station questions never collide.
- **Strict Background Layering**: Enforced map terrain and wall blocks strictly in background passes, guaranteeing floating beacons, checkmarks, question marks, and HUD elements render seamlessly on the top layer without collision or occlusion.

---

## [v1.2.6] — 2026-11-10
### Changes & Improvements
- **Universal Frozen & Dev Path Resolution (`core.paths`)**: Introduced a centralized path resolution module providing `get_base_dir()`, `get_asset_path()`, `get_db_path()`, `get_dataset_path()`, and `resolve_path()`. Dynamically inspects `sys.frozen`, `sys.executable`, and source trees to reliably anchor the game root across standalone executables, Windows installer paths, and development environments.
- **Redundant Dual-Sync Distribution Pipeline**: Updated `CognitivePlay.spec` and `deploy_desktop.ps1` to mirror `assets`, `db`, and `datasets` to both the application root (`dist/CognitiveMaze/`) and `dist/CognitiveMaze/_internal/`, ensuring fail-safe asset lookups across all execution patterns.
- **Inno Setup Working Directory & Permission Hardening**: Configured `WorkingDir: "{app}"` for all Start Menu and Desktop shortcuts and added full user permissions (`Permissions: users-full`) for `{app}\db`, `{app}\db\saves`, and `{app}\db\cache`, enabling non-admin student accounts in school computer labs to save progress without elevation errors.
- **Automated Standalone Path Resolution Tests**: Added `tests/test_frozen_build_paths.py` to continuously validate path resolution, map parsing, font verification, and frozen binary simulation under CI and local test runs.
- **Copyright & Compliance Notice**: Re-verified application metadata and repository documentation to maintain clear independent educational software status (`Copyright (C) 2026 Cognitive Maze Development Team`).

### Bug Fixes
- **Missing Game Assets & Solid Colored Box Fallbacks**: Fixed a critical issue on other PCs where compiled PyInstaller `onedir` modules in `_internal` used `dirname(dirname(__file__))`, incorrectly resolving to `...\_internal` rather than the game root. This caused tiles, character sprites, map files, and portals to fail existence checks and fall back to solid colored boxes.
- **Shortcut Launch Directory Drift**: Fixed Windows launching installed executables with working directory set to `C:\Windows\System32` or Desktop when launched via `.lnk` shortcuts without an explicit `WorkingDir`.
- **Indentation in Font Helper**: Cleaned up unindented helper import in `Quarter1.get_ui_font()`.

---

## [v1.2.5] — 2026-11-09
### Changes & Improvements
- **Ergonomic 1.4x Camera Cursor Gain**: Tightened active hand-tracking bounds to the center lens sweet-spot (`cam_x = 0.25..0.75`, `cam_y = 0.24..0.76`) so small, comfortable wrist and forearm movements sweep the entire `1280x720` screen effortlessly like a hardware mouse.
- **Zero-Lag Hand Tracking Response**: Retuned `OneEuroFilter` (`min_cutoff=1.15`, `beta=0.075`) and raised 60 FPS inter-frame exponential interpolation rates (`38–60`) for crisp, mouse-speed cursor movement while maintaining sub-pixel resting stillness.
- **Smooth Camera Exploration Walk Speed Ramp**: Replaced the binary `> 160 px` walk-speed threshold with a continuous zero-allocation speed ramp (`1.0x` at `45 px` deadzone scaling smoothly to `1.35x` at `105 px`) across Tutorial, Stage Select, Quarter 1, Quarter 2, Quarter 3, and Quarter 4.
- **Faster Intentional Fist-Drag Breakaway**: Reduced fist-drag breakaway radius from `28 px` to `18 px` for snappier drag interactions in visual puzzles while keeping stationary fist-hold clicks locked cleanly.

### Bug Fixes
- **Triple-Stacked Camera Smoothing & Display-Tick Drag**: Fixed the resting stillness deadband running on every 60 FPS display tick (even between 30 FPS camera frames), which previously damped gentle and moderate hand movements.
- **Windows DirectShow 30 FPS `MJPG` Capture Reset**: Fixed webcam initialization property ordering in `_open_camera()` so `320x240` resolution and single-frame buffering are set prior to `MJPG` and `30 FPS` (with automatic native fallback), preventing UVC drivers from resetting capture streams back to slow `15 FPS YUY2`.
- **Finger-Curl Click Drift**: Anchored fist stabilization to the pre-curl cursor coordinate (`prev_cx, prev_cy`) on transition into `FIST`, eliminating downward palm-centroid nudge (`0.00 px` slip) when curling fingers to click.

---

## [v1.2.4] — 2026-11-09
### Changes & Improvements
- **100% Automatic One-Click In-App Updater**: Replaced manual/browser update flows with a single **`⬇ Update & Restart`** action inside the game that downloads, verifies, silently installs in-place (`/SILENT /SUPPRESSMSGBOXES /NORESTART /CLOSEAPPLICATIONS`), and automatically relaunches `CognitiveMaze.exe` with zero web browser redirects or manual setup wizard steps.
- **Exact Installation Folder Targeting**: Automatic updates detect the exact folder from which `CognitiveMaze.exe` was launched (including Desktop or portable directories via `/DIR`) and upgrade that copy directly.
- **Copyright & Metadata Compliance**: Updated application metadata, leaderboard headers, installer publisher/version resources, and release notes to reflect independent educational software authorship without institutional trademark or endorsement claims.

### Bug Fixes
- **Interrupted Wi-Fi Download Recovery & Integrity Validation**: Added HTTP `Range` byte-resume retries (up to 3 attempts), exact `Content-Length` verification, and HTML captive-portal rejection (`_is_valid_installer_file`) so dropped school Wi-Fi connections never execute truncated installers.
- **Version Badge Formatting & Font Memoization**: Fixed duplicate `vv` version prefix rendering (`vv1.2.3` -> `v1.2.4`) in Settings and Main Menu footer pills, and cached footer pill font instances to avoid per-frame `SysFont` overhead.
- **Clean Webcam & Save Shutdown Handoff**: Ensured student progress saves are flushed and DirectShow camera handles (`cap.release()`) are closed prior to update installation so the relaunched game acquires the camera immediately.
- **User Save & Audio Settings Preservation**: Protected `db\saves\*` (`onlyifdoesntexist`) in `installer.iss` so custom volume settings and local student progress are never overwritten during upgrades.

---

## [v1.2.3] — 2026-11-09
### Changes & Improvements
- **Quarter 3 Sun Temple Fraction Match Mini-Game**: Replaced multi-step Quarter 3 guardian puzzles with a streamlined single-round, 4-card visual fraction matching mini-game (`1/2`, `1/3`, `2/3`, `1/4`, `3/4`) across `map7`, `map8`, and `map9`, supporting closed-fist drag, mouse drag, and two-tap matching.
- **Vercel Grading Portal Sync & Summative Assessment Mapping**: Solidified 100-point assessment mapping across Quarter 1, Quarter 2, Quarter 3, and Summative Assessment with idempotent stage saving and automatic high-score replacement.
- **Build & Rendering Performance Optimization**: Eliminated ~96 MB of duplicate bundled assets (reducing installer size from ~151 MB to ~109 MB) and pre-baked `.convert_alpha()` puzzle/UI surfaces for locked 60 FPS performance.
- **UI Cleanup**: Simplified Settings version label display.

### Bug Fixes
- **Crash-Safe Student Reset Recovery**: Added Write-Ahead Log (`pending_student_restore.json`) protection so power or network interruptions during new-activity resets never strand student records.
- **Cloud Question LaTeX Sanitization**: Fixed raw LaTeX expressions (`\frac`, `\times`, escaped currency symbols) appearing unformatted in live cloud-synced quiz prompts.
- **Autosave Frame-Time Stalls**: Offloaded synchronous disk `fsync` writes from the 60 FPS Pygame main loop to prevent micro-stutters.

---

## [v1.2.2] — 2026-11-07
### Changes & Improvements
- **Built-in Fullscreen Screenshot System (`F12` / `PrtScn` / `F2`)**: Added instant PNG capture to `Pictures\CognitiveMaze` plus direct Windows Clipboard DIB copy (`Ctrl + V` ready) and an on-screen HUD toast without Exclusive Fullscreen black-screen artifacts.
- **In-App Download Progress & Setup Handoff**: Added live percentage, `MB / MB`, and transfer speed tracking inside the Settings modal.
- **Custom Application Icon Integration**: Embedded "The Labyrinth Key" artwork across window titlebars, taskbar icons, desktop shortcuts, and setup binaries.

### Bug Fixes
- **Exclusive Fullscreen Capture Freeze**: Fixed Windows DWM black-frame capture issues when taking screenshots in hardware double-buffered fullscreen mode.
- **Installer File-Lock Conflicts**: Fixed `CognitiveMaze.exe` holding open file handles when launching an update installer by cleanly terminating Pygame prior to setup execution.

---

## [v1.2.1] — 2026-11-07
### Changes & Improvements
- **Streaming In-App Update Downloader**: Introduced background chunked installer streaming inside `UpdateManager` with CPU slice yielding for smooth background downloads.
- **Low-Latency Camera Pipeline**: Enforced single-hand (`num_hands=1`) 320x240 MediaPipe inference and 1.0ms Windows kernel timer granularity (`timeBeginPeriod(1)`).

### Bug Fixes
- **Webcam Tracking Input Lag**: Fixed DirectShow frame-buffer backlog by flushing stale driver frames (`< 2ms` grab check), eliminating hand-cursor delay.
- **School Proxy SSL Verification Failures**: Fixed update-check connection errors behind educational firewalls and older Windows certificate stores via multi-tier SSL context fallback.

---

## [v1.2.0] — 2026-11-06
### Changes & Improvements
- **Windows Setup Installer & Portable Packaging**: Added Inno Setup low-privilege installer (`PrivilegesRequired=lowest`) for school lab PCs alongside standalone portable `.zip` builds.
- **3-Tier Update Discovery**: Added resilient GitHub Releases REST API -> Web Redirect -> Raw `version.json` update checking.

### Bug Fixes
- **Quarter 4 Raft Exit Movement Freeze**: Fixed player movement locking after disembarking from river rafts in Quarter 4.
- **Asset Path Resolution**: Fixed missing button/sprite fallbacks when launching from Windows startup shortcuts with `System32` working directories.
- **Quarter 3 Alignment**: Fixed visual layout alignment in Quarter 3 puzzle overlays.

---

## [v1.0.0] — 2026-11-04
### Changes & Improvements
- **Initial Standalone Release**: Complete 4-stage interactive 2D mathematics adventure covering Quarter 1, Quarter 2, Quarter 3, and Summative Assessment with MediaPipe webcam hand-gesture controls, keyboard/mouse support, universal pause menu, offline-resilient cloud question/grade synchronization, and 60 FPS performance optimizations.

### Bug Fixes
- **Multi-Hand Background Interference**: Added palm-span proximity filtering and multi-hand HUD warnings so background bystanders do not hijack cursor tracking.
- **Offline Evaluation Queueing**: Fixed unprocessable cloud evaluation payloads blocking subsequent offline sync retries.

---

## Copyright & Legal Notice

**Copyright © 2026 Cognitive Maze Development Team. All rights reserved.**

- **Independent Educational Software**: *Cognitive Maze* is an independent academic and educational software project created to support Grade 2 mathematics practice and classroom instruction. It is **not** affiliated with, sponsored by, endorsed by, or an official publication of the Department of Education (DepEd), the Bangko Sentral ng Pilipinas (BSP), Nintendo, or any government agency or third-party trademark owner.
- **Educational Currency Illustrations**: Stylized depictions of Philippine banknotes and coins are specimen educational illustrations used strictly for teaching currency recognition and arithmetic.
- **Open-Source Software Notices**: This software incorporates open-source components licensed under their respective terms, including Python (PSF License), Pygame (LGPL v2.1), OpenCV (Apache License 2.0), NumPy (BSD License), and Google MediaPipe (Apache License 2.0).
