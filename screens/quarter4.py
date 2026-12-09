# screens/quarter4.py - Quarter 4 Map Handler (map11.txt)

import pygame
import os
import sys
import cv2
import numpy as np
import time
import random
import math
from .map_loader import MapLoader
from core.paths import get_base_dir
from core.camera_system import LoLCamera
from core.font_manager import get_font
from core.visual_effects import (
    DustParticleSystem,
    draw_beacon_marker,
    draw_aura_glow,
    draw_npc_ground_pedestal,
    draw_npc_overhead_badge,
    build_composite_title_letters,
    draw_composite_title_wave,
)
from core.npc_scripts import get_map_instructions, get_station_script, get_mentor_script
from core.npc_dialog_system import InstructionModal, NPCGreetingDialog
from core.state_machine import State, UIStateMachine

try:
    from db import db
except ImportError:
    try:
        from db.connect_db import db
    except ImportError:
        db = None

from db.save_system import save_student_progress

# ============================================================
# SETTINGS
# ============================================================
TILE_SIZE = 32
FPS = 60
SPEED = 2.5

# Camera zoom settings - PERMANENT ZOOM
ZOOM = 1.50  # Fixed zoom level

# Portal settings - Matching standard corridor portals (e.g. stageselect.py)
PORTAL_SIZES = {
    'right': (2, 3),  # 2 tiles wide, 3 tiles tall (vertical strip matching east corridor)
    'left': (2, 3),   # 2 tiles wide, 3 tiles tall (vertical strip matching west corridor)
    'up': (3, 2),     # 3 tiles wide, 2 tiles tall (horizontal strip matching north corridor)
    'down': (3, 2)    # 3 tiles wide, 2 tiles tall (horizontal strip matching south corridor)
}


