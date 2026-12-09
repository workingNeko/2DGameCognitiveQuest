# screens/quarter2.py - Quarter 2 Map Handler (map2.txt)

import pygame
import os
import sys
import cv2
import numpy as np
import time
import math
import random
from .map_loader import MapLoader
from core.paths import get_base_dir
from core.camera_system import LoLCamera
from core.visual_effects import (
    DustParticleSystem,
    draw_beacon_marker,
    draw_aura_glow,
    draw_npc_ground_pedestal,
    draw_npc_overhead_badge,
    build_composite_title_letters,
    draw_composite_title_wave,
)
from core.state_machine import State, UIStateMachine
from core.npc_scripts import get_map_instructions, get_station_script, get_mentor_script
from core.npc_dialog_system import InstructionModal, NPCGreetingDialog
from core.philippine_currency import (
    get_randomized_quarter2_currency_pool,
    render_currency_token,
    render_banknote_surface,
    render_coin_surface,
    PHILIPPINE_CURRENCY
)

from db.save_system import save_student_progress

try:
    from db import db
except ImportError:
    try:
        from db.connect_db import db
    except ImportError:
        db = None

# ============================================================
# SETTINGS
# ============================================================
TILE_SIZE = 32
FPS = 60
SPEED = 2.5

# Camera zoom settings - PERMANENT ZOOM
ZOOM = 1.50  # Fixed zoom level

# Portal settings
PORTAL_SIZES = {
    'right': (1, 3),  # 1 tile wide, 3 tiles tall (vertical portal strip against right wall)
    'left': (1, 3),   # 1 tile wide, 3 tiles tall (vertical portal strip against left wall)
    'up': (3, 1),     # 3 tiles wide, 1 tile tall (horizontal portal strip against top wall)
    'down': (3, 1)    # 3 tiles wide, 1 tile tall (horizontal portal strip against bottom wall)
}