class Quarter4:
    def __init__(self, screen, main_menu, map_name=None, summative_num="remedial"):
        self.screen = screen
        self.main_menu = main_menu
        self.width, self.height = screen.get_size()
        self.map_name = map_name if map_name else "map10.txt"
        self.summative_num = summative_num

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

        # Strict UI State Machine & Pushdown Automata
        from core.state_machine import State, UIStateMachine
        self.state_machine = UIStateMachine(initial_state=State.Exploration, host=self)

        # Universal In-Stage Pause Menu
        from core.pause_menu import InGamePauseMenu
        self.pause_menu = InGamePauseMenu(self.screen, self.width, self.height, self.main_menu, self.return_to_stage_select, restart_callback=self.restart_level, state_machine=self.state_machine)

        # Cognitive Lockbox Puzzle Subsystem (Normal In-Engine Puzzle)
        self.lockbox_puzzle = None

        # 3-Star Victory Report Card & Celebration Particles
        from core.report_card import VictoryReportCard, CelebrationParticleSystem
        self.celebration_particles = CelebrationParticleSystem()
        self.victory_card = VictoryReportCard(self.screen, self.width, self.height, self.main_menu,
                                              quarter_id="quarter4",
                                              replay_callback=self.restart_level,
                                              continue_callback=self.finish_and_return_to_hub)

        # Universal RPG Quest Question Dialog
        from core.quiz_dialog import RPGQuizDialog
        self.quiz_dialog = RPGQuizDialog(self.screen, self.width, self.height, getattr(self.main_menu, 'audio_manager', None))
        self.eliminated_choices = set()
        self.wrong_feedback_msg = ""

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

        # Dynamic Hierarchy Pathfinder & Starlight Visual Trail Guide
        from core.pathfinder_guide import QuestPathfinderGuide
        self.path_guide = QuestPathfinderGuide(self, quarter_id="quarter4", theme="water")

        # Show Initial Map Instructions Popup
        map_instr = get_map_instructions(self.map_name, self.player_name)
        self.instruction_modal.show(map_instr)

        # Performance Caches
        self._scaled_tile_cache = {}
        self._scaled_sprite_cache = {}
        self._dim_overlay = None

        # Visual Effects & Dust Footsteps
        self.dust_particles = DustParticleSystem(max_particles=30)

        # Key / Emblem Puzzle State Defaults
        self.key_puzzle_active = False
        self.emblem_puzzle_active = False
        self.key_puzzle_solved = False
        self.emblem_puzzle_solved = False
        self.dragged_key = None
        self.drag_offset_x = 0
        self.drag_offset_y = 0
        self.key_puzzle_pieces = []
        self.key_puzzle_slots = []
        self.dragged_addition_piece = None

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

        self.NPC_PATH_BROMEN = os.path.join(
            self.BASE_DIR,
            "assets",
            "images",
            "sprites",
            "objects",
            "NPC",
            "bromen"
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

        self.NPC_PATH_AQUA_SPRITE = os.path.join(
            self.BASE_DIR, "assets", "images", "sprites", "objects", "NPC", "quarter4", "aqua_sprite"
        )
        self.NPC_PATH_CORAL_SAGE = os.path.join(
            self.BASE_DIR, "assets", "images", "sprites", "objects", "NPC", "quarter4", "coral_sage"
        )
        self.NPC_PATH_TIDE_KNIGHT = os.path.join(
            self.BASE_DIR, "assets", "images", "sprites", "objects", "NPC", "quarter4", "tide_knight"
        )
        self.NPC_PATH_AXOLOTL = os.path.join(
            self.BASE_DIR, "assets", "images", "sprites", "objects", "NPC", "quarter4", "axolotl"
        )
        self.NPC_PATH_SEA_DRAKE = os.path.join(
            self.BASE_DIR, "assets", "images", "sprites", "objects", "NPC", "quarter4", "sea_drake"
        )
        self.NPC_PATH_WATER_ELDER = os.path.join(
            self.BASE_DIR, "assets", "images", "sprites", "objects", "NPC", "quarter4", "water_elder"
        )

        # ============================================================
        # MAP LOADER
        # ============================================================
        self.map_loader = MapLoader(self.BASE_DIR)
        self.current_map_name = self.map_name

        # Load the specified map
        if not self.map_loader.load_map(self.map_name):
            print(f"[FAIL] Failed to load {self.map_name}")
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
        self.fallback_tile = self.tile_images.get('G')
        if not self.fallback_tile:
            self.fallback_tile = pygame.Surface((TILE_SIZE, TILE_SIZE))
            self.fallback_tile.fill((34, 197, 94))

        # ============================================================
        # WALKABLE TILES
        # ============================================================
        self.WALKABLE_TILES = {"G", "#", "1", "2", "3", "4", "5", "6", "7", "8", "P", "r", "l", "u", "d"}

        # ============================================================
        # LOAD PLAYER SPRITES
        # ============================================================
        self.player_sprites = self.load_player_sprites()
        self.anim_frame = 0
        self.anim_timer = 0

        # ============================================================
        # LOAD NPC SPRITES
        # ============================================================
        # Bromen NPC (animated)
        self.station_npcs = {}
        self.load_station_npcs()
        self.npc_bromen_sprites = self.load_npc_sprites_animated(self.NPC_PATH_BROMEN, "bromen")
        self.npc_bromen_anim_frame = 0
        self.npc_bromen_anim_timer = 0
        self.npc_bromen_x = 0
        self.npc_bromen_y = 0
        self.npc_bromen_tile_x = 0
        self.npc_bromen_tile_y = 0
        self.npc_bromen_found = False
        self.bromen_dialogue_state = 0  # 0: idle, 1: not enough, 2: ready, 3: completed
        self.bromen_proximity_cooldown_end = 0  # Cooldown timestamp for proximity check
        self.key_puzzle_active = False
        self.key_puzzle_solved = False
        self.emblem_puzzle_active = False
        self.emblem_puzzle_solved = False
        # Map 12 Addition Equation Puzzle State
        self.addition_slots = []
        self.addition_pieces = []
        self.dragged_addition_piece = None
        self.addition_puzzle_solved = False
        self.addition_is_correct = False
        self.addition_continue_btn_rect = None
        self.addition_reset_btn_rect = None
        self.addition_equation_target = (7, 5, 12)
        self.award_anim_active = False
        self.award_anim_start_time = 0
        self.award_key_index = 1
        self.award_key_sprite = None
        self.load_key_puzzle_assets()
        self.load_puzzle_sounds()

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

        # Snap camera immediately to player on load
        self.lol_camera.snap_to(self.player_x, self.player_y, TILE_SIZE, self.MAP_WIDTH, self.MAP_HEIGHT)
        self.camera_x = self.lol_camera.camera_x
        self.camera_y = self.lol_camera.camera_y

        for y, row in enumerate(self.render_map):
            if "P" in row:
                self.render_map[y] = row.replace("P", "G")

        # Initialize NPC positions from map data
        self._init_npc_positions()

        # ============================================================
        # LOAD PORTALS
        # ============================================================
        self.portals = []
        self.portal_frames_cache = self.load_portal_frames()
        self.load_static_portals()

        # Teleport cooldown
        self.teleport_cooldown = 0
        self.TELEPORT_COOLDOWN_TIME = 1.0

        # Goal portal tracking
        self.goal_portal_direction = self.portals[0].direction if self.portals else 'right'

        # Seamless portal warp transition variables
        self.warp_out_active = False
        self.warp_out_timer = 0.0
        self.warp_out_duration = 0.65

        # ============================================================
        # UI & QUIZ STATE SYSTEM
        # ============================================================
        self.show_info = False
        self.font = get_font("Comic Sans MS", 16)
        self.small_font = get_font("Comic Sans MS", 12)
        self.dialog_header_font = self.get_ui_font(16, bold=True)
        self.dialog_q_font = self.get_ui_font(14)
        self.dialog_hint_font = self.get_ui_font(13, bold=True)

        # Clock for delta time
        self.clock = pygame.time.Clock()
        self.frame_counter = 0

        # Completion flag
        self.completed = False
        self.is_quiz_map = True
        self.answered_stations = set()

        self.quiz_state = 0  # 0: waiting proximity, 1: dialog Q, 2: wrong try again, 3: correct phrase transition, 4: out of tries reveal, 5: final speech, 6: quiz complete
        self.quiz_station_index = 1  # current active station (1-6)
        self.current_question_index = 0
        self.first_attempt_correct = {1: True, 2: True, 3: True, 4: True, 5: True, 6: True}
        self.station_attempts = {1: 0, 2: 0, 3: 0, 4: 0, 5: 0, 6: 0}
        self.selected_choice_index = -1  # choice highlighted
        self.eliminated_choices = set()
        self.wrong_feedback_msg = ""

        # Map 12 Unique Mechanic: The Lotus Raft & Canal Rapids Cruise
        self.is_map12 = "map12" in str(self.map_name).lower()
        self.raft_x = 30.0 * TILE_SIZE
        self.raft_y = 9.0 * TILE_SIZE
        self.raft_target_x = 36.0 * TILE_SIZE
        self.raft_speed = 75.0  # pixels/second
        self.raft_state = "docked_west"  # 'docked_west', 'ready_to_sail', 'sailing', 'docked_east'
        self.raft_passenger = False
        self.raft_wake_particles = []
        self.water_particles = []
        self.valve_names = [
            "Circle Sluice (Top-Left)",
            "Star Sluice (Bottom-Left)",
            "Knight Sluice (Top-Right)",
            "Sage Sluice (Bottom-Right)",
            "North Aqueduct Sluice",
            "South Aqueduct Sluice"
        ]
        self.valve_colors = [
            (56, 189, 248),   # Cyan
            (250, 204, 21),   # Gold
            (99, 102, 241),   # Royal Cobalt
            (168, 85, 247),   # Amethyst Purple
            (34, 197, 94),    # Emerald Green
            (244, 63, 94)     # Coral Rose
        ]

        # Station Standby Directions based on Map Name and User Requests
        self.station_directions = {
            1: "left",
            2: "left",
            3: "left",
            4: "right",
            5: "right",
            6: "right"
        }

        # Scan map for quiz stations 1, 2, 3, 4, 5, 6
        self.quiz_stations = {}
        for y, row in enumerate(self.game_map):
            for x, c in enumerate(row):
                if c in ['1', '2', '3', '4', '5', '6']:
                    num = int(c)
                    self.quiz_stations[num] = (x, y)
                    print(f"[LOC] Quiz Station {num} found at: ({x}, {y})")

        # Correct answer random responses
        self.current_correct_phrase = ""
        self.correct_phrases = [
            "Splendid! Your mathematical intellect is top-tier!",
            "Excellent! That's correct, onto the next challenge!",
            "Superb! Your logic is unbreakable, adventurer!"
        ]

        self.player_block_timer = 0.0
        self.speed_boost_timer = 0.0
        self.speed_sparkles = []

        # Cloud-authoritative Questions List (0..N active cloud questions)
        self.quiz_questions = []
        self.active_station_count = 0

        # Sync questions strictly from the cloud / cloud cache
        self.load_database_questions()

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

        self.title_text = "Underwater Dungeon"
        self.title_spacing = 12

        self.title_text_color = (255, 255, 255) # White
        self.title_outline_color = (0, 0, 0) # Black outline
        self.title_glow_color = (180, 180, 180) # Grey glow

        # Pre-render composite letters (single blit per glyph during wave animation)
        self.title_letters = build_composite_title_letters(
            self.title_text,
            self.title_font,
            self.title_text_color,
            self.title_outline_color,
            self.title_glow_color,
        )
        self.title_total_width = sum(l["width"] for l in self.title_letters) + self.title_spacing * (len(self.title_text) - 1)

        # Pre-allocate reusable HUD/dialog caches & pre-render map layers for 60 FPS on target hardware
        has_disp = pygame.display.get_surface() is not None
        self._ring_surf_cache = {}
        self._station_aura_cache = {}
        self._canal_streak_cache = {}
        self._raft_banner_cache = {}
        self._raft_glow_surf = None
        self._key_rot_cache = {}
        self._npc_tag_bg_cache = {}
        self._warn_bg_cache = {}

        dim_150 = pygame.Surface((self.width, self.height))
        dim_150.fill((0, 0, 0))
        if has_disp:
            dim_150 = dim_150.convert()
        dim_150.set_alpha(150)
        self._dialog_dim_150 = dim_150

        self._hud_obj_bg = pygame.Surface((480, 85), pygame.SRCALPHA)
        self._hud_obj_bg.fill((16, 32, 44, 225))
        self._hud_timer_surf = pygame.Surface((160, 38), pygame.SRCALPHA)
        self._hud_timer_surf.fill((15, 23, 42, 220))
        if has_disp:
            self._hud_obj_bg = self._hud_obj_bg.convert_alpha()
            self._hud_timer_surf = self._hud_timer_surf.convert_alpha()

        scaled_sz = int(TILE_SIZE * ZOOM)
        self._brazier_glow_frames = []
        for step in range(8):
            pulse = 0.5 + 0.5 * math.sin(step * (math.pi / 4.0))
            glow_alpha = int(25 + 15 * pulse)
            gs = pygame.Surface((scaled_sz * 2, scaled_sz * 2), pygame.SRCALPHA)
            pygame.draw.circle(gs, (0, 230, 255, glow_alpha), (scaled_sz, scaled_sz), int(scaled_sz * 0.85))
            pygame.draw.circle(gs, (200, 255, 255, int(glow_alpha * 0.6)), (scaled_sz, scaled_sz), int(scaled_sz * 0.45))
            if has_disp:
                gs = gs.convert_alpha()
            self._brazier_glow_frames.append(gs)

        self.build_prerendered_map()

        print(f"[OK] Quarter4 initialized with map: {self.map_name}")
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
            theme="water",
            position="bottom_right",
            margin_y=18,
        )

    def build_prerendered_map(self):
        """Pre-bakes static dungeon floor, doors, and foreground tree layers into C-blittable surfaces."""
        scaled_size = int(TILE_SIZE * ZOOM)
        map_w = max(1, self.COLS * scaled_size)
        map_h = max(1, self.ROWS * scaled_size)
        bg_surf = pygame.Surface((map_w, map_h), pygame.SRCALPHA)
        fg_surf = pygame.Surface((map_w, map_h), pygame.SRCALPHA)
        has_disp = pygame.display.get_surface() is not None

        def _get_scaled(img, w, h):
            k = (img, w, h)
            s = self._scaled_tile_cache.get(k)
            if s is None:
                s = pygame.transform.scale(img, (w, h))
                if has_disp:
                    s = s.convert_alpha()
                self._scaled_tile_cache[k] = s
            return s

        floor_img = _get_scaled(self.tile_images.get("G", self.fallback_tile), scaled_size, scaled_size)
        water_img = _get_scaled(self.tile_images.get("W", self.fallback_tile), scaled_size, scaled_size)
        shimmer = pygame.Surface((scaled_size, scaled_size), pygame.SRCALPHA)
        shimmer.fill((180, 230, 255, 16))
        floor_props = {"F", "*", "S", "C", "|", "R", "$", "H", "[", "]", "{", "}"}
        door_chars = {"[", "]", "{", "}"}

        self._brazier_positions = []
        door_draws = []

        for row in range(min(self.ROWS, len(self.render_map))):
            row_str = self.render_map[row]
            dy = row * scaled_size
            for col in range(min(self.COLS, len(row_str))):
                c = row_str[col]
                dx = col * scaled_size
                if c == "T":
                    t_img = _get_scaled(self.tile_images.get("T", self.fallback_tile), scaled_size, scaled_size)
                    fg_surf.blit(t_img, (dx, dy))
                    continue
                if c in door_chars:
                    door_draws.append((c, dx, dy))
                    continue
                if c in floor_props:
                    bg_surf.blit(floor_img, (dx, dy))
                elif c == "L":
                    bg_surf.blit(water_img, (dx, dy))

                img = _get_scaled(self.tile_images.get(c, self.fallback_tile), scaled_size, scaled_size)
                bg_surf.blit(img, (dx, dy))
                if c in ("W", "L"):
                    bg_surf.blit(shimmer, (dx, dy))
                elif c == "R":
                    self._brazier_positions.append((col, row))

        # Second pass: draw 2-block wide doors on top of floor tiles
        for c, dx, dy in door_draws:
            bg_surf.blit(floor_img, (dx, dy))
            raw_img = self.tile_images.get(c, self.fallback_tile)
            if c == "[":
                bg_surf.blit(_get_scaled(raw_img, scaled_size * 2, scaled_size), (dx, dy))
            elif c == "]":
                bg_surf.blit(_get_scaled(raw_img, scaled_size * 2, scaled_size), (dx - scaled_size, dy))
            elif c in ("{", "}"):
                bg_surf.blit(_get_scaled(raw_img, scaled_size, scaled_size * 2), (dx, dy - scaled_size))

        if has_disp:
            self._bg_map_surface = bg_surf.convert()
            self._fg_trees_surface = fg_surf.convert_alpha()
        else:
            self._bg_map_surface = bg_surf
            self._fg_trees_surface = fg_surf

    # ============================================================
    # UI STATE MACHINE QUERIES & SYNCHRONIZATION
    # ============================================================
    def is_dialogue_active(self):
        """Checks if dialogue, quiz prompt, modal, or cinematic is active."""
        if getattr(self, 'quiz_dialog', None) and getattr(self.quiz_dialog, 'is_active', False):
            return True
        if getattr(self, 'quiz_state', 0) in [1, 2, 3, 4, 5]:
            return True
        if getattr(self, 'bromen_dialogue_state', 0) in [1, 2]:
            return True
        if getattr(self, 'instruction_modal', None) and getattr(self.instruction_modal, 'is_visible', False):
            return True
        if getattr(self, 'greeting_dialog', None) and getattr(self.greeting_dialog, 'is_visible', False):
            return True
        if getattr(self, 'time_up_dialog_active', False):
            return True
        if getattr(self, 'victory_card', None) and getattr(self.victory_card, 'active', False):
            return True
        if getattr(self, 'camera_pan_active', False):
            return True
        return False

    def is_cognitive_puzzle_active(self):
        """Checks if an interactive cognitive puzzle / minigame UI is active."""
        if getattr(self, 'key_puzzle_active', False) or getattr(self, 'emblem_puzzle_active', False):
            return True
        if getattr(self, 'dragged_key', None) is not None or getattr(self, 'dragged_addition_piece', None) is not None:
            return True
        return False

    def sync_ui_state(self):
        """Synchronizes the UIStateMachine PDA state with current gameplay flags."""
        from core.state_machine import State
        if self.is_cognitive_puzzle_active():
            if self.state_machine.current_state != State.CognitivePuzzle:
                self.state_machine.set_state(State.CognitivePuzzle)
        elif self.is_dialogue_active():
            if self.state_machine.current_state != State.Dialogue:
                self.state_machine.set_state(State.Dialogue)
        else:
            if self.state_machine.current_state != State.Exploration:
                self.state_machine.set_state(State.Exploration)

    def show_instructions(self):
        """Displays the map instructions modal with student context."""
        map_instr = get_map_instructions(self.map_name, self.player_name)
        if hasattr(self, 'instruction_modal'):
            self.instruction_modal.show(map_instr)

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
        self.npc_bromen_found = False
        self.npc_oldman_found = False
        self.npc_skeleton_found = False
        self.npc_knight_found = False

        # Set positions from map data
        for marker, positions in self.npc_positions_data.items():
            for x, y in positions:
                if marker == 'B' or marker == 'O':
                    self.npc_bromen_tile_x = x
                    self.npc_bromen_tile_y = y
                    self.npc_bromen_x = x * TILE_SIZE
                    self.npc_bromen_y = y * TILE_SIZE
                    self.npc_bromen_found = True
                    print(f"Bromen NPC (via {marker}) at: ({x}, {y})")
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

        # Map 12: Guarantee Boat Guardian Bromen is stationed at (29, 9) directly in front of the Lotus Raft at (30, 9)
        if getattr(self, 'is_map12', False):
            self.npc_bromen_tile_x = 29
            self.npc_bromen_tile_y = 9
            self.npc_bromen_x = 29 * TILE_SIZE
            self.npc_bromen_y = 9 * TILE_SIZE
            self.npc_bromen_found = True
            if 'B' not in self.npc_positions_data:
                self.npc_positions_data['B'] = []
            if (29, 9) not in self.npc_positions_data['B']:
                self.npc_positions_data['B'].append((29, 9))
            print(f"[Bromen] Boat Guardian Bromen stationed at ({self.npc_bromen_tile_x}, {self.npc_bromen_tile_y}) directly guarding the Lotus Raft (30, 9)!")

    # ============================================================
    # LOAD TILE IMAGES
    # ============================================================
    def load_tile_images(self):
        def load_tile(filename, is_q4=False, subfolder=None):
            if is_q4:
                if subfolder:
                    path = os.path.join(self.OBJECTS_PATH, "quarter4tiles", subfolder, filename)
                else:
                    path = os.path.join(self.OBJECTS_PATH, "quarter4tiles", filename)
                    if not os.path.exists(path):
                        doorkeys_p = os.path.join(self.OBJECTS_PATH, "quarter4tiles", "Doorkeys", filename)
                        if os.path.exists(doorkeys_p):
                            path = doorkeys_p
            else:
                path = os.path.join(self.OBJECTS_PATH, filename)
            try:
                image = pygame.image.load(path).convert_alpha()
                return image
            except Exception:
                placeholder = pygame.Surface((TILE_SIZE, TILE_SIZE))
                placeholder.fill((34, 197, 94))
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

        # Overwrite T and G with Q4 tiles for Quarter 4 Maps
        tiles["T"] = load_tile("dungeon1.png", is_q4=True)
        tiles["G"] = load_tile("floor.png", is_q4=True)
        tiles["W"] = load_tile("water.png", is_q4=True)
        tiles["F"] = load_tile("fountain.png", is_q4=True)
        tiles["*"] = load_tile("fountain.png", is_q4=True)
        tiles["S"] = load_tile("statue.png", is_q4=True)
        tiles["C"] = load_tile("pot.png", is_q4=True)
        tiles["|"] = load_tile("pillar.png", is_q4=True)
        tiles["L"] = load_tile("lily.png", is_q4=True)
        tiles["R"] = load_tile("torch.png", is_q4=True)
        tiles["$"] = load_tile("chest.png", is_q4=True)
        tiles["H"] = load_tile("banner.png", is_q4=True)

        # Quarter 4 Top-down Doors (Closed and Open states)
        tiles["["] = load_tile("door_topdown_left.png", is_q4=True, subfolder="Doorkeys")
        tiles["]"] = load_tile("door_topdown_right.png", is_q4=True, subfolder="Doorkeys")
        tiles["{"] = load_tile("door_topdown_left_open.png", is_q4=True, subfolder="Doorkeys")
        tiles["}"] = load_tile("door_topdown_right_open.png", is_q4=True, subfolder="Doorkeys")
        
        # Map quiz stations and player spawn tiles to render on the smooth slate floor texture
        for k in ["1", "2", "3", "4", "5", "6", "P"]:
            tiles[k] = tiles["G"]

        # New Q4 tiles (Dungeon boundaries)
        q4_tiles = {
            "Z": "dungeon1.png",
            "M": "dungeon2.png",
            "n": "dungeon3.png",
            "s": "dungeon4.png",
            "t": "dungeon5.png",
            "J": "dungeon6.png",
            "Q": "dungeon7.png",
            "V": "dungeon8.png",
            "X": "dungeon9.png",
            "Y": "dungeon10.png"
        }

        for key, filename in q4_tiles.items():
            tiles[key] = load_tile(filename, is_q4=True)

        return tiles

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
            except Exception:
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
    def load_station_npcs(self):
        def load_frames(folder_path, prefix):
            frames = []
            for i in range(8):
                filename = f"sprite_{prefix}{i:02d}.png"
                path = os.path.join(folder_path, filename)
                try:
                    if os.path.exists(path):
                        img = pygame.image.load(path).convert_alpha()
                        scaled = pygame.transform.scale(img, (TILE_SIZE, TILE_SIZE))
                        frames.append(scaled)
                except Exception as e:
                    print(f"Error loading frame {path}: {e}")
            if not frames:
                # Try loading standard sprite if animated frames are not found
                static_path = os.path.join(folder_path, f"{prefix}.png")
                if os.path.exists(static_path):
                    try:
                        img = pygame.image.load(static_path).convert_alpha()
                        scaled = pygame.transform.scale(img, (TILE_SIZE, TILE_SIZE))
                        frames.append(scaled)
                    except Exception as e:
                        print(f"Error loading static fallback: {e}")
                else:
                    placeholder = pygame.Surface((TILE_SIZE, TILE_SIZE))
                    placeholder.fill((255, 180, 0))
                    frames.append(placeholder)
            return frames

        # Load knight static sprite
        knight_frames = []
        knight_path = os.path.join(self.NPC_PATH_KNIGHT, "knight.png")
        try:
            if os.path.exists(knight_path):
                img = pygame.image.load(knight_path).convert_alpha()
                knight_frames.append(pygame.transform.scale(img, (TILE_SIZE, TILE_SIZE)))
        except Exception as e:
            print(f"Error loading knight: {e}")
        if not knight_frames:
            p = pygame.Surface((TILE_SIZE, TILE_SIZE))
            p.fill((100, 100, 255))
            knight_frames.append(p)

        # Load oldman static sprite
        oldman_frames = []
        oldman_path = os.path.join(self.NPC_PATH_OLDMAN, "oldman.png")
        try:
            if os.path.exists(oldman_path):
                img = pygame.image.load(oldman_path).convert_alpha()
                oldman_frames.append(pygame.transform.scale(img, (TILE_SIZE, TILE_SIZE)))
        except Exception as e:
            print(f"Error loading oldman: {e}")
        if not oldman_frames:
            p = pygame.Surface((TILE_SIZE, TILE_SIZE))
            p.fill((255, 100, 100))
            oldman_frames.append(p)

        self.base_water_sprites = {
            1: load_frames(self.NPC_PATH_AQUA_SPRITE, "aquasprite"),
            2: load_frames(self.NPC_PATH_CORAL_SAGE, "coralsage"),
            3: load_frames(self.NPC_PATH_TIDE_KNIGHT, "tideknight"),
            4: load_frames(self.NPC_PATH_AXOLOTL, "axolotl"),
            5: load_frames(self.NPC_PATH_SEA_DRAKE, "seadrake"),
            6: load_frames(self.NPC_PATH_WATER_ELDER, "waterelder"),
        }
        self.base_water_guardians = {
            1: ("Aqua Sprite Marina", "Guardian of the Azure Fountain"),
            2: ("Coral Sage Sheldon", "Elder of the Geyser Basin"),
            3: ("Tide Knight Finneas", "Champion of the Torrent Gate"),
            4: ("Axolotl Scholar Lani", "Keeper of the Pearl Falls"),
            5: ("River Drake Coral", "Sentinel of the Grand Aqueduct"),
            6: ("Whirlpool Elder Glaucus", "Master of Oceanic Currents")
        }
        init_guardians = [1, 2, 3, 4, 5, 6]
        random.shuffle(init_guardians)
        self.station_npcs = {}
        for i in range(1, 7):
            g_id = init_guardians[i - 1]
            g_name, g_title = self.base_water_guardians[g_id]
            self.station_npcs[i] = {
                "guardian_id": g_id,
                "name": g_name,
                "title": g_title,
                "frames": list(self.base_water_sprites[g_id]),
                "anim_frame": 0,
                "anim_timer": 0
            }
        print("[OK] Loaded 6 Animated Water-Themed Station NPCs for Quarter 4 Evaluation")


    # ============================================================
    # PORTAL CLASS
    # ============================================================
    class Portal:
        def __init__(self, x, y, direction, is_static=False):
            self.tile_x = x
            self.tile_y = y
            self.direction = direction
            self.is_static = is_static
            self.animation = None

            # Get width/height tile count
            size = PORTAL_SIZES.get(direction, (2, 3))
            self.width_tiles = size[0]
            self.height_tiles = size[1]

        def get_world_x(self):
            return self.tile_x * TILE_SIZE

        def get_world_y(self):
            return self.tile_y * TILE_SIZE

        def get_width_pixels(self):
            return self.width_tiles * TILE_SIZE

        def get_height_pixels(self):
            return self.height_tiles * TILE_SIZE

        def get_center_x(self):
            return self.get_world_x() + self.get_width_pixels() // 2

        def get_center_y(self):
            return self.get_world_y() + self.get_height_pixels() // 2

        def set_animation(self, frames):
            if frames:
                self.animation = self.PortalAnimation(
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

        def draw(self, screen, camera_x, camera_y, zoom, screen_width, screen_height):
            if self.animation:
                self.animation.draw(screen, camera_x, camera_y, zoom, screen_width, screen_height)
            else:
                screen_x = (self.get_world_x() - camera_x) * zoom
                screen_y = (self.get_world_y() - camera_y) * zoom
                scaled_width = int(self.get_width_pixels() * zoom)
                scaled_height = int(self.get_height_pixels() * zoom)

                if self.direction == 'right':
                    color = (0, 255, 0)
                elif self.direction == 'left':
                    color = (255, 0, 0)
                elif self.direction == 'up':
                    color = (0, 0, 255)
                else:
                    color = (255, 255, 0)

                pygame.draw.rect(screen, color, (screen_x, screen_y, scaled_width, scaled_height))
                pygame.draw.rect(screen, (255, 255, 255), (screen_x, screen_y, scaled_width, scaled_height), 3)

        def contains_position(self, world_x, world_y):
            portal_left = self.get_world_x()
            portal_right = portal_left + self.get_width_pixels()
            portal_top = self.get_world_y()
            portal_bottom = portal_top + self.get_height_pixels()
            return (portal_left <= world_x < portal_right and
                    portal_top <= world_y < portal_bottom)

        # ============================================================
        # PORTAL ANIMATION INNER CLASS
        # ============================================================
        class PortalAnimation:
            def __init__(self, frames, x, y, direction, width_tiles, height_tiles):
                self.frames = frames
                self.x = x
                self.y = y
                self.direction = direction
                self.width_tiles = width_tiles
                self.height_tiles = height_tiles
                self.current_frame = 0
                self.timer = 0
                self.frame_delay = 5  # Speed: update frame every 5 updates
                self._scaled_cache = {}

            def update(self):
                self.timer += 1
                if self.timer >= self.frame_delay:
                    self.timer = 0
                    self.current_frame = (self.current_frame + 1) % len(self.frames)

            def draw(self, screen, camera_x, camera_y, zoom, screen_width, screen_height):
                screen_x = (self.x - camera_x) * zoom
                screen_y = (self.y - camera_y) * zoom

                # Draw check within screen boundary
                w_pixels = self.width_tiles * TILE_SIZE * zoom
                h_pixels = self.height_tiles * TILE_SIZE * zoom

                if (-w_pixels <= screen_x <= screen_width + w_pixels and
                        -h_pixels <= screen_y <= screen_height + h_pixels):
                    sw, sh = int(w_pixels), int(h_pixels)
                    cache_key = (self.current_frame, sw, sh)
                    scaled_img = self._scaled_cache.get(cache_key)
                    if scaled_img is None:
                        frame_img = self.frames[self.current_frame]
                        scaled_img = pygame.transform.scale(frame_img, (sw, sh))
                        if pygame.display.get_surface() is not None:
                            scaled_img = scaled_img.convert_alpha()
                        self._scaled_cache[cache_key] = scaled_img
                    screen.blit(scaled_img, (screen_x, screen_y))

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

        cache = {}
        for d, size in PORTAL_SIZES.items():
            cache[d] = load_portal_frames(d, size[0], size[1])
        return cache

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
                if c in ['r', 'l', 'u', 'd']:
                    dir_map = {'r': 'right', 'l': 'left', 'u': 'up', 'd': 'down'}
                    p_dir = dir_map[c]
                    # Check if an existing portal of the same direction already covers this area
                    already_covered = any(
                        p.direction == p_dir and abs(p.tile_x - x) <= 2 and abs(p.tile_y - y) <= 2
                        for p in self.portals
                    )
                    if not already_covered:
                        portal = self.Portal(x, y, p_dir, is_static=True)
                        portal.set_animation(self.portal_frames_cache[p_dir])
                        self.portals.append(portal)
                    if row_list and x < len(row_list):
                        row_list[x] = 'G'
                    game_row_list[x] = 'G'
                    modified = True
            if modified:
                if row_list and y < len(self.render_map):
                    self.render_map[y] = ''.join(row_list)
                self.game_map[y] = ''.join(game_row_list)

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

        npc_positions = []
        for marker, positions in self.npc_positions_data.items():
            npc_positions.extend(positions)

        # If currently sailing aboard the Lotus Raft, lock manual movement
        if getattr(self, 'raft_passenger', False):
            return False

        for cx, cy in corners:
            col = int(cx // TILE_SIZE)
            row = int(cy // TILE_SIZE)
            if row < 0 or row >= self.ROWS or col < 0 or col >= self.COLS:
                return False
            if row >= len(self.game_map) or col >= len(self.game_map[row]):
                return False
            tile = self.game_map[row][col]

            if tile not in self.WALKABLE_TILES:
                # Map 12: Allow stepping on the embarkation dock & raft tiles
                if getattr(self, 'is_map12', False):
                    # West Dock & Raft Embarkation
                    if row in (8, 9, 10) and col in (28, 29, 30):
                        if tile == 'W' and row == 9 and col == 30 and getattr(self, 'raft_state', None) in ['docked_west', 'ready_to_sail']:
                            continue
                        elif tile != 'T' and row in (8, 9, 10) and col in (28, 29):
                            continue
                    # East Dock & Arrival Pier
                    if row in (8, 9, 10) and col in (35, 36, 37, 38):
                        if tile == 'W' and row == 9 and col == 35 and getattr(self, 'raft_state', None) == 'docked_east':
                            continue
                        elif tile != 'T' and row in (8, 9, 10) and col in (36, 37, 38):
                            continue
                return False

            # Block entire 2-block wide closed double doors span
            if not (self.key_puzzle_solved or self.emblem_puzzle_solved):
                if col > 0 and self.game_map[row][col - 1] == '[':
                    return False
                if col < len(self.game_map[row]) - 1 and self.game_map[row][col + 1] == ']':
                    return False

            for npc_col, npc_row in npc_positions:
                if col == npc_col and row == npc_row:
                    player_col = int(self.player_x // TILE_SIZE)
                    player_row = int(self.player_y // TILE_SIZE)
                    if player_col == npc_col and player_row == npc_row:
                        continue
                    # On Map 12, don't let Bromen block embarking onto the raft once stations are answered
                    if getattr(self, 'is_map12', False) and (npc_col, npc_row) == (29, 9):
                        if len(self.answered_stations) >= 6 or getattr(self, 'key_puzzle_solved', False) or getattr(self, 'raft_state', None) != 'docked_west':
                            continue
                    return False

        return True

    # ============================================================
    # BFS PATHFINDER
    # ============================================================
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
                        # Walkable tiles are walkable. Skeletons/Bromen respect map obstacles.
                        if tile in self.WALKABLE_TILES and nxt not in seen:
                            seen.add(nxt)
                            queue.append(path + [nxt])
        return []

    def _advance_to_next_unanswered_station(self):
        """Advances active station pointer to the next unanswered station in non-linear order."""
        tot_st = getattr(self, 'active_station_count', len(self.quiz_stations))
        unanswered = [s for s in sorted(self.quiz_stations.keys()) if s not in self.answered_stations]
        if unanswered:
            self.quiz_station_index = unanswered[0]
            self.current_question_index = self.quiz_station_index - 1
            print(f"[OK] Next active Quiz Station: {self.quiz_station_index}")
        else:
            self.quiz_station_index = tot_st + 1
            self.current_question_index = tot_st
            print(f"[OK] All {tot_st} Quiz Station(s) cleared!")

    def load_database_questions(self, questions_override=None):
        """Sync Quarter 4 questions strictly from the cloud / cloud cache (0..N stations)."""
        if not getattr(self, 'is_quiz_map', True):
            self.active_station_count = 0
            return

        from db.connect_db import map_cloud_questions
        mapped_questions = []
        if questions_override is not None:
            mapped_questions = list(questions_override)
        else:
            try:
                # 1. Inspect student save for missed questions across Terms 1-3
                from db.save_system import load_student_progress
                student_id = getattr(self.main_menu, 'student_id', None) or (
                    self.main_menu.selected_student.get('student_id')
                    if hasattr(self.main_menu, 'selected_student') and isinstance(self.main_menu.selected_student, dict)
                    else None
                )
                student_data = load_student_progress(student_id)
                missed_pool = student_data.get("missed_questions", []) if student_data else []

                remedial_questions = []
                if db:
                    # Force-sync all cloud question slots so missed/remedial lookups reflect latest web app data
                    remedial_questions = db.get_questions(quarter=4, summative="remedial", force_refresh=True)

                raw_missed_qs = []
                if db and missed_pool:
                    raw_missed_qs = db.get_questions_by_ids(missed_pool)

                if raw_missed_qs:
                    print(f"[REMEDIAL] Loaded {len(raw_missed_qs)} targeted missed question(s) from student save pool.")
                    mapped_questions = map_cloud_questions(
                        raw_missed_qs,
                        default_hint="Review this question carefully — you previously encountered it in your journey!",
                        max_questions=10
                    )
                else:
                    # 2. Fallback to teacher-curated Remedial questions from cloud/cache
                    if db:
                        mapped_questions = map_cloud_questions(
                            remedial_questions,
                            default_hint="Examine the choices carefully and select the best answer below!",
                            max_questions=10
                        )
            except Exception as e:
                print(f"[WARN] Exception loading Remedial questions: {e}")

        # Strict error handler and ceiling: accepts up to 15 questions only for Summative Assessment
        from core.dynamic_quiz_manager import validate_and_clamp_questions
        mapped_questions = validate_and_clamp_questions(mapped_questions, quarter_num=4)

        tot_questions = len(mapped_questions)
        if tot_questions == 0:
            self.quiz_questions = []
            self.active_station_count = 0
            self.quiz_stations = {}
            self.station_npcs = {}
            self.quiz_station_index = 1
            self.current_question_index = 0
            self.show_bridge_warning("No Cloud Questions Set — Approach Guardian Bromen to unlock the Exit!")
            print("[CLOUD SYNC] Quarter 4 synced 0 active cloud questions — station NPCs skipped, Guardian Bromen unlocked.")
            return

        # If more questions exist in cloud than default stations on the map, dynamically allocate stations
        if tot_questions > len(self.quiz_stations):
            from core.dynamic_quiz_manager import allocate_dynamic_stations
            forbidden = set()
            if hasattr(self, 'player_x') and hasattr(self, 'player_y'):
                px = int(self.player_x // TILE_SIZE)
                py = int(self.player_y // TILE_SIZE)
                for dx in range(-2, 3):
                    for dy in range(-2, 3):
                        forbidden.add((px + dx, py + dy))
            if hasattr(self, 'npc_bromen_x') and hasattr(self, 'npc_bromen_y'):
                bx = int(self.npc_bromen_x // TILE_SIZE)
                by = int(self.npc_bromen_y // TILE_SIZE)
                for dx in range(-2, 3):
                    for dy in range(-2, 3):
                        forbidden.add((bx + dx, by + dy))
            if 'map11' in str(getattr(self, 'map_name', '')).lower():
                # Enclosed sanctuary room behind sealed double doors at row 11 (cols 22-29, rows 11-15)
                for fx in range(22, 30):
                    for fy in range(11, 16):
                        forbidden.add((fx, fy))

            walkables = set(self.WALKABLE_TILES) if hasattr(self, 'WALKABLE_TILES') else {"G", "#"}
            self.quiz_stations = allocate_dynamic_stations(
                self.game_map,
                self.quiz_stations,
                tot_questions,
                forbidden_tiles=forbidden,
                walkable_chars=walkables
            )

        GUARDIAN_NAMES = [
            ("Hydro Sage Kai", "Keeper of the Torrent"),
            ("Abyssal Warden Nereus", "Guardian of the Deep Sluice"),
            ("Current Herald Lyra", "Watcher of the Cascades"),
            ("Mist Weaver Thalassa", "Elder of the Morning Vapor"),
            ("Triton Guardian Nicos", "Sentry of the Coral Reef"),
            ("Undine Mystic Sirena", "Scholar of the Deep Wells"),
            ("Oceanic Sovereign Thalor", "Protector of the Abyss"),
            ("Tidal Sentinel Nerida", "Warden of the Sunken Gates"),
            ("Coral Queen Amphitrite", "Empress of the Submerged Sanctum")
        ]

        sorted_ids = sorted(self.quiz_stations.keys())
        active_count = min(len(sorted_ids), tot_questions)
        active_ids = sorted_ids[:active_count]

        # Randomize Water Guardian NPCs across all active stations (up to 15 questions)
        # using strictly the 6 authentic Water Guardian character models
        available_guardians = [1, 2, 3, 4, 5, 6]
        assigned_guardians = []
        pool = list(available_guardians)
        random.shuffle(pool)
        for i in range(active_count):
            candidates = [c for c in pool if not assigned_guardians or c != assigned_guardians[-1]]
            if not candidates:
                candidates = [c for c in available_guardians if not assigned_guardians or c != assigned_guardians[-1]]
            c_chosen = random.choice(candidates) if candidates else random.choice(available_guardians)
            assigned_guardians.append(c_chosen)
            if c_chosen in pool:
                pool.remove(c_chosen)
            if not pool:
                pool = list(available_guardians)
                random.shuffle(pool)

        for idx, next_id in enumerate(active_ids):
            guardian_id = assigned_guardians[idx]
            base_name, base_title = getattr(self, 'base_water_guardians', {}).get(
                guardian_id, ("Water Guardian", f"Station {next_id}")
            )
            if next_id <= 6:
                g_name, g_title = base_name, base_title
            else:
                extra_idx = (next_id - 7) % len(GUARDIAN_NAMES)
                g_name, g_title = GUARDIAN_NAMES[extra_idx]

            frames = []
            if hasattr(self, 'base_water_sprites') and guardian_id in self.base_water_sprites:
                frames = list(self.base_water_sprites[guardian_id])
            elif next_id in self.station_npcs and self.station_npcs[next_id].get("frames"):
                frames = list(self.station_npcs[next_id]["frames"])

            self.station_npcs[next_id] = {
                "guardian_id": guardian_id,
                "name": g_name,
                "title": g_title,
                "frames": frames,
                "anim_frame": 0,
                "anim_timer": 0
            }
            if hasattr(self, 'station_dirs'):
                self.station_dirs[next_id] = "left" if (next_id % 2 == 1) else "right"
            print(f"[NPC] Station {next_id} assigned random Water Guardian {guardian_id}: {g_name} ({g_title})")

        self.quiz_questions = mapped_questions[:active_count]
        self.active_station_count = active_count
        self.quiz_stations = {k: self.quiz_stations[k] for k in active_ids}
        self.station_npcs = {k: self.station_npcs[k] for k in active_ids if k in self.station_npcs}
        self.first_attempt_correct = {k: True for k in active_ids}
        self.station_attempts = {k: 0 for k in active_ids}
        if not hasattr(self, 'answered_stations') or self.answered_stations is None:
            self.answered_stations = set()

        unanswered = [k for k in active_ids if k not in self.answered_stations]
        if unanswered:
            self.quiz_station_index = unanswered[0]
            self.current_question_index = self.quiz_station_index - 1
        else:
            self.quiz_station_index = active_count + 1
            self.current_question_index = active_count
        print(f"[CLOUD SYNC] Quarter 4 synced {active_count} cloud question(s) across {len(self.quiz_stations)} dynamic station(s).")

    def cloud_sync_quarter4_questions(self, questions):
        """Allows dynamic overriding/syncing of Quarter 4 / Summative Assessment questions from cloud or tests (up to 15)."""
        return self.load_database_questions(questions_override=questions)

    def save_quarter4_game_result(self):
        if getattr(self, '_results_saved_to_db', False):
            return
        self._results_saved_to_db = True
        import threading
        threading.Thread(target=self._run_save_quarter4_game_result, daemon=True).start()

    def _run_save_quarter4_game_result(self):
        try:
            if not db:
                return
            total_questions = getattr(self, 'active_station_count', len(self.quiz_questions))
            if total_questions <= 0:
                print("[CLOUD SYNC] Quarter 4 completed with 0 cloud questions — skipping academic quiz score upload.")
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

            remediated_ids = [
                self.quiz_questions[int(k) - 1].get("id")
                for k, v in self.first_attempt_correct.items()
                if v and str(k).isdigit() and 0 <= int(k) - 1 < len(self.quiz_questions) and self.quiz_questions[int(k) - 1].get("id")
            ]
            assessment_id = db.get_assessment_id(quarter=4, summative="remedial")
            if assessment_id:
                print(f"[LOG] Linked Remedial Stage result to Assessment ID: {assessment_id}")

            feedback_msg = f"Completed Remedial Stage (Water Temple). Remediated {len(remediated_ids)} question(s) with {correct_answers} of {total_questions} questions answered correctly on first attempt."
            sel_student = getattr(self.main_menu, 'selected_student', None) or {}
            grade_level = sel_student.get('level') or sel_student.get('gradeLevel') or sel_student.get('grade_level') or 'Grade 2'
            student_code = sel_student.get('student_id') or sel_student.get('studentId') or getattr(self.main_menu, 'student_id', None)

            success = db.save_game_result(
                student_id=student_db_id,
                score=score,
                total_questions=total_questions,
                correct_answers=correct_answers,
                percentage=percentage,
                feedback=feedback_msg,
                grade_level=grade_level,
                assessment_id=assessment_id,
                quarter=4,
                student_code=student_code,
                summative="remedial",
                remediated_ids=remediated_ids
            )
            if success:
                print(f"[WIN] Successfully saved Remedial Game Result to Database for Student DB ID {student_db_id}!")
                print(f"   Score: {score}/{total_questions} ({percentage:.1f}%)")
        except Exception as e:
            print(f"[WARN] Error saving Remedial game result: {e}")

    # ============================================================
    # RETURN TO STAGE SELECT
    # ============================================================
    def return_to_stage_select(self, completed=True):
        """Return to the stage select screen"""
        if self.main_menu:
            if completed:
                self.save_quarter4_game_result()
                try:
                    total_questions = getattr(self, 'active_station_count', len(self.quiz_questions))
                    correct_answers = sum(1 for k, v in self.first_attempt_correct.items() if k <= total_questions and v)
                    percentage = (correct_answers / float(total_questions)) * 100.0 if total_questions > 0 else 100.0
                    score = int(round(percentage)) if total_questions > 0 else 100
                    remediated_ids = [
                self.quiz_questions[int(k) - 1].get("id")
                for k, v in self.first_attempt_correct.items()
                if v and str(k).isdigit() and 0 <= int(k) - 1 < len(self.quiz_questions) and self.quiz_questions[int(k) - 1].get("id")
            ]
                    from db.save_system import mark_quarter_completed
                    mark_quarter_completed(self.main_menu, "quarter4", score=score, percentage=percentage, total_questions=total_questions, summative_num="remedial", remediated_ids=remediated_ids, correct_answers=correct_answers)
                    if hasattr(self.main_menu, 'audio_manager'):
                        self.main_menu.audio_manager.play_sfx("victory_fanfare")
                        self.main_menu.audio_manager.play_sfx("portal_warp")
                except Exception as e:
                    print(f"[WARN] Error recording Quarter 4 completion: {e}")

            if completed:
                self.completed = True
            self.main_menu.current_screen = "stage_select"
            self.main_menu.quarter4 = None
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
        """Restarts the current Quarter 4 level."""
        self.main_menu.quarter4 = None
        self.cleanup()
        from screens.quarter4 import Quarter4
        self.main_menu.quarter4 = Quarter4(self.screen, self.main_menu, self.map_name)

    def finish_and_return_to_hub(self):
        """Callback invoked by Victory Report Card to transition back to stage select."""
        self.return_to_stage_select(completed=True)

    # ============================================================
    # CHECK PORTAL TELEPORT
    # ============================================================
    def check_portal_teleport_on_hold(self):
        if self.warp_out_active:
            return True
        # Allow portal check when waiting (state 0) or completed (state 6 or puzzle solved)
        if self.quiz_state not in [0, 6] and not getattr(self, 'key_puzzle_solved', False) and not getattr(self, 'addition_puzzle_solved', False):
            return False

        current_portal = None
        p_rect = pygame.Rect(self.player_x + 4, self.player_y + 4, TILE_SIZE - 8, TILE_SIZE - 8)
        p_center_x = self.player_x + TILE_SIZE // 2
        p_center_y = self.player_y + TILE_SIZE // 2

        for portal in self.portals:
            port_rect = pygame.Rect(portal.get_world_x(), portal.get_world_y(), portal.get_width_pixels(), portal.get_height_pixels())
            if port_rect.colliderect(p_rect) or portal.contains_position(p_center_x, p_center_y):
                current_portal = portal
                break

        if current_portal and self.teleport_cooldown <= 0:
            if current_portal.direction == self.goal_portal_direction:
                # Goal portal is unlocked once evaluation/puzzle is completed
                is_unlocked = (
                    self.quiz_state >= 6 or 
                    getattr(self, 'key_puzzle_solved', False) or 
                    getattr(self, 'addition_puzzle_solved', False)
                )
                if not is_unlocked:
                    return False
                print(f"[TARGET] Goal reached! Initiating portal warp transition in Quarter 4...")
                if hasattr(self.main_menu, 'audio_manager'):
                    self.main_menu.audio_manager.play_sfx("portal_transition")
                self.warp_out_active = True
                self.warp_out_timer = self.warp_out_duration
                return True

            # Regular portal teleport (to another portal on same map) - requires fist hold or space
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
    # TRIGGER CLICK
    # ============================================================
    def _mark_station_answered(self, sid):
        self.answered_stations.add(sid)
        if sid in getattr(self, 'station_npcs', {}):
            self.station_npcs[sid]["answered"] = True

    def _try_start_puzzle_drag(self, pos):
        if getattr(self, 'key_puzzle_solved', False) or getattr(self, 'emblem_puzzle_solved', False):
            return False
        if getattr(self, 'is_map12', False):
            if not getattr(self, 'addition_is_correct', False):
                for piece in reversed(getattr(self, 'addition_pieces', [])):
                    if not piece.get("is_placed", False) and pygame.Rect(piece["x"], piece["y"], piece["w"], piece["h"]).collidepoint(pos):
                        self.dragged_addition_piece = piece
                        self.drag_offset_x = piece["x"] - pos[0]
                        self.drag_offset_y = piece["y"] - pos[1]
                        return True
        else:
            for piece in getattr(self, 'key_puzzle_pieces', []):
                if not piece.get("is_placed", False) and pygame.Rect(piece["x"], piece["y"], 48, 92).collidepoint(pos):
                    self.dragged_key = piece
                    self.drag_offset_x = piece["x"] - pos[0]
                    self.drag_offset_y = piece["y"] - pos[1]
                    return True
        return False

    def trigger_click(self, pos):
        self.sync_ui_state()
        from core.state_machine import State

        # Universal In-Game Pause Menu click handling (highest priority)
        if self.pause_menu.handle_click(pos):
            return

        # Mini-map widget click / fist toggle (strictly during exploration)
        can_click_minimap = (
            not (hasattr(self, 'victory_card') and self.victory_card.active)
            and not getattr(self, 'key_puzzle_active', False)
            and not getattr(self, 'emblem_puzzle_active', False)
            and not getattr(self, 'addition_puzzle_active', False)
            and not self.state_machine.is_cognitive_puzzle()
            and self.quiz_state in [0, 6]
            and getattr(self, 'bromen_dialogue_state', 0) == 0
            and not getattr(self, 'time_up_dialog_active', False)
            and not (getattr(self, 'instruction_modal', None) and self.instruction_modal.is_visible)
        )
        if can_click_minimap and hasattr(self, 'minimap') and self.minimap.handle_click(pos):
            if hasattr(self.main_menu, 'audio_manager') and self.main_menu.audio_manager:
                self.main_menu.audio_manager.play_sfx("click")
            return "minimap_toggle"

        if hasattr(self, 'victory_card') and self.victory_card.active:
            res = self.victory_card.handle_click(pos)
            if res:
                return

        if self.state_machine.current_state == State.CognitivePuzzle:
            if getattr(self, 'is_map12', False):
                if getattr(self, 'addition_is_correct', False) and hasattr(self, 'addition_continue_btn_rect'):
                    if self.addition_continue_btn_rect and self.addition_continue_btn_rect.collidepoint(pos):
                        self.key_puzzle_solved = True
                        self.emblem_puzzle_solved = True
                        self.key_puzzle_active = False
                        self.emblem_puzzle_active = False
                        self.final_dialog_open_time = pygame.time.get_ticks()
                        self.raft_state = "ready_to_sail"
                        self.quiz_state = 5  # Final dialogue from Bromen
                        self.bromen_dialogue_state = 3
                        self.npc_bromen_tile_x = 29
                        self.npc_bromen_tile_y = 8
                        self.npc_bromen_x = 29 * TILE_SIZE
                        self.npc_bromen_y = 8 * TILE_SIZE
                        if 'B' in self.npc_positions_data:
                            self.npc_positions_data['B'] = [(29, 8)]
                        print("[BOAT] Addition helm puzzle solved! Bromen untethered the Lotus Raft!")
                        return
                if hasattr(self, 'addition_reset_btn_rect') and self.addition_reset_btn_rect and self.addition_reset_btn_rect.collidepoint(pos):
                    self.reset_addition_puzzle()
                    return
                # Click-to-place / click-to-return for addition puzzle pieces
                for piece in reversed(getattr(self, 'addition_pieces', [])):
                    piece_rect = pygame.Rect(piece["x"], piece["y"], piece["w"], piece["h"])
                    if piece_rect.collidepoint(pos):
                        if piece.get("is_placed", False):
                            if piece.get("slot_id") is not None:
                                for s in getattr(self, 'addition_slots', []):
                                    if s["id"] == piece["slot_id"]:
                                        s["placed_piece_id"] = None
                            piece["slot_id"] = None
                            piece["is_placed"] = False
                            piece["x"] = piece["home_x"]
                            piece["y"] = piece["home_y"]
                        else:
                            empty_slots = [s for s in getattr(self, 'addition_slots', []) if s["placed_piece_id"] is None]
                            if empty_slots:
                                target_slot = empty_slots[0]
                                piece["x"] = target_slot["x"]
                                piece["y"] = target_slot["y"]
                                piece["slot_id"] = target_slot["id"]
                                piece["is_placed"] = True
                                target_slot["placed_piece_id"] = piece["id"]
                                if hasattr(self, 'sound_snap') and self.sound_snap:
                                    try:
                                        self.sound_snap.play()
                                    except Exception:
                                        pass
                        return
            else:
                if getattr(self, 'key_puzzle_all_placed', False) and hasattr(self, 'key_puzzle_continue_btn_rect'):
                    if self.key_puzzle_continue_btn_rect and self.key_puzzle_continue_btn_rect.collidepoint(pos):
                        self.key_puzzle_solved = True
                        self.emblem_puzzle_solved = True
                        self.key_puzzle_active = False
                        self.emblem_puzzle_active = False
                        self.final_dialog_open_time = pygame.time.get_ticks()
                        self.open_dungeon_doors()
                        self.quiz_state = 5
                        self.bromen_dialogue_state = 3
                        return
                if hasattr(self, 'reset_btn_rect') and self.reset_btn_rect and self.reset_btn_rect.collidepoint(pos):
                    self.init_key_puzzle()
                    return
                # Click-to-place / click-to-return for key puzzle pieces
                now = pygame.time.get_ticks()
                for piece in getattr(self, 'key_puzzle_pieces', []):
                    piece_rect = pygame.Rect(piece["x"], piece["y"], 48, 92)
                    if piece_rect.collidepoint(pos):
                        if piece.get("is_placed", False):
                            if piece.get("slot_id") is not None:
                                for s in getattr(self, 'key_puzzle_slots', []):
                                    if s["id"] == piece["slot_id"]:
                                        s["is_filled"] = False
                                        s["key_id"] = None
                            piece["is_placed"] = False
                            piece["slot_id"] = None
                            piece["inserting"] = False
                            piece["turning"] = False
                            piece["turn_angle"] = 0.0
                            piece["x"] = piece["deck_x"]
                            piece["y"] = piece["deck_y"]
                        else:
                            empty_slots = [s for s in getattr(self, 'key_puzzle_slots', []) if not s.get("is_filled", False)]
                            if empty_slots:
                                target_slot = empty_slots[0]
                                piece["x"] = target_slot["target_x"] - 19
                                piece["y"] = target_slot["target_y"] - 54
                                piece["is_placed"] = True
                                piece["slot_id"] = target_slot["id"]
                                piece["inserting"] = True
                                piece["insert_start_time"] = now
                                piece["turning"] = False
                                piece["turn_angle"] = 0.0
                                target_slot["is_filled"] = True
                                target_slot["key_id"] = piece["id"]
                                if hasattr(self, 'sound_snap') and self.sound_snap:
                                    try:
                                        self.sound_snap.play()
                                    except Exception:
                                        pass
                        return
            return

        if getattr(self, 'time_up_dialog_active', False):
            box_w, box_h = 700, 320
            box_x = (self.width - box_w) // 2
            box_y = (self.height - box_h) // 2
            retry_rect = pygame.Rect(box_x + 50, box_y + 225, 260, 50)
            exit_rect = pygame.Rect(box_x + box_w - 310, box_y + 225, 260, 50)
            if retry_rect.collidepoint(pos):
                self.stage_time_remaining = 600.0
                self.time_up_dialog_active = False
                s_num = getattr(self, 'summative_num', "remedial")
                self.cleanup()
                from screens.quarter4 import Quarter4
                self.main_menu.quarter4 = Quarter4(self.screen, self.main_menu, self.map_name, summative_num=s_num)
                return
            elif exit_rect.collidepoint(pos):
                self.time_up_dialog_active = False
                self.cleanup()
                from screens.stageselect import StageSelect
                self.main_menu.current_screen = "stage_select"
                self.main_menu.stage_select = StageSelect(self.screen, self.main_menu)
                self.main_menu.quarter4 = None
                return
            return

        # Check Instruction Modal interaction
        if getattr(self, 'instruction_modal', None) and self.instruction_modal.is_visible:
            if self.instruction_modal.handle_click(pos):
                return
            return

        # Check HUD Guide Button click to re-open instructions (strictly during exploration)
        if self.quiz_state == 0 and getattr(self, 'bromen_dialogue_state', 0) == 0 and getattr(self, 'guide_btn_rect', None) and self.guide_btn_rect.collidepoint(pos):
            map_instr = get_map_instructions(self.map_name, self.player_name)
            self.instruction_modal.show(map_instr)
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

        from db.save_system import save_student_progress
        
        # State 1: Quiz Question dialogue click
        if self.quiz_state == 1:
            q_idx = max(0, min(self.current_question_index, len(self.quiz_questions) - 1)) if self.quiz_questions else 0
            q_data = self.quiz_questions[q_idx] if self.quiz_questions else {"question": "", "choices": [], "correct": 0}
            clicked_idx = self.quiz_dialog.get_clicked_choice(pos, self.eliminated_choices)

            if clicked_idx is not None and clicked_idx < len(q_data["choices"]):
                i = clicked_idx
                if i == q_data["correct"]:
                    self.eliminated_choices.clear()
                    self.current_correct_phrase = random.choice(self.correct_phrases)
                    self.quiz_state = 3
                    self._mark_station_answered(self.quiz_station_index)
                    if hasattr(self.main_menu, 'audio_manager'):
                        self.main_menu.audio_manager.play_sfx("correct")
                        self.main_menu.audio_manager.play_sfx("star_chime")
                    if hasattr(self, 'celebration_particles'):
                        self.celebration_particles.spawn_burst(self.width // 2, self.height // 2, count=30)
                    print(f"* Correct answer selected for Station {self.quiz_station_index}!")
                else:
                    self.first_attempt_correct[self.current_question_index + 1] = False
                    self.station_attempts[self.quiz_station_index] = self.station_attempts.get(self.quiz_station_index, 0) + 1
                    
                    if hasattr(self.main_menu, 'audio_manager'):
                        self.main_menu.audio_manager.play_sfx("wrong")
                    if self.station_attempts[self.quiz_station_index] < 2:
                        # 1st wrong attempt: Give player 1 more try
                        self.quiz_state = 2
                        self.eliminated_choices.add(i)
                        print(f"[FAIL] Incorrect answer selected! (Attempt 1 of 2)")
                    else:
                        # 2nd wrong attempt: Out of tries! Recorded as wrong, but award progression item and continue
                        self.eliminated_choices.clear()
                        self.quiz_state = 4
                        print(f"[FAIL] Incorrect answer on 2nd try! Out of tries. Station {self.quiz_station_index} recorded as wrong and cleared for progression.")
                
                save_student_progress(self.main_menu)
 
        # State 2: Incorrect answer feedback click (1 try remaining)
        elif self.quiz_state == 2:
            hit = False
            if hasattr(self, 'wrong_btn_rect') and self.wrong_btn_rect and self.wrong_btn_rect.collidepoint(pos):
                hit = True
            else:
                box_w, box_h = 760, 360
                box_x = (self.width - box_w) // 2
                box_y = (self.height - box_h) // 2
                btn_rect = pygame.Rect(box_x + (box_w - 260) // 2, box_y + 285, 260, 50)
                if btn_rect.collidepoint(pos):
                    hit = True
            if hit:
                self.quiz_state = 1
                save_student_progress(self.main_menu)
            
        # State 3: Correct answer transition screen click
        elif self.quiz_state == 3:
            hit = False
            if hasattr(self, 'correct_btn_rect') and self.correct_btn_rect and self.correct_btn_rect.collidepoint(pos):
                hit = True
            else:
                box_w, box_h = 760, 350
                box_x = (self.width - box_w) // 2
                box_y = (self.height - box_h) // 2
                btn_rect = pygame.Rect(box_x + (box_w - 280) // 2, box_y + 275, 280, 50)
                if btn_rect.collidepoint(pos):
                    hit = True
            if hit:
                self.speed_boost_timer = 3.0
                self.quiz_state = 0
                self._mark_station_answered(self.quiz_station_index)
                self.trigger_award_animation(self.quiz_station_index)
                self._advance_to_next_unanswered_station()
                save_student_progress(self.main_menu)

        # State 4: Out of tries reveal screen click (Recorded as wrong; player gets key and continues without retrying)
        elif self.quiz_state == 4:
            hit = False
            if hasattr(self, 'reveal_btn_rect') and self.reveal_btn_rect and self.reveal_btn_rect.collidepoint(pos):
                hit = True
            elif hasattr(self, 'out_of_tries_btn_rect') and self.out_of_tries_btn_rect and self.out_of_tries_btn_rect.collidepoint(pos):
                hit = True
            else:
                box_w, box_h = 760, 360
                box_x = (self.width - box_w) // 2
                box_y = (self.height - box_h) // 2
                box_rect = pygame.Rect(box_x, box_y, box_w, box_h)
                btn_rect = pygame.Rect(box_x + (box_w - 280) // 2, box_y + 285, 280, 50)
                if btn_rect.collidepoint(pos) or box_rect.collidepoint(pos):
                    hit = True
            if hit:
                self.speed_boost_timer = 3.0
                self.eliminated_choices.clear()
                self.station_attempts[self.quiz_station_index] = 0
                self.quiz_state = 0
                self._mark_station_answered(self.quiz_station_index)
                self.trigger_award_animation(self.quiz_station_index)
                self._advance_to_next_unanswered_station()
                save_student_progress(self.main_menu)
                
        # State 5: Final speech click
        elif self.quiz_state == 5:
            # Guard against accidental click passthrough from the puzzle button
            if pygame.time.get_ticks() - getattr(self, 'final_dialog_open_time', 0) < 400:
                return
            hit = False
            if hasattr(self, 'final_btn_rect') and self.final_btn_rect and self.final_btn_rect.collidepoint(pos):
                hit = True
            else:
                box_w, box_h = 780, 420
                box_x = (self.width - box_w) // 2
                box_y = (self.height - box_h) // 2
                btn_rect = pygame.Rect(box_x + (box_w - 320) // 2, box_y + 340, 320, 52)
                if btn_rect.collidepoint(pos):
                    hit = True
            if hit:
                if getattr(self, 'is_map12', False):
                    self.quiz_state = 0
                    self.raft_state = "ready_to_sail"
                    self.bromen_dialogue_state = 0
                    print("[BOAT] Bromen dismissed! Step onto the Lotus Raft to sail!")
                else:
                    self.quiz_state = 6
                    self.bromen_dialogue_state = 0
                    if hasattr(self.main_menu, 'audio_manager'):
                        self.main_menu.audio_manager.play_sfx("portal_transition")
                    self.warp_out_active = True
                    self.warp_out_timer = self.warp_out_duration
                self.sync_ui_state()
                save_student_progress(self.main_menu)
                print("[TUTORIAL] Quarter 4 evaluation completed!")

        # Bromen Proximity Dialogue click
        elif self.bromen_dialogue_state in [1, 2]:
            if hasattr(self, 'bromen_btn_rect') and self.bromen_btn_rect.collidepoint(pos):
                if self.bromen_dialogue_state == 1:
                    self.bromen_dialogue_state = 0
                    # Disable Bromen proximity check for 5 seconds so player can freely relocate
                    self.bromen_proximity_cooldown_end = pygame.time.get_ticks() + 5000
                else:
                    self.bromen_dialogue_state = 0
                    self.key_puzzle_active = True
                    self.emblem_puzzle_active = True
                    if getattr(self, 'is_map12', False):
                        self.init_addition_puzzle()
                    else:
                        self.init_key_puzzle()
                save_student_progress(self.main_menu)

        # Check clicking directly on Bromen sprite (only during exploration so active quiz modals cannot be overridden)
        if self.quiz_state == 0 and getattr(self, 'bromen_dialogue_state', 0) == 0 and getattr(self, 'npc_bromen_found', False) and not (getattr(self, 'key_puzzle_active', False) or getattr(self, 'emblem_puzzle_active', False)):
            bx_screen = (self.npc_bromen_x - self.camera_x) * ZOOM
            by_screen = (self.npc_bromen_y - self.camera_y) * ZOOM
            b_rect = pygame.Rect(bx_screen, by_screen, TILE_SIZE * ZOOM, TILE_SIZE * ZOOM).inflate(32, 32)
            if b_rect.collidepoint(pos):
                tot = getattr(self, 'active_station_count', len(self.quiz_stations))
                if len(self.answered_stations) >= tot:
                    if getattr(self, 'key_puzzle_solved', False) or getattr(self, 'emblem_puzzle_solved', False):
                        self.bromen_dialogue_state = 3
                    else:
                        self.bromen_dialogue_state = 2
                else:
                    self.bromen_dialogue_state = 1
                return

        # Key / Addition Puzzle clicks
        elif self.key_puzzle_active or self.emblem_puzzle_active:
            if getattr(self, 'is_map12', False):
                if getattr(self, 'addition_is_correct', False) and hasattr(self, 'addition_continue_btn_rect'):
                    if self.addition_continue_btn_rect and self.addition_continue_btn_rect.collidepoint(pos):
                        self.key_puzzle_solved = True
                        self.emblem_puzzle_solved = True
                        self.key_puzzle_active = False
                        self.emblem_puzzle_active = False
                        self.final_dialog_open_time = pygame.time.get_ticks()
                        self.raft_state = "ready_to_sail"
                        self.quiz_state = 5  # Final dialogue from Bromen
                        self.bromen_dialogue_state = 3
                        self.npc_bromen_tile_x = 29
                        self.npc_bromen_tile_y = 8
                        self.npc_bromen_x = 29 * TILE_SIZE
                        self.npc_bromen_y = 8 * TILE_SIZE
                        if 'B' in self.npc_positions_data:
                            self.npc_positions_data['B'] = [(29, 8)]
                        print("[BOAT] Addition helm puzzle solved! Bromen untethered the Lotus Raft!")
                        return
                if hasattr(self, 'addition_reset_btn_rect') and self.addition_reset_btn_rect and self.addition_reset_btn_rect.collidepoint(pos):
                    self.reset_addition_puzzle()
                    return
            else:
                if getattr(self, 'key_puzzle_all_placed', False) and hasattr(self, 'key_puzzle_continue_btn_rect'):
                    if self.key_puzzle_continue_btn_rect and self.key_puzzle_continue_btn_rect.collidepoint(pos):
                        self.key_puzzle_solved = True
                        self.emblem_puzzle_solved = True
                        self.key_puzzle_active = False
                        self.emblem_puzzle_active = False
                        self.final_dialog_open_time = pygame.time.get_ticks()
                        self.open_dungeon_doors()
                        self.quiz_state = 5
                        self.bromen_dialogue_state = 3
                        return
                if hasattr(self, 'reset_btn_rect') and self.reset_btn_rect and self.reset_btn_rect.collidepoint(pos):
                    self.init_key_puzzle()

        # Check Direct Click on Lotus Raft on Map 12 (Board or Ride)
        if getattr(self, 'is_map12', False) and self.quiz_state in [0, 6] and not getattr(self, 'raft_passenger', False) and not (self.key_puzzle_active or self.emblem_puzzle_active) and self.bromen_dialogue_state == 0:
            rx = (self.raft_x - self.camera_x) * ZOOM
            ry = (self.raft_y - self.camera_y) * ZOOM
            raft_w = int(TILE_SIZE * 2.2 * ZOOM)
            raft_h = int(TILE_SIZE * 1.8 * ZOOM)
            raft_click_rect = pygame.Rect(rx - 15, ry - 15, raft_w + 30, raft_h + 30)
            if raft_click_rect.collidepoint(pos):
                tot_st = getattr(self, 'active_station_count', len(self.quiz_stations))
                raft_unlocked = (
                    getattr(self, 'key_puzzle_solved', False)
                    or getattr(self, 'addition_puzzle_solved', False)
                    or (not getattr(self, 'npc_bromen_found', False) and (tot_st == 0 or len(self.answered_stations) >= tot_st))
                )
                if raft_unlocked:
                    if getattr(self, 'raft_state', None) in ["docked_west", "ready_to_sail"]:
                        self.raft_state = "sailing"
                        self.raft_passenger = True
                        self.player_x = self.raft_x
                        self.player_y = self.raft_y
                        print("[BOAT] Clicked Lotus Raft! Sailing eastward across canal rapids!")
                        if hasattr(self, 'sound_snap') and self.sound_snap:
                            try:
                                self.sound_snap.play()
                            except Exception:
                                pass
                        return
                    elif getattr(self, 'raft_state', None) == "docked_east":
                        self.raft_state = "sailing_west"
                        self.raft_passenger = True
                        self.player_x = self.raft_x
                        self.player_y = self.raft_y
                        print("[BOAT] Clicked Lotus Raft! Cruising back to West Pier!")
                        return

        # Check Portal click or Click-to-Move when exploring the stage
        if self.state_machine.allows_movement() and self.quiz_state in [0, 6] and not (getattr(self, 'key_puzzle_active', False) or getattr(self, 'emblem_puzzle_active', False)) and getattr(self, 'bromen_dialogue_state', 0) not in [1, 2]:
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
        dt = min(0.05, max(0.001, self.clock.tick() / 1000.0))
        self.frame_counter += 1

        self.sync_ui_state()

        if self.pause_menu.is_paused:
            return

        # If cognitive puzzle is active: world is paused & dimmed, stage timer is frozen
        if self.state_machine.is_world_paused():
            if getattr(self, 'is_map12', False):
                self.update_addition_puzzle()
            else:
                self.update_key_puzzle()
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
                self.save_quarter4_game_result()
                total_questions = getattr(self, 'active_station_count', len(self.quiz_questions))
                correct_answers = sum(1 for k, v in self.first_attempt_correct.items() if k <= total_questions and v)
                percentage = (correct_answers / float(total_questions)) * 100.0 if total_questions > 0 else 100.0
                score = int(round(percentage)) if total_questions > 0 else 100
                remediated_ids = [
                self.quiz_questions[int(k) - 1].get("id")
                for k, v in self.first_attempt_correct.items()
                if v and str(k).isdigit() and 0 <= int(k) - 1 < len(self.quiz_questions) and self.quiz_questions[int(k) - 1].get("id")
            ]
                if not getattr(self, 'completed', False):
                    self.completed = True
                    from db.save_system import mark_quarter_completed
                    mark_quarter_completed(self.main_menu, "quarter4", score=score, percentage=percentage, total_questions=total_questions, summative_num="remedial", remediated_ids=remediated_ids, correct_answers=correct_answers)
                self.victory_card.show(total_questions=total_questions, correct_first_try=correct_answers, score=score)
            return

        # Update Map 12 water particles
        if getattr(self, 'is_map12', False):
            self.update_particles()

        # 10-Minute Stage Timer (paused while Instruction Modal is open)
        _instr_open = bool(getattr(self, 'instruction_modal', None) and getattr(self.instruction_modal, 'is_visible', False))
        if not getattr(self, 'completed', False) and not self.time_up_dialog_active and not _instr_open:
            self.stage_time_remaining = max(0.0, self.stage_time_remaining - dt)
            if self.stage_time_remaining <= 60.0 and not getattr(self, 'timer_warning_played', False):
                self.timer_warning_played = True
                if hasattr(self.main_menu, 'audio_manager'):
                    self.main_menu.audio_manager.play_sfx("timer_warning")
            if self.stage_time_remaining <= 0.0:
                self.stage_time_remaining = 0.0
                self.time_up_dialog_active = True
                print("[TIME] Quarter 4 Time's Up!")

        if self.time_up_dialog_active:
            return

        if self.teleport_cooldown > 0:
            self.teleport_cooldown -= dt

        if hasattr(self, 'player_block_timer') and self.player_block_timer > 0:
            self.player_block_timer -= dt

        # Update Area Title animation elapsed time
        if self.title_active:
            self.title_elapsed += dt
            if self.title_elapsed >= self.title_duration:
                self.title_active = False

        # Update Pathfinder Visual Guide Trail
        if hasattr(self, 'path_guide'):
            self.path_guide.update(dt)

        # Update speed boost sprint timer
        if hasattr(self, 'speed_boost_timer') and self.speed_boost_timer > 0 and self.quiz_state in [0, 6] and not getattr(self, 'key_puzzle_active', False) and not getattr(self, 'emblem_puzzle_active', False) and getattr(self, 'player_block_timer', 0) <= 0:
            self.speed_boost_timer = max(0.0, self.speed_boost_timer - dt)

        # Update speed sparkles
        if hasattr(self, 'speed_sparkles') and self.speed_sparkles:
            surviving_sp = []
            for sp in self.speed_sparkles:
                sp["x"] += sp["vx"]
                sp["y"] += sp["vy"]
                sp["life"] -= dt
                if sp["life"] > 0:
                    surviving_sp.append(sp)
            self.speed_sparkles = surviving_sp

        # Update animations for all 6 Shape/Number Station NPCs
        if hasattr(self, 'station_npcs') and self.station_npcs:
            for num, data in self.station_npcs.items():
                if len(data.get("frames") or []) > 1:
                    data["anim_timer"] += 1
                    if data["anim_timer"] >= 14:
                        data["anim_timer"] = 0
                        data["anim_frame"] = (data["anim_frame"] + 1) % len(data["frames"])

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
                if hasattr(self, 'sync_ui_state'):
                    self.sync_ui_state()
            return

        # Update NPC Greeting Dialog & handle Fist Hold to start question
        if getattr(self, 'greeting_dialog', None) and self.greeting_dialog.is_visible:
            if hasattr(self, 'quiz_stations') and self.quiz_station_index in self.quiz_stations:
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

        # Proximity interaction check for any unanswered Station NPC (supports non-linear progression)
        if self.quiz_state == 0 and hasattr(self, 'quiz_stations'):
            player_center_x = self.player_x + TILE_SIZE // 2
            player_center_y = self.player_y + TILE_SIZE // 2
            for st_idx, pos in sorted(self.quiz_stations.items()):
                if st_idx in self.answered_stations:
                    continue
                npc_center_x = pos[0] * TILE_SIZE + TILE_SIZE // 2
                npc_center_y = pos[1] * TILE_SIZE + TILE_SIZE // 2
                dist = math.hypot(player_center_x - npc_center_x, player_center_y - npc_center_y)
                if dist < TILE_SIZE * 1.8:
                    if not self.greeting_dialog.is_visible and not self.instruction_modal.is_visible:
                        self.quiz_station_index = st_idx
                        self.current_question_index = st_idx - 1
                        data = self.station_npcs.get(st_idx, {})
                        guardian_id = data.get("guardian_id", st_idx)
                        script = get_station_script(self.map_name, guardian_id)
                        speaker_name = data.get("name", script.get("npc_name", f"Guardian {st_idx}"))
                        speaker_title = data.get("title", script.get("npc_title", f"Station {st_idx}"))
                        greeting_text = script.get("greeting", "Greetings, seeker of the deep!").replace("[Player Name]", self.player_name)
                        
                        sprite_frame = None
                        if data.get("frames"):
                            frames = data["frames"]
                            anim_idx = data.get("anim_frame", 0) % len(frames)
                            sprite_frame = frames[anim_idx]
                        elif data.get("image"):
                            sprite_frame = data["image"]
                            
                        self.greeting_dialog.show(speaker_name, speaker_title, greeting_text, sprite_frame=sprite_frame)
                    break

        # Map 12: Lotus Raft sailing logic
        if getattr(self, 'is_map12', False):
            tot_st = getattr(self, 'active_station_count', len(self.quiz_stations))
            raft_unlocked = (
                getattr(self, 'key_puzzle_solved', False)
                or getattr(self, 'addition_puzzle_solved', False)
                or (not getattr(self, 'npc_bromen_found', False) and (tot_st == 0 or len(self.answered_stations) >= tot_st))
            )
            if raft_unlocked and self.raft_state == "docked_west":
                self.raft_state = "ready_to_sail"
                print("[WAVE] All stations answered! Lotus Raft is untethered and ready to sail!")

            # Check if player is near the Lotus Raft when ready to sail (West Pier) - only during exploration
            if self.raft_state == "ready_to_sail" and self.quiz_state == 0:
                player_center_x = self.player_x + TILE_SIZE // 2
                player_center_y = self.player_y + TILE_SIZE // 2
                raft_center_x = self.raft_x + TILE_SIZE // 2
                raft_center_y = self.raft_y + TILE_SIZE // 2
                dist_to_raft = math.hypot(player_center_x - raft_center_x, player_center_y - raft_center_y)
                player_col = int(self.player_x // TILE_SIZE)
                player_row = int(self.player_y // TILE_SIZE)
                # Generous boarding range: anywhere on the west dock bank (cols 28-30, rows 8-10) or within 3.5 tiles
                if dist_to_raft < TILE_SIZE * 3.5 or (player_col in (28, 29, 30) and player_row in (8, 9, 10)):
                    self.raft_state = "sailing"
                    self.raft_passenger = True
                    self.player_x = self.raft_x
                    self.player_y = self.raft_y
                    print("[BOAT] Player hopped on the Lotus Raft! Sailing down the canal rapids!")
                    if hasattr(self, 'sound_snap') and self.sound_snap:
                        try:
                            self.sound_snap.play()
                        except Exception:
                            pass

            # Update sailing animation and movement (Eastward to Goal Portal)
            if self.raft_state == "sailing":
                self.raft_x += self.raft_speed * dt
                self.player_x = self.raft_x
                self.player_y = self.raft_y
                # Add wake foam behind the raft
                if random.random() < 0.65:
                    self.raft_wake_particles.append({
                        'x': self.raft_x - 12 + random.uniform(-4, 4),
                        'y': self.raft_y + 16 + random.uniform(-6, 6),
                        'vx': random.uniform(-1.2, -0.3),
                        'vy': random.uniform(-0.6, 0.6),
                        'radius': random.uniform(3, 6),
                        'life': 1.0
                    })
                # Check arrival at East Dock
                if self.raft_x >= self.raft_target_x:
                    self.raft_x = self.raft_target_x
                    self.raft_state = "docked_east"
                    self.raft_passenger = False
                    self.player_x = 37.0 * TILE_SIZE
                    self.player_y = 9.0 * TILE_SIZE
                    self.quiz_state = 6  # Unlock exit portal!
                    self.bromen_dialogue_state = 0
                    self.open_dungeon_doors()
                    self.save_quarter4_game_result()
                    self.sync_ui_state()
                    print("[WIN] Lotus Raft docked at East Pier! Entering Portal...")
                    if hasattr(self, 'sound_correct') and self.sound_correct:
                        try:
                            self.sound_correct.play()
                        except Exception:
                            pass
                    if hasattr(self.main_menu, 'audio_manager'):
                        self.main_menu.audio_manager.play_sfx("portal_transition")
                    self.warp_out_active = True
                    self.warp_out_timer = self.warp_out_duration

            # Update sailing animation and movement (Westward return if desired)
            elif self.raft_state == "sailing_west":
                self.raft_x -= self.raft_speed * dt
                self.player_x = self.raft_x
                self.player_y = self.raft_y
                if random.random() < 0.65:
                    self.raft_wake_particles.append({
                        'x': self.raft_x + 36 + random.uniform(-4, 4),
                        'y': self.raft_y + 16 + random.uniform(-6, 6),
                        'vx': random.uniform(0.3, 1.2),
                        'vy': random.uniform(-0.6, 0.6),
                        'radius': random.uniform(3, 6),
                        'life': 1.0
                    })
                if self.raft_x <= 30.0 * TILE_SIZE:
                    self.raft_x = 30.0 * TILE_SIZE
                    self.raft_state = "docked_west"
                    self.raft_passenger = False
                    self.player_x = 29.0 * TILE_SIZE
                    self.player_y = 9.0 * TILE_SIZE
                    self.bromen_dialogue_state = 0
                    self.sync_ui_state()
                    print("[BOAT] Lotus Raft returned to West Pier!")

        tot_stations = getattr(self, 'active_station_count', len(self.quiz_stations))
        if len(self.answered_stations) >= tot_stations and not self.npc_bromen_found and self.quiz_state == 0:
            self.quiz_state = 6
            self.open_dungeon_doors()
            self.save_quarter4_game_result()
            print(f"[WIN] All {tot_stations} Golden Keys collected! Exit portal unlocked!")

        # Proximity check for Bromen (Boat Guardian on Map 12, Final obstacle on other maps)
        now = pygame.time.get_ticks()
        if (self.quiz_state == 0 and 
            not (self.key_puzzle_active or self.emblem_puzzle_active) and 
            self.bromen_dialogue_state == 0 and 
            self.npc_bromen_found and 
            not self.key_puzzle_solved and
            not getattr(self, 'raft_passenger', False) and
            (not getattr(self, 'is_map12', False) or getattr(self, 'raft_state', None) == 'docked_west') and
            now >= getattr(self, 'bromen_proximity_cooldown_end', 0)):
            player_center_x = self.player_x + TILE_SIZE // 2
            player_center_y = self.player_y + TILE_SIZE // 2
            bromen_center_x = self.npc_bromen_x + TILE_SIZE // 2
            bromen_center_y = self.npc_bromen_y + TILE_SIZE // 2
            dist = math.hypot(player_center_x - bromen_center_x, player_center_y - bromen_center_y)
            if dist < TILE_SIZE * 1.5:
                if len(self.answered_stations) >= tot_stations:
                    self.bromen_dialogue_state = 2  # Ready for Key Lock Block Puzzle
                    print(f"[Bromen] All {tot_stations} stations cleared! Interacting with Bromen! state={self.bromen_dialogue_state}")
                else:
                    self.bromen_dialogue_state = 1  # Not enough stations cleared
                    print(f"[LOCKED] Bromen: Incomplete ({len(self.answered_stations)}/{tot_stations})")

        # Update Bromen animation
        if self.npc_bromen_found and self.npc_bromen_sprites:
            self.npc_bromen_anim_timer += 1
            if self.npc_bromen_anim_timer >= 14:
                self.npc_bromen_anim_timer = 0
                self.npc_bromen_anim_frame = (self.npc_bromen_anim_frame + 1) % len(self.npc_bromen_sprites)

        # Update Key Lock Box Puzzle (or Addition Puzzle on Map 12)
        if self.key_puzzle_active or self.emblem_puzzle_active:
            if getattr(self, 'is_map12', False):
                self.update_addition_puzzle()
            else:
                self.update_key_puzzle()

        self.update_player_movement()
        self.check_portal_teleport_on_hold()

        for portal in self.portals:
            portal.update_animation()

        self.update_camera()

    # ============================================================
    # UPDATE PLAYER MOVEMENT
    # ============================================================
    def update_player_movement(self):
        if not self.state_machine.allows_movement() or self.quiz_state in [1, 2, 3, 4, 5] or self.key_puzzle_active or self.emblem_puzzle_active or self.bromen_dialogue_state in [1, 2] or (hasattr(self, 'player_block_timer') and self.player_block_timer > 0) or (getattr(self, 'instruction_modal', None) and self.instruction_modal.is_visible) or (getattr(self, 'greeting_dialog', None) and self.greeting_dialog.is_visible):
            self.click_dest = None
            self.anim_frame = 0
            return

        vx, vy = 0, 0
        current_speed = 6.0 if getattr(self, 'dev_superspeed', False) or (self.main_menu and getattr(self.main_menu, 'dev_superspeed', False)) else ((SPEED * 1.5) if getattr(self, 'speed_boost_timer', 0) > 0 else SPEED)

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

        if vx != 0 or vy != 0:
            self.anim_timer += 1
            if hasattr(self, 'dust_particles') and self.anim_timer % 8 == 0:
                self.dust_particles.emit_footstep(
                    (self.player_x + TILE_SIZE // 2) * ZOOM,
                    (self.player_y + TILE_SIZE - 2) * ZOOM,
                    direction=self.player_dir,
                    speed_boost=getattr(self, 'speed_boost_timer', 0) > 0,
                    terrain_color=(180, 205, 215)
                )
            if self.anim_timer >= (8 if getattr(self, 'speed_boost_timer', 0) > 0 else 12):
                self.anim_timer = 0
                self.anim_frame = (self.anim_frame + 1) % 2
                if hasattr(self.main_menu, 'audio_manager'):
                    self.main_menu.audio_manager.play_sfx("footstep_stone")

            # Spawn celebration sparkles during speed boost sprint
            if getattr(self, 'speed_boost_timer', 0) > 0 and random.random() < 0.4:
                f_cols = [(255, 215, 0), (56, 189, 248), (34, 197, 94), (168, 85, 247), (245, 158, 11)]
                self.speed_sparkles.append({
                    "x": self.player_x + TILE_SIZE // 2 + random.randint(-8, 8),
                    "y": self.player_y + TILE_SIZE - random.randint(0, 8),
                    "vx": random.uniform(-0.5, 0.5),
                    "vy": random.uniform(-1.0, -0.2),
                    "color": random.choice(f_cols),
                    "life": 0.5,
                    "rad": random.randint(2, 4)
                })
        else:
            self.anim_frame = 0

    # ============================================================
    # DRAW TILE
    # ============================================================
    def draw_tile(self, c, world_x, world_y):
        screen_x = (world_x - self.camera_x) * ZOOM
        screen_y = (world_y - self.camera_y) * ZOOM

        margin = TILE_SIZE * ZOOM * 2
        if (-margin <= screen_x <= self.width + margin and
                -margin <= screen_y <= self.height + margin):
            scaled_size = int(TILE_SIZE * ZOOM)

            # For transparent floor props (fountains, statues, pots, pillars, braziers, chests, banners, doors), draw clean floor first
            if c in ["F", "*", "S", "C", "|", "R", "$", "H", "[", "]", "{", "}"]:
                floor_img = self.tile_images.get("G", self.fallback_tile)
                k_floor = (floor_img, scaled_size, scaled_size)
                scaled_floor = self._scaled_tile_cache.get(k_floor)
                if scaled_floor is None:
                    scaled_floor = pygame.transform.scale(floor_img, (scaled_size, scaled_size)).convert_alpha()
                    self._scaled_tile_cache[k_floor] = scaled_floor
                self.screen.blit(scaled_floor, (screen_x, screen_y))
            # For lily pads on water, draw water first
            elif c == "L":
                water_img = self.tile_images.get("W", self.fallback_tile)
                k_water = (water_img, scaled_size, scaled_size)
                scaled_water = self._scaled_tile_cache.get(k_water)
                if scaled_water is None:
                    scaled_water = pygame.transform.scale(water_img, (scaled_size, scaled_size)).convert_alpha()
                    self._scaled_tile_cache[k_water] = scaled_water
                self.screen.blit(scaled_water, (screen_x, screen_y))

            image = self.tile_images.get(c, self.fallback_tile)

            # ONLY the door tiles are stretched (2 blocks in length, 1 block in width/thickness)
            if c == "[":
                # Left closed door: 2 blocks horizontally, 1 block vertically
                k = (image, scaled_size * 2, scaled_size)
                scaled_image = self._scaled_tile_cache.get(k)
                if scaled_image is None:
                    scaled_image = pygame.transform.scale(image, (scaled_size * 2, scaled_size)).convert_alpha()
                    self._scaled_tile_cache[k] = scaled_image
                self.screen.blit(scaled_image, (screen_x, screen_y))
            elif c == "]":
                # Right closed door: 2 blocks horizontally, 1 block vertically, anchored on right wall
                k = (image, scaled_size * 2, scaled_size)
                scaled_image = self._scaled_tile_cache.get(k)
                if scaled_image is None:
                    scaled_image = pygame.transform.scale(image, (scaled_size * 2, scaled_size)).convert_alpha()
                    self._scaled_tile_cache[k] = scaled_image
                self.screen.blit(scaled_image, (screen_x - scaled_size, screen_y))
            elif c == "{":
                # Left open door: 1 block horizontally, 2 blocks vertically along left wall
                k = (image, scaled_size, scaled_size * 2)
                scaled_image = self._scaled_tile_cache.get(k)
                if scaled_image is None:
                    scaled_image = pygame.transform.scale(image, (scaled_size, scaled_size * 2)).convert_alpha()
                    self._scaled_tile_cache[k] = scaled_image
                self.screen.blit(scaled_image, (screen_x, screen_y - scaled_size))
            elif c == "}":
                # Right open door: 1 block horizontally, 2 blocks vertically along right wall
                k = (image, scaled_size, scaled_size * 2)
                scaled_image = self._scaled_tile_cache.get(k)
                if scaled_image is None:
                    scaled_image = pygame.transform.scale(image, (scaled_size, scaled_size * 2)).convert_alpha()
                    self._scaled_tile_cache[k] = scaled_image
                self.screen.blit(scaled_image, (screen_x, screen_y - scaled_size))
            else:
                # ALL other standard tiles are strictly 1 block x 1 block
                scaled_image = self._scaled_tile_cache.get(image)
                if scaled_image is None:
                    scaled_image = pygame.transform.scale(image, (scaled_size, scaled_size)).convert_alpha()
                    self._scaled_tile_cache[image] = scaled_image
                self.screen.blit(scaled_image, (screen_x, screen_y))

            # Stardew Valley animated wave glints on water tiles
            if c in ['W', 'L']:
                if not hasattr(self, '_water_shimmer_surf') or self._water_shimmer_surf is None:
                    self._water_shimmer_surf = pygame.Surface((scaled_size, scaled_size), pygame.SRCALPHA)
                    self._water_shimmer_surf.fill((180, 230, 255, 16))
                self.screen.blit(self._water_shimmer_surf, (screen_x, screen_y))

            # Temple Aqua Brazier Pulsing Glow (reusing pre-allocated glow surface)
            if c == 'R':
                dim = scaled_size * 2
                if not hasattr(self, '_brazier_glow_surf') or self._brazier_glow_surf.get_size() != (dim, dim):
                    self._brazier_glow_surf = pygame.Surface((dim, dim), pygame.SRCALPHA)
                glow = self._brazier_glow_surf
                glow.fill((0, 0, 0, 0))
                pulse = 0.5 + 0.5 * math.sin(self.frame_counter * 0.1)
                glow_alpha = int(25 + 15 * pulse)
                pygame.draw.circle(glow, (0, 230, 255, glow_alpha), (scaled_size, scaled_size), int(scaled_size * 0.85))
                pygame.draw.circle(glow, (200, 255, 255, int(glow_alpha * 0.6)), (scaled_size, scaled_size), int(scaled_size * 0.45))
                self.screen.blit(glow, (screen_x - scaled_size // 2, screen_y - scaled_size // 2))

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
                scaled_sprite = pygame.transform.scale(sprite, (scaled_size, scaled_size))
                if pygame.display.get_surface() is not None:
                    scaled_sprite = scaled_sprite.convert_alpha()
                self._scaled_sprite_cache[sprite] = scaled_sprite
            self.screen.blit(scaled_sprite, (screen_x, screen_y))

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
                    scaled_sprite = scaled_sprite.convert_alpha()
                self._scaled_sprite_cache[sprite] = scaled_sprite
            self.screen.blit(scaled_sprite, (screen_x, screen_y))


    def update_particles(self):
        tot_st = getattr(self, 'active_station_count', len(self.quiz_stations))
        fountains_active = (len(self.answered_stations) >= tot_st) if tot_st > 0 else getattr(self, 'key_puzzle_solved', False)
        if fountains_active and random.random() < 0.45:
            for fx, fy in [(22, 8), (22, 10)]:
                world_fx = fx * TILE_SIZE + TILE_SIZE // 2
                world_fy = fy * TILE_SIZE + TILE_SIZE // 2
                for _ in range(2):
                    self.water_particles.append({
                        'x': world_fx + random.uniform(-10, 10),
                        'y': world_fy - random.uniform(2, 6),
                        'vx': random.uniform(-1.5, 1.5),
                        'vy': random.uniform(-3.8, -1.8),
                        'color': random.choice([(56, 189, 248), (147, 197, 253), (255, 255, 255), (250, 204, 21)]),
                        'radius': random.uniform(2, 4),
                        'life': 1.0
                    })

        # Update existing particles
        alive_particles = []
        for p in self.water_particles:
            p['x'] += p['vx']
            p['y'] += p['vy']
            p['vy'] += 0.12  # Gravity
            p['life'] -= 0.025
            if p['life'] > 0:
                alive_particles.append(p)
        self.water_particles = alive_particles

        # Update raft wake foam particles
        alive_wake = []
        for p in getattr(self, 'raft_wake_particles', []):
            p['x'] += p['vx']
            p['y'] += p['vy']
            p['life'] -= 0.03
            if p['life'] > 0:
                alive_wake.append(p)
        self.raft_wake_particles = alive_wake

    def draw_canal_rapids(self):
        if not getattr(self, 'is_map12', False):
            return

        answered = len(self.answered_stations)
        flow_speed = 1.0 + (answered * 0.4)

        # Draw water rapids across the canal flume on row 9, cols 30 to 35
        for col in range(30, 36):
            sx = (col * TILE_SIZE - self.camera_x) * ZOOM
            sy = (9 * TILE_SIZE - self.camera_y) * ZOOM
            if not (-TILE_SIZE <= sx <= self.width + TILE_SIZE and -TILE_SIZE <= sy <= self.height + TILE_SIZE):
                continue

            streak_offset = (self.frame_counter * flow_speed * 1.5 + col * 12) % (TILE_SIZE * ZOOM)
            y_offset = (math.sin(self.frame_counter * 0.1 + col) + 1) * (TILE_SIZE * ZOOM * 0.35)

            line_len = int(14 * ZOOM)
            streak_x = sx + streak_offset
            streak_y = sy + y_offset

            alpha = min(180, 40 + answered * 22)
            s_h = max(2, int(2 * ZOOM))
            streak_surf = self._canal_streak_cache.get((line_len, s_h, alpha))
            if streak_surf is None:
                streak_surf = pygame.Surface((line_len, s_h), pygame.SRCALPHA)
                streak_surf.fill((255, 255, 255, alpha))
                if pygame.display.get_surface() is not None:
                    streak_surf = streak_surf.convert_alpha()
                self._canal_streak_cache[(line_len, s_h, alpha)] = streak_surf
            self.screen.blit(streak_surf, (streak_x - line_len // 2, streak_y))

            tot_st = getattr(self, 'active_station_count', len(self.quiz_stations))
            if (tot_st > 0 and answered >= tot_st) or (tot_st == 0 and getattr(self, 'key_puzzle_solved', False)):
                sparkle_pulse = (math.sin(self.frame_counter * 0.15 + col * 2) + 1) * 0.5
                if sparkle_pulse > 0.6:
                    sp_r = max(1, int(2 * ZOOM))
                    pygame.draw.circle(self.screen, (255, 255, 255), (int(sx + 16 * ZOOM), int(sy + 12 * ZOOM)), sp_r)

    def draw_lotus_raft(self):
        if not getattr(self, 'is_map12', False):
            return

        rx = (self.raft_x - self.camera_x) * ZOOM
        ry = (self.raft_y - self.camera_y) * ZOOM

        if not (-80 <= rx <= self.width + 80 and -80 <= ry <= self.height + 80):
            return

        bob = math.sin(self.frame_counter * 0.12) * (3 * ZOOM)
        draw_y = ry + bob

        # 1. Trailing wake particles (reusing pre-allocated scratch surface cache)
        wake_cache = getattr(self, '_wake_surf_cache', None)
        if wake_cache is None:
            wake_cache = {}
            self._wake_surf_cache = wake_cache
        for p in getattr(self, 'raft_wake_particles', []):
            px = (p['x'] - self.camera_x) * ZOOM
            py = (p['y'] - self.camera_y) * ZOOM
            if 0 <= px <= self.width and 0 <= py <= self.height:
                alpha = int(200 * p['life'])
                pr = max(1, int(p['radius'] * ZOOM))
                w_dim = pr * 2 + 4
                wake_s = wake_cache.get(w_dim)
                if wake_s is None:
                    wake_s = pygame.Surface((w_dim, w_dim), pygame.SRCALPHA)
                    if pygame.display.get_surface() is not None:
                        try:
                            wake_s = wake_s.convert_alpha()
                        except Exception:
                            pass
                    wake_cache[w_dim] = wake_s
                else:
                    wake_s.fill((0, 0, 0, 0))
                pygame.draw.circle(wake_s, (255, 255, 255, alpha), (pr + 2, pr + 2), pr)
                pygame.draw.circle(wake_s, (147, 197, 253, alpha // 2), (pr + 2, pr + 2), pr + 1, 1)
                self.screen.blit(wake_s, (px - pr - 2, py - pr - 2))

        # 2. Water ripples around the hull (reusing pre-allocated max-bounds surface)
        hull_w = int(38 * ZOOM)
        hull_h = int(24 * ZOOM)
        cx = rx + (TILE_SIZE * ZOOM) // 2
        cy = draw_y + (TILE_SIZE * ZOOM) // 2

        ripple_w = hull_w + int((math.sin(self.frame_counter * 0.08) + 1) * 4 * ZOOM)
        ripple_h = hull_h + int((math.sin(self.frame_counter * 0.08) + 1) * 2 * ZOOM)
        max_rw = hull_w + int(10 * ZOOM) + 6
        max_rh = hull_h + int(6 * ZOOM) + 6
        ripple_surf = getattr(self, '_raft_ripple_surf', None)
        if ripple_surf is None or ripple_surf.get_size() != (max_rw, max_rh):
            ripple_surf = pygame.Surface((max_rw, max_rh), pygame.SRCALPHA)
            if pygame.display.get_surface() is not None:
                try:
                    ripple_surf = ripple_surf.convert_alpha()
                except Exception:
                    pass
            self._raft_ripple_surf = ripple_surf
        else:
            ripple_surf.fill((0, 0, 0, 0))
        rx_off = (max_rw - ripple_w) // 2
        ry_off = (max_rh - ripple_h) // 2
        pygame.draw.ellipse(ripple_surf, (255, 255, 255, 60), (rx_off, ry_off, ripple_w, ripple_h), 2)
        self.screen.blit(ripple_surf, (cx - max_rw // 2, cy - max_rh // 2))

        # 3. Raft Wooden Hull
        raft_rect = pygame.Rect(cx - hull_w // 2, cy - hull_h // 2, hull_w, hull_h)
        shadow_rect = pygame.Rect(cx - hull_w // 2, cy - hull_h // 2 + int(3 * ZOOM), hull_w, hull_h)
        pygame.draw.rect(self.screen, (15, 23, 42, 160), shadow_rect, border_radius=int(6 * ZOOM))

        pygame.draw.rect(self.screen, (146, 64, 14), raft_rect, border_radius=int(6 * ZOOM))
        inner_rect = pygame.Rect(raft_rect.x + int(2 * ZOOM), raft_rect.y + int(2 * ZOOM),
                                 raft_rect.w - int(4 * ZOOM), raft_rect.h - int(4 * ZOOM))
        pygame.draw.rect(self.screen, (180, 83, 9), inner_rect, border_radius=int(4 * ZOOM))
        pygame.draw.rect(self.screen, (250, 204, 21), raft_rect, max(1, int(2 * ZOOM)), border_radius=int(6 * ZOOM))

        # 4. Lotus Flower Crest / Prow
        lotus_r = int(7 * ZOOM)
        pygame.draw.circle(self.screen, (244, 114, 182), (int(cx + hull_w // 2 - 4 * ZOOM), int(cy)), lotus_r)
        pygame.draw.circle(self.screen, (253, 224, 71), (int(cx + hull_w // 2 - 4 * ZOOM), int(cy)), int(lotus_r * 0.45))

        # 5. Lantern on Bow
        lantern_x = int(cx + hull_w // 2 - 2 * ZOOM)
        lantern_y = int(cy - 6 * ZOOM)
        glow_r = int(12 * ZOOM)
        if self._raft_glow_surf is None:
            gs = pygame.Surface((glow_r * 2, glow_r * 2), pygame.SRCALPHA)
            pygame.draw.circle(gs, (253, 224, 71, 75), (glow_r, glow_r), glow_r)
            if pygame.display.get_surface() is not None:
                gs = gs.convert_alpha()
            self._raft_glow_surf = gs
        self.screen.blit(self._raft_glow_surf, (lantern_x - glow_r, lantern_y - glow_r))
        pygame.draw.circle(self.screen, (255, 255, 255), (lantern_x, lantern_y), max(1, int(2 * ZOOM)))

        # 6. Boarding Banner Pill when ready to sail / stations cleared
        tot_st = getattr(self, 'active_station_count', len(self.quiz_stations))
        is_ready = (self.raft_state == "ready_to_sail") or (tot_st > 0 and len(self.answered_stations) >= tot_st and self.raft_state == "docked_west")
        if is_ready:
            b_surf = self._raft_banner_cache.get("ready")
            if b_surf is None:
                prompt_font = get_font("Comic Sans MS", int(11 * ZOOM), bold=True)
                p_surf = prompt_font.render("[CLICK / WALK HERE] RIDE PLATFORM >>", True, (15, 23, 42))
                pw, ph = p_surf.get_width() + 16, p_surf.get_height() + 8
                b_surf = pygame.Surface((pw, ph), pygame.SRCALPHA)
                b_surf.fill((250, 204, 21, 240))
                pygame.draw.rect(b_surf, (255, 255, 255), (0, 0, pw, ph), 2, border_radius=8)
                b_surf.blit(p_surf, (8, 4))
                if pygame.display.get_surface() is not None:
                    b_surf = b_surf.convert_alpha()
                self._raft_banner_cache["ready"] = b_surf
            pw, ph = b_surf.get_size()
            prompt_y = cy - hull_h // 2 - ph - int(8 * ZOOM) + int(math.sin(self.frame_counter * 0.15) * 3 * ZOOM)
            self.screen.blit(b_surf, (cx - pw // 2, prompt_y))
        elif self.raft_state == "docked_east":
            b_surf = self._raft_banner_cache.get("east")
            if b_surf is None:
                prompt_font = get_font("Comic Sans MS", int(10 * ZOOM), bold=True)
                p_surf = prompt_font.render("PORTAL UNLOCKED! WALK EAST >>", True, (255, 255, 255))
                pw, ph = p_surf.get_width() + 14, p_surf.get_height() + 8
                b_surf = pygame.Surface((pw, ph), pygame.SRCALPHA)
                b_surf.fill((16, 185, 129, 230))
                pygame.draw.rect(b_surf, (255, 255, 255), (0, 0, pw, ph), 2, border_radius=8)
                b_surf.blit(p_surf, (7, 4))
                if pygame.display.get_surface() is not None:
                    b_surf = b_surf.convert_alpha()
                self._raft_banner_cache["east"] = b_surf
            pw, ph = b_surf.get_size()
            prompt_y = cy - hull_h // 2 - ph - int(8 * ZOOM) + int(math.sin(self.frame_counter * 0.15) * 3 * ZOOM)
            self.screen.blit(b_surf, (cx - pw // 2, prompt_y))

    def draw_water_particles(self):
        if not getattr(self, 'is_map12', False):
            return
        for p in getattr(self, 'water_particles', []):
            sx = (p['x'] - self.camera_x) * ZOOM
            sy = (p['y'] - self.camera_y) * ZOOM
            if 0 <= sx <= self.width and 0 <= sy <= self.height:
                pr = max(1, int(p['radius'] * ZOOM))
                pygame.draw.circle(self.screen, p['color'], (int(sx), int(sy)), pr)

    # ============================================================
    # DRAW PLAYER
    # ============================================================
    def draw_player(self):
        screen_x = (self.player_x - self.camera_x) * ZOOM
        screen_y = (self.player_y - self.camera_y) * ZOOM

        if getattr(self, 'raft_passenger', False):
            bob = math.sin(self.frame_counter * 0.12) * (3 * ZOOM)
            screen_y += bob

        # Draw footstep dust beneath player feet (when not on raft)
        if hasattr(self, 'dust_particles') and not getattr(self, 'raft_passenger', False):
            self.dust_particles.draw(self.screen, camera_offset=(self.camera_x * ZOOM, self.camera_y * ZOOM))

        if (-TILE_SIZE * ZOOM <= screen_x <= self.width + TILE_SIZE * ZOOM and
                -TILE_SIZE * ZOOM <= screen_y <= self.height + TILE_SIZE * ZOOM):
            sprite = self.player_sprites[self.player_dir][self.anim_frame]
            scaled_size = int(TILE_SIZE * ZOOM)
            scaled_sprite = self._scaled_sprite_cache.get(sprite)
            if scaled_sprite is None:
                scaled_sprite = pygame.transform.scale(sprite, (scaled_size, scaled_size))
                if pygame.display.get_surface() is not None:
                    scaled_sprite = scaled_sprite.convert_alpha()
                self._scaled_sprite_cache[sprite] = scaled_sprite
            self.screen.blit(scaled_sprite, (screen_x, screen_y))

    # ============================================================
    # DRAW
    # ============================================================
    def _ensure_q4_puzzle_dim(self):
        if getattr(self, '_q4_puzzle_dim_surf', None) is None or self._q4_puzzle_dim_surf.get_size() != (self.width, self.height):
            s = pygame.Surface((self.width, self.height))
            s.fill((0, 0, 0))
            if pygame.display.get_surface() is not None:
                try:
                    s = s.convert()
                except Exception:
                    pass
            s.set_alpha(190)
            self._q4_puzzle_dim_surf = s
        return self._q4_puzzle_dim_surf

    def _draw_q4_post_puzzle_overlays(self):
        # Draw Area Title Animation (zero-copy composite wave)
        if self.title_active:
            draw_composite_title_wave(
                self.screen,
                self.title_letters,
                self.title_total_width,
                self.title_spacing,
                self.pixel_font_size,
                self.title_elapsed,
            )

        # Draw Golden Key award animation (flies down to Objectives HUD)
        self.draw_key_award_animation()

        # Draw 10-Minute Stage Timer HUD
        self.draw_stage_timer_hud()

        # Draw Time's Up modal dialog if timer expired
        if self.time_up_dialog_active:
            self.draw_time_up_dialog()

        # Draw smooth seamless warp-out transition overlay
        if self.warp_out_active:
            progress = max(0.0, min(1.0, 1.0 - (self.warp_out_timer / self.warp_out_duration)))
            if not hasattr(self, '_warp_overlay_surf') or self._warp_overlay_surf.get_size() != (self.width, self.height):
                self._warp_overlay_surf = pygame.Surface((self.width, self.height), pygame.SRCALPHA)
            self._warp_overlay_surf.fill((186, 230, 253, int(progress * 255)))
            center = (self.width // 2, self.height // 2)
            max_r = int(math.hypot(self.width, self.height) / 2)
            r = int(progress * max_r)
            if r > 0:
                pygame.draw.circle(self._warp_overlay_surf, (56, 189, 248, int((1.0 - progress) * 230)), center, r, max(3, int(10 * ZOOM)))
                pygame.draw.circle(self._warp_overlay_surf, (255, 255, 255, int((1.0 - progress) * 200)), center, max(1, r - 8), max(2, int(4 * ZOOM)))
            self.screen.blit(self._warp_overlay_surf, (0, 0))

        # In-Game Universal Pause Button (always accessible)
        self.pause_menu.draw_button(self.cursor_pos)

        # Draw Celebration Particles
        if hasattr(self, 'celebration_particles'):
            self.celebration_particles.draw(self.screen)

        # Draw 3-Star Victory Report Card Modal
        if hasattr(self, 'victory_card') and self.victory_card.active:
            self.victory_card.draw(self.cursor_pos)

        # Draw Greeting Dialog overlay
        if getattr(self, 'greeting_dialog', None):
            self.greeting_dialog.draw(self.cursor_pos)

        # Draw Instruction Modal overlay
        if getattr(self, 'instruction_modal', None):
            self.instruction_modal.draw(self.cursor_pos)

        # Draw floating warning bubble if active (suppressed during puzzle/quiz modals to prevent header overlap)
        _suppress_warn = (
            self.key_puzzle_active
            or getattr(self, 'emblem_puzzle_active', False)
            or self.quiz_state not in (0, 6)
            or self.bromen_dialogue_state in (1, 2)
            or self.time_up_dialog_active
            or self.pause_menu.is_paused
        )
        if not _suppress_warn and getattr(self, 'water_warning_message', None) and pygame.time.get_ticks() - getattr(self, 'water_warning_timer', 0) < 3500:
            bw_font = self.get_ui_font(18, bold=True)
            txt_surf = bw_font.render(self.water_warning_message, True, (255, 255, 255))
            pad_x, pad_y = 24, 12
            bw = txt_surf.get_width() + pad_x * 2
            bh = txt_surf.get_height() + pad_y * 2
            bx = (self.width - bw) // 2
            by = 70
            bubble_rect = pygame.Rect(bx, by, bw, bh)
            bg_s = self._warn_bg_cache.get((bw, bh))
            if bg_s is None:
                bg_s = pygame.Surface((bw, bh), pygame.SRCALPHA)
                bg_s.fill((15, 23, 42, 230))
                if pygame.display.get_surface() is not None:
                    bg_s = bg_s.convert_alpha()
                self._warn_bg_cache[(bw, bh)] = bg_s
            self.screen.blit(bg_s, (bx, by))
            pygame.draw.rect(self.screen, (245, 158, 11), bubble_rect, 2, border_radius=12)
            self.screen.blit(txt_surf, (bx + pad_x, by + pad_y))

        # In-Game Universal Pause Modal (strictly topmost overlay)
        if self.pause_menu.is_paused:
            self.pause_menu.draw_modal(self.cursor_pos)

    def draw(self):
        is_puzzle = (
            self.quiz_state not in (1, 2, 3, 4, 5)
            and self.bromen_dialogue_state not in (1, 2)
            and bool(self.key_puzzle_active or getattr(self, 'emblem_puzzle_active', False))
        )
        if not is_puzzle:
            self._puzzle_backdrop_surf = None
        elif getattr(self, '_puzzle_backdrop_surf', None) is not None and self._puzzle_backdrop_surf.get_size() == (self.width, self.height):
            self.screen.blit(self._puzzle_backdrop_surf, (0, 0))
            if getattr(self, 'is_map12', False):
                self.draw_addition_puzzle(skip_dim=True)
            else:
                self.draw_key_puzzle(skip_dim=True)
            self._draw_q4_post_puzzle_overlays()
            return

        self.screen.fill((0, 0, 0))

        cam_px = int(self.camera_x * ZOOM)
        cam_py = int(self.camera_y * ZOOM)
        dest_x = max(0, -cam_px)
        dest_y = max(0, -cam_py)
        src_x = max(0, cam_px)
        src_y = max(0, cam_py)
        src_w = max(0, self.width - dest_x)
        src_h = max(0, self.height - dest_y)
        view_rect = pygame.Rect(src_x, src_y, src_w, src_h)

        # Pass 1: Draw pre-rendered dungeon floor & doors in a single C-level blit (ALWAYS IN THE BACK)
        if getattr(self, '_bg_map_surface', None) is not None and src_w > 0 and src_h > 0:
            self.screen.blit(self._bg_map_surface, (dest_x, dest_y), view_rect)

        # Pass 2: Draw pre-rendered tree & pillar tiles in a single C-level blit (ALWAYS IN THE BACK)
        if getattr(self, '_fg_trees_surface', None) is not None and src_w > 0 and src_h > 0:
            self.screen.blit(self._fg_trees_surface, (dest_x, dest_y), view_rect)

        # Draw pulsing glow on visible aqua braziers using pre-rendered frames
        if getattr(self, '_brazier_positions', None) and getattr(self, '_brazier_glow_frames', None):
            glow = self._brazier_glow_frames[(self.frame_counter // 4) % len(self._brazier_glow_frames)]
            scaled_sz = int(TILE_SIZE * ZOOM)
            half_sz = scaled_sz // 2
            for bcol, brow in self._brazier_positions:
                bx = int((bcol * TILE_SIZE - self.camera_x) * ZOOM)
                by = int((brow * TILE_SIZE - self.camera_y) * ZOOM)
                if -scaled_sz <= bx <= self.width + scaled_sz and -scaled_sz <= by <= self.height + scaled_sz:
                    self.screen.blit(glow, (bx - half_sz, by - half_sz))

        # Draw Map 12 Canal Water Rapids
        self.draw_canal_rapids()

        # Draw Station Pedestal Rings on the ground
        if hasattr(self, 'quiz_stations'):
            for num, pos in self.quiz_stations.items():
                is_answered = num in self.answered_stations

                cx = (pos[0] * TILE_SIZE + TILE_SIZE // 2 - self.camera_x) * ZOOM
                cy = (pos[1] * TILE_SIZE + TILE_SIZE // 2 - self.camera_y) * ZOOM

                if -60 <= cx <= self.width + 60 and -60 <= cy <= self.height + 60:
                    base_r = int((TILE_SIZE // 2 + 5) * ZOOM)
                    if is_answered:
                        ring_key = ("ans", base_r)
                    elif num == self.quiz_station_index and self.quiz_state == 0:
                        pulse = int(math.sin(self.frame_counter * 0.12) * 3)
                        ring_key = ("act", base_r, pulse)
                    else:
                        ring_key = ("idle", base_r)
                    ring_surf = self._ring_surf_cache.get(ring_key)
                    if ring_surf is None:
                        ring_surf = pygame.Surface((base_r * 2 + 12, base_r * 2 + 12), pygame.SRCALPHA)
                        center_pt = (base_r + 6, base_r + 6)
                        if ring_key[0] == "ans":
                            pygame.draw.circle(ring_surf, (56, 232, 198, 90), center_pt, base_r, 3)
                            pygame.draw.circle(ring_surf, (56, 232, 198, 40), center_pt, base_r - 4)
                        elif ring_key[0] == "act":
                            r = base_r + ring_key[2]
                            pygame.draw.circle(ring_surf, (255, 215, 0, 160), center_pt, r, 3)
                            pygame.draw.circle(ring_surf, (0, 240, 255, 70), center_pt, max(1, r - 5))
                        else:
                            pygame.draw.circle(ring_surf, (100, 116, 139, 60), center_pt, base_r, 1)
                        if pygame.display.get_surface() is not None:
                            ring_surf = ring_surf.convert_alpha()
                        self._ring_surf_cache[ring_key] = ring_surf
                    self.screen.blit(ring_surf, (cx - base_r - 6, cy - base_r - 6))

        # Draw Lotus Raft before drawing the player (so player stands on deck)
        self.draw_lotus_raft()

        # Only draw portals when quiz is complete
        if self.quiz_state == 6:
            for portal in self.portals:
                portal.draw(self.screen, self.camera_x, self.camera_y, ZOOM, self.width, self.height)

        # Draw Hierarchy Pathfinder Visual Guide Trail
        if hasattr(self, 'path_guide'):
            self.path_guide.draw()

        # Pass 3: Character & NPC Bodies + Ground Pedestals
        if hasattr(self, 'quiz_stations') and hasattr(self, 'station_npcs'):
            for num, pos in self.quiz_stations.items():
                is_answered = num in self.answered_stations

                if num in self.station_npcs:
                    data = self.station_npcs[num]
                    frame = data["frames"][data["anim_frame"]]
                    cx = (pos[0] * TILE_SIZE + TILE_SIZE // 2 - self.camera_x) * ZOOM
                    cy = (pos[1] * TILE_SIZE + TILE_SIZE - self.camera_y) * ZOOM
                    is_active = (num == self.quiz_station_index and self.quiz_state == 0 and not is_answered)

                    # Ground pedestal & contact shadow
                    is_first_correct = self.first_attempt_correct.get(num, True)
                    if is_answered:
                        ped_color = (34, 197, 94) if is_first_correct else (239, 68, 68)
                    else:
                        ped_color = (56, 189, 248)
                    draw_npc_ground_pedestal(
                        self.screen, cx, cy,
                        rx=int(16 * ZOOM), ry=int(8 * ZOOM),
                        is_active=is_active,
                        color=ped_color,
                        pulse_phase=self.frame_counter * 0.12
                    )

                    # Shimmering water pedestal aura under currently active water guardian
                    if is_active:
                        aura_w = int(TILE_SIZE * ZOOM * 1.3)
                        aura_h = int(TILE_SIZE * ZOOM * 0.6)
                        pulse_step = int((math.sin(self.frame_counter * 0.1 + num) * 0.25 + 0.75) * 8)
                        g_color = self.valve_colors[num - 1] if hasattr(self, 'valve_colors') and 1 <= num <= len(self.valve_colors) else (56, 189, 248)
                        aura_key = (g_color, pulse_step)
                        aura_surf = self._station_aura_cache.get(aura_key)
                        if aura_surf is None:
                            pulse_v = pulse_step / 8.0
                            aura_surf = pygame.Surface((aura_w, aura_h), pygame.SRCALPHA)
                            pygame.draw.ellipse(aura_surf, (*g_color, int(45 * pulse_v)), (0, 0, aura_w, aura_h))
                            pygame.draw.ellipse(aura_surf, (255, 255, 255, int(70 * pulse_v)), (aura_w // 4, aura_h // 4, aura_w // 2, aura_h // 2))
                            if pygame.display.get_surface() is not None:
                                aura_surf = aura_surf.convert_alpha()
                            self._station_aura_cache[aura_key] = aura_surf
                        ax = int((pos[0] * TILE_SIZE - self.camera_x) * ZOOM + (TILE_SIZE * ZOOM - aura_w) / 2)
                        ay = int((pos[1] * TILE_SIZE - self.camera_y) * ZOOM + TILE_SIZE * ZOOM * 0.65)
                        self.screen.blit(aura_surf, (ax, ay))

                    self.draw_npc_static(pos[0] * TILE_SIZE, pos[1] * TILE_SIZE, frame)

        # Draw Bromen
        if self.npc_bromen_found and self.npc_bromen_sprites:
            frame = self.npc_bromen_sprites[self.npc_bromen_anim_frame]
            b_cx = (self.npc_bromen_x + TILE_SIZE // 2 - self.camera_x) * ZOOM
            b_cy = (self.npc_bromen_y + TILE_SIZE - self.camera_y) * ZOOM
            is_b_active = not getattr(self, 'bromen_puzzle_solved', False)
            draw_npc_ground_pedestal(self.screen, b_cx, b_cy, rx=int(16 * ZOOM), ry=int(8 * ZOOM), is_active=is_b_active, color=(20, 184, 166), pulse_phase=self.frame_counter * 0.12)
            self.draw_npc_static(self.npc_bromen_x, self.npc_bromen_y, frame)

        self.draw_player()

        # Pass 4: Floating Graphics, Overhead Badges & Beacon Checkmarks (ALWAYS ON TOP)
        if hasattr(self, 'quiz_stations') and hasattr(self, 'station_npcs'):
            for num, pos in self.quiz_stations.items():
                is_answered = num in self.answered_stations

                if num in self.station_npcs:
                    data = self.station_npcs[num]
                    cx = (pos[0] * TILE_SIZE + TILE_SIZE // 2 - self.camera_x) * ZOOM
                    top_y = (pos[1] * TILE_SIZE - self.camera_y) * ZOOM
                    is_active = (num == self.quiz_station_index and self.quiz_state == 0 and not is_answered)
                    is_first_correct = self.first_attempt_correct.get(num, True)

                    if is_answered:
                        if is_first_correct:
                            draw_beacon_marker(self.screen, cx, top_y, color=(34, 197, 94), beacon_type="check", offset_y=int(-30 * ZOOM))
                        else:
                            draw_beacon_marker(self.screen, cx, top_y, color=(239, 68, 68), beacon_type="cross", offset_y=int(-30 * ZOOM))
                    else:
                        # Every single unanswered station NPC displays a floating question mark (no names overhead)
                        q_col = (56, 189, 248) if is_active else (251, 191, 36)
                        draw_beacon_marker(self.screen, cx, top_y, color=q_col, beacon_type="question", offset_y=int(-32 * ZOOM))

        if self.npc_bromen_found and self.npc_bromen_sprites:
            b_cx = (self.npc_bromen_x + TILE_SIZE // 2 - self.camera_x) * ZOOM
            b_top = (self.npc_bromen_y - self.camera_y) * ZOOM
            is_b_active = not getattr(self, 'bromen_puzzle_solved', False)
            if is_b_active:
                draw_beacon_marker(self.screen, b_cx, b_top, color=(20, 184, 166), beacon_type="exclamation", offset_y=int(-35 * ZOOM))

        # Draw Click-to-Move Target Beacon
        if getattr(self, 'click_dest', None) is not None:
            cd_screen_x = int((self.click_dest[0] - self.camera_x + TILE_SIZE // 2) * ZOOM)
            cd_screen_y = int((self.click_dest[1] - self.camera_y + TILE_SIZE // 2) * ZOOM)
            pulse = math.sin(self.frame_counter * 0.2) * 3 + 8
            pygame.draw.circle(self.screen, (56, 189, 248), (cd_screen_x, cd_screen_y), int(pulse), 2)
            pygame.draw.circle(self.screen, (255, 255, 255), (cd_screen_x, cd_screen_y), 3)

        self.draw_water_particles()

        # Draw speed boost sprint sparkles
        if hasattr(self, 'speed_sparkles'):
            for sp in self.speed_sparkles:
                sx = (sp["x"] - self.camera_x) * ZOOM
                sy = (sp["y"] - self.camera_y) * ZOOM
                if 0 <= sx <= self.width and 0 <= sy <= self.height:
                    life_pct = max(0.0, min(1.0, sp.get("life", 0.5) / 0.5))
                    r = max(1, int(sp.get("rad", 3) * life_pct))
                    pygame.draw.circle(self.screen, sp.get("color", (255, 215, 0)), (int(sx), int(sy)), r)

        # Draw Active Objective NPC Indicator and Off-Screen Compass Pointer
        self.draw_offscreen_compass_pointer()

        # Draw exploration HUD before modal/puzzle dim so modals sit cleanly on top
        self.draw_ui()

        # Draw quiz dialog overlays
        if self.quiz_state == 1:
            self.draw_quiz_dialog()
        elif self.quiz_state == 2:
            self.draw_wrong_dialog()
        elif self.quiz_state == 3:
            self.draw_correct_dialog()
        elif self.quiz_state == 4:
            self.draw_out_of_tries_dialog()
        elif self.quiz_state == 5:
            self.draw_final_dialog()

        # Draw Bromen proximity dialogue
        if self.bromen_dialogue_state in [1, 2]:
            self.draw_bromen_dialog()

        # Draw Key Lock Box Puzzle overlay (or Addition Puzzle on Map 12)
        if self.key_puzzle_active or self.emblem_puzzle_active:
            self.screen.blit(self._ensure_q4_puzzle_dim(), (0, 0))
            snap = self.screen.copy()
            if pygame.display.get_surface() is not None:
                try:
                    snap = snap.convert()
                except Exception:
                    pass
            self._puzzle_backdrop_surf = snap
            if getattr(self, 'is_map12', False):
                self.draw_addition_puzzle(skip_dim=True)
            else:
                self.draw_key_puzzle(skip_dim=True)

        self._draw_q4_post_puzzle_overlays()

    def show_bridge_warning(self, msg):
        self.water_warning_message = msg
        self.water_warning_timer = pygame.time.get_ticks()

    def draw_character_completion_status_hud(self):
        """Draws character question completion status card at top-left of the game interface."""
        if not self.is_quiz_map:
            return

        tot_st = getattr(self, 'active_station_count', len(self.quiz_stations))
        completed = min(tot_st, len(self.answered_stations))
        is_all_done = (completed >= tot_st and tot_st > 0)

        from core.font_manager import get_ui_scale, get_scaled_font
        _qs = get_ui_scale(self.width, self.height)
        _hud_names = ["Segoe UI", "Tahoma", "Verdana", "Calibri", "Arial", "Comic Sans MS"]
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
        ans_set = getattr(self, 'answered_stations', set())
        correct_count = sum(1 for sid in range(1, tot_st + 1) if (sid in ans_set) and fac.get(sid, True))
        wrong_count = sum(1 for sid in range(1, tot_st + 1) if (sid in ans_set) and not fac.get(sid, True))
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
        _hud_names = ["Segoe UI", "Tahoma", "Verdana", "Calibri", "Arial", "Comic Sans MS"]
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

        # Draw Objectives HUD Box at the bottom center of the screen (hidden while puzzle/modal overlays are open)
        _q4_modal = (
            self.quiz_state not in (0, 6)
            or getattr(self, 'key_puzzle_active', False)
            or getattr(self, 'emblem_puzzle_active', False)
            or getattr(self, 'addition_puzzle_active', False)
            or getattr(self, 'bromen_dialogue_state', 0) in (1, 2, 3)
            or getattr(self, 'time_up_dialog_active', False)
            or self.pause_menu.is_paused
        )
        if self.is_quiz_map and not _q4_modal:
            _qs = get_ui_scale(self.width, self.height)
            box_w = min(self.width - 40, int(740 * _qs))
            box_h = int(112 * _qs)
            box_x = (self.width - box_w) // 2
            box_y = self.height - box_h - 12
            
            # Translucent slate blue background (alpha = 225, cached)
            if getattr(self, '_objectives_bg_surf', None) is None or self._objectives_bg_surf.get_size() != (box_w, box_h):
                bg_surf = pygame.Surface((box_w, box_h), pygame.SRCALPHA)
                bg_surf.fill((15, 23, 42, 225))
                if pygame.display.get_surface() is not None:
                    try:
                        bg_surf = bg_surf.convert_alpha()
                    except Exception:
                        pass
                self._objectives_bg_surf = bg_surf

            if getattr(self, '_objectives_shadow_surf', None) is None or self._objectives_shadow_surf.get_size() != (box_w, box_h):
                sh_surf = pygame.Surface((box_w, box_h), pygame.SRCALPHA)
                pygame.draw.rect(sh_surf, (0, 0, 0, 110), (0, 0, box_w, box_h), border_radius=12)
                if pygame.display.get_surface() is not None:
                    try:
                        sh_surf = sh_surf.convert_alpha()
                    except Exception:
                        pass
                self._objectives_shadow_surf = sh_surf

            # Drop shadow for depth and map separation
            self.screen.blit(self._objectives_shadow_surf, (box_x, box_y + 3))
            self.screen.blit(self._objectives_bg_surf, (box_x, box_y))
            
            tot_st = getattr(self, 'active_station_count', len(self.quiz_stations))
            ans_set = getattr(self, 'answered_stations', set())
            q_count = len(ans_set)
            fac = getattr(self, 'first_attempt_correct', {})
            correct_count = sum(1 for sid in range(1, tot_st + 1) if (sid in ans_set) and fac.get(sid, True))
            wrong_count = sum(1 for sid in range(1, tot_st + 1) if (sid in ans_set) and not fac.get(sid, True))
            is_complete = (q_count >= tot_st and tot_st > 0)
            
            # Border: Cyan/Gold when exploring, Emerald Green when complete
            border_color = (34, 197, 94) if is_complete else ((0, 210, 230) if getattr(self, 'is_map12', False) else (251, 191, 36))
            pygame.draw.rect(self.screen, border_color, (box_x, box_y, box_w, box_h), 2, border_radius=12)
            pygame.draw.rect(self.screen, (51, 65, 85), (box_x + 2, box_y + 2, box_w - 4, box_h - 4), 1, border_radius=10)
            
            # Header title in Gold
            title_font = get_scaled_font("Comic Sans MS", 13, bold=True, width=self.width, height=self.height)
            header_title = "★ REMEDIAL TRIAL & LOTUS RAFT" if getattr(self, 'is_map12', False) else "★ REMEDIAL STAGE OBJECTIVES"
            title_surf = title_font.render(header_title, True, (255, 215, 0))
            self.screen.blit(title_surf, (box_x + 16, box_y + 8))

            # Progress badge pills on top right (with prominent Wrong indicator if wrong answers exist)
            pill_font = get_scaled_font("Comic Sans MS", 11, bold=True, width=self.width, height=self.height)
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
                pill_text = f"{min(q_count, tot_st)}/{tot_st} Cleared" if tot_st > 0 else "0/0"
                pill_text_color = (74, 222, 128) if is_complete else (254, 240, 138)
                pill_surf = pill_font.render(pill_text, True, pill_text_color)
                pw = pill_surf.get_width() + 18
                px_pill = box_x + box_w - pw - 14
                pygame.draw.rect(self.screen, (30, 41, 59), (px_pill, py_pill, pw, ph), border_radius=11)
                pygame.draw.rect(self.screen, border_color, (px_pill, py_pill, pw, ph), 1, border_radius=11)
                self.screen.blit(pill_surf, pill_surf.get_rect(center=(px_pill + pw // 2, py_pill + ph // 2)))
            
            # Row 2: Dedicated Question / Sluice Status Track Row (supports up to 15 stations cleanly)
            item_font = get_scaled_font("Comic Sans MS", 11, bold=True, width=self.width, height=self.height)
            st_lbl_text = "Sluices:" if getattr(self, 'is_map12', False) else "Keys:"
            st_lbl = item_font.render(st_lbl_text, True, (203, 213, 225))
            self.screen.blit(st_lbl, (box_x + 16, box_y + 36))

            if tot_st > 0:
                p_font = get_scaled_font("Comic Sans MS", 9, bold=True, width=self.width, height=self.height)
                pill_w = 23 if tot_st > 10 else 26
                pill_h = 20
                pill_gap = 4 if tot_st > 10 else 6
                start_x = box_x + 24 + st_lbl.get_width()

                for s_idx in range(1, tot_st + 1):
                    is_done = s_idx in ans_set
                    is_1st = fac.get(s_idx, True)
                    is_cur = (s_idx == self.quiz_station_index and not is_done)

                    ix = start_x + (s_idx - 1) * (pill_w + pill_gap)
                    iy = box_y + 36
                    if ix + pill_w <= box_x + box_w - 14:
                        if is_done:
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
                            cur_surf = p_font.render(str(s_idx), True, (15, 23, 42))
                            self.screen.blit(cur_surf, cur_surf.get_rect(center=(ix + pill_w // 2, iy + pill_h // 2)))
                        else:
                            pygame.draw.rect(self.screen, (30, 41, 59), (ix, iy, pill_w, pill_h), border_radius=4)
                            pygame.draw.rect(self.screen, (71, 85, 105), (ix, iy, pill_w, pill_h), 1, border_radius=4)
                            num_surf = p_font.render(str(s_idx), True, (148, 163, 184))
                            self.screen.blit(num_surf, num_surf.get_rect(center=(ix + pill_w // 2, iy + pill_h // 2)))
            else:
                none_surf = item_font.render("No stations assigned (0 in Cloud)", True, (148, 163, 184))
                self.screen.blit(none_surf, (box_x + 95, box_y + 36))
            
            # Row 3: Actionable Mission / Canal / Portal state
            if getattr(self, 'is_map12', False):
                if tot_st == 0:
                    obj2 = "Cloud Questions: None Assigned (0 in Cloud)"
                    obj2_color = (56, 189, 248)
                elif q_count < tot_st:
                    rem = max(0, tot_st - q_count)
                    if wrong_count > 0:
                        obj2 = f"Mission: Sluice Valve {self.quiz_station_index} (?) | Progress: {correct_count}✓ {wrong_count}✗ | ({rem} left)"
                    else:
                        obj2 = f"Mission: Open Sluice Valve {self.quiz_station_index} (?) | Canal: {q_count}/{tot_st} Full ({rem} left)"
                    obj2_color = (254, 240, 138)
                elif not self.key_puzzle_solved and self.npc_bromen_found and self.raft_state == "docked_west":
                    if wrong_count > 0:
                        obj2 = f"Sluices Cleared ({correct_count} Correct, {wrong_count} Wrong)! Talk to Guardian Bromen!"
                        obj2_color = (251, 146, 60)
                    else:
                        obj2 = "All Sluices Open! Talk to Guardian Bromen at dock to unlock raft!"
                        obj2_color = (250, 204, 21)
                elif self.raft_state in ("ready_to_sail", "docked_west"):
                    obj2 = "Raft Untethered! Walk onto Lotus Raft to sail across rapids!"
                    obj2_color = (34, 197, 94)
                elif self.raft_state == "sailing":
                    obj2 = "Sailing across rapids to Portal Island..."
                    obj2_color = (56, 189, 248)
                else:
                    if wrong_count > 0:
                        obj2 = f"Arrived ({correct_count} Correct, {wrong_count} Wrong)! Step into Portal to finish!"
                    else:
                        obj2 = "Arrived! Step into the Portal to finish the Remedial Stage!"
                    obj2_color = (34, 197, 94)
            else:
                if tot_st == 0:
                    obj2 = "Cloud Questions: None Assigned (0 in Cloud)"
                    obj2_color = (56, 189, 248)
                elif q_count < tot_st:
                    rem = max(0, tot_st - q_count)
                    if wrong_count > 0:
                        obj2 = f"Mission: Station {self.quiz_station_index} (?) | Progress: {correct_count}✓ {wrong_count}✗ | ({rem} left)"
                    else:
                        obj2 = f"Mission: Answer Station {self.quiz_station_index} (?) for Golden Key | Doors: LOCKED ({rem} left)"
                    obj2_color = (254, 240, 138)
                elif self.quiz_state < 6:
                    if wrong_count > 0:
                        obj2 = f"All Questions Answered ({correct_count} Correct, {wrong_count} Wrong)! Approach Bromen" if self.npc_bromen_found else f"All Keys Collected ({correct_count} Correct, {wrong_count} Wrong)! Step into portal"
                        obj2_color = (251, 146, 60)
                    else:
                        obj2 = "All Keys Collected! Approach Guardian Bromen to open double doors" if self.npc_bromen_found else "All Keys Collected! Step into portal to finish"
                        obj2_color = (250, 204, 21)
                else:
                    if wrong_count > 0:
                        obj2 = f"Double Doors Open ({correct_count} Correct, {wrong_count} Wrong)! Step into portal!"
                    else:
                        obj2 = "Double Doors Open! Step into portal to finish Remedial Stage!"
                    obj2_color = (34, 197, 94)
            obj2_font = fit_font("Comic Sans MS", obj2, box_w - 32, 11, min_size=10, bold=True, width=self.width, height=self.height)
            obj2_surf = obj2_font.render(obj2, True, obj2_color)
            self.screen.blit(obj2_surf, (box_x + 16, box_y + box_h - obj2_surf.get_height() - int(10 * _qs)))

        # Draw Tactical Radar Mini-Map (Bottom Right)
        modal_open = (
            getattr(self, 'warp_out_active', False)
            or (hasattr(self, 'victory_card') and self.victory_card.active)
            or self.is_dialogue_active()
            or getattr(self.pause_menu, 'is_paused', False)
            or getattr(self, 'time_up_dialog_active', False)
            or self.is_cognitive_puzzle_active()
            or getattr(self, 'key_puzzle_active', False)
            or getattr(self, 'emblem_puzzle_active', False)
        )
        if hasattr(self, 'minimap') and not modal_open:
            markers = []
            if hasattr(self, 'quiz_stations'):
                for num, pos in self.quiz_stations.items():
                    cleared = num in getattr(self, 'answered_stations', set()) or getattr(self, 'quiz_state', 0) >= 6
                    status = "completed" if cleared else ("active" if num == self.quiz_station_index else "upcoming")
                    markers.append({
                        "x": pos[0] * TILE_SIZE + TILE_SIZE // 2,
                        "y": pos[1] * TILE_SIZE + TILE_SIZE // 2,
                        "type": "station",
                        "status": status,
                        "num": num,
                        "label": str(num),
                    })

            if getattr(self, 'npc_bromen_found', False):
                markers.append({
                    "x": self.npc_bromen_x + TILE_SIZE // 2,
                    "y": self.npc_bromen_y + TILE_SIZE // 2,
                    "type": "npc",
                    "label": "!",
                })
            if getattr(self, 'npc_oldman_found', False):
                markers.append({
                    "x": self.npc_oldman_x + TILE_SIZE // 2,
                    "y": self.npc_oldman_y + TILE_SIZE // 2,
                    "type": "npc",
                    "label": "!",
                })
            if getattr(self, 'npc_skeleton_found', False):
                markers.append({
                    "x": self.npc_skeleton_x + TILE_SIZE // 2,
                    "y": self.npc_skeleton_y + TILE_SIZE // 2,
                    "type": "npc",
                    "label": "!",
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
            npc_status = []
            if hasattr(self, 'station_npcs'):
                for k, v in self.station_npcs.items():
                    if k not in self.answered_stations:
                        npc_status.append(v["name"])

            npc_text = ", ".join(npc_status) if npc_status else "None"

            info_lines = [
                f"Map: {self.map_name}",
                f"Goal: Reach the {self.goal_portal_direction} portal >> Return to town",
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
        """Cheat/Debug shortcut to complete stations, teleport to Bromen, enable dialogue, and unlock portal."""
        print("[CHEAT] Quarter 4 Complete Objectives shortcut activated!")
        tot = getattr(self, 'active_station_count', len(self.quiz_stations))
        
        # Tier 2: If already talking to Bromen or inside Key/Emblem puzzle, solve the puzzle & unlock portal
        if self.bromen_dialogue_state in [2, 3] or getattr(self, 'key_puzzle_active', False) or getattr(self, 'emblem_puzzle_active', False):
            self.key_puzzle_solved = True
            self.key_puzzle_all_placed = True
            self.key_puzzle_active = False
            self.emblem_puzzle_solved = True
            self.emblem_puzzle_all_placed = True
            self.emblem_puzzle_active = False
            self.dragged_key = None
            self.dragged_emblem = None
            self.dragged_addition_piece = None
            self.addition_puzzle_solved = True
            self.addition_is_correct = True
            self.bromen_dialogue_state = 3
            if getattr(self, 'is_map12', False):
                self.raft_state = "ready_to_sail"
            else:
                self.open_dungeon_doors()
            self.quiz_state = 6  # Ready for exit portal
            self.sync_ui_state()
            if hasattr(self.main_menu, 'audio_manager') and self.main_menu.audio_manager:
                self.main_menu.audio_manager.play_sfx("victory_fanfare")
        else:
            # Tier 1: Collect all keys, teleport player directly to Bromen, and open dialog
            self.answered_stations = set(range(1, tot + 1))
            self.quiz_station_index = tot + 1
            self.current_question_index = tot
            
            if hasattr(self, 'station_npcs'):
                for s in self.station_npcs.values():
                    s["answered"] = True
            if hasattr(self, 'shape_npcs'):
                for s in self.shape_npcs.values():
                    s["answered"] = True

            self.player_block_timer = 0
            self.key_puzzle_solved = False
            self.emblem_puzzle_solved = False
            self.bromen_proximity_cooldown_end = 0
            self.quiz_state = 0
            
            # Teleport player directly in front of Bromen
            if getattr(self, 'npc_bromen_found', False):
                gx, gy = self.npc_bromen_tile_x, self.npc_bromen_tile_y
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
                    self.player_x = self.npc_bromen_x
                    self.player_y = self.npc_bromen_y
                    self.player_tile_x = self.npc_bromen_tile_x
                    self.player_tile_y = self.npc_bromen_tile_y

                if self.player_x < self.npc_bromen_x:
                    self.player_dir = "right"
                    self.npc_bromen_dir = "left"
                elif self.player_x > self.npc_bromen_x:
                    self.player_dir = "left"
                    self.npc_bromen_dir = "right"
                elif self.player_y < self.npc_bromen_y:
                    self.player_dir = "down"
                    self.npc_bromen_dir = "up"
                else:
                    self.player_dir = "up"
                    self.npc_bromen_dir = "down"

                # Snap camera immediately
                self.camera_x = self.player_x - (self.width / (2 * ZOOM)) + TILE_SIZE / 2
                self.camera_y = self.player_y - (self.height / (2 * ZOOM)) + TILE_SIZE / 2
                if hasattr(self, 'lol_camera'):
                    self.lol_camera.camera_x = self.camera_x
                    self.lol_camera.camera_y = self.camera_y

            # Open Bromen Dialogue immediately (State 2)
            self.bromen_dialogue_state = 2
            self.award_anim_active = True
            self.award_anim_start_time = pygame.time.get_ticks()
            self.award_key_number = 6
            if hasattr(self.main_menu, 'audio_manager') and self.main_menu.audio_manager:
                self.main_menu.audio_manager.play_sfx("success")
        
        if hasattr(self, 'instruction_modal') and hasattr(self.instruction_modal, 'hide'):
            self.instruction_modal.hide()
        if hasattr(self, 'greeting_dialog') and hasattr(self.greeting_dialog, 'hide'):
            self.greeting_dialog.hide()

    # ============================================================
    # HANDLE EVENT
    # ============================================================
    def handle_event(self, event):
        self.sync_ui_state()

        # 1. Universal Pause Menu: ESC / P keyboard toggle and modal interaction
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

        # Allow LoL camera to process middle mouse drag or Spacebar recentering only in Exploration
        if self.state_machine.allows_camera_pan():
            self.lol_camera.handle_event(event)

        if hasattr(self, 'victory_card') and self.victory_card.active:
            if self.victory_card.handle_event(event):
                return "blocked"
            if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                res = self.victory_card.handle_click(event.pos)
                if res:
                    return "blocked"
        if self.state_machine.current_state == State.CognitivePuzzle:
            if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                self.cursor_pos = event.pos
                if not self._try_start_puzzle_drag(event.pos):
                    self.trigger_click(event.pos)
                return "handled"
            elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
                if getattr(self, 'is_map12', False) and getattr(self, 'dragged_addition_piece', None):
                    self.drop_addition_piece()
                elif getattr(self, 'dragged_key', None):
                    now = pygame.time.get_ticks()
                    key_center_x = self.dragged_key["x"] + 24
                    key_center_y = self.dragged_key["y"] + 46
                    target_slot = None
                    for slot in getattr(self, 'key_puzzle_slots', []):
                        if not slot.get("is_filled", False):
                            dist = math.hypot(key_center_x - slot["target_x"], key_center_y - slot["target_y"])
                            if dist < 55:
                                target_slot = slot
                                break
                    if target_slot:
                        self.dragged_key["x"] = target_slot["target_x"] - 19
                        self.dragged_key["y"] = target_slot["target_y"] - 54
                        self.dragged_key["is_placed"] = True
                        self.dragged_key["slot_id"] = target_slot["id"]
                        self.dragged_key["inserting"] = True
                        self.dragged_key["insert_start_time"] = now
                        self.dragged_key["turning"] = False
                        self.dragged_key["turn_angle"] = 0.0
                        target_slot["is_filled"] = True
                        target_slot["key_id"] = self.dragged_key["id"]
                    else:
                        self.dragged_key["x"] = self.dragged_key.get("deck_x", self.dragged_key["x"])
                        self.dragged_key["y"] = self.dragged_key.get("deck_y", self.dragged_key["y"])
                    self.dragged_key = None
                return "handled"
            elif event.type == pygame.MOUSEMOTION:
                if not getattr(self, 'hand_detected', False) or getattr(self, 'current_gesture', 'NO HAND') in ['NO HAND', 'NO HAND (GRACE)']:
                    self.cursor_pos = event.pos
                if getattr(self, 'is_map12', False) and getattr(self, 'dragged_addition_piece', None):
                    self.dragged_addition_piece["x"] = event.pos[0] + getattr(self, 'drag_offset_x', 0)
                    self.dragged_addition_piece["y"] = event.pos[1] + getattr(self, 'drag_offset_y', 0)
                elif getattr(self, 'dragged_key', None):
                    self.dragged_key["x"] = event.pos[0] + getattr(self, 'drag_offset_x', 0)
                    self.dragged_key["y"] = event.pos[1] + getattr(self, 'drag_offset_y', 0)
                return "handled"
            elif event.type == pygame.KEYDOWN:
                if event.key in [pygame.K_F7, pygame.K_F10]:
                    self.complete_all_objectives_shortcut()
                    return "shortcut_complete"
                return "handled"
            return "handled"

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

            if event.key == pygame.K_ESCAPE:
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
            elif event.key in [pygame.K_SPACE, pygame.K_RETURN, pygame.K_e]:
                if getattr(self, 'instruction_modal', None) and self.instruction_modal.is_visible:
                    self.instruction_modal.hide()
                    return "handled"
                elif getattr(self, 'greeting_dialog', None) and self.greeting_dialog.is_visible:
                    self.greeting_dialog.hide()
                    self.quiz_state = 1
                    self.selected_choice_index = -1
                    self.eliminated_choices.clear()
                    self.station_attempts[self.quiz_station_index] = 0
                    self.wrong_feedback_msg = ""
                    self.current_question_index = self.quiz_station_index - 1
                    if getattr(self, 'coin_clink', None):
                        self.coin_clink.play()
                    return "handled"
                elif self.quiz_state == 2:
                    self.quiz_state = 1
                    save_student_progress(self.main_menu)
                    return "handled"
                elif self.quiz_state in [3, 4]:
                    self.speed_boost_timer = 3.0
                    self.eliminated_choices.clear()
                    self.station_attempts[self.quiz_station_index] = 0
                    self.quiz_state = 0
                    self._mark_station_answered(self.quiz_station_index)
                    self.trigger_award_animation(self.quiz_station_index)
                    self._advance_to_next_unanswered_station()
                    save_student_progress(self.main_menu)
                    return "handled"
                elif self.bromen_dialogue_state == 2:
                    self.bromen_dialogue_state = 0
                    self.key_puzzle_active = True
                    self.emblem_puzzle_active = True
                    if getattr(self, 'is_map12', False):
                        self.init_addition_puzzle()
                    else:
                        self.init_key_puzzle()
                    return "handled"
                elif self.bromen_dialogue_state == 1:
                    self.bromen_dialogue_state = 0
                    self.bromen_proximity_cooldown_end = pygame.time.get_ticks() + 5000
                    return "handled"
                elif self.quiz_state == 5 or self.bromen_dialogue_state == 3:
                    if getattr(self, 'is_map12', False):
                        self.quiz_state = 0
                        self.raft_state = "ready_to_sail"
                    else:
                        self.quiz_state = 6
                        if hasattr(self.main_menu, 'audio_manager'):
                            self.main_menu.audio_manager.play_sfx("portal_transition")
                        self.warp_out_active = True
                        self.warp_out_timer = self.warp_out_duration
                    self.bromen_dialogue_state = 0
                    self.sync_ui_state()
                    save_student_progress(self.main_menu)
                    return "handled"
                if self.check_portal_teleport_on_hold():
                    return "handled"
                elif self.quiz_state == 0:
                    self.lol_camera.recenter()
                
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            self.cursor_pos = event.pos
            puzzle_active = getattr(self, 'key_puzzle_active', False) or getattr(self, 'emblem_puzzle_active', False)
            if not (puzzle_active and self._try_start_puzzle_drag(event.pos)):
                self.trigger_click(event.pos)
                            
        elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
            if getattr(self, 'is_map12', False) and getattr(self, 'dragged_addition_piece', None):
                self.drop_addition_piece()
            elif (getattr(self, 'key_puzzle_active', False) or getattr(self, 'emblem_puzzle_active', False)) and getattr(self, 'dragged_key', None):
                now = pygame.time.get_ticks()
                key_center_x = self.dragged_key["x"] + 24
                key_center_y = self.dragged_key["y"] + 46
                
                target_slot = None
                for slot in getattr(self, 'key_puzzle_slots', []):
                    if not slot.get("is_filled", False):
                        dist = math.hypot(key_center_x - slot["target_x"], key_center_y - slot["target_y"])
                        if dist < 55:
                            target_slot = slot
                            break
                            
                if target_slot:
                    self.dragged_key["x"] = target_slot["target_x"] - 19
                    self.dragged_key["y"] = target_slot["target_y"] - 54
                    self.dragged_key["is_placed"] = True
                    self.dragged_key["slot_id"] = target_slot["id"]
                    self.dragged_key["inserting"] = True
                    self.dragged_key["insert_start_time"] = now
                    self.dragged_key["turning"] = False
                    self.dragged_key["turn_angle"] = 0.0
                    target_slot["is_filled"] = True
                    target_slot["key_id"] = self.dragged_key["id"]
                else:
                    self.dragged_key["x"] = self.dragged_key.get("deck_x", self.dragged_key["x"])
                    self.dragged_key["y"] = self.dragged_key.get("deck_y", self.dragged_key["y"])
                self.dragged_key = None
                
        elif event.type == pygame.MOUSEMOTION:
            if not getattr(self, 'hand_detected', False) or getattr(self, 'current_gesture', 'NO HAND') in ['NO HAND', 'NO HAND (GRACE)']:
                self.cursor_pos = event.pos
            if getattr(self, 'is_map12', False) and getattr(self, 'dragged_addition_piece', None):
                self.dragged_addition_piece["x"] = event.pos[0] + getattr(self, 'drag_offset_x', 0)
                self.dragged_addition_piece["y"] = event.pos[1] + getattr(self, 'drag_offset_y', 0)
            elif (getattr(self, 'key_puzzle_active', False) or getattr(self, 'emblem_puzzle_active', False)) and getattr(self, 'dragged_key', None):
                self.dragged_key["x"] = event.pos[0] + getattr(self, 'drag_offset_x', 0)
                self.dragged_key["y"] = event.pos[1] + getattr(self, 'drag_offset_y', 0)
                
        return None

    # ============================================================
    # QUIZ DIALOGUE DRAWING METHODS
    # ============================================================
    def draw_quiz_dialog(self):
        q_idx = max(0, min(self.current_question_index, len(self.quiz_questions) - 1)) if self.quiz_questions else 0
        q_data = self.quiz_questions[q_idx] if self.quiz_questions else {"question": "", "choices": [], "correct": 0}
        npc_data = self.station_npcs.get(self.quiz_station_index, {})
        tot_stations = max(1, getattr(self, 'active_station_count', len(self.quiz_stations)))
        raw_speaker_name = npc_data.get("name", "Water Guardian")
        speaker_title = npc_data.get("title", "Sunken Depths")
        speaker_subtitle = f"Station {self.quiz_station_index} of {tot_stations} - {speaker_title}"

        # Get animated sprite frame
        sprite_frame = None
        if "frames" in npc_data and npc_data["frames"]:
            frames = npc_data["frames"]
            anim_idx = npc_data.get("anim_frame", 0) % len(frames)
            sprite_frame = frames[anim_idx]

        self.quiz_dialog.update(0.016)
        self.quiz_dialog.draw(
            cursor_pos=self.cursor_pos,
            q_data=q_data,
            speaker_name=raw_speaker_name,
            speaker_subtitle=speaker_subtitle,
            sprite_frame=sprite_frame,
            station_idx=self.quiz_station_index,
            total_stations=tot_stations,
            eliminated_choices=self.eliminated_choices,
            hint_msg=getattr(self, 'wrong_feedback_msg', None)
        )

    def draw_wrong_dialog(self):
        self.screen.blit(self._dialog_dim_150, (0, 0))

        box_w, box_h = 760, 360
        box_x = (self.width - box_w) // 2
        box_y = (self.height - box_h) // 2

        dialog_rect = pygame.Rect(box_x, box_y, box_w, box_h)
        pygame.draw.rect(self.screen, (15, 23, 42), dialog_rect, border_radius=16)
        pygame.draw.rect(self.screen, (220, 38, 38), dialog_rect, 3, border_radius=16)
        pygame.draw.rect(self.screen, (248, 113, 113), dialog_rect.inflate(-6, -6), 1, border_radius=12)

        script = get_station_script(self.map_name, self.quiz_station_index)
        npc_data = self.station_npcs.get(self.quiz_station_index, {})
        speaker = script.get("npc_name", npc_data.get("name", "Water Guardian"))
        speaker_title = script.get("npc_title", npc_data.get("title", f"Station {self.quiz_station_index}"))
        retry_msg = script.get("retry_line", "Think carefully! Try again.").replace("[Player Name]", self.player_name)

        header_font = self.get_ui_font(24, bold=True)
        q_font = self.get_ui_font(19, bold=True)

        speaker_surf = header_font.render(f"{speaker} ({speaker_title}) - Try Again", True, (248, 113, 113))
        self.screen.blit(speaker_surf, (box_x + 28, box_y + 18))

        lines = self.wrap_text(retry_msg, q_font, box_w - 56)
        y_off = box_y + 54
        for l in lines[:2]:
            self.screen.blit(q_font.render(l, True, (255, 255, 255)), (box_x + 28, y_off))
            y_off += 28

        # Pedagogical Educational Hint Box
        from core.hints import get_educational_hint
        from core.vector_icons import draw_vector_lightbulb
        q_idx = max(0, min(self.current_question_index, len(self.quiz_questions) - 1)) if self.quiz_questions else 0
        current_q = self.quiz_questions[q_idx] if self.quiz_questions else {}
        q_text = current_q.get("question", "")
        hint_text = get_educational_hint("quarter4", q_text)

        hint_box = pygame.Rect(box_x + 24, box_y + 120, box_w - 48, 135)
        pygame.draw.rect(self.screen, (30, 41, 59), hint_box, border_radius=12)
        pygame.draw.rect(self.screen, (245, 158, 11), hint_box, 2, border_radius=12)

        hint_title_font = get_font("Comic Sans MS", 18, bold=True)
        hint_body_font = get_font("Comic Sans MS", 16, bold=True)
        draw_vector_lightbulb(self.screen, hint_box.x + 20, hint_box.y + 16, size=8)
        h_title = hint_title_font.render("Pedagogical Hint:", True, (255, 215, 0))
        self.screen.blit(h_title, (hint_box.x + 40, hint_box.y + 8))

        h_lines = self.wrap_text(hint_text, hint_body_font, hint_box.width - 32)
        hy = hint_box.y + 38
        for hl in h_lines[:3]:
            h_surf = hint_body_font.render(hl, True, (241, 245, 249))
            self.screen.blit(h_surf, (hint_box.x + 16, hy))
            hy += 26

        button_w, button_h = 260, 50
        button_x = box_x + (box_w - button_w) // 2
        button_y = box_y + 285
        btn_rect = pygame.Rect(button_x, button_y, button_w, button_h)

        is_hovered = btn_rect.collidepoint(self.cursor_pos)
        bg_color = (220, 38, 38) if is_hovered else (30, 41, 59)
        border_color = (255, 255, 255) if is_hovered else (220, 38, 38)

        pygame.draw.rect(self.screen, bg_color, btn_rect, border_radius=14)
        pygame.draw.rect(self.screen, border_color, btn_rect, 2, border_radius=14)

        btn_font = self.get_ui_font(20, bold=True)
        c_surf = btn_font.render("Try Again", True, (255, 255, 255))
        self.screen.blit(c_surf, c_surf.get_rect(center=btn_rect.center))
        self.wrong_btn_rect = btn_rect

    def draw_out_of_tries_dialog(self):
        if not getattr(self, '_out_of_tries_dim_overlay', None):
            self._out_of_tries_dim_overlay = pygame.Surface((self.width, self.height))
            self._out_of_tries_dim_overlay.fill((0, 0, 0))
            self._out_of_tries_dim_overlay.set_alpha(160)
        self.screen.blit(self._out_of_tries_dim_overlay, (0, 0))

        box_w, box_h = 760, 360
        box_x = (self.width - box_w) // 2
        box_y = (self.height - box_h) // 2

        dialog_rect = pygame.Rect(box_x, box_y, box_w, box_h)
        pygame.draw.rect(self.screen, (15, 23, 42), dialog_rect, border_radius=16)
        pygame.draw.rect(self.screen, (245, 158, 11), dialog_rect, 3, border_radius=16)
        pygame.draw.rect(self.screen, (251, 191, 36), dialog_rect.inflate(-6, -6), 1, border_radius=12)

        script = get_station_script(self.map_name, self.quiz_station_index)
        npc_data = self.station_npcs.get(self.quiz_station_index, {})
        speaker_name = script.get("npc_name", npc_data.get("name", f"Station {self.quiz_station_index}"))
        reveal_msg = script.get("out_of_tries_line", "The ocean rewards perseverance. Here is your Golden Key!").replace("[Player Name]", self.player_name)
        item_name = script.get("item_awarded", "Golden Key")

        header_font = self.get_ui_font(24, bold=True)
        q_font = self.get_ui_font(19, bold=True)
        hint_font = self.get_ui_font(18, bold=True)

        speaker_surf = header_font.render(f"{speaker_name} — 2 Tries Exhausted", True, (245, 158, 11))
        self.screen.blit(speaker_surf, (box_x + 28, box_y + 20))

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
        lines = self.wrap_text(ans_msg, q_font, box_w - 56)
        y_off = box_y + 70
        for l in lines[:2]:
            self.screen.blit(q_font.render(l, True, (255, 255, 255)), (box_x + 28, y_off))
            y_off += 30

        reward_surf = hint_font.render(f"Acquired: {item_name}! Recorded as incorrect, but your quest continues!", True, (254, 240, 138))
        self.screen.blit(reward_surf, (box_x + 28, y_off + 12))

        button_w, button_h = 280, 50
        button_x = box_x + (box_w - button_w) // 2
        button_y = box_y + 285
        btn_rect = pygame.Rect(button_x, button_y, button_w, button_h)

        is_hovered = btn_rect.collidepoint(self.cursor_pos)
        bg_color = (245, 158, 11) if is_hovered else (30, 41, 59)
        border_color = (255, 255, 255) if is_hovered else (245, 158, 11)

        pygame.draw.rect(self.screen, bg_color, btn_rect, border_radius=14)
        pygame.draw.rect(self.screen, border_color, btn_rect, 2, border_radius=14)

        btn_font = self.get_ui_font(20, bold=True)
        c_surf = btn_font.render("Continue Quest >>", True, (255, 255, 255))
        self.screen.blit(c_surf, c_surf.get_rect(center=btn_rect.center))
        self.reveal_btn_rect = btn_rect
        self.out_of_tries_btn_rect = btn_rect

    def draw_correct_dialog(self):
        self.screen.blit(self._dialog_dim_150, (0, 0))

        box_w, box_h = 760, 350
        box_x = (self.width - box_w) // 2
        box_y = (self.height - box_h) // 2

        dialog_rect = pygame.Rect(box_x, box_y, box_w, box_h)
        pygame.draw.rect(self.screen, (15, 23, 42), dialog_rect, border_radius=16)
        pygame.draw.rect(self.screen, (22, 163, 74), dialog_rect, 3, border_radius=16)
        pygame.draw.rect(self.screen, (74, 222, 128), dialog_rect.inflate(-6, -6), 1, border_radius=12)

        script = get_station_script(self.map_name, self.quiz_station_index)
        npc_data = self.station_npcs.get(self.quiz_station_index, {})
        speaker_name = script.get("npc_name", npc_data.get("name", "Water Guardian"))
        praise_msg = script.get("praise_line", self.current_correct_phrase).replace("[Player Name]", self.player_name)
        item_name = script.get("item_awarded", "Golden Key")

        header_font = self.get_ui_font(24, bold=True)
        q_font = self.get_ui_font(19, bold=True)
        hint_font = self.get_ui_font(18, bold=True)

        speaker_surf = header_font.render(f"{speaker_name} - Well Done! (Correct)", True, (74, 222, 128))
        self.screen.blit(speaker_surf, (box_x + 28, box_y + 20))

        lines = self.wrap_text(praise_msg, q_font, box_w - 56)
        y_off = box_y + 70
        for l in lines[:3]:
            self.screen.blit(q_font.render(l, True, (255, 255, 255)), (box_x + 28, y_off))
            y_off += 30

        reward_surf = hint_font.render(f"Awarded: {item_name}!", True, (253, 230, 138))
        self.screen.blit(reward_surf, (box_x + 28, y_off + 12))

        button_w, button_h = 280, 50
        button_x = box_x + (box_w - button_w) // 2
        button_y = box_y + 275
        btn_rect = pygame.Rect(button_x, button_y, button_w, button_h)

        is_hovered = btn_rect.collidepoint(self.cursor_pos)
        bg_color = (22, 163, 74) if is_hovered else (30, 41, 59)
        border_color = (255, 255, 255) if is_hovered else (22, 163, 74)

        pygame.draw.rect(self.screen, bg_color, btn_rect, border_radius=14)
        pygame.draw.rect(self.screen, border_color, btn_rect, 2, border_radius=14)

        btn_font = self.get_ui_font(20, bold=True)
        c_surf = btn_font.render("Continue >>", True, (255, 255, 255))
        self.screen.blit(c_surf, c_surf.get_rect(center=btn_rect.center))
        self.correct_btn_rect = btn_rect

    def draw_final_dialog(self):
        self.screen.blit(self._dialog_dim_150, (0, 0))

        box_w, box_h = 780, 420
        box_x = (self.width - box_w) // 2
        box_y = (self.height - box_h) // 2

        dialog_rect = pygame.Rect(box_x, box_y, box_w, box_h)
        pygame.draw.rect(self.screen, (15, 23, 42), dialog_rect, border_radius=16)
        pygame.draw.rect(self.screen, (218, 165, 32), dialog_rect, 3, border_radius=16)
        pygame.draw.rect(self.screen, (255, 215, 0), dialog_rect.inflate(-6, -6), 1, border_radius=12)

        mentor = get_mentor_script(self.map_name, self.player_name)
        m_name = mentor.get("mentor_name", "Temple Elder")
        m_title = mentor.get("mentor_title", "Master Floodgate Altar")
        complete_speech = mentor.get("complete_dialogue", "Incredible! All Golden Keys are in place! The sanctuary is unlocked!").replace("[Player Name]", self.player_name)

        header_font = self.get_ui_font(25, bold=True)
        q_font = self.get_ui_font(19, bold=True)

        speaker_surf = header_font.render(f"{m_name} ({m_title})", True, (255, 215, 0))
        self.screen.blit(speaker_surf, (box_x + 28, box_y + 20))

        lines = self.wrap_text(complete_speech, q_font, box_w - 56)
        y_text = box_y + 75
        for line in lines[:5]:
            txt_surf = q_font.render(line, True, (248, 250, 252))
            self.screen.blit(txt_surf, (box_x + 28, y_text))
            y_text += 30

        button_w, button_h = 320, 52
        button_x = box_x + (box_w - button_w) // 2
        button_y = box_y + 340
        btn_rect = pygame.Rect(button_x, button_y, button_w, button_h)

        is_hovered = btn_rect.collidepoint(self.cursor_pos)
        bg_color = (218, 165, 32) if is_hovered else (30, 41, 59)
        border_color = (255, 255, 255) if is_hovered else (218, 165, 32)

        pygame.draw.rect(self.screen, bg_color, btn_rect, border_radius=14)
        pygame.draw.rect(self.screen, border_color, btn_rect, 2, border_radius=14)

        btn_label = "Step Aboard the Raft" if getattr(self, 'is_map12', False) else "Complete Sanctuary >>"
        btn_font = self.get_ui_font(20, bold=True)
        c_surf = btn_font.render(btn_label, True, (255, 255, 255) if not is_hovered else (0, 0, 0))
        c_rect = c_surf.get_rect(center=btn_rect.center)
        self.screen.blit(c_surf, c_rect)
        self.final_btn_rect = btn_rect

    def generate_plain_key_surface(self, width, height):
        surf = pygame.Surface((width, height), pygame.SRCALPHA)
        surf.fill((0, 0, 0, 0))
        
        gold_fill = (250, 204, 21)
        gold_border = (180, 83, 9)
        
        w, h = width, height
        ring_r = int(w * 0.38)
        ring_center = (w // 2, int(h * 0.22))
        
        # Outer Ring
        pygame.draw.circle(surf, gold_border, ring_center, ring_r)
        pygame.draw.circle(surf, gold_fill, ring_center, ring_r - 3)
        # Inner Ring Cutout
        inner_r = int(ring_r * 0.48)
        pygame.draw.circle(surf, gold_border, ring_center, inner_r)
        pygame.draw.circle(surf, (0, 0, 0, 0), ring_center, inner_r - 2)
        
        # Stem
        stem_w = int(w * 0.16)
        stem_top = ring_center[1] + int(ring_r * 0.6)
        stem_bottom = int(h * 0.88)
        stem_rect = pygame.Rect(w // 2 - stem_w // 2, stem_top, stem_w, stem_bottom - stem_top)
        pygame.draw.rect(surf, gold_border, (stem_rect.x - 2, stem_rect.y, stem_rect.w + 4, stem_rect.h + 2), border_radius=3)
        pygame.draw.rect(surf, gold_fill, stem_rect, border_radius=2)
        
        # Teeth
        tooth_w = int(w * 0.28)
        tooth_h = int(h * 0.08)
        pygame.draw.rect(surf, gold_border, (w // 2, stem_bottom - tooth_h * 2 - 2, tooth_w + 2, tooth_h + 4), border_radius=2)
        pygame.draw.rect(surf, gold_fill, (w // 2, stem_bottom - tooth_h * 2, tooth_w, tooth_h), border_radius=2)
        
        pygame.draw.rect(surf, gold_border, (w // 2, stem_bottom - tooth_h + 2, tooth_w - 4 + 2, tooth_h - 2 + 4), border_radius=2)
        pygame.draw.rect(surf, gold_fill, (w // 2, stem_bottom - tooth_h + 4, tooth_w - 4, tooth_h - 2), border_radius=2)
        
        return surf

    def trigger_award_animation(self, key_idx=None):
        self.award_anim_active = True
        self.award_anim_start_time = pygame.time.get_ticks()
        self.award_key_index = key_idx if key_idx is not None else self.quiz_station_index
        if hasattr(self, 'sound_snap') and self.sound_snap:
            try:
                self.sound_snap.play()
            except Exception:
                pass
        elif hasattr(self, 'sound_correct') and self.sound_correct:
            try:
                self.sound_correct.play()
            except Exception:
                pass

    def draw_key_award_animation(self):
        # Draw Golden Key award animation (flies down to bottom-center Water Temple Objectives HUD)
        if not self.award_anim_active:
            return

        elapsed = (pygame.time.get_ticks() - self.award_anim_start_time) / 1000.0
        if elapsed < 0:
            return

        if elapsed > 1.3:
            self.award_anim_active = False
            return

        # Sprite to draw: Golden Key
        sprite_to_draw = getattr(self, 'award_key_sprite', None)
        if sprite_to_draw is None:
            sprite_to_draw = getattr(self, 'puzzle_key_img', None)

        tot_st = max(1, getattr(self, 'active_station_count', len(self.quiz_stations)))
        key_num = getattr(self, 'award_key_index', self.quiz_station_index)
        total_keys = len(self.answered_stations)

        if getattr(self, 'is_map12', False):
            valve_name = self.valve_names[key_num - 1] if 1 <= key_num <= len(self.valve_names) else "Aqueduct Sluice"
            if total_keys < tot_st:
                banner_text = f"{valve_name.upper()} OPENED! ({total_keys}/{tot_st}) - Canal Filling with Water!"
            else:
                banner_text = f"ALL {tot_st} SLUICE(S) OPEN! ({tot_st}/{tot_st}) - THE LOTUS RAFT IS READY TO SAIL!"
            valve_color = self.valve_colors[key_num - 1] if 1 <= key_num <= len(self.valve_colors) else (56, 189, 248)
        else:
            banner_text = f"NEW GOLDEN KEY #{key_num} COLLECTED! ({total_keys}/{tot_st})"

        # Target bottom center Objectives HUD position
        box_w, box_h = 480, 85
        target_x = self.width // 2
        target_y = self.height - box_h // 2 - 15

        if elapsed <= 0.4:
            # Phase 1: Pop up in center of screen with scale up effect
            scale = min(1.3, 1.3 * (elapsed / 0.4))
            alpha = 255
            x = self.width // 2
            y = self.height // 2 - 20
        else:
            # Phase 2: Glide smoothly down to Objectives HUD box and fade into it
            t = min(1.0, (elapsed - 0.4) / 0.9)
            ease_t = t * t * (3 - 2 * t)
            scale = 1.3 * (1.0 - t * 0.75)
            alpha = int(255 * (1.0 - t * 0.9))
            x = self.width // 2
            start_y = self.height // 2 - 20
            y = start_y + ease_t * (target_y - start_y)

        # Draw Golden Aura / Glow behind the key or Radiant Sluice Emblem on Map 12
        if getattr(self, 'is_map12', False):
            pr = int(36 * scale)
            if pr > 0:
                try:
                    glow_r = int(pr * 1.8)
                    glow_surf = pygame.Surface((glow_r * 2, glow_r * 2), pygame.SRCALPHA)
                    g_alpha = int(min(170, alpha * 0.7))
                    pygame.draw.circle(glow_surf, (*valve_color, g_alpha), (glow_r, glow_r), glow_r)
                    pygame.draw.circle(glow_surf, (255, 255, 255, min(230, g_alpha + 50)), (glow_r, glow_r), int(glow_r * 0.5))
                    self.screen.blit(glow_surf, (x - glow_r, y - glow_r))

                    # Outer water droplet / sluice jewel
                    pearl_surf = pygame.Surface((pr * 2, pr * 2), pygame.SRCALPHA)
                    pygame.draw.circle(pearl_surf, valve_color, (pr, pr), pr)
                    pygame.draw.circle(pearl_surf, (255, 255, 255), (pr, pr), pr, max(2, int(2 * scale)))
                    pygame.draw.circle(pearl_surf, (255, 255, 255), (int(pr * 0.7), int(pr * 0.7)), max(2, int(pr * 0.3)))
                    if alpha < 255:
                        pearl_surf.set_alpha(alpha)
                    self.screen.blit(pearl_surf, (x - pr, y - pr))
                except Exception as e:
                    print(f"Error drawing award emblem: {e}")
        elif sprite_to_draw:
            base_w, base_h = 95, 210
            w = int(base_w * scale)
            h = int(base_h * scale)
            if w > 0 and h > 0:
                try:
                    glow_radius = int(max(w, h) * 0.6)
                    if glow_radius > 0:
                        glow_surf = pygame.Surface((glow_radius * 2, glow_radius * 2), pygame.SRCALPHA)
                        glow_alpha = int(min(170, alpha * 0.65))
                        pygame.draw.circle(glow_surf, (250, 204, 21, glow_alpha), (glow_radius, glow_radius), glow_radius)
                        pygame.draw.circle(glow_surf, (255, 255, 255, min(220, glow_alpha + 40)), (glow_radius, glow_radius), int(glow_radius * 0.45))
                        self.screen.blit(glow_surf, (x - glow_radius, y - glow_radius))

                    scaled_key = pygame.transform.smoothscale(sprite_to_draw, (w, h))
                    if alpha < 255:
                        scaled_key.set_alpha(alpha)
                    self.screen.blit(scaled_key, (x - w // 2, y - h // 2))
                except Exception as e:
                    print(f"Error drawing award key: {e}")

        # Draw Banner Pill during initial reveal (Phase 1)
        if elapsed <= 0.5:
            banner_alpha = 255 if elapsed <= 0.4 else int(255 * (1.0 - (elapsed - 0.4) / 0.1))
            award_font = self.get_ui_font(18, bold=True)
            text_surf = award_font.render(banner_text, True, (255, 215, 0))
            
            bw = text_surf.get_width() + 24
            bh = text_surf.get_height() + 14
            bg_surf = pygame.Surface((bw, bh), pygame.SRCALPHA)
            bg_surf.fill((15, 23, 42, int(banner_alpha * 0.85)))
            pygame.draw.rect(bg_surf, (255, 215, 0, banner_alpha), (0, 0, bw, bh), 2, border_radius=12)
            
            bx = x - bw // 2
            by = y - (int(210 * scale) // 2) - bh - 10
            self.screen.blit(bg_surf, (bx, by))
            
            if banner_alpha < 255:
                text_surf = text_surf.copy()
                text_surf.set_alpha(banner_alpha)
            self.screen.blit(text_surf, (bx + 12, by + 7))

    def load_key_puzzle_assets(self):
        self.puzzle_block_img = None
        self.puzzle_key_img = None
        self.award_key_sprite = None
        
        doorkeys_dir = os.path.join(self.OBJECTS_PATH, "quarter4tiles", "Doorkeys")
        block_path = os.path.join(doorkeys_dir, "block_hires.png")
        if not os.path.exists(block_path):
            block_path = os.path.join(doorkeys_dir, "block.png")
            
        if os.path.exists(block_path):
            try:
                img = pygame.image.load(block_path).convert_alpha()
                self.puzzle_block_img = pygame.transform.smoothscale(img, (470, 470))
            except Exception as e:
                print(f"Error loading block image: {e}")
                
        key_path = os.path.join(doorkeys_dir, "key_hires.png")
        if not os.path.exists(key_path):
            key_path = os.path.join(doorkeys_dir, "key.png")
            
        if os.path.exists(key_path):
            try:
                raw_k = pygame.image.load(key_path).convert_alpha()
                self.award_key_sprite = raw_k
                self.puzzle_key_img = pygame.transform.smoothscale(raw_k, (44, 105))
            except Exception as e:
                print(f"Error loading key image: {e}")

        # Load inserted key handle sprite (only handle is visible when inserted into keyhole)
        self.puzzle_key_handle_img = None
        handle_path = os.path.join(doorkeys_dir, "key_handle_hires.png")
        if not os.path.exists(handle_path):
            handle_path = os.path.join(doorkeys_dir, "key_handle.png")
        if os.path.exists(handle_path):
            try:
                raw_h = pygame.image.load(handle_path).convert_alpha()
                self.puzzle_key_handle_img = pygame.transform.smoothscale(raw_h, (76, 76))
            except Exception as e:
                print(f"Error loading key handle image: {e}")

        if self.award_key_sprite is None:
            self.award_key_sprite = self.generate_plain_key_surface(100, 220)

    # Legacy alias
    def load_emblem_puzzle_assets(self):
        self.load_key_puzzle_assets()

    def load_puzzle_sounds(self):
        self.sound_correct = None
        self.sound_snap = None
        try:
            am = getattr(self.main_menu, 'audio_manager', None) if hasattr(self, 'main_menu') else None
            if not am:
                from core.audio_manager import audio_manager
                am = audio_manager

            if am:
                self.sound_correct = am.get_sound("correct")
                self.sound_snap = am.get_sound("snap")
        except Exception as e:
            print(f"Sound load warning: {e}")

    def init_key_puzzle(self):
        self.key_puzzle_pieces = []
        self.key_puzzle_slots = []
        self.dragged_key = None
        self.dragged_emblem = None
        self.key_puzzle_solved = False
        self.key_puzzle_solved_time = 0
        self.key_puzzle_all_placed = False
        self.all_placed_start_time = 0
        self.keys_turning_started = False
        
        box_w, box_h = 820, 560
        box_x = (self.width - box_w) // 2
        box_y = (self.height - box_h) // 2
        
        block_x = box_x + 30
        block_y = box_y + 45
        block_w, block_h = 470, 470
        
        # 6 Keyhole slots (2 rows of 3 columns) precisely aligned to the front-view brass keyholes
        slot_rel = [
            (0.285, 0.347), (0.500, 0.348), (0.708, 0.347),
            (0.285, 0.663), (0.499, 0.663), (0.708, 0.664)
        ]
        
        for idx, (rx, ry) in enumerate(slot_rel):
            sx = block_x + int(rx * block_w)
            sy = block_y + int(ry * block_h)
            self.key_puzzle_slots.append({
                "id": idx,
                "target_x": sx,
                "target_y": sy,
                "is_filled": False,
                "key_id": None
            })
            
        deck_x = box_x + 525
        deck_y = box_y + 45
        deck_w = 265
        deck_h = 470
        
        # Ceremonial 6-keyhole lockbox always provides all 6 ceremonial keys once station prerequisites are met
        num_keys = 6
            
        for i in range(num_keys):
            row = i // 2
            col = i % 2
            px = deck_x + 38 + col * 105
            py = deck_y + 50 + row * 125
            
            self.key_puzzle_pieces.append({
                "id": i,
                "x": px,
                "y": py,
                "deck_x": px,
                "deck_y": py,
                "is_placed": False,
                "slot_id": None,
                "turn_angle": 0.0,
                "turning": False,
                "turn_start_time": 0
            })

    # Legacy alias
    def init_emblem_puzzle(self):
        self.init_key_puzzle()

    def open_dungeon_doors(self):
        """Transition closed doors '[' and ']' on the map to open doors '{' and '}', and make them walkable."""
        doors_opened = 0
        new_game_map = []
        for r_idx, row in enumerate(self.game_map):
            row_chars = list(row)
            for c_idx, ch in enumerate(row_chars):
                if ch == '[':
                    row_chars[c_idx] = '{'
                    doors_opened += 1
                elif ch == ']':
                    row_chars[c_idx] = '}'
                    doors_opened += 1
            new_game_map.append("".join(row_chars))
        self.game_map = new_game_map

        new_render_map = []
        for r_idx, row in enumerate(self.render_map):
            row_chars = list(row)
            for c_idx, ch in enumerate(row_chars):
                if ch == '[':
                    row_chars[c_idx] = '{'
                elif ch == ']':
                    row_chars[c_idx] = '}'
            new_render_map.append("".join(row_chars))
        self.render_map = new_render_map

        # Make open doors walkable
        self.WALKABLE_TILES.update({"{", "}", "G", "P"})
        self.build_prerendered_map()
        print(f"[DOOR] Dungeon double doors unlocked and swung open! ({doors_opened} panels opened)")

    def update_key_puzzle(self):
        if not (self.key_puzzle_active or getattr(self, 'emblem_puzzle_active', False)):
            return
            
        now = pygame.time.get_ticks()
        
        # Update key insertion and turning animations for each placed key
        for piece in self.key_puzzle_pieces:
            if piece.get("inserting", False):
                elapsed = now - piece["insert_start_time"]
                progress = min(1.0, elapsed / 350.0)
                piece["insert_progress"] = progress
                if progress >= 1.0:
                    piece["inserting"] = False
                    piece["turning"] = True
                    piece["turn_start_time"] = now
                    piece["turn_angle"] = 0.0
                    if self.sound_snap:
                        try:
                            self.sound_snap.play()
                        except Exception:
                            pass
            elif piece.get("turning", False):
                elapsed = now - piece["turn_start_time"]
                progress = min(1.0, elapsed / 450.0)
                ease = 1.0 - (1.0 - progress) * (1.0 - progress)
                piece["turn_progress"] = ease
                piece["turn_angle"] = 90.0 * ease
                if progress >= 1.0:
                    piece["turning"] = False
                    piece["turn_progress"] = 1.0
                    piece["turn_angle"] = 90.0
                    if self.sound_snap:
                        try:
                            self.sound_snap.play()
                        except Exception:
                            pass
            
        # Check if all keys are placed, inserted, and turned
        if len(self.key_puzzle_pieces) > 0 and all(p.get("is_placed", False) and not p.get("inserting", False) and not p.get("turning", False) for p in self.key_puzzle_pieces):
            if self.key_puzzle_solved_time == 0:
                self.key_puzzle_solved_time = now
                self.key_puzzle_all_placed = True
                if self.sound_correct:
                    try:
                        self.sound_correct.play()
                    except Exception:
                        pass
            else:
                self.key_puzzle_all_placed = True
                    
        # Track gesture fist coordinates if hand is active
        if self.hand_detected and self.fist_closed:
            if not self.dragged_key:
                for piece in self.key_puzzle_pieces:
                    if not piece["is_placed"]:
                        piece_rect = pygame.Rect(piece["x"], piece["y"], 48, 92)
                        if piece_rect.collidepoint(self.cursor_pos):
                            self.dragged_key = piece
                            self.drag_offset_x = piece["x"] - self.cursor_pos[0]
                            self.drag_offset_y = piece["y"] - self.cursor_pos[1]
                            break
            if self.dragged_key:
                self.dragged_key["x"] = self.cursor_pos[0] + self.drag_offset_x
                self.dragged_key["y"] = self.cursor_pos[1] + self.drag_offset_y
        else:
            if self.dragged_key:
                key_center_x = self.dragged_key["x"] + 24
                key_center_y = self.dragged_key["y"] + 46
                
                target_slot = None
                for slot in self.key_puzzle_slots:
                    if not slot["is_filled"]:
                        dist = math.hypot(key_center_x - slot["target_x"], key_center_y - slot["target_y"])
                        if dist < 55:
                            target_slot = slot
                            break
                            
                if target_slot:
                    self.dragged_key["x"] = target_slot["target_x"] - 19
                    self.dragged_key["y"] = target_slot["target_y"] - 54
                    self.dragged_key["is_placed"] = True
                    self.dragged_key["slot_id"] = target_slot["id"]
                    self.dragged_key["inserting"] = True
                    self.dragged_key["insert_start_time"] = now
                    self.dragged_key["turning"] = False
                    self.dragged_key["turn_angle"] = 0.0
                    self.dragged_key["turn_progress"] = 0.0
                    target_slot["is_filled"] = True
                    target_slot["key_id"] = self.dragged_key["id"]
                else:
                    self.dragged_key["x"] = self.dragged_key["deck_x"]
                    self.dragged_key["y"] = self.dragged_key["deck_y"]
                self.dragged_key = None

    # Legacy alias
    def update_emblem_puzzle(self):
        self.update_key_puzzle()

    def draw_key_puzzle(self, skip_dim=False):
        if not (self.key_puzzle_active or getattr(self, 'emblem_puzzle_active', False)):
            return

        has_disp = pygame.display.get_surface() is not None
        if not skip_dim:
            self.screen.blit(self._ensure_q4_puzzle_dim(), (0, 0))

        box_w, box_h = 820, 560
        box_x = (self.width - box_w) // 2
        box_y = (self.height - box_h) // 2
        deck_x = box_x + 525
        deck_y = box_y + 45
        deck_w, deck_h = 265, 470

        panel_key = (bool(getattr(self, 'is_map12', False)), id(self.puzzle_block_img))
        if getattr(self, '_key_panel_surf', None) is None or getattr(self, '_key_panel_key', None) != panel_key:
            panel = pygame.Surface((box_w, box_h), pygame.SRCALPHA)
            pygame.draw.rect(panel, (15, 23, 42, 245), (0, 0, box_w, box_h), border_radius=14)
            pygame.draw.rect(panel, (218, 165, 32), (0, 0, box_w, box_h), 3, border_radius=14)

            title_font = get_font("Comic Sans MS", 22, bold=True)
            title_text = "ANCIENT LOTUS RAFT HELM PUZZLE" if getattr(self, 'is_map12', False) else "ANCIENT KEY LOCK PUZZLE"
            title_surf = title_font.render(title_text, True, (255, 215, 0))
            panel.blit(title_surf, ((box_w - title_surf.get_width()) // 2, 10))

            if self.puzzle_block_img:
                panel.blit(self.puzzle_block_img, (30, 45))
            else:
                pygame.draw.rect(panel, (40, 45, 55), (30, 45, 470, 470), border_radius=10)
            pygame.draw.rect(panel, (120, 135, 155), (30, 45, 470, 470), 2, border_radius=10)

            pygame.draw.rect(panel, (16, 28, 44, 235), (525, 45, deck_w, deck_h), border_radius=12)
            pygame.draw.rect(panel, (218, 165, 32), (525, 45, deck_w, deck_h), 2, border_radius=12)

            ped_s = pygame.Surface((56, 100), pygame.SRCALPHA)
            ped_s.fill((10, 18, 30, 180))
            pygame.draw.rect(ped_s, (50, 75, 100, 120), (0, 0, 56, 100), 1, border_radius=8)
            for i in range(6):
                r_i, c_i = i // 2, i % 2
                panel.blit(ped_s, (525 + 38 + c_i * 105 - 4, 45 + 50 + r_i * 125 - 4))

            glow_s = pygame.Surface((64, 108), pygame.SRCALPHA)
            pygame.draw.rect(glow_s, (255, 215, 0, 90), (0, 0, 64, 108), border_radius=8)
            card_s = pygame.Surface((560, 160), pygame.SRCALPHA)
            pygame.draw.rect(card_s, (15, 23, 42, 250), (0, 0, 560, 160), border_radius=14)
            pygame.draw.rect(card_s, (34, 197, 94), (0, 0, 560, 160), 3, border_radius=14)
            if has_disp:
                panel = panel.convert_alpha()
                glow_s = glow_s.convert_alpha()
                card_s = card_s.convert_alpha()
            self._key_panel_surf = panel
            self._key_panel_key = panel_key
            self._key_drag_glow = glow_s
            self._key_solved_card = card_s
            self._key_slot_ring_cache = {}
            for rk in [("filled", 0)] + [("empty", p_step) for p_step in range(-3, 4)]:
                r_surf = pygame.Surface((64, 64), pygame.SRCALPHA)
                if rk[0] == "filled":
                    pygame.draw.circle(r_surf, (56, 232, 198, 180), (32, 32), 28, 2)
                else:
                    pygame.draw.circle(r_surf, (0, 220, 255, 140), (32, 32), 26 + rk[1], 2)
                    pygame.draw.circle(r_surf, (250, 204, 21, 50), (32, 32), 16)
                if has_disp:
                    r_surf = r_surf.convert_alpha()
                self._key_slot_ring_cache[rk] = r_surf
            self._key_btn_cache = {}
            for hov_state in (False, True):
                r_btn = pygame.Surface((160, 38), pygame.SRCALPHA)
                pygame.draw.rect(r_btn, (255, 215, 0) if hov_state else (30, 41, 59), (0, 0, 160, 38), border_radius=8)
                pygame.draw.rect(r_btn, (218, 165, 32), (0, 0, 160, 38), 2, border_radius=8)
                btn_txt = get_font("Comic Sans MS", 13, bold=True).render("Reset Keys", True, (0, 0, 0) if hov_state else (255, 255, 255))
                r_btn.blit(btn_txt, btn_txt.get_rect(center=(80, 19)))
                if has_disp:
                    r_btn = r_btn.convert_alpha()
                self._key_btn_cache[hov_state] = r_btn

        self.screen.blit(self._key_panel_surf, (box_x, box_y))

        # Draw cached slot indicator glowing rune auras (zero per-frame 4-tuple RGBA surface allocations)
        ring_cache = self._key_slot_ring_cache
        pulse = int(math.sin(self.frame_counter * 0.12) * 3)
        for slot in self.key_puzzle_slots:
            sx = slot["target_x"]
            sy = slot["target_y"]
            r_key = ("filled", 0) if slot["is_filled"] else ("empty", pulse)
            r_surf = ring_cache.get(r_key)
            if r_surf is None:
                r_surf = pygame.Surface((64, 64), pygame.SRCALPHA)
                if r_key[0] == "filled":
                    pygame.draw.circle(r_surf, (56, 232, 198, 180), (32, 32), 28, 2)
                else:
                    pygame.draw.circle(r_surf, (0, 220, 255, 140), (32, 32), 26 + pulse, 2)
                    pygame.draw.circle(r_surf, (250, 204, 21, 50), (32, 32), 16)
                if has_disp:
                    r_surf = r_surf.convert_alpha()
                ring_cache[r_key] = r_surf
            self.screen.blit(r_surf, (sx - 32, sy - 32))

        label_font = get_font("Comic Sans MS", 13, bold=True)
        hint_font = get_font("Comic Sans MS", 11)
        placed_count = sum(1 for p in self.key_puzzle_pieces if p["is_placed"])

        if placed_count < 6:
            deck_lbl = label_font.render(f"GOLDEN KEYS ({placed_count}/6 INSERTED)", True, (255, 215, 0))
            hint_txt = hint_font.render("Drag each key to insert & turn in keyholes", True, (180, 220, 240))
        else:
            deck_lbl = label_font.render("ALL 6 KEYS INSERTED & TURNED!", True, (56, 232, 198))
            hint_txt = hint_font.render("Ancient Lock Mechanism Disengaged!", True, (255, 215, 0))

        self.screen.blit(deck_lbl, (deck_x + (deck_w - deck_lbl.get_width()) // 2, deck_y + 15))
        self.screen.blit(hint_txt, (deck_x + (deck_w - hint_txt.get_width()) // 2, deck_y + 36))

        # Draw unplaced keys
        for piece in self.key_puzzle_pieces:
            if not piece["is_placed"] and piece != self.dragged_key:
                if self.puzzle_key_img:
                    self.screen.blit(self.puzzle_key_img, (piece["x"], piece["y"]))

        handle_sprite = getattr(self, 'puzzle_key_handle_img', None) or getattr(self, 'puzzle_key_img', None)

        for piece in self.key_puzzle_pieces:
            if piece["is_placed"]:
                slot_id = piece.get("slot_id")
                if slot_id is not None and slot_id < len(self.key_puzzle_slots):
                    sx = self.key_puzzle_slots[slot_id]["target_x"]
                    sy = self.key_puzzle_slots[slot_id]["target_y"]

                    if piece.get("inserting", False):
                        t = piece.get("insert_progress", 0.0)
                        key_w, key_h = 38, 108
                        start_y = sy - key_h + 10
                        end_y = sy - 20
                        curr_y = start_y + t * (end_y - start_y)

                        clip_rect = pygame.Rect(sx - key_w // 2 - 10, sy - key_h - 20, key_w + 20, int(sy - (sy - key_h - 20) + 15))
                        prev_clip = self.screen.get_clip()
                        self.screen.set_clip(clip_rect)
                        if self.puzzle_key_img:
                            self.screen.blit(self.puzzle_key_img, (sx - key_w // 2, int(curr_y)))
                        self.screen.set_clip(prev_clip)
                    else:
                        angle = piece.get("turn_angle", 0.0)
                        turn_prog = piece.get("turn_progress", 1.0 if not piece.get("turning", False) else 0.0)
                        if handle_sprite:
                            yaw_rad = math.radians(90.0 * (1.0 - turn_prog))
                            scale_x = max(0.16, math.cos(yaw_rad))
                            cur_w = max(12, (int(76 * scale_x) // 4) * 4)
                            cur_h = 76
                            q_ang = int(round(angle / 6.0) * 6)
                            rot_key = (handle_sprite, cur_w, q_ang)
                            rotated_surf = self._key_rot_cache.get(rot_key)
                            if rotated_surf is None:
                                scaled_handle = pygame.transform.smoothscale(handle_sprite, (cur_w, cur_h))
                                rotated_surf = pygame.transform.rotozoom(scaled_handle, -q_ang, 1.0)
                                if has_disp:
                                    rotated_surf = rotated_surf.convert_alpha()
                                self._key_rot_cache[rot_key] = rotated_surf
                            rot_rect = rotated_surf.get_rect(center=(sx, sy))
                            self.screen.blit(rotated_surf, rot_rect)

        # Draw dragged key with golden glow
        if self.dragged_key and self.puzzle_key_img:
            self.screen.blit(self._key_drag_glow, (self.dragged_key["x"] - 8, self.dragged_key["y"] - 8))
            self.screen.blit(self.puzzle_key_img, (self.dragged_key["x"], self.dragged_key["y"]))
            pygame.draw.rect(self.screen, (250, 204, 21), (self.dragged_key["x"] - 2, self.dragged_key["y"] - 2, 52, 96), 2, border_radius=6)

        # Draw Solved Victory Card & Continue Button when all 6 keys are turned
        if self.key_puzzle_solved_time > 0 or getattr(self, 'key_puzzle_all_placed', False):
            card_w, card_h = 560, 160
            card_x = box_x + (box_w - card_w) // 2
            card_y = box_y + (box_h - card_h) // 2
            self.screen.blit(self._key_solved_card, (card_x, card_y))

            s_font = get_font("Comic Sans MS", 20, bold=True)
            if getattr(self, 'is_map12', False):
                h_text = "HELM UNLOCKED! RAFT READY!"
                sub_text = "All 6 elemental rudders aligned! The Lotus Raft is untethered!"
                btn_text = "Continue to Lotus Raft"
            else:
                h_text = "ANCIENT LOCK SOLVED!"
                sub_text = "All 6 Golden Keys inserted! Double doors ready to open!"
                btn_text = "Open Double Doors"

            h_surf = s_font.render(h_text, True, (250, 204, 21))
            self.screen.blit(h_surf, (card_x + (card_w - h_surf.get_width()) // 2, card_y + 18))

            sub_font = get_font("Comic Sans MS", 13)
            sub_surf = sub_font.render(sub_text, True, (255, 255, 255))
            self.screen.blit(sub_surf, (card_x + (card_w - sub_surf.get_width()) // 2, card_y + 52))

            btn_w, btn_h = 320, 46
            btn_x = card_x + (card_w - btn_w) // 2
            btn_y = card_y + 92
            btn_rect = pygame.Rect(btn_x, btn_y, btn_w, btn_h)
            is_hover = btn_rect.collidepoint(self.cursor_pos)

            btn_bg = (34, 197, 94) if is_hover else (22, 101, 52)
            pygame.draw.rect(self.screen, btn_bg, btn_rect, border_radius=12)
            pygame.draw.rect(self.screen, (255, 255, 255), btn_rect, 2, border_radius=12)

            b_font = get_font("Comic Sans MS", 16, bold=True)
            b_surf = b_font.render(btn_text, True, (255, 255, 255))
            self.screen.blit(b_surf, b_surf.get_rect(center=btn_rect.center))
            self.key_puzzle_continue_btn_rect = btn_rect

        # Reset Button (pre-baked normal/hover)
        reset_rect = pygame.Rect(deck_x + (deck_w - 160) // 2, deck_y + deck_h - 55, 160, 38)
        is_hover = reset_rect.collidepoint(self.cursor_pos)
        r_btn = self._key_btn_cache.get(is_hover)
        if r_btn is None:
            r_btn = pygame.Surface((160, 38), pygame.SRCALPHA)
            pygame.draw.rect(r_btn, (255, 215, 0) if is_hover else (30, 41, 59), (0, 0, 160, 38), border_radius=8)
            pygame.draw.rect(r_btn, (218, 165, 32), (0, 0, 160, 38), 2, border_radius=8)
            btn_txt = get_font("Comic Sans MS", 13, bold=True).render("Reset Keys", True, (0, 0, 0) if is_hover else (255, 255, 255))
            r_btn.blit(btn_txt, btn_txt.get_rect(center=(80, 19)))
            if has_disp:
                r_btn = r_btn.convert_alpha()
            self._key_btn_cache[is_hover] = r_btn
        self.screen.blit(r_btn, reset_rect.topleft)
        self.reset_btn_rect = reset_rect

    # Legacy alias
    def draw_emblem_puzzle(self, skip_dim=False):
        self.draw_key_puzzle(skip_dim=skip_dim)

    # ============================================================
    # MAP 12: SCATTERED ADDITION EQUATION PUZZLE
    # ============================================================
    def init_addition_puzzle(self):
        """Initializes the scattered addition equation puzzle for Map 12.
        Students drag scattered stone runes (2 numbers, +, =, sum) into 5 slots
        to restore the balanced addition equation: [ Num ] [ + ] [ Num ] [ = ] [ Sum ].
        """
        self.addition_slots = []
        self.addition_pieces = []
        self.dragged_addition_piece = None
        self.addition_puzzle_solved = False
        self.addition_puzzle_solved_time = 0
        self.addition_is_correct = False
        self.addition_continue_btn_rect = None
        self.addition_reset_btn_rect = None

        addition_problems = [
            (3, 4, 7),
            (5, 4, 9),
            (6, 4, 10),
            (7, 5, 12),
            (8, 5, 13),
            (8, 6, 14),
            (9, 6, 15),
            (10, 5, 15),
            (8, 7, 15),
            (9, 7, 16),
            (9, 8, 17),
            (10, 8, 18),
            (12, 6, 18),
            (10, 10, 20),
        ]
        num1, num2, total = random.choice(addition_problems)
        self.addition_equation_target = (num1, num2, total)

        box_w, box_h = 860, 540
        box_x = (self.width - box_w) // 2
        box_y = (self.height - box_h) // 2

        # 5 Target Slots across the Altar
        slot_w, slot_h = 104, 104
        slot_gap = 26
        total_slots_w = 5 * slot_w + 4 * slot_gap
        slot_start_x = box_x + (box_w - total_slots_w) // 2
        slot_y = box_y + 130

        slot_hints = ["[ ? ]", "+", "[ ? ]", "=", "[ ? ]"]
        self.addition_slots = []
        for i in range(5):
            sx = slot_start_x + i * (slot_w + slot_gap)
            self.addition_slots.append({
                "id": i,
                "x": sx,
                "y": slot_y,
                "w": slot_w,
                "h": slot_h,
                "hint": slot_hints[i],
                "placed_piece_id": None
            })

        # 5 Pieces
        raw_pieces = [
            {"id": 0, "text": str(num1), "type": "num", "val": num1},
            {"id": 1, "text": "+", "type": "op", "val": "+"},
            {"id": 2, "text": str(num2), "type": "num", "val": num2},
            {"id": 3, "text": "=", "type": "eq", "val": "="},
            {"id": 4, "text": str(total), "type": "num", "val": total}
        ]

        shuffled_ids = [0, 1, 2, 3, 4]
        while True:
            random.shuffle(shuffled_ids)
            if shuffled_ids != [0, 1, 2, 3, 4] and shuffled_ids != [2, 1, 0, 3, 4] and shuffled_ids != [4, 3, 0, 1, 2]:
                break

        tray_y = box_y + 355
        self.addition_pieces = []
        for tray_idx, p_id in enumerate(shuffled_ids):
            p_data = raw_pieces[p_id].copy()
            px = slot_start_x + tray_idx * (slot_w + slot_gap)
            py = tray_y
            p_data.update({
                "x": px,
                "y": py,
                "w": slot_w,
                "h": slot_h,
                "home_x": px,
                "home_y": py,
                "slot_id": None,
                "is_placed": False
            })
            self.addition_pieces.append(p_data)

    def drop_addition_piece(self):
        if not self.dragged_addition_piece:
            return
        piece = self.dragged_addition_piece
        piece_cx = piece["x"] + piece["w"] // 2
        piece_cy = piece["y"] + piece["h"] // 2

        target_slot = None
        for slot in self.addition_slots:
            slot_rect = pygame.Rect(slot["x"] - 15, slot["y"] - 15, slot["w"] + 30, slot["h"] + 30)
            if slot_rect.collidepoint((piece_cx, piece_cy)):
                target_slot = slot
                break

        if target_slot:
            # If target slot occupied by another piece, swap or return home
            if target_slot["placed_piece_id"] is not None and target_slot["placed_piece_id"] != piece["id"]:
                other_piece = next((p for p in self.addition_pieces if p["id"] == target_slot["placed_piece_id"]), None)
                if other_piece:
                    if piece["slot_id"] is not None:
                        prev_slot = next((s for s in self.addition_slots if s["id"] == piece["slot_id"]), None)
                        if prev_slot:
                            prev_slot["placed_piece_id"] = other_piece["id"]
                            other_piece["slot_id"] = prev_slot["id"]
                            other_piece["x"] = prev_slot["x"]
                            other_piece["y"] = prev_slot["y"]
                            other_piece["is_placed"] = True
                    else:
                        other_piece["placed_piece_id"] = None
                        other_piece["slot_id"] = None
                        other_piece["x"] = other_piece["home_x"]
                        other_piece["y"] = other_piece["home_y"]
                        other_piece["is_placed"] = False

            # Free previous slot if different
            if piece["slot_id"] is not None and (target_slot["placed_piece_id"] != piece["id"]):
                for s in self.addition_slots:
                    if s["id"] == piece["slot_id"] and s["id"] != target_slot["id"]:
                        s["placed_piece_id"] = None

            # Snap into slot
            piece["x"] = target_slot["x"]
            piece["y"] = target_slot["y"]
            piece["slot_id"] = target_slot["id"]
            piece["is_placed"] = True
            target_slot["placed_piece_id"] = piece["id"]
            if hasattr(self, 'sound_snap') and self.sound_snap:
                try:
                    self.sound_snap.play()
                except Exception:
                    pass
        else:
            if piece["slot_id"] is not None:
                for s in self.addition_slots:
                    if s["id"] == piece["slot_id"]:
                        s["placed_piece_id"] = None
            piece["slot_id"] = None
            piece["is_placed"] = False
            piece["x"] = piece["home_x"]
            piece["y"] = piece["home_y"]

        self.dragged_addition_piece = None

    def reset_addition_puzzle(self):
        for slot in getattr(self, 'addition_slots', []):
            slot["placed_piece_id"] = None
        for piece in getattr(self, 'addition_pieces', []):
            piece["slot_id"] = None
            piece["is_placed"] = False
            piece["x"] = piece["home_x"]
            piece["y"] = piece["home_y"]
        self.addition_is_correct = False
        self.addition_puzzle_solved = False
        self.key_puzzle_all_placed = False
        self.dragged_addition_piece = None

    def update_addition_puzzle(self):
        if not (self.key_puzzle_active or getattr(self, 'emblem_puzzle_active', False)):
            return

        now = pygame.time.get_ticks()

        # Check if all 5 slots are filled
        all_filled = all(s["placed_piece_id"] is not None for s in getattr(self, 'addition_slots', []))
        if all_filled:
            id_to_p = {p["id"]: p for p in self.addition_pieces}
            slot_pieces = [id_to_p[s["placed_piece_id"]] for s in self.addition_slots]
            is_valid = False

            # Standard: a + b = c
            if slot_pieces[1]["text"] == "+" and slot_pieces[3]["text"] == "=":
                if slot_pieces[0]["type"] == "num" and slot_pieces[2]["type"] == "num" and slot_pieces[4]["type"] == "num":
                    if slot_pieces[0]["val"] + slot_pieces[2]["val"] == slot_pieces[4]["val"]:
                        is_valid = True
            # Reversed: c = a + b
            elif slot_pieces[1]["text"] == "=" and slot_pieces[3]["text"] == "+":
                if slot_pieces[0]["type"] == "num" and slot_pieces[2]["type"] == "num" and slot_pieces[4]["type"] == "num":
                    if slot_pieces[0]["val"] == slot_pieces[2]["val"] + slot_pieces[4]["val"]:
                        is_valid = True

            if is_valid:
                if not self.addition_is_correct:
                    self.addition_is_correct = True
                    self.addition_puzzle_solved = True
                    self.key_puzzle_all_placed = True
                    self.addition_puzzle_solved_time = now
                    if hasattr(self, 'sound_correct') and self.sound_correct:
                        try:
                            self.sound_correct.play()
                        except Exception:
                            pass
            else:
                self.addition_is_correct = False
        else:
            self.addition_is_correct = False

        # Gesture fist drag & drop handling
        if self.hand_detected and self.fist_closed:
            if not self.dragged_addition_piece and not self.addition_is_correct:
                for piece in reversed(getattr(self, 'addition_pieces', [])):
                    piece_rect = pygame.Rect(piece["x"], piece["y"], piece["w"], piece["h"])
                    if piece_rect.collidepoint(self.cursor_pos):
                        self.dragged_addition_piece = piece
                        self.drag_offset_x = piece["x"] - self.cursor_pos[0]
                        self.drag_offset_y = piece["y"] - self.cursor_pos[1]
                        break
            if self.dragged_addition_piece:
                self.dragged_addition_piece["x"] = self.cursor_pos[0] + getattr(self, 'drag_offset_x', 0)
                self.dragged_addition_piece["y"] = self.cursor_pos[1] + getattr(self, 'drag_offset_y', 0)
        else:
            if self.dragged_addition_piece:
                self.drop_addition_piece()

    def draw_addition_puzzle(self, skip_dim=False):
        if not (self.key_puzzle_active or getattr(self, 'emblem_puzzle_active', False)):
            return

        has_disp = pygame.display.get_surface() is not None
        if not skip_dim:
            self.screen.blit(self._ensure_q4_puzzle_dim(), (0, 0))

        box_w, box_h = 860, 540
        box_x = (self.width - box_w) // 2
        box_y = (self.height - box_h) // 2

        ped_sig = tuple((p["home_x"] - box_x, p["home_y"] - box_y, p["w"], p["h"]) for p in getattr(self, 'addition_pieces', []))
        panel_key = (box_w, box_h, ped_sig)
        if getattr(self, '_add_panel_surf', None) is None or getattr(self, '_add_panel_key', None) != panel_key:
            panel = pygame.Surface((box_w, box_h), pygame.SRCALPHA)
            pygame.draw.rect(panel, (15, 23, 42, 250), (0, 0, box_w, box_h), border_radius=16)
            pygame.draw.rect(panel, (218, 165, 32), (0, 0, box_w, box_h), 3, border_radius=16)

            title_font = get_font("Comic Sans MS", 22, bold=True)
            title_surf = title_font.render("ANCIENT LOTUS RAFT HELM PUZZLE", True, (255, 215, 0))
            panel.blit(title_surf, ((box_w - title_surf.get_width()) // 2, 12))

            sub_font = get_font("Comic Sans MS", 13)
            sub_text = "The rudder runes were scattered by the rapids! Arrange them into a correct addition equation:"
            sub_surf = sub_font.render(sub_text, True, (203, 213, 225))
            panel.blit(sub_surf, ((box_w - sub_surf.get_width()) // 2, 44))

            altar_rel = pygame.Rect(25, 75, box_w - 50, 185)
            pygame.draw.rect(panel, (10, 18, 30, 220), altar_rel, border_radius=12)
            pygame.draw.rect(panel, (56, 189, 248, 140), altar_rel, 2, border_radius=12)

            deck_lbl_font = get_font("Comic Sans MS", 12, bold=True)
            deck_lbl = deck_lbl_font.render("ANCIENT EQUATION PEDESTAL", True, (148, 163, 184))
            panel.blit(deck_lbl, (altar_rel.x + 16, altar_rel.y + 10))

            tray_rel = pygame.Rect(25, 280, box_w - 50, 225)
            pygame.draw.rect(panel, (12, 22, 36, 220), tray_rel, border_radius=12)
            pygame.draw.rect(panel, (218, 165, 32, 160), tray_rel, 2, border_radius=12)

            tray_lbl = deck_lbl_font.render("SCATTERED RUNE TABLETS (DRAG TO SLOTS)", True, (250, 204, 21))
            panel.blit(tray_lbl, (tray_rel.x + 16, tray_rel.y + 10))

            for rx, ry, pw, ph in ped_sig:
                ped_rect = pygame.Rect(rx + 6, ry + 6, pw - 12, ph - 12)
                pygame.draw.rect(panel, (19, 30, 46), ped_rect, border_radius=10)
                pygame.draw.rect(panel, (51, 65, 85), ped_rect, 1, border_radius=10)

            vc_s = pygame.Surface((580, 180), pygame.SRCALPHA)
            pygame.draw.rect(vc_s, (15, 23, 42, 252), (0, 0, 580, 180), border_radius=16)
            pygame.draw.rect(vc_s, (34, 197, 94), (0, 0, 580, 180), 3, border_radius=16)

            if has_disp:
                panel = panel.convert_alpha()
                vc_s = vc_s.convert_alpha()
            self._add_panel_surf = panel
            self._add_panel_key = panel_key
            self._add_victory_card = vc_s
            self._add_slot_surf_cache = {}
            hint_font_pre = get_font("Comic Sans MS", 28, bold=True)
            for slot in getattr(self, 'addition_slots', []):
                sw, sh = slot["w"], slot["h"]
                for is_emp in (True, False):
                    h_str = slot["hint"] if is_emp else ""
                    for p_step in range(-2, 3):
                        sk = (sw, sh, h_str, is_emp, p_step)
                        if sk not in self._add_slot_surf_cache:
                            ss = pygame.Surface((sw, sh), pygame.SRCALPHA)
                            pygame.draw.rect(ss, (24, 34, 52), (0, 0, sw, sh), border_radius=12)
                            pygame.draw.rect(ss, (56, 189, 248) if is_emp else (34, 197, 94), (0, 0, sw, sh), max(1, 2 + p_step), border_radius=12)
                            if is_emp:
                                hs = hint_font_pre.render(h_str, True, (71, 85, 105))
                                ss.blit(hs, hs.get_rect(center=(sw // 2, sh // 2)))
                            if has_disp:
                                ss = ss.convert_alpha()
                            self._add_slot_surf_cache[sk] = ss
            self._add_piece_surf_cache = {}
            self._add_drag_glow_cache = {}
            self._add_rst_btn_cache = {}
            for hov_state in (False, True):
                rb = pygame.Surface((140, 36), pygame.SRCALPHA)
                pygame.draw.rect(rb, (234, 179, 8) if hov_state else (30, 41, 59), (0, 0, 140, 36), border_radius=8)
                pygame.draw.rect(rb, (218, 165, 32), (0, 0, 140, 36), 2, border_radius=8)
                rs = get_font("Comic Sans MS", 12, bold=True).render("Reset Runes", True, (0, 0, 0) if hov_state else (255, 255, 255))
                rb.blit(rs, rs.get_rect(center=(70, 18)))
                if has_disp:
                    rb = rb.convert_alpha()
                self._add_rst_btn_cache[hov_state] = rb

        self.screen.blit(self._add_panel_surf, (box_x, box_y))

        # Draw 5 Slots (pre-baked per state/pulse)
        slot_cache = self._add_slot_surf_cache
        hint_font = get_font("Comic Sans MS", 28, bold=True)
        for slot in getattr(self, 'addition_slots', []):
            sw, sh = slot["w"], slot["h"]
            is_empty = slot["placed_piece_id"] is None
            pulse = int(math.sin(self.frame_counter * 0.1 + slot["id"]) * 2)
            s_key = (sw, sh, slot["hint"] if is_empty else "", is_empty, pulse)
            s_surf = slot_cache.get(s_key)
            if s_surf is None:
                s_surf = pygame.Surface((sw, sh), pygame.SRCALPHA)
                pygame.draw.rect(s_surf, (24, 34, 52), (0, 0, sw, sh), border_radius=12)
                glow_color = (56, 189, 248) if is_empty else (34, 197, 94)
                pygame.draw.rect(s_surf, glow_color, (0, 0, sw, sh), max(1, 2 + pulse), border_radius=12)
                if is_empty:
                    h_surf = hint_font.render(slot["hint"], True, (71, 85, 105))
                    s_surf.blit(h_surf, h_surf.get_rect(center=(sw // 2, sh // 2)))
                if has_disp:
                    s_surf = s_surf.convert_alpha()
                slot_cache[s_key] = s_surf
            self.screen.blit(s_surf, (slot["x"], slot["y"]))

        # Status text
        status_font = get_font("Comic Sans MS", 13, bold=True)
        all_filled = all(s["placed_piece_id"] is not None for s in getattr(self, 'addition_slots', []))
        if all_filled:
            if getattr(self, 'addition_is_correct', False):
                status_txt = status_font.render("Perfect! The addition equation is balanced and correct!", True, (34, 197, 94))
            else:
                status_txt = status_font.render("Equation not balanced yet! Try swapping the numbers or sum.", True, (251, 191, 36))
        else:
            status_txt = status_font.render("Drag each rune tablet into an altar pedestal to build: [Number] + [Number] = [Sum]", True, (147, 197, 253))
        self.screen.blit(status_txt, (box_x + 41, box_y + 315))

        # Draw Pieces (memoized card surfaces — zero per-frame Surface allocation!)
        num_font = get_font("Comic Sans MS", 36, bold=True)
        sym_font = get_font("Comic Sans MS", 44, bold=True)
        p_cache = self._add_piece_surf_cache

        def get_piece_surf(p, is_hover=False, is_dragged=False):
            pw, ph = p["w"], p["h"]
            sh_dy = 8 if is_dragged else 4
            k = (p["type"], p["text"], pw, ph, is_hover, is_dragged)
            cs = p_cache.get(k)
            if cs is None:
                cs = pygame.Surface((pw + 4, ph + sh_dy + 2), pygame.SRCALPHA)
                pygame.draw.rect(cs, (8, 12, 20), (3, sh_dy, pw, ph), border_radius=14)
                if p["type"] == "num":
                    c_bg = (30, 41, 59) if not is_hover else (51, 65, 85)
                    b_col = (250, 204, 21)
                    t_surf = num_font.render(p["text"], True, (253, 224, 71))
                elif p["type"] == "op":
                    c_bg = (12, 74, 110) if not is_hover else (3, 105, 161)
                    b_col = (56, 189, 248)
                    t_surf = sym_font.render("+", True, (224, 242, 254))
                else:
                    c_bg = (15, 76, 92) if not is_hover else (19, 99, 120)
                    b_col = (45, 212, 191)
                    t_surf = sym_font.render("=", True, (204, 251, 241))
                pygame.draw.rect(cs, c_bg, (0, 0, pw, ph), border_radius=14)
                pygame.draw.rect(cs, b_col, (0, 0, pw, ph), 3 if not is_dragged else 4, border_radius=14)
                cs.blit(t_surf, t_surf.get_rect(center=(pw // 2, ph // 2)))
                if has_disp:
                    cs = cs.convert_alpha()
                p_cache[k] = cs
            return cs

        cx_m, cy_m = self.cursor_pos
        for piece in getattr(self, 'addition_pieces', []):
            if piece is not self.dragged_addition_piece:
                px, py, pw, ph = int(piece["x"]), int(piece["y"]), piece["w"], piece["h"]
                is_hov = (px <= cx_m < px + pw) and (py <= cy_m < py + ph)
                self.screen.blit(get_piece_surf(piece, is_hover=is_hov, is_dragged=False), (px, py))

        # Draw Dragged Piece on top (cached glow surface — zero per-frame allocation!)
        if self.dragged_addition_piece:
            p = self.dragged_addition_piece
            pw, ph = p["w"], p["h"]
            glow_surf = self._add_drag_glow_cache.get((pw, ph))
            if glow_surf is None:
                glow_surf = pygame.Surface((pw + 24, ph + 24), pygame.SRCALPHA)
                pygame.draw.rect(glow_surf, (255, 215, 0, 75), (0, 0, pw + 24, ph + 24), border_radius=18)
                if has_disp:
                    glow_surf = glow_surf.convert_alpha()
                self._add_drag_glow_cache[(pw, ph)] = glow_surf
            px, py = int(p["x"]), int(p["y"])
            self.screen.blit(glow_surf, (px - 12, py - 12))
            self.screen.blit(get_piece_surf(p, is_hover=True, is_dragged=True), (px, py))

        # Reset Button in bottom right (cached)
        reset_w, reset_h = 140, 36
        reset_x = box_x + box_w - reset_w - 40
        reset_y = box_y + box_h - reset_h - 18
        reset_rect = pygame.Rect(reset_x, reset_y, reset_w, reset_h)
        is_reset_hov = reset_rect.collidepoint(self.cursor_pos)
        rst_btn = self._add_rst_btn_cache.get(is_reset_hov)
        if rst_btn is None:
            rst_btn = pygame.Surface((reset_w, reset_h), pygame.SRCALPHA)
            pygame.draw.rect(rst_btn, (234, 179, 8) if is_reset_hov else (30, 41, 59), (0, 0, reset_w, reset_h), border_radius=8)
            pygame.draw.rect(rst_btn, (218, 165, 32), (0, 0, reset_w, reset_h), 2, border_radius=8)
            rst_surf = get_font("Comic Sans MS", 12, bold=True).render("Reset Runes", True, (0, 0, 0) if is_reset_hov else (255, 255, 255))
            rst_btn.blit(rst_surf, rst_surf.get_rect(center=(reset_w // 2, reset_h // 2)))
            if has_disp:
                rst_btn = rst_btn.convert_alpha()
            self._add_rst_btn_cache[is_reset_hov] = rst_btn
        self.screen.blit(rst_btn, reset_rect.topleft)
        self.addition_reset_btn_rect = reset_rect

        # Solved Victory Card Overlay
        if getattr(self, 'addition_is_correct', False):
            card_w, card_h = 580, 180
            card_x = box_x + (box_w - card_w) // 2
            card_y = box_y + (box_h - card_h) // 2
            self.screen.blit(self._add_victory_card, (card_x, card_y))

            id_to_p = {p["id"]: p for p in self.addition_pieces}
            slot_pieces = [id_to_p.get(s.get("placed_piece_id")) for s in self.addition_slots]
            if all(p is not None for p in slot_pieces):
                eq_str = f"{slot_pieces[0]['text']} {slot_pieces[1]['text']} {slot_pieces[2]['text']} {slot_pieces[3]['text']} {slot_pieces[4]['text']}"
            else:
                n1, n2, tot = getattr(self, 'addition_equation_target', (7, 5, 12))
                eq_str = f"{n1} + {n2} = {tot}"

            v_title_font = get_font("Comic Sans MS", 20, bold=True)
            v_title = v_title_font.render("EQUATION RESTORED! HELM UNLOCKED!", True, (250, 204, 21))
            self.screen.blit(v_title, (card_x + (card_w - v_title.get_width()) // 2, card_y + 16))

            v_sub_font = get_font("Comic Sans MS", 15, bold=True)
            v_sub = v_sub_font.render(f"{eq_str} is Balanced & Correct!", True, (56, 189, 248))
            self.screen.blit(v_sub, (card_x + (card_w - v_sub.get_width()) // 2, card_y + 50))

            v_desc_font = get_font("Comic Sans MS", 12)
            v_desc = v_desc_font.render("Guardian Bromen untethered the Lotus Raft for your voyage!", True, (255, 255, 255))
            self.screen.blit(v_desc, (card_x + (card_w - v_desc.get_width()) // 2, card_y + 78))

            btn_w, btn_h = 320, 46
            btn_x = card_x + (card_w - btn_w) // 2
            btn_y = card_y + 114
            btn_rect = pygame.Rect(btn_x, btn_y, btn_w, btn_h)
            is_hover = btn_rect.collidepoint(self.cursor_pos)

            btn_bg = (34, 197, 94) if is_hover else (22, 101, 52)
            pygame.draw.rect(self.screen, btn_bg, btn_rect, border_radius=12)
            pygame.draw.rect(self.screen, (255, 255, 255), btn_rect, 2, border_radius=12)

            btn_font = get_font("Comic Sans MS", 16, bold=True)
            btn_surf = btn_font.render("Continue to Lotus Raft", True, (255, 255, 255))
            self.screen.blit(btn_surf, btn_surf.get_rect(center=btn_rect.center))
            self.addition_continue_btn_rect = btn_rect

    def draw_bromen_dialog(self):
        self.screen.blit(self._dialog_dim_150, (0, 0))

        box_w, box_h = 780, 380
        box_x = (self.width - box_w) // 2
        box_y = (self.height - box_h) // 2

        dialog_rect = pygame.Rect(box_x, box_y, box_w, box_h)
        pygame.draw.rect(self.screen, (15, 23, 42), dialog_rect, border_radius=16)
        pygame.draw.rect(self.screen, (218, 165, 32), dialog_rect, 3, border_radius=16)
        pygame.draw.rect(self.screen, (255, 215, 0), dialog_rect.inflate(-6, -6), 1, border_radius=12)

        mentor = get_mentor_script(self.map_name, self.player_name)
        m_name = mentor.get("mentor_name", "Temple Elder")
        m_role = mentor.get("mentor_title", "Master Floodgate Altar")

        header_font = self.get_ui_font(24, bold=True)
        q_font = self.get_ui_font(19, bold=True)

        speaker_name = f"{m_name} (Lotus Raft Guardian)" if getattr(self, 'is_map12', False) else f"{m_name} ({m_role})"
        speaker_surf = header_font.render(speaker_name, True, (218, 165, 32))
        self.screen.blit(speaker_surf, (box_x + 28, box_y + 20))
        pygame.draw.line(self.screen, (218, 165, 32), (box_x + 28, box_y + 54), (box_x + speaker_surf.get_width() + 28, box_y + 54), 2)

        tot = len(self.quiz_stations) if hasattr(self, 'quiz_stations') and self.quiz_stations else 6
        if self.bromen_dialogue_state == 1:
            if getattr(self, 'is_map12', False):
                line1 = "Halt, young voyager! The Lotus Raft is safely moored."
                line2 = f"The canal is not yet full enough to carry us across the rapids."
                line3 = f"Open all {tot} Aqueduct Sluices in the temple chambers! ({len(self.answered_stations)}/{tot} Sluices Opened)"
                btn_text = "I will go open the sluices!"
            else:
                line1 = "Halt, brave diver! The master floodgate and double doors remain sealed."
                line2 = f"You must first collect all {tot} Golden Keys from the Water Guardians."
                line3 = f"Return here once all chambers are cleared! (Current: {len(self.answered_stations)}/{tot} Keys)"
                btn_text = "I will search for the keys"
        else:
            if getattr(self, 'is_map12', False):
                line1 = f"Marvelous! All {tot} Aqueduct Sluices are open and the canal is full!"
                line2 = "Before we sail, the ancient rudder equation was scattered by the rapids!"
                line3 = "Arrange the scattered runes into a correct addition equation to unlock the helm!"
                btn_text = "Solve Addition Puzzle"
            else:
                line1 = f"Excellent, {self.player_name}! You have collected all {tot} Golden Keys."
                line2 = "To unlock the sanctuary doors, insert and turn each key into its lock slot"
                line3 = "on the Ancient Lock Block. Are you ready?"
                btn_text = "Unlock Ancient Key Box"

        y_text = box_y + 75
        for line in [line1, line2, line3]:
            txt_surf = q_font.render(line, True, (255, 255, 255))
            self.screen.blit(txt_surf, (box_x + 28, y_text))
            y_text += 32

        button_w, button_h = 340, 52
        button_x = box_x + (box_w - button_w) // 2
        button_y = box_y + 300
        btn_rect = pygame.Rect(button_x, button_y, button_w, button_h)
        is_hovered = btn_rect.collidepoint(self.cursor_pos)

        if is_hovered:
            bg_color = (255, 215, 0)
            text_color = (0, 0, 0)
        else:
            bg_color = (30, 41, 59)
            text_color = (255, 255, 255)

        pygame.draw.rect(self.screen, bg_color, btn_rect, border_radius=14)
        pygame.draw.rect(self.screen, (255, 255, 255) if is_hovered else (218, 165, 32), btn_rect, 2, border_radius=14)

        btn_font = self.get_ui_font(20, bold=True)
        c_surf = btn_font.render(btn_text, True, text_color)
        c_rect = c_surf.get_rect(center=btn_rect.center)
        self.screen.blit(c_surf, c_rect)

        self.bromen_btn_rect = btn_rect

    def wrap_text(self, text, font, max_width):
        from core.font_manager import wrap_multiline_text
        return wrap_multiline_text(text, font, max_width)

    def get_ui_font(self, size, bold=False):
        """Returns a high-legibility system font for UI elements"""
        from core.font_manager import get_font
        return get_font(["Segoe UI", "Tahoma", "Verdana", "Calibri", "Arial", "Comic Sans MS"], size, bold=bold)

    def draw_offscreen_compass_pointer(self):
        """Draw Active Objective NPC Indicator and Off-Screen Compass Pointer for Quarter 4"""
        from core.settings_manager import is_objective_finder_enabled
        if not is_objective_finder_enabled():
            return

        target_info = None

        # 1. Target Determination
        if self.quiz_state == 0:
            active_target_idx = None
            for s_idx in sorted(self.quiz_stations.keys()):
                if s_idx not in self.answered_stations:
                    active_target_idx = s_idx
                    break
            if active_target_idx is not None:
                st_x, st_y = self.quiz_stations[active_target_idx]
                npc_name = self.station_npcs.get(active_target_idx, {}).get("name", f"Guardian {active_target_idx}")
                target_info = (st_x, st_y, npc_name)
            elif getattr(self, 'is_map12', False):
                if getattr(self, 'raft_state', None) in ["docked_west", "ready_to_sail"]:
                    target_info = (30, 9, "Lotus Platform")
                else:
                    target_info = (48, 8, "Exit Portal")
            elif self.npc_bromen_found and not (self.key_puzzle_solved or self.emblem_puzzle_solved):
                target_info = (self.npc_bromen_tile_x, self.npc_bromen_tile_y, "Bromen (Ancient Lock Block)")

        if target_info:
            st_x, st_y, npc_name = target_info
            screen_npc_x = (st_x * TILE_SIZE - self.camera_x) * ZOOM
            screen_npc_y = (st_y * TILE_SIZE - self.camera_y) * ZOOM

            # Off-Screen Directional Compass Pointer (Guides Grade 2 student when target is off-screen)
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

        # 2. Exit Portal Compass Pointer (When stage is completed)
        if self.quiz_state == 6 and self.portals:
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

        t_font = self.get_ui_font(26, bold=True)
        msg_font = self.get_ui_font(19, bold=True)
        btn_font = self.get_ui_font(19, bold=True)

        title = t_font.render("TIME'S UP!", True, (239, 68, 68))
        self.screen.blit(title, title.get_rect(center=(box_x + box_w // 2, box_y + 42)))

        m1 = msg_font.render("Your 10-minute stage time limit has expired.", True, (255, 255, 255))
        m2 = msg_font.render("Would you like to try again or return to Stage Select?", True, (203, 213, 225))
        self.screen.blit(m1, m1.get_rect(center=(box_x + box_w // 2, box_y + 105)))
        self.screen.blit(m2, m2.get_rect(center=(box_x + box_w // 2, box_y + 145)))

        # Button 1: Retry Quarter
        retry_rect = pygame.Rect(box_x + 50, box_y + 225, 260, 50)
        r_hov = retry_rect.collidepoint(self.cursor_pos)
        pygame.draw.rect(self.screen, (245, 158, 11) if r_hov else (30, 41, 59), retry_rect, border_radius=12)
        pygame.draw.rect(self.screen, (255, 255, 255), retry_rect, 2, border_radius=12)
        r_txt = btn_font.render("Retry Quarter", True, (15, 23, 42) if r_hov else (255, 255, 255))
        self.screen.blit(r_txt, r_txt.get_rect(center=retry_rect.center))

        # Button 2: Return to Stage Select
        exit_rect = pygame.Rect(box_x + box_w - 310, box_y + 225, 260, 50)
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
        self._fg_trees_surface = None
        self._puzzle_backdrop_surf = None
        self._key_panel_surf = None
        self._add_panel_surf = None
        if hasattr(self, '_scaled_tile_cache'):
            self._scaled_tile_cache.clear()
        if hasattr(self, '_scaled_sprite_cache'):
            self._scaled_sprite_cache.clear()
        if hasattr(self, '_wake_surf_cache'):
            self._wake_surf_cache.clear()
        from core.font_manager import trim_transient_font_caches
        trim_transient_font_caches()
        cv2.destroyAllWindows()