class Quarter2:
    def __init__(self, screen, main_menu, map_name, summative_num=1):
        self.screen = screen
        self.main_menu = main_menu
        self.width, self.height = screen.get_size()
        self.map_name = map_name  # 'map2.txt'
        self.summative_num = summative_num
        self.is_quiz_map = True

        # ============================================================
        # GESTURE SYSTEM - USE MAIN MENU'S DATA
        # ============================================================
        self.cursor_pos = (self.width // 2, self.height // 2)
        self.current_gesture = "NO HAND"
        self.fist_start_time = 0
        self.CLICK_HOLD_TIME = 0.9
        self.click_ready = False
        self.hand_detected = False
        self.fist_closed = False

        # For tracking clicks to prevent multiple triggers
        self.last_click_time = 0
        self.click_cooldown = 0.5

        # 10-Minute Stage Timer
        self.stage_time_limit = 600.0
        self.stage_time_remaining = 600.0
        self.time_up_dialog_active = False
        self.timer_warning_played = False

        # Strict UI & Input Layering Pushdown Automata (PDA)
        self.state_machine = UIStateMachine(initial_state=State.Exploration, host=self)

        # Universal In-Stage Pause Menu
        from core.pause_menu import InGamePauseMenu
        self.pause_menu = InGamePauseMenu(self.screen, self.width, self.height, self.main_menu, self.return_to_stage_select, restart_callback=self.restart_level, state_machine=self.state_machine)

        # Philippine Currency Puzzle Subsystem (Normal In-Engine Puzzle)
        self.currency_puzzle = None

        # 3-Star Victory Report Card & Celebration Particles
        from core.report_card import VictoryReportCard, CelebrationParticleSystem
        self.celebration_particles = CelebrationParticleSystem()
        self.victory_card = VictoryReportCard(self.screen, self.width, self.height, self.main_menu,
                                              quarter_id="quarter2",
                                              replay_callback=self.restart_level,
                                              continue_callback=self.finish_and_return_to_hub)

        # Universal RPG Quest Question Dialog
        from core.quiz_dialog import RPGQuizDialog
        self.quiz_dialog = RPGQuizDialog(self.screen, self.width, self.height, getattr(self.main_menu, 'audio_manager', None))

        # Resolve Student Player Name
        self.player_name = "Student"
        if hasattr(self.main_menu, 'selected_student') and self.main_menu.selected_student:
            st = self.main_menu.selected_student
            full = f"{st.get('first_name', '')} {st.get('last_name', '')}".strip()
            self.player_name = full or st.get('first_name') or st.get('username') or "Student"

        # NPC Instruction Modal & Proximity Greeting Dialog System
        self.instruction_modal = InstructionModal(self.screen, self.width, self.height)
        self.greeting_dialog = NPCGreetingDialog(self.screen, self.width, self.height)
        self.guide_btn_rect = self.pause_menu.get_guide_btn_rect()
        self.fist_progress = 0.0

        # Dialog Button Interaction Rectangles
        self.wrong_btn_rect = None
        self.correct_btn_rect = None
        self.out_of_tries_btn_rect = None
        self.victory_btn_rect = None
        self.currency_trial_start_btn_rect = None
        self.currency_puzzle_continue_btn_rect = None
        self.currency_puzzle_reset_btn_rect = None

        # Philippine Currency Matching Puzzle & Knight Guardian States
        self.currency_puzzle_active = False
        self.currency_puzzle_solved = False
        self.currency_puzzle_solved_time = 0
        self.currency_puzzle_all_placed = False
        self.currency_puzzle_slots = []
        self.currency_puzzle_pieces = []
        self.dragged_currency_piece = None
        self.currency_drag_offset_x = 0
        self.currency_drag_offset_y = 0
        self.currency_hovered_piece = None
        self.currency_hovered_slot = None
        self.currency_sparkles = []
        self._currency_panel_surf = None
        self._currency_panel_key = None
        self._puzzle_backdrop_surf = None
        self._currency_btn_cache = {}
        self._currency_shadow_cache = {}

        # Visual Effects & Dust Footsteps
        self.dust_particles = DustParticleSystem(max_particles=30)
        
        # Guardian Knight State: 0 = waiting for stations, 1 = guarding portal, 2 = trial prompt modal, 3 = puzzle active, 4 = victory speech, 5 = portal unlocked
        self.guardian_knight_state = 0
        self.guardian_knight_proximity_cooldown = 0
        self.guardian_knight_btn_rect = None

        # Dynamic Hierarchy Pathfinder & Starlight Visual Trail Guide
        from core.pathfinder_guide import QuestPathfinderGuide
        self.path_guide = QuestPathfinderGuide(self, quarter_id="quarter2", theme="fiesta")

        # Show Initial Map Instructions Popup
        if getattr(self, 'greeting_dialog', None):
            self.greeting_dialog.hide()
        map_instr = get_map_instructions(self.map_name, self.player_name)
        self.instruction_modal.show(map_instr)

        # Performance Caches
        self._scaled_tile_cache = {}
        self._scaled_sprite_cache = {}
        self._dim_overlay = None

        # ============================================================
        # PATHS
        # ============================================================
        self.BASE_DIR = get_base_dir()

        self.PLAYER_PATH = os.path.join(
            self.BASE_DIR,
            "assets",
            "images",
            "sprites",
            "objects",
            "player"
        )

        self.OBJECTS_PATH = os.path.join(
            self.BASE_DIR,
            "assets",
            "images",
            "sprites",
            "objects",
            "tiles"
        )

        self.PORTAL_PATH = os.path.join(
            self.BASE_DIR,
            "assets",
            "images",
            "sprites",
            "objects",
            "portal"
        )


        self.NPC_PATH_OLDMAN = os.path.join(
            self.BASE_DIR,
            "assets",
            "images",
            "sprites",
            "objects",
            "NPC",
            "oldman"
        )

        self.NPC_PATH_SKELETON = os.path.join(
            self.BASE_DIR,
            "assets",
            "images",
            "sprites",
            "objects",
            "NPC",
            "skeleton"
        )

        self.NPC_PATH_KNIGHT = os.path.join(
            self.BASE_DIR,
            "assets",
            "images",
            "sprites",
            "objects",
            "NPC",
            "knight"
        )

        # ============================================================
        # MAP LOADER
        # ============================================================
        self.map_loader = MapLoader(self.BASE_DIR)
        self.current_map_name = map_name

        # Load the specified map
        if not self.map_loader.load_map(map_name):
            print(f"[FAIL] Failed to load {map_name}")
            self._create_default_map()
        else:
            # Use the loaded map data
            self.game_map = self.map_loader.game_map
            self.ROWS = self.map_loader.rows
            self.COLS = self.map_loader.cols
            self.MAP_WIDTH = self.COLS * TILE_SIZE
            self.MAP_HEIGHT = self.ROWS * TILE_SIZE
            self.current_map_name = self.map_loader.current_map_name

            # Get NPC positions from map loader
            self.npc_positions_data = self.map_loader.npc_positions

            # Replace NPC markers with walkable tiles for rendering
            self.render_map = self.map_loader.replace_npc_markers_with_walkable_tiles()

        # ============================================================
        # CAMERA
        # ============================================================
        self.lol_camera = LoLCamera(self.width, self.height, zoom=ZOOM)
        self.camera_x = 0
        self.camera_y = 0

        # ============================================================
        # LOAD TILE IMAGES
        # ============================================================
        self.tile_images = self.load_tile_images()
        self.fallback_tile = self.tile_images.get('street_asphalt_0', self.tile_images.get('G'))
        if not self.fallback_tile:
            self.fallback_tile = pygame.Surface((TILE_SIZE, TILE_SIZE))
            self.fallback_tile.fill((40, 45, 55))

        # ============================================================
        # WALKABLE TILES
        # ============================================================
        self.WALKABLE_TILES = {"G", "#", "1", "2", "3", "4", "5", "6", "7", "8", "P", "r", "l", "u", "d", "L", "H", "I", "a", "b", "c", "g", "h", "i", "F"}

        # ============================================================
        # LOAD PLAYER SPRITES
        # ============================================================
        self.player_sprites = self.load_player_sprites()
        self.anim_frame = 0
        self.anim_timer = 0

        # ============================================================
        # LOAD NPC SPRITES
        # ============================================================

        # Oldman NPC (static)
        self.npc_oldman_sprite = None
        self.npc_oldman_x = 0
        self.npc_oldman_y = 0
        self.npc_oldman_tile_x = 0
        self.npc_oldman_tile_y = 0
        self.npc_oldman_found = False

        # Skeleton NPC (static)
        self.npc_skeleton_sprite = None
        self.npc_skeleton_x = 0
        self.npc_skeleton_y = 0
        self.npc_skeleton_tile_x = 0
        self.npc_skeleton_tile_y = 0
        self.npc_skeleton_found = False

        # Knight NPC (static & interactive)
        self.npc_knight_sprite = None
        self.npc_knight_x = 0
        self.npc_knight_y = 0
        self.npc_knight_tile_x = 0
        self.npc_knight_tile_y = 0
        self.npc_knight_found = False
        self.npc_knight_left_sprites = []
        self.npc_knight_down_sprites = []
        self.npc_knight_right_sprites = []
        self.npc_knight_up_sprites = []
        self.npc_knight_dir = "down"
        self.npc_knight_anim_frame = 0
        self.npc_knight_anim_timer = 0

        # Star NPC (for Station 5)
        self.npc_star_sprites = []
        self.npc_star_anim_frame = 0
        self.npc_star_anim_timer = 0

        # Distinct Filipino Character NPCs for Stations 1 to 5 (Generalized for dynamic DB questions)
        if self.map_name == "map5.txt":
            self.station_npc_info = {
                1: {
                    "name": "Station 1",
                    "title": "Station 1: Bamboo Post Builder",
                    "dialog_title": "Bahay Kubo Bamboo Posts Challenge",
                    "wrong_encouragement": "Bamboo Stilts - Try Again",
                    "correct_praise": "Bamboo Posts Erected! - Well Done",
                    "target_math": "Building Bamboo Foundation Posts",
                    "frames": [],
                    "anim_frame": 0,
                    "anim_timer": 0
                },
                2: {
                    "name": "Station 2",
                    "title": "Station 2: Sawali Wall Weaver",
                    "dialog_title": "Bahay Kubo Woven Walls Challenge",
                    "wrong_encouragement": "Woven Sawali - Try Again",
                    "correct_praise": "Sawali Walls Assembled! - Well Done",
                    "target_math": "Weaving Traditional Sawali Bamboo Walls",
                    "frames": [],
                    "anim_frame": 0,
                    "anim_timer": 0
                },
                3: {
                    "name": "Station 3",
                    "title": "Station 3: Window & Door Maker",
                    "dialog_title": "Bahay Kubo Windows & Door Challenge",
                    "wrong_encouragement": "Window Frames - Try Again",
                    "correct_praise": "Windows & Door Fitted! - Well Done",
                    "target_math": "Crafting Wooden Windows and Main Door",
                    "frames": [],
                    "anim_frame": 0,
                    "anim_timer": 0
                },
                4: {
                    "name": "Station 4",
                    "title": "Station 4: Thatched Nipa Weaver",
                    "dialog_title": "Bahay Kubo Thatched Roof Challenge",
                    "wrong_encouragement": "Nipa Roof - Try Again",
                    "correct_praise": "Nipa Roof Complete! - Well Done",
                    "target_math": "Thatching the Sloped Nipa Palm Roof",
                    "frames": [],
                    "anim_frame": 0,
                    "anim_timer": 0
                },
                5: {
                    "name": "Station 5",
                    "title": "Station 5: Wooden Ladder Craftsman",
                    "dialog_title": "Bahay Kubo Wooden Ladder Challenge",
                    "wrong_encouragement": "Ladder Steps - Try Again",
                    "correct_praise": "Bahay Kubo Completed! - Well Done",
                    "target_math": "Constructing the Entrance Bamboo Ladder",
                    "frames": [],
                    "anim_frame": 0,
                    "anim_timer": 0
                }
            }
        else:
            self.station_npc_info = {
                1: {
                    "name": "Station 1",
                    "title": "Station 1: Aling Nena (Sari-Sari Store)",
                    "dialog_title": "Sari-Sari Store Challenge",
                    "wrong_encouragement": "Sari-Sari Store - Try Again",
                    "correct_praise": "Salamat! Ang galing mo naman!",
                    "target_math": "Sari-Sari Store Shopping Challenge",
                    "frames": [],
                    "anim_frame": 0,
                    "anim_timer": 0
                },
                2: {
                    "name": "Station 2",
                    "title": "Station 2: Mang Pedring (Sorbetes Cart)",
                    "dialog_title": "Sorbetes Cart Challenge",
                    "wrong_encouragement": "Sorbetes Cart - Try Again",
                    "correct_praise": "Super! Scoop of Math Success!",
                    "target_math": "Delicious Sorbetes Challenge",
                    "frames": [],
                    "anim_frame": 0,
                    "anim_timer": 0
                },
                3: {
                    "name": "Station 3",
                    "title": "Station 3: Kuya Jomar (Jeepney Terminal)",
                    "dialog_title": "Jeepney Terminal Challenge",
                    "wrong_encouragement": "Jeepney Terminal - Try Again",
                    "correct_praise": "Ayos! Next Stop: Math Mastery!",
                    "target_math": "Jeepney Route & Fare Challenge",
                    "frames": [],
                    "anim_frame": 0,
                    "anim_timer": 0
                },
                4: {
                    "name": "Station 4",
                    "title": "Station 4: Ate Maria (Market Fruit Stand)",
                    "dialog_title": "Market Fruit Stand Challenge",
                    "wrong_encouragement": "Fruit Stand - Try Again",
                    "correct_praise": "Tumpak! Perfectly Balanced!",
                    "target_math": "Sweet Guimaras Mangoes Challenge",
                    "frames": [],
                    "anim_frame": 0,
                    "anim_timer": 0
                },
                5: {
                    "name": "Station 5",
                    "title": "Station 5: Mang Carding (Parol Workshop)",
                    "dialog_title": "Fiesta Parol Workshop Challenge",
                    "wrong_encouragement": "Parol Workshop - Try Again",
                    "correct_praise": "Mabuhay! Lanterns Shine Bright!",
                    "target_math": "Festive Bamboo Parol Challenge",
                    "frames": [],
                    "anim_frame": 0,
                    "anim_timer": 0
                }
            }

        # ============================================================
        # LOAD STATIC NPC SPRITES
        # ============================================================
        self.load_static_npc_sprites()

        # Randomize initial stations from authentic 5 Filipino characters
        if hasattr(self, 'station_npc_info') and hasattr(self, 'base_filipino_sprites'):
            init_chars = [1, 2, 3, 4, 5]
            random.shuffle(init_chars)
            for idx, num in enumerate(sorted(self.station_npc_info.keys())):
                char_id = init_chars[idx % len(init_chars)]
                self.station_npc_info[num]["char_id"] = char_id
                if char_id in self.base_filipino_sprites:
                    self.station_npc_info[num]["frames"] = list(self.base_filipino_sprites[char_id])

        # ============================================================
        # SPAWN PLAYER AND FIND NPCS
        # ============================================================
        self.player_x = 0
        self.player_y = 0
        self.player_dir = "down"

        # Spawn player at 'P' position from map
        if self.map_loader.player_start:
            start_x, start_y = self.map_loader.player_start
            self.player_x = start_x * TILE_SIZE
            self.player_y = start_y * TILE_SIZE
            print(f"Player spawned at: ({start_x}, {start_y})")
        else:
            # Fallback: find P in map
            for y, row in enumerate(self.game_map):
                for x, c in enumerate(row):
                    if c == "P":
                        self.player_x = x * TILE_SIZE
                        self.player_y = y * TILE_SIZE
                        print(f"Player spawned at: ({x}, {y})")
                        break
                if self.player_x != 0:
                    break
        for y, row in enumerate(self.render_map):
            if "P" in row:
                self.render_map[y] = row.replace("P", "G")
        # Initialize NPC positions from map data
        self._init_npc_positions()

        # Snap camera directly to player spawn
        self.lol_camera.snap_to(self.player_x, self.player_y, TILE_SIZE, self.MAP_WIDTH, self.MAP_HEIGHT)
        self.camera_x = self.lol_camera.camera_x
        self.camera_y = self.lol_camera.camera_y

        # ============================================================
        # LOAD PORTALS
        # ============================================================
        self.portals = []
        self.portal_frames_cache = self.load_portal_frames()
        self.load_static_portals()

        # Teleport cooldown
        self.teleport_cooldown = 0
        self.TELEPORT_COOLDOWN_TIME = 1.0

        # Goal portal tracking - for map2.txt the goal is 'up' portal
        self.goal_portal_direction = self.portals[0].direction if self.portals else 'up'

        # Seamless portal warp transition variables
        self.warp_out_active = False
        self.warp_out_timer = 0.0
        self.warp_out_duration = 0.65

        # ============================================================
        # UI & TYPOGRAPHY TOKENS (Complete Philippine Peso P Support)
        # ============================================================
        self.font_family = ["Segoe UI", "Tahoma", "Verdana", "Calibri", "Arial"]
        self.show_info = False
        self.font = self.get_ui_font(16)
        self.small_font = self.get_ui_font(12)

        # High-Resolution Modal Dialog Typography Tokens (Enlarged for Grade 2 Accessibility)
        self.dialog_header_font = self.get_ui_font(24, bold=True)
        self.dialog_q_font = self.get_ui_font(19, bold=True)
        self.dialog_choice_font = self.get_ui_font(20, bold=True)
        self.dialog_badge_font = self.get_ui_font(22, bold=True)
        self.dialog_hint_font = self.get_ui_font(17, bold=True)
        self.dialog_stat_font = self.get_ui_font(16, bold=True)

        # 50:50 Wizard Hint & Option Elimination Tracking
        self.eliminated_choices = set()
        self.wrong_feedback_msg = ""

        # Festive Speed Rush & Celebration Particles
        self.speed_boost_timer = 0.0
        self.fiesta_sparkles = []

        # In-World Floating Barrio Banner System
        self.banner_text = ""
        self.banner_sub = ""
        self.banner_timer = 0.0

        # Traditional Bahay Kubo Progressive Construction (Map 5 specific)
        self.kubo_pieces_collected = 0
        self.kubo_tile_x = 14
        self.kubo_tile_y = 3
        self.camera_pan_active = False
        self.camera_pan_start_time = 0
        self.pan_start_cam_x = 0
        self.pan_start_cam_y = 0
        self.kubo_piece_placed_in_pan = False
        self.award_anim_active = False
        self.award_anim_piece_idx = 0
        self.award_anim_start_time = 0
        self.kubo_construction_particles = []

        self.kubo_pieces_info = {
            1: {
                "title": "HALIGI AT SAHIG (BAMBOO STILTS & FLOOR)",
                "sub": "4 Sturdy Bamboo Stilts & Slatted Floor Platform Erected!",
                "math": "Unit Fraction: 1/4 Completed",
                "color": (217, 119, 6)
            },
            2: {
                "title": "DINDING NA SAWALI (WOVEN WALLS)",
                "sub": "Hand-woven Bamboo Slat Lattice Walls Installed!",
                "math": "Division: 20 / 4 = 5 Completed",
                "color": (180, 83, 9)
            },
            3: {
                "title": "BINTANANG CAPIZ (SHELL WINDOWS)",
                "sub": "Authentic Sliding Capiz Shell Windows Attached!",
                "math": "3D Solids: Cone, Cylinder, Cube Completed",
                "color": (251, 191, 36)
            },
            4: {
                "title": "BUBONG NA PAWID (NIPA THATCH ROOF)",
                "sub": "High-pitched Palm Leaf Thatched Roof Placed!",
                "math": "Clock Time: 8:30 AM Completed",
                "color": (161, 98, 7)
            },
            5: {
                "title": "HAGDAN AT BALKONAHE (LADDER & FIESTA FLAGS)",
                "sub": "Bamboo Entryway Ladder, Porch & Fiesta Banderitas!",
                "math": "Perimeter: 16m Garden Completed",
                "color": (34, 197, 94)
            }
        }

        # Synthesize Zero-Dependency Sound Effects
        self.load_puzzle_sounds()

        # Clock for delta time
        self.clock = pygame.time.Clock()
        self.frame_counter = 0

        # Completion flag
        self.completed = False

        # Tile animation variables
        self.tile_anim_timer = 0
        self.tile_anim_frame = 0

        # Scan map for quiz stations 1, 2, 3, 4, 5
        self.quiz_stations = {}
        for y, row in enumerate(self.game_map):
            for x, c in enumerate(row):
                if c in ['1', '2', '3', '4', '5']:
                    num = int(c)
                    self.quiz_stations[num] = (x, y)
                    print(f"[LOC] Quiz Station {num} found at: ({x}, {y})")

        # Station Standby Directions
        self.station_directions = {
            1: "right",
            2: "right",
            3: "right",
            4: "right",
            5: "right"
        }
        self.npc_knight_path = []
        self.npc_knight_path_index = 0
        # Knight Guardian is stationed at the exit portal via load_static_portals()
        if not getattr(self, 'npc_knight_found', False):
            if 1 in self.quiz_stations:
                self.npc_knight_tile_x, self.npc_knight_tile_y = self.quiz_stations[1]
                self.npc_knight_x = self.npc_knight_tile_x * TILE_SIZE
                self.npc_knight_y = self.npc_knight_tile_y * TILE_SIZE
                self.npc_knight_found = True
        print(f"[STORE] Barangay Characters spawned at Quiz Stations 1-5; Knight Guardian guarding Exit Portal")

        # Quiz state variables
        self.quiz_state = 0  # 0: waiting proximity, 1: dialog Q, 2: wrong try again, 3: correct phrase transition, 4: out of tries reveal, 5: final speech, 6: quiz complete
        self.quiz_station_index = 1  # current station (1-5)
        self.current_question_index = 0
        self.first_attempt_correct = {1: True, 2: True, 3: True, 4: True, 5: True}
        self.station_attempts = {1: 0, 2: 0, 3: 0, 4: 0, 5: 0}
        self.selected_choice_index = -1  # choice highlighted
        self.npc_knight_dir = self.station_directions.get(1, "right")

        # Correct answer random responses
        self.current_correct_phrase = ""
        self.correct_phrases = [
            "Great job! Your math calculation is accurate!",
            "Awesome! Let's head to the next barrio stall!",
            "Well done! The Barrio Fiesta continues!"
        ]

        # ============================================================
        # AREA TITLE ANIMATION
        # ============================================================
        self.title_elapsed = 0.0
        self.title_duration = 5.0
        self.title_active = True

        # Load Pixelfont
        self.pixel_font_path = os.path.join(self.BASE_DIR, "assets", "fonts", "Pixelfont.otf")
        self.pixel_font_size = 72
        try:
            self.title_font = pygame.font.Font(self.pixel_font_path, self.pixel_font_size)
        except Exception:
            self.title_font = pygame.font.SysFont("Consolas", self.pixel_font_size, bold=True)

        self.title_text = "Barrios' Fiesta"
        self.title_spacing = 12

        self.title_text_color = (255, 255, 255) # White
        self.title_outline_color = (0, 0, 0) # Black outline
        self.title_glow_color = (180, 180, 180) # Grey glow

        # Pre-render composite letters (1 surface per letter, zero per-frame copies)
        self.title_letters = build_composite_title_letters(
            self.title_text,
            self.title_font,
            self.title_text_color,
            self.title_outline_color,
            self.title_glow_color,
        )
        self.title_total_width = sum(l["width"] for l in self.title_letters) + self.title_spacing * (len(self.title_text) - 1)

        # Cloud-authoritative Questions List (0..N active cloud questions)
        self.quiz_questions = []
        self.active_station_count = 0

        # Sync questions strictly from the cloud / cloud cache
        self.load_database_questions()
        self.build_prerendered_map()

        print(f"[OK] Quarter2 initialized with map: {self.map_name}")
        print(f"   Goal portal: {self.goal_portal_direction}")
        print(f"   Portals loaded: {len(self.portals)}")

        # Tactical Radar Mini-Map
        from core.minimap import MiniMap
        self.minimap = MiniMap(
            self.game_map,
            walkable_tiles=self.WALKABLE_TILES,
            tile_size=TILE_SIZE,
            screen_width=self.width,
            screen_height=self.height,
            width=280,
            height=180,
            theme="kalye",
            position="bottom_right",
            margin_y=18,
        )


    # ============================================================
    # DATABASE INTEGRATION
    # ============================================================
    def load_database_questions(self, questions_override=None):
        if not self.is_quiz_map:
            self.active_station_count = 0
            return

        from db.connect_db import map_cloud_questions
        mapped_questions = []
        if questions_override is not None:
            mapped_questions = list(questions_override)
        else:
            try:
                if db:
                    s_num = getattr(self, 'summative_num', 1)
                    questions_result = db.get_questions(quarter=2, summative=s_num, force_refresh=True)
                    mapped_questions = map_cloud_questions(
                        questions_result,
                        default_hint="Count and compare the barrio quantities carefully!"
                    )
            except Exception as e:
                print(f"[WARN] Exception loading cloud questions for Quarter 2: {e}")

        # Strict error handler and ceiling: accepts up to 15 questions only
        from core.dynamic_quiz_manager import validate_and_clamp_questions
        mapped_questions = validate_and_clamp_questions(mapped_questions, quarter_num=2)

        # Dynamically allocate extra stations if webapp provides more questions
        if mapped_questions and len(mapped_questions) > len(self.quiz_stations):
            from core.dynamic_quiz_manager import allocate_dynamic_stations
            forbidden = set()
            if hasattr(self, 'player_x') and hasattr(self, 'player_y'):
                forbidden.add((int(self.player_x // TILE_SIZE), int(self.player_y // TILE_SIZE)))
            if hasattr(self, 'npc_knight_tile_x') and hasattr(self, 'npc_knight_tile_y'):
                for dx in range(-1, 2):
                    for dy in range(-1, 2):
                        forbidden.add((self.npc_knight_tile_x + dx, self.npc_knight_tile_y + dy))
            if hasattr(self, 'portals'):
                for p in self.portals:
                    tx = getattr(p, 'tile_x', getattr(p, 'x', 0))
                    ty = getattr(p, 'tile_y', getattr(p, 'y', 0))
                    for dx in range(-1, 2):
                        for dy in range(-1, 2):
                            forbidden.add((tx + dx, ty + dy))
            self.quiz_stations = allocate_dynamic_stations(
                self.game_map,
                self.quiz_stations,
                len(mapped_questions),
                forbidden_tiles=forbidden
            )

        sorted_ids = sorted(self.quiz_stations.keys())
        active_count = min(len(sorted_ids), len(mapped_questions))
        active_ids = sorted_ids[:active_count]

        vendor_names_pool = [
            "Sari-Sari Vendor", "Sorbetes Cart", "Jeepney Terminal", "Fruit Stand", "Parol Workshop",
            "Kakanin Seller", "Bibingka Stand", "Buko Juice Vendor", "Fish Merchant", "Rice Merchant",
            "Puto Bumbong Chef", "Taho Vendor", "Capiz Artisan", "Pandesal Baker", "Barrio Kapitan"
        ]

        templates_map5 = {
            1: {"name": "Bamboo Post Builder", "title": "Bamboo Post Builder", "dialog_title": "Bahay Kubo Bamboo Posts Challenge", "wrong_encouragement": "Bamboo Stilts - Try Again", "correct_praise": "Bamboo Posts Erected! - Well Done", "target_math": "Building Bamboo Foundation Posts"},
            2: {"name": "Sawali Wall Weaver", "title": "Sawali Wall Weaver", "dialog_title": "Bahay Kubo Woven Walls Challenge", "wrong_encouragement": "Woven Sawali - Try Again", "correct_praise": "Sawali Walls Assembled! - Well Done", "target_math": "Weaving Traditional Sawali Bamboo Walls"},
            3: {"name": "Window & Door Maker", "title": "Window & Door Maker", "dialog_title": "Bahay Kubo Windows & Door Challenge", "wrong_encouragement": "Window Frames - Try Again", "correct_praise": "Windows & Door Fitted! - Well Done", "target_math": "Crafting Wooden Windows and Main Door"},
            4: {"name": "Thatched Nipa Weaver", "title": "Thatched Nipa Weaver", "dialog_title": "Bahay Kubo Thatched Roof Challenge", "wrong_encouragement": "Nipa Roof - Try Again", "correct_praise": "Nipa Roof Complete! - Well Done", "target_math": "Thatching the Sloped Nipa Palm Roof"},
            5: {"name": "Wooden Ladder Craftsman", "title": "Wooden Ladder Craftsman", "dialog_title": "Bahay Kubo Wooden Ladder Challenge", "wrong_encouragement": "Ladder Steps - Try Again", "correct_praise": "Bahay Kubo Completed! - Well Done", "target_math": "Constructing the Entrance Bamboo Ladder"}
        }

        templates_barrio = {
            1: {"name": "Aling Nena (Sari-Sari Store)", "title": "Aling Nena (Sari-Sari Store)", "dialog_title": "Sari-Sari Store Challenge", "wrong_encouragement": "Sari-Sari Store - Try Again", "correct_praise": "Salamat! Ang galing mo naman!", "target_math": "Sari-Sari Store Shopping Challenge"},
            2: {"name": "Mang Pedring (Sorbetes Cart)", "title": "Mang Pedring (Sorbetes Cart)", "dialog_title": "Sorbetes Cart Challenge", "wrong_encouragement": "Sorbetes Cart - Try Again", "correct_praise": "Super! Scoop of Math Success!", "target_math": "Delicious Sorbetes Challenge"},
            3: {"name": "Kuya Jomar (Jeepney Terminal)", "title": "Kuya Jomar (Jeepney Terminal)", "dialog_title": "Jeepney Terminal Challenge", "wrong_encouragement": "Jeepney Terminal - Try Again", "correct_praise": "Ayos! Next Stop: Math Mastery!", "target_math": "Jeepney Route & Fare Challenge"},
            4: {"name": "Ate Maria (Market Fruit Stand)", "title": "Ate Maria (Market Fruit Stand)", "dialog_title": "Market Fruit Stand Challenge", "wrong_encouragement": "Fruit Stand - Try Again", "correct_praise": "Tumpak! Perfectly Balanced!", "target_math": "Sweet Guimaras Mangoes Challenge"},
            5: {"name": "Mang Carding (Parol Workshop)", "title": "Mang Carding (Parol Workshop)", "dialog_title": "Fiesta Parol Workshop Challenge", "wrong_encouragement": "Parol Workshop - Try Again", "correct_praise": "Mabuhay! Lanterns Shine Bright!", "target_math": "Festive Bamboo Parol Challenge"}
        }

        # Randomize authentic Filipino NPCs across all stations (up to 15 questions)
        # using strictly the 5 authentic Filipino character sprites
        available_chars = [1, 2, 3, 4, 5]
        assigned_chars = []
        pool = list(available_chars)
        random.shuffle(pool)
        for i in range(active_count):
            candidates = [c for c in pool if not assigned_chars or c != assigned_chars[-1]]
            if not candidates:
                candidates = [c for c in available_chars if not assigned_chars or c != assigned_chars[-1]]
            c_chosen = random.choice(candidates) if candidates else random.choice(available_chars)
            assigned_chars.append(c_chosen)
            if c_chosen in pool:
                pool.remove(c_chosen)
            if not pool:
                pool = list(available_chars)
                random.shuffle(pool)

        templates = templates_map5 if self.map_name == "map5.txt" else templates_barrio
        for idx, num in enumerate(active_ids):
            char_id = assigned_chars[idx]
            tmpl = templates.get(char_id, templates[1])
            vname = vendor_names_pool[(num - 1) % len(vendor_names_pool)] if num > 5 else tmpl["name"]
            frames = []
            if hasattr(self, 'base_filipino_sprites') and char_id in self.base_filipino_sprites:
                frames = list(self.base_filipino_sprites[char_id])
            elif num in self.station_npc_info and self.station_npc_info[num].get("frames"):
                frames = list(self.station_npc_info[num]["frames"])

            self.station_npc_info[num] = {
                "name": tmpl["name"] if num <= 5 else vname,
                "title": f"Station {num}: {tmpl['name']}" if num <= 5 else f"Station {num}: {vname}",
                "dialog_title": tmpl["dialog_title"] if num <= 5 else f"Barrio Challenge {num}",
                "wrong_encouragement": tmpl["wrong_encouragement"] if num <= 5 else f"{vname} - Try Again",
                "correct_praise": tmpl["correct_praise"] if num <= 5 else f"{vname} Challenge Cleared! - Well Done",
                "target_math": tmpl["target_math"] if num <= 5 else f"Resolving Barrio {vname} Challenge",
                "frames": frames,
                "anim_frame": 0,
                "anim_timer": 0,
                "cleared": False,
                "char_id": char_id
            }
            print(f"[NPC] Station {num} assigned random Filipino NPC {char_id}: {self.station_npc_info[num]['name']}")

        for idx, q_item in enumerate(mapped_questions[:active_count], start=1):
            q_item.setdefault("station", idx)
            q_item.setdefault("title", f"STATION {idx}")

        self.quiz_questions = mapped_questions[:active_count]
        self.active_station_count = active_count
        self.quiz_stations = {k: self.quiz_stations[k] for k in active_ids}
        self.station_npc_info = {k: self.station_npc_info[k] for k in active_ids if k in self.station_npc_info}
        self.first_attempt_correct = {k: True for k in active_ids}
        self.station_attempts = {k: 0 for k in active_ids}

        if active_count == 0:
            self.quiz_station_index = 6
            self.current_question_index = 0
            self.guardian_knight_state = 1
            if self.map_name == "map5.txt":
                self.kubo_pieces_collected = 5
                self.kubo_built = True
            self.banner_text = "NO CLOUD QUESTIONS SET"
            self.banner_sub = "Proceed to the Knight Guardian for the Currency Trial!"
            self.banner_timer = 6.0
            print("[CLOUD SYNC] Quarter 2 synced 0 active cloud questions — stalls skipped, Knight Guardian unlocked.")
        else:
            self.quiz_station_index = active_ids[0]
            self.current_question_index = 0
            print(f"[CLOUD SYNC] Quarter 2 synced {active_count} cloud question(s) across {active_count} stall(s).")

    def cloud_sync_quarter2_questions(self, questions):
        """Allows dynamic overriding/syncing of Quarter 2 questions from cloud or tests (up to 15)."""
        return self.load_database_questions(questions_override=questions)

    def show_instructions(self):
        """Displays the map instructions modal with student context."""
        map_instr = get_map_instructions(self.map_name, self.player_name)
        if hasattr(self, 'instruction_modal'):
            if getattr(self, 'greeting_dialog', None):
                self.greeting_dialog.hide()
            self.instruction_modal.show(map_instr)

    def save_results_to_database(self):
        if getattr(self, '_results_saved_to_db', False):
            return
        self._results_saved_to_db = True
        import threading
        threading.Thread(target=self._run_save_results_to_database, daemon=True).start()

    def _run_save_results_to_database(self):
        if not self.is_quiz_map:
            return
        try:
            if not db:
                return
            total_questions = getattr(self, 'active_station_count', len(self.quiz_questions))
            if total_questions <= 0:
                print("[CLOUD SYNC] Quarter 2 completed with 0 cloud questions — skipping academic quiz score upload.")
                return
            student_db_id = getattr(self.main_menu, 'student_db_id', None)
            if not student_db_id and getattr(self.main_menu, 'selected_student', None):
                student_db_id = self.main_menu.selected_student.get('id')
            if not student_db_id:
                print("[WARN] No student_db_id available in main_menu. Skipping database record.")
                return
            correct_answers = sum(1 for k, v in self.first_attempt_correct.items() if k <= total_questions and v)
            percentage = (correct_answers / float(total_questions)) * 100.0
            score = int(round(percentage))

            s_num = getattr(self, 'summative_num', 1)
            assessment_id = db.get_assessment_id(quarter=2, summative=s_num)
            if assessment_id:
                print(f"[LOG] Linked Term 2 Summative {s_num} result to Assessment ID: {assessment_id}")

            from db.connect_db import _ORDINALS
            s_ord = _ORDINALS.get(s_num, f"{s_num}th")
            feedback_msg = f"Completed Term 2 - {s_ord} Summative (Barangay Kalye). Answered {correct_answers} of {total_questions} questions correctly on the first attempt."
            sel_student = getattr(self.main_menu, 'selected_student', None) or {}
            grade_level = sel_student.get('level') or sel_student.get('gradeLevel') or sel_student.get('grade_level') or 'Grade 2'
            student_code = sel_student.get('student_id') or sel_student.get('studentId') or getattr(self.main_menu, 'student_id', None)
            missed_ids = [
                self.quiz_questions[int(k) - 1].get("id")
                for k, v in self.first_attempt_correct.items()
                if not v and str(k).isdigit() and 0 <= int(k) - 1 < len(self.quiz_questions) and self.quiz_questions[int(k) - 1].get("id")
            ]

            success = db.save_game_result(
                student_id=student_db_id,
                score=score,
                total_questions=total_questions,
                correct_answers=correct_answers,
                percentage=percentage,
                feedback=feedback_msg,
                grade_level=grade_level,
                assessment_id=assessment_id,
                quarter=2,
                student_code=student_code,
                summative=s_num,
                missed_ids=missed_ids
            )
            if success:
                print(f"[WIN] Successfully saved Quarter 2 Game Result to Database for Student DB ID {student_db_id}!")
                print(f"   Score: {score}/{total_questions} ({percentage}%)")
            else:
                print("[WARN] Failed to save Quarter 2 game results via Database API.")
        except Exception as e:
            print(f"[WARN] Exception saving Quarter 2 game results: {e}")

    # ============================================================
    # SYNTHESIZED SOUND EFFECTS ENGINE (Zero-Dependency Audio)
    # ============================================================
    def load_puzzle_sounds(self):
        try:
            am = getattr(self.main_menu, 'audio_manager', None) if hasattr(self, 'main_menu') else None
            if not am:
                from core.audio_manager import audio_manager
                am = audio_manager

            if am:
                self.sorbetes_bell = am.get_sound("bell")
                self.jeepney_horn = am.get_sound("horn")
                self.coin_clink = am.get_sound("coin")
                self.cash_register = am.get_sound("cash_register")
                self.snap_sound = am.get_sound("snap")
                self.success_sound = am.get_sound("success")
                self.wood_snap_sound = am.get_sound("wood_snap")

            if getattr(self, 'sorbetes_bell', None) and getattr(self, 'coin_clink', None) and getattr(self, 'snap_sound', None):
                print("[AUDIO] Quarter 2 sound effects retrieved from AudioManager.")
                return

            if not pygame.mixer.get_init():
                pygame.mixer.init(frequency=44100, size=-16, channels=2, buffer=512)
            sr = 44100

            # 1. Manong Sorbetero Bronze Bell ("Kling-kling!")
            t_bell = np.linspace(0, 0.35, int(sr * 0.35), False)
            w_bell = 0.6 * np.sin(2 * np.pi * 1568 * t_bell) + 0.4 * np.sin(2 * np.pi * 2093 * t_bell)
            env_bell = np.exp(-t_bell * 10)
            a_bell = (w_bell * env_bell * 32000).astype(np.int16)
            self.sorbetes_bell = pygame.sndarray.make_sound(np.column_stack((a_bell, a_bell)))

            # 2. Kuya Drayber Sarao Jeepney Horn ("Beep-beep!")
            t_horn = np.linspace(0, 0.28, int(sr * 0.28), False)
            w_horn = 0.5 * np.sin(2 * np.pi * 440 * t_horn) + 0.5 * np.sin(2 * np.pi * 554 * t_horn)
            env_horn = np.ones_like(t_horn)
            env_horn[-int(sr * 0.04):] = np.linspace(1, 0, int(sr * 0.04))
            a_horn = (w_horn * env_horn * 28000).astype(np.int16)
            self.jeepney_horn = pygame.sndarray.make_sound(np.column_stack((a_horn, a_horn)))

            # 3. Metallic Coin Clink ("Clink!")
            t_coin = np.linspace(0, 0.18, int(sr * 0.18), False)
            w_coin = 0.7 * np.sin(2 * np.pi * 2489 * t_coin) + 0.3 * np.sin(2 * np.pi * 3322 * t_coin)
            env_coin = np.exp(-t_coin * 20)
            a_coin = (w_coin * env_coin * 30000).astype(np.int16)
            self.coin_clink = pygame.sndarray.make_sound(np.column_stack((a_coin, a_coin)))

            # 4. Cash Register / Sukli Chime
            t_reg = np.linspace(0, 0.3, int(sr * 0.3), False)
            w_reg = 0.5 * np.sin(2 * np.pi * 1046 * t_reg) + 0.5 * np.sin(2 * np.pi * 1318 * t_reg)
            env_reg = np.exp(-t_reg * 12)
            a_reg = (w_reg * env_reg * 30000).astype(np.int16)
            self.cash_register = pygame.sndarray.make_sound(np.column_stack((a_reg, a_reg)))

            # 5. Snap / Selection Pop
            t_snap = np.linspace(0, 0.08, int(sr * 0.08), False)
            w_snap = np.sin(2 * np.pi * 900 * t_snap) * np.exp(-t_snap * 40)
            a_snap = (w_snap * 28000).astype(np.int16)
            self.snap_sound = pygame.sndarray.make_sound(np.column_stack((a_snap, a_snap)))

            # 6. Grand Fiesta Success Fanfare
            t_fan = np.linspace(0, 0.7, int(sr * 0.7), False)
            w_fan = (
                0.35 * np.sin(2 * np.pi * 523.25 * t_fan) +
                0.35 * np.sin(2 * np.pi * 659.25 * t_fan) +
                0.30 * np.sin(2 * np.pi * 783.99 * t_fan)
            )
            env_fan = np.ones_like(t_fan)
            env_fan[-int(sr * 0.15):] = np.linspace(1, 0, int(sr * 0.15))
            a_fan = (w_fan * env_fan * 32000).astype(np.int16)
            self.success_sound = pygame.sndarray.make_sound(np.column_stack((a_fan, a_fan)))

            # 7. Bamboo Construction Knock / Snap
            t_wood = np.linspace(0, 0.14, int(sr * 0.14), False)
            w_wood = (0.6 * np.sin(2 * np.pi * 320 * t_wood) + 0.4 * np.sin(2 * np.pi * 560 * t_wood)) * np.exp(-t_wood * 30)
            a_wood = (w_wood * 30000).astype(np.int16)
            self.wood_snap_sound = pygame.sndarray.make_sound(np.column_stack((a_wood, a_wood)))

            print("[AUDIO] Quarter 2 Barrio sound effects synthesized successfully.")
        except Exception as e:
            print(f"[WARN] Audio synthesis note: {e}")
            self.sorbetes_bell = None
            self.jeepney_horn = None
            self.coin_clink = None
            self.cash_register = None
            self.snap_sound = None
            self.success_sound = None
            self.wood_snap_sound = None

    # ============================================================
    # FONT ENGINE WITH PHILIPPINE PESO (P) SUPPORT
    # ============================================================
    def get_ui_font(self, size, bold=False):
        """Returns a high-legibility system font with full Philippine Peso (P) character support"""
        from core.font_manager import get_font
        return get_font(["Segoe UI", "Tahoma", "Verdana", "Calibri", "Arial"], size, bold=bold)

    # ============================================================
    # VECTOR PHILIPPINE CURRENCY & MEASUREMENT ENGINE
    # ============================================================
    def draw_peso_coin(self, surf, center_x, center_y, radius, value_str, style="gold"):
        """Draws crisp vector Philippine Peso coin (P1, P5, P10, P20)"""
        cx, cy = int(center_x), int(center_y)
        r = int(radius)
        if style == "bimetal_gold": # P20 coin (Bronze core, silver outer ring)
            pygame.draw.circle(surf, (203, 213, 225), (cx, cy), r)
            pygame.draw.circle(surf, (148, 163, 184), (cx, cy), r, 2)
            pygame.draw.circle(surf, (217, 119, 6), (cx, cy), int(r * 0.72))
            pygame.draw.circle(surf, (251, 191, 36), (cx, cy), int(r * 0.72), 2)
            val_col = (255, 255, 255)
        elif style == "bimetal_silver": # P10 coin (Silver core, brass ring)
            pygame.draw.circle(surf, (245, 158, 11), (cx, cy), r)
            pygame.draw.circle(surf, (217, 119, 6), (cx, cy), r, 2)
            pygame.draw.circle(surf, (226, 232, 240), (cx, cy), int(r * 0.72))
            pygame.draw.circle(surf, (148, 163, 184), (cx, cy), int(r * 0.72), 2)
            val_col = (15, 23, 42)
        elif style == "brass": # P5 coin
            pygame.draw.circle(surf, (234, 179, 8), (cx, cy), r)
            pygame.draw.circle(surf, (202, 138, 4), (cx, cy), r, 2)
            pygame.draw.circle(surf, (253, 224, 71), (cx, cy), int(r * 0.78), 1)
            val_col = (15, 23, 42)
        else: # P1 coin (Silver)
            pygame.draw.circle(surf, (203, 213, 225), (cx, cy), r)
            pygame.draw.circle(surf, (148, 163, 184), (cx, cy), r, 2)
            pygame.draw.circle(surf, (241, 245, 249), (cx, cy), int(r * 0.78), 1)
            val_col = (15, 23, 42)

        font = self.get_ui_font(max(9, int(r * 0.7)), bold=True)
        txt = font.render(value_str, True, val_col)
        surf.blit(txt, txt.get_rect(center=(cx, cy)))

    def draw_peso_bill(self, surf, x, y, w, h, val_str, bg_col, border_col):
        """Draws crisp vector Philippine Banknote (P20, P50, P100, P200, P500, P1000)"""
        b_rect = pygame.Rect(x, y, w, h)
        pygame.draw.rect(surf, bg_col, b_rect, border_radius=6)
        pygame.draw.rect(surf, border_col, b_rect, 2, border_radius=6)
        pygame.draw.rect(surf, (255, 255, 255, 60), b_rect.inflate(-6, -6), 1, border_radius=4)

        f_val = self.get_ui_font(max(10, int(h * 0.38)), bold=True)
        f_sub = self.get_ui_font(max(8, int(h * 0.22)), bold=True)

        v_surf = f_val.render(val_str, True, (255, 255, 255))
        surf.blit(v_surf, (x + 8, y + 4))

        p_surf = f_sub.render("PILIPINAS", True, (254, 240, 138))
        surf.blit(p_surf, (x + w - p_surf.get_width() - 8, y + 4))

        seal_rect = pygame.Rect(x + w // 2 - 8, y + h // 2 - 8, 16, 16)
        pygame.draw.circle(surf, (255, 255, 255, 120), seal_rect.center, 8)
        pygame.draw.circle(surf, border_col, seal_rect.center, 8, 1)

    def draw_money_visualizer(self, q_data, vis_rect):
        """Renders the authentic visual mathematical model for Grade 2 Quarter 2"""
        # Outer Card
        pygame.draw.rect(self.screen, (15, 23, 42), vis_rect, border_radius=12)
        pygame.draw.rect(self.screen, (218, 165, 32), vis_rect, 2, border_radius=12)

        v_type = q_data.get("visual_type", "")
        q_text = (q_data.get("question", "") + " " + q_data.get("title", "")).lower()

        # Station 1: Tomas' Sari-Sari Store Sukli Calculator
        if v_type == "sari_sukli" or "sukli" in q_text or "change" in q_text:
            # 1. P50 Bill on the left
            b_x = vis_rect.left + 24
            b_y = vis_rect.centery - 36
            self.draw_peso_bill(self.screen, b_x, b_y, 110, 56, "P50", (220, 38, 38), (248, 113, 113))
            
            # Minus sign
            m_font = self.get_ui_font(22, bold=True)
            m_surf = m_font.render("-", True, (255, 215, 0))
            self.screen.blit(m_surf, (b_x + 125, vis_rect.centery - 18))

            # 2. Purchase Cost Tag (P35) in the middle
            cost_rect = pygame.Rect(b_x + 155, vis_rect.centery - 34, 100, 52)
            pygame.draw.rect(self.screen, (30, 41, 59), cost_rect, border_radius=8)
            pygame.draw.rect(self.screen, (245, 158, 11), cost_rect, 2, border_radius=8)
            
            c_lbl = self.dialog_hint_font.render("Purchase:", True, (203, 213, 225))
            self.screen.blit(c_lbl, (cost_rect.x + (cost_rect.w - c_lbl.get_width()) // 2, cost_rect.y + 6))
            p_val = m_font.render("P35", True, (251, 191, 36))
            self.screen.blit(p_val, (cost_rect.x + (cost_rect.w - p_val.get_width()) // 2, cost_rect.y + 24))

            # Equals sign
            eq_surf = m_font.render("=", True, (255, 215, 0))
            self.screen.blit(eq_surf, (cost_rect.right + 15, vis_rect.centery - 18))

            # 3. Sukli Jar (P15 = P10 + P5) on the right
            jar_rect = pygame.Rect(cost_rect.right + 45, vis_rect.centery - 40, 180, 64)
            pygame.draw.rect(self.screen, (6, 78, 59), jar_rect, border_radius=10)
            pygame.draw.rect(self.screen, (34, 197, 94), jar_rect, 2, border_radius=10)
            
            j_lbl = self.dialog_hint_font.render("Exact Sukli: P15", True, (187, 247, 208))
            self.screen.blit(j_lbl, (jar_rect.x + (jar_rect.w - j_lbl.get_width()) // 2, jar_rect.y + 6))
            
            self.draw_peso_coin(self.screen, jar_rect.x + 55, jar_rect.y + 40, 15, "P10", "bimetal_silver")
            self.draw_peso_coin(self.screen, jar_rect.x + 125, jar_rect.y + 40, 14, "P5", "brass")

            lbl = self.dialog_stat_font.render("Sukli Model: P50 (Bayad) - P35 (Halaga) = P15 (Sukli)", True, (253, 230, 138))
            self.screen.blit(lbl, (vis_rect.centerx - lbl.get_width() // 2, vis_rect.bottom - 22))

        # Station 2: Manong Sorbetero Coin Combinations (P25)
        elif v_type == "sorbetes_coins" or "sorbetes" in q_text or "25" in q_text:
            # 1. Ice cream cone on left
            cone_rect = pygame.Rect(vis_rect.left + 35, vis_rect.centery - 42, 90, 70)
            pygame.draw.rect(self.screen, (30, 41, 59), cone_rect, border_radius=8)
            pygame.draw.rect(self.screen, (245, 158, 11), cone_rect, 2, border_radius=8)
            
            # Draw Ice Cream scoops (Ube & Cheese)
            pygame.draw.circle(self.screen, (147, 51, 234), (cone_rect.centerx, cone_rect.top + 20), 14)
            pygame.draw.circle(self.screen, (245, 158, 11), (cone_rect.centerx, cone_rect.top + 34), 13)
            # Cone waffle
            pygame.draw.polygon(self.screen, (180, 83, 9), [(cone_rect.centerx - 12, cone_rect.top + 38),
                                                            (cone_rect.centerx + 12, cone_rect.top + 38),
                                                            (cone_rect.centerx, cone_rect.bottom - 4)])
            
            # Equals sign
            m_font = self.get_ui_font(22, bold=True)
            eq_surf = m_font.render("=", True, (255, 215, 0))
            self.screen.blit(eq_surf, (cone_rect.right + 20, vis_rect.centery - 18))

            # 2. Coin Combination Wallet (One P20 coin + One P5 coin = P25)
            wallet_rect = pygame.Rect(cone_rect.right + 55, vis_rect.centery - 40, 360, 68)
            pygame.draw.rect(self.screen, (30, 41, 59), wallet_rect, border_radius=10)
            pygame.draw.rect(self.screen, (251, 191, 36), wallet_rect, 2, border_radius=10)

            w_lbl = self.dialog_hint_font.render("Target Amount: P25.00", True, (254, 240, 138))
            self.screen.blit(w_lbl, (wallet_rect.left + 16, wallet_rect.top + 8))

            # Draw P20 coin and P5 coin
            self.draw_peso_coin(self.screen, wallet_rect.left + 220, wallet_rect.centery + 4, 20, "P20", "bimetal_gold")
            plus_s = m_font.render("+", True, (255, 215, 0))
            self.screen.blit(plus_s, (wallet_rect.left + 252, wallet_rect.centery - 12))
            self.draw_peso_coin(self.screen, wallet_rect.left + 295, wallet_rect.centery + 4, 16, "P5", "brass")

            lbl = self.dialog_stat_font.render("Coin Value Model: One P20 Bimetal Coin + One P5 Coin = P25", True, (253, 230, 138))
            self.screen.blit(lbl, (vis_rect.centerx - lbl.get_width() // 2, vis_rect.bottom - 22))

        # Station 3: Kuya Drayber "Bayad Po!" Jeepney Fare Multiplication
        elif v_type == "jeepney_fare" or "fare" in q_text or "jeep" in q_text or "pasada" in q_text:
            # 3 Passengers with P12 fare coins
            pass_w = 110
            start_x = vis_rect.left + 40
            for pi in range(3):
                p_rect = pygame.Rect(start_x + pi * (pass_w + 20), vis_rect.centery - 40, pass_w, 64)
                pygame.draw.rect(self.screen, (30, 41, 59), p_rect, border_radius=10)
                pygame.draw.rect(self.screen, (59, 130, 246), p_rect, 2, border_radius=10)
                
                p_txt = self.dialog_hint_font.render(f"Student {pi+1}", True, (147, 197, 253))
                self.screen.blit(p_txt, (p_rect.x + (p_rect.w - p_txt.get_width()) // 2, p_rect.y + 6))
                
                self.draw_peso_coin(self.screen, p_rect.centerx - 12, p_rect.y + 40, 13, "P10", "bimetal_silver")
                self.draw_peso_coin(self.screen, p_rect.centerx + 14, p_rect.y + 40, 11, "P2", "silver")

            # Equals / Total Fare
            m_font = self.get_ui_font(22, bold=True)
            eq_surf = m_font.render("=", True, (255, 215, 0))
            self.screen.blit(eq_surf, (start_x + 3 * (pass_w + 20), vis_rect.centery - 18))

            tot_rect = pygame.Rect(start_x + 3 * (pass_w + 20) + 25, vis_rect.centery - 40, 110, 64)
            pygame.draw.rect(self.screen, (6, 78, 59), tot_rect, border_radius=10)
            pygame.draw.rect(self.screen, (34, 197, 94), tot_rect, 2, border_radius=10)
            
            t_lbl = self.dialog_hint_font.render("Total Fare:", True, (187, 247, 208))
            self.screen.blit(t_lbl, (tot_rect.x + (tot_rect.w - t_lbl.get_width()) // 2, tot_rect.y + 8))
            t_val = m_font.render("P36", True, (251, 191, 36))
            self.screen.blit(t_val, (tot_rect.x + (tot_rect.w - t_val.get_width()) // 2, tot_rect.y + 28))

            lbl = self.dialog_stat_font.render("Rate Model: 3 Passengers x P12 = P12 + P12 + P12 = P36", True, (253, 230, 138))
            self.screen.blit(lbl, (vis_rect.centerx - lbl.get_width() // 2, vis_rect.bottom - 22))

        # Station 4: Ate Maya Palengke Timbangan (Mass in g & kg)
        elif v_type == "market_scale" or "mango" in q_text or "scale" in q_text or "gram" in q_text or "kg" in q_text:
            # 1. Market Dial Scale (Timbangan) on left
            scale_cx = vis_rect.left + 120
            scale_cy = vis_rect.centery - 10
            r_scale = 36
            
            pygame.draw.circle(self.screen, (241, 245, 249), (scale_cx, scale_cy), r_scale)
            pygame.draw.circle(self.screen, (180, 83, 9), (scale_cx, scale_cy), r_scale, 3)
            # Ticks
            for step in range(8):
                ang = step * (math.pi / 4)
                pygame.draw.line(self.screen, (71, 85, 105),
                                 (scale_cx + int(26 * math.cos(ang)), scale_cy + int(26 * math.sin(ang))),
                                 (scale_cx + int(32 * math.cos(ang)), scale_cy + int(32 * math.sin(ang))), 2)
            # Pointer needle pointing to 2kg (top right)
            pygame.draw.line(self.screen, (220, 38, 38), (scale_cx, scale_cy), (scale_cx + 20, scale_cy - 20), 3)
            pygame.draw.circle(self.screen, (15, 23, 42), (scale_cx, scale_cy), 5)
            
            s_tag = self.dialog_hint_font.render("2.0 kg", True, (255, 215, 0))
            self.screen.blit(s_tag, (scale_cx - s_tag.get_width() // 2, scale_cy + r_scale + 4))

            # 2. 4 Carabao Mangoes (500g each)
            m_start_x = scale_cx + 80
            for mi in range(4):
                mx = m_start_x + mi * 75
                my = vis_rect.centery - 32
                m_rect = pygame.Rect(mx, my, 65, 52)
                pygame.draw.rect(self.screen, (30, 41, 59), m_rect, border_radius=8)
                pygame.draw.rect(self.screen, (234, 179, 8), m_rect, 2, border_radius=8)
                
                # Mango shape
                pygame.draw.ellipse(self.screen, (245, 158, 11), (mx + 12, my + 6, 26, 18))
                pygame.draw.circle(self.screen, (34, 197, 94), (mx + 36, my + 8), 3)
                
                g_lbl = self.dialog_stat_font.render("500g", True, (254, 240, 138))
                self.screen.blit(g_lbl, (mx + (m_rect.w - g_lbl.get_width()) // 2, my + 28))

            lbl = self.dialog_stat_font.render("Metric Mass Model: 4 Mangoes x 500g = 2,000g = 2 Kilograms (2kg)", True, (253, 230, 138))
            self.screen.blit(lbl, (vis_rect.centerx - lbl.get_width() // 2, vis_rect.bottom - 22))

        # Station 5: Lola Rosa Fiesta Budget Comparison (> < =)
        elif v_type == "fiesta_budget" or "budget" in q_text or "parol" in q_text or "greater" in q_text or ">" in q_text:
            # 1. Budget Card (P350)
            b_rect = pygame.Rect(vis_rect.left + 35, vis_rect.centery - 38, 160, 60)
            pygame.draw.rect(self.screen, (6, 78, 59), b_rect, border_radius=10)
            pygame.draw.rect(self.screen, (34, 197, 94), b_rect, 2, border_radius=10)
            
            b_lbl = self.dialog_hint_font.render("Lola's Budget:", True, (187, 247, 208))
            self.screen.blit(b_lbl, (b_rect.x + 12, b_rect.y + 6))
            m_font = self.get_ui_font(20, bold=True)
            b_val = m_font.render("P350.00", True, (254, 240, 138))
            self.screen.blit(b_val, (b_rect.x + 12, b_rect.y + 26))

            # 2. Relation Symbol ( > )
            rel_font = self.get_ui_font(28, bold=True)
            rel_surf = rel_font.render(">", True, (255, 215, 0))
            self.screen.blit(rel_surf, (b_rect.right + 25, vis_rect.centery - 22))

            # 3. Materials Cost (P120 + P180 = P300)
            cost_rect = pygame.Rect(b_rect.right + 75, vis_rect.centery - 38, 240, 60)
            pygame.draw.rect(self.screen, (30, 41, 59), cost_rect, border_radius=10)
            pygame.draw.rect(self.screen, (245, 158, 11), cost_rect, 2, border_radius=10)
            
            c_lbl = self.dialog_hint_font.render("Materials: P120 + P180", True, (203, 213, 225))
            self.screen.blit(c_lbl, (cost_rect.x + 12, cost_rect.y + 6))
            c_val = m_font.render("Total: P300.00", True, (251, 191, 36))
            self.screen.blit(c_val, (cost_rect.x + 12, cost_rect.y + 26))

            lbl = self.dialog_stat_font.render("Budget Comparison: P350 > P300 (Kasya ang Pera para sa Pista!)", True, (253, 230, 138))
            self.screen.blit(lbl, (vis_rect.centerx - lbl.get_width() // 2, vis_rect.bottom - 22))

        # Station 1 (Map 5): Aling Nena's Bibingka Fractions (1/4)
        elif v_type == "bibingka_fraction" or "bibingka" in q_text or "fraction" in q_text:
            b_cx = vis_rect.left + 80
            b_cy = vis_rect.centery - 8
            r_bib = 34
            # Banana leaf base
            pygame.draw.circle(self.screen, (22, 101, 52), (b_cx, b_cy), r_bib + 6)
            pygame.draw.circle(self.screen, (34, 197, 94), (b_cx, b_cy), r_bib + 6, 2)
            # Full Bibingka base
            pygame.draw.circle(self.screen, (254, 240, 138), (b_cx, b_cy), r_bib)
            # Highlight Juan's 1/4 slice (top right 0 to 90 deg)
            wedge_pts = [(b_cx, b_cy)]
            for deg in range(0, 91, 5):
                rad = math.radians(deg)
                wedge_pts.append((b_cx + r_bib * math.cos(rad), b_cy - r_bib * math.sin(rad)))
            pygame.draw.polygon(self.screen, (251, 191, 36), wedge_pts)
            pygame.draw.polygon(self.screen, (217, 119, 6), wedge_pts, 2)
            # Divider cuts (4 equal parts)
            pygame.draw.line(self.screen, (180, 83, 9), (b_cx - r_bib, b_cy), (b_cx + r_bib, b_cy), 2)
            pygame.draw.line(self.screen, (180, 83, 9), (b_cx, b_cy - r_bib), (b_cx, b_cy + r_bib), 2)
            
            # Card info
            f_rect = pygame.Rect(b_cx + 50, vis_rect.centery - 38, 380, 60)
            pygame.draw.rect(self.screen, (30, 41, 59), f_rect, border_radius=10)
            pygame.draw.rect(self.screen, (251, 191, 36), f_rect, 2, border_radius=10)
            
            m_font = self.get_ui_font(26, bold=True)
            f_val = m_font.render("1/4", True, (255, 215, 0))
            self.screen.blit(f_val, (f_rect.x + 20, f_rect.centery - 16))
            
            t1 = self.dialog_hint_font.render("- Numerator (1): 1 Slice eaten by Juan", True, (254, 240, 138))
            t2 = self.dialog_hint_font.render("- Denominator (4): 4 Total Equal Slices in the Bibingka", True, (187, 247, 208))
            self.screen.blit(t1, (f_rect.x + 85, f_rect.y + 8))
            self.screen.blit(t2, (f_rect.x + 85, f_rect.y + 30))

            lbl = self.dialog_stat_font.render("Unit Fraction Model: 1 part out of 4 equal parts = 1/4 (One-fourth / Sangkapat)", True, (253, 230, 138))
            self.screen.blit(lbl, (vis_rect.centerx - lbl.get_width() // 2, vis_rect.bottom - 22))

        # Station 2 (Map 5): Kuya Jun's Mango Harvest Division (20 / 4 = 5)
        elif v_type == "mango_division" or "division" in q_text or "basket" in q_text or "bayong" in q_text:
            start_x = vis_rect.left + 35
            b_w = 100
            for bi in range(4):
                bx = start_x + bi * (b_w + 14)
                by = vis_rect.centery - 38
                b_rect = pygame.Rect(bx, by, b_w, 60)
                pygame.draw.rect(self.screen, (30, 41, 59), b_rect, border_radius=8)
                pygame.draw.rect(self.screen, (245, 158, 11), b_rect, 2, border_radius=8)
                
                b_lbl = self.dialog_hint_font.render(f"Bayong {bi+1}", True, (254, 240, 138))
                self.screen.blit(b_lbl, (bx + (b_w - b_lbl.get_width()) // 2, by + 4))
                
                # 5 Mangoes in each basket
                for mi in range(5):
                    mx = bx + 12 + (mi % 3) * 26
                    my = by + 26 + (mi // 3) * 16
                    pygame.draw.ellipse(self.screen, (251, 191, 36), (mx, my, 18, 12))
                    pygame.draw.circle(self.screen, (34, 197, 94), (mx + 14, my + 2), 2)
                    
            lbl = self.dialog_stat_font.render("Division Model: 20 Mangoes / 4 Baskets = 5 Mangoes in Each Basket (5+5+5+5=20)", True, (253, 230, 138))
            self.screen.blit(lbl, (vis_rect.centerx - lbl.get_width() // 2, vis_rect.bottom - 22))

        # Station 3 (Map 5): Mang Berto's 3D Geometric Solids (Salakot Cone)
        elif v_type == "salakot_cone" or "cone" in q_text or "salakot" in q_text or "solid" in q_text:
            start_x = vis_rect.left + 40
            # 1. Cone (Salakot)
            c1_rect = pygame.Rect(start_x, vis_rect.centery - 40, 140, 64)
            pygame.draw.rect(self.screen, (6, 78, 59), c1_rect, border_radius=8)
            pygame.draw.rect(self.screen, (34, 197, 94), c1_rect, 2, border_radius=8)
            # Draw Cone
            pygame.draw.polygon(self.screen, (245, 158, 11), [(c1_rect.centerx, c1_rect.top + 8),
                                                              (c1_rect.centerx - 22, c1_rect.top + 40),
                                                              (c1_rect.centerx + 22, c1_rect.top + 40)])
            pygame.draw.ellipse(self.screen, (217, 119, 6), (c1_rect.centerx - 22, c1_rect.top + 34, 44, 12))
            l1 = self.dialog_hint_font.render("CONE (Salakot) - OK", True, (74, 222, 128))
            self.screen.blit(l1, (c1_rect.centerx - l1.get_width() // 2, c1_rect.bottom - 18))

            # 2. Cylinder (Bamboo Kawayan)
            c2_rect = pygame.Rect(start_x + 155, vis_rect.centery - 40, 140, 64)
            pygame.draw.rect(self.screen, (30, 41, 59), c2_rect, border_radius=8)
            pygame.draw.rect(self.screen, (59, 130, 246), c2_rect, 2, border_radius=8)
            pygame.draw.rect(self.screen, (34, 197, 94), (c2_rect.centerx - 16, c2_rect.top + 12, 32, 28))
            pygame.draw.ellipse(self.screen, (22, 101, 52), (c2_rect.centerx - 16, c2_rect.top + 6, 32, 12))
            pygame.draw.ellipse(self.screen, (22, 101, 52), (c2_rect.centerx - 16, c2_rect.top + 34, 32, 12))
            l2 = self.dialog_hint_font.render("CYLINDER (2 Bases)", True, (147, 197, 253))
            self.screen.blit(l2, (c2_rect.centerx - l2.get_width() // 2, c2_rect.bottom - 18))

            # 3. Cube (Bahay Box)
            c3_rect = pygame.Rect(start_x + 310, vis_rect.centery - 40, 140, 64)
            pygame.draw.rect(self.screen, (30, 41, 59), c3_rect, border_radius=8)
            pygame.draw.rect(self.screen, (148, 163, 184), c3_rect, 2, border_radius=8)
            pygame.draw.rect(self.screen, (218, 165, 32), (c3_rect.centerx - 16, c3_rect.top + 10, 32, 32), border_radius=2)
            l3 = self.dialog_hint_font.render("CUBE (6 Faces)", True, (203, 213, 225))
            self.screen.blit(l3, (c3_rect.centerx - l3.get_width() // 2, c3_rect.bottom - 18))

            lbl = self.dialog_stat_font.render("3D Geometric Solid: Salakot = Cone (May 1 Patag na Base at 1 Vertex sa Tuktok)", True, (253, 230, 138))
            self.screen.blit(lbl, (vis_rect.centerx - lbl.get_width() // 2, vis_rect.bottom - 22))

        # Station 4 (Map 5): Kapitan Dan's Analog Clock Time (8:30 AM)
        elif v_type == "analog_clock" or "clock" in q_text or "time" in q_text or "8:30" in q_text:
            c_cx = vis_rect.left + 85
            c_cy = vis_rect.centery - 8
            r_clock = 34
            pygame.draw.circle(self.screen, (248, 250, 252), (c_cx, c_cy), r_clock)
            pygame.draw.circle(self.screen, (218, 165, 32), (c_cx, c_cy), r_clock, 3)
            # Hour ticks
            for step in range(12):
                ang = step * (math.pi / 6)
                pygame.draw.line(self.screen, (71, 85, 105),
                                 (c_cx + int(26 * math.cos(ang)), c_cy + int(26 * math.sin(ang))),
                                 (c_cx + int(31 * math.cos(ang)), c_cy + int(31 * math.sin(ang))), 2)
            # Short hour hand at 8:30 (pointing halfway between 8 and 9)
            h_ang = math.radians(255 - 90)
            pygame.draw.line(self.screen, (59, 130, 246), (c_cx, c_cy),
                             (c_cx + int(18 * math.cos(h_ang)), c_cy + int(18 * math.sin(h_ang))), 4)
            # Long minute hand at 6 (pointing straight down at 30 mins)
            m_ang = math.radians(180 - 90)
            pygame.draw.line(self.screen, (239, 68, 68), (c_cx, c_cy),
                             (c_cx + int(26 * math.cos(m_ang)), c_cy + int(26 * math.sin(m_ang))), 3)
            pygame.draw.circle(self.screen, (15, 23, 42), (c_cx, c_cy), 4)

            # Digital readout & explanation card
            t_rect = pygame.Rect(c_cx + 55, vis_rect.centery - 38, 360, 60)
            pygame.draw.rect(self.screen, (30, 41, 59), t_rect, border_radius=10)
            pygame.draw.rect(self.screen, (34, 197, 94), t_rect, 2, border_radius=10)
            
            m_font = self.get_ui_font(22, bold=True)
            d_val = m_font.render("8:30 AM", True, (74, 222, 128))
            self.screen.blit(d_val, (t_rect.x + 20, t_rect.centery - 14))

            t1 = self.dialog_hint_font.render("- Short Hand: Halfway between 8 and 9 (Hour 8)", True, (254, 240, 138))
            t2 = self.dialog_hint_font.render("- Long Hand: Points directly at 6 (30 Minutes)", True, (187, 247, 208))
            self.screen.blit(t1, (t_rect.x + 115, t_rect.y + 8))
            self.screen.blit(t2, (t_rect.x + 115, t_rect.y + 30))

            lbl = self.dialog_stat_font.render("Analog Clock Model: Short Hand between 8 & 9 + Long Hand at 6 = 8:30 AM", True, (253, 230, 138))
            self.screen.blit(lbl, (vis_rect.centerx - lbl.get_width() // 2, vis_rect.bottom - 22))

        # Station 5 (Map 5): Tito Dante's Bamboo Garden Perimeter (5m + 3m + 5m + 3m)
        elif v_type == "garden_perimeter" or "perimeter" in q_text or "garden" in q_text:
            g_rect = pygame.Rect(vis_rect.left + 45, vis_rect.centery - 36, 180, 56)
            pygame.draw.rect(self.screen, (20, 83, 45), g_rect, border_radius=6)
            pygame.draw.rect(self.screen, (217, 119, 6), g_rect, 3, border_radius=6)
            
            # Side dimension tags
            top_tag = self.dialog_hint_font.render("Length = 5m", True, (254, 240, 138))
            self.screen.blit(top_tag, (g_rect.centerx - top_tag.get_width() // 2, g_rect.top - 16))
            bot_tag = self.dialog_hint_font.render("Length = 5m", True, (254, 240, 138))
            self.screen.blit(bot_tag, (g_rect.centerx - bot_tag.get_width() // 2, g_rect.bottom + 2))
            left_tag = self.dialog_hint_font.render("3m", True, (187, 247, 208))
            self.screen.blit(left_tag, (g_rect.left - left_tag.get_width() - 4, g_rect.centery - 8))
            right_tag = self.dialog_hint_font.render("3m", True, (187, 247, 208))
            self.screen.blit(right_tag, (g_rect.right + 4, g_rect.centery - 8))

            # Formula card
            p_rect = pygame.Rect(g_rect.right + 40, vis_rect.centery - 38, 230, 60)
            pygame.draw.rect(self.screen, (30, 41, 59), p_rect, border_radius=10)
            pygame.draw.rect(self.screen, (251, 191, 36), p_rect, 2, border_radius=10)
            
            p1 = self.dialog_hint_font.render("Perimeter = 5m + 3m + 5m + 3m", True, (203, 213, 225))
            m_font = self.get_ui_font(20, bold=True)
            p2 = m_font.render("Total = 16 Meters", True, (251, 191, 36))
            self.screen.blit(p1, (p_rect.x + 12, p_rect.y + 6))
            self.screen.blit(p2, (p_rect.x + 12, p_rect.y + 26))

            lbl = self.dialog_stat_font.render("Perimeter Model: 5m + 3m + 5m + 3m = 16 Meters (Kabuuang Sukat ng Paligid)", True, (253, 230, 138))
            self.screen.blit(lbl, (vis_rect.centerx - lbl.get_width() // 2, vis_rect.bottom - 22))

        # Dynamic Generic Fallback
        else:
            hint_txt = q_data.get("hint", "Suriin nang mabuti ang mga pagpipilian at piliin ang tamang sagot sa ibaba!")
            # Stylized Fiesta Coin Icon
            self.draw_peso_coin(self.screen, vis_rect.centerx, vis_rect.centery - 16, 22, "P", "bimetal_gold")
            
            h_surf = self.dialog_hint_font.render(f"{hint_txt}", True, (253, 230, 138))
            self.screen.blit(h_surf, (vis_rect.centerx - h_surf.get_width() // 2, vis_rect.bottom - 24))

    # ============================================================
    # RAYCASTING LINE-OF-SIGHT ENGINE (No triggering through walls)
    # ============================================================
    def has_line_of_sight(self, t1_x, t1_y, t2_x, t2_y):
        """Checks if there are no solid wall tiles between tile 1 and tile 2 using fine raycasting"""
        dx = abs(t2_x - t1_x)
        dy = abs(t2_y - t1_y)
        x, y = t1_x, t1_y
        n = 1 + dx + dy
        x_inc = 1 if t2_x > t1_x else -1
        y_inc = 1 if t2_y > t1_y else -1
        error = dx - dy
        dx *= 2
        dy *= 2

        for _ in range(n):
            if (x, y) != (t1_x, t1_y) and (x, y) != (t2_x, t2_y):
                if 0 <= y < len(self.game_map) and 0 <= x < len(self.game_map[y]):
                    c = self.game_map[y][x]
                    if c not in self.WALKABLE_TILES:
                        return False
            if error > 0:
                x += x_inc
                error -= dy
            elif error < 0:
                y += y_inc
                error += dx
            else:
                x += x_inc
                y += y_inc
                error -= dy
                error += dx
        return True

    # ============================================================
    # CREATE DEFAULT MAP (fallback)
    # ============================================================
    def _create_default_map(self):
        """Create a default map if loading fails"""
        self.game_map = [
            "GGGGGGGGGGGGGGGGGGGGGGGGGGGGGGGGGGGGGGGG",
            "G######################################G",
            "G#     #                              #G",
            "G#     #   GGGGGG   GGGGGG   GGGGGG   #G",
            "G#     #   G    G   G    G   G    G   #G",
            "G#     #   G    G   G    G   G    G   #G",
            "G#     #   GGGGGG   GGGGGG   GGGGGG   #G",
            "G#     #                              #G",
            "G#     ################################G",
            "G#                                    #G",
            "G#                                    #G",
            "G######################################G",
            "GGGGGGGGGGGGGGGGGGGGGGGGGGGGGGGGGGGGGGGG",
        ]
        self.ROWS = len(self.game_map)
        self.COLS = max(len(r) for r in self.game_map) if self.game_map else 0
        self.MAP_WIDTH = self.COLS * TILE_SIZE
        self.MAP_HEIGHT = self.ROWS * TILE_SIZE
        self.render_map = self.game_map.copy()
        self.npc_positions_data = {}

    # ============================================================
    # INIT NPC POSITIONS
    # ============================================================
    def _init_npc_positions(self):
        """Initialize NPC positions from map data"""
        # Reset NPC flags
        self.npc_oldman_found = False
        self.npc_skeleton_found = False
        self.npc_knight_found = False

        # Set positions from map data
        for marker, positions in self.npc_positions_data.items():
            for x, y in positions:
                if marker == 'B':
                    continue
                elif marker == 'O':
                    self.npc_oldman_tile_x = x
                    self.npc_oldman_tile_y = y
                    self.npc_oldman_x = x * TILE_SIZE
                    self.npc_oldman_y = y * TILE_SIZE
                    self.npc_oldman_found = True
                    print(f"Oldman NPC at: ({x}, {y})")
                elif marker == 'S':
                    self.npc_skeleton_tile_x = x
                    self.npc_skeleton_tile_y = y
                    self.npc_skeleton_x = x * TILE_SIZE
                    self.npc_skeleton_y = y * TILE_SIZE
                    self.npc_skeleton_found = True
                    print(f"Skeleton NPC at: ({x}, {y})")
                elif marker == 'K':
                    self.npc_knight_tile_x = x
                    self.npc_knight_tile_y = y
                    self.npc_knight_x = x * TILE_SIZE
                    self.npc_knight_y = y * TILE_SIZE
                    self.npc_knight_found = True
                    print(f"Knight NPC at: ({x}, {y})")

    # ============================================================
    # LOAD TILE IMAGES
    # ============================================================
    def load_tile_images(self):
        def load_tile(filename, is_q2=False):
            if is_q2:
                path = os.path.join(self.OBJECTS_PATH, "quarter2tiles", filename)
            else:
                path = os.path.join(self.OBJECTS_PATH, filename)
            try:
                image = pygame.image.load(path).convert_alpha()
                w_orig, h_orig = image.get_size()
                
                # Custom scaling rules
                if "tree" in filename:
                    if "very_tall" in filename:
                        target_h = 160  # 5 tiles tall
                    elif "medium_clean" in filename:
                        target_h = 128  # 4 tiles tall
                    elif "medium_moss" in filename or "medium_clean" not in filename:
                        target_h = 96   # 3 tiles tall
                    else:
                        target_h = 110
                    target_w = max(1, int(w_orig * (target_h / h_orig)))
                    image = pygame.transform.scale(image, (target_w, target_h))
                elif ("ruin" in filename or "rock" in filename) and not any(filename.startswith(f"ruin{i}") for i in range(1, 11)):
                    # Ruins/walls/stones: scale by 2.0
                    image = pygame.transform.scale(image, (int(w_orig * 2), int(h_orig * 2)))
                else:
                    # Everything else: exactly 1 block tall (32x32)
                    image = pygame.transform.scale(image, (TILE_SIZE, TILE_SIZE))
                return image
            except Exception:
                if is_q2:
                    return load_tile(filename, is_q2=False)
                placeholder = pygame.Surface((TILE_SIZE, TILE_SIZE))
                placeholder.fill((40, 45, 55))
                return placeholder

        tiles = {}
        tile_files = [
            ("#", "003.png"), ("G", "002.png"), ("1", "011.png"), ("2", "009.png"),
            ("3", "006.png"), ("4", "004.png"), ("5", "005.png"), ("6", "010.png"),
            ("7", "008.png"), ("8", "007.png"), ("+", "012.png"), ("-", "013.png"),
            ("/", "014.png"), ("*", "015.png"), ("T", "016.png"), ("W", "019.png"),
            ("!", "020.png"), ("@", "022.png"), (")", "021.png"), ("$", "026.png"),
            ("%", "025.png"), ("^", "027.png"), ("&", "023.png"), ("(", "024.png"),
            ("<", "028.png"), (">", "029.png"), (";", "030.png"), (":", "032.png"),
            ("P", "034.png"), ("C", "032.png"), ("S", "036.png"), ("R", "037.png"),
            ("E", "033.png"), ("|", "035.png"), ("D", "pyramid.png")
        ]

        for key, filename in tile_files:
            tiles[key] = load_tile(filename)

        # Overwrite G and T with Q2 tiles for Quarter 2 Maps
        tiles["G"] = load_tile("grass.png", is_q2=True)
        tiles["T"] = load_tile("tree_pine_medium_clean.png", is_q2=True)

        # New Q2 tiles
        q2_tiles = {
            "a": "barrel_clean.png",
            "b": "barrel_moss.png",
            "c": "bush_large_flowers_1.png",
            "F": "bush_large_flowers_2.png",
            "g": "crate_clean_crossed.png",
            "h": "crate_clean_plain.png",
            "i": "crate_moss_crossed.png",
            "j": "fence_moss_horizontal_1.png",
            "o": "tree_pine_medium_clean.png",
            "p": "tree_pine_medium_moss.png",
            "q": "crate_moss_question.png",
            "Z": "ruin1.png",
            "M": "ruin2.png",
            "n": "ruin3.png",
            "s": "ruin4.png",
            "t": "ruin5.png",
            "J": "ruin6.png",
            "Q": "ruin7.png",
            "V": "ruin8.png",
            "X": "ruin9.png",
            "Y": "ruin10.png"
        }

        for key, filename in q2_tiles.items():
            tiles[key] = load_tile(filename, is_q2=True)

        # Animated Q2 tiles (chests and flags)
        for i in range(4):
            tiles[f"chest_green_{i}"] = load_tile(f"chest_green_{i}.png", is_q2=True)
            tiles[f"flag_hanging_red_{i}"] = load_tile(f"flag_hanging_red_{i}.png", is_q2=True)

        # Synthesize procedural geometric stone floor and polygon runes
        procedural_assets = self.generate_procedural_q2_assets()
        tiles.update(procedural_assets)
        tiles["a"] = procedural_assets["prop_planter_urn"]
        tiles["b"] = procedural_assets["prop_streetlamp"]
        tiles["c"] = procedural_assets["prop_park_bench"]
        tiles["g"] = procedural_assets["prop_fruit_crate"]
        tiles["h"] = procedural_assets["prop_bottle_crate"]
        tiles["i"] = procedural_assets["prop_ihawan"]
        tiles["F"] = procedural_assets["prop_planter_urn"]

        return tiles

    def generate_procedural_q2_assets(self):
        """Synthesizes rich authentic Filipino pixel-art tiles (Calle Crisologo stones, Bamboo fences, Bahay na Bato, Props)"""
        assets = {}

        # =========================================================================
        # 1. KALSADA / CALLE CRISOLOGO COBBLESTONE (Filipino Heritage Street)
        # =========================================================================
        for var in range(4):
            surf = pygame.Surface((TILE_SIZE, TILE_SIZE))
            surf.fill((226, 222, 214)) # Warm antique cobblestone base

            if var == 0:
                # Rounded Vigan River Cobblestones
                pygame.draw.rect(surf, (240, 236, 228), (2, 2, 13, 12), border_radius=3)
                pygame.draw.rect(surf, (198, 192, 182), (2, 2, 13, 12), 1, border_radius=3)
                pygame.draw.line(surf, (252, 250, 245), (4, 4), (11, 4), 1)
                
                pygame.draw.rect(surf, (234, 230, 222), (17, 2, 13, 12), border_radius=3)
                pygame.draw.rect(surf, (198, 192, 182), (17, 2, 13, 12), 1, border_radius=3)
                pygame.draw.line(surf, (248, 246, 240), (19, 4), (26, 4), 1)

                pygame.draw.rect(surf, (238, 234, 226), (9, 16, 14, 13), border_radius=3)
                pygame.draw.rect(surf, (198, 192, 182), (9, 16, 14, 13), 1, border_radius=3)
                pygame.draw.line(surf, (250, 248, 242), (11, 18), (19, 18), 1)

                pygame.draw.rect(surf, (232, 228, 220), (0, 16, 7, 13), border_radius=2)
                pygame.draw.rect(surf, (232, 228, 220), (25, 16, 7, 13), border_radius=2)
                pygame.draw.line(surf, (198, 192, 182), (7, 16), (7, 28), 1)
                pygame.draw.line(surf, (198, 192, 182), (24, 16), (24, 28), 1)

            elif var == 1:
                # Large Piedra China Granite Slabs
                pygame.draw.rect(surf, (238, 235, 228), (1, 1, 30, 30))
                pygame.draw.rect(surf, (196, 190, 180), (0, 0, 32, 32), 1)
                pygame.draw.line(surf, (252, 250, 245), (1, 1), (30, 1), 1)
                pygame.draw.line(surf, (252, 250, 245), (1, 1), (1, 30), 1)
                pygame.draw.line(surf, (186, 180, 170), (1, 30), (30, 30), 1)
                pygame.draw.line(surf, (186, 180, 170), (30, 1), (30, 30), 1)
                surf.set_at((8, 10), (170, 165, 155))
                surf.set_at((22, 18), (170, 165, 155))
                surf.set_at((14, 24), (170, 165, 155))

            elif var == 2:
                # Plaza Spanish Tile with Terracotta Floral Diamond
                for r in [1, 17]:
                    for c in [1, 17]:
                        pygame.draw.rect(surf, (236, 232, 224), (c, r, 14, 14))
                        pygame.draw.rect(surf, (202, 196, 186), (c, r, 14, 14), 1)
                        pygame.draw.line(surf, (250, 248, 242), (c+1, r+1), (c+12, r+1), 1)
                pygame.draw.polygon(surf, (205, 115, 80), [(16, 11), (21, 16), (16, 21), (11, 16)])
                pygame.draw.circle(surf, (245, 200, 70), (16, 16), 2)

            else:
                # Calzada Stone Road with dusty sandy seam
                surf.fill((234, 230, 222))
                pygame.draw.rect(surf, (206, 200, 190), (0, 0, 32, 32), 1)
                pygame.draw.line(surf, (248, 245, 238), (1, 1), (30, 1), 1)
                surf.set_at((12, 8), (180, 174, 164))
                surf.set_at((24, 20), (180, 174, 164))

            assets[f"street_asphalt_{var}"] = surf

        # =========================================================================
        # 2. BAKOD NA KAWAYAN (Authentic Filipino Bamboo Fence for Perimeter Border)
        # =========================================================================
        bamboo_surf = pygame.Surface((TILE_SIZE, TILE_SIZE), pygame.SRCALPHA)
        for p in range(4):
            bx = p * 8 + 1
            pygame.draw.rect(bamboo_surf, (212, 184, 88), (bx, 2, 6, 29), border_radius=2)
            pygame.draw.line(bamboo_surf, (240, 220, 130), (bx + 1, 2), (bx + 1, 30), 1)
            pygame.draw.line(bamboo_surf, (168, 140, 55), (bx + 5, 2), (bx + 5, 30), 1)
            for ny in [8, 18, 28]:
                pygame.draw.line(bamboo_surf, (135, 105, 40), (bx - 1, ny), (bx + 6, ny), 1)
                pygame.draw.line(bamboo_surf, (245, 230, 160), (bx, ny - 1), (bx + 5, ny - 1), 1)
            pygame.draw.polygon(bamboo_surf, (230, 210, 140), [(bx, 4), (bx + 5, 1), (bx + 5, 4)])

        for ry in [10, 22]:
            pygame.draw.rect(bamboo_surf, (185, 155, 65), (0, ry, 32, 4))
            pygame.draw.line(bamboo_surf, (230, 205, 120), (0, ry), (31, ry), 1)
            pygame.draw.line(bamboo_surf, (130, 100, 35), (0, ry + 3), (31, ry + 3), 1)
            for p in range(4):
                tx = p * 8 + 2
                pygame.draw.line(bamboo_surf, (90, 60, 25), (tx, ry), (tx + 4, ry + 3), 1)
                pygame.draw.line(bamboo_surf, (90, 60, 25), (tx, ry + 3), (tx + 4, ry), 1)

        assets["street_wall_fence"] = bamboo_surf

        # =========================================================================
        # 3. AUTHENTIC FILIPINO ARCHITECTURE WALLS (NO FENCE IN TERRAIN)
        # =========================================================================
        # Style 0: Bahay na Bato - Capiz Shell Sliding Windows & Narra Wood
        capiz_surf = pygame.Surface((TILE_SIZE, TILE_SIZE))
        capiz_surf.fill((120, 72, 40))
        pygame.draw.rect(capiz_surf, (85, 48, 24), (0, 0, 32, 4))
        pygame.draw.line(capiz_surf, (155, 100, 58), (0, 0), (31, 0), 1)
        pygame.draw.rect(capiz_surf, (60, 35, 18), (2, 5, 28, 22))
        for row in range(2):
            for col in range(4):
                wx = 3 + col * 7
                wy = 6 + row * 10
                pygame.draw.rect(capiz_surf, (245, 245, 238), (wx, wy, 6, 9))
                pygame.draw.rect(capiz_surf, (215, 225, 230), (wx + 1, wy + 1, 4, 7))
                pygame.draw.rect(capiz_surf, (100, 60, 32), (wx, wy, 6, 9), 1)
        pygame.draw.rect(capiz_surf, (95, 55, 30), (0, 28, 32, 4))
        for v in range(8):
            pygame.draw.line(capiz_surf, (55, 30, 15), (v * 4 + 1, 28), (v * 4 + 1, 31), 1)
        assets["street_wall_0"] = capiz_surf

        # Style 1: Vigan Piedra & Spanish Red Adobe Brick
        vigan_surf = pygame.Surface((TILE_SIZE, TILE_SIZE))
        vigan_surf.fill((185, 88, 62))
        pygame.draw.rect(vigan_surf, (215, 95, 55), (0, 0, 32, 5))
        pygame.draw.line(vigan_surf, (245, 140, 95), (0, 0), (31, 0), 1)
        pygame.draw.line(vigan_surf, (135, 55, 32), (0, 4), (31, 4), 1)
        mortar = (230, 220, 205)
        pygame.draw.line(vigan_surf, mortar, (0, 13), (31, 13), 1)
        pygame.draw.line(vigan_surf, mortar, (0, 22), (31, 22), 1)
        pygame.draw.line(vigan_surf, mortar, (0, 31), (31, 31), 1)
        pygame.draw.line(vigan_surf, mortar, (16, 5), (16, 13), 1)
        pygame.draw.line(vigan_surf, mortar, (8, 13), (8, 22), 1)
        pygame.draw.line(vigan_surf, mortar, (24, 13), (24, 22), 1)
        pygame.draw.line(vigan_surf, mortar, (16, 22), (16, 31), 1)
        pygame.draw.line(vigan_surf, (210, 110, 80), (1, 6), (15, 6), 1)
        pygame.draw.line(vigan_surf, (210, 110, 80), (17, 6), (30, 6), 1)
        assets["street_wall_1"] = vigan_surf

        # Style 2: Sawali Woven Bamboo Lattice (Dinding na Sawali)
        sawali_surf = pygame.Surface((TILE_SIZE, TILE_SIZE))
        sawali_surf.fill((218, 185, 120))
        pygame.draw.rect(sawali_surf, (140, 85, 45), (0, 0, 32, 32), 2)
        pygame.draw.rect(sawali_surf, (170, 110, 60), (1, 1, 30, 30), 1)
        weave_dark = (175, 140, 85)
        weave_light = (245, 218, 155)
        for offset in range(-32, 64, 8):
            pygame.draw.line(sawali_surf, weave_dark, (offset, 0), (offset + 32, 32), 1)
            pygame.draw.line(sawali_surf, weave_light, (offset + 2, 0), (offset + 34, 32), 1)
            pygame.draw.line(sawali_surf, weave_dark, (offset, 32), (offset + 32, 0), 1)
        assets["street_wall_2"] = sawali_surf

        # Style 3: Bahay na Bato Lower Stone (Piedra China Adobe with Moss)
        piedra_surf = pygame.Surface((TILE_SIZE, TILE_SIZE))
        piedra_surf.fill((165, 160, 148))
        pygame.draw.rect(piedra_surf, (200, 195, 182), (0, 0, 32, 5))
        pygame.draw.line(piedra_surf, (235, 230, 218), (0, 0), (31, 0), 1)
        pygame.draw.line(piedra_surf, (115, 110, 100), (0, 4), (31, 4), 1)
        p_dark = (115, 110, 100)
        pygame.draw.line(piedra_surf, p_dark, (0, 14), (31, 14), 1)
        pygame.draw.line(piedra_surf, p_dark, (0, 23), (31, 23), 1)
        pygame.draw.line(piedra_surf, p_dark, (16, 5), (16, 14), 1)
        pygame.draw.line(piedra_surf, p_dark, (8, 14), (8, 23), 1)
        pygame.draw.line(piedra_surf, p_dark, (24, 14), (24, 23), 1)
        pygame.draw.line(piedra_surf, p_dark, (16, 23), (16, 31), 1)
        pygame.draw.circle(piedra_surf, (55, 145, 65), (6, 12), 3)
        pygame.draw.circle(piedra_surf, (40, 115, 50), (8, 14), 2)
        pygame.draw.circle(piedra_surf, (55, 145, 65), (25, 21), 3)
        pygame.draw.circle(piedra_surf, (40, 115, 50), (27, 23), 2)
        assets["street_wall_3"] = piedra_surf

        # =========================================================================
        # 4. AUTHENTIC FILIPINO STREET PROPS IN THE MIDDLE
        # =========================================================================
        # A: Softdrink Glass Bottle Crates (Coca-Cola / Royal Style)
        bottle_surf = pygame.Surface((TILE_SIZE, TILE_SIZE), pygame.SRCALPHA)
        pygame.draw.rect(bottle_surf, (210, 40, 35), (4, 15, 24, 15), border_radius=2)
        pygame.draw.rect(bottle_surf, (160, 25, 20), (4, 15, 24, 15), 1, border_radius=2)
        for bx in [7, 13, 19, 25]:
            pygame.draw.rect(bottle_surf, (140, 205, 160), (bx, 9, 3, 7))
            pygame.draw.circle(bottle_surf, (255, 215, 40), (bx + 1, 9), 2)
        pygame.draw.rect(bottle_surf, (80, 15, 10), (12, 21, 8, 4), border_radius=1)
        assets["prop_bottle_crate"] = bottle_surf

        # B: Filipino Ihawan / Street BBQ Charcoal Grill
        ihawan_surf = pygame.Surface((TILE_SIZE, TILE_SIZE), pygame.SRCALPHA)
        pygame.draw.rect(ihawan_surf, (50, 52, 60), (4, 14, 24, 10), border_radius=2)
        pygame.draw.line(ihawan_surf, (40, 42, 50), (6, 24), (4, 31), 2)
        pygame.draw.line(ihawan_surf, (40, 42, 50), (26, 24), (28, 31), 2)
        pygame.draw.rect(ihawan_surf, (235, 75, 30), (6, 13, 20, 3))
        pygame.draw.circle(ihawan_surf, (255, 195, 45), (10, 14), 2)
        pygame.draw.circle(ihawan_surf, (255, 195, 45), (18, 14), 2)
        pygame.draw.circle(ihawan_surf, (255, 240, 100), (14, 14), 1)
        for sx in [8, 14, 20]:
            pygame.draw.line(ihawan_surf, (190, 140, 70), (sx - 2, 9), (sx + 4, 15), 1)
            pygame.draw.rect(ihawan_surf, (140, 55, 25), (sx - 1, 10, 4, 4), border_radius=1)
        assets["prop_ihawan"] = ihawan_surf

        # C: Palayok with Calachuchi Blooms
        palayok_surf = pygame.Surface((TILE_SIZE, TILE_SIZE), pygame.SRCALPHA)
        pygame.draw.circle(palayok_surf, (195, 95, 55), (16, 24), 8)
        pygame.draw.ellipse(palayok_surf, (220, 115, 70), (9, 16, 14, 4))
        pygame.draw.ellipse(palayok_surf, (150, 70, 35), (11, 17, 10, 2))
        pygame.draw.ellipse(palayok_surf, (45, 165, 75), (6, 8, 10, 12))
        pygame.draw.ellipse(palayok_surf, (60, 185, 90), (16, 8, 10, 12))
        pygame.draw.ellipse(palayok_surf, (35, 140, 60), (11, 4, 10, 14))
        for fx, fy in [(12, 9), (20, 11), (16, 6)]:
            pygame.draw.circle(palayok_surf, (255, 255, 255), (fx, fy), 3)
            pygame.draw.circle(palayok_surf, (255, 215, 50), (fx, fy), 1)
        assets["prop_planter_urn"] = palayok_surf

        # D: Barrio Wooden Streetlamp Post with Mini Parol
        post_surf = pygame.Surface((TILE_SIZE, TILE_SIZE), pygame.SRCALPHA)
        pygame.draw.rect(post_surf, (95, 60, 30), (14, 2, 4, 28), border_radius=1)
        pygame.draw.line(post_surf, (135, 90, 50), (15, 2), (15, 30), 1)
        pygame.draw.rect(post_surf, (75, 45, 20), (8, 6, 16, 3))
        pygame.draw.circle(post_surf, (255, 235, 150, 80), (10, 13), 6)
        pygame.draw.rect(post_surf, (255, 210, 70), (8, 10, 4, 6), border_radius=1)
        pts = [(22, 9), (24, 12), (27, 12), (24, 14), (25, 17), (22, 15), (19, 17), (20, 14), (17, 12), (20, 12)]
        pygame.draw.polygon(post_surf, (245, 60, 50), pts)
        pygame.draw.circle(post_surf, (255, 220, 60), (22, 13), 2)
        assets["prop_streetlamp"] = post_surf

        # E: Bamboo Papag Bench with Native Salakot Hat
        bench_surf = pygame.Surface((TILE_SIZE, TILE_SIZE), pygame.SRCALPHA)
        for bx in range(4, 28, 4):
            pygame.draw.rect(bench_surf, (215, 185, 100), (bx, 15, 3, 10), border_radius=1)
        pygame.draw.rect(bench_surf, (170, 140, 70), (2, 14, 28, 4), border_radius=1)
        pygame.draw.rect(bench_surf, (150, 120, 55), (4, 18, 3, 13))
        pygame.draw.rect(bench_surf, (150, 120, 55), (25, 18, 3, 13))
        pygame.draw.polygon(bench_surf, (230, 200, 120), [(16, 9), (11, 14), (21, 14)])
        pygame.draw.circle(bench_surf, (180, 140, 70), (16, 9), 1)
        assets["prop_park_bench"] = bench_surf

        # F: Carabao Mango & Calamansi Fruit Stand
        fruit_surf = pygame.Surface((TILE_SIZE, TILE_SIZE), pygame.SRCALPHA)
        pygame.draw.rect(fruit_surf, (180, 130, 75), (5, 14, 22, 16), border_radius=1)
        pygame.draw.rect(fruit_surf, (140, 95, 45), (5, 14, 22, 16), 1, border_radius=1)
        pygame.draw.line(fruit_surf, (140, 95, 45), (5, 22), (26, 22), 1)
        pygame.draw.circle(fruit_surf, (255, 205, 40), (10, 13), 3)
        pygame.draw.circle(fruit_surf, (255, 190, 30), (15, 12), 3)
        pygame.draw.circle(fruit_surf, (255, 210, 50), (21, 13), 3)
        pygame.draw.circle(fruit_surf, (80, 190, 60), (12, 10), 2)
        pygame.draw.circle(fruit_surf, (80, 190, 60), (18, 10), 2)
        assets["prop_fruit_crate"] = fruit_surf

        # G: Pinoy Sorbetes Cart (Dirty Ice Cream Cart)
        cart_surf = pygame.Surface((TILE_SIZE, TILE_SIZE), pygame.SRCALPHA)
        pygame.draw.polygon(cart_surf, (245, 195, 35), [(2, 8), (30, 8), (26, 2), (6, 2)])
        pygame.draw.line(cart_surf, (215, 60, 45), (10, 2), (8, 8), 2)
        pygame.draw.line(cart_surf, (215, 60, 45), (22, 2), (24, 8), 2)
        pygame.draw.rect(cart_surf, (215, 60, 45), (4, 9, 24, 14), border_radius=2)
        pygame.draw.rect(cart_surf, (245, 195, 35), (8, 12, 16, 8), border_radius=1)
        pygame.draw.circle(cart_surf, (60, 65, 75), (8, 25), 5)
        pygame.draw.circle(cart_surf, (245, 195, 35), (8, 25), 3)
        pygame.draw.circle(cart_surf, (60, 65, 75), (24, 25), 5)
        pygame.draw.circle(cart_surf, (245, 195, 35), (24, 25), 3)
        assets["prop_sorbetes_cart"] = cart_surf

        # H: Sari-Sari Store Awning
        awning_surf = pygame.Surface((TILE_SIZE, 14), pygame.SRCALPHA)
        for s in range(4):
            scol = (225, 45, 45) if s % 2 == 0 else (245, 245, 250)
            pygame.draw.rect(awning_surf, scol, (s * 8, 0, 8, 14))
        assets["prop_sari_awning"] = awning_surf

        # I: Filipino Glowing Star Parol
        parol_surf = pygame.Surface((TILE_SIZE, TILE_SIZE), pygame.SRCALPHA)
        pts = [(16, 2), (20, 11), (30, 11), (22, 18), (25, 28), (16, 22), (7, 28), (10, 18), (2, 11), (12, 11)]
        pygame.draw.polygon(parol_surf, (255, 205, 40), pts)
        pygame.draw.polygon(parol_surf, (235, 60, 50), pts, 2)
        pygame.draw.circle(parol_surf, (255, 245, 160), (16, 15), 5)
        pygame.draw.line(parol_surf, (50, 180, 80), (10, 26), (6, 31), 2)
        pygame.draw.line(parol_surf, (235, 60, 50), (22, 26), (26, 31), 2)
        assets["prop_parol"] = parol_surf

        # J: Jeepney Stop Sign
        sign_surf = pygame.Surface((TILE_SIZE, TILE_SIZE), pygame.SRCALPHA)
        pygame.draw.rect(sign_surf, (80, 85, 95), (14, 10, 4, 22))
        pygame.draw.circle(sign_surf, (30, 90, 175), (16, 10), 9)
        pygame.draw.circle(sign_surf, (245, 245, 250), (16, 10), 7)
        pygame.draw.rect(sign_surf, (220, 40, 40), (11, 8, 10, 4), border_radius=1)
        assets["prop_jeep_sign"] = sign_surf

        return assets

    # ============================================================
    # LOAD PLAYER SPRITES
    # ============================================================
    def load_player_sprites(self):
        prefix = "boy"
        if hasattr(self, 'main_menu') and self.main_menu and getattr(self.main_menu, 'selected_student', None):
            gender = self.main_menu.selected_student.get("gender")
            if gender:
                gender = str(gender).lower()
                if gender in ["female", "girl", "f"]:
                    prefix = "female"

        def load_sprite(name):
            path = os.path.join(self.PLAYER_PATH, name)
            try:
                img = pygame.image.load(path).convert_alpha()
                return pygame.transform.scale(img, (TILE_SIZE, TILE_SIZE))
            except Exception:
                placeholder = pygame.Surface((TILE_SIZE, TILE_SIZE))
                placeholder.fill((100, 100, 255))
                pygame.draw.circle(placeholder, (255, 255, 255), (TILE_SIZE // 2, TILE_SIZE // 2), TILE_SIZE // 3)
                return placeholder

        return {
            "down": [load_sprite(f"{prefix}_down_1.png"), load_sprite(f"{prefix}_down_2.png")],
            "left": [load_sprite(f"{prefix}_left_1.png"), load_sprite(f"{prefix}_left_2.png")],
            "right": [load_sprite(f"{prefix}_right_1.png"), load_sprite(f"{prefix}_right_2.png")],
            "up": [load_sprite(f"{prefix}_up_1.png"), load_sprite(f"{prefix}_up_2.png")]
        }

    # ============================================================
    # LOAD ANIMATED NPC SPRITES (Bromen)
    # ============================================================
    def load_npc_sprites_animated(self, npc_path, npc_name):
        frames = []

        if not os.path.exists(npc_path):
            print(f"[WARN] NPC path does not exist: {npc_path}")
            placeholder = pygame.Surface((TILE_SIZE, TILE_SIZE))
            placeholder.fill((255, 200, 100))
            pygame.draw.circle(placeholder, (0, 0, 0), (TILE_SIZE // 2, TILE_SIZE // 2), 12)
            pygame.draw.circle(placeholder, (255, 255, 255), (TILE_SIZE // 2 - 4, TILE_SIZE // 2 - 4), 3)
            pygame.draw.circle(placeholder, (255, 255, 255), (TILE_SIZE // 2 + 4, TILE_SIZE // 2 - 4), 3)
            frames.append(placeholder)
            return frames

        for i in range(11):
            filename = f"sprite_{npc_name}{i:02d}.png"
            path = os.path.join(npc_path, filename)
            try:
                if os.path.exists(path):
                    img = pygame.image.load(path).convert_alpha()
                    img = pygame.transform.scale(img, (TILE_SIZE, TILE_SIZE))
                    frames.append(img)
                else:
                    if frames:
                        frames.append(frames[0].copy())
                    else:
                        placeholder = pygame.Surface((TILE_SIZE, TILE_SIZE))
                        placeholder.fill((255, 200, 0))
                        frames.append(placeholder)
            except Exception as e:
                if frames:
                    frames.append(frames[0].copy())
                else:
                    placeholder = pygame.Surface((TILE_SIZE, TILE_SIZE))
                    placeholder.fill((255, 200, 0))
                    frames.append(placeholder)

        print(f"[OK] Loaded {len(frames)} frames for {npc_name}")
        return frames

    # ============================================================
    # LOAD STATIC NPC SPRITES (Oldman, Skeleton, Knight)
    # ============================================================
    def load_static_npc_sprites(self):
        # Load Oldman
        oldman_path = os.path.join(self.NPC_PATH_OLDMAN, "oldman.png")
        try:
            if os.path.exists(oldman_path):
                img = pygame.image.load(oldman_path).convert_alpha()
                self.npc_oldman_sprite = pygame.transform.scale(img, (TILE_SIZE, TILE_SIZE))
                print(f"[OK] Loaded Oldman sprite")
            else:
                print(f"[WARN] Oldman sprite not found at: {oldman_path}")
                placeholder = pygame.Surface((TILE_SIZE, TILE_SIZE))
                placeholder.fill((200, 200, 200))
                pygame.draw.circle(placeholder, (0, 0, 0), (TILE_SIZE // 2, TILE_SIZE // 2), 12)
                pygame.draw.circle(placeholder, (255, 255, 255), (TILE_SIZE // 2 - 4, TILE_SIZE // 2 - 4), 3)
                pygame.draw.circle(placeholder, (255, 255, 255), (TILE_SIZE // 2 + 4, TILE_SIZE // 2 - 4), 3)
                font = pygame.font.SysFont(None, 10)
                text = font.render("OLD", True, (0, 0, 0))
                placeholder.blit(text, (4, TILE_SIZE - 12))
                self.npc_oldman_sprite = placeholder
        except Exception as e:
            print(f"[FAIL] Error loading Oldman: {e}")
            placeholder = pygame.Surface((TILE_SIZE, TILE_SIZE))
            placeholder.fill((200, 200, 200))
            self.npc_oldman_sprite = placeholder

        # Load Skeleton
        skeleton_path = os.path.join(self.NPC_PATH_SKELETON, "skeleton.png")
        try:
            if os.path.exists(skeleton_path):
                img = pygame.image.load(skeleton_path).convert_alpha()
                self.npc_skeleton_sprite = pygame.transform.scale(img, (TILE_SIZE, TILE_SIZE))
                print(f"[OK] Loaded Skeleton sprite")
            else:
                print(f"[WARN] Skeleton sprite not found at: {skeleton_path}")
                placeholder = pygame.Surface((TILE_SIZE, TILE_SIZE))
                placeholder.fill((255, 255, 255))
                pygame.draw.circle(placeholder, (0, 0, 0), (TILE_SIZE // 2, TILE_SIZE // 2), 12)
                pygame.draw.circle(placeholder, (255, 200, 200), (TILE_SIZE // 2 - 4, TILE_SIZE // 2 - 4), 3)
                pygame.draw.circle(placeholder, (255, 200, 200), (TILE_SIZE // 2 + 4, TILE_SIZE // 2 - 4), 3)
                font = pygame.font.SysFont(None, 10)
                text = font.render("SKEL", True, (0, 0, 0))
                placeholder.blit(text, (2, TILE_SIZE - 12))
                self.npc_skeleton_sprite = placeholder
        except Exception as e:
            print(f"[FAIL] Error loading Skeleton: {e}")
            placeholder = pygame.Surface((TILE_SIZE, TILE_SIZE))
            placeholder.fill((255, 255, 255))
            self.npc_skeleton_sprite = placeholder

        # Load Knight
        knight_path = os.path.join(self.NPC_PATH_KNIGHT, "knight.png")
        try:
            if os.path.exists(knight_path):
                img = pygame.image.load(knight_path).convert_alpha()
                self.npc_knight_sprite = pygame.transform.scale(img, (TILE_SIZE, TILE_SIZE))
                print(f"[OK] Loaded Knight sprite")
            else:
                print(f"[WARN] Knight sprite not found at: {knight_path}")
                placeholder = pygame.Surface((TILE_SIZE, TILE_SIZE))
                placeholder.fill((192, 192, 192))
                self.npc_knight_sprite = placeholder

            # Load Knight walking left sprites
            self.npc_knight_left_sprites = []
            for name in ["knight_left.png", "knight_left_1.png", "knight_left_2.png"]:
                path = os.path.join(self.NPC_PATH_KNIGHT, name)
                if os.path.exists(path):
                    img = pygame.image.load(path).convert_alpha()
                    scaled = pygame.transform.scale(img, (TILE_SIZE, TILE_SIZE))
                    self.npc_knight_left_sprites.append(scaled)
                    print(f"[OK] Loaded Knight left frame: {name}")

            # Load Knight walking down sprites
            self.npc_knight_down_sprites = []
            for name in ["knight_down.png", "knight_down_1.png", "knight_down_2.png"]:
                path = os.path.join(self.NPC_PATH_KNIGHT, name)
                if os.path.exists(path):
                    img = pygame.image.load(path).convert_alpha()
                    scaled = pygame.transform.scale(img, (TILE_SIZE, TILE_SIZE))
                    self.npc_knight_down_sprites.append(scaled)
                    print(f"[OK] Loaded Knight down frame: {name}")

            # Load Knight walking right sprites
            self.npc_knight_right_sprites = []
            for name in ["knight_right.png", "knight_right_1.png", "knight_right_2.png"]:
                path = os.path.join(self.NPC_PATH_KNIGHT, name)
                if os.path.exists(path):
                    img = pygame.image.load(path).convert_alpha()
                    scaled = pygame.transform.scale(img, (TILE_SIZE, TILE_SIZE))
                    self.npc_knight_right_sprites.append(scaled)
                    print(f"[OK] Loaded Knight right frame: {name}")

            # Load Knight walking up sprites
            self.npc_knight_up_sprites = []
            for name in ["knight_up.png", "knight_up_1.png", "knight_up_2.png"]:
                path = os.path.join(self.NPC_PATH_KNIGHT, name)
                if os.path.exists(path):
                    img = pygame.image.load(path).convert_alpha()
                    scaled = pygame.transform.scale(img, (TILE_SIZE, TILE_SIZE))
                    self.npc_knight_up_sprites.append(scaled)
                    print(f"[OK] Loaded Knight up frame: {name}")
        except Exception as e:
            print(f"[FAIL] Error loading Knight: {e}")
            placeholder = pygame.Surface((TILE_SIZE, TILE_SIZE))
            placeholder.fill((192, 192, 192))
        # Load 5 Quarter 2 Filipino Street Character NPCs (Tomas, Sorbetero, Drayber, Maya, Lola Rosa)
        self.base_filipino_sprites = {}
        for num in range(1, 6):
            folder_name = f"Filipino{num}NPC"
            filipino_path = os.path.join(self.BASE_DIR, "assets", "images", "sprites", "objects", "NPC", folder_name)
            frames = []
            try:
                for i in range(8):
                    f_name = f"sprite_filipino{num}npc{i:02d}.png"
                    f_path = os.path.join(filipino_path, f_name)
                    if os.path.exists(f_path):
                        img = pygame.image.load(f_path).convert_alpha()
                        frames.append(pygame.transform.scale(img, (TILE_SIZE, TILE_SIZE)))
                if frames:
                    self.base_filipino_sprites[num] = frames
                    if num in self.station_npc_info:
                        self.station_npc_info[num]["frames"] = frames
                    print(f"[OK] Loaded {len(frames)} frames for Filipino NPC {num}: {self.station_npc_info.get(num, {}).get('name', folder_name)}")
            except Exception as e:
                print(f"[FAIL] Error loading Filipino NPC {num}: {e}")

    # ============================================================
    # PORTAL SPRITE ANIMATION CLASS
    # ============================================================
    class PortalSpriteAnimation:
        def __init__(self, frames, x, y, direction, width_tiles, height_tiles):
            self.frames = frames
            self.current_frame = 0
            self.animation_timer = 0
            self.frame_delay = 3
            self.x = x
            self.y = y
            self.direction = direction
            self.width_tiles = width_tiles
            self.height_tiles = height_tiles
            self.width = TILE_SIZE * width_tiles
            self.height = TILE_SIZE * height_tiles
            self._scaled_cache = {}

        def update(self):
            if self.frames:
                self.animation_timer += 1
                if self.animation_timer >= self.frame_delay:
                    self.animation_timer = 0
                    self.current_frame = (self.current_frame + 1) % len(self.frames)

        def get_current_image(self):
            if self.frames and self.current_frame < len(self.frames):
                return self.frames[self.current_frame]
            return None

        def draw(self, screen, camera_x, camera_y, zoom, screen_width, screen_height):
            screen_x = (self.x - camera_x) * zoom
            screen_y = (self.y - camera_y) * zoom

            if (-self.width * zoom <= screen_x <= screen_width + self.width * zoom and
                    -self.height * zoom <= screen_y <= screen_height + self.height * zoom):
                portal_img = self.get_current_image()
                if portal_img:
                    scaled_width = int(self.width * zoom)
                    scaled_height = int(self.height * zoom)
                    key = (portal_img, scaled_width, scaled_height)
                    scaled_img = self._scaled_cache.get(key)
                    if scaled_img is None:
                        scaled_img = pygame.transform.scale(portal_img, (scaled_width, scaled_height))
                        if pygame.display.get_surface() is not None:
                            try:
                                scaled_img = scaled_img.convert_alpha()
                            except Exception:
                                pass
                        self._scaled_cache[key] = scaled_img
                    screen.blit(scaled_img, (screen_x, screen_y))

    # ============================================================
    # PORTAL CLASS
    # ============================================================
    class Portal:
        def __init__(self, x, y, direction, is_static=False):
            self.x = x
            self.y = y
            self.direction = direction
            self.is_static = is_static
            self.width_tiles, self.height_tiles = PORTAL_SIZES[direction]
            self.animation = None

        def get_world_x(self):
            return self.x * TILE_SIZE

        def get_world_y(self):
            return self.y * TILE_SIZE

        def get_width_pixels(self):
            return self.width_tiles * TILE_SIZE

        def get_height_pixels(self):
            return self.height_tiles * TILE_SIZE

        def get_center_x(self):
            return self.x * TILE_SIZE + (self.width_tiles * TILE_SIZE) // 2

        def get_center_y(self):
            return self.y * TILE_SIZE + (self.height_tiles * TILE_SIZE) // 2

        def set_animation(self, frames):
            self.animation = Quarter2.PortalSpriteAnimation(
                frames,
                self.get_world_x(),
                self.get_world_y(),
                self.direction,
                self.width_tiles,
                self.height_tiles
            )

        def update_animation(self):
            if self.animation:
                self.animation.update()

        def draw(self, screen, camera_x, camera_y, zoom, screen_width, screen_height, is_unlocked=True, frame_counter=0):
            screen_x = (self.get_world_x() - camera_x) * zoom
            screen_y = (self.get_world_y() - camera_y) * zoom
            scaled_width = int(self.get_width_pixels() * zoom)
            scaled_height = int(self.get_height_pixels() * zoom)

            if (-scaled_width <= screen_x <= screen_width + scaled_width and
                    -scaled_height <= screen_y <= screen_height + scaled_height):
                if is_unlocked:
                    center_px = (int(screen_x + scaled_width / 2), int(screen_y + scaled_height / 2))
                    pulse = (math.sin(frame_counter * 0.15) + 1) * 0.5
                    rad = int((scaled_width / 2) + pulse * 6 * zoom)
                    aura_dim = rad * 2 + 10
                    aura_surf = getattr(self, '_aura_surf', None)
                    if aura_surf is None or aura_surf.get_size() != (aura_dim, aura_dim):
                        aura_surf = pygame.Surface((aura_dim, aura_dim), pygame.SRCALPHA)
                        if pygame.display.get_surface() is not None:
                            try:
                                aura_surf = aura_surf.convert_alpha()
                            except Exception:
                                pass
                        self._aura_surf = aura_surf
                    else:
                        aura_surf.fill((0, 0, 0, 0))
                    pygame.draw.circle(aura_surf, (255, 215, 0, int(80 + 70 * pulse)), (rad + 5, rad + 5), rad)
                    pygame.draw.circle(aura_surf, (74, 222, 128, int(100 + 80 * (1 - pulse))), (rad + 5, rad + 5), int(rad * 0.75))
                    screen.blit(aura_surf, (center_px[0] - rad - 5, center_px[1] - rad - 5))

                    if self.animation:
                        self.animation.draw(screen, camera_x, camera_y, zoom, screen_width, screen_height)
                    else:
                        pygame.draw.rect(screen, (74, 222, 128), (screen_x, screen_y, scaled_width, scaled_height), border_radius=6)

                    # Overhead radiant banner
                    bob = math.sin(frame_counter * 0.12) * 3 * zoom
                    banner_font = pygame.font.SysFont(["Segoe UI", "Tahoma", "Verdana", "Calibri", "Arial"], int(10 * zoom), bold=True)
                    banner_surf = banner_font.render(">> EXIT PORTAL", True, (255, 235, 120))
                    bw = banner_surf.get_width() + 12
                    bh = banner_surf.get_height() + 4
                    bx = center_px[0] - bw / 2
                    by = screen_y - bh - 6 * zoom + bob

                    b_bg = getattr(self, '_banner_bg_surf', None)
                    if b_bg is None or b_bg.get_size() != (bw, bh):
                        b_bg = pygame.Surface((bw, bh), pygame.SRCALPHA)
                        b_bg.fill((15, 23, 42, 220))
                        if pygame.display.get_surface() is not None:
                            try:
                                b_bg = b_bg.convert_alpha()
                            except Exception:
                                pass
                        self._banner_bg_surf = b_bg
                    screen.blit(b_bg, (bx, by))
                    pygame.draw.rect(screen, (255, 215, 0), (bx, by, bw, bh), 1, border_radius=4)
                    screen.blit(banner_surf, (bx + 6, by + 2))
                else:
                    # Stylized Dormant/Locked Gate Arch (cached once per size)
                    gate_size = (int(scaled_width), int(scaled_height))
                    gate_surf = getattr(self, '_locked_gate_surf', None)
                    if gate_surf is None or gate_surf.get_size() != gate_size:
                        gate_surf = pygame.Surface(gate_size, pygame.SRCALPHA)
                        gate_surf.fill((35, 40, 50, 190))
                        pygame.draw.rect(gate_surf, (150, 130, 100), (0, 0, gate_size[0], gate_size[1]), 2, border_radius=4)
                        if pygame.display.get_surface() is not None:
                            try:
                                gate_surf = gate_surf.convert_alpha()
                            except Exception:
                                pass
                        self._locked_gate_surf = gate_surf
                    screen.blit(gate_surf, (screen_x, screen_y))

                    # Small lock indicator
                    lock_font = pygame.font.SysFont(["Segoe UI", "Tahoma", "Verdana", "Calibri", "Arial"], int(9 * zoom), bold=True)
                    lock_surf = lock_font.render("LOCKED", True, (248, 113, 113))
                    lx = screen_x + scaled_width / 2 - lock_surf.get_width() / 2
                    ly = screen_y + scaled_height / 2 - lock_surf.get_height() / 2
                    screen.blit(lock_surf, (lx, ly))

        def contains_position(self, world_x, world_y):
            # Check player center with generous margin for seamless collision
            px = world_x + TILE_SIZE // 2
            py = world_y + TILE_SIZE // 2
            portal_left = self.get_world_x()
            portal_right = portal_left + self.get_width_pixels()
            portal_top = self.get_world_y()
            portal_bottom = portal_top + self.get_height_pixels()
            return (portal_left - 12 <= px <= portal_right + 12 and
                    portal_top - 12 <= py <= portal_bottom + 12)

    # ============================================================
    # LOAD PORTAL FRAMES
    # ============================================================
    def load_portal_frames(self):
        def load_portal_frames(direction, width_tiles, height_tiles):
            frames = []
            for i in range(9):
                filename = f"sprite_{direction}_portal{i}.png"
                path = os.path.join(self.PORTAL_PATH, filename)
                try:
                    if os.path.exists(path):
                        img = pygame.image.load(path).convert_alpha()
                        scaled_width = TILE_SIZE * width_tiles
                        scaled_height = TILE_SIZE * height_tiles
                        img = pygame.transform.scale(img, (scaled_width, scaled_height))
                        frames.append(img)
                    else:
                        surf = pygame.Surface((TILE_SIZE * width_tiles, TILE_SIZE * height_tiles))
                        if direction == 'right':
                            surf.fill((0, 255, 0))
                        elif direction == 'left':
                            surf.fill((255, 0, 0))
                        elif direction == 'up':
                            surf.fill((0, 0, 255))
                        elif direction == 'down':
                            surf.fill((255, 255, 0))
                        pygame.draw.rect(surf, (255, 255, 255), surf.get_rect(), 3)
                        frames.append(surf)
                except Exception:
                    surf = pygame.Surface((TILE_SIZE * width_tiles, TILE_SIZE * height_tiles))
                    surf.fill((128, 128, 128))
                    frames.append(surf)
            return frames if frames else None

        return {
            'right': load_portal_frames('right', PORTAL_SIZES['right'][0], PORTAL_SIZES['right'][1]),
            'left': load_portal_frames('left', PORTAL_SIZES['left'][0], PORTAL_SIZES['left'][1]),
            'up': load_portal_frames('up', PORTAL_SIZES['up'][0], PORTAL_SIZES['up'][1]),
            'down': load_portal_frames('down', PORTAL_SIZES['down'][0], PORTAL_SIZES['down'][1])
        }

    # ============================================================
    # LOAD STATIC PORTALS
    # ============================================================
    def load_static_portals(self):
        self.portals = []
        # Use game_map for portal detection so markers are never lost
        for y, row in enumerate(self.game_map):
            row_list = list(self.render_map[y]) if y < len(self.render_map) else []
            game_row_list = list(row)
            modified = False
            for x, c in enumerate(row):
                if c == 'r':
                    portal = self.Portal(x, y, 'right', is_static=True)
                    portal.set_animation(self.portal_frames_cache['right'])
                    self.portals.append(portal)
                    if row_list and x < len(row_list):
                        row_list[x] = 'G'
                    game_row_list[x] = 'G'
                    modified = True
                elif c == 'l':
                    portal = self.Portal(x, y, 'left', is_static=True)
                    portal.set_animation(self.portal_frames_cache['left'])
                    self.portals.append(portal)
                    if row_list and x < len(row_list):
                        row_list[x] = 'G'
                    game_row_list[x] = 'G'
                    modified = True
                elif c == 'u':
                    portal = self.Portal(x, y, 'up', is_static=True)
                    portal.set_animation(self.portal_frames_cache['up'])
                    self.portals.append(portal)
                    if row_list and x < len(row_list):
                        row_list[x] = 'G'
                    game_row_list[x] = 'G'
                    modified = True
                elif c == 'd':
                    portal = self.Portal(x, y, 'down', is_static=True)
                    portal.set_animation(self.portal_frames_cache['down'])
                    self.portals.append(portal)
                    if row_list and x < len(row_list):
                        row_list[x] = 'G'
                    game_row_list[x] = 'G'
                    modified = True
            if modified:
                if row_list and y < len(self.render_map):
                    self.render_map[y] = ''.join(row_list)
                self.game_map[y] = ''.join(game_row_list)

        # Station Knight Guardian directly in front of the Goal Portal
        if self.portals:
            exit_p = self.portals[0]
            p_tx = int(exit_p.get_world_x() // TILE_SIZE)
            p_ty = int(exit_p.get_world_y() // TILE_SIZE)
            if exit_p.direction == 'right':
                self.npc_knight_tile_x = max(0, p_tx - 1)
                self.npc_knight_tile_y = p_ty
                self.npc_knight_dir = 'left'
            elif exit_p.direction == 'left':
                self.npc_knight_tile_x = min(self.COLS - 1, p_tx + 1)
                self.npc_knight_tile_y = p_ty
                self.npc_knight_dir = 'right'
            elif exit_p.direction == 'up':
                self.npc_knight_tile_x = p_tx
                self.npc_knight_tile_y = min(self.ROWS - 1, p_ty + 1)
                self.npc_knight_dir = 'up'
            elif exit_p.direction == 'down':
                self.npc_knight_tile_x = p_tx
                self.npc_knight_tile_y = max(0, p_ty - 1)
                self.npc_knight_dir = 'down'
            self.npc_knight_x = self.npc_knight_tile_x * TILE_SIZE
            self.npc_knight_y = self.npc_knight_tile_y * TILE_SIZE
            self.npc_knight_found = True
            print(f"[KNIGHT GUARDIAN] Stationed at ({self.npc_knight_tile_x}, {self.npc_knight_tile_y}) guarding {exit_p.direction} Portal!")

    def find_path(self, start, end):
        """BFS pathfinder from start (col, row) to end (col, row) on the grid"""
        import collections
        if start == end:
            return [start]
        queue = collections.deque([[start]])
        seen = {start}

        # Directions: Right, Left, Down, Up
        directions = [(1, 0), (-1, 0), (0, 1), (0, -1)]

        while queue:
            path = queue.popleft()
            curr = path[-1]
            if curr == end:
                return path

            curr_x, curr_y = curr
            for dx, dy in directions:
                nxt = (curr_x + dx, curr_y + dy)
                nx, ny = nxt
                if 0 <= ny < self.ROWS and 0 <= nx < self.COLS:
                    if ny < len(self.game_map) and nx < len(self.game_map[ny]):
                        tile = self.game_map[ny][nx]
                        # Walkable tiles are walkable. We ignore other temporary collision overlays
                        if tile in self.WALKABLE_TILES and nxt not in seen:
                            seen.add(nxt)
                            queue.append(path + [nxt])
        return []

    # ============================================================
    # COLLISION
    # ============================================================
    def can_move(self, nx, ny):
        if getattr(self, 'dev_noclip', False) or (self.main_menu and getattr(self.main_menu, 'dev_noclip', False)):
            return True

        # Check all 4 corners of the player's bounding box (with 4 pixels padding for smooth movement)
        padding = 4
        corners = [
            (nx + padding, ny + padding),
            (nx + TILE_SIZE - padding - 1, ny + padding),
            (nx + padding, ny + TILE_SIZE - padding - 1),
            (nx + TILE_SIZE - padding - 1, ny + TILE_SIZE - padding - 1)
        ]

        for cx, cy in corners:
            col = int(cx // TILE_SIZE)
            row = int(cy // TILE_SIZE)
            if row < 0 or row >= self.ROWS or col < 0 or col >= self.COLS:
                return False
            if row >= len(self.game_map) or col >= len(self.game_map[row]):
                return False
            tile = self.game_map[row][col]

            if tile not in self.WALKABLE_TILES:
                return False

            npc_positions = []
            for marker, positions in self.npc_positions_data.items():
                npc_positions.extend(positions)

            for npc_col, npc_row in npc_positions:
                if col == npc_col and row == npc_row:
                    player_col = int(self.player_x // TILE_SIZE)
                    player_row = int(self.player_y // TILE_SIZE)
                    if player_col == npc_col and player_row == npc_row:
                        continue
                    return False

        return True

    # ============================================================
    # RETURN TO STAGE SELECT
    # ============================================================
    def return_to_stage_select(self, completed=True):
        """Return to the stage select screen"""
        if self.main_menu:
            # Save results to database on completion
            if completed:
                self.save_results_to_database()
                try:
                    total_questions = getattr(self, 'active_station_count', len(self.quiz_questions))
                    correct_answers = sum(1 for k, v in self.first_attempt_correct.items() if k <= total_questions and v)
                    percentage = (correct_answers / float(total_questions)) * 100.0 if total_questions > 0 else 100.0
                    score = int(round(percentage)) if total_questions > 0 else 100
                    s_num = getattr(self, 'summative_num', 1)
                    missed_ids = [
                self.quiz_questions[int(k) - 1].get("id")
                for k, v in self.first_attempt_correct.items()
                if not v and str(k).isdigit() and 0 <= int(k) - 1 < len(self.quiz_questions) and self.quiz_questions[int(k) - 1].get("id")
            ]
                    from db.save_system import mark_quarter_completed
                    mark_quarter_completed(self.main_menu, "quarter2", score=score, percentage=percentage, total_questions=total_questions, summative_num=s_num, missed_ids=missed_ids, correct_answers=correct_answers)
                    if hasattr(self.main_menu, 'audio_manager'):
                        self.main_menu.audio_manager.play_sfx("victory_fanfare")
                        self.main_menu.audio_manager.play_sfx("portal_warp")
                except Exception as e:
                    print(f"[WARN] Error recording Quarter 2 completion: {e}")

            if completed:
                self.completed = True
            self.main_menu.current_screen = "stage_select"
            self.main_menu.quarter2 = None
            self.cleanup()
            # Recreate the stage select to reset position
            from .stageselect import StageSelect
            self.main_menu.stage_select = StageSelect(self.screen, self.main_menu)
            print("[HOME] Returning to stage select")
            
            # Save student progress immediately to record quarter completion
            from db.save_system import save_student_progress
            save_student_progress(self.main_menu)
            
        return "back"

    def restart_level(self):
        """Restarts the current Quarter 2 level."""
        s_num = getattr(self, 'summative_num', 1)
        self.main_menu.quarter2 = None
        self.cleanup()
        from screens.quarter2 import Quarter2
        self.main_menu.quarter2 = Quarter2(self.screen, self.main_menu, self.map_name, summative_num=s_num)

    def finish_and_return_to_hub(self):
        """Callback invoked by Victory Report Card to transition back to stage select."""
        self.return_to_stage_select(completed=True)

    def check_portal_teleport_on_hold(self):
        if self.warp_out_active:
            return True
        if self.quiz_state != 0 and self.quiz_state != 6:
            return False
        current_portal = None
        for portal in self.portals:
            if portal.contains_position(self.player_x, self.player_y):
                current_portal = portal
                break

        if current_portal and self.teleport_cooldown <= 0:
            # When all 5 challenges are cleared, stepping into the goal portal initiates seamless warp!
            if self.quiz_state == 6:
                if current_portal.direction == self.goal_portal_direction or current_portal.is_static:
                    print("* Entering Grand Fiesta Portal - Initiating seamless warp transition...")
                    if hasattr(self.main_menu, 'audio_manager'):
                        self.main_menu.audio_manager.play_sfx("portal_transition")
                    self.warp_out_active = True
                    self.warp_out_timer = self.warp_out_duration
                    return True

            # If portal is locked, notify player
            if self.quiz_state < 6:
                return False

            # Regular portal teleport (to another portal on same map) if held
            if self.fist_closed:
                other_portals = [p for p in self.portals if p != current_portal]
                if other_portals:
                    target_portal = other_portals[0]
                    self.player_x = target_portal.get_center_x() - TILE_SIZE // 2
                    self.player_y = target_portal.get_center_y() - TILE_SIZE // 2
                    self.teleport_cooldown = self.TELEPORT_COOLDOWN_TIME
                    return True
        return False

    # ============================================================
    # UPDATE CAMERA
    # ============================================================
    def update_camera(self):
        if hasattr(self, 'camera_pan_active') and self.camera_pan_active and self.map_name == "map5.txt":
            now = pygame.time.get_ticks()
            elapsed = (now - self.camera_pan_start_time) / 1000.0
            
            # 3-phase pan:
            # Phase 1: 0.0 - 0.8s -> Smooth glide to Bahay Kubo Plaza
            # Phase 2: 0.8 - 2.0s -> Focus on Bahay Kubo as piece snaps in with fanfare/particles
            # Phase 3: 2.0 - 2.8s -> Smooth glide back to player
            kubo_target_x = (self.kubo_tile_x * TILE_SIZE + 48) - (self.width // 2) / ZOOM
            kubo_target_y = (self.kubo_tile_y * TILE_SIZE + 48) - (self.height // 2) / ZOOM
            
            player_target_x = self.player_x + TILE_SIZE // 2 - (self.width // 2) / ZOOM
            player_target_y = self.player_y + TILE_SIZE // 2 - (self.height // 2) / ZOOM
            
            if elapsed < 0.8:
                t = elapsed / 0.8
                ease_t = 0.5 - 0.5 * math.cos(t * math.pi)
                self.camera_x = self.pan_start_cam_x + (kubo_target_x - self.pan_start_cam_x) * ease_t
                self.camera_y = self.pan_start_cam_y + (kubo_target_y - self.pan_start_cam_y) * ease_t
            elif elapsed < 2.0:
                self.camera_x = kubo_target_x
                self.camera_y = kubo_target_y
                if not self.kubo_piece_placed_in_pan:
                    self.kubo_piece_placed_in_pan = True
                    self.spawn_kubo_construction_particles()
                    if self.wood_snap_sound:
                        self.wood_snap_sound.play()
                    elif self.snap_sound:
                        self.snap_sound.play()
            elif elapsed < 2.8:
                t = (elapsed - 2.0) / 0.8
                ease_t = 0.5 - 0.5 * math.cos(t * math.pi)
                self.camera_x = kubo_target_x + (player_target_x - kubo_target_x) * ease_t
                self.camera_y = kubo_target_y + (player_target_y - kubo_target_y) * ease_t
            else:
                self.camera_pan_active = False
                self.award_anim_active = False
        else:
            self.lol_camera.update(
                self.player_x,
                self.player_y,
                cursor_pos=self.cursor_pos,
                map_width=self.MAP_WIDTH,
                map_height=self.MAP_HEIGHT,
                tile_size=TILE_SIZE,
                enable_edge_scroll=False
            )
            self.camera_x = self.lol_camera.camera_x
            self.camera_y = self.lol_camera.camera_y

    # ============================================================
    # UPDATE GESTURE
    # ============================================================
    def update_gesture(self, cursor_pos, fist_start_time, CLICK_HOLD_TIME, current_gesture):
        self.cursor_pos = cursor_pos
        self.fist_start_time = fist_start_time
        self.CLICK_HOLD_TIME = CLICK_HOLD_TIME
        self.current_gesture = current_gesture
        self.hand_detected = current_gesture != "NO HAND"
        self.fist_closed = fist_start_time > 0

    # ============================================================
    # UI STATE MACHINE HELPERS
    # ============================================================
    def is_dialogue_active(self):
        """Returns True if any modal instruction, greeting, or quiz dialogue is active."""
        return (
            self.quiz_state in [1, 2, 3, 4, 5]
            or getattr(self, 'guardian_knight_state', 0) in [2, 4]
            or (getattr(self, 'instruction_modal', None) and self.instruction_modal.is_visible)
            or (getattr(self, 'greeting_dialog', None) and self.greeting_dialog.is_visible)
        )

    def is_cognitive_puzzle_active(self):
        """Returns True if the Philippine currency matching trial is active."""
        return getattr(self, 'currency_puzzle_active', False)

    def is_modal_active(self):
        """Returns True if any full-screen or centered modal/dialog is currently open."""
        return (
            self.is_dialogue_active()
            or self.is_cognitive_puzzle_active()
            or getattr(self, 'guardian_knight_state', 0) in [2, 3, 4]
            or getattr(self, 'time_up_dialog_active', False)
            or (hasattr(self, 'pause_menu') and self.pause_menu.is_paused)
            or (hasattr(self, 'victory_card') and self.victory_card.active)
        )

    def sync_ui_state(self):
        """Maintains strict synchronization between gameplay flags and the Pushdown Automata."""
        if self.is_cognitive_puzzle_active():
            if not self.state_machine.is_cognitive_puzzle():
                self.state_machine.push(State.CognitivePuzzle, {"puzzle": "currency"})
        elif self.is_dialogue_active():
            if not self.state_machine.is_dialogue():
                self.state_machine.push(State.Dialogue)
        else:
            if not self.state_machine.is_exploration():
                self.state_machine.reset(State.Exploration)

    # ============================================================
    # TRIGGER CLICK (2x2 Elemental Cards with 50:50 Wizard Hint)
    # ============================================================
    def trigger_click(self, pos):
        self.sync_ui_state()

        if hasattr(self, 'victory_card') and self.victory_card.active:
            res = self.victory_card.handle_click(pos)
            if res:
                return

        if self.pause_menu.handle_click(pos):
            return

        # Mini-map widget click / fist toggle (strictly during exploration)
        can_click_minimap = (
            not (hasattr(self, 'victory_card') and self.victory_card.active)
            and not getattr(self, 'currency_puzzle_active', False)
            and not self.state_machine.is_cognitive_puzzle()
            and self.quiz_state in [0, 6]
            and getattr(self, 'guardian_knight_state', 0) not in [2, 3, 4]
            and not getattr(self, 'time_up_dialog_active', False)
            and not (getattr(self, 'instruction_modal', None) and self.instruction_modal.is_visible)
        )
        if can_click_minimap and hasattr(self, 'minimap') and self.minimap.handle_click(pos):
            if hasattr(self.main_menu, 'audio_manager') and self.main_menu.audio_manager:
                self.main_menu.audio_manager.play_sfx("click")
            return "minimap_toggle"

        if getattr(self, 'time_up_dialog_active', False):
            box_w, box_h = 700, 320
            box_x = (self.width - box_w) // 2
            box_y = (self.height - box_h) // 2
            retry_rect = pygame.Rect(box_x + 50, box_y + 225, 270, 52)
            exit_rect = pygame.Rect(box_x + box_w - 320, box_y + 225, 270, 52)
            if retry_rect.collidepoint(pos):
                self.stage_time_remaining = 600.0
                self.time_up_dialog_active = False
                s_num = getattr(self, 'summative_num', 1)
                self.cleanup()
                from screens.quarter2 import Quarter2
                self.main_menu.quarter2 = Quarter2(self.screen, self.main_menu, self.map_name, summative_num=s_num)
                return
            elif exit_rect.collidepoint(pos):
                self.time_up_dialog_active = False
                self.cleanup()
                from screens.stageselect import StageSelect
                self.main_menu.current_screen = "stage_select"
                self.main_menu.stage_select = StageSelect(self.screen, self.main_menu)
                self.main_menu.quarter2 = None
                return
            return

        # Check Instruction Modal interaction
        if getattr(self, 'instruction_modal', None) and self.instruction_modal.is_visible:
            if self.instruction_modal.handle_click(pos):
                return
            return

        # Check HUD Guide Button click to re-open instructions (strictly exploration)
        if self.state_machine.allows_menus() and getattr(self, 'guide_btn_rect', None) and self.guide_btn_rect.collidepoint(pos):
            map_instr = get_map_instructions(self.map_name, self.player_name)
            if getattr(self, 'greeting_dialog', None):
                self.greeting_dialog.hide()
            self.instruction_modal.show(map_instr)
            self.sync_ui_state()
            return

        # Check NPC Greeting Dialog interaction
        if self.quiz_state == 0 and getattr(self, 'greeting_dialog', None) and self.greeting_dialog.is_visible:
            if self.greeting_dialog.handle_click(pos):
                self.greeting_dialog.hide()
                self.quiz_state = 1
                self.selected_choice_index = -1
                self.eliminated_choices.clear()
                self.station_attempts[self.quiz_station_index] = 0
                self.wrong_feedback_msg = ""
                self.current_question_index = self.quiz_station_index - 1
                if getattr(self, 'coin_clink', None):
                    self.coin_clink.play()
                return
            return

        import random
        from db.save_system import save_student_progress
        
        # Check Philippine Currency Matching Puzzle interaction
        if getattr(self, 'currency_puzzle_active', False):
            if self.currency_puzzle_all_placed and getattr(self, 'currency_puzzle_continue_btn_rect', None):
                if self.currency_puzzle_continue_btn_rect.collidepoint(pos):
                    self.currency_puzzle_active = False
                    self.currency_puzzle_solved = True
                    if self.state_machine.is_cognitive_puzzle():
                        self.state_machine.pop()
                    self.guardian_knight_state = 4
                    self.quiz_state = 5
                    box_w, box_h = 780, 420
                    box_x = (self.width - box_w) // 2
                    box_y = (self.height - box_h) // 2
                    self.victory_btn_rect = pygame.Rect(box_x + (box_w - 260) // 2, box_y + 340, 260, 50)
                    self.banner_text = "CURRENCY TRIAL COMPLETED!"
                    self.banner_sub = "Speak with the Knight Guardian to unlock the portal!"
                    self.banner_timer = 4.0
                    return

            if getattr(self, 'currency_puzzle_reset_btn_rect', None) and self.currency_puzzle_reset_btn_rect.collidepoint(pos):
                self.reset_currency_matching_puzzle()
                return

            # Piece picking for mouse click
            if not self.currency_puzzle_all_placed:
                for piece in reversed(self.currency_puzzle_pieces):
                    if not piece["is_placed"]:
                        p_rect = pygame.Rect(piece["x"], piece["y"], piece["w"], piece["h"])
                        if p_rect.collidepoint(pos):
                            self.dragged_currency_piece = piece
                            piece["is_dragging"] = True
                            self.currency_drag_offset_x = pos[0] - piece["x"]
                            self.currency_drag_offset_y = pos[1] - piece["y"]
                            if getattr(self, 'snap_sound', None):
                                self.snap_sound.play()
                            return
            return

        # Check Knight Guardian Trial Prompt interaction
        if getattr(self, 'guardian_knight_state', 0) == 2:
            if getattr(self, 'currency_trial_start_btn_rect', None) and self.currency_trial_start_btn_rect.collidepoint(pos):
                self.guardian_knight_state = 3
                self.init_currency_matching_puzzle()
                self.currency_puzzle_active = True
                self.state_machine.push(State.CognitivePuzzle, {"puzzle": "currency"})
                if getattr(self, 'coin_clink', None):
                    self.coin_clink.play()
                return
            return

        # Check clicking directly on the Knight Guardian (strictly during exploration)
        if self.quiz_state == 0 and getattr(self, 'npc_knight_found', False) and not getattr(self, 'currency_puzzle_active', False):
            kx_screen = (self.npc_knight_tile_x * TILE_SIZE - self.camera_x) * ZOOM
            ky_screen = (self.npc_knight_tile_y * TILE_SIZE - self.camera_y) * ZOOM
            k_rect = pygame.Rect(kx_screen, ky_screen, TILE_SIZE * ZOOM, TILE_SIZE * ZOOM).inflate(32, 32)
            if k_rect.collidepoint(pos):
                tot_st = getattr(self, 'active_station_count', len(self.quiz_questions))
                if self.quiz_station_index > tot_st and not self.currency_puzzle_solved:
                    self.guardian_knight_state = 2
                    box_w, box_h = 660, 320
                    box_x = (self.width - box_w) // 2
                    box_y = (self.height - box_h) // 2
                    self.currency_trial_start_btn_rect = pygame.Rect(box_x + (box_w - 240) // 2, box_y + 245, 240, 44)
                    if getattr(self, 'coin_clink', None):
                        self.coin_clink.play()
                    return
                elif self.quiz_station_index <= tot_st:
                    self.banner_text = "KNIGHT GUARDIAN"
                    self.banner_sub = f"Solve all {tot_st} barrio math stall(s) first before taking my Currency Trial!"
                    self.banner_timer = 4.0
                    if getattr(self, 'coin_clink', None):
                        self.coin_clink.play()
                    return
                elif self.currency_puzzle_solved:
                    self.banner_text = "KNIGHT GUARDIAN"
                    self.banner_sub = "The Grand Fiesta Exit Portal is open! Step through to complete Quarter 2!"
                    self.banner_timer = 4.0
                    return

        # State 1: Choice Button Selection (No icons)
        if self.quiz_state == 1:
            q_idx = max(0, min(self.current_question_index, len(self.quiz_questions) - 1)) if self.quiz_questions else 0
            q_data = self.quiz_questions[q_idx] if self.quiz_questions else {"question": "", "choices": [], "correct": 0}
            clicked_idx = self.quiz_dialog.get_clicked_choice(pos, self.eliminated_choices)
            
            if clicked_idx is not None and clicked_idx < len(q_data["choices"]):
                i = clicked_idx
                if i == q_data["correct"]:
                    self.current_correct_phrase = random.choice(self.correct_phrases)
                    self.quiz_state = 3
                    self.eliminated_choices.clear()
                    self.wrong_feedback_msg = ""
                    
                    if hasattr(self.main_menu, 'audio_manager'):
                        self.main_menu.audio_manager.play_sfx("correct")
                        self.main_menu.audio_manager.play_sfx("star_chime")
                    if hasattr(self, 'celebration_particles'):
                        self.celebration_particles.spawn_burst(self.width // 2, self.height // 2, count=30)

                    # Trigger station-specific authentic sounds
                    if self.quiz_station_index == 1 and self.cash_register:
                        self.cash_register.play()
                    elif self.quiz_station_index == 2 and self.sorbetes_bell:
                        self.sorbetes_bell.play()
                    elif self.quiz_station_index == 3 and self.jeepney_horn:
                        self.jeepney_horn.play()
                    elif self.quiz_station_index == 4 and self.coin_clink:
                        self.coin_clink.play()
                    elif self.quiz_station_index == 5 and self.success_sound:
                        self.success_sound.play()
                    elif self.coin_clink:
                        self.coin_clink.play()
                    
                    print(f"[OK] Correct answer selected: {q_data['choices'][i]}")
                else:
                    # 50:50 Wizard Hint: eliminate clicked choice with gentle encouragement
                    self.eliminated_choices.add(i)
                    info = self.station_npc_info.get(self.quiz_station_index, {})
                    speaker = info.get("name", "Guardian")
                    self.wrong_feedback_msg = f"{speaker}: Almost there! Try picking again!"
                    if hasattr(self, 'first_attempt_correct') and (self.current_question_index + 1) in self.first_attempt_correct:
                        self.first_attempt_correct[self.current_question_index + 1] = False
                    
                    self.station_attempts[self.quiz_station_index] = self.station_attempts.get(self.quiz_station_index, 0) + 1
                    if hasattr(self.main_menu, 'audio_manager'):
                        self.main_menu.audio_manager.play_sfx("wrong")
                    if self.station_attempts[self.quiz_station_index] < 2:
                        # 1st wrong attempt: Give player 1 more try
                        self.quiz_state = 2
                        print(f"[FAIL] Incorrect choice selected: {q_data['choices'][i]} (Attempt 1 of 2)")
                    else:
                        # 2nd wrong attempt: Out of tries! Recorded as wrong, but award progression item
                        self.quiz_state = 4
                        print(f"[FAIL] Incorrect choice on 2nd try! Out of tries. Station {self.quiz_station_index} cleared for progression.")
                    
                    if self.snap_sound:
                        self.snap_sound.play()
                
                save_student_progress(self.main_menu)
                    
        # State 2: Wrong answer retry screen click (1 try remaining)
        elif self.quiz_state == 2:
            box_w, box_h = 760, 360
            box_x = (self.width - box_w) // 2
            box_y = (self.height - box_h) // 2
            btn_rect = pygame.Rect(box_x + (box_w - 240) // 2, box_y + 280, 240, 50)
            if (hasattr(self, 'wrong_btn_rect') and self.wrong_btn_rect and self.wrong_btn_rect.collidepoint(pos)) or btn_rect.collidepoint(pos):
                self.quiz_state = 1
                save_student_progress(self.main_menu)
            
        # State 3: Correct answer transition screen click -> Award Speed Rush & In-World Banner!
        elif self.quiz_state == 3:
            box_w, box_h = 740, 330
            box_x = (self.width - box_w) // 2
            box_y = (self.height - box_h) // 2
            box_rect = pygame.Rect(box_x, box_y, box_w, box_h)
            btn_rect = pygame.Rect(box_x + (box_w - 260) // 2, box_y + 245, 260, 50)
            if (hasattr(self, 'correct_btn_rect') and self.correct_btn_rect and self.correct_btn_rect.collidepoint(pos)) or btn_rect.collidepoint(pos) or box_rect.collidepoint(pos):
                # Award 3-second Festive Sprint Speed Boost!
                self.speed_boost_timer = 3.0
                cleared_info = self.station_npc_info.get(self.quiz_station_index, {})
                cleared_info["cleared"] = True
                cleared_name = cleared_info.get("name", f"Station {self.quiz_station_index}")
                self.banner_text = f"STALL CLEARED: {cleared_name.upper()}!"
                self.banner_sub = "Festive Sprint active! Proceed to the next barrio stall!"
                self.banner_timer = 3.0

                tot_st = getattr(self, 'active_station_count', len(self.quiz_questions))
                cleared_count = sum(1 for s in self.station_npc_info.values() if s.get("cleared", False))
                if self.map_name == "map5.txt" and tot_st > 0:
                    target_kubo = max(1, min(5, int(round(cleared_count * 5.0 / float(tot_st)))))
                    self.kubo_pieces_collected = target_kubo
                    self.trigger_kubo_pan_sequence(target_kubo)

                unanswered = [sid for sid in sorted(self.quiz_stations.keys()) if not self.station_npc_info.get(sid, {}).get('cleared', False)]
                if unanswered:
                    self.quiz_station_index = unanswered[0]
                    self.current_question_index = self.quiz_station_index - 1
                    self.quiz_state = 0  # Immediate return to exploration!
                    print(f"[TARGET] Proceeding to Station {self.quiz_station_index}")
                else:
                    self.quiz_station_index = tot_st + 1
                    self.current_question_index = tot_st
                    self.quiz_state = 0
                    self.guardian_knight_state = 1
                    self.banner_text = f"ALL {tot_st} BARRIO STALL(S) CLEARED!"
                    self.banner_sub = "Find the Knight Guardian at the portal to take the Currency Matching Trial!"
                    self.banner_timer = 5.0
                
                save_student_progress(self.main_menu)

        # State 4: Out of tries reveal screen click -> Recorded as wrong; guaranteed progression without retrying!
        elif self.quiz_state == 4:
            box_w, box_h = 740, 340
            box_x = (self.width - box_w) // 2
            box_y = (self.height - box_h) // 2
            box_rect = pygame.Rect(box_x, box_y, box_w, box_h)
            btn_rect = pygame.Rect(box_x + (box_w - 260) // 2, box_y + 260, 260, 50)
            if (hasattr(self, 'out_of_tries_btn_rect') and self.out_of_tries_btn_rect and self.out_of_tries_btn_rect.collidepoint(pos)) or btn_rect.collidepoint(pos) or box_rect.collidepoint(pos):
                self.eliminated_choices.clear()
                self.wrong_feedback_msg = ""
                self.speed_boost_timer = 3.0
                self.station_attempts[self.quiz_station_index] = 0
                cleared_info = self.station_npc_info.get(self.quiz_station_index, {})
                cleared_info["cleared"] = True
                cleared_name = cleared_info.get("name", f"Station {self.quiz_station_index}")
                self.banner_text = f"STALL CLEARED: {cleared_name.upper()}!"
                self.banner_sub = "Recorded as incorrect. Festive Sprint active! Proceed forward!"
                self.banner_timer = 3.0

                tot_st = getattr(self, 'active_station_count', len(self.quiz_questions))
                cleared_count = sum(1 for s in self.station_npc_info.values() if s.get("cleared", False))
                if self.map_name == "map5.txt" and tot_st > 0:
                    target_kubo = max(1, min(5, int(round(cleared_count * 5.0 / float(tot_st)))))
                    self.kubo_pieces_collected = target_kubo
                    self.trigger_kubo_pan_sequence(target_kubo)

                unanswered = [sid for sid in sorted(self.quiz_stations.keys()) if not self.station_npc_info.get(sid, {}).get('cleared', False)]
                if unanswered:
                    self.quiz_station_index = unanswered[0]
                    self.current_question_index = self.quiz_station_index - 1
                    self.quiz_state = 0
                    print(f"[TARGET] Proceeding to Station {self.quiz_station_index}")
                else:
                    self.quiz_station_index = tot_st + 1
                    self.current_question_index = tot_st
                    self.quiz_state = 0
                    self.guardian_knight_state = 1
                    self.banner_text = f"ALL {tot_st} BARRIO STALL(S) CLEARED!"
                    self.banner_sub = "Find the Knight Guardian at the portal to take the Currency Matching Trial!"
                    self.banner_timer = 5.0

                save_student_progress(self.main_menu)
                
        # State 5: Final speech click -> Unlock Grand Fiesta Portal & Warp Transition!
        elif self.quiz_state == 5:
            box_w, box_h = 780, 420
            box_x = (self.width - box_w) // 2
            box_y = (self.height - box_h) // 2
            box_rect = pygame.Rect(box_x, box_y, box_w, box_h)
            btn_rect = pygame.Rect(box_x + (box_w - 260) // 2, box_y + 340, 260, 50)
            if (hasattr(self, 'victory_btn_rect') and self.victory_btn_rect and self.victory_btn_rect.collidepoint(pos)) or btn_rect.collidepoint(pos) or box_rect.collidepoint(pos):
                self.quiz_state = 6
                self.guardian_knight_state = 5
                self.save_results_to_database()
                save_student_progress(self.main_menu)
                self.banner_text = "GRAND FIESTA PORTAL UNLOCKED! Entering portal..."
                self.banner_sub = "Quest completed! Returning through portal..."
                self.banner_timer = 5.0
                if self.success_sound:
                    self.success_sound.play()
                if hasattr(self.main_menu, 'audio_manager'):
                    self.main_menu.audio_manager.play_sfx("portal_transition")
                self.warp_out_active = True
                self.warp_out_timer = self.warp_out_duration
                print("* Grand Fiesta Exit Portal auto-entered!")

        # Check Portal click or Click-to-Move when exploring the stage (State.Exploration only)
        if self.state_machine.allows_movement() and self.quiz_state in [0, 6] and not getattr(self, 'currency_puzzle_active', False):
            for portal in self.portals:
                screen_px = (portal.get_world_x() - self.camera_x) * ZOOM
                screen_py = (portal.get_world_y() - self.camera_y) * ZOOM
                pw = (portal.get_width_pixels() if hasattr(portal, 'get_width_pixels') else getattr(portal, 'width', TILE_SIZE)) * ZOOM
                ph = (portal.get_height_pixels() if hasattr(portal, 'get_height_pixels') else getattr(portal, 'height', TILE_SIZE)) * ZOOM
                portal_rect = pygame.Rect(screen_px, screen_py, pw, ph).inflate(24, 24)
                if portal_rect.collidepoint(pos):
                    self.click_dest = (portal.get_center_x() - TILE_SIZE // 2, portal.get_center_y() - TILE_SIZE // 2)
                    self.check_portal_teleport_on_hold()
                    return

            world_x = pos[0] / ZOOM + self.camera_x
            world_y = pos[1] / ZOOM + self.camera_y
            if self.can_move(world_x, world_y):
                self.click_dest = (world_x, world_y)
                return

    # ============================================================
    # UPDATE
    # ============================================================
    def update(self):
        self.sync_ui_state()
        dt = min(0.05, max(0.001, self.clock.tick() / 1000.0))
        self.frame_counter += 1

        if self.pause_menu.is_paused:
            return

        # 10-Minute Stage Timer (frozen during Cognitive Puzzles, Pause, Victory Card, Warp, or Instructions)
        _instr_open = bool(getattr(self, 'instruction_modal', None) and getattr(self.instruction_modal, 'is_visible', False))
        _vc_open = bool(hasattr(self, 'victory_card') and self.victory_card.active)
        if (
            not getattr(self, 'completed', False)
            and not self.time_up_dialog_active
            and not self.state_machine.is_cognitive_puzzle()
            and not _instr_open
            and not _vc_open
            and not getattr(self, 'warp_out_active', False)
        ):
            self.stage_time_remaining = max(0.0, self.stage_time_remaining - dt)
            if self.stage_time_remaining <= 60.0 and not getattr(self, 'timer_warning_played', False):
                self.timer_warning_played = True
                if hasattr(self.main_menu, 'audio_manager'):
                    self.main_menu.audio_manager.play_sfx("timer_warning")
            if self.stage_time_remaining <= 0.0:
                self.stage_time_remaining = 0.0
                self.time_up_dialog_active = True
                print("[TIME] Quarter 2 Time's Up!")

        if self.time_up_dialog_active:
            return

        # Update celebration particles & victory report card
        if hasattr(self, 'celebration_particles'):
            self.celebration_particles.update(dt)
        if hasattr(self, 'dust_particles'):
            self.dust_particles.update(dt)
        if hasattr(self, 'victory_card') and self.victory_card.active:
            self.victory_card.update(dt)
            return

        # Handle smooth warp-out transition to stage select
        if self.warp_out_active:
            self.warp_out_timer -= dt
            if self.warp_out_timer <= 0:
                self.warp_out_active = False
                self.save_results_to_database()
                total_questions = getattr(self, 'active_station_count', len(self.quiz_questions))
                correct_answers = sum(1 for k, v in self.first_attempt_correct.items() if k <= total_questions and v)
                percentage = (correct_answers / float(total_questions)) * 100.0 if total_questions > 0 else 100.0
                score = int(round(percentage)) if total_questions > 0 else 100
                s_num = getattr(self, 'summative_num', 1)
                missed_ids = [
                    self.quiz_questions[int(k) - 1].get("id")
                    for k, v in self.first_attempt_correct.items()
                    if not v and str(k).isdigit() and 0 <= int(k) - 1 < len(self.quiz_questions) and self.quiz_questions[int(k) - 1].get("id")
                ]
                if not getattr(self, 'completed', False):
                    self.completed = True
                    from db.save_system import mark_quarter_completed
                    mark_quarter_completed(self.main_menu, "quarter2", score=score, percentage=percentage, total_questions=total_questions, summative_num=s_num, missed_ids=missed_ids, correct_answers=correct_answers)
                self.victory_card.show(total_questions=total_questions, correct_first_try=correct_answers, score=score)
            return

        # Update Area Title animation elapsed time
        if self.title_active:
            self.title_elapsed += dt
            if self.title_elapsed >= self.title_duration:
                self.title_active = False

        # Update Pathfinder Visual Guide Trail
        if hasattr(self, 'path_guide'):
            self.path_guide.update(dt)

        # Update speed boost timer & banner timer
        if self.speed_boost_timer > 0 and self.quiz_state in [0, 5, 6] and not getattr(self, 'camera_pan_active', False):
            self.speed_boost_timer = max(0.0, self.speed_boost_timer - dt)
        if self.banner_timer > 0:
            self.banner_timer = max(0.0, self.banner_timer - dt)

        # Update tile animation frame
        self.tile_anim_timer += 1
        if self.tile_anim_timer >= 12:
            self.tile_anim_timer = 0
            self.tile_anim_frame = (self.tile_anim_frame + 1) % 4

        if self.teleport_cooldown > 0:
            self.teleport_cooldown -= dt

        # Update Bahay Kubo construction particles
        for cp in self.kubo_construction_particles[:]:
            cp["x"] += cp["vx"]
            cp["y"] += cp["vy"]
            cp["life"] -= dt
            if cp["life"] <= 0:
                self.kubo_construction_particles.remove(cp)

        # Update animations for all 5 Filipino character NPCs
        for num, info in self.station_npc_info.items():
            if info.get("frames"):
                info["anim_timer"] += 1
                if info["anim_timer"] >= 14:
                    info["anim_timer"] = 0
                    info["anim_frame"] = (info["anim_frame"] + 1) % len(info["frames"])

        # Update Instruction Modal & handle Fist Hold dismiss / gesture scroll
        if getattr(self, 'instruction_modal', None) and self.instruction_modal.is_visible:
            is_fist = (getattr(self, 'current_gesture', '') == "FIST") or getattr(self, 'fist_closed', False)
            elapsed = time.time() - self.fist_start_time if (is_fist and getattr(self, 'fist_start_time', 0) > 0) else 0.0
            fist_pct = min(1.0, elapsed / self.CLICK_HOLD_TIME) if elapsed > 0 else 0.0
            if self.instruction_modal.update(dt, self.cursor_pos, fist_pct, is_fist=is_fist):
                self.fist_start_time = 0
                if getattr(self, 'main_menu', None):
                    self.main_menu.fist_start_time = time.time()
                    self.main_menu.click_ready = False
                return
            if is_fist and elapsed >= self.CLICK_HOLD_TIME:
                self.instruction_modal.handle_fist_hold(is_fist, elapsed, self.CLICK_HOLD_TIME, cursor_pos=self.cursor_pos)
                self.fist_start_time = 0
                self.sync_ui_state()
            return

        # Update NPC Greeting Dialog & handle Fist Hold to start question
        if getattr(self, 'greeting_dialog', None) and self.greeting_dialog.is_visible:
            if self.quiz_station_index in self.quiz_stations:
                st_x, st_y = self.quiz_stations[self.quiz_station_index]
                npc_cx = st_x * TILE_SIZE + TILE_SIZE // 2
                npc_cy = st_y * TILE_SIZE + TILE_SIZE // 2
                dist_away = math.hypot((self.player_x + TILE_SIZE // 2) - npc_cx, (self.player_y + TILE_SIZE // 2) - npc_cy)
                if dist_away > TILE_SIZE * 2.5:
                    self.greeting_dialog.hide()

            fist_pct = 0.0
            if self.fist_closed and self.fist_start_time > 0:
                elapsed = time.time() - self.fist_start_time
                fist_pct = min(1.0, elapsed / self.CLICK_HOLD_TIME)
                if elapsed >= self.CLICK_HOLD_TIME:
                    self.greeting_dialog.hide()
                    self.quiz_state = 1
                    self.selected_choice_index = -1
                    self.eliminated_choices.clear()
                    self.station_attempts[self.quiz_station_index] = 0
                    self.wrong_feedback_msg = ""
                    self.current_question_index = self.quiz_station_index - 1
                    if getattr(self, 'coin_clink', None):
                        self.coin_clink.play()
                    self.fist_start_time = 0
            self.greeting_dialog.update(dt, self.cursor_pos, fist_pct)
            return

        # Proximity interaction check for station Guardian NPCs (Dynamic & Non-Linear)
        if self.quiz_state == 0 and hasattr(self, 'quiz_stations'):
            player_center_x = self.player_x + TILE_SIZE // 2
            player_center_y = self.player_y + TILE_SIZE // 2
            p_tile_x = int(player_center_x // TILE_SIZE)
            p_tile_y = int(player_center_y // TILE_SIZE)
            
            for st_idx, (st_x, st_y) in sorted(self.quiz_stations.items()):
                info = self.station_npc_info.get(st_idx, {})
                if info.get("cleared", False):
                    continue
                npc_center_x = st_x * TILE_SIZE + TILE_SIZE // 2
                npc_center_y = st_y * TILE_SIZE + TILE_SIZE // 2
                dist = math.hypot(player_center_x - npc_center_x, player_center_y - npc_center_y)
                
                # Require close proximity (within 1.8 tiles) AND unobstructed line of sight
                if dist < TILE_SIZE * 1.8 and self.has_line_of_sight(p_tile_x, p_tile_y, st_x, st_y):
                    self.quiz_station_index = st_idx
                    self.current_question_index = st_idx - 1
                    if not self.greeting_dialog.is_visible and not (getattr(self, 'instruction_modal', None) and self.instruction_modal.is_visible):
                        char_id = info.get("char_id", st_idx)
                        script = get_station_script(self.map_name, char_id)
                        speaker_name = info.get("name", script.get("npc_name", "Guardian"))
                        speaker_title = info.get("title", script.get("npc_title", f"Station {st_idx}"))
                        greeting_text = script.get("greeting", "Halika, magsimula tayo!").replace("[Player Name]", self.player_name)
                        
                        sprite_frame = None
                        if info.get("frames"):
                            frames = info["frames"]
                            anim_idx = info.get("anim_frame", 0) % len(frames)
                            sprite_frame = frames[anim_idx]
                            
                        self.greeting_dialog.show(speaker_name, speaker_title, greeting_text, sprite_frame=sprite_frame)
                    break

        # Proximity interaction check for Knight Portal Guardian (after all challenges cleared)
        tot_st = getattr(self, 'active_station_count', len(self.quiz_stations))
        cleared_count = sum(1 for s in self.station_npc_info.values() if s.get('cleared', False))
        if cleared_count >= tot_st and not self.currency_puzzle_solved:
            if self.guardian_knight_state == 0:
                self.guardian_knight_state = 1
            if getattr(self, 'npc_knight_found', False) and not self.currency_puzzle_active:
                kx = self.npc_knight_tile_x * TILE_SIZE + TILE_SIZE // 2
                ky = self.npc_knight_tile_y * TILE_SIZE + TILE_SIZE // 2
                player_center_x = self.player_x + TILE_SIZE // 2
                player_center_y = self.player_y + TILE_SIZE // 2
                dist_k = math.hypot(player_center_x - kx, player_center_y - ky)
                if dist_k < TILE_SIZE * 2.8:
                    if self.guardian_knight_state == 1:
                        self.guardian_knight_state = 2
                        box_w, box_h = 660, 320
                        box_x = (self.width - box_w) // 2
                        box_y = (self.height - box_h) // 2
                        self.currency_trial_start_btn_rect = pygame.Rect(box_x + (box_w - 240) // 2, box_y + 245, 240, 44)
                        if getattr(self, 'coin_clink', None):
                            self.coin_clink.play()
                elif dist_k > TILE_SIZE * 3.5:
                    if self.guardian_knight_state == 2:
                        self.guardian_knight_state = 1

        # Update Currency Matching Puzzle if active (world logic paused)
        if self.state_machine.is_cognitive_puzzle() or getattr(self, 'currency_puzzle_active', False):
            self.update_currency_matching_puzzle(dt)
            return

        # Update Knight Guardian animation frame
        self.npc_knight_anim_timer += 1
        if self.npc_knight_anim_timer >= 14:
            self.npc_knight_anim_timer = 0
            self.npc_knight_anim_frame = (self.npc_knight_anim_frame + 1) % 3

        self.update_player_movement()
        self.check_portal_teleport_on_hold()

        for portal in self.portals:
            portal.update_animation()

        self.update_camera()

    # ============================================================
    # QUIZ DIALOGUE DRAWING METHODS (Glassmorphism & Live Visualizer)
    # ============================================================
    def draw_quiz_dialog(self):
        info = self.station_npc_info.get(self.quiz_station_index, {})
        d_name = info.get("name", "Barangay Character")
        d_title = info.get("title", f"Station {self.quiz_station_index}")
        speaker_name = d_name
        speaker_subtitle = f"{d_title} - Barangay Fiesta"

        # Get animated sprite frame
        sprite_frame = None
        if info.get("frames"):
            frames = info["frames"]
            anim_idx = info.get("anim_frame", 0) % len(frames)
            sprite_frame = frames[anim_idx]

        q_idx = max(0, min(self.current_question_index, len(self.quiz_questions) - 1)) if self.quiz_questions else 0
        q_data = self.quiz_questions[q_idx] if self.quiz_questions else {"question": "", "choices": [], "correct": 0}

        tot_st = max(1, getattr(self, 'active_station_count', len(self.quiz_questions)))
        self.quiz_dialog.update(0.016)
        self.quiz_dialog.draw(
            cursor_pos=self.cursor_pos,
            q_data=q_data,
            speaker_name=speaker_name,
            speaker_subtitle=speaker_subtitle,
            sprite_frame=sprite_frame,
            station_idx=self.quiz_station_index,
            total_stations=tot_st,
            eliminated_choices=self.eliminated_choices,
            hint_msg=self.wrong_feedback_msg
        )

    def _blit_cached_overlay(self, rgba):
        if not hasattr(self, '_rgba_overlay_cache'):
            self._rgba_overlay_cache = {}
        key = (self.width, self.height, rgba)
        surf = self._rgba_overlay_cache.get(key)
        if surf is None:
            surf = pygame.Surface((self.width, self.height), pygame.SRCALPHA)
            surf.fill(rgba)
            self._rgba_overlay_cache[key] = surf
        self.screen.blit(surf, (0, 0))

    def draw_wrong_dialog(self):
        self._blit_cached_overlay((10, 15, 29, 170))

        box_w, box_h = 760, 360
        box_x = (self.width - box_w) // 2
        box_y = (self.height - box_h) // 2

        pygame.draw.rect(self.screen, (0, 0, 0, 150), (box_x + 4, box_y + 4, box_w, box_h), border_radius=16)

        dialog_rect = pygame.Rect(box_x, box_y, box_w, box_h)
        pygame.draw.rect(self.screen, (15, 23, 42), dialog_rect, border_radius=16)
        pygame.draw.rect(self.screen, (220, 38, 38), dialog_rect, 3, border_radius=16)
        pygame.draw.rect(self.screen, (248, 113, 113), dialog_rect.inflate(-6, -6), 1, border_radius=12)

        script = get_station_script(self.map_name, self.quiz_station_index)
        info = self.station_npc_info.get(self.quiz_station_index, {})
        speaker = script.get("npc_name", info.get("name", "Guardian"))
        speaker_title = script.get("npc_title", info.get("title", f"Station {self.quiz_station_index}"))
        retry_msg = script.get("retry_line", "That choice is not quite correct. You have 1 try remaining!").replace("[Player Name]", self.player_name)

        speaker_surf = self.dialog_header_font.render(f"{speaker} ({speaker_title}) - Try Again", True, (248, 113, 113))
        self.screen.blit(speaker_surf, (box_x + 28, box_y + 18))

        lines = self.wrap_text(retry_msg, self.dialog_q_font, box_w - 56)
        y_off = box_y + 56
        for l in lines[:2]:
            self.screen.blit(self.dialog_q_font.render(l, True, (255, 255, 255)), (box_x + 28, y_off))
            y_off += 26

        # Pedagogical Educational Hint Box
        from core.hints import get_educational_hint
        from core.vector_icons import draw_vector_lightbulb
        current_q = self.quiz_questions[self.current_question_index] if self.current_question_index < len(self.quiz_questions) else {}
        q_text = current_q.get("question", "")
        hint_text = get_educational_hint("quarter2", q_text)

        hint_box = pygame.Rect(box_x + 24, box_y + 124, box_w - 48, 130)
        pygame.draw.rect(self.screen, (30, 41, 59), hint_box, border_radius=10)
        pygame.draw.rect(self.screen, (245, 158, 11), hint_box, 2, border_radius=10)

        hint_title_font = self.get_ui_font(18, bold=True)
        hint_body_font = self.get_ui_font(16, bold=True)
        draw_vector_lightbulb(self.screen, hint_box.x + 22, hint_box.y + 18, size=7)
        h_title = hint_title_font.render("Pedagogical Hint:", True, (255, 215, 0))
        self.screen.blit(h_title, (hint_box.x + 38, hint_box.y + 9))

        h_lines = self.wrap_text(hint_text, hint_body_font, hint_box.width - 32)
        hy = hint_box.y + 38
        for hl in h_lines[:3]:
            h_surf = hint_body_font.render(hl, True, (241, 245, 249))
            self.screen.blit(h_surf, (hint_box.x + 16, hy))
            hy += 26

        button_w, button_h = 240, 50
        button_x = box_x + (box_w - button_w) // 2
        button_y = box_y + 280
        btn_rect = pygame.Rect(button_x, button_y, button_w, button_h)
        self.wrong_btn_rect = btn_rect

        is_hovered = btn_rect.collidepoint(self.cursor_pos)
        bg_color = (220, 38, 38) if is_hovered else (30, 41, 59)
        border_color = (255, 255, 255) if is_hovered else (220, 38, 38)

        pygame.draw.rect(self.screen, bg_color, btn_rect, border_radius=12)
        pygame.draw.rect(self.screen, border_color, btn_rect, 2, border_radius=12)

        c_surf = self.dialog_header_font.render("Try Again", True, (255, 255, 255))
        self.screen.blit(c_surf, c_surf.get_rect(center=btn_rect.center))

    def draw_out_of_tries_dialog(self):
        self._blit_cached_overlay((10, 15, 29, 175))

        box_w, box_h = 740, 340
        box_x = (self.width - box_w) // 2
        box_y = (self.height - box_h) // 2

        pygame.draw.rect(self.screen, (0, 0, 0, 150), (box_x + 4, box_y + 4, box_w, box_h), border_radius=16)

        dialog_rect = pygame.Rect(box_x, box_y, box_w, box_h)
        pygame.draw.rect(self.screen, (15, 23, 42), dialog_rect, border_radius=16)
        pygame.draw.rect(self.screen, (245, 158, 11), dialog_rect, 3, border_radius=16)
        pygame.draw.rect(self.screen, (251, 191, 36), dialog_rect.inflate(-6, -6), 1, border_radius=12)

        script = get_station_script(self.map_name, self.quiz_station_index)
        info = self.station_npc_info.get(self.quiz_station_index, {})
        speaker_name = script.get("npc_name", info.get("name", f"Station {self.quiz_station_index}"))
        reveal_msg = script.get("out_of_tries_line", "Here is the answer. Keep moving forward!").replace("[Player Name]", self.player_name)
        item_name = script.get("item_awarded", "Progression Item")

        speaker_surf = self.dialog_header_font.render(f"{speaker_name} — 2 Tries Exhausted", True, (245, 158, 11))
        self.screen.blit(speaker_surf, (box_x + 28, box_y + 18))

        q_data = self.quiz_questions[self.current_question_index] if self.quiz_questions and self.current_question_index < len(self.quiz_questions) else {}
        choices = q_data.get("choices", []) if isinstance(q_data, dict) else []
        c_idx = q_data.get("correct", 0) if isinstance(q_data, dict) else 0
        if isinstance(c_idx, str) and c_idx.isdigit():
            c_idx = int(c_idx)
        correct_choice_text = choices[c_idx] if isinstance(c_idx, int) and 0 <= c_idx < len(choices) else ""

        if correct_choice_text:
            ans_msg = f"Out of tries! The correct answer was: {correct_choice_text}"
        else:
            ans_msg = "You have used both of your 2 attempts for this challenge."
        lines = self.wrap_text(ans_msg, self.dialog_q_font, box_w - 56)
        y_off = box_y + 65
        for l in lines[:2]:
            self.screen.blit(self.dialog_q_font.render(l, True, (255, 255, 255)), (box_x + 28, y_off))
            y_off += 28

        reward_msg = f"Acquired: {item_name}! Recorded as incorrect, but your quest continues!"
        reward_lines = self.wrap_text(reward_msg, self.dialog_hint_font, box_w - 56)
        r_y = y_off + 10
        for rl in reward_lines[:2]:
            self.screen.blit(self.dialog_hint_font.render(rl, True, (254, 240, 138)), (box_x + 28, r_y))
            r_y += 20

        button_w, button_h = 260, 50
        button_x = box_x + (box_w - button_w) // 2
        button_y = box_y + 260
        btn_rect = pygame.Rect(button_x, button_y, button_w, button_h)
        self.out_of_tries_btn_rect = btn_rect

        is_hovered = btn_rect.collidepoint(self.cursor_pos)
        bg_color = (245, 158, 11) if is_hovered else (30, 41, 59)
        border_color = (255, 255, 255) if is_hovered else (245, 158, 11)

        pygame.draw.rect(self.screen, bg_color, btn_rect, border_radius=12)
        pygame.draw.rect(self.screen, border_color, btn_rect, 2, border_radius=12)

        c_surf = self.dialog_header_font.render("Continue Quest >>", True, (255, 255, 255) if not is_hovered else (15, 23, 42))
        self.screen.blit(c_surf, c_surf.get_rect(center=btn_rect.center))

    def draw_correct_dialog(self):
        self._blit_cached_overlay((10, 15, 29, 170))

        box_w, box_h = 740, 330
        box_x = (self.width - box_w) // 2
        box_y = (self.height - box_h) // 2

        pygame.draw.rect(self.screen, (0, 0, 0, 150), (box_x + 4, box_y + 4, box_w, box_h), border_radius=16)

        dialog_rect = pygame.Rect(box_x, box_y, box_w, box_h)
        pygame.draw.rect(self.screen, (15, 23, 42), dialog_rect, border_radius=16)
        pygame.draw.rect(self.screen, (22, 163, 74), dialog_rect, 3, border_radius=16)
        pygame.draw.rect(self.screen, (74, 222, 128), dialog_rect.inflate(-6, -6), 1, border_radius=12)

        script = get_station_script(self.map_name, self.quiz_station_index)
        info = self.station_npc_info.get(self.quiz_station_index, {})
        speaker_name = script.get("npc_name", info.get("name", "Guardian"))
        praise_msg = script.get("praise_line", self.current_correct_phrase).replace("[Player Name]", self.player_name)
        item_name = script.get("item_awarded", "Progression Item")

        speaker_surf = self.dialog_header_font.render(f"{speaker_name} - Well Done! (Correct)", True, (74, 222, 128))
        self.screen.blit(speaker_surf, (box_x + 28, box_y + 20))

        lines = self.wrap_text(praise_msg, self.dialog_q_font, box_w - 56)
        y_off = box_y + 75
        for l in lines[:2]:
            self.screen.blit(self.dialog_q_font.render(l, True, (255, 255, 255)), (box_x + 28, y_off))
            y_off += 30

        reward_msg = f"Awarded: {item_name}!"
        reward_lines = self.wrap_text(reward_msg, self.dialog_hint_font, box_w - 56)
        r_y = y_off + 10
        for rl in reward_lines[:2]:
            self.screen.blit(self.dialog_hint_font.render(rl, True, (253, 230, 138)), (box_x + 28, r_y))
            r_y += 20

        button_w, button_h = 260, 50
        button_x = box_x + (box_w - button_w) // 2
        button_y = box_y + 245
        btn_rect = pygame.Rect(button_x, button_y, button_w, button_h)
        self.correct_btn_rect = btn_rect

        is_hovered = btn_rect.collidepoint(self.cursor_pos)
        bg_color = (22, 163, 74) if is_hovered else (30, 41, 59)
        border_color = (255, 255, 255) if is_hovered else (22, 163, 74)

        pygame.draw.rect(self.screen, bg_color, btn_rect, border_radius=12)
        pygame.draw.rect(self.screen, border_color, btn_rect, 2, border_radius=12)

        c_surf = self.dialog_header_font.render("Continue Fiesta >>", True, (255, 255, 255))
        self.screen.blit(c_surf, c_surf.get_rect(center=btn_rect.center))

    def draw_victory_speech(self):
        """Victory speech on clearing all 5 Barrio Challenges"""
        self._blit_cached_overlay((10, 15, 29, 175))

        box_w, box_h = 780, 420
        box_x = (self.width - box_w) // 2
        box_y = (self.height - box_h) // 2

        pygame.draw.rect(self.screen, (0, 0, 0, 150), (box_x + 4, box_y + 4, box_w, box_h), border_radius=16)

        dialog_rect = pygame.Rect(box_x, box_y, box_w, box_h)
        pygame.draw.rect(self.screen, (15, 23, 42), dialog_rect, border_radius=16)
        pygame.draw.rect(self.screen, (218, 165, 32), dialog_rect, 3, border_radius=16)
        pygame.draw.rect(self.screen, (255, 215, 0), dialog_rect.inflate(-6, -6), 1, border_radius=12)

        mentor = get_mentor_script(self.map_name)
        m_name = mentor.get("mentor_name", "Barrio Leader Mang Jose")
        m_title = mentor.get("mentor_title", "Barrio Community Elder")
        complete_speech = mentor.get("complete_dialogue", "Mabuhay! You have solved all five challenges!").replace("[Player Name]", self.player_name)

        speaker_surf = self.dialog_header_font.render(f"{m_name} ({m_title})", True, (255, 215, 0))
        self.screen.blit(speaker_surf, (box_x + 28, box_y + 20))

        lines = self.wrap_text(complete_speech, self.dialog_q_font, box_w - 56)
        y_text = box_y + 75
        for line in lines[:5]:
            txt_surf = self.dialog_q_font.render(line, True, (248, 250, 252))
            self.screen.blit(txt_surf, (box_x + 28, y_text))
            y_text += 32

        button_w, button_h = 260, 50
        button_x = box_x + (box_w - button_w) // 2
        button_y = box_y + 340
        btn_rect = pygame.Rect(button_x, button_y, button_w, button_h)
        self.victory_btn_rect = btn_rect

        is_hovered = btn_rect.collidepoint(self.cursor_pos)
        bg_color = (255, 215, 0) if is_hovered else (30, 41, 59)
        text_color = (15, 23, 42) if is_hovered else (255, 215, 0)
        border_color = (255, 255, 255) if is_hovered else (218, 165, 32)

        pygame.draw.rect(self.screen, bg_color, btn_rect, border_radius=12)
        pygame.draw.rect(self.screen, border_color, btn_rect, 2, border_radius=12)

        c_surf = self.dialog_header_font.render("Enter Portal >>", True, text_color)
        self.screen.blit(c_surf, c_surf.get_rect(center=btn_rect.center))

    def draw_final_dialog(self):
        self.draw_victory_speech()

    # ============================================================
    # PHILIPPINE CURRENCY MATCHING PUZZLE ENGINE (Knight Guardian)
    # ============================================================
    def init_currency_matching_puzzle(self):
        """Initializes the randomized Philippine Currency Matching Puzzle"""
        self.currency_puzzle_slots = []
        self.currency_puzzle_pieces = []
        self.currency_puzzle_solved = False
        self.currency_puzzle_all_placed = False
        self.dragged_currency_piece = None
        self.currency_drag_offset_x = 0
        self.currency_drag_offset_y = 0
        self.currency_sparkles = []
        self._currency_panel_surf = None
        self._currency_panel_key = None
        self._puzzle_backdrop_surf = None
        self._currency_btn_cache = {}
        self._currency_shadow_cache = {}

        # Obtain randomized pool of 5 Philippine Currency items for this map & playthrough
        pool = get_randomized_quarter2_currency_pool(self.map_name, num_items=5)

        # Panel geometry
        panel_w = min(1140, self.width - 60)
        panel_h = min(620, self.height - 50)
        panel_x = (self.width - panel_w) // 2
        panel_y = (self.height - panel_h) // 2

        num_items = len(pool)
        gap = 16
        slot_w = (panel_w - 60 - (num_items - 1) * gap) // num_items
        slot_h = 160
        slot_y = panel_y + 115

        # 1. Target Slots (Top Row)
        for i, item in enumerate(pool):
            slot_x = panel_x + 30 + i * (slot_w + gap)
            slot_rect = pygame.Rect(slot_x, slot_y, slot_w, slot_h)
            self.currency_puzzle_slots.append({
                "id": item["id"],
                "rect": slot_rect,
                "name": item["name"],
                "value_text": item["value_text"],
                "type": item["type"],
                "color": item.get("color_accent", (218, 165, 32)),
                "matched": False,
                "matched_item": None
            })

        # 2. Draggable Currency Pieces (Bottom Row - Shuffled)
        shuffled_pool = list(pool)
        random.shuffle(shuffled_pool)

        tray_y = slot_y + slot_h + 45
        piece_w = slot_w - 10
        piece_h = 95

        for i, item in enumerate(shuffled_pool):
            piece_x = panel_x + 30 + i * (slot_w + gap) + 5
            piece_rect = pygame.Rect(piece_x, tray_y, piece_w, piece_h)
            token_surf = render_currency_token(item, piece_w, piece_h)
            self.currency_puzzle_pieces.append({
                "id": item["id"],
                "data": item,
                "orig_x": piece_x,
                "orig_y": tray_y,
                "x": piece_x,
                "y": tray_y,
                "w": piece_w,
                "h": piece_h,
                "rect": piece_rect,
                "token_surf": token_surf,
                "is_dragging": False,
                "is_placed": False
            })

        self.currency_puzzle_reset_btn_rect = pygame.Rect(panel_x + 30, panel_y + panel_h - 55, 180, 42)
        self.currency_puzzle_continue_btn_rect = pygame.Rect(panel_x + panel_w - 240, panel_y + panel_h - 55, 210, 42)
        print(f"[CURRENCY PUZZLE] Initialized with {len(pool)} items: {[it['name'] for it in pool]}")

    def reset_currency_matching_puzzle(self):
        """Resets all pieces back to the tray"""
        for piece in self.currency_puzzle_pieces:
            piece["x"] = piece["orig_x"]
            piece["y"] = piece["orig_y"]
            piece["is_dragging"] = False
            piece["is_placed"] = False
        for slot in self.currency_puzzle_slots:
            slot["matched"] = False
            slot["matched_item"] = None
        self.currency_puzzle_all_placed = False
        self.dragged_currency_piece = None
        if getattr(self, 'snap_sound', None):
            self.snap_sound.play()

    def release_dragged_currency_piece(self):
        """Handles dropping a dragged currency token onto slots"""
        if not self.dragged_currency_piece:
            return

        piece = self.dragged_currency_piece
        piece_center = (piece["x"] + piece["w"] // 2, piece["y"] + piece["h"] // 2)

        matched_any = False
        for slot in self.currency_puzzle_slots:
            if slot["rect"].collidepoint(piece_center):
                if slot["id"] == piece["id"] and not slot["matched"]:
                    # Correct Match!
                    slot["matched"] = True
                    slot["matched_item"] = piece["data"]
                    piece["is_placed"] = True
                    piece["is_dragging"] = False
                    piece["x"] = slot["rect"].x + (slot["rect"].w - piece["w"]) // 2
                    piece["y"] = slot["rect"].y + slot["rect"].h - piece["h"] - 10
                    matched_any = True

                    if getattr(self, 'coin_clink', None):
                        self.coin_clink.play()
                    elif getattr(self, 'cash_register', None):
                        self.cash_register.play()

                    # Sparkles
                    for _ in range(16):
                        self.currency_sparkles.append({
                            "x": slot["rect"].centerx + random.randint(-40, 40),
                            "y": slot["rect"].centery + random.randint(-30, 30),
                            "vx": random.uniform(-2.5, 2.5),
                            "vy": random.uniform(-3.5, 0.5),
                            "color": random.choice([(255, 215, 0), (74, 222, 128), (255, 255, 255), (251, 191, 36)]),
                            "life": 0.6,
                            "max_life": 0.6,
                            "rad": random.randint(3, 5)
                        })

                    # Check if all slots matched
                    if all(s["matched"] for s in self.currency_puzzle_slots):
                        self.currency_puzzle_all_placed = True
                        self.currency_puzzle_solved_time = pygame.time.get_ticks()
                        if getattr(self, 'success_sound', None):
                            self.success_sound.play()
                        if hasattr(self, 'celebration_particles'):
                            self.celebration_particles.spawn_burst(self.width // 2, self.height // 2, count=35)
                    break
                else:
                    # Wrong slot
                    break

        if not matched_any:
            piece["x"] = piece["orig_x"]
            piece["y"] = piece["orig_y"]
            piece["is_dragging"] = False
            if getattr(self, 'snap_sound', None):
                self.snap_sound.play()

        self.dragged_currency_piece = None

    def update_currency_matching_puzzle(self, dt):
        """Updates gesture interaction and particle effects in currency puzzle"""
        if not self.currency_puzzle_active:
            return

        for sp in self.currency_sparkles[:]:
            sp["x"] += sp["vx"]
            sp["y"] += sp["vy"]
            sp["life"] -= dt
            if sp["life"] <= 0:
                self.currency_sparkles.remove(sp)

        # Gesture Fist Hold Dragging Support
        if self.fist_closed and not self.dragged_currency_piece and not self.currency_puzzle_all_placed:
            for piece in reversed(self.currency_puzzle_pieces):
                if not piece["is_placed"]:
                    p_rect = pygame.Rect(piece["x"], piece["y"], piece["w"], piece["h"])
                    if p_rect.collidepoint(self.cursor_pos):
                        self.dragged_currency_piece = piece
                        piece["is_dragging"] = True
                        self.currency_drag_offset_x = self.cursor_pos[0] - piece["x"]
                        self.currency_drag_offset_y = self.cursor_pos[1] - piece["y"]
                        if getattr(self, 'snap_sound', None):
                            self.snap_sound.play()
                        break

        if self.dragged_currency_piece:
            if self.fist_closed or pygame.mouse.get_pressed()[0]:
                self.dragged_currency_piece["x"] = self.cursor_pos[0] - self.currency_drag_offset_x
                self.dragged_currency_piece["y"] = self.cursor_pos[1] - self.currency_drag_offset_y
            else:
                self.release_dragged_currency_piece()

    def _ensure_currency_puzzle_caches(self, panel_w, panel_h):
        has_disp = pygame.display.get_surface() is not None
        slot_sig = tuple((s["id"], s["rect"].w, s["rect"].h) for s in self.currency_puzzle_slots)
        panel_key = (panel_w, panel_h, slot_sig)

        if getattr(self, '_currency_panel_surf', None) is None or getattr(self, '_currency_panel_key', None) != panel_key:
            # Include +6px outer drop shadow inside pre-baked panel surface
            surf = pygame.Surface((panel_w + 6, panel_h + 6), pygame.SRCALPHA)
            pygame.draw.rect(surf, (0, 0, 0, 150), (6, 6, panel_w, panel_h), border_radius=16)
            dialog_rect = pygame.Rect(0, 0, panel_w, panel_h)
            pygame.draw.rect(surf, (15, 23, 42), dialog_rect, border_radius=16)
            pygame.draw.rect(surf, (218, 165, 32), dialog_rect, 3, border_radius=16)
            pygame.draw.rect(surf, (255, 215, 0), dialog_rect.inflate(-6, -6), 1, border_radius=12)

            h_font = self.get_ui_font(22, bold=True)
            sub_font = self.get_ui_font(13)
            h_surf = h_font.render("PHILIPPINE CURRENCY MATCHING TRIAL", True, (255, 215, 0))
            surf.blit(h_surf, h_surf.get_rect(center=(panel_w // 2, 32)))

            sub_text = "Drag each Philippine Banknote and Coin to its matching monetary denomination value slot!"
            sub_surf = sub_font.render(sub_text, True, (203, 213, 225))
            surf.blit(sub_surf, sub_surf.get_rect(center=(panel_w // 2, 62)))

            pygame.draw.line(surf, (71, 85, 105), (30, 82), (panel_w - 30, 82), 1)

            tray_lbl_font = self.get_ui_font(12, bold=True)
            tray_lbl = tray_lbl_font.render("CURRENCY TRAY (DRAG & DROP TO MATCHING DENOMINATION SLOT)", True, (251, 191, 36))
            surf.blit(tray_lbl, (32, 300))

            if has_disp:
                try:
                    surf = surf.convert_alpha()
                except Exception:
                    pass
            self._currency_panel_surf = surf
            self._currency_panel_key = panel_key

            # Pre-bake empty and matched card surfaces for each slot
            label_font = self.get_ui_font(13, bold=True)
            sub_label_font = self.get_ui_font(11, bold=True)
            stat_font = self.get_ui_font(10)
            match_font = self.get_ui_font(10, bold=True)

            for slot in self.currency_puzzle_slots:
                sw, sh = slot["rect"].w, slot["rect"].h
                accent_col = slot["color"]
                name_lines = self.wrap_text(slot["name"], sub_label_font, sw - 16)[:2]

                for is_m in (False, True):
                    card = pygame.Surface((sw, sh), pygame.SRCALPHA)
                    bg_col = (20, 35, 30) if is_m else (24, 32, 47)
                    border_col = (34, 197, 94) if is_m else (100, 116, 139)
                    border_w = 3 if is_m else 2
                    pygame.draw.rect(card, bg_col, (0, 0, sw, sh), border_radius=12)
                    pygame.draw.rect(card, border_col, (0, 0, sw, sh), border_w, border_radius=12)

                    h_bar_rect = pygame.Rect(4, 4, sw - 8, 30)
                    pygame.draw.rect(card, (15, 23, 42), h_bar_rect, border_radius=8)
                    pygame.draw.rect(card, accent_col, h_bar_rect, 1, border_radius=8)

                    val_surf = label_font.render(slot["value_text"], True, accent_col)
                    card.blit(val_surf, (12, 9))

                    type_surf = stat_font.render(slot["type"].upper(), True, (203, 213, 225))
                    card.blit(type_surf, (h_bar_rect.right - type_surf.get_width() - 8, 11))

                    ny = 38
                    for nl in name_lines:
                        nl_surf = sub_label_font.render(nl, True, (255, 255, 255))
                        card.blit(nl_surf, (8, ny))
                        ny += 16

                    if is_m:
                        match_badge = match_font.render("MATCHED", True, (74, 222, 128))
                        card.blit(match_badge, (sw // 2 - match_badge.get_width() // 2, sh - 22))
                    else:
                        drop_box = pygame.Rect(8, 68, sw - 16, sh - 78)
                        pygame.draw.rect(card, (30, 41, 59), drop_box, border_radius=8)
                        pygame.draw.rect(card, (71, 85, 105), drop_box, 1, border_radius=8)
                        drop_lbl = stat_font.render("Drop Piece Here", True, (148, 163, 184))
                        card.blit(drop_lbl, drop_lbl.get_rect(center=drop_box.center))

                    if has_disp:
                        try:
                            card = card.convert_alpha()
                        except Exception:
                            pass
                    slot["matched_surf" if is_m else "empty_surf"] = card

    def _get_currency_shadow(self, w, h, alpha):
        cache = getattr(self, '_currency_shadow_cache', None)
        if cache is None:
            cache = {}
            self._currency_shadow_cache = cache
        key = (w, h, alpha)
        s = cache.get(key)
        if s is None:
            s = pygame.Surface((w, h), pygame.SRCALPHA)
            pygame.draw.rect(s, (0, 0, 0, alpha), (0, 0, w, h), border_radius=8)
            if pygame.display.get_surface() is not None:
                try:
                    s = s.convert_alpha()
                except Exception:
                    pass
            cache[key] = s
        return s

    def _get_currency_btn_surf(self, key, w, h, label, bg_col, border_col, txt_col, font_size=13, border_w=1, radius=8):
        cache = getattr(self, '_currency_btn_cache', None)
        if cache is None:
            cache = {}
            self._currency_btn_cache = cache
        surf = cache.get(key)
        if surf is None:
            surf = pygame.Surface((w, h), pygame.SRCALPHA)
            pygame.draw.rect(surf, bg_col, (0, 0, w, h), border_radius=radius)
            pygame.draw.rect(surf, border_col, (0, 0, w, h), border_w, border_radius=radius)
            txt = self.get_ui_font(font_size, bold=True).render(label, True, txt_col)
            surf.blit(txt, txt.get_rect(center=(w // 2, h // 2)))
            if pygame.display.get_surface() is not None:
                try:
                    surf = surf.convert_alpha()
                except Exception:
                    pass
            cache[key] = surf
        return surf

    def draw_currency_matching_puzzle(self, skip_dim=False):
        """Renders the Philippine Currency Matching Puzzle modal dialog"""
        if not skip_dim:
            self._blit_cached_overlay((10, 15, 29, 230))

        panel_w = min(1140, self.width - 60)
        panel_h = min(620, self.height - 50)
        panel_x = (self.width - panel_w) // 2
        panel_y = (self.height - panel_h) // 2

        self._ensure_currency_puzzle_caches(panel_w, panel_h)
        self.screen.blit(self._currency_panel_surf, (panel_x, panel_y))

        # Draw Target Slots (Top Row - pre-baked surfaces)
        for slot in self.currency_puzzle_slots:
            is_m = bool(slot["matched"] and slot["matched_item"])
            self.screen.blit(slot["matched_surf" if is_m else "empty_surf"], slot["rect"].topleft)

        # Draw Placed Pieces (inside their matched slots)
        for piece in self.currency_puzzle_pieces:
            if piece["is_placed"] and piece != self.dragged_currency_piece:
                self.screen.blit(piece["token_surf"], (piece["x"], piece["y"]))

        # Draw Unplaced Pieces in Tray
        for piece in self.currency_puzzle_pieces:
            if not piece["is_placed"] and piece != self.dragged_currency_piece:
                px, py, pw, ph = int(piece["x"]), int(piece["y"]), piece["w"], piece["h"]
                is_hovered = (px <= self.cursor_pos[0] < px + pw) and (py <= self.cursor_pos[1] < py + ph)

                self.screen.blit(self._get_currency_shadow(pw, ph, 80), (px + 3, py + 3))
                self.screen.blit(piece["token_surf"], (px, py))

                if is_hovered:
                    pygame.draw.rect(self.screen, (255, 215, 0), (px - 2, py - 2, pw + 4, ph + 4), 2, border_radius=8)

        # Draw Dragged Piece (on top of everything)
        if self.dragged_currency_piece:
            dp = self.dragged_currency_piece
            dpx, dpy, dpw, dph = int(dp["x"]), int(dp["y"]), dp["w"], dp["h"]
            self.screen.blit(self._get_currency_shadow(dpw, dph, 120), (dpx + 6, dpy + 6))
            self.screen.blit(dp["token_surf"], (dpx, dpy))
            pygame.draw.rect(self.screen, (255, 215, 0), (dpx - 2, dpy - 2, dpw + 4, dph + 4), 2, border_radius=8)

        # Draw Sparkle Particles
        for sp in self.currency_sparkles:
            life_pct = max(0.0, min(1.0, sp["life"] / sp["max_life"]))
            r = max(1, int(sp["rad"] * life_pct))
            pygame.draw.circle(self.screen, sp["color"], (int(sp["x"]), int(sp["y"])), r)

        # Bottom Controls
        r_rect = self.currency_puzzle_reset_btn_rect
        r_hov = r_rect.collidepoint(self.cursor_pos)
        self.screen.blit(
            self._get_currency_btn_surf(
                ("reset", r_hov), r_rect.w, r_rect.h, "Reset Tray",
                (51, 65, 85) if r_hov else (30, 41, 59),
                (203, 213, 225) if r_hov else (100, 116, 139),
                (241, 245, 249),
            ),
            r_rect.topleft,
        )

        # Continue / Unlock Button (Only if all placed)
        if self.currency_puzzle_all_placed:
            c_rect = self.currency_puzzle_continue_btn_rect
            c_hov = c_rect.collidepoint(self.cursor_pos)
            self.screen.blit(
                self._get_currency_btn_surf(
                    ("unlock", c_hov), c_rect.w, c_rect.h, "Unlock Portal >>",
                    (255, 215, 0) if c_hov else (22, 163, 74),
                    (255, 255, 255),
                    (15, 23, 42) if c_hov else (255, 255, 255),
                    font_size=14, border_w=2, radius=10,
                ),
                c_rect.topleft,
            )
            if (self.frame_counter // 16) % 2 == 0:
                pygame.draw.rect(self.screen, (255, 255, 255), c_rect.inflate(4, 4), 2, border_radius=11)

    def draw_knight_guardian(self):
        """Draws the Knight Portal Guardian with interactive indicator and direction"""
        if not getattr(self, 'npc_knight_found', False):
            return

        screen_x = (self.npc_knight_x - self.camera_x) * ZOOM
        screen_y = (self.npc_knight_y - self.camera_y) * ZOOM

        # Draw Knight Sprite based on current direction
        knight_sprite = self.npc_knight_sprite
        if self.npc_knight_dir == "left" and self.npc_knight_left_sprites:
            knight_sprite = self.npc_knight_left_sprites[self.npc_knight_anim_frame % len(self.npc_knight_left_sprites)]
        elif self.npc_knight_dir == "right" and self.npc_knight_right_sprites:
            knight_sprite = self.npc_knight_right_sprites[self.npc_knight_anim_frame % len(self.npc_knight_right_sprites)]
        elif self.npc_knight_dir == "up" and self.npc_knight_up_sprites:
            knight_sprite = self.npc_knight_up_sprites[self.npc_knight_anim_frame % len(self.npc_knight_up_sprites)]
        elif self.npc_knight_dir == "down" and self.npc_knight_down_sprites:
            knight_sprite = self.npc_knight_down_sprites[self.npc_knight_anim_frame % len(self.npc_knight_down_sprites)]

        if knight_sprite:
            scaled_size = int(TILE_SIZE * ZOOM)
            scaled_sprite = self._scaled_sprite_cache.get(knight_sprite)
            if scaled_sprite is None:
                scaled_sprite = pygame.transform.scale(knight_sprite, (scaled_size, scaled_size))
                if pygame.display.get_surface() is not None:
                    try:
                        scaled_sprite = scaled_sprite.convert_alpha()
                    except Exception:
                        pass
                self._scaled_sprite_cache[knight_sprite] = scaled_sprite
            self.screen.blit(scaled_sprite, (screen_x, screen_y))

        # Golden Floor Aura when awaiting challenge
        if self.guardian_knight_state == 1:
            pulse_step = int(((math.sin(self.frame_counter * 0.12) + 1) * 0.5) * 8)
            if not hasattr(self, '_knight_aura_cache'):
                self._knight_aura_cache = {}
            aura_surf = self._knight_aura_cache.get(pulse_step)
            if aura_surf is None:
                aura_surf = pygame.Surface((int(36 * ZOOM), int(16 * ZOOM)), pygame.SRCALPHA)
                pygame.draw.ellipse(aura_surf, (255, 215, 0, int(90 + 70 * (pulse_step / 8.0))), (0, 0, int(36 * ZOOM), int(16 * ZOOM)))
                self._knight_aura_cache[pulse_step] = aura_surf
            self.screen.blit(aura_surf, (screen_x - int(2 * ZOOM), screen_y + int(22 * ZOOM)))

            # Floating Quest Indicator above Knight
            bob = math.sin(self.frame_counter * 0.15) * 3 * ZOOM
            badge_x = screen_x + (TILE_SIZE * ZOOM) / 2 - 8 * ZOOM
            badge_y = screen_y - 20 * ZOOM + bob

            badge_rect = pygame.Rect(badge_x, badge_y, 16 * ZOOM, 16 * ZOOM)
            pygame.draw.rect(self.screen, (255, 215, 0), badge_rect, border_radius=4)
            pygame.draw.rect(self.screen, (0, 0, 0), badge_rect, 1, border_radius=4)

            excl_surf = self.font.render("!", True, (0, 0, 0))
            self.screen.blit(excl_surf, excl_surf.get_rect(center=badge_rect.center))

            # Name Tag Pill
            name_font = self.get_ui_font(int(10 * ZOOM), bold=True)
            name_surf = name_font.render("Knight (Portal Guardian)", True, (255, 235, 120))
            tag_w = name_surf.get_width() + 10
            tag_h = name_surf.get_height() + 4
            tag_x = screen_x + (TILE_SIZE * ZOOM) / 2 - tag_w / 2
            tag_y = badge_y - tag_h - 2

            if not hasattr(self, '_tag_bg_cache'):
                self._tag_bg_cache = {}
            tag_bg = self._tag_bg_cache.get((tag_w, tag_h))
            if tag_bg is None:
                tag_bg = pygame.Surface((tag_w, tag_h), pygame.SRCALPHA)
                tag_bg.fill((15, 23, 42, 210))
                self._tag_bg_cache[(tag_w, tag_h)] = tag_bg
            self.screen.blit(tag_bg, (tag_x, tag_y))
            pygame.draw.rect(self.screen, (255, 215, 0), (tag_x, tag_y, tag_w, tag_h), 1, border_radius=4)
            self.screen.blit(name_surf, (tag_x + 5, tag_y + 2))

    def draw_knight_guardian_prompt(self):
        """Draws the modal dialog when approaching the Knight Guardian at the portal"""
        self._blit_cached_overlay((10, 15, 29, 180))

        box_w, box_h = 780, 380
        box_x = (self.width - box_w) // 2
        box_y = (self.height - box_h) // 2

        pygame.draw.rect(self.screen, (0, 0, 0, 150), (box_x + 4, box_y + 4, box_w, box_h), border_radius=16)
        dialog_rect = pygame.Rect(box_x, box_y, box_w, box_h)
        pygame.draw.rect(self.screen, (15, 23, 42), dialog_rect, border_radius=16)
        pygame.draw.rect(self.screen, (218, 165, 32), dialog_rect, 3, border_radius=16)
        pygame.draw.rect(self.screen, (255, 215, 0), dialog_rect.inflate(-6, -6), 1, border_radius=12)

        # Title
        t_surf = self.dialog_header_font.render("Knight (Grand Fiesta Portal Guardian)", True, (255, 215, 0))
        self.screen.blit(t_surf, (box_x + 28, box_y + 20))

        speech = (
            f"Mabuhay, {self.player_name}! You have solved all 5 barrio math challenges.\n\n"
            "Before passing through the Grand Fiesta Exit Portal, you must prove your mastery of Philippine Currency!\n"
            "Match each banknote and coin to its correct monetary denomination value to unlock the passage."
        )

        lines = speech.split('\n')
        y_text = box_y + 70
        for line in lines:
            if line:
                sub_lines = self.wrap_text(line, self.dialog_q_font, box_w - 56)
                for sl in sub_lines:
                    txt_surf = self.dialog_q_font.render(sl, True, (248, 250, 252))
                    self.screen.blit(txt_surf, (box_x + 28, y_text))
                    y_text += 28
            else:
                y_text += 10

        # Button
        button_w, button_h = 280, 50
        button_x = box_x + (box_w - button_w) // 2
        button_y = box_y + 300
        btn_rect = pygame.Rect(button_x, button_y, button_w, button_h)
        self.currency_trial_start_btn_rect = btn_rect

        is_hovered = btn_rect.collidepoint(self.cursor_pos)
        bg_col = (255, 215, 0) if is_hovered else (30, 41, 59)
        txt_col = (15, 23, 42) if is_hovered else (255, 215, 0)

        pygame.draw.rect(self.screen, bg_col, btn_rect, border_radius=12)
        pygame.draw.rect(self.screen, (255, 255, 255) if is_hovered else (218, 165, 32), btn_rect, 2, border_radius=12)

        c_surf = self.dialog_header_font.render("Begin Currency Trial >>", True, txt_col)
        self.screen.blit(c_surf, c_surf.get_rect(center=btn_rect.center))

    # ============================================================
    # [HOUSE] PROGRESSIVE BAHAY KUBO CONSTRUCTION (Map 5 Specific)
    # ============================================================
    def trigger_kubo_pan_sequence(self, piece_index):
        """Starts cinematic camera pan sequence to the Bahay Kubo plaza construction site in Map 5"""
        self.camera_pan_active = True
        self.camera_pan_start_time = pygame.time.get_ticks()
        self.pan_start_cam_x = self.camera_x
        self.pan_start_cam_y = self.camera_y
        self.kubo_piece_placed_in_pan = False
        
        self.award_anim_active = True
        self.award_anim_piece_idx = piece_index
        self.award_anim_start_time = pygame.time.get_ticks() + 900

    def spawn_kubo_construction_particles(self):
        """Spawns celebratory construction dust & golden sparkles at the Bahay Kubo site"""
        kx = self.kubo_tile_x * TILE_SIZE + 50
        ky = self.kubo_tile_y * TILE_SIZE + 40
        for _ in range(35):
            self.kubo_construction_particles.append({
                "x": kx + random.randint(-40, 40),
                "y": ky + random.randint(-30, 30),
                "vx": random.uniform(-2.5, 2.5),
                "vy": random.uniform(-4.0, -0.5),
                "color": random.choice([(255, 215, 0), (245, 158, 11), (254, 240, 138), (34, 197, 94), (255, 255, 255)]),
                "life": random.uniform(0.8, 1.4),
                "max_life": 1.4,
                "rad": random.randint(3, 6)
            })

    def draw_bahay_kubo(self):
        """Renders the Progressive Bahay Kubo on the Barrio Plaza for Map 5"""
        if self.map_name != "map5.txt":
            return

        world_x = self.kubo_tile_x * TILE_SIZE
        world_y = self.kubo_tile_y * TILE_SIZE
        sx = (world_x - self.camera_x) * ZOOM
        sy = (world_y - self.camera_y) * ZOOM
        
        # Don't draw if completely off-screen
        if sx < -200 or sx > self.width + 200 or sy < -200 or sy > self.height + 200:
            return

        # Base Plaza Cobblestone Patio
        patio_w, patio_h = int(120 * ZOOM), int(40 * ZOOM)
        patio_x = sx - int(10 * ZOOM)
        patio_y = sy + int(70 * ZOOM)
        pygame.draw.ellipse(self.screen, (71, 85, 105), (patio_x, patio_y, patio_w, patio_h))
        pygame.draw.ellipse(self.screen, (148, 163, 184), (patio_x, patio_y, patio_w, patio_h), 2)

        # Stage 0: Ground stakes and blueprint border
        if self.kubo_pieces_collected == 0:
            stake_pts = [
                (sx + 10 * ZOOM, sy + 75 * ZOOM),
                (sx + 90 * ZOOM, sy + 75 * ZOOM),
                (sx + 90 * ZOOM, sy + 95 * ZOOM),
                (sx + 10 * ZOOM, sy + 95 * ZOOM)
            ]
            pygame.draw.polygon(self.screen, (245, 158, 11), stake_pts, 2)
            sign_font = self.get_ui_font(10, bold=True)
            sign_txt = sign_font.render("BAHAY KUBO PLOT", True, (255, 215, 0))
            self.screen.blit(sign_txt, (sx + int(50 * ZOOM - sign_txt.get_width() // 2), sy + int(50 * ZOOM)))
            return

        # --- PIECE 1: BAMBOO STILTS & FLOOR PLATFORM (Piece >= 1) ---
        if self.kubo_pieces_collected >= 1:
            stilt_color = (180, 83, 9)
            stilt_hl = (217, 119, 6)
            stilt_w = max(2, int(4 * ZOOM))
            # 4 Sturdy bamboo legs
            leg_xs = [sx + 16 * ZOOM, sx + 38 * ZOOM, sx + 62 * ZOOM, sx + 84 * ZOOM]
            for lx in leg_xs:
                # Bamboo stilt with rings
                pygame.draw.line(self.screen, stilt_color, (lx, sy + 40 * ZOOM), (lx, sy + 88 * ZOOM), stilt_w)
                pygame.draw.line(self.screen, stilt_hl, (lx - 1, sy + 40 * ZOOM), (lx - 1, sy + 88 * ZOOM), 1)
                for ring_y in [sy + 52 * ZOOM, sy + 66 * ZOOM, sy + 78 * ZOOM]:
                    pygame.draw.line(self.screen, (251, 191, 36), (lx - 2, ring_y), (lx + 2, ring_y), 2)
            
            # Diagonal cross braces underneath
            pygame.draw.line(self.screen, (146, 64, 14), (leg_xs[0], sy + 80 * ZOOM), (leg_xs[1], sy + 45 * ZOOM), 2)
            pygame.draw.line(self.screen, (146, 64, 14), (leg_xs[2], sy + 80 * ZOOM), (leg_xs[3], sy + 45 * ZOOM), 2)

            # Slatted Bamboo Floor Platform
            fl_rect = pygame.Rect(sx + 10 * ZOOM, sy + 38 * ZOOM, 80 * ZOOM, 8 * ZOOM)
            pygame.draw.rect(self.screen, (217, 119, 6), fl_rect, border_radius=2)
            pygame.draw.rect(self.screen, (146, 64, 14), fl_rect, 1, border_radius=2)
            for sl in range(0, int(80 * ZOOM), int(6 * ZOOM)):
                pygame.draw.line(self.screen, (146, 64, 14), (fl_rect.x + sl, fl_rect.y), (fl_rect.x + sl, fl_rect.bottom), 1)

        # --- PIECE 2: WOVEN SAWALI WALLS (Piece >= 2) ---
        if self.kubo_pieces_collected >= 2:
            wall_rect = pygame.Rect(sx + 14 * ZOOM, sy + 6 * ZOOM, 72 * ZOOM, 34 * ZOOM)
            pygame.draw.rect(self.screen, (245, 158, 11), wall_rect)
            pygame.draw.rect(self.screen, (180, 83, 9), wall_rect, 2)
            
            # Sawali diagonal weave pattern
            for d in range(-int(34 * ZOOM), int(72 * ZOOM), int(8 * ZOOM)):
                pygame.draw.line(self.screen, (180, 83, 9), (wall_rect.x + d, wall_rect.y), (wall_rect.x + d + 34 * ZOOM, wall_rect.bottom), 1)
                pygame.draw.line(self.screen, (180, 83, 9), (wall_rect.x + d + 34 * ZOOM, wall_rect.y), (wall_rect.x + d, wall_rect.bottom), 1)

            # Doorway opening (Center-Right)
            door_rect = pygame.Rect(sx + 52 * ZOOM, sy + 14 * ZOOM, 18 * ZOOM, 26 * ZOOM)
            pygame.draw.rect(self.screen, (30, 41, 59), door_rect, border_radius=2)
            pygame.draw.rect(self.screen, (146, 64, 14), door_rect, 2, border_radius=2)

        # --- PIECE 3: CAPIZ SHELL WINDOWS (Piece >= 3) ---
        if self.kubo_pieces_collected >= 3:
            # Left Capiz Window (Propped open with bamboo stick)
            win_rect = pygame.Rect(sx + 20 * ZOOM, sy + 12 * ZOOM, 22 * ZOOM, 18 * ZOOM)
            pygame.draw.rect(self.screen, (15, 23, 42), win_rect)
            shutter_pts = [
                (win_rect.left - 4 * ZOOM, win_rect.top - 4 * ZOOM),
                (win_rect.right + 2 * ZOOM, win_rect.top - 6 * ZOOM),
                (win_rect.right + 2 * ZOOM, win_rect.bottom - 4 * ZOOM),
                (win_rect.left - 4 * ZOOM, win_rect.bottom - 2 * ZOOM)
            ]
            pygame.draw.polygon(self.screen, (254, 240, 138), shutter_pts)
            pygame.draw.polygon(self.screen, (180, 83, 9), shutter_pts, 1)
            pygame.draw.line(self.screen, (180, 83, 9),
                             ((shutter_pts[0][0] + shutter_pts[1][0]) / 2, (shutter_pts[0][1] + shutter_pts[1][1]) / 2),
                             ((shutter_pts[3][0] + shutter_pts[2][0]) / 2, (shutter_pts[3][1] + shutter_pts[2][1]) / 2), 1)
            pygame.draw.line(self.screen, (146, 64, 14), (win_rect.left + 4 * ZOOM, win_rect.bottom),
                             (shutter_pts[3][0] + 2 * ZOOM, shutter_pts[3][1]), 2)

        # --- PIECE 4: NIPA THATCH ROOF (Piece >= 4) ---
        if self.kubo_pieces_collected >= 4:
            roof_top = (sx + 50 * ZOOM, sy - 24 * ZOOM)
            roof_left = (sx + 4 * ZOOM, sy + 10 * ZOOM)
            roof_right = (sx + 96 * ZOOM, sy + 10 * ZOOM)
            roof_pts = [roof_top, roof_right, roof_left]
            
            pygame.draw.polygon(self.screen, (161, 98, 7), roof_pts)
            pygame.draw.polygon(self.screen, (113, 63, 18), roof_pts, 2)

            for layer in range(1, 5):
                ly = sy - 24 * ZOOM + layer * (34 * ZOOM / 5.0)
                spread = layer * (46 * ZOOM / 5.0)
                lx_start = sx + 50 * ZOOM - spread
                lx_end = sx + 50 * ZOOM + spread
                pygame.draw.line(self.screen, (202, 138, 4), (lx_start, ly), (lx_end, ly), 2)
                for fx in range(int(lx_start), int(lx_end), int(5 * ZOOM)):
                    pygame.draw.line(self.screen, (113, 63, 18), (fx, ly), (fx - 2, ly + 4 * ZOOM), 1)

            pygame.draw.line(self.screen, (251, 191, 36), (sx + 44 * ZOOM, sy - 24 * ZOOM), (sx + 56 * ZOOM, sy - 24 * ZOOM), 3)

        # --- PIECE 5: BAMBOO LADDER, BALCONY & FIESTA BANDERITAS (Piece == 5) ---
        if self.kubo_pieces_collected >= 5:
            lad_top_x = sx + 60 * ZOOM
            lad_top_y = sy + 38 * ZOOM
            lad_bot_x = sx + 68 * ZOOM
            lad_bot_y = sy + 88 * ZOOM
            pygame.draw.line(self.screen, (180, 83, 9), (lad_top_x - 3 * ZOOM, lad_top_y), (lad_bot_x - 3 * ZOOM, lad_bot_y), 3)
            pygame.draw.line(self.screen, (180, 83, 9), (lad_top_x + 9 * ZOOM, lad_top_y), (lad_bot_x + 9 * ZOOM, lad_bot_y), 3)
            for r_idx in range(5):
                rt = r_idx / 4.0
                rx1 = (lad_top_x - 3 * ZOOM) + (lad_bot_x - lad_top_x) * rt
                rx2 = (lad_top_x + 9 * ZOOM) + (lad_bot_x - lad_top_x) * rt
                ry = lad_top_y + (lad_bot_y - lad_top_y) * rt
                pygame.draw.line(self.screen, (251, 191, 36), (rx1, ry), (rx2, ry), 2)

            garland_colors = [(239, 68, 68), (59, 130, 246), (251, 191, 36), (34, 197, 94), (168, 85, 247)]
            for gi in range(8):
                gx1 = sx + 8 * ZOOM + gi * (10 * ZOOM)
                gy1 = sy + 8 * ZOOM
                g_tip = (gx1 + 5 * ZOOM, gy1 + 6 * ZOOM)
                g_col = garland_colors[gi % len(garland_colors)]
                pygame.draw.polygon(self.screen, g_col, [(gx1, gy1), (gx1 + 10 * ZOOM, gy1), g_tip])

            p_x = sx + 42 * ZOOM
            p_y = sy + 32 * ZOOM
            pygame.draw.circle(self.screen, (255, 215, 0), (int(p_x), int(p_y)), int(4 * ZOOM))
            pygame.draw.circle(self.screen, (255, 255, 255), (int(p_x), int(p_y)), int(2 * ZOOM))

        # Floating Landmark Name Badge
        b_name_font = self.get_ui_font(11, bold=True)
        b_label = f"BARANGAY BAHAY KUBO ({self.kubo_pieces_collected}/5)"
        b_surf = b_name_font.render(b_label, True, (255, 215, 0) if self.kubo_pieces_collected == 5 else (254, 240, 138))
        badge_w, badge_h = b_surf.get_width() + 14, 24
        badge_rect = pygame.Rect(sx + int(50 * ZOOM - badge_w // 2), sy - int(34 * ZOOM), badge_w, badge_h)
        
        if not hasattr(self, '_kubo_badge_cache'):
            self._kubo_badge_cache = {}
        bg_card = self._kubo_badge_cache.get((badge_w, badge_h))
        if bg_card is None:
            bg_card = pygame.Surface((badge_w, badge_h), pygame.SRCALPHA)
            bg_card.fill((15, 23, 42, 220))
            self._kubo_badge_cache[(badge_w, badge_h)] = bg_card
        self.screen.blit(bg_card, (badge_rect.x, badge_rect.y))
        pygame.draw.rect(self.screen, (218, 165, 32) if self.kubo_pieces_collected < 5 else (34, 197, 94), badge_rect, 1, border_radius=6)
        self.screen.blit(b_surf, (badge_rect.x + 7, badge_rect.y + 3))

        # Draw construction particles in world space
        for cp in self.kubo_construction_particles:
            cpx = (cp["x"] - self.camera_x) * ZOOM
            cpy = (cp["y"] - self.camera_y) * ZOOM
            if 0 <= cpx <= self.width and 0 <= cpy <= self.height:
                r = max(1, int(cp["rad"] * (cp["life"] / cp["max_life"])))
                pygame.draw.circle(self.screen, cp["color"], (int(cpx), int(cpy)), r)

    def draw_kubo_award_animation(self):
        """Draws floating cinematic award card when a new Bahay Kubo piece is assembled"""
        if not self.award_anim_active or self.map_name != "map5.txt":
            return

        now = pygame.time.get_ticks()
        if now < self.award_anim_start_time:
            return

        piece_idx = self.award_anim_piece_idx
        p_info = self.kubo_pieces_info.get(piece_idx, {})
        if not p_info:
            return

        card_w, card_h = 620, 110
        card_x = (self.width - card_w) // 2
        card_y = 65

        if not hasattr(self, '_kubo_award_card_surf'):
            self._kubo_award_card_surf = pygame.Surface((card_w, card_h), pygame.SRCALPHA)
            self._kubo_award_card_surf.fill((15, 23, 42, 235))
        self.screen.blit(self._kubo_award_card_surf, (card_x, card_y))

        pygame.draw.rect(self.screen, (34, 197, 94), (card_x, card_y, card_w, card_h), 2, border_radius=12)
        pygame.draw.rect(self.screen, (255, 215, 0), (card_x + 3, card_y + 3, card_w - 6, card_h - 6), 1, border_radius=10)

        h_txt = self.dialog_header_font.render(f"BAHAY KUBO PIECE {piece_idx}/5 ASSEMBLED!", True, (255, 215, 0))
        self.screen.blit(h_txt, h_txt.get_rect(center=(card_x + card_w // 2, card_y + 24)))

        t_txt = self.dialog_choice_font.render(p_info.get("title", ""), True, (74, 222, 128))
        self.screen.blit(t_txt, t_txt.get_rect(center=(card_x + card_w // 2, card_y + 54)))

        s_txt = self.dialog_hint_font.render(p_info.get("sub", ""), True, (254, 240, 138))
        self.screen.blit(s_txt, s_txt.get_rect(center=(card_x + card_w // 2, card_y + 82)))

    # ============================================================
    # WRAP TEXT HELPER
    # ============================================================
    def wrap_text(self, text, font, max_width):
        from core.font_manager import wrap_multiline_text
        return wrap_multiline_text(text, font, max_width)

    # ============================================================
    # UPDATE PLAYER MOVEMENT (Sprint Boost & Particle Trails)
    # ============================================================
    def update_player_movement(self):
        if not self.state_machine.allows_movement() or (hasattr(self, 'camera_pan_active') and self.camera_pan_active) or (hasattr(self, 'player_block_timer') and self.player_block_timer > 0):
            self.anim_frame = 0
            self.click_dest = None
            return

        current_speed = 6.0 if getattr(self, 'dev_superspeed', False) or (self.main_menu and getattr(self.main_menu, 'dev_superspeed', False)) else ((SPEED * 1.5) if self.speed_boost_timer > 0 else SPEED)
        vx, vy = 0, 0

        # 1. Keyboard Controls Fallback
        keys = pygame.key.get_pressed()
        has_key_input = (keys[pygame.K_LEFT] or keys[pygame.K_a] or keys[pygame.K_RIGHT] or keys[pygame.K_d] or
                         keys[pygame.K_UP] or keys[pygame.K_w] or keys[pygame.K_DOWN] or keys[pygame.K_s])
        if has_key_input:
            self.click_dest = None
            if keys[pygame.K_LEFT] or keys[pygame.K_a]:
                vx = -current_speed
                self.player_dir = "left"
            elif keys[pygame.K_RIGHT] or keys[pygame.K_d]:
                vx = current_speed
                self.player_dir = "right"
            if keys[pygame.K_UP] or keys[pygame.K_w]:
                vy = -current_speed
                self.player_dir = "up"
            elif keys[pygame.K_DOWN] or keys[pygame.K_s]:
                vy = current_speed
                self.player_dir = "down"

        # 2. Click-to-Move Destination
        elif getattr(self, 'click_dest', None) is not None:
            cdx = self.click_dest[0] - self.player_x
            cdy = self.click_dest[1] - self.player_y
            cd_dist = math.hypot(cdx, cdy)
            if cd_dist > 6.0:
                vx = (cdx / cd_dist) * current_speed
                vy = (cdy / cd_dist) * current_speed
                if abs(cdx) > abs(cdy):
                    self.player_dir = "right" if cdx > 0 else "left"
                else:
                    self.player_dir = "down" if cdy > 0 else "up"
            else:
                self.click_dest = None

        # 3. Universal Hand Gesture / Active Cursor Steering
        if getattr(self, 'click_dest', None) is None and not has_key_input:
            is_hand_active = getattr(self, 'hand_detected', False) and getattr(self, 'current_gesture', 'NO HAND') not in ['NO HAND', 'NO HAND (GRACE)']
            is_mouse_active = getattr(self.main_menu, 'mouse_active', False) if self.main_menu else False

            if is_hand_active or is_mouse_active:
                player_screen_x = (self.player_x - self.camera_x + TILE_SIZE / 2) * ZOOM
                player_screen_y = (self.player_y - self.camera_y + TILE_SIZE / 2) * ZOOM
                cursor_x, cursor_y = self.cursor_pos
                dx = cursor_x - player_screen_x
                dy = cursor_y - player_screen_y

                deadzone = 45.0
                max_offset = max(abs(dx), abs(dy))
                if max_offset > deadzone:
                    # Smoothly ramp walk speed from 1.0x at deadzone (45px) to 1.35x at comfortable camera reach (105px)
                    dist_factor = min(1.35, 1.0 + ((max_offset - deadzone) / 60.0) * 0.35)
                    g_speed = current_speed * dist_factor
                    if abs(dx) > deadzone:
                        vx = g_speed if dx > 0 else -g_speed
                    if abs(dy) > deadzone:
                        vy = g_speed if dy > 0 else -g_speed

                    if abs(dx) > abs(dy):
                        self.player_dir = "right" if dx > 0 else "left"
                    else:
                        self.player_dir = "down" if dy > 0 else "up"

        new_x = self.player_x + vx
        new_y = self.player_y + vy

        moved_x, moved_y = False, False
        if self.can_move(new_x, self.player_y):
            self.player_x = new_x
            moved_x = True
        if self.can_move(self.player_x, new_y):
            self.player_y = new_y
            moved_y = True

        if getattr(self, 'click_dest', None) is not None and (vx != 0 or vy != 0):
            if not moved_x and not moved_y:
                self.click_dest = None

        # Spawn festive sparkle particles during speed boost sprint
        if (vx != 0 or vy != 0) and self.speed_boost_timer > 0 and random.random() < 0.4:
            f_cols = [(255, 215, 0), (239, 68, 68), (34, 197, 94), (59, 130, 246), (245, 158, 11)]
            self.fiesta_sparkles.append({
                "x": self.player_x + TILE_SIZE // 2 + random.randint(-8, 8),
                "y": self.player_y + TILE_SIZE - random.randint(0, 8),
                "vx": random.uniform(-0.5, 0.5),
                "vy": random.uniform(-1.0, -0.2),
                "color": random.choice(f_cols),
                "life": 0.5,
                "rad": random.randint(2, 4)
            })

        # Update sparkles
        for sp in self.fiesta_sparkles[:]:
            sp["x"] += sp["vx"]
            sp["y"] += sp["vy"]
            sp["life"] -= 0.016
            if sp["life"] <= 0:
                self.fiesta_sparkles.remove(sp)

        if vx != 0 or vy != 0:
            self.anim_timer += 1
            if hasattr(self, 'dust_particles') and self.anim_timer % 8 == 0:
                self.dust_particles.emit_footstep(
                    (self.player_x + TILE_SIZE // 2) * ZOOM,
                    (self.player_y + TILE_SIZE - 2) * ZOOM,
                    direction=self.player_dir,
                    speed_boost=getattr(self, 'speed_boost_timer', 0) > 0,
                    terrain_color=(200, 190, 170)
                )
            if self.anim_timer >= (8 if self.speed_boost_timer > 0 else 12):
                self.anim_timer = 0
                self.anim_frame = (self.anim_frame + 1) % 2
                if hasattr(self.main_menu, 'audio_manager'):
                    self.main_menu.audio_manager.play_sfx("footstep_stone")
        else:
            self.anim_frame = 0

    # ============================================================
    # DRAW TILE
    # ============================================================
    def draw_tile(self, c, world_x, world_y):
        tile_col = int(world_x // TILE_SIZE)
        tile_row = int(world_y // TILE_SIZE)

        # Base paver variation for terrain / underlay
        paver_var = (tile_col * 7 + tile_row * 13) % 4
        base_paver = self.tile_images.get(f"street_asphalt_{paver_var}", self.fallback_tile)

        is_border = (tile_col == 0 or tile_col == self.COLS - 1 or tile_row == 0 or tile_row == self.ROWS - 1)

        if is_border and c in {'Z', 'M', 'n', 's', 't', 'J', 'Q', 'V', 'X', 'Y', '#'}:
            # Outer perimeter border uses the dedicated wooden spearhead fence
            image = self.tile_images.get("street_wall_fence", self.fallback_tile)
        elif c == 'G' or c in {'P', '1', '2', '3', '4', '5'}:
            image = base_paver
        elif c in {'Z', 'M', 'n', 's', 't', 'J', 'Q', 'V', 'X', 'Y', '#'}:
            # Interior residential blocks: 4-5 tiles long per house style (NO FENCE in terrain!)
            var = ((tile_col // 5) * 3 + (tile_row // 4) * 2) % 4
            image = self.tile_images.get(f"street_wall_{var}", self.fallback_tile)
        elif c in {'a', 'b', 'c', 'g', 'h', 'i', 'F'}:
            # Street elements in the middle: draw cobblestone paver underneath
            prop_img = self.tile_images.get(c, self.fallback_tile)
            
            # Draw paver underlay first
            screen_x = (world_x - self.camera_x) * ZOOM
            screen_y = (world_y - self.camera_y) * ZOOM
            paver_size = int(TILE_SIZE * ZOOM)
            scaled_paver = self._scaled_tile_cache.get((base_paver, paver_size, paver_size))
            if scaled_paver is None:
                scaled_paver = pygame.transform.scale(base_paver, (paver_size, paver_size)).convert_alpha()
                self._scaled_tile_cache[(base_paver, paver_size, paver_size)] = scaled_paver
            self.screen.blit(scaled_paver, (screen_x, screen_y))
            
            image = prop_img
        elif c == 'f':
            image = self.tile_images.get(f"chest_green_{self.tile_anim_frame}", self.fallback_tile)
        elif c == 'k':
            image = self.tile_images.get(f"flag_hanging_red_{self.tile_anim_frame}", self.fallback_tile)
        else:
            image = self.tile_images.get(c, self.fallback_tile)

        w_img, h_img = image.get_size()
        
        # Calculate screen position based on camera and zoom
        screen_x = (world_x - self.camera_x) * ZOOM
        screen_y = (world_y - self.camera_y) * ZOOM
        
        # Center horizontally and align bottom of sprite with bottom of tile
        screen_x += (TILE_SIZE * ZOOM) / 2.0 - (w_img * ZOOM) / 2.0
        screen_y += (TILE_SIZE * ZOOM) - (h_img * ZOOM)
        
        scaled_w = int(w_img * ZOOM)
        scaled_h = int(h_img * ZOOM)
        
        margin = max(scaled_w, scaled_h) * 2
        if (-margin <= screen_x <= self.width + margin and
                -margin <= screen_y <= self.height + margin):
            k = (image, scaled_w, scaled_h)
            scaled_image = self._scaled_tile_cache.get(k)
            if scaled_image is None:
                scaled_image = pygame.transform.scale(image, (scaled_w, scaled_h)).convert_alpha()
                self._scaled_tile_cache[k] = scaled_image
            self.screen.blit(scaled_image, (screen_x, screen_y))

    # ============================================================
    # DRAW NPC
    # ============================================================
    def draw_npc_animated(self, x, y, sprites, anim_frame):
        if not sprites:
            return

        screen_x = (x - self.camera_x) * ZOOM
        screen_y = (y - self.camera_y) * ZOOM

        if (-TILE_SIZE * ZOOM <= screen_x <= self.width + TILE_SIZE * ZOOM and
                -TILE_SIZE * ZOOM <= screen_y <= self.height + TILE_SIZE * ZOOM):
            frame_index = min(anim_frame, len(sprites) - 1)
            sprite = sprites[frame_index]
            scaled_size = int(TILE_SIZE * ZOOM)
            scaled_sprite = self._scaled_sprite_cache.get(sprite)
            if scaled_sprite is None:
                scaled_sprite = pygame.transform.scale(sprite, (scaled_size, scaled_size)).convert_alpha()
                self._scaled_sprite_cache[sprite] = scaled_sprite
            self.screen.blit(scaled_sprite, (screen_x, screen_y))

    def build_prerendered_map(self):
        """Pre-renders Quarter 2 static street & wall layers for 60 FPS on target hardware."""
        scaled_size = int(TILE_SIZE * ZOOM)
        map_w = max(1, self.COLS * scaled_size)
        map_h = max(1, self.ROWS * scaled_size)
        self._bg_map_surface = pygame.Surface((map_w, map_h))
        self._fg_walls_surface = pygame.Surface((map_w, map_h), pygame.SRCALPHA)
        self._anim_bg_tiles = []
        self._anim_fg_tiles = []
        has_disp = pygame.display.get_surface() is not None

        def blit_tile_to(target_surf, c, col, row):
            paver_var = (col * 7 + row * 13) % 4
            base_paver = self.tile_images.get(f"street_asphalt_{paver_var}", self.fallback_tile)
            is_border = (col == 0 or col == self.COLS - 1 or row == 0 or row == self.ROWS - 1)
            px = col * scaled_size
            py = row * scaled_size

            if is_border and c in {'Z', 'M', 'n', 's', 't', 'J', 'Q', 'V', 'X', 'Y', '#'}:
                image = self.tile_images.get("street_wall_fence", self.fallback_tile)
            elif c == 'G' or c in {'P', '1', '2', '3', '4', '5'}:
                image = base_paver
            elif c in {'Z', 'M', 'n', 's', 't', 'J', 'Q', 'V', 'X', 'Y', '#'}:
                var = ((col // 5) * 3 + (row // 4) * 2) % 4
                image = self.tile_images.get(f"street_wall_{var}", self.fallback_tile)
            elif c in {'a', 'b', 'c', 'g', 'h', 'i', 'F'}:
                pk = (base_paver, scaled_size, scaled_size)
                sp = self._scaled_tile_cache.get(pk)
                if sp is None:
                    sp = pygame.transform.scale(base_paver, (scaled_size, scaled_size))
                    if has_disp:
                        try:
                            sp = sp.convert_alpha()
                        except Exception:
                            pass
                    self._scaled_tile_cache[pk] = sp
                target_surf.blit(sp, (px, py))
                image = self.tile_images.get(c, self.fallback_tile)
            else:
                image = self.tile_images.get(c, self.fallback_tile)

            w_img, h_img = image.get_size()
            scaled_w = int(w_img * ZOOM)
            scaled_h = int(h_img * ZOOM)
            dx = int(px + scaled_size / 2.0 - scaled_w / 2.0)
            dy = int(py + scaled_size - scaled_h)
            k = (image, scaled_w, scaled_h)
            si = self._scaled_tile_cache.get(k)
            if si is None:
                si = pygame.transform.scale(image, (scaled_w, scaled_h))
                if has_disp:
                    try:
                        si = si.convert_alpha()
                    except Exception:
                        pass
                self._scaled_tile_cache[k] = si
            target_surf.blit(si, (dx, dy))

        tall_set = {'T', 'o', 'p', 'k', 'Z', 'M', 'n', 's', 't', 'J', 'Q', 'V', 'X', 'Y'}
        for row in range(self.ROWS):
            r_str = self.render_map[row] if row < len(self.render_map) else ""
            for col in range(len(r_str)):
                tile_char = r_str[col]
                if tile_char not in self.WALKABLE_TILES and tile_char not in ('r', 'l', 'u', 'd'):
                    blit_tile_to(self._bg_map_surface, 'G', col, row)
                    if tile_char not in tall_set:
                        if tile_char == 'f':
                            self._anim_bg_tiles.append((tile_char, col * TILE_SIZE, row * TILE_SIZE))
                        else:
                            blit_tile_to(self._bg_map_surface, tile_char, col, row)
                else:
                    if tile_char in {'L', 'H', 'I', 'r', 'l', 'u', 'd', '1', '2', '3', '4', '5'}:
                        blit_tile_to(self._bg_map_surface, 'G', col, row)
                    if tile_char not in {'1', '2', '3', '4', '5'}:
                        if tile_char == 'f':
                            self._anim_bg_tiles.append((tile_char, col * TILE_SIZE, row * TILE_SIZE))
                        else:
                            blit_tile_to(self._bg_map_surface, tile_char, col, row)

                if tile_char in tall_set:
                    if tile_char == 'k':
                        self._anim_fg_tiles.append((tile_char, col * TILE_SIZE, row * TILE_SIZE))
                    else:
                        blit_tile_to(self._fg_walls_surface, tile_char, col, row)

        if has_disp:
            try:
                self._bg_map_surface = self._bg_map_surface.convert()
                self._fg_walls_surface = self._fg_walls_surface.convert_alpha()
            except Exception:
                pass

    def _get_scaled_prop(self, img, w, h):
        key = (img, w, h)
        s = self._scaled_tile_cache.get(key)
        if s is None:
            s = pygame.transform.scale(img, (w, h))
            if pygame.display.get_surface() is not None:
                try:
                    s = s.convert_alpha()
                except Exception:
                    pass
            self._scaled_tile_cache[key] = s
        return s

    def draw_npc_static(self, x, y, sprite):
        if sprite is None:
            return

        screen_x = (x - self.camera_x) * ZOOM
        screen_y = (y - self.camera_y) * ZOOM

        if (-TILE_SIZE * ZOOM <= screen_x <= self.width + TILE_SIZE * ZOOM and
                -TILE_SIZE * ZOOM <= screen_y <= self.height + TILE_SIZE * ZOOM):
            scaled_size = int(TILE_SIZE * ZOOM)
            scaled_sprite = self._scaled_sprite_cache.get(sprite)
            if scaled_sprite is None:
                scaled_sprite = pygame.transform.scale(sprite, (scaled_size, scaled_size))
                if pygame.display.get_surface() is not None:
                    try:
                        scaled_sprite = scaled_sprite.convert_alpha()
                    except Exception:
                        pass
                self._scaled_sprite_cache[sprite] = scaled_sprite
            self.screen.blit(scaled_sprite, (screen_x, screen_y))

    # ============================================================
    # DRAW PLAYER
    # ============================================================
    def draw_player(self):
        screen_x = (self.player_x - self.camera_x) * ZOOM
        screen_y = (self.player_y - self.camera_y) * ZOOM

        # Draw footstep dust beneath player feet
        if hasattr(self, 'dust_particles'):
            self.dust_particles.draw(self.screen, camera_offset=(self.camera_x * ZOOM, self.camera_y * ZOOM))

        if (-TILE_SIZE * ZOOM <= screen_x <= self.width + TILE_SIZE * ZOOM and
                -TILE_SIZE * ZOOM <= screen_y <= self.height + TILE_SIZE * ZOOM):
            sprite = self.player_sprites[self.player_dir][self.anim_frame]
            scaled_size = int(TILE_SIZE * ZOOM)
            scaled_sprite = self._scaled_sprite_cache.get(sprite)
            if scaled_sprite is None:
                scaled_sprite = pygame.transform.scale(sprite, (scaled_size, scaled_size))
                if pygame.display.get_surface() is not None:
                    try:
                        scaled_sprite = scaled_sprite.convert_alpha()
                    except Exception:
                        pass
                self._scaled_sprite_cache[sprite] = scaled_sprite
            self.screen.blit(scaled_sprite, (screen_x, screen_y))


    # ============================================================
    # DRAW
    # ============================================================
    def _draw_q2_post_puzzle_overlays(self):
        # Instruction Modal overlay (Top priority learning modal)
        if getattr(self, 'instruction_modal', None) and self.instruction_modal.is_visible:
            self.instruction_modal.draw(self.cursor_pos)

        # Time's Up modal dialog if timer expired
        if self.time_up_dialog_active:
            self.draw_time_up_dialog()

        # In-Game Universal Pause Modal
        if self.pause_menu.is_paused:
            self.pause_menu.draw_modal(self.cursor_pos)

        # Draw Celebration Particles
        if hasattr(self, 'celebration_particles'):
            self.celebration_particles.draw(self.screen)

        # Draw 3-Star Victory Report Card Modal
        if hasattr(self, 'victory_card') and self.victory_card.active:
            self.victory_card.draw(self.cursor_pos)

        # Draw smooth seamless warp-out transition overlay
        if self.warp_out_active:
            progress = max(0.0, min(1.0, 1.0 - (self.warp_out_timer / self.warp_out_duration)))
            if not hasattr(self, '_warp_overlay_surf') or self._warp_overlay_surf.get_size() != (self.width, self.height):
                self._warp_overlay_surf = pygame.Surface((self.width, self.height), pygame.SRCALPHA)
            self._warp_overlay_surf.fill((254, 243, 199, int(progress * 255)))
            center = (self.width // 2, self.height // 2)
            max_r = int(math.hypot(self.width, self.height) / 2)
            r = int(progress * max_r)
            if r > 0:
                pygame.draw.circle(self._warp_overlay_surf, (255, 215, 0, int((1.0 - progress) * 230)), center, r, max(3, int(10 * ZOOM)))
            self.screen.blit(self._warp_overlay_surf, (0, 0))

    def draw(self):
        is_puzzle = (
            getattr(self, 'guardian_knight_state', 0) != 2
            and self.quiz_state not in (1, 2, 3, 4, 5)
            and (self.state_machine.is_cognitive_puzzle() or getattr(self, 'currency_puzzle_active', False))
        )
        if not is_puzzle:
            self._puzzle_backdrop_surf = None
        elif getattr(self, '_puzzle_backdrop_surf', None) is not None and self._puzzle_backdrop_surf.get_size() == (self.width, self.height):
            if getattr(self, 'greeting_dialog', None) and self.greeting_dialog.is_visible:
                self.greeting_dialog.hide()
            self.screen.blit(self._puzzle_backdrop_surf, (0, 0))
            self.pause_menu.draw_button(self.cursor_pos)
            self.draw_currency_matching_puzzle(skip_dim=True)
            self._draw_q2_post_puzzle_overlays()
            return

        self.screen.fill((10, 14, 23))

        start_col = max(0, int(self.camera_x / TILE_SIZE) - 2)
        end_col = min(self.COLS, int((self.camera_x + self.width / ZOOM) / TILE_SIZE) + 3)
        start_row = max(0, int(self.camera_y / TILE_SIZE) - 2)
        end_row = min(self.ROWS, int((self.camera_y + self.height / ZOOM) / TILE_SIZE) + 3)
        cam_px = int(self.camera_x * ZOOM)
        cam_py = int(self.camera_y * ZOOM)

        # Pass 1: Pre-rendered ground & low obstacles + animated chests (ALWAYS IN THE BACK)
        if getattr(self, '_bg_map_surface', None) is not None:
            self.screen.blit(self._bg_map_surface, (-cam_px, -cam_py))
            for tc, wx, wy in getattr(self, '_anim_bg_tiles', ()):
                self.draw_tile(tc, wx, wy)
        else:
            for row in range(start_row, end_row):
                for col in range(start_col, end_col):
                    if row < len(self.render_map) and col < len(self.render_map[row]):
                        tile_char = self.render_map[row][col]
                        if tile_char not in self.WALKABLE_TILES and tile_char not in ['r', 'l', 'u', 'd']:
                            self.draw_tile('G', col * TILE_SIZE, row * TILE_SIZE)
                            if tile_char not in {'T', 'o', 'p', 'k', 'Z', 'M', 'n', 's', 't', 'J', 'Q', 'V', 'X', 'Y'}:
                                self.draw_tile(tile_char, col * TILE_SIZE, row * TILE_SIZE)
                        else:
                            if tile_char in {'L', 'H', 'I', 'r', 'l', 'u', 'd', '1', '2', '3', '4', '5'}:
                                self.draw_tile('G', col * TILE_SIZE, row * TILE_SIZE)
                            if tile_char not in {'1', '2', '3', '4', '5'}:
                                self.draw_tile(tile_char, col * TILE_SIZE, row * TILE_SIZE)

        # Pass 2: Pre-rendered tall walls + animated hanging flags (ALWAYS IN THE BACK - Never overlaps floating graphics)
        if getattr(self, '_fg_walls_surface', None) is not None:
            self.screen.blit(self._fg_walls_surface, (-cam_px, -cam_py))
            for tc, wx, wy in getattr(self, '_anim_fg_tiles', ()):
                self.draw_tile(tc, wx, wy)
        else:
            for row in range(start_row, end_row):
                for col in range(start_col, end_col):
                    if row < len(self.render_map) and col < len(self.render_map[row]):
                        tile_char = self.render_map[row][col]
                        if tile_char in {'T', 'o', 'p', 'k', 'Z', 'M', 'n', 's', 't', 'J', 'Q', 'V', 'X', 'Y'}:
                            self.draw_tile(tile_char, col * TILE_SIZE, row * TILE_SIZE)

        # Draw Piko (Hopscotch) Chalk Court on pavement near Station 4 (Ate Maya) if not cleared
        if 4 in self.quiz_stations and self.quiz_station_index <= 4 and self.quiz_state < 6:
            mx, my = self.quiz_stations[4]
            px_start = int(((mx - 2) * TILE_SIZE - self.camera_x) * ZOOM)
            py_start = int((my * TILE_SIZE - self.camera_y) * ZOOM)
            pw = int(24 * ZOOM)
            ph = int(14 * ZOOM)
            chalk_col = (160, 195, 230)
            pygame.draw.rect(self.screen, chalk_col, (px_start, py_start, pw, ph), 1)
            pygame.draw.rect(self.screen, chalk_col, (px_start, py_start + ph, pw, ph), 1)
            pygame.draw.rect(self.screen, chalk_col, (px_start - pw // 2, py_start + ph * 2, pw * 2, ph), 1)

        # Always draw portals: locked gate when quiz_state < 6, radiant active vortex when quiz_state == 6
        for portal in self.portals:
            portal.draw(self.screen, self.camera_x, self.camera_y, ZOOM, self.width, self.height, is_unlocked=(self.quiz_state == 6), frame_counter=self.frame_counter)

        # Draw Hierarchy Pathfinder Visual Guide Trail
        if hasattr(self, 'path_guide'):
            self.path_guide.draw()

        # Draw Progressive Traditional Bahay Kubo on Barrio Plaza in Map 5
        self.draw_bahay_kubo()

        # Landmark Props
        sq_prop_sz = int(TILE_SIZE * ZOOM)
        if 2 in self.quiz_stations and "prop_sorbetes_cart" in self.tile_images:
            st_x, st_y = self.quiz_stations[2]
            cart_img = self.tile_images["prop_sorbetes_cart"]
            cx_c = (st_x + 1) * TILE_SIZE
            cy_c = st_y * TILE_SIZE
            scaled_cart = self._get_scaled_prop(cart_img, sq_prop_sz, sq_prop_sz)
            self.screen.blit(scaled_cart, ((cx_c - self.camera_x) * ZOOM, (cy_c - self.camera_y) * ZOOM))

        if 3 in self.quiz_stations and "prop_jeep_sign" in self.tile_images:
            st_x, st_y = self.quiz_stations[3]
            sign_img = self.tile_images["prop_jeep_sign"]
            sx_s = (st_x + 1) * TILE_SIZE
            sy_s = st_y * TILE_SIZE
            scaled_sign = self._get_scaled_prop(sign_img, sq_prop_sz, sq_prop_sz)
            self.screen.blit(scaled_sign, ((sx_s - self.camera_x) * ZOOM, (sy_s - self.camera_y) * ZOOM))

        # Station 1 Prop: Sari-Sari Store Awning above Tomas (if not cleared)
        if 1 in self.quiz_stations and self.quiz_station_index <= 1 and self.quiz_state < 6 and "prop_sari_awning" in self.tile_images:
            tx, ty = self.quiz_stations[1]
            awn_img = self.tile_images["prop_sari_awning"]
            scaled_awn = self._get_scaled_prop(awn_img, sq_prop_sz, int(14 * ZOOM))
            self.screen.blit(scaled_awn, ((tx * TILE_SIZE - self.camera_x) * ZOOM, ((ty - 0.4) * TILE_SIZE - self.camera_y) * ZOOM))

        # Station 5 Prop: Glowing Christmas Parol Star on wall above Lola Rosa (if not cleared)
        if 5 in self.quiz_stations and self.quiz_station_index <= 5 and self.quiz_state < 6 and "prop_parol" in self.tile_images:
            lx, ly = self.quiz_stations[5]
            parol_img = self.tile_images["prop_parol"]
            scaled_parol = self._get_scaled_prop(parol_img, sq_prop_sz, sq_prop_sz)
            self.screen.blit(scaled_parol, ((lx * TILE_SIZE - self.camera_x) * ZOOM, ((ly - 1) * TILE_SIZE - self.camera_y) * ZOOM))

        # Tasteful Entrance Banderitas across starting arch (Row 1 only)
        if start_row <= 1 <= end_row:
            b_colors = [(230, 75, 60), (245, 195, 35), (50, 180, 80), (50, 150, 220), (160, 90, 180)]
            y_px = int((1 * TILE_SIZE - self.camera_y) * ZOOM)
            x_start = int((start_col * TILE_SIZE - self.camera_x) * ZOOM)
            x_end = int((end_col * TILE_SIZE - self.camera_x) * ZOOM)
            pygame.draw.line(self.screen, (100, 105, 115), (x_start, y_px), (x_end, y_px), 1)
            step = int(16 * ZOOM)
            for fx in range(x_start, x_end, step):
                fcol = b_colors[(fx // step) % len(b_colors)]
                pts = [(fx, y_px), (fx + step - 2, y_px), (fx + step // 2, y_px + int(8 * ZOOM))]
                pygame.draw.polygon(self.screen, fcol, pts)

        # Pass 3: Character & NPC Bodies + Ground Pedestals
        for num, (st_x, st_y) in self.quiz_stations.items():
            info = self.station_npc_info.get(num, {})
            frames = info.get("frames", [])
            anim_frame = info.get("anim_frame", 0)
            world_x = st_x * TILE_SIZE
            world_y = st_y * TILE_SIZE

            cx = (world_x + TILE_SIZE // 2 - self.camera_x) * ZOOM
            cy = (world_y + TILE_SIZE - self.camera_y) * ZOOM
            is_answered = (num < self.quiz_station_index or info.get("cleared", False))
            is_active = (num == self.quiz_station_index and self.quiz_state == 0)

            # Ground pedestal & contact shadow
            is_first_correct = self.first_attempt_correct.get(num, True)
            if is_answered:
                ped_color = (34, 197, 94) if is_first_correct else (239, 68, 68)
            else:
                ped_color = (251, 191, 36)
            draw_npc_ground_pedestal(
                self.screen, cx, cy,
                rx=int(16 * ZOOM), ry=int(8 * ZOOM),
                is_active=is_active,
                color=ped_color,
                pulse_phase=self.frame_counter * 0.12
            )

            if frames:
                self.draw_npc_animated(world_x, world_y, frames, anim_frame)

        # Draw Knight Portal Guardian
        if getattr(self, 'npc_knight_found', False):
            k_cx = (self.npc_knight_x + TILE_SIZE // 2 - self.camera_x) * ZOOM
            k_cy = (self.npc_knight_y + TILE_SIZE - self.camera_y) * ZOOM
            is_k_active = (self.quiz_state == 6 and getattr(self, 'knight_guardian_active', True))
            draw_npc_ground_pedestal(self.screen, k_cx, k_cy, rx=int(16 * ZOOM), ry=int(8 * ZOOM), is_active=is_k_active, color=(59, 130, 246), pulse_phase=self.frame_counter * 0.12)
            self.draw_knight_guardian()

        self.draw_player()

        # Pass 4: Floating Graphics, Overhead Badges & Beacon Checkmarks (ALWAYS ON TOP)
        for num, (st_x, st_y) in self.quiz_stations.items():
            info = self.station_npc_info.get(num, {})
            world_x = st_x * TILE_SIZE
            world_y = st_y * TILE_SIZE

            cx = (world_x + TILE_SIZE // 2 - self.camera_x) * ZOOM
            top_y = (world_y - self.camera_y) * ZOOM

            is_answered = (num < self.quiz_station_index or info.get("cleared", False))
            is_active = (num == self.quiz_station_index and self.quiz_state == 0)
            is_first_correct = self.first_attempt_correct.get(num, True)

            if is_answered:
                if is_first_correct:
                    draw_beacon_marker(self.screen, cx, top_y, color=(34, 197, 94), beacon_type="check", offset_y=int(-30 * ZOOM))
                else:
                    draw_beacon_marker(self.screen, cx, top_y, color=(239, 68, 68), beacon_type="cross", offset_y=int(-30 * ZOOM))
            else:
                # Every single unanswered station NPC displays a floating question mark (no names overhead)
                q_col = (251, 191, 36) if is_active else (226, 180, 20)
                draw_beacon_marker(self.screen, cx, top_y, color=q_col, beacon_type="question", offset_y=int(-32 * ZOOM))

        if getattr(self, 'npc_knight_found', False):
            k_cx = (self.npc_knight_x + TILE_SIZE // 2 - self.camera_x) * ZOOM
            k_top = (self.npc_knight_y - self.camera_y) * ZOOM
            is_k_active = (self.quiz_state == 6 and getattr(self, 'knight_guardian_active', True))
            if is_k_active:
                draw_beacon_marker(self.screen, k_cx, k_top, color=(59, 130, 246), beacon_type="exclamation", offset_y=int(-35 * ZOOM))

        # Draw Click-to-Move Target Beacon
        if getattr(self, 'click_dest', None) is not None:
            cd_screen_x = int((self.click_dest[0] - self.camera_x + TILE_SIZE // 2) * ZOOM)
            cd_screen_y = int((self.click_dest[1] - self.camera_y + TILE_SIZE // 2) * ZOOM)
            pulse = math.sin(self.frame_counter * 0.2) * 3 + 8
            pygame.draw.circle(self.screen, (56, 189, 248), (cd_screen_x, cd_screen_y), int(pulse), 2)
            pygame.draw.circle(self.screen, (255, 255, 255), (cd_screen_x, cd_screen_y), 3)

        # Draw Active Objective NPC Indicator and Off-Screen Compass Pointer
        from core.settings_manager import is_objective_finder_enabled
        if is_objective_finder_enabled() and self.quiz_state == 0 and self.quiz_station_index in self.quiz_stations:
            st_x, st_y = self.quiz_stations[self.quiz_station_index]
            npc_center_x = st_x * TILE_SIZE + TILE_SIZE // 2
            npc_center_y = st_y * TILE_SIZE + TILE_SIZE // 2
            
            screen_npc_x = (st_x * TILE_SIZE - self.camera_x) * ZOOM
            screen_npc_y = (st_y * TILE_SIZE - self.camera_y) * ZOOM
            
            npc_name = self.station_npc_info.get(self.quiz_station_index, {}).get("name", f"Station {self.quiz_station_index}")
            
            # 2. Off-Screen Directional Compass Pointer (Guides Grade 2 student when NPC is off-screen)
            is_on_screen = (40 <= screen_npc_x <= self.width - 60 and 40 <= screen_npc_y <= self.height - 110)
            if not is_on_screen:
                player_screen_x = (self.player_x - self.camera_x) * ZOOM
                player_screen_y = (self.player_y - self.camera_y) * ZOOM
                
                dx = screen_npc_x - player_screen_x
                dy = screen_npc_y - player_screen_y
                dist_tiles = int(math.hypot(self.player_x - st_x * TILE_SIZE, self.player_y - st_y * TILE_SIZE) // TILE_SIZE)
                
                angle = math.atan2(dy, dx)
                margin = 55
                clamp_x = max(margin, min(self.width - margin, player_screen_x + math.cos(angle) * 180))
                clamp_y = max(margin, min(self.height - 100, player_screen_y + math.sin(angle) * 180))
                
                # Draw glowing radar pointer pill
                ptr_font = self.get_ui_font(12, bold=True)
                ptr_text = f">> {npc_name} ({dist_tiles}m)"
                ptr_surf = ptr_font.render(ptr_text, True, (15, 23, 42))
                pw = ptr_surf.get_width() + 16
                ph = 26
                
                ptr_rect = pygame.Rect(clamp_x - pw // 2, clamp_y - ph // 2, pw, ph)
                pygame.draw.rect(self.screen, (255, 215, 0), ptr_rect, border_radius=8)
                pygame.draw.rect(self.screen, (255, 255, 255), ptr_rect, 2, border_radius=8)
                self.screen.blit(ptr_surf, (ptr_rect.x + 8, ptr_rect.y + 4))

        # 2b. Off-Screen Directional Pointer for Knight Guardian (Portal Trial)
        if self.quiz_station_index > 5 and not self.currency_puzzle_solved and getattr(self, 'npc_knight_found', False):
            screen_k_x = (self.npc_knight_tile_x * TILE_SIZE - self.camera_x) * ZOOM
            screen_k_y = (self.npc_knight_tile_y * TILE_SIZE - self.camera_y) * ZOOM
            is_on_screen = (40 <= screen_k_x <= self.width - 60 and 40 <= screen_k_y <= self.height - 110)
            if not is_on_screen:
                player_screen_x = (self.player_x - self.camera_x) * ZOOM
                player_screen_y = (self.player_y - self.camera_y) * ZOOM
                dx = screen_k_x - player_screen_x
                dy = screen_k_y - player_screen_y
                dist_tiles = int(math.hypot(self.player_x - self.npc_knight_tile_x * TILE_SIZE, self.player_y - self.npc_knight_tile_y * TILE_SIZE) // TILE_SIZE)
                angle = math.atan2(dy, dx)
                margin = 55
                clamp_x = max(margin, min(self.width - margin, player_screen_x + math.cos(angle) * 180))
                clamp_y = max(margin, min(self.height - 100, player_screen_y + math.sin(angle) * 180))

                ptr_font = self.get_ui_font(12, bold=True)
                ptr_text = f">> Knight Guardian ({dist_tiles}m)"
                ptr_surf = ptr_font.render(ptr_text, True, (15, 23, 42))
                pw = ptr_surf.get_width() + 16
                ph = 26

                ptr_rect = pygame.Rect(clamp_x - pw // 2, clamp_y - ph // 2, pw, ph)
                pygame.draw.rect(self.screen, (255, 215, 0), ptr_rect, border_radius=8)
                pygame.draw.rect(self.screen, (255, 255, 255), ptr_rect, 2, border_radius=8)
                self.screen.blit(ptr_surf, (ptr_rect.x + 8, ptr_rect.y + 4))

        # 3. Off-Screen Directional Pointer for Exit Portal (When all 5 challenges cleared)
        if is_objective_finder_enabled() and self.quiz_state == 6 and self.portals:
            exit_p = self.portals[0]
            portal_cx = exit_p.get_center_x()
            portal_cy = exit_p.get_center_y()
            screen_p_x = (portal_cx - self.camera_x) * ZOOM
            screen_p_y = (portal_cy - self.camera_y) * ZOOM
            is_on_screen = (40 <= screen_p_x <= self.width - 60 and 40 <= screen_p_y <= self.height - 110)
            if not is_on_screen:
                player_screen_x = (self.player_x - self.camera_x) * ZOOM
                player_screen_y = (self.player_y - self.camera_y) * ZOOM
                dx = screen_p_x - player_screen_x
                dy = screen_p_y - player_screen_y
                dist_tiles = int(math.hypot(self.player_x - portal_cx, self.player_y - portal_cy) // TILE_SIZE)
                angle = math.atan2(dy, dx)
                margin = 55
                clamp_x = max(margin, min(self.width - margin, player_screen_x + math.cos(angle) * 180))
                clamp_y = max(margin, min(self.height - 100, player_screen_y + math.sin(angle) * 180))

                ptr_font = self.get_ui_font(12, bold=True)
                ptr_text = f">> Exit Portal ({dist_tiles}m)"
                ptr_surf = ptr_font.render(ptr_text, True, (15, 23, 42))
                pw = ptr_surf.get_width() + 16
                ph = 26

                ptr_rect = pygame.Rect(clamp_x - pw // 2, clamp_y - ph // 2, pw, ph)
                pygame.draw.rect(self.screen, (74, 222, 128), ptr_rect, border_radius=8)
                pygame.draw.rect(self.screen, (255, 255, 255), ptr_rect, 2, border_radius=8)
                self.screen.blit(ptr_surf, (ptr_rect.x + 8, ptr_rect.y + 4))

        # Draw Fiesta Sparkle Particles during Speed Boost Sprint & Mini-Puzzle Solved Celebration
        for sp in self.fiesta_sparkles:
            if sp.get("is_screen"):
                sx = sp["x"]
                sy = sp["y"]
            else:
                sx = (sp["x"] - self.camera_x) * ZOOM
                sy = (sp["y"] - self.camera_y) * ZOOM
            if 0 <= sx <= self.width and 0 <= sy <= self.height:
                base_r = sp.get("rad", sp.get("size", 3))
                life_pct = max(0.0, min(1.0, sp.get("life", 0.5) / sp.get("max_life", 0.5)))
                r = max(1, int(base_r * life_pct))
                pygame.draw.circle(self.screen, sp.get("color", (255, 215, 0)), (int(sx), int(sy)), r)

        # Check whether any modal dialog, minigame, speech, or menu is active
        modal_open = self.is_modal_active()

        # Draw In-World Floating Barrio Banner Alert (During Sprint or Portal Unlock)
        # Suppressed during modals or during Bahay Kubo cinematic award card to prevent overlapping text windows
        if self.banner_timer > 0 and self.banner_text and not modal_open and not (self.award_anim_active and self.map_name == "map5.txt"):
            b_w, b_h = 680, 64
            b_x = (self.width - b_w) // 2
            b_y = 70
            
            if not hasattr(self, '_banner_bg_surf'):
                self._banner_bg_surf = pygame.Surface((b_w, b_h), pygame.SRCALPHA)
                self._banner_bg_surf.fill((15, 23, 42, 230))
            self.screen.blit(self._banner_bg_surf, (b_x, b_y))
            pygame.draw.rect(self.screen, (245, 158, 11), (b_x, b_y, b_w, b_h), 2, border_radius=10)
            
            t_surf = self.dialog_header_font.render(self.banner_text, True, (255, 215, 0))
            self.screen.blit(t_surf, (b_x + (b_w - t_surf.get_width()) // 2, b_y + 10))
            
            s_surf = self.dialog_hint_font.render(self.banner_sub, True, (254, 240, 138))
            self.screen.blit(s_surf, (b_x + (b_w - s_surf.get_width()) // 2, b_y + 36))

        # Draw Cinematic Bahay Kubo Award Card Overlay in Map 5 (Suppressed during modal dialogs)
        if not modal_open:
            self.draw_kubo_award_animation()

        # In-Game Universal Pause Button (Top-Right, always accessible)
        self.pause_menu.draw_button(self.cursor_pos)

        # Draw Exploration HUD UI (Status Card, Guide Button, Objectives Box)
        # Always drawn BEFORE modal dialogs; suppresses inner widgets when modal_open
        self.draw_ui()

        # Draw 10-Minute Stage Timer HUD (Top Center) - Suppressed during modals to avoid header collision
        if not modal_open:
            self.draw_stage_timer_hud()

        # Draw Area Title Animation
        if self.title_active:
            draw_composite_title_wave(
                self.screen,
                self.title_letters,
                self.title_total_width,
                self.title_spacing,
                self.pixel_font_size,
                self.title_elapsed,
            )

        # ----------------------------------------------------
        # MODAL OVERLAYS (Centered Dialogs with dim backdrops)
        # ----------------------------------------------------
        # Quiz Question & Feedback Dialogs
        if self.quiz_state == 1:
            if getattr(self, 'greeting_dialog', None):
                self.greeting_dialog.hide()
            self.draw_quiz_dialog()
        elif self.quiz_state == 2:
            if getattr(self, 'greeting_dialog', None):
                self.greeting_dialog.hide()
            self.draw_wrong_dialog()
        elif self.quiz_state == 3:
            if getattr(self, 'greeting_dialog', None):
                self.greeting_dialog.hide()
            self.draw_correct_dialog()
        elif self.quiz_state == 4:
            if getattr(self, 'greeting_dialog', None):
                self.greeting_dialog.hide()
            self.draw_out_of_tries_dialog()
        elif self.quiz_state == 5:
            if getattr(self, 'greeting_dialog', None):
                self.greeting_dialog.hide()
            self.draw_victory_speech()

        # Knight Guardian Trial Prompt & Currency Matching Trial UI
        if getattr(self, 'guardian_knight_state', 0) == 2:
            if getattr(self, 'greeting_dialog', None):
                self.greeting_dialog.hide()
            self.draw_knight_guardian_prompt()
        elif self.state_machine.is_cognitive_puzzle() or getattr(self, 'currency_puzzle_active', False):
            if getattr(self, 'greeting_dialog', None):
                self.greeting_dialog.hide()
            self._blit_cached_overlay((10, 15, 29, 230))
            snap = self.screen.copy()
            if pygame.display.get_surface() is not None:
                try:
                    snap = snap.convert()
                except Exception:
                    pass
            self._puzzle_backdrop_surf = snap
            self.draw_currency_matching_puzzle(skip_dim=True)

        # Proximity NPC Greeting Dialog (MUTUALLY EXCLUSIVE: only during exploration when no modal/dialog is open)
        instr_visible = getattr(self, 'instruction_modal', None) and self.instruction_modal.is_visible
        if getattr(self, 'greeting_dialog', None) and self.greeting_dialog.is_visible:
            if (self.quiz_state != 0
                or getattr(self, 'currency_puzzle_active', False)
                or getattr(self, 'guardian_knight_state', 0) in [2, 3, 4]
                or instr_visible
                or self.time_up_dialog_active
                or self.pause_menu.is_paused):
                self.greeting_dialog.hide()
            else:
                self.greeting_dialog.draw(self.cursor_pos)

        self._draw_q2_post_puzzle_overlays()

    def draw_character_completion_status_hud(self):
        """Draws character question completion status card at top-left of the game interface."""
        tot_st = getattr(self, 'active_station_count', len(self.quiz_questions))
        if getattr(self, 'station_npc_info', None):
            completed = sum(
                1 for sid, info in self.station_npc_info.items()
                if sid <= tot_st and info.get("cleared", False)
            )
            if self.quiz_state >= 6:
                completed = tot_st
        else:
            completed = min(tot_st, max(0, self.quiz_station_index - 1) if self.quiz_state < 6 else tot_st)
        is_all_done = (completed >= tot_st and tot_st > 0) or (self.quiz_state >= 6)

        from core.font_manager import get_ui_scale, get_scaled_font
        _qs = get_ui_scale(self.width, self.height)
        _hud_names = ["Segoe UI", "Tahoma", "Verdana", "Calibri", "Arial"]
        card_w, card_h = int(310 * _qs), int(72 * _qs)
        card_x = 18
        card_y = 16

        # Translucent slate blue background (alpha = 220, cached once)
        if getattr(self, '_char_status_bg_surf', None) is None or self._char_status_bg_surf.get_size() != (card_w, card_h):
            bg_surf = pygame.Surface((card_w, card_h), pygame.SRCALPHA)
            bg_surf.fill((15, 23, 42, 220))
            if pygame.display.get_surface() is not None:
                try:
                    bg_surf = bg_surf.convert_alpha()
                except Exception:
                    pass
            self._char_status_bg_surf = bg_surf

        if getattr(self, '_char_status_shadow_surf', None) is None or self._char_status_shadow_surf.get_size() != (card_w, card_h):
            sh_surf = pygame.Surface((card_w, card_h), pygame.SRCALPHA)
            pygame.draw.rect(sh_surf, (0, 0, 0, 110), (0, 0, card_w, card_h), border_radius=10)
            if pygame.display.get_surface() is not None:
                try:
                    sh_surf = sh_surf.convert_alpha()
                except Exception:
                    pass
            self._char_status_shadow_surf = sh_surf

        # Drop shadow for depth and separation from map tiles
        self.screen.blit(self._char_status_shadow_surf, (card_x, card_y + 3))
        self.screen.blit(self._char_status_bg_surf, (card_x, card_y))

        # Border: Gold while in progress, Emerald Green when all questions completed
        border_col = (34, 197, 94) if is_all_done else (251, 191, 36)
        pygame.draw.rect(self.screen, border_col, (card_x, card_y, card_w, card_h), 2, border_radius=10)
        pygame.draw.rect(self.screen, (51, 65, 85), (card_x + 2, card_y + 2, card_w - 4, card_h - 4), 1, border_radius=8)

        # Avatar circle badge
        av_cx, av_cy = card_x + 18, card_y + 17
        pygame.draw.circle(self.screen, (30, 41, 59), (av_cx, av_cy), 11)
        pygame.draw.circle(self.screen, border_col, (av_cx, av_cy), 11, 1)
        pygame.draw.circle(self.screen, (254, 240, 138), (av_cx, av_cy - 3), 4)
        pygame.draw.arc(self.screen, (254, 240, 138), (av_cx - 6, av_cy + 1, 12, 10), 0, math.pi, 2)

        # Character / Student Name (cached scaled surface so long names never smoothscale every frame)
        char_name = getattr(self, 'player_name', 'Student')
        if getattr(self, '_cached_hud_name_key', None) != char_name or getattr(self, '_cached_hud_name_surf', None) is None:
            name_font = get_scaled_font(_hud_names, 12, bold=True, width=self.width, height=self.height)
            ns = name_font.render(char_name, True, (255, 255, 255))
            max_nw = int(150 * _qs)
            if ns.get_width() > max_nw:
                ns = pygame.transform.smoothscale(ns, (max_nw, ns.get_height()))
            self._cached_hud_name_key = char_name
            self._cached_hud_name_surf = ns
        self.screen.blit(self._cached_hud_name_surf, (card_x + 35, card_y + int(7 * _qs)))

        # Percentage / status badge on top right
        pct = int((completed / max(1, tot_st)) * 100) if tot_st > 0 else 0
        tag_font = get_scaled_font(_hud_names, 12, bold=True, width=self.width, height=self.height)
        tag_text = "✓ CLEARED" if is_all_done else f"{pct}%"
        tag_col = (74, 222, 128) if is_all_done else (254, 240, 138)
        tag_surf = tag_font.render(tag_text, True, tag_col)
        self.screen.blit(tag_surf, tag_surf.get_rect(right=card_x + card_w - 12, centery=card_y + int(17 * _qs)))

        # Questions Completed Line
        q_font = get_scaled_font(_hud_names, 12, bold=True, width=self.width, height=self.height)
        fac = getattr(self, 'first_attempt_correct', {})
        st_info = getattr(self, 'station_npc_info', {})
        correct_count = sum(1 for sid in range(1, tot_st + 1) if (sid < self.quiz_station_index or st_info.get(sid, {}).get("cleared", False) or getattr(self, 'quiz_state', 0) >= 6) and fac.get(sid, True))
        wrong_count = sum(1 for sid in range(1, tot_st + 1) if (sid < self.quiz_station_index or st_info.get(sid, {}).get("cleared", False) or getattr(self, 'quiz_state', 0) >= 6) and not fac.get(sid, True))
        if wrong_count > 0:
            q_text = f"Questions: {completed}/{tot_st} ({correct_count}✓, {wrong_count}✗)"
        else:
            q_text = f"Questions Completed: {completed}/{tot_st}"
        q_surf = q_font.render(q_text, True, (203, 213, 225))
        self.screen.blit(q_surf, (card_x + 12, card_y + int(34 * _qs)))

        # Mini Progress bar
        bar_x = card_x + 12
        bar_y = card_y + card_h - 12
        bar_w = card_w - 24
        bar_h = 5
        pygame.draw.rect(self.screen, (30, 41, 59), (bar_x, bar_y, bar_w, bar_h), border_radius=3)
        pygame.draw.rect(self.screen, (51, 65, 85), (bar_x, bar_y, bar_w, bar_h), 1, border_radius=3)
        if tot_st > 0 and completed > 0:
            fill_w = max(4, int(bar_w * (min(completed, tot_st) / tot_st)))
            fill_col = (34, 197, 94) if is_all_done else (245, 158, 11)
            pygame.draw.rect(self.screen, fill_col, (bar_x, bar_y, fill_w, bar_h), border_radius=3)

    # ============================================================
    # DRAW UI
    # ============================================================
    def draw_ui(self):
        from core.font_manager import get_ui_scale, get_scaled_font, fit_font
        _hud_names = ["Segoe UI", "Tahoma", "Verdana", "Calibri", "Arial"]
        # Do not draw exploration HUD widgets during modal overlays to prevent overlapping text windows
        if self.is_modal_active():
            return

        # Character Question Completion Status HUD Card (Top-Left)
        self.draw_character_completion_status_hud()

        # Draw HUD Guide Button
        self.guide_btn_rect = self.pause_menu.get_guide_btn_rect()
        if getattr(self, 'guide_btn_rect', None):
            hov = self.guide_btn_rect.collidepoint(self.cursor_pos)
            bg = (30, 41, 59) if not hov else (51, 65, 85)
            pygame.draw.rect(self.screen, bg, self.guide_btn_rect, border_radius=8)
            pygame.draw.rect(self.screen, (251, 191, 36) if hov else (203, 213, 225), self.guide_btn_rect, 2, border_radius=8)
            g_font = get_scaled_font(_hud_names, 12, bold=True, width=self.width, height=self.height)
            g_text = g_font.render("[?] Guide", True, (251, 191, 36) if hov else (255, 255, 255))
            self.screen.blit(g_text, g_text.get_rect(center=self.guide_btn_rect.center))

        # HUD Objectives Box (Bottom Center)
        if self.quiz_state in [0, 6]:
            _qs = get_ui_scale(self.width, self.height)
            box_w = min(self.width - 40, int(740 * _qs))
            box_h = int(112 * _qs)
            box_x = (self.width - box_w) // 2
            box_y = self.height - box_h - 12

            # Translucent dark slate background (alpha = 225, cached)
            if not hasattr(self, '_hud_obj_bg_surf') or self._hud_obj_bg_surf.get_size() != (box_w, box_h):
                self._hud_obj_bg_surf = pygame.Surface((box_w, box_h), pygame.SRCALPHA)
                self._hud_obj_bg_surf.fill((15, 23, 42, 225))
                if pygame.display.get_surface() is not None:
                    try:
                        self._hud_obj_bg_surf = self._hud_obj_bg_surf.convert_alpha()
                    except Exception:
                        pass

            if getattr(self, '_hud_obj_shadow_surf', None) is None or self._hud_obj_shadow_surf.get_size() != (box_w, box_h):
                sh_surf = pygame.Surface((box_w, box_h), pygame.SRCALPHA)
                pygame.draw.rect(sh_surf, (0, 0, 0, 110), (0, 0, box_w, box_h), border_radius=12)
                if pygame.display.get_surface() is not None:
                    try:
                        sh_surf = sh_surf.convert_alpha()
                    except Exception:
                        pass
                self._hud_obj_shadow_surf = sh_surf

            # Drop shadow for depth and map separation
            self.screen.blit(self._hud_obj_shadow_surf, (box_x, box_y + 3))
            self.screen.blit(self._hud_obj_bg_surf, (box_x, box_y))

            tot_st = getattr(self, 'active_station_count', len(self.quiz_questions))
            cleared_count = max(0, self.quiz_station_index - 1) if self.quiz_state < 6 else tot_st
            fac = getattr(self, 'first_attempt_correct', {})
            correct_count = sum(1 for sid in range(1, tot_st + 1) if (sid < self.quiz_station_index or self.station_npc_info.get(sid, {}).get("cleared", False) or self.quiz_state >= 6) and fac.get(sid, True))
            wrong_count = sum(1 for sid in range(1, tot_st + 1) if (sid < self.quiz_station_index or self.station_npc_info.get(sid, {}).get("cleared", False) or self.quiz_state >= 6) and not fac.get(sid, True))
            is_complete = (cleared_count >= tot_st and tot_st > 0) or (self.quiz_state >= 6)

            # Border: Radiant Gold when in progress, Emerald Green when complete
            border_color = (34, 197, 94) if is_complete else (251, 191, 36)
            pygame.draw.rect(self.screen, border_color, (box_x, box_y, box_w, box_h), 2, border_radius=12)
            pygame.draw.rect(self.screen, (51, 65, 85), (box_x + 2, box_y + 2, box_w - 4, box_h - 4), 1, border_radius=10)

            # Header title in Gold
            title_font = get_scaled_font(_hud_names, 13, bold=True, width=self.width, height=self.height)
            title_surf = title_font.render("★ BARANGAY KALYE OBJECTIVES", True, (255, 215, 0))
            self.screen.blit(title_surf, (box_x + 16, box_y + 8))

            # Progress badge pills on top right (with prominent Wrong indicator if wrong answers exist)
            pill_font = get_scaled_font(_hud_names, 11, bold=True, width=self.width, height=self.height)
            ph = 22
            py_pill = box_y + 7
            if wrong_count > 0:
                wrong_surf = pill_font.render(f"✗ {wrong_count} Wrong", True, (254, 202, 202))
                pw_w = wrong_surf.get_width() + 16
                px_w = box_x + box_w - pw_w - 14
                pygame.draw.rect(self.screen, (185, 28, 28), (px_w, py_pill, pw_w, ph), border_radius=11)
                pygame.draw.rect(self.screen, (248, 113, 113), (px_w, py_pill, pw_w, ph), 1, border_radius=11)
                self.screen.blit(wrong_surf, wrong_surf.get_rect(center=(px_w + pw_w // 2, py_pill + ph // 2)))

                pill_text = f"✓ {correct_count}/{tot_st}" if tot_st > 0 else "0/0"
                pill_surf = pill_font.render(pill_text, True, (74, 222, 128))
                pw = pill_surf.get_width() + 16
                px_pill = px_w - pw - 8
                pygame.draw.rect(self.screen, (30, 41, 59), (px_pill, py_pill, pw, ph), border_radius=11)
                pygame.draw.rect(self.screen, (52, 211, 153), (px_pill, py_pill, pw, ph), 1, border_radius=11)
                self.screen.blit(pill_surf, pill_surf.get_rect(center=(px_pill + pw // 2, py_pill + ph // 2)))
            else:
                pill_text = f"{min(cleared_count, tot_st)}/{tot_st} Cleared" if tot_st > 0 else "0/0"
                pill_text_color = (74, 222, 128) if is_complete else (254, 240, 138)
                pill_surf = pill_font.render(pill_text, True, pill_text_color)
                pw = pill_surf.get_width() + 18
                px_pill = box_x + box_w - pw - 14
                pygame.draw.rect(self.screen, (30, 41, 59), (px_pill, py_pill, pw, ph), border_radius=11)
                pygame.draw.rect(self.screen, border_color, (px_pill, py_pill, pw, ph), 1, border_radius=11)
                self.screen.blit(pill_surf, pill_surf.get_rect(center=(px_pill + pw // 2, py_pill + ph // 2)))

            # Row 2: Dedicated Question / Stall Status Track Row (supports up to 15 stations cleanly)
            item_font = get_scaled_font(_hud_names, 11, bold=True, width=self.width, height=self.height)
            st_lbl = item_font.render("Stalls:", True, (203, 213, 225))
            self.screen.blit(st_lbl, (box_x + 16, box_y + 36))

            if tot_st > 0:
                p_font = get_scaled_font(_hud_names, 9, bold=True, width=self.width, height=self.height)
                pill_w = 23 if tot_st > 10 else 26
                pill_h = 20
                pill_gap = 4 if tot_st > 10 else 6
                start_x = box_x + 24 + st_lbl.get_width()

                for i in range(tot_st):
                    st_num = i + 1
                    is_ans = (st_num < self.quiz_station_index) or self.station_npc_info.get(st_num, {}).get("cleared", False) or (self.quiz_state >= 6)
                    is_1st = fac.get(st_num, True)
                    is_cur = (st_num == self.quiz_station_index and not is_ans and self.quiz_state < 6)

                    ix = start_x + i * (pill_w + pill_gap)
                    iy = box_y + 36
                    if ix + pill_w <= box_x + box_w - 14:
                        if is_ans:
                            if is_1st:
                                bg_c = (16, 185, 129)
                                brd_c = (52, 211, 153)
                                pygame.draw.rect(self.screen, bg_c, (ix, iy, pill_w, pill_h), border_radius=4)
                                pygame.draw.rect(self.screen, brd_c, (ix, iy, pill_w, pill_h), 1, border_radius=4)
                                # Embedded white checkmark
                                pygame.draw.line(self.screen, (255, 255, 255), (ix + 4, iy + 10), (ix + 9, iy + 15), 2)
                                pygame.draw.line(self.screen, (255, 255, 255), (ix + 9, iy + 15), (ix + 18, iy + 5), 2)
                            else:
                                bg_c = (220, 38, 38)
                                brd_c = (248, 113, 113)
                                pygame.draw.rect(self.screen, bg_c, (ix, iy, pill_w, pill_h), border_radius=4)
                                pygame.draw.rect(self.screen, brd_c, (ix, iy, pill_w, pill_h), 1, border_radius=4)
                                # Embedded white X
                                pygame.draw.line(self.screen, (255, 255, 255), (ix + 6, iy + 5), (ix + pill_w - 6, iy + pill_h - 5), 2)
                                pygame.draw.line(self.screen, (255, 255, 255), (ix + pill_w - 6, iy + 5), (ix + 6, iy + pill_h - 5), 2)
                        elif is_cur:
                            pygame.draw.rect(self.screen, (245, 158, 11), (ix, iy, pill_w, pill_h), border_radius=4)
                            pygame.draw.rect(self.screen, (253, 224, 71), (ix, iy, pill_w, pill_h), 1, border_radius=4)
                            cur_surf = p_font.render(str(st_num), True, (15, 23, 42))
                            self.screen.blit(cur_surf, cur_surf.get_rect(center=(ix + pill_w // 2, iy + pill_h // 2)))
                        else:
                            pygame.draw.rect(self.screen, (30, 41, 59), (ix, iy, pill_w, pill_h), border_radius=4)
                            pygame.draw.rect(self.screen, (71, 85, 105), (ix, iy, pill_w, pill_h), 1, border_radius=4)
                            num_surf = p_font.render(str(st_num), True, (148, 163, 184))
                            self.screen.blit(num_surf, num_surf.get_rect(center=(ix + pill_w // 2, iy + pill_h // 2)))
            else:
                none_surf = item_font.render("No stalls assigned (0 in Cloud)", True, (148, 163, 184))
                self.screen.blit(none_surf, (box_x + 95, box_y + 36))

            # Row 3: Actionable Mission / Portal Status line
            if self.quiz_state >= 6:
                if wrong_count > 0:
                    obj_line = f"Barangay Kalye Completed ({correct_count} Correct, {wrong_count} Wrong)! Step into portal!"
                else:
                    obj_line = "Barangay Kalye Completed! Step into the portal to proceed!"
                obj_col = (34, 197, 94)
            elif tot_st == 0:
                obj_line = "Cloud Questions: None Set — Visit Knight Guardian!"
                obj_col = (56, 189, 248)
            elif self.quiz_station_index <= tot_st:
                rem = max(0, tot_st - cleared_count)
                if wrong_count > 0:
                    obj_line = f"Mission: Reach Station {self.quiz_station_index} (?) | Progress: {correct_count}✓ {wrong_count}✗ | Portal: LOCKED ({rem} left)"
                elif self.map_name == "map5.txt":
                    obj_line = f"Mission: Reach Station {self.quiz_station_index} (?) | Bahay Kubo: {self.kubo_pieces_collected}/5 Pieces"
                else:
                    obj_line = f"Mission: Reach Station {self.quiz_station_index} (?) | Portal: LOCKED ({rem} left)"
                obj_col = (254, 240, 138)
            else:
                if wrong_count > 0:
                    obj_line = f"PORTAL TRIAL: Knight Guardian ({correct_count} Correct, {wrong_count} Wrong — Currency Trial to Exit!)"
                else:
                    obj_line = "PORTAL TRIAL: Knight Guardian (Match Banknotes & Coins to Unlock Portal!)"
                obj_col = (250, 204, 21)
            obj_font = fit_font("Comic Sans MS", obj_line, box_w - 32, 11, min_size=10, bold=True, width=self.width, height=self.height)
            obj_surf = obj_font.render(obj_line, True, obj_col)
            self.screen.blit(obj_surf, (box_x + 16, box_y + box_h - obj_surf.get_height() - int(10 * _qs)))

        # Draw Tactical Radar Mini-Map (Bottom Right)
        if hasattr(self, 'minimap') and not getattr(self, 'warp_out_active', False) and not (hasattr(self, 'victory_card') and self.victory_card.active):
            markers = []
            if hasattr(self, 'quiz_stations'):
                for num, pos in self.quiz_stations.items():
                    cleared = num < self.quiz_station_index or self.station_npc_info.get(num, {}).get("cleared", False) or getattr(self, 'quiz_state', 0) >= 6
                    status = "completed" if cleared else ("active" if num == self.quiz_station_index else "upcoming")
                    markers.append({
                        "x": pos[0] * TILE_SIZE + TILE_SIZE // 2,
                        "y": pos[1] * TILE_SIZE + TILE_SIZE // 2,
                        "type": "station",
                        "status": status,
                        "num": num,
                        "label": str(num),
                    })

            if getattr(self, 'npc_knight_found', False):
                markers.append({
                    "x": self.npc_knight_x + TILE_SIZE // 2,
                    "y": self.npc_knight_y + TILE_SIZE // 2,
                    "type": "npc",
                    "label": "!",
                })

            if hasattr(self, 'portals'):
                is_cleared = getattr(self, 'quiz_state', 0) >= 6
                for p in self.portals:
                    markers.append({
                        "x": p.get_center_x(),
                        "y": p.get_center_y(),
                        "type": "goal" if is_cleared else "portal",
                        "status": "completed" if is_cleared else "active",
                    })

            hold_pct = (time.time() - self.fist_start_time) / self.CLICK_HOLD_TIME if getattr(self, 'fist_start_time', 0) > 0 else 0.0
            self.minimap.draw(
                surface=self.screen,
                player_pos=(self.player_x + TILE_SIZE // 2, self.player_y + TILE_SIZE // 2),
                camera_pos=(self.camera_x, self.camera_y),
                zoom=ZOOM,
                markers=markers,
                cursor_pos=self.cursor_pos,
                hold_pct=hold_pct,
            )

        if self.show_info:
            npc_status = [self.station_npc_info.get(i, {}).get("name", f"Station {i}") for i in sorted(self.station_npc_info.keys())]

            npc_text = ", ".join(npc_status) if npc_status else "None"

            info_lines = [
                f"Map: {self.map_name}",
                f"Goal: Reach the {self.goal_portal_direction} portal -> Return to town",
                f"Position: ({self.player_x // TILE_SIZE}, {self.player_y // TILE_SIZE})",
                f"Portals: {len(self.portals)}",
                f"NPCs: {npc_text}",
                f"Hand: {'YES' if self.hand_detected else 'NO'}",
                f"Gesture: {self.current_gesture}",
                f"Pause: Top-Right / Hold Fist"
            ]

            y_offset = 10
            for line in info_lines:
                text = self.small_font.render(line, True, (255, 255, 255))
                text_bg = pygame.Surface((text.get_width() + 4, text.get_height() + 4))
                text_bg.set_alpha(180)
                text_bg.fill((0, 0, 0))
                self.screen.blit(text_bg, (8, y_offset - 2))
                self.screen.blit(text, (10, y_offset))
                y_offset += 18

    def complete_all_objectives_shortcut(self):
        """Cheat/Debug shortcut to complete stations, teleport to Knight Guardian, enable dialogue, and unlock portal."""
        print("[CHEAT] Quarter 2 Complete Objectives shortcut activated!")
        
        # Tier 2: If already talking to Knight Guardian or inside the Currency Matching Trial, solve the puzzle & unlock portal
        if getattr(self, 'guardian_knight_state', 0) in [2, 3, 4] or getattr(self, 'currency_puzzle_active', False):
            self.currency_puzzle_solved = True
            self.currency_puzzle_all_placed = True
            self.currency_puzzle_active = False
            self.dragged_currency_piece = None
            self.guardian_knight_state = 5  # Unlocked portal
            self.quiz_state = 6  # Ready for exit portal
            self.banner_text = "CURRENCY TRIAL COMPLETED!"
            self.banner_sub = "Entering Grand Fiesta Exit Portal..."
            self.banner_timer = 5.0
            if hasattr(self.main_menu, 'audio_manager') and self.main_menu.audio_manager:
                self.main_menu.audio_manager.play_sfx("portal_transition")
            self.warp_out_active = True
            self.warp_out_timer = self.warp_out_duration
        else:
            # Tier 1: Complete all active stalls, build Bahay Kubo, teleport player directly to Knight Guardian, and open dialog
            tot_st = getattr(self, 'active_station_count', len(getattr(self, 'quiz_questions', [])))
            self.quiz_station_index = tot_st + 1
            self.current_question_index = tot_st
            if hasattr(self, 'station_npc_info'):
                for s in self.station_npc_info.values():
                    s["answered"] = True
                    s["cleared"] = True
                    
            if self.map_name == "map5.txt":
                self.kubo_built = True
                self.kubo_pieces_collected = 5
                self.kubo_stage = 5
                self.kubo_placed_pieces = 5
                self.award_anim_active = False
                self.kubo_award_anim_active = False
                self.camera_pan_active = False
                
            self.currency_puzzle_solved = False
            self.currency_puzzle_active = False
            self.dragged_currency_piece = None
            self.player_block_timer = 0
            self.quiz_state = 0
            
            # Teleport player directly in front of the Knight Guardian
            if getattr(self, 'npc_knight_found', False):
                gx, gy = self.npc_knight_tile_x, self.npc_knight_tile_y
                candidates = [(gx - 1, gy), (gx + 1, gy), (gx, gy + 1), (gx, gy - 1), (gx - 2, gy), (gx + 2, gy)]
                placed = False
                for cx, cy in candidates:
                    if 0 <= cy < len(self.game_map) and 0 <= cx < len(self.game_map[cy]):
                        if self.game_map[cy][cx] in self.WALKABLE_TILES:
                            self.player_x = cx * TILE_SIZE
                            self.player_y = cy * TILE_SIZE
                            self.player_tile_x = cx
                            self.player_tile_y = cy
                            placed = True
                            break
                if not placed:
                    self.player_x = self.npc_knight_x
                    self.player_y = self.npc_knight_y
                    self.player_tile_x = self.npc_knight_tile_x
                    self.player_tile_y = self.npc_knight_tile_y

                if self.player_x < self.npc_knight_x:
                    self.player_dir = "right"
                    self.npc_knight_dir = "left"
                elif self.player_x > self.npc_knight_x:
                    self.player_dir = "left"
                    self.npc_knight_dir = "right"
                elif self.player_y < self.npc_knight_y:
                    self.player_dir = "down"
                    self.npc_knight_dir = "up"
                else:
                    self.player_dir = "up"
                    self.npc_knight_dir = "down"

                # Snap camera immediately
                self.camera_x = self.player_x - (self.width / (2 * ZOOM)) + TILE_SIZE / 2
                self.camera_y = self.player_y - (self.height / (2 * ZOOM)) + TILE_SIZE / 2
                if hasattr(self, 'lol_camera'):
                    self.lol_camera.camera_x = self.camera_x
                    self.lol_camera.camera_y = self.camera_y

            # Immediately open the Knight Guardian Dialogue & Trial Prompt modal
            self.guardian_knight_state = 2
            box_w, box_h = 660, 320
            box_x = (self.width - box_w) // 2
            box_y = (self.height - box_h) // 2
            self.currency_trial_start_btn_rect = pygame.Rect(box_x + (box_w - 240) // 2, box_y + 245, 240, 44)
            
            self.banner_text = "ALL 5 BARRIO STALLS CLEARED!"
            self.banner_sub = "Knight Guardian Trial Ready! Press Space or Click to begin!"
            self.banner_timer = 5.0
            if hasattr(self.main_menu, 'audio_manager') and self.main_menu.audio_manager:
                self.main_menu.audio_manager.play_sfx("success")
            
        if hasattr(self, 'instruction_modal'):
            self.instruction_modal.hide()
        if hasattr(self, 'greeting_dialog'):
            self.greeting_dialog.hide()
        if hasattr(self, 'mentor_dialog'):
            self.mentor_dialog.hide()

    # ============================================================
    # HANDLE EVENT
    def handle_event(self, event):
        self.sync_ui_state()

        if hasattr(self, 'victory_card') and self.victory_card.active:
            if self.victory_card.handle_event(event):
                return "blocked"
            if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                res = self.victory_card.handle_click(event.pos)
                if res:
                    return "blocked"

        # LoL camera ONLY enabled in State.Exploration
        if self.state_machine.allows_camera_pan():
            self.lol_camera.handle_event(event)

        # In-game pause menu (universal across all states)
        if self.pause_menu.handle_event(event):
            return "blocked"

        if self.pause_menu.is_paused:
            if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                self.cursor_pos = event.pos
                self.pause_menu.handle_click(event.pos)
                return "blocked"
            elif event.type == pygame.MOUSEMOTION:
                self.cursor_pos = event.pos
                return "blocked"
            return "blocked"

        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            if self.pause_menu.pause_btn_rect.collidepoint(event.pos):
                self.cursor_pos = event.pos
                self.pause_menu.toggle_pause()
                return "blocked"

        if getattr(self, 'instruction_modal', None) and self.instruction_modal.is_visible:
            if event.type == pygame.MOUSEMOTION and (not getattr(self, 'hand_detected', False) or getattr(self, 'current_gesture', 'NO HAND') in ['NO HAND', 'NO HAND (GRACE)']):
                self.cursor_pos = event.pos
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                self.cursor_pos = event.pos
            if self.instruction_modal.handle_event(event):
                self.sync_ui_state()
                return "blocked"
        if self.state_machine.is_cognitive_puzzle() or getattr(self, 'currency_puzzle_active', False):
            if event.type == pygame.KEYDOWN:
                if event.key == pygame.K_r:
                    self.reset_currency_matching_puzzle()
                    return "handled"
                elif event.key == pygame.K_ESCAPE:
                    self.currency_puzzle_active = False
                    if self.state_machine.is_cognitive_puzzle():
                        self.state_machine.pop()
                    return "handled"
                elif event.key in [pygame.K_SPACE, pygame.K_RETURN]:
                    if getattr(self, 'currency_puzzle_all_placed', False):
                        self.currency_puzzle_active = False
                        self.currency_puzzle_solved = True
                        if self.state_machine.is_cognitive_puzzle():
                            self.state_machine.pop()
                        self.guardian_knight_state = 4
                        self.quiz_state = 5
                        self.banner_text = "CURRENCY TRIAL COMPLETED!"
                        self.banner_sub = "Speak with the Knight Guardian to unlock the portal!"
                        self.banner_timer = 4.0
                        return "handled"
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                self.cursor_pos = event.pos
                self.trigger_click(event.pos)
                return "handled"
            elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
                self.release_dragged_currency_piece()
                return "handled"
            elif event.type == pygame.MOUSEMOTION:
                if not getattr(self, 'hand_detected', False) or getattr(self, 'current_gesture', 'NO HAND') in ['NO HAND', 'NO HAND (GRACE)']:
                    self.cursor_pos = event.pos
                if getattr(self, 'dragged_currency_piece', None):
                    self.dragged_currency_piece["x"] = event.pos[0] - self.currency_drag_offset_x
                    self.dragged_currency_piece["y"] = event.pos[1] - self.currency_drag_offset_y
                return "handled"
            return "blocked"

        if event.type == pygame.KEYDOWN:
            combined_mod = pygame.key.get_mods() if hasattr(pygame.key, 'get_mods') else 0
            ctrl_pressed = bool(combined_mod & pygame.KMOD_CTRL)
            shift_pressed = bool(combined_mod & pygame.KMOD_SHIFT)

            pressed_keys = pygame.key.get_pressed() if hasattr(pygame.key, 'get_pressed') else None
            if pressed_keys is not None:
                if pressed_keys[pygame.K_LCTRL] or pressed_keys[pygame.K_RCTRL]:
                    ctrl_pressed = True
                if pressed_keys[pygame.K_LSHIFT] or pressed_keys[pygame.K_RSHIFT]:
                    shift_pressed = True

            is_complete_shortcut = (
                event.key in [pygame.K_F7, pygame.K_F10]
                or ((ctrl_pressed or shift_pressed) and event.key in [pygame.K_c, pygame.K_o])
                or event.key in [pygame.K_c, pygame.K_o]
            )
            if is_complete_shortcut:
                self.complete_all_objectives_shortcut()
                return "shortcut_complete"

            if event.key in [pygame.K_SPACE, pygame.K_RETURN, pygame.K_e]:
                if getattr(self, 'instruction_modal', None) and self.instruction_modal.is_visible:
                    self.instruction_modal.hide()
                    self.sync_ui_state()
                    return "handled"
                elif getattr(self, 'greeting_dialog', None) and self.greeting_dialog.is_visible:
                    self.greeting_dialog.hide()
                    self.quiz_state = 1
                    self.selected_choice_index = -1
                    self.eliminated_choices.clear()
                    self.station_attempts[self.quiz_station_index] = 0
                    self.wrong_feedback_msg = ""
                    self.current_question_index = self.quiz_station_index - 1
                    self.sync_ui_state()
                    if getattr(self, 'coin_clink', None):
                        self.coin_clink.play()
                    return "handled"
                elif getattr(self, 'guardian_knight_state', 0) == 2:
                    self.guardian_knight_state = 3
                    self.init_currency_matching_puzzle()
                    self.currency_puzzle_active = True
                    self.state_machine.push(State.CognitivePuzzle, {"puzzle": "currency"})
                    if getattr(self, 'coin_clink', None):
                        self.coin_clink.play()
                    return "handled"
                elif getattr(self, 'guardian_knight_state', 0) == 1 and getattr(self, 'npc_knight_found', False):
                    kx = self.npc_knight_tile_x * TILE_SIZE + TILE_SIZE // 2
                    ky = self.npc_knight_tile_y * TILE_SIZE + TILE_SIZE // 2
                    player_center_x = self.player_x + TILE_SIZE // 2
                    player_center_y = self.player_y + TILE_SIZE // 2
                    if math.hypot(player_center_x - kx, player_center_y - ky) < TILE_SIZE * 3.5:
                        self.guardian_knight_state = 2
                        box_w, box_h = 660, 320
                        box_x = (self.width - box_w) // 2
                        box_y = (self.height - box_h) // 2
                        self.currency_trial_start_btn_rect = pygame.Rect(box_x + (box_w - 240) // 2, box_y + 245, 240, 44)
                        if getattr(self, 'coin_clink', None):
                            self.coin_clink.play()
                        return "handled"
                elif getattr(self, 'currency_puzzle_active', False) and getattr(self, 'currency_puzzle_all_placed', False):
                    self.currency_puzzle_active = False
                    self.currency_puzzle_solved = True
                    self.guardian_knight_state = 4
                    self.quiz_state = 5
                    self.banner_text = "CURRENCY TRIAL COMPLETED!"
                    self.banner_sub = "Speak with the Knight Guardian to unlock the portal!"
                    self.banner_timer = 4.0
                    return "handled"
                elif self.quiz_state in [2, 3, 4, 5]:
                    # Allow keyboard space/return to smoothly advance dialogs
                    if self.quiz_state == 2:
                        self.quiz_state = 1
                        save_student_progress(self.main_menu)
                    elif self.quiz_state in [3, 4]:
                        tot_st = getattr(self, 'active_station_count', len(self.quiz_questions))
                        current_st = self.quiz_station_index
                        if hasattr(self, 'station_npc_info') and current_st in self.station_npc_info:
                            self.station_npc_info[current_st]["cleared"] = True
                            self.station_npc_info[current_st]["answered"] = True
                        if self.map_name == "map5.txt" and tot_st > 0:
                            target_kubo = max(1, min(5, int(round(current_st * 5.0 / float(tot_st)))))
                            self.kubo_pieces_collected = target_kubo
                            self.trigger_kubo_pan_sequence(target_kubo)

                        unanswered = [
                            sid for sid in range(1, tot_st + 1)
                            if not self.station_npc_info.get(sid, {}).get("cleared", False)
                        ]
                        if unanswered:
                            self.quiz_station_index = unanswered[0]
                            self.current_question_index = self.quiz_station_index - 1
                            self.quiz_state = 0
                        else:
                            self.quiz_station_index = tot_st + 1
                            self.current_question_index = tot_st
                            self.quiz_state = 0
                            self.guardian_knight_state = 1
                            self.banner_text = f"ALL {tot_st} BARRIO STALL(S) CLEARED!"
                            self.banner_sub = "Find the Knight Guardian at the portal to take the Currency Matching Trial!"
                            self.banner_timer = 5.0
                        self.eliminated_choices.clear()
                        self.wrong_feedback_msg = ""
                        self.speed_boost_timer = 3.0
                        self.station_attempts[current_st] = 0
                        save_student_progress(self.main_menu)
                    elif self.quiz_state == 5:
                        self.quiz_state = 6
                        self.guardian_knight_state = 5
                        self.save_results_to_database()
                        save_student_progress(self.main_menu)
                        self.banner_text = "GRAND FIESTA PORTAL UNLOCKED! Entering portal..."
                        self.banner_sub = "Quest completed! Returning through portal..."
                        self.banner_timer = 5.0
                        if self.success_sound:
                            self.success_sound.play()
                        if hasattr(self.main_menu, 'audio_manager'):
                            self.main_menu.audio_manager.play_sfx("portal_transition")
                        self.warp_out_active = True
                        self.warp_out_timer = self.warp_out_duration
                    return "handled"
                if self.quiz_state == 0:
                    self.lol_camera.recenter()
            elif event.key == pygame.K_r:
                if getattr(self, 'currency_puzzle_active', False):
                    self.reset_currency_matching_puzzle()
                    return "handled"
            elif event.key == pygame.K_ESCAPE:
                if self.quiz_state in [1, 2]:
                    self.quiz_state = 0
                    self.eliminated_choices.clear()
                    self.station_attempts[self.quiz_station_index] = 0
                    return "handled"
                elif self.quiz_state == 4:
                    click_pos = self.out_of_tries_btn_rect.center if hasattr(self, 'out_of_tries_btn_rect') and self.out_of_tries_btn_rect else (self.width // 2, self.height // 2)
                    self.trigger_click(click_pos)
                    return "handled"
                if self.main_menu:
                    from db.save_system import show_saving_and_exit
                    show_saving_and_exit(self.main_menu)
                return "back"
            elif event.key == pygame.K_i:
                self.show_info = not self.show_info
            elif event.key == pygame.K_m:
                if hasattr(self, 'minimap'):
                    self.minimap.toggle()
                    if hasattr(self.main_menu, 'audio_manager') and self.main_menu.audio_manager:
                        self.main_menu.audio_manager.play_sfx("click")
                    return "minimap_toggle"
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            self.cursor_pos = event.pos
            self.trigger_click(event.pos)
        elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
            if getattr(self, 'currency_puzzle_active', False):
                self.release_dragged_currency_piece()
        elif event.type == pygame.MOUSEMOTION:
            if not getattr(self, 'hand_detected', False) or getattr(self, 'current_gesture', 'NO HAND') in ['NO HAND', 'NO HAND (GRACE)']:
                self.cursor_pos = event.pos
            if getattr(self, 'currency_puzzle_active', False) and getattr(self, 'dragged_currency_piece', None):
                self.dragged_currency_piece["x"] = event.pos[0] - self.currency_drag_offset_x
                self.dragged_currency_piece["y"] = event.pos[1] - self.currency_drag_offset_y
        return None

    def draw_stage_timer_hud(self):
        """Draws the sleek 10-minute digital stopwatch timer HUD at top center"""
        now = pygame.time.get_ticks()
        mins = int(self.stage_time_remaining // 60)
        secs = int(self.stage_time_remaining % 60)

        hud_w, hud_h = 160, 38
        hud_x = (self.width - hud_w) // 2
        hud_y = 16

        # Color based on remaining time
        if self.stage_time_remaining > 120:
            border_col = (245, 158, 11)
            txt_col = (255, 255, 255)
            border_w = 2
        elif self.stage_time_remaining > 60:
            border_col = (251, 191, 36)
            txt_col = (253, 230, 138)
            border_w = 2
        else:
            pulse = (math.sin(now * 0.008) + 1) / 2
            border_col = (239, 68, 68) if pulse > 0.3 else (255, 255, 255)
            txt_col = (254, 202, 202)
            border_w = 3

        # Translucent Background (cached)
        if not hasattr(self, '_hud_timer_surf'):
            self._hud_timer_surf = pygame.Surface((hud_w, hud_h), pygame.SRCALPHA)
            self._hud_timer_surf.fill((15, 23, 42, 220))
        self.screen.blit(self._hud_timer_surf, (hud_x, hud_y))
        pygame.draw.rect(self.screen, border_col, (hud_x, hud_y, hud_w, hud_h), border_w, border_radius=10)

        # Draw mini analog clock icon
        clock_cx = hud_x + 22
        clock_cy = hud_y + hud_h // 2
        pygame.draw.circle(self.screen, border_col, (clock_cx, clock_cy), 9, 2)
        pygame.draw.line(self.screen, border_col, (clock_cx, clock_cy), (clock_cx, clock_cy - 5), 2)
        pygame.draw.line(self.screen, border_col, (clock_cx, clock_cy), (clock_cx + 4, clock_cy), 2)

        t_font = self.get_ui_font(16, bold=True)
        t_surf = t_font.render(f"{mins:02d}:{secs:02d}", True, txt_col)
        self.screen.blit(t_surf, t_surf.get_rect(center=(hud_x + 95, hud_y + hud_h // 2)))

    def draw_time_up_dialog(self):
        """Draws a modal dialog when the 10-minute timer runs out"""
        if self._dim_overlay is None or self._dim_overlay.get_size() != (self.width, self.height):
            self._dim_overlay = pygame.Surface((self.width, self.height), pygame.SRCALPHA)
            self._dim_overlay.fill((0, 0, 0, 180))
        self.screen.blit(self._dim_overlay, (0, 0))

        box_w, box_h = 700, 320
        box_x = (self.width - box_w) // 2
        box_y = (self.height - box_h) // 2

        pygame.draw.rect(self.screen, (15, 23, 42), (box_x, box_y, box_w, box_h), border_radius=16)
        pygame.draw.rect(self.screen, (239, 68, 68), (box_x, box_y, box_w, box_h), 3, border_radius=16)

        t_font = self.get_ui_font(28, bold=True)
        msg_font = self.get_ui_font(20, bold=True)
        btn_font = self.get_ui_font(19, bold=True)

        title = t_font.render("TIME'S UP!", True, (239, 68, 68))
        self.screen.blit(title, title.get_rect(center=(box_x + box_w // 2, box_y + 45)))

        m1 = msg_font.render("Your 10-minute stage time limit has expired.", True, (255, 255, 255))
        m2 = msg_font.render("Would you like to try again or return to Stage Select?", True, (203, 213, 225))
        self.screen.blit(m1, m1.get_rect(center=(box_x + box_w // 2, box_y + 105)))
        self.screen.blit(m2, m2.get_rect(center=(box_x + box_w // 2, box_y + 145)))

        # Button 1: Retry Quarter
        retry_rect = pygame.Rect(box_x + 50, box_y + 225, 270, 52)
        r_hov = retry_rect.collidepoint(self.cursor_pos)
        pygame.draw.rect(self.screen, (245, 158, 11) if r_hov else (30, 41, 59), retry_rect, border_radius=12)
        pygame.draw.rect(self.screen, (255, 255, 255), retry_rect, 2, border_radius=12)
        r_txt = btn_font.render("Retry Quarter", True, (15, 23, 42) if r_hov else (255, 255, 255))
        self.screen.blit(r_txt, r_txt.get_rect(center=retry_rect.center))

        # Button 2: Return to Stage Select
        exit_rect = pygame.Rect(box_x + box_w - 320, box_y + 225, 270, 52)
        e_hov = exit_rect.collidepoint(self.cursor_pos)
        pygame.draw.rect(self.screen, (220, 38, 38) if e_hov else (30, 41, 59), exit_rect, border_radius=12)
        pygame.draw.rect(self.screen, (255, 255, 255), exit_rect, 2, border_radius=12)
        e_txt = btn_font.render("Stage Select", True, (255, 255, 255))
        self.screen.blit(e_txt, e_txt.get_rect(center=exit_rect.center))

    # ============================================================
    # CLEANUP
    # ============================================================
    def cleanup(self):
        self._bg_map_surface = None
        self._fg_walls_surface = None
        self._puzzle_backdrop_surf = None
        self._currency_panel_surf = None
        if hasattr(self, '_currency_btn_cache'):
            self._currency_btn_cache.clear()
        if hasattr(self, '_currency_shadow_cache'):
            self._currency_shadow_cache.clear()
        if hasattr(self, '_scaled_tile_cache'):
            self._scaled_tile_cache.clear()
        if hasattr(self, '_scaled_sprite_cache'):
            self._scaled_sprite_cache.clear()
        from core.font_manager import trim_transient_font_caches
        trim_transient_font_caches()
        cv2.destroyAllWindows()