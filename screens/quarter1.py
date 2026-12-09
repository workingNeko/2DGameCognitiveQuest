# screens/quarter1.py - Quarter 1 Map Handler

import pygame
import os
import sys
import cv2
import numpy as np
import time
import math
import random
from .map_loader import MapLoader
from core.camera_system import LoLCamera
from core.font_manager import get_font
from core.paths import get_base_dir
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


# Import db - safe import in case db modules are missing
try:
    from db import db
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

# Portal settings
PORTAL_SIZES = {
    'right': (3, 3),  # 3 tiles wide, 3 tiles tall (square)
    'left': (2, 3),  # 2 tile wide, 3 tiles tall (vertical strip)
    'up': (3, 3),  # 3 tiles wide, 3 tiles tall (square)
    'down': (3, 2)  # 3 tiles wide, 2 tile tall (horizontal strip)
}


class Quarter1:
    def __init__(self, screen, main_menu, map_name, summative_num=1):
        self.screen = screen
        self.main_menu = main_menu
        self.width, self.height = screen.get_size()
        self.map_name = map_name  # 'map1.txt' or 'map2.txt'
        self.summative_num = summative_num
        self.is_quiz_map = any(m in self.map_name.lower() for m in ["map1", "map2", "map3"])

        # Resolve Student Player Name for Character HUD
        self.player_name = "Student"
        if hasattr(self.main_menu, 'selected_student') and self.main_menu.selected_student:
            st = self.main_menu.selected_student
            full = f"{st.get('first_name', '')} {st.get('last_name', '')}".strip()
            self.player_name = full or st.get('first_name') or st.get('name', 'Student')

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

        # Cognitive Jigsaw Puzzle Subsystem (Normal In-Engine Puzzle)
        self.jigsaw_puzzle = None

        # 3-Star Victory Report Card & Celebration Particles
        from core.report_card import VictoryReportCard, CelebrationParticleSystem
        self.celebration_particles = CelebrationParticleSystem()
        self.victory_card = VictoryReportCard(self.screen, self.width, self.height, self.main_menu,
                                              quarter_id="quarter1",
                                              replay_callback=self.restart_level,
                                              continue_callback=self.finish_and_return_to_hub)

        # Universal RPG Quest Question Dialog
        from core.quiz_dialog import RPGQuizDialog
        self.quiz_dialog = RPGQuizDialog(self.screen, self.width, self.height, getattr(self.main_menu, 'audio_manager', None))
        self.eliminated_choices = set()

        # Master NPC Dialogue & Instruction Modal System
        from core.npc_dialog_system import InstructionModal, NPCGreetingDialog
        from core.npc_scripts import get_map_instructions, get_station_script, get_mentor_script
        self.instruction_modal = InstructionModal(self.screen, self.width, self.height, getattr(self.main_menu, 'audio_manager', None))
        self.greeting_dialog = NPCGreetingDialog(self.screen, self.width, self.height, getattr(self.main_menu, 'audio_manager', None))

        # Dynamic Hierarchy Pathfinder & Starlight Visual Trail Guide
        from core.pathfinder_guide import QuestPathfinderGuide
        self.path_guide = QuestPathfinderGuide(self, quarter_id="quarter1", theme="forest")

        # Performance Caches
        self._scaled_tile_cache = {}
        self._scaled_sprite_cache = {}
        self._dim_overlay = None

        # Visual Effects & Dust Footsteps
        self.dust_particles = DustParticleSystem(max_particles=30)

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

        self.NPC_PATH_BALL = os.path.join(
            self.BASE_DIR,
            "assets",
            "images",
            "sprites",
            "objects",
            "NPC",
            "Ball"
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

            # Scan map for quiz stations 1, 2, 3, 4, 5
            self.quiz_stations = {}
            for y, row in enumerate(self.game_map):
                for x, c in enumerate(row):
                    if c in ['1', '2', '3', '4', '5']:
                        num = int(c)
                        self.quiz_stations[num] = (x, y)
                        print(f"[LOC] Quiz Station {num} found at: ({x}, {y})")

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
        self.WALKABLE_TILES = {"G", "#", "1", "2", "3", "4", "5", "6", "7", "8", "P", "B", "r", "l", "u", "d"}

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
            theme="sanctuary",
            position="bottom_right",
            margin_y=18,
        )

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
        self.npc_oldman_left_sprites = []
        self.npc_oldman_right_sprites = []
        self.npc_oldman_up_sprites = []
        self.npc_oldman_down_sprites = []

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

        # ============================================================
        # LOAD STATIC NPC SPRITES
        # ============================================================
        self.load_static_npc_sprites()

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

        # Overwrite Old Man position to Quiz Station 1 for map1.txt quiz sequence
        self.locked_portals = []
        self.shape_npcs = {}
        self.active_shape_id = None

        if self.is_quiz_map and hasattr(self, 'quiz_stations'):
            if self.map_name.lower() not in ['map1.txt', 'map2.txt', 'map3.txt']:
                self.npc_oldman_found = False  # Disable single ball NPC
            
            # Old Man Riddle state
            self.oldman_state = 0  # 0: idle, 10: warning, 11: riddle, 12: wrong, 13: correct, 14: final speech, 20: warning map3
            self.oldman_riddle_answered = False
            self.oldman_interaction_cooldown = 0.0
            
            # Pool of 10 Shape Riddles for Map 1 Old Man
            self.oldman_riddle_pool = [
                {
                    "riddle": "I am perfectly round with no straight lines. I have no corners and no beginning or end. You can see me on a coin, a clock, or a wheel. What am I?",
                    "choices": ["A. Triangle", "B. Square", "C. Circle", "D. Rectangle"],
                    "correct": 2,
                    "shape_name": "Circle"
                },
                {
                    "riddle": "I have four straight sides that are all equal in length. I have four sturdy corners like a box or a picture frame. What am I?",
                    "choices": ["A. Circle", "B. Square", "C. Triangle", "D. Star"],
                    "correct": 1,
                    "shape_name": "Square"
                },
                {
                    "riddle": "I have exactly three straight sides and three pointy corners, just like a slice of pizza or the roof of a house. What am I?",
                    "choices": ["A. Rectangle", "B. Circle", "C. Triangle", "D. Diamond"],
                    "correct": 2,
                    "shape_name": "Triangle"
                },
                {
                    "riddle": "I have four straight sides. My opposite sides are equal in length, with two long sides and two short sides like a door. What am I?",
                    "choices": ["A. Rectangle", "B. Triangle", "C. Circle", "D. Heart"],
                    "correct": 0,
                    "shape_name": "Rectangle"
                },
                {
                    "riddle": "I am a square standing tall on one of my sharp points. You can see me dancing high in the wind as a kite. What am I?",
                    "choices": ["A. Star", "B. Diamond", "C. Circle", "D. Rectangle"],
                    "correct": 1,
                    "shape_name": "Diamond"
                },
                {
                    "riddle": "I have five pointy tips shining bright like crystals in the night sky. Children make a wish upon me. What am I?",
                    "choices": ["A. Star", "B. Triangle", "C. Square", "D. Diamond"],
                    "correct": 0,
                    "shape_name": "Star"
                },
                {
                    "riddle": "I have two curved bumps on top that meet in a point at the bottom. I am the universal symbol of love and caring. What am I?",
                    "choices": ["A. Circle", "B. Square", "C. Heart", "D. Triangle"],
                    "correct": 2,
                    "shape_name": "Heart"
                },
                {
                    "riddle": "I am shaped like a stretched-out circle. I am smooth and curved with no corners, just like an egg. What am I?",
                    "choices": ["A. Oval", "B. Square", "C. Diamond", "D. Triangle"],
                    "correct": 0,
                    "shape_name": "Oval"
                },
                {
                    "riddle": "I am what you get when you slice a full circle straight down the middle into two equal parts. What am I?",
                    "choices": ["A. Quarter Circle", "B. Half Circle", "C. Triangle", "D. Square"],
                    "correct": 1,
                    "shape_name": "Half Circle"
                },
                {
                    "riddle": "When a whole circle is cut into four equal pieces for sharing, I am just one of those four pieces. What am I?",
                    "choices": ["A. Half Circle", "B. Quarter Circle", "C. Rectangle", "D. Triangle"],
                    "correct": 1,
                    "shape_name": "Quarter Circle"
                }
            ]
            self.selected_riddle = random.choice(self.oldman_riddle_pool)
            
            shape_names = {
                1: "circle",
                2: "heart",
                3: "square",
                4: "star",
                5: "diamond"
            }
            for num, pos in self.quiz_stations.items():
                if num in shape_names:
                    self.shape_npcs[num] = {
                        "id": num,
                        "name": shape_names[num],
                        "tile_x": pos[0],
                        "tile_y": pos[1],
                        "x": pos[0] * TILE_SIZE,
                        "y": pos[1] * TILE_SIZE,
                        "answered": False
                    }
                    print(f"[NPC] Spawned Shape NPC {num}: {shape_names[num]} at ({pos[0]}, {pos[1]})")
        else:
            self.npc_oldman_found = False

        # Shape Quiz state variables
        self.quiz_state = 0  # 0: waiting proximity, 1: dialog Q, 2: wrong try again, 3: correct phrase transition, 4: pathfinding walking, 5: final speech, 6: quiz complete
        self.quiz_station_index = 1  # current station (1-5)
        self.current_question_index = 0
        self.selected_choice_index = -1  # choice highlighted
        self.speed_boost_timer = 0.0
        self.speed_sparkles = []

        # Seamless portal warp transition variables
        self.warp_out_active = False
        self.warp_out_timer = 0.0
        self.warp_out_duration = 0.65

        # Shape NPC animations
        self.shape_npc_anim_frame = 0
        self.shape_npc_anim_timer = 0

        # Station Standby Directions
        if "map2" in self.map_name.lower():
            self.station_directions = {
                1: "left",
                2: "up",
                3: "left",
                4: "left",
                5: "right"
            }
        elif "map3" in self.map_name.lower():
            self.station_directions = {
                1: "right",
                2: "right",
                3: "right",
                4: "left",
                5: "left"
            }
        else:
            self.station_directions = {
                1: "right",
                2: "left",
                3: "left",
                4: "down",
                5: "left"
            }
        self.npc_oldman_dir = self.station_directions.get(1, "right")

        # Snap camera directly to player spawn
        self.lol_camera.snap_to(self.player_x, self.player_y, TILE_SIZE, self.MAP_WIDTH, self.MAP_HEIGHT)
        self.camera_x = self.lol_camera.camera_x
        self.camera_y = self.lol_camera.camera_y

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

        self.title_text = "Geometry Forest"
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

        # Correct answer random responses
        self.current_correct_phrase = ""
        self.correct_phrases = [
            "Amazing! now let's go to the next one!",
            "That's great! Now to the next one!",
            "You're good at this, Now let's go to the next one!"
        ]

        # Old Man walking animations
        self.npc_oldman_anim_frame = 0
        self.npc_oldman_anim_timer = 0
        self.player_block_timer = 0
        self.npc_oldman_path = []

        # Cloud-authoritative Questions List (0..N active cloud questions)
        self.quiz_questions = []
        self.active_station_count = 0
        self.first_attempt_correct = {}
        self.question_attempts = {}

        # Sync questions strictly from the cloud / cloud cache
        self.load_database_questions()

        # ============================================================
        # LOAD PORTALS
        # ============================================================
        self.portals = []
        self.portal_frames_cache = self.load_portal_frames()
        self.load_static_portals()
        if self.is_quiz_map and self.active_station_count == 0:
            self.spawn_portals()

        # Teleport cooldown
        self.teleport_cooldown = 0
        self.TELEPORT_COOLDOWN_TIME = 1.0

        # Goal portal tracking - which portal completes the level
        all_portals = self.portals + self.locked_portals
        self.goal_portal_direction = all_portals[0].direction if all_portals else ('right' if self.is_quiz_map else 'up')

        # ============================================================
        # UI
        # ============================================================
        self.show_info = False
        self.font = get_font("Comic Sans MS", 16)
        self.small_font = get_font("Comic Sans MS", 12)

        # Clock for delta time
        self.clock = pygame.time.Clock()
        self.frame_counter = 0

        # Completion flag
        self.completed = False

        # Jigsaw puzzle state (map1.txt specific)
        self.puzzle_active = False
        self.puzzle_solved = False
        self.puzzle_pieces = []
        self.dragged_piece = None
        self.drag_offset_x = 0
        self.drag_offset_y = 0
        self.puzzle_solved_time = 0
        self.snap_sound = None
        self.success_sound = None
        
        # Jigsaw piece award animation state
        self.award_anim_active = False
        self.award_anim_start_time = 0
        self.award_piece_sprite = None
        self.generate_award_piece_sprite()
        self.load_shape_piece_images()
        
        # Bridge building & camera pan variables
        self.camera_pan_active = False
        self.camera_pan_start_time = 0
        self.pan_start_cam_x = 0
        self.pan_start_cam_y = 0
        self.bridge_spawned_in_pan = False
        self.bridge_warning_message = ""
        self.bridge_warning_timer = 0
        
        # Initialize bridge tiles on startup for map1.txt
        self.update_bridge_tiles()
        self.build_prerendered_map()
        if self.is_quiz_map and self.active_station_count == 0:
            self.show_bridge_warning("No Cloud Questions Set — Speak with the Old Man to unlock the Exit Portal!")
        
        # Load custom synthesized puzzle sound effects
        self.load_puzzle_sounds()

        print(f"[OK] Quarter1 initialized with map: {self.map_name}")
        print(f"   Goal portal: {self.goal_portal_direction}")
        print(f"   Portals loaded: {len(self.portals)}")

        # Automatically pop up map instructions at start
        student_name = "Student"
        if hasattr(self.main_menu, 'selected_student') and self.main_menu.selected_student:
            student_name = self.main_menu.selected_student.get('first_name', 'Student')
        inst_data = get_map_instructions("quarter1", self.map_name, student_name)
        self.instruction_modal.show(inst_data)

    def show_instructions(self):
        """Displays the map instructions modal with student context."""
        from core.npc_scripts import get_map_instructions
        student_name = "Student"
        if hasattr(self.main_menu, 'selected_student') and self.main_menu.selected_student:
            student_name = self.main_menu.selected_student.get('first_name', 'Student')
        inst_data = get_map_instructions("quarter1", self.map_name, student_name)
        if hasattr(self, 'instruction_modal'):
            self.instruction_modal.show(inst_data)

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
        self.quiz_stations = {}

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
                    # 'B' in Quarter 1 maps represents bridge tiles, not an NPC
                    continue
                elif marker == 'O':
                    if not self.is_quiz_map or self.map_name.lower() in ['map1.txt', 'map2.txt', 'map3.txt']:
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
        def load_tile(filename):
            path = os.path.join(self.OBJECTS_PATH, filename)
            try:
                image = pygame.image.load(path).convert_alpha()
                image = pygame.transform.scale(image, (TILE_SIZE, TILE_SIZE))
                return image
            except Exception:
                placeholder = pygame.Surface((TILE_SIZE, TILE_SIZE))
                placeholder.fill((34, 197, 94))
                return placeholder

        def load_large_tile(name, w_pixels, h_pixels):
            path = os.path.join(self.BASE_DIR, "assets", "images", "sprites", "objects", "tiles", "quarter1tiles", name)
            if os.path.exists(path):
                try:
                    img = pygame.image.load(path).convert_alpha()
                    return pygame.transform.scale(img, (w_pixels, h_pixels))
                except Exception as e:
                    print(f"Error loading large tile {name}: {e}")
            placeholder = pygame.Surface((w_pixels, h_pixels))
            placeholder.fill((150, 100, 100))
            return placeholder

        tiles = {}
        tiles["X"] = load_large_tile("obstacle1.png", 64, 96)
        tiles["Y"] = load_large_tile("obstacle2.png", 64, 96)
        tiles["Z"] = load_large_tile("obstacle3.png", 64, 96)

        tile_files = [
            ("#", "003.png"), ("G", "002.png"), ("1", "002.png"), ("2", "002.png"),
            ("3", "002.png"), ("4", "002.png"), ("5", "002.png"), ("6", "010.png"),
            ("7", "008.png"), ("8", "007.png"), ("+", "012.png"), ("-", "013.png"),
            ("/", "014.png"), ("*", "015.png"), ("T", "quarter1tiles/100.png"), ("W", "019.png"),
            ("w", "019.png"),
            ("!", "020.png"), ("@", "022.png"), (")", "021.png"), ("$", "026.png"),
            ("%", "025.png"), ("^", "027.png"), ("&", "023.png"), ("(", "024.png"),
            ("<", "028.png"), (">", "029.png"), (";", "030.png"), (":", "032.png"),
            ("P", "034.png"), ("C", "032.png"), ("S", "036.png"), ("R", "037.png"),
            ("E", "033.png"), ("|", "035.png"), ("D", "pyramid.png")
        ]

        for key, filename in tile_files:
            tiles[key] = load_tile(filename)

        def load_custom_tile(name):
            path = os.path.join(self.BASE_DIR, "assets", "images", "sprites", "objects", "tiles", "quarter1tiles", name)
            if os.path.exists(path):
                try:
                    img = pygame.image.load(path).convert_alpha()
                    return pygame.transform.scale(img, (TILE_SIZE, TILE_SIZE))
                except Exception as e:
                    print(f"Error loading custom tile {name}: {e}")
            placeholder = pygame.Surface((TILE_SIZE, TILE_SIZE))
            placeholder.fill((218, 165, 32)) # gold placeholder
            return placeholder

        tiles["B"] = load_custom_tile("brick_bridge.png")

        # Load 16 autotile images for walls ('T')
        self.autotile_images = {}
        autotile_dir = os.path.join(self.OBJECTS_PATH, "quarter1tiles")
        for idx in range(16):
            tile_path = os.path.join(autotile_dir, f"{idx}.png")
            if os.path.exists(tile_path):
                try:
                    img = pygame.image.load(tile_path).convert_alpha()
                    img = pygame.transform.scale(img, (TILE_SIZE, TILE_SIZE))
                    self.autotile_images[idx] = img
                except Exception as e:
                    print(f"Error loading autotile {idx}: {e}")

        return tiles

    def get_autotile_index(self, row, col):
        def is_wall(r, c):
            if r < 0 or r >= self.ROWS or c < 0 or c >= self.COLS:
                return True
            if r < len(self.render_map) and c < len(self.render_map[r]):
                return self.render_map[r][c] == 'T'
            return False

        n = 1 if is_wall(row - 1, col) else 0
        e = 1 if is_wall(row, col + 1) else 0
        s = 1 if is_wall(row + 1, col) else 0
        w = 1 if is_wall(row, col - 1) else 0

        val = n * 8 + e * 4 + s * 2 + w

        val_map = {
            0: 0,   # 0000 -> layout 0
            1: 1,   # 0001 -> layout 1
            2: 2,   # 0010 -> layout 2
            3: 3,   # 0011 -> layout 3
            4: 1,   # 0100 -> layout 1
            5: 1,   # 0101 -> layout 1
            6: 4,   # 0110 -> layout 4
            7: 6,   # 0111 -> layout 6
            8: 2,   # 1000 -> layout 2
            9: 5,   # 1001 -> layout 5
            10: 2,  # 1010 -> layout 2
            11: 13, # 1011 -> layout 13
            12: 14, # 1100 -> layout 14
            13: 7,  # 1101 -> layout 7
            14: 12, # 1110 -> layout 12
            15: 8   # 1111 -> layout 8
        }
        return val_map.get(val, 0)

    # ============================================================
    # DATABASE INTEGRATION
    # ============================================================
    def load_database_questions(self, questions_override=None):
        self.database_unit_id = None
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
                    questions_result = db.get_questions(quarter=1, summative=s_num, force_refresh=True)
                    mapped_questions = map_cloud_questions(
                        questions_result,
                        default_hint="Examine the geometric shapes and properties carefully!"
                    )
            except Exception as e:
                print(f"[WARN] Exception loading cloud questions for Quarter 1: {e}")

        # Strict error handler and ceiling: accepts up to 15 questions only
        from core.dynamic_quiz_manager import validate_and_clamp_questions
        mapped_questions = validate_and_clamp_questions(mapped_questions, quarter_num=1)

        # Dynamically allocate extra stations if webapp provides more questions
        if mapped_questions and len(mapped_questions) > len(self.quiz_stations):
            from core.dynamic_quiz_manager import allocate_dynamic_stations
            forbidden = set()
            if hasattr(self, 'player_x') and hasattr(self, 'player_y'):
                forbidden.add((int(self.player_x // TILE_SIZE), int(self.player_y // TILE_SIZE)))
            if hasattr(self, 'npc_oldman_tile_x') and hasattr(self, 'npc_oldman_tile_y'):
                forbidden.add((self.npc_oldman_tile_x, self.npc_oldman_tile_y))
            if hasattr(self, 'portals'):
                for p in self.portals:
                    tx = getattr(p, 'tile_x', getattr(p, 'x', 0))
                    ty = getattr(p, 'tile_y', getattr(p, 'y', 0))
                    forbidden.add((tx, ty))
            if self.map_name.lower() == 'map1.txt':
                # Strictly forbid bridge and eastern sanctuary island (Old Man & exit portal)
                # so question NPCs can NEVER spawn across the unbuilt bridge
                map_w = len(self.game_map[0]) if (self.game_map and len(self.game_map) > 0) else 54
                map_h = len(self.game_map) if self.game_map else 20
                for fx in range(36, map_w):
                    for fy in range(0, min(9, map_h)):
                        forbidden.add((fx, fy))
            self.quiz_stations = allocate_dynamic_stations(
                self.game_map,
                self.quiz_stations,
                len(mapped_questions),
                forbidden_tiles=forbidden
            )

        sorted_ids = sorted(self.quiz_stations.keys())
        active_count = min(len(sorted_ids), len(mapped_questions))
        active_ids = sorted_ids[:active_count]

        # Ensure shape_npcs is populated for all active IDs
        shape_names_pool = [
            "circle", "heart", "square", "star", "diamond",
            "hexagon", "triangle", "pentagon", "oval", "octagon",
            "crescent", "rhombus", "trapezoid", "cross", "gem"
        ]
        for num in active_ids:
            if num not in self.shape_npcs:
                pos = self.quiz_stations[num]
                sname = shape_names_pool[(num - 1) % len(shape_names_pool)]
                self.shape_npcs[num] = {
                    "id": num,
                    "name": sname,
                    "tile_x": pos[0],
                    "tile_y": pos[1],
                    "x": pos[0] * TILE_SIZE,
                    "y": pos[1] * TILE_SIZE,
                    "answered": False
                }
                # Share sprite animation frames if not explicitly loaded
                if hasattr(self, 'shape_sprites') and self.shape_sprites and num not in self.shape_sprites:
                    sprite_keys = sorted(self.shape_sprites.keys())
                    if sprite_keys:
                        self.shape_sprites[num] = self.shape_sprites[sprite_keys[(num - 1) % len(sprite_keys)]]

        self.quiz_questions = mapped_questions[:active_count]
        self.active_station_count = active_count
        self.quiz_stations = {k: self.quiz_stations[k] for k in active_ids}
        self.shape_npcs = {k: self.shape_npcs[k] for k in active_ids if k in self.shape_npcs}
        self.first_attempt_correct = {k: True for k in active_ids}
        self.question_attempts = {k: 0 for k in active_ids}

        if active_count == 0:
            self.quiz_station_index = 6
            print("[CLOUD SYNC] Quarter 1 synced 0 active cloud questions — station quizzes skipped, Old Man puzzle active.")
        else:
            self.quiz_station_index = active_ids[0]
            print(f"[CLOUD SYNC] Quarter 1 synced {active_count} cloud question(s) across {active_count} station(s).")

    def cloud_sync_quarter1_questions(self, questions):
        """Allows dynamic overriding/syncing of Quarter 1 questions from cloud or tests (up to 15)."""
        return self.load_database_questions(questions_override=questions)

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
                print("[CLOUD SYNC] Quarter 1 completed with 0 cloud questions — skipping academic quiz score upload.")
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
            assessment_id = db.get_assessment_id(quarter=1, summative=s_num)
            if assessment_id:
                print(f"[LOG] Linked Term 1 Summative {s_num} result to Assessment ID: {assessment_id}")

            from db.connect_db import _ORDINALS
            s_ord = _ORDINALS.get(s_num, f"{s_num}th")
            feedback_msg = f"Completed Term 1 - {s_ord} Summative (Geometry Forest). Answered {correct_answers} of {total_questions} questions correctly on the first attempt."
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
                quarter=1,
                student_code=student_code,
                summative=s_num,
                missed_ids=missed_ids
            )
            if success:
                print(f"[WIN] Successfully saved Quarter 1 Game Result to Vercel for Student DB ID {student_db_id}!")
                print(f"   Score: {score}/{total_questions} ({percentage}%)")
            else:
                print("[WARN] Failed to save game results via Vercel API.")

        except Exception as e:
            print(f"[WARN] Exception saving game results to Vercel: {e}")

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
        # Load Shape NPC sprites if it's a quiz map
        self.shape_sprites = {}
        if self.is_quiz_map:
            shape_info = {
                1: ("CircleNPC", "sprite_circlenpc"),
                2: ("HeartNPC", "sprite_heartnpc"),
                3: ("SquareNPC", "sprite_squarenpc"),
                4: ("StarNPC", "sprite_starnpc"),
                5: ("DiamondNPC", "sprite_diamondnpc")
            }
            for num, (folder, prefix) in shape_info.items():
                frames = []
                for idx in range(8):
                    filename = f"{prefix}{idx:02d}.png"
                    path = os.path.join(self.BASE_DIR, "assets", "images", "sprites", "objects", "NPC", folder, filename)
                    if os.path.exists(path):
                        try:
                            img = pygame.image.load(path).convert_alpha()
                            scaled = pygame.transform.scale(img, (TILE_SIZE, TILE_SIZE))
                            frames.append(scaled)
                        except Exception as e:
                            print(f"[FAIL] Error loading shape frame {num} ({idx}): {e}")
                if len(frames) == 8:
                    self.shape_sprites[num] = frames
                    print(f"[NPC] Loaded 8 animation frames for shape {num} ({folder})")
                else:
                    print(f"[WARN] Failed to load 8 frames for shape {num} ({folder})")

        # Load Ball or Oldman (based on map)
        if self.map_name.lower() in ['map1.txt', 'map2.txt', 'map3.txt']:
            # Load actual Oldman sprites
            oldman_path = os.path.join(self.NPC_PATH_OLDMAN, "oldman.png")
            try:
                if os.path.exists(oldman_path):
                    img = pygame.image.load(oldman_path).convert_alpha()
                    self.npc_oldman_sprite = pygame.transform.scale(img, (TILE_SIZE, TILE_SIZE))
                    print(f"[OK] Loaded Oldman sprite")
                else:
                    raise FileNotFoundError("oldman.png not found")

                self.npc_oldman_left_sprites = [self.npc_oldman_sprite]
                self.npc_oldman_right_sprites = [self.npc_oldman_sprite]
                self.npc_oldman_up_sprites = [self.npc_oldman_sprite]
                self.npc_oldman_down_sprites = [self.npc_oldman_sprite]
            except Exception as e:
                print(f"[FAIL] Error loading Oldman: {e}")
                placeholder = pygame.Surface((TILE_SIZE, TILE_SIZE))
                placeholder.fill((200, 100, 100))
                self.npc_oldman_sprite = placeholder
                self.npc_oldman_left_sprites = [placeholder.copy()]
                self.npc_oldman_right_sprites = [placeholder.copy()]
                self.npc_oldman_up_sprites = [placeholder.copy()]
                self.npc_oldman_down_sprites = [placeholder.copy()]
        else:
            # Load Ball instead of Oldman
            ball_frames = []
            try:
                for idx in range(16):
                    filename = f"sprite_ball{idx:02d}.png"
                    path = os.path.join(self.NPC_PATH_BALL, filename)
                    if os.path.exists(path):
                        img = pygame.image.load(path).convert_alpha()
                        scaled = pygame.transform.scale(img, (TILE_SIZE, TILE_SIZE))
                        ball_frames.append(scaled)
                        print(f"[OK] Loaded Ball frame: {filename}")
                    else:
                        print(f"[WARN] Ball frame not found at: {path}")

                if ball_frames:
                    self.npc_oldman_sprite = ball_frames[0]
                    self.npc_oldman_left_sprites = ball_frames
                    self.npc_oldman_right_sprites = ball_frames
                    self.npc_oldman_up_sprites = ball_frames
                    self.npc_oldman_down_sprites = ball_frames
                    print("[NPC] Loaded Ball sprites to replace Old Man")
                else:
                    raise FileNotFoundError("No ball frames found")

            except Exception as e:
                print(f"[FAIL] Error loading Ball: {e}")
                placeholder = pygame.Surface((TILE_SIZE, TILE_SIZE))
                placeholder.fill((200, 100, 100))
                self.npc_oldman_sprite = placeholder
                self.npc_oldman_left_sprites = [placeholder.copy()]
                self.npc_oldman_right_sprites = [placeholder.copy()]
                self.npc_oldman_up_sprites = [placeholder.copy()]
                self.npc_oldman_down_sprites = [placeholder.copy()]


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
            self.npc_knight_sprite = placeholder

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
            self.animation = Quarter1.PortalSpriteAnimation(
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
            
            # Check overlap with player's 32x32 size bounding box
            player_right = world_x + TILE_SIZE
            player_bottom = world_y + TILE_SIZE
            
            return not (portal_right <= world_x or
                        portal_left >= player_right or
                        portal_bottom <= world_y or
                        portal_top >= player_bottom)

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
        self.locked_portals = []
        # Use game_map for portal detection so markers are never lost
        for y, row in enumerate(self.game_map):
            row_list = list(self.render_map[y]) if y < len(self.render_map) else []
            modified = False
            for x, c in enumerate(row):
                if c in ['r', 'l', 'u', 'd']:
                    dir_map = {'r': 'right', 'l': 'left', 'u': 'up', 'd': 'down'}
                    p_dir = dir_map[c]
                    portal = self.Portal(x, y, p_dir, is_static=True)
                    portal.set_animation(self.portal_frames_cache[p_dir])
                    if self.is_quiz_map:
                        self.locked_portals.append(portal)
                    else:
                        self.portals.append(portal)
                    if row_list and x < len(row_list):
                        row_list[x] = 'G'
                        modified = True
            if modified and y < len(self.render_map):
                self.render_map[y] = ''.join(row_list)

    def spawn_portals(self):
        for portal in self.locked_portals:
            if portal not in self.portals:
                self.portals.append(portal)
        self.locked_portals = []
        print(f"[NPC] Spawned and unlocked portals: {len(self.portals)}")

    # ============================================================
    # COLLISION
    # ============================================================
    def can_move(self, nx, ny):
        if getattr(self, 'dev_noclip', False) or (self.main_menu and getattr(self.main_menu, 'dev_noclip', False)):
            return True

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

            # Check XYZ obstacles in the immediate neighborhood of the corner (col, row)
            # An XYZ obstacle at (c, r) occupies columns c, c+1 and its vertical collision line is at c*TILE_SIZE + 32.
            # So we check rows r near the player corner row, and columns c near the player corner col.
            for r in range(row - 1, row + 3):
                for c in range(col - 1, col + 2):
                    if 0 <= r < len(self.game_map) and 0 <= c < len(self.game_map[r]):
                        if self.game_map[r][c] in ['X', 'Y', 'Z']:
                            # Obstacle base is at (c, r)
                            line_x = c * TILE_SIZE + 32
                            y_start = (r - 2) * TILE_SIZE
                            y_end = (r + 1) * TILE_SIZE
                            
                            # Player bounding box corners
                            p_left = nx + padding
                            p_right = nx + TILE_SIZE - padding
                            p_top = ny + padding
                            p_bottom = ny + TILE_SIZE - padding
                            
                            # Check if player overlaps the vertical line horizontally and vertically
                            if p_left <= line_x <= p_right:
                                if p_bottom > y_start and p_top < y_end:
                                    return False

            npc_positions = []
            for marker, positions in self.npc_positions_data.items():
                npc_positions.extend(positions)

            player_col = int(self.player_x // TILE_SIZE)
            player_row = int(self.player_y // TILE_SIZE)

            for npc_col, npc_row in npc_positions:
                if col == npc_col and row == npc_row:
                    if player_col == npc_col and player_row == npc_row:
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
                        # Walkable tiles are walkable. We ignore other temporary collision overlays for oldman
                        if tile in self.WALKABLE_TILES and nxt not in seen:
                            seen.add(nxt)
                            queue.append(path + [nxt])
        return []

    # ============================================================
    # BRIDGE BUILDING MECHANIC METHODS (map1.txt specific)
    # ============================================================
    def update_bridge_tiles(self):
        if self.map_name.lower() != 'map1.txt':
            return
        tot = getattr(self, 'active_station_count', len(self.shape_npcs))
        q_count = sum(1 for s in self.shape_npcs.values() if s.get('answered', False))
        
        # Safety fallback: if an NPC is ever placed across the river, bridge is immediately walkable
        has_station_across = any(
            s.get('tile_x', 0) >= 36 and s.get('tile_y', 0) <= 8
            for s in self.shape_npcs.values()
        )

        # Modify both self.game_map and self.render_map
        # Columns 37 to 46 in Row 3 and Row 4 (10 tiles scaled proportionally to 0..N cloud questions)
        if has_station_across or tot <= 0 or q_count >= tot:
            built_tiles = 10
        else:
            built_tiles = int(round((q_count / float(tot)) * 10))
        for r in [3, 4]:
            if r >= len(self.game_map):
                continue
            game_row = list(self.game_map[r])
            render_row = list(self.render_map[r])
            
            for col in range(37, 47):
                if col >= len(game_row):
                    continue
                tile_idx = col - 37  # 0 to 9
                if tot <= 0 or tile_idx < built_tiles:
                    game_row[col] = 'B'
                    render_row[col] = 'B'
                else:
                    game_row[col] = 'w'
                    render_row[col] = 'w'
                    
            self.game_map[r] = ''.join(game_row)
            self.render_map[r] = ''.join(render_row)
        if hasattr(self, '_bg_map_surface'):
            self.build_prerendered_map()

    def trigger_bridge_pan_sequence(self):
        self.camera_pan_active = True
        self.camera_pan_start_time = pygame.time.get_ticks()
        self.pan_start_cam_x = self.camera_x
        self.pan_start_cam_y = self.camera_y
        self.bridge_spawned_in_pan = False
        
        # Trigger the collect animation overlay variables for the brick tile
        self.award_anim_active = True
        # Delay the animation by 1.0s so it triggers when camera arrives at bridge
        self.award_anim_start_time = pygame.time.get_ticks() + 1000

    def show_bridge_warning(self, msg):
        self.bridge_warning_message = msg
        self.bridge_warning_timer = pygame.time.get_ticks()

    # ============================================================
    # JIGSAW PIECE AWARD ANIMATION METHODS
    # ============================================================
    def generate_plain_shape_surface(self, shape_id, size):
        surf = pygame.Surface((size, size), pygame.SRCALPHA)
        surf.fill((0, 0, 0, 0))
        
        # Colors:
        # 1: Circle (Blue), 2: Heart (Pink), 3: Square (Red), 4: Star (Yellow), 5: Diamond (Green)
        colors = {
            1: (59, 130, 246),  # Blue
            2: (244, 63, 94),   # Pink
            3: (239, 68, 68),   # Red
            4: (245, 158, 11),   # Yellow
            5: (16, 185, 129)   # Green
        }
        color = colors.get(shape_id, (255, 255, 255))
        border_color = (40, 40, 40)
        border_w = max(2, size // 25)
        
        S = size
        
        if shape_id == 1:  # Circle
            pygame.draw.circle(surf, color, (S//2, S//2), S//2 - border_w - 2)
            pygame.draw.circle(surf, border_color, (S//2, S//2), S//2 - border_w - 2, border_w)
        elif shape_id == 3:  # Square
            r = border_w + 2
            pygame.draw.rect(surf, color, (r, r, S - 2*r, S - 2*r), border_radius=int(S*0.12))
            pygame.draw.rect(surf, border_color, (r, r, S - 2*r, S - 2*r), border_w, border_radius=int(S*0.12))
        elif shape_id == 5:  # Diamond
            r = border_w + 2
            points = [(S//2, r), (S - r, S//2), (S//2, S - r), (r, S//2)]
            pygame.draw.polygon(surf, color, points)
            pygame.draw.polygon(surf, border_color, points, border_w)
        elif shape_id == 2:  # Heart
            points = []
            pad = border_w + 2
            for step in range(100):
                t = step * (2 * math.pi) / 100
                raw_x = 16 * (math.sin(t) ** 3)
                raw_y = -(13 * math.cos(t) - 5 * math.cos(2*t) - 2 * math.cos(3*t) - math.cos(4*t))
                px = int((raw_x + 16) / 32 * (S - 2*pad) + pad)
                py = int((raw_y + 17) / 29 * (S - 2*pad) + pad)
                points.append((px, py))
            pygame.draw.polygon(surf, color, points)
            pygame.draw.polygon(surf, border_color, points, border_w)
        elif shape_id == 4:  # Star
            points = []
            R = S // 2 - border_w - 2
            r = R * 0.42
            for i in range(10):
                angle = i * (math.pi / 5) - (math.pi / 2)
                radius = R if i % 2 == 0 else r
                px = int(S // 2 + radius * math.cos(angle))
                py = int(S // 2 + radius * math.sin(angle))
                points.append((px, py))
            pygame.draw.polygon(surf, color, points)
            pygame.draw.polygon(surf, border_color, points, border_w)
            
        return surf

    def load_shape_piece_images(self):
        self.shape_piece_images = {}
        for num in range(1, 6):
            self.shape_piece_images[num] = self.generate_plain_shape_surface(num, 160)

    def generate_award_piece_sprite(self):
        # Path to the copied user jigsaw piece image
        img_path = os.path.join(self.BASE_DIR, "assets", "images", "sprites", "objects", "tiles", "quarter1tiles", "puzzleimages", "jigsaw_piece.png")
        if os.path.exists(img_path):
            try:
                # Load user image
                raw_img = pygame.image.load(img_path).convert_alpha()
                
                # Dynamic flood fill background removal starting from the 4 corners
                width, height = raw_img.get_size()
                pixels = pygame.PixelArray(raw_img)
                
                visited = set()
                # Start flood-fill from the four corners of the image
                queue = [(0, 0), (width - 1, 0), (0, height - 1), (width - 1, height - 1)]
                for x, y in queue:
                    visited.add((x, y))
                    
                # Standard BFS to clear white background pixels
                while queue:
                    cx, cy = queue.pop(0)
                    color = raw_img.get_at((cx, cy))
                    # Check if pixel is white-ish (R, G, B > 245)
                    if color.r > 245 and color.g > 245 and color.b > 245:
                        raw_img.set_at((cx, cy), (0, 0, 0, 0))
                        for dx, dy in [(-1,0), (1,0), (0,-1), (0,1)]:
                            nx, ny = cx + dx, cy + dy
                            if 0 <= nx < width and 0 <= ny < height and (nx, ny) not in visited:
                                visited.add((nx, ny))
                                queue.append((nx, ny))
                
                # Release pixel array lock before using
                del pixels
                self.award_piece_sprite = raw_img
                return
            except Exception as e:
                print(f"[WARN] Error processing user jigsaw image: {e}. Falling back to vector generator.")

        # Fallback to vector shape drawing if file is missing/corrupted
        icon_surf = pygame.Surface((160, 160), pygame.SRCALPHA)
        mask = pygame.Surface((160, 160), pygame.SRCALPHA)
        mask.fill((0, 0, 0, 0))
        pygame.draw.rect(mask, (255, 255, 255, 255), (40, 40, 80, 80)) # main body
        pygame.draw.circle(mask, (255, 255, 255, 255), (80, 40), 20)  # top tab
        pygame.draw.circle(mask, (255, 255, 255, 255), (120, 80), 20) # right tab
        pygame.draw.circle(mask, (0, 0, 0, 0), (80, 120), 20)         # bottom hole
        pygame.draw.circle(mask, (0, 0, 0, 0), (40, 80), 20)          # left hole
        
        # Color fill: Premium Amber/Yellow
        icon_surf.fill((245, 190, 40, 255))
        
        # Draw clean light-grey/white outlines on piece_surf (clipped by mask)
        pygame.draw.line(icon_surf, (241, 245, 249, 255), (40, 40), (40, 120), 5)
        pygame.draw.line(icon_surf, (241, 245, 249, 255), (120, 40), (120, 120), 5)
        pygame.draw.line(icon_surf, (241, 245, 249, 255), (40, 40), (120, 40), 5)
        pygame.draw.line(icon_surf, (241, 245, 249, 255), (40, 120), (120, 120), 5)
        
        pygame.draw.circle(icon_surf, (241, 245, 249, 255), (80, 40), 20, 5)
        pygame.draw.circle(icon_surf, (241, 245, 249, 255), (120, 80), 20, 5)
        pygame.draw.circle(icon_surf, (241, 245, 249, 255), (80, 120), 20, 5)
        pygame.draw.circle(icon_surf, (241, 245, 249, 255), (40, 80), 20, 5)
        
        # Apply mask
        icon_surf.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
        self.award_piece_sprite = icon_surf

    def trigger_award_animation(self):
        self.award_anim_active = True
        self.award_anim_start_time = pygame.time.get_ticks()
        self.award_shape_id = self.active_shape_id
        # Play the snap chime sound effect as the reward tone
        if self.snap_sound:
            self.snap_sound.play()

    # ============================================================
    # RETURN TO STAGE SELECT
    # ============================================================
    def return_to_stage_select(self, completed=True):
        """Return to the stage select screen"""
        # Save quiz results to database if active
        if completed:
            self.save_results_to_database()
            try:
                total_questions = getattr(self, 'active_station_count', len(self.quiz_questions))
                correct_answers = sum(1 for k, v in self.first_attempt_correct.items() if k <= total_questions and v)
                percentage = (correct_answers / float(total_questions)) * 100.0 if total_questions > 0 else 100.0
                score = int(round(percentage)) if total_questions > 0 else 100
                missed_ids = [
                self.quiz_questions[int(k) - 1].get("id")
                for k, v in self.first_attempt_correct.items()
                if not v and str(k).isdigit() and 0 <= int(k) - 1 < len(self.quiz_questions) and self.quiz_questions[int(k) - 1].get("id")
            ]
                s_num = getattr(self, 'summative_num', 1)
                from db.save_system import mark_quarter_completed
                mark_quarter_completed(self.main_menu, "quarter1", score=score, percentage=percentage, total_questions=total_questions, summative_num=s_num, missed_ids=missed_ids, correct_answers=correct_answers)
                if hasattr(self.main_menu, 'audio_manager'):
                    self.main_menu.audio_manager.play_sfx("victory_fanfare")
                    self.main_menu.audio_manager.play_sfx("portal_warp")
            except Exception as e:
                print(f"[WARN] Error recording Quarter 1 completion: {e}")

        if self.main_menu:
            if completed:
                self.completed = True
            self.main_menu.current_screen = "stage_select"
            self.main_menu.quarter1 = None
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
        """Restarts the current Quarter 1 level."""
        s_num = getattr(self, 'summative_num', 1)
        self.main_menu.quarter1 = None
        self.cleanup()
        from screens.quarter1 import Quarter1
        self.main_menu.quarter1 = Quarter1(self.screen, self.main_menu, self.map_name, summative_num=s_num)

    def finish_and_return_to_hub(self):
        """Callback invoked by Victory Report Card to transition back to stage select."""
        self.return_to_stage_select(completed=True)

    # ============================================================
    # JIGSAW PUZZLE SOUND SYNTHESIS
    # ============================================================
    def load_puzzle_sounds(self):
        try:
            am = getattr(self.main_menu, 'audio_manager', None) if hasattr(self, 'main_menu') else None
            if am:
                self.snap_sound = am.get_sound("snap")
                self.success_sound = am.get_sound("success")
            else:
                from core.audio_manager import audio_manager
                self.snap_sound = audio_manager.get_sound("snap") if audio_manager else None
                self.success_sound = audio_manager.get_sound("success") if audio_manager else None
            if not self.snap_sound:
                self.snap_sound = self.generate_snap_sound()
            if not self.success_sound:
                self.success_sound = self.generate_success_sound()
            print("[AUDIO] Jigsaw puzzle sound effects initialized.")
        except Exception as e:
            print(f"[WARN] Error loading puzzle sounds: {e}")

    def generate_snap_sound(self):
        import numpy as np
        sample_rate = 22050
        duration = 0.12
        t = np.linspace(0, duration, int(sample_rate * duration), False)
        # Clean retro pitch chime (double beep tone glide)
        frequency = 880
        sound_data = np.sin(2 * np.pi * frequency * t) * 0.4
        decay = np.exp(-25 * t)
        sound_data = sound_data * decay
        audio_data = (sound_data * 32767).astype(np.int16)
        try:
            return pygame.mixer.Sound(buffer=audio_data.tobytes())
        except Exception:
            return None

    def generate_success_sound(self):
        import numpy as np
        sample_rate = 22050
        duration = 0.8
        t = np.linspace(0, duration, int(sample_rate * duration), False)
        notes = [523.25, 659.25, 784.99, 1046.50]  # C5, E5, G5, C6 arpeggio chord
        sound_data = np.zeros_like(t)
        
        for idx, freq in enumerate(notes):
            delay = idx * 0.12
            note_t = t - delay
            started = note_t >= 0
            note_sound = np.sin(2 * np.pi * freq * note_t) * 0.25 * started
            note_decay = np.exp(-8 * note_t) * started
            sound_data += note_sound * note_decay
            
        sound_data = np.clip(sound_data, -1.0, 1.0)
        audio_data = (sound_data * 32767).astype(np.int16)
        try:
            return pygame.mixer.Sound(buffer=audio_data.tobytes())
        except Exception:
            return None

    # ============================================================
    # JIGSAW PUZZLE STATE MANAGEMENT
    # ============================================================
    def init_puzzle(self):
        self._puzzle_panel_surf = None
        self._puzzle_panel_key = None
        self._puzzle_backdrop_surf = None
        has_disp = pygame.display.get_surface() is not None
        if self.map_name.lower() == 'map2.txt':
            try:
                self.puzzle_pieces = []
                # Map piece index to plain shape ID:
                # idx 0: Square (shape 3), idx 1: Diamond (shape 5), idx 2: Heart (shape 2), idx 3: Circle (shape 1), idx 4: Star (shape 4)
                shape_id_map = {0: 3, 1: 5, 2: 2, 3: 1, 4: 4}
                
                for idx in range(5):
                    shape_id = shape_id_map[idx]
                    surf = self.generate_plain_shape_surface(shape_id, 70)
                    if has_disp and surf is not None:
                        try:
                            surf = surf.convert_alpha()
                        except Exception:
                            pass
                    
                    self.puzzle_pieces.append({
                        "index": idx,
                        "surface": surf,
                        "x": 0,
                        "y": 0,
                        "is_placed": False,
                        "deck_x": 0,
                        "deck_y": 0,
                        "target_x": 0,
                        "target_y": 0
                    })
                self.reset_puzzle()
                print("[PUZZLE] Shape matching puzzle loaded and initialized.")
                return
            except Exception as e:
                print(f"[FAIL] Error loading shape matching puzzle: {e}")
                return

        if self.map_name.lower() in ['map1.txt', 'map3.txt']:
            import random
            puzzle_files = ["CircleNPC.png", "DiamondNPC.png", "HeartNPC.png", "SquareNPC.png", "StarNPC.png"]
            selected_file = random.choice(puzzle_files)
            puzzle_img_path = os.path.join(self.BASE_DIR, "assets", "images", "sprites", "objects", "tiles", "quarter1tiles", "puzzleimages", selected_file)
            print(f"[DICE] Randomized puzzle image for {self.map_name}: {selected_file}")
        else:
            puzzle_img_path = os.path.join(self.BASE_DIR, "assets", "images", "sprites", "objects", "tiles", "quarter1tiles", "puzzleimages", "CircleNPC.png")
        if os.path.exists(puzzle_img_path):
            try:
                img = pygame.image.load(puzzle_img_path).convert_alpha()
                scaled_img = pygame.transform.smoothscale(img, (300, 300))
                
                self.puzzle_pieces = []
                
                # Tab configuration settings for the jigsaw vertical interlocking boundaries.
                # directions: "right" means tab protrudes from left-to-right, "left" from right-to-left
                directions = {1: "right", 2: "right", 3: "left", 4: "right"}
                y_coords = {1: 80, 2: 180, 3: 110, 4: 210}
                R = 16  # radius of interlocking jigsaw tab/hole
                
                for i in range(5):
                    # Local Nominal size is 60x300, but surface is 100x300 to allow room for jigsaw tabs.
                    # Local x=20 is the nominal left edge (global boundary i)
                    # Local x=80 is the nominal right edge (global boundary i+1)
                    mask = pygame.Surface((100, 300), pygame.SRCALPHA)
                    mask.fill((0, 0, 0, 0))
                    # Base solid nominal rectangle body
                    pygame.draw.rect(mask, (255, 255, 255, 255), (20, 0, 60, 300))
                    
                    # Create actual piece surface
                    piece_surf = pygame.Surface((100, 300), pygame.SRCALPHA)
                    piece_surf.fill((0, 0, 0, 0))
                    # Blit the source image shifted to align with nominal bounds
                    piece_surf.blit(scaled_img, (20 - i * 60, 0))
                    
                    # Left Boundary interlocking tab/hole
                    if i > 0:
                        dir_val = directions[i]
                        cy = y_coords[i]
                        if dir_val == "right":  # Indentation/hole
                            pygame.draw.circle(mask, (0, 0, 0, 0), (20, cy), R)
                        else:  # Protrusion/tab
                            pygame.draw.circle(mask, (255, 255, 255, 255), (20, cy), R)
                            
                    # Right Boundary interlocking tab/hole
                    if i < 4:
                        dir_val = directions[i + 1]
                        cy = y_coords[i + 1]
                        if dir_val == "right":  # Protrusion/tab
                            pygame.draw.circle(mask, (255, 255, 255, 255), (80, cy), R)
                        else:  # Indentation/hole
                            pygame.draw.circle(mask, (0, 0, 0, 0), (80, cy), R)
                            
                    # Apply final jigsaw boundary alpha multiplication
                    piece_surf.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
                    if has_disp:
                        try:
                            piece_surf = piece_surf.convert_alpha()
                        except Exception:
                            pass
                    
                    self.puzzle_pieces.append({
                        "index": i,
                        "surface": piece_surf,
                        "x": 0,
                        "y": 0,
                        "is_placed": False,
                        "deck_x": 0,
                        "deck_y": 0
                    })
                self.reset_puzzle()
                print("[PUZZLE] Jigsaw puzzle loaded and initialized.")
            except Exception as e:
                print(f"[FAIL] Error initializing puzzle: {e}")
        else:
            print(f"[FAIL] Puzzle image not found at: {puzzle_img_path}")

    def reset_puzzle(self):
        import random
        shuffled_indices = list(range(5))
        random.shuffle(shuffled_indices)
        
        box_w, box_h = 760, 480
        if self.map_name.lower() == 'map2.txt':
            box_w, box_h = 800, 520
        box_x = (self.width - box_w) // 2
        box_y = (self.height - box_h) // 2

        if self.map_name.lower() == 'map2.txt':
            board_x = box_x + 40
            board_y = box_y + 80
            deck_x = box_x + 430
            deck_y = box_y + 80
            
            # Slot centers (cx, cy) on the target board
            targets = [
                (90, 80),   # square (idx 0)
                (240, 80),  # diamond (idx 1)
                (90, 200),  # heart (idx 2)
                (240, 200), # circle (idx 3)
                (165, 310)  # star (idx 4)
            ]
            
            # Start slots (dx, dy) in the deck
            deck_slots = [
                (90, 80),
                (240, 80),
                (90, 200),
                (240, 200),
                (165, 310)
            ]
            
            # Shuffle the deck slots starting positions
            import random
            shuffled_slots = list(deck_slots)
            random.shuffle(shuffled_slots)
            
            for i, piece in enumerate(self.puzzle_pieces):
                tx, ty = targets[i]
                piece["target_x"] = board_x + tx - 35
                piece["target_y"] = board_y + ty - 35
                
                dx, dy = shuffled_slots[i]
                piece["deck_x"] = deck_x + dx - 35
                piece["deck_y"] = deck_y + dy - 35
                piece["x"] = piece["deck_x"]
                piece["y"] = piece["deck_y"]
                piece["is_placed"] = False
                
            self.dragged_piece = None
            self.puzzle_solved_time = 0
            return

        deck_x = box_x + 410
        deck_y = box_y + 110
        
        for i, piece in enumerate(self.puzzle_pieces):
            shuffled_pos = shuffled_indices.index(i)
            # Position piece nominally inside 60px slot columns in the deck
            piece["x"] = deck_x + shuffled_pos * 60
            piece["y"] = deck_y
            piece["deck_x"] = piece["x"]
            piece["deck_y"] = piece["y"]
            piece["is_placed"] = False
            
        self.dragged_piece = None
        self.puzzle_solved_time = 0

    def release_dragged_piece(self):
        if not self.dragged_piece:
            return
            
        piece = self.dragged_piece
        box_w, box_h = 760, 480
        box_x = (self.width - box_w) // 2
        box_y = (self.height - box_h) // 2
        board_x = box_x + 50
        board_y = box_y + 110
        
        if self.map_name.lower() == 'map2.txt':
            target_x = piece["target_x"]
            target_y = piece["target_y"]
        else:
            target_x = board_x + piece["index"] * 60
            target_y = board_y
        
        # Check if piece is released close to its correct target slot (within 35 pixels)
        dist = math.hypot(piece["x"] - target_x, piece["y"] - target_y)
        if dist < 35:
            # Snap to target slot
            piece["x"] = target_x
            piece["y"] = target_y
            piece["is_placed"] = True
            print(f"[PUZZLE] Piece {piece['index']} correctly placed!")
            if self.snap_sound:
                self.snap_sound.play()
                
            # Check if all pieces are placed
            if all(p["is_placed"] for p in self.puzzle_pieces):
                print("[WIN] Puzzle arpeggio triggers!")
                self.puzzle_solved_time = pygame.time.get_ticks()
                if self.success_sound:
                    self.success_sound.play()
        else:
            # Snap back to starting deck coordinates
            piece["x"] = piece["deck_x"]
            piece["y"] = piece["deck_y"]
            print(f"[PUZZLE] Piece {piece['index']} snapped back to deck.")
            
        self.dragged_piece = None

    def update_puzzle(self):
        if not self.puzzle_active:
            return
            
        # Check if solved and 1.8 seconds elapsed (for play-out arpeggio sound effect)
        if all(p["is_placed"] for p in self.puzzle_pieces):
            if hasattr(self, "puzzle_solved_time") and self.puzzle_solved_time > 0:
                current_time = pygame.time.get_ticks()
                if current_time - self.puzzle_solved_time > 1800:
                    self.puzzle_solved = True
                    self.puzzle_active = False
                    self.quiz_state = 21
                    return

        # Track gesture fist coordinates if hand is active
        if self.hand_detected and self.fist_closed:
            if not self.dragged_piece:
                for piece in self.puzzle_pieces:
                    if not piece["is_placed"]:
                        if self.map_name.lower() == 'map2.txt':
                            piece_rect = pygame.Rect(piece["x"], piece["y"], 70, 70)
                        else:
                            piece_rect = pygame.Rect(piece["x"], piece["y"], 60, 300)
                        if piece_rect.collidepoint(self.cursor_pos):
                            self.dragged_piece = piece
                            self.drag_offset_x = piece["x"] - self.cursor_pos[0]
                            self.drag_offset_y = piece["y"] - self.cursor_pos[1]
                            break
            if self.dragged_piece:
                self.dragged_piece["x"] = self.cursor_pos[0] + self.drag_offset_x
                self.dragged_piece["y"] = self.cursor_pos[1] + self.drag_offset_y
        else:
            if self.dragged_piece and self.hand_detected:
                self.release_dragged_piece()

    def _ensure_q1_puzzle_dim(self):
        if getattr(self, '_puzzle_dim_overlay', None) is None or self._puzzle_dim_overlay.get_size() != (self.width, self.height):
            s = pygame.Surface((self.width, self.height))
            s.fill((0, 0, 0))
            if pygame.display.get_surface() is not None:
                try:
                    s = s.convert()
                except Exception:
                    pass
            s.set_alpha(185)
            self._puzzle_dim_overlay = s
        return self._puzzle_dim_overlay

    def _get_q1_btn_surf(self, key, w, h, label, bg_color, font):
        cache = getattr(self, '_puzzle_btn_cache', None)
        if cache is None:
            cache = {}
            self._puzzle_btn_cache = cache
        surf = cache.get(key)
        if surf is None:
            surf = pygame.Surface((w, h), pygame.SRCALPHA)
            pygame.draw.rect(surf, bg_color, (0, 0, w, h), border_radius=6)
            lbl = font.render(label, True, (255, 255, 255))
            surf.blit(lbl, ((w - lbl.get_width()) // 2, (h - lbl.get_height()) // 2))
            if pygame.display.get_surface() is not None:
                try:
                    surf = surf.convert_alpha()
                except Exception:
                    pass
            cache[key] = surf
        return surf

    def draw_puzzle(self, skip_dim=False):
        if not self.puzzle_active:
            return

        has_disp = pygame.display.get_surface() is not None
        if not skip_dim:
            self.screen.blit(self._ensure_q1_puzzle_dim(), (0, 0))

        desc_font = get_font("Comic Sans MS", 13)

        if self.map_name.lower() == 'map2.txt':
            box_w, box_h = 800, 520
            box_x = (self.width - box_w) // 2
            box_y = (self.height - box_h) // 2

            panel_key = ("map2", box_w, box_h, tuple(id(p["surface"]) for p in self.puzzle_pieces))
            if getattr(self, '_puzzle_panel_surf', None) is None or getattr(self, '_puzzle_panel_key', None) != panel_key:
                panel = pygame.Surface((box_w, box_h), pygame.SRCALPHA)
                pygame.draw.rect(panel, (15, 23, 42, 235), (0, 0, box_w, box_h), border_radius=12)
                pygame.draw.rect(panel, (218, 165, 32), (0, 0, box_w, box_h), 3, border_radius=12)

                title_font = get_font("Comic Sans MS", 22, bold=True)
                title_surf = title_font.render("Match the Shapes!", True, (255, 215, 0))
                panel.blit(title_surf, ((box_w - title_surf.get_width()) // 2, 15))

                desc_surf = desc_font.render("Drag each shape from the deck to its correct slot on the target board.", True, (200, 200, 200))
                panel.blit(desc_surf, ((box_w - desc_surf.get_width()) // 2, 45))

                board_rx, board_ry, board_w, board_h = 40, 80, 330, 370
                deck_rx, deck_ry, deck_w, deck_h = 430, 80, 330, 370

                pygame.draw.rect(panel, (30, 41, 59), (board_rx, board_ry, board_w, board_h), border_radius=12)
                pygame.draw.rect(panel, (100, 116, 139), (board_rx, board_ry, board_w, board_h), 2, border_radius=12)
                pygame.draw.rect(panel, (30, 41, 59), (deck_rx, deck_ry, deck_w, deck_h), border_radius=12)
                pygame.draw.rect(panel, (100, 116, 139), (deck_rx, deck_ry, deck_w, deck_h), 2, border_radius=12)

                label_font = get_font("Comic Sans MS", 14, bold=True)
                board_lbl = label_font.render("TARGET BOARD", True, (218, 165, 32))
                panel.blit(board_lbl, (board_rx + (board_w - board_lbl.get_width()) // 2, board_ry + 10))
                deck_lbl = label_font.render("SHAPE DECK", True, (218, 165, 32))
                panel.blit(deck_lbl, (deck_rx + (deck_w - deck_lbl.get_width()) // 2, deck_ry + 10))

                small_font = get_font("Comic Sans MS", 10, bold=True)
                labels = ["SQUARE", "DIAMOND", "HEART", "CIRCLE", "STAR"]
                targets = [(90, 80), (240, 80), (90, 200), (240, 200), (165, 310)]

                for i, (tx, ty) in enumerate(targets):
                    slot_rect = pygame.Rect(board_rx + tx - 45, board_ry + ty - 45, 90, 90)
                    pygame.draw.rect(panel, (71, 85, 105), slot_rect, 2, border_radius=8)
                    if i < len(self.puzzle_pieces) and self.puzzle_pieces[i]["surface"] is not None:
                        ghost_surf = self.puzzle_pieces[i]["surface"].copy()
                        ghost_surf.set_alpha(60)
                        panel.blit(ghost_surf, (board_rx + tx - 35, board_ry + ty - 35))
                    lbl_surf = small_font.render(labels[i], True, (148, 163, 184))
                    panel.blit(lbl_surf, (board_rx + tx - lbl_surf.get_width() // 2, board_ry + ty - 40))

                for (dx, dy) in targets:
                    slot_rect = pygame.Rect(deck_rx + dx - 45, deck_ry + dy - 45, 90, 90)
                    pygame.draw.rect(panel, (47, 55, 71), slot_rect, 1, border_radius=8)

                if has_disp:
                    try:
                        panel = panel.convert_alpha()
                    except Exception:
                        pass
                self._puzzle_panel_surf = panel
                self._puzzle_panel_key = panel_key

            self.screen.blit(self._puzzle_panel_surf, (box_x, box_y))

            # Draw pieces
            for piece in self.puzzle_pieces:
                if not piece["is_placed"] and piece != self.dragged_piece:
                    self.screen.blit(piece["surface"], (piece["x"], piece["y"]))
            for piece in self.puzzle_pieces:
                if piece["is_placed"]:
                    self.screen.blit(piece["surface"], (piece["x"], piece["y"]))
            if self.dragged_piece:
                self.screen.blit(self.dragged_piece["surface"], (self.dragged_piece["x"], self.dragged_piece["y"]))
                pygame.draw.rect(self.screen, (250, 204, 21), (self.dragged_piece["x"], self.dragged_piece["y"], 70, 70), 2)

            close_btn_rect = pygame.Rect(box_x + box_w // 2 - 120, box_y + box_h - 55, 110, 36)
            reset_btn_rect = pygame.Rect(box_x + box_w // 2 + 10, box_y + box_h - 55, 110, 36)
            hover_pos = self.cursor_pos
            c_hov = close_btn_rect.collidepoint(hover_pos)
            r_hov = reset_btn_rect.collidepoint(hover_pos)
            self.screen.blit(
                self._get_q1_btn_surf(("close", c_hov), 110, 36, "Close", (220, 38, 38) if c_hov else (185, 28, 28), desc_font),
                close_btn_rect.topleft,
            )
            self.screen.blit(
                self._get_q1_btn_surf(("reset", r_hov), 110, 36, "Reset", (79, 70, 229) if r_hov else (67, 56, 202), desc_font),
                reset_btn_rect.topleft,
            )

            if self.puzzle_pieces and all(p["is_placed"] for p in self.puzzle_pieces):
                if getattr(self, '_puzzle_success_map2', None) is None:
                    s_bg = pygame.Surface((box_w - 20, box_h - 150), pygame.SRCALPHA)
                    s_bg.fill((15, 23, 42, 220))
                    success_font = get_font("Comic Sans MS", 26, bold=True)
                    success_surf = success_font.render("PUZZLE SOLVED!", True, (34, 197, 94))
                    unlock_surf = desc_font.render("The portal is now active. Exiting area...", True, (248, 250, 252))
                    s_bg.blit(success_surf, ((box_w - 20 - success_surf.get_width()) // 2, 100))
                    s_bg.blit(unlock_surf, ((box_w - 20 - unlock_surf.get_width()) // 2, 145))
                    if has_disp:
                        try:
                            s_bg = s_bg.convert_alpha()
                        except Exception:
                            pass
                    self._puzzle_success_map2 = s_bg
                self.screen.blit(self._puzzle_success_map2, (box_x + 10, box_y + 80))
            return

        # Standard Jigsaw layout (map1.txt / map3.txt)
        box_w, box_h = 760, 480
        box_x = (self.width - box_w) // 2
        box_y = (self.height - box_h) // 2

        panel_key = ("std", self.map_name.lower(), box_w, box_h)
        if getattr(self, '_puzzle_panel_surf', None) is None or getattr(self, '_puzzle_panel_key', None) != panel_key:
            panel = pygame.Surface((box_w, box_h), pygame.SRCALPHA)
            pygame.draw.rect(panel, (15, 23, 42, 235), (0, 0, box_w, box_h), border_radius=12)
            pygame.draw.rect(panel, (218, 165, 32), (0, 0, box_w, box_h), 3, border_radius=12)

            title_font = get_font("Comic Sans MS", 22, bold=True)
            if self.map_name.lower() == 'map1.txt':
                title_text = "Forest Keystone Jigsaw Puzzle"
            elif self.map_name.lower() == 'map3.txt':
                title_text = "Grand Altar Jigsaw Puzzle"
            else:
                title_text = "Sacred Keystone Jigsaw Puzzle"
            title_surf = title_font.render(title_text, True, (255, 215, 0))
            panel.blit(title_surf, ((box_w - title_surf.get_width()) // 2, 20))

            desc_surf = desc_font.render("Drag and drop the pieces into their matching slots to activate the portal.", True, (200, 200, 200))
            panel.blit(desc_surf, ((box_w - desc_surf.get_width()) // 2, 55))

            label_font = get_font("Comic Sans MS", 14, bold=True)
            board_label = label_font.render("TARGET BOARD", True, (255, 255, 255))
            panel.blit(board_label, (50 + (300 - board_label.get_width()) // 2, 85))
            slices_label = label_font.render("DECK AREA", True, (255, 255, 255))
            panel.blit(slices_label, (410 + (300 - slices_label.get_width()) // 2, 85))

            pygame.draw.rect(panel, (30, 41, 59), (50, 110, 300, 300))
            pygame.draw.rect(panel, (100, 116, 139), (50, 110, 300, 300), 2)
            for i in range(1, 5):
                pygame.draw.line(panel, (71, 85, 105), (50 + i * 60, 110), (50 + i * 60, 410), 1)

            pygame.draw.rect(panel, (30, 41, 59), (410, 110, 300, 300))
            pygame.draw.rect(panel, (100, 116, 139), (410, 110, 300, 300), 2)
            for i in range(1, 5):
                pygame.draw.line(panel, (71, 85, 105), (410 + i * 60, 110), (410 + i * 60, 410), 1)

            if has_disp:
                try:
                    panel = panel.convert_alpha()
                except Exception:
                    pass
            self._puzzle_panel_surf = panel
            self._puzzle_panel_key = panel_key

        self.screen.blit(self._puzzle_panel_surf, (box_x, box_y))

        # Draw jigsaw pieces (unplaced, placed, then active dragging)
        for piece in self.puzzle_pieces:
            if not piece["is_placed"] and piece != self.dragged_piece:
                self.screen.blit(piece["surface"], (piece["x"] - 20, piece["y"]))

        for piece in self.puzzle_pieces:
            if piece["is_placed"]:
                self.screen.blit(piece["surface"], (piece["x"] - 20, piece["y"]))

        if self.dragged_piece:
            self.screen.blit(self.dragged_piece["surface"], (self.dragged_piece["x"] - 20, self.dragged_piece["y"]))
            pygame.draw.rect(self.screen, (250, 204, 21), (self.dragged_piece["x"], self.dragged_piece["y"], 60, 300), 2)

        close_btn_rect = pygame.Rect(box_x + box_w // 2 - 120, box_y + box_h - 55, 110, 36)
        reset_btn_rect = pygame.Rect(box_x + box_w // 2 + 10, box_y + box_h - 55, 110, 36)
        hover_pos = self.cursor_pos
        c_hov = close_btn_rect.collidepoint(hover_pos)
        r_hov = reset_btn_rect.collidepoint(hover_pos)
        self.screen.blit(
            self._get_q1_btn_surf(("close", c_hov), 110, 36, "Close", (220, 38, 38) if c_hov else (185, 28, 28), desc_font),
            close_btn_rect.topleft,
        )
        self.screen.blit(
            self._get_q1_btn_surf(("reset", r_hov), 110, 36, "Reset", (79, 70, 229) if r_hov else (67, 56, 202), desc_font),
            reset_btn_rect.topleft,
        )

        if self.puzzle_pieces and all(p["is_placed"] for p in self.puzzle_pieces):
            if getattr(self, '_puzzle_success_std', None) is None:
                s_bg = pygame.Surface((box_w - 20, box_h - 100), pygame.SRCALPHA)
                s_bg.fill((15, 23, 42, 220))
                success_font = get_font("Comic Sans MS", 26, bold=True)
                success_surf = success_font.render("PUZZLE SOLVED!", True, (34, 197, 94))
                unlock_surf = desc_font.render("The portal is now active. Exiting area...", True, (248, 250, 252))
                s_bg.blit(success_surf, ((box_w - 20 - success_surf.get_width()) // 2, 120))
                s_bg.blit(unlock_surf, ((box_w - 20 - unlock_surf.get_width()) // 2, 165))
                if has_disp:
                    try:
                        s_bg = s_bg.convert_alpha()
                    except Exception:
                        pass
                self._puzzle_success_std = s_bg
            self.screen.blit(self._puzzle_success_std, (box_x + 10, box_y + 80))


    # ============================================================
    # CHECK PORTAL TELEPORT
    # ============================================================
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
            # Check if this is the goal portal
            if current_portal.direction == self.goal_portal_direction or current_portal.is_static:
                req_count = getattr(self, 'active_station_count', len(self.shape_npcs)) if self.is_quiz_map else 0
                answered_count = sum(1 for s in self.shape_npcs.values() if s['answered']) if self.is_quiz_map else req_count
                if answered_count < req_count:
                    if self.map_name.lower() == 'map1.txt':
                        self.show_bridge_warning(f"I should answer all {req_count} question(s) to build the bridge!")
                    else:
                        self.show_bridge_warning(f"I should gather all {req_count} shape piece(s) first!")
                    return False

                # Require solving the Old Man's puzzle near/across the portal first
                if not self.puzzle_solved:
                    if self.map_name.lower() == 'map1.txt':
                        self.show_bridge_warning("Complete the Old Man's puzzle across the river first!")
                    else:
                        self.show_bridge_warning("Complete the Old Man's puzzle near the portal first!")
                    if self.npc_oldman_found and self.quiz_state == 0:
                        self.quiz_state = 22  # Jigsaw puzzle intro dialog state
                    return False

                print(f"[TARGET] Goal reached! Initiating portal warp transition...")
                if hasattr(self.main_menu, 'audio_manager'):
                    self.main_menu.audio_manager.play_sfx("portal_transition")
                self.warp_out_active = True
                self.warp_out_timer = self.warp_out_duration
                return True

            # Regular portal teleport (to another portal on same map)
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
        # Override camera logic during active panning
        if self.camera_pan_active:
            elapsed = (pygame.time.get_ticks() - self.camera_pan_start_time) / 1000.0
            
            # Bridge target camera coordinates
            # Center of the bridge (cols 37-46, row 4)
            bridge_target_x = 41.5 * TILE_SIZE - (self.width // 2) / ZOOM
            bridge_target_y = 4 * TILE_SIZE - (self.height // 2) / ZOOM
            
            # Clamp bridge targets
            max_cam_x = max(0, self.MAP_WIDTH - self.width / ZOOM)
            max_cam_y = max(0, self.MAP_HEIGHT - self.height / ZOOM)
            bridge_target_x = max(0, min(max_cam_x, bridge_target_x))
            bridge_target_y = max(0, min(max_cam_y, bridge_target_y))
            
            if elapsed < 1.0:
                # Phase 1: Smoothstep pan to bridge
                t = elapsed / 1.0
                t = t * t * (3 - 2 * t)
                self.camera_x = self.pan_start_cam_x + t * (bridge_target_x - self.pan_start_cam_x)
                self.camera_y = self.pan_start_cam_y + t * (bridge_target_y - self.pan_start_cam_y)
            elif elapsed < 2.5:
                # Phase 2: Hold camera on bridge, spawn bridge tiles visually
                self.camera_x = bridge_target_x
                self.camera_y = bridge_target_y
                
                # Spawn bridge tiles 1.0s into the panning sequence
                if not self.bridge_spawned_in_pan:
                    self.bridge_spawned_in_pan = True
                    self.update_bridge_tiles()
                    # Play snap chime sound effect
                    if self.snap_sound:
                        self.snap_sound.play()
            elif elapsed < 3.5:
                # Phase 3: Smoothstep pan back to player
                t = (elapsed - 2.5) / 1.0
                t = t * t * (3 - 2 * t)
                
                player_target_x = self.player_x + TILE_SIZE // 2 - (self.width // 2) / ZOOM
                player_target_y = self.player_y + TILE_SIZE // 2 - (self.height // 2) / ZOOM
                player_target_x = max(0, min(max_cam_x, player_target_x))
                player_target_y = max(0, min(max_cam_y, player_target_y))
                
                self.camera_x = bridge_target_x + t * (player_target_x - bridge_target_x)
                self.camera_y = bridge_target_y + t * (player_target_y - bridge_target_y)
            else:
                # Sequence complete, hand camera control back to player tracking
                self.camera_pan_active = False
            return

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
            self.quiz_state in [1, 2, 3, 4, 5, 10, 11, 12, 13, 14, 20, 21, 22]
            or (hasattr(self, 'instruction_modal') and self.instruction_modal.is_active())
            or (hasattr(self, 'greeting_dialog') and self.greeting_dialog.is_active())
        )

    def is_cognitive_puzzle_active(self):
        """Returns True if the Forest Keystone jigsaw puzzle is active."""
        return getattr(self, 'puzzle_active', False)

    def sync_ui_state(self):
        """Maintains strict synchronization between gameplay flags and the Pushdown Automata."""
        if self.is_cognitive_puzzle_active():
            if not self.state_machine.is_cognitive_puzzle():
                self.state_machine.push(State.CognitivePuzzle, {"puzzle": "jigsaw"})
        elif self.is_dialogue_active():
            if not self.state_machine.is_dialogue():
                self.state_machine.push(State.Dialogue)
        else:
            if not self.state_machine.is_exploration():
                self.state_machine.reset(State.Exploration)

    # ============================================================
    # TRIGGER CLICK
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
            and not self.state_machine.is_cognitive_puzzle()
            and not getattr(self, 'puzzle_active', False)
            and self.quiz_state in [0, 6]
            and not getattr(self, 'time_up_dialog_active', False)
            and not (getattr(self, 'instruction_modal', None) and self.instruction_modal.is_visible)
        )
        if can_click_minimap and hasattr(self, 'minimap') and self.minimap.handle_click(pos):
            if hasattr(self.main_menu, 'audio_manager') and self.main_menu.audio_manager:
                self.main_menu.audio_manager.play_sfx("click")
            return "minimap_toggle"

        if self.state_machine.is_cognitive_puzzle() or getattr(self, 'puzzle_active', False):
            box_w, box_h = 760, 480
            if self.map_name.lower() == 'map2.txt':
                box_w, box_h = 800, 520
            box_x = (self.width - box_w) // 2
            box_y = (self.height - box_h) // 2
            close_btn_rect = pygame.Rect(box_x + box_w // 2 - 120, box_y + box_h - 55, 110, 36)
            reset_btn_rect = pygame.Rect(box_x + box_w // 2 + 10, box_y + box_h - 55, 110, 36)
            if close_btn_rect.collidepoint(pos):
                self.puzzle_active = False
                self.dragged_piece = None
                if self.state_machine.is_cognitive_puzzle():
                    self.state_machine.pop()
                print("[PUZZLE] Puzzle closed by player")
                return
            elif reset_btn_rect.collidepoint(pos):
                self.reset_puzzle()
                print("[PUZZLE] Puzzle reset")
                return
            return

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
                from screens.quarter1 import Quarter1
                self.main_menu.quarter1 = Quarter1(self.screen, self.main_menu, self.map_name, summative_num=s_num)
                return
            elif exit_rect.collidepoint(pos):
                self.time_up_dialog_active = False
                self.cleanup()
                from screens.stageselect import StageSelect
                self.main_menu.current_screen = "stage_select"
                self.main_menu.stage_select = StageSelect(self.screen, self.main_menu)
                self.main_menu.quarter1 = None
                return
            return

        if not self.is_quiz_map:
            return
            
        import random
        from db.save_system import save_student_progress
        from core.npc_scripts import get_station_script, get_map_instructions

        student_name = "Student"
        if hasattr(self.main_menu, 'selected_student') and self.main_menu.selected_student:
            student_name = self.main_menu.selected_student.get('first_name', 'Student')

        # Check Instructions Modal click
        if hasattr(self, 'instruction_modal') and self.instruction_modal.is_active():
            if self.instruction_modal.handle_click(pos):
                return
            return

        # Check HUD Guide Button click (strictly gated to exploration)
        if self.state_machine.allows_menus():
            guide_btn_rect = self.pause_menu.get_guide_btn_rect()
            if guide_btn_rect.collidepoint(pos):
                inst_data = get_map_instructions("quarter1", self.map_name, student_name)
                self.instruction_modal.show(inst_data)
                self.sync_ui_state()
                return

        # Check Proximity Greeting Dialog click -> pops up Dynamic Question
        if hasattr(self, 'greeting_dialog') and self.greeting_dialog.is_active():
            if self.greeting_dialog.handle_click(pos):
                target_sid = getattr(self.greeting_dialog, 'target_station_idx', None) or self.quiz_station_index
                self.quiz_station_index = target_sid
                self.active_shape_id = target_sid
                self.current_question_index = target_sid - 1
                self.quiz_state = 1
                self.selected_choice_index = -1
                self.eliminated_choices.clear()
                self.question_attempts[self.active_shape_id] = 0
                return

        # Check clicking directly on the Old Man NPC (only during exploration so active quiz modals cannot be overridden)
        if self.quiz_state == 0 and getattr(self, 'npc_oldman_found', False) and not getattr(self, 'puzzle_active', False):
            ox_screen = (self.npc_oldman_x - self.camera_x) * ZOOM
            oy_screen = (self.npc_oldman_y - self.camera_y) * ZOOM
            o_rect = pygame.Rect(ox_screen, oy_screen, TILE_SIZE * ZOOM, TILE_SIZE * ZOOM).inflate(32, 32)
            if o_rect.collidepoint(pos):
                req_count = getattr(self, 'active_station_count', len(self.shape_npcs)) if self.is_quiz_map else 0
                answered_count = sum(1 for s in self.shape_npcs.values() if s['answered']) if self.is_quiz_map else req_count
                if answered_count < req_count:
                    self.quiz_state = 20  # Warning dialog
                elif not self.puzzle_solved:
                    self.quiz_state = 22  # Jigsaw intro
                    self.player_block_timer = 0.5
                else:
                    self.show_bridge_warning("Old Man: The forest puzzle is complete! Proceed through the Exit Portal!")
                return

        # State 1: Dialog with choices
        if self.quiz_state == 1:
            q_idx = max(0, min(self.current_question_index, len(self.quiz_questions) - 1)) if self.quiz_questions else 0
            q_data = self.quiz_questions[q_idx] if self.quiz_questions else {"question": "", "choices": [], "correct": 0}
            clicked_idx = self.quiz_dialog.get_clicked_choice(pos, self.eliminated_choices)

            if clicked_idx is not None and clicked_idx < len(q_data["choices"]):
                if clicked_idx == q_data["correct"]:
                    script_data = get_station_script("quarter1", self.map_name, self.quiz_station_index, student_name)
                    self.current_correct_phrase = script_data["correct_praise"]
                    self.quiz_state = 3
                    self.eliminated_choices.clear()
                    if hasattr(self.main_menu, 'audio_manager'):
                        self.main_menu.audio_manager.play_sfx("correct")
                        self.main_menu.audio_manager.play_sfx("star_chime")
                    if hasattr(self, 'celebration_particles'):
                        self.celebration_particles.spawn_burst(self.width // 2, self.height // 2, count=30)
                    print(f"[OK] Correct answer selected: {q_data['choices'][clicked_idx]}")
                else:
                    if hasattr(self, 'first_attempt_correct') and self.active_shape_id in self.first_attempt_correct:
                        self.first_attempt_correct[self.active_shape_id] = False
                    
                    self.question_attempts[self.active_shape_id] = self.question_attempts.get(self.active_shape_id, 0) + 1
                    if hasattr(self.main_menu, 'audio_manager'):
                        self.main_menu.audio_manager.play_sfx("wrong")
                    if self.question_attempts[self.active_shape_id] < 2:
                        self.eliminated_choices.add(clicked_idx)
                        self.quiz_state = 2
                        print(f"[FAIL] Incorrect answer selected! (Attempt 1 of 2)")
                    else:
                        self.eliminated_choices.clear()
                        self.quiz_state = 4
                        print(f"[FAIL] Incorrect answer on 2nd try! Out of tries. Station {self.active_shape_id} must be retried.")
                
                # Auto-save immediately upon answer selection
                save_student_progress(self.main_menu)
                    
        # State 2: Wrong answer retry screen click (1 try remaining)
        elif self.quiz_state == 2:
            box_w, box_h = 760, 360
            box_x = (self.width - box_w) // 2
            box_y = (self.height - box_h) // 2
            btn_rect = pygame.Rect(box_x + (box_w - 240) // 2, box_y + 285, 240, 50)
            if btn_rect.collidepoint(pos):
                self.quiz_state = 1
                save_student_progress(self.main_menu)
            
        # State 3: Correct answer transition screen click
        elif self.quiz_state == 3:
            box_w, box_h = 740, 320
            box_x = (self.width - box_w) // 2
            box_y = (self.height - box_h) // 2
            btn_rect = pygame.Rect(box_x + (box_w - 240) // 2, box_y + 235, 240, 50)
            if btn_rect.collidepoint(pos):
                self.speed_boost_timer = 3.0
                self.eliminated_choices.clear()
                if self.is_quiz_map and self.active_shape_id in self.shape_npcs:
                    tot_st = getattr(self, 'active_station_count', len(self.shape_npcs))
                    self.shape_npcs[self.active_shape_id]['answered'] = True
                    answered_count = sum(1 for s in self.shape_npcs.values() if s['answered'])
                    
                    # Determine next unanswered station for non-linear progression
                    unanswered = [sid for sid, s in sorted(self.shape_npcs.items()) if not s.get('answered', False)]
                    if unanswered:
                        self.quiz_station_index = unanswered[0]
                        print(f"[OK] Next active Shape Station: {self.quiz_station_index}")
                    else:
                        self.quiz_station_index = tot_st + 1
                        print(f"[OK] All {tot_st} Shape Station(s) restored!")

                    # Trigger collect animations or bridge pan sequences
                    if self.map_name.lower() == 'map1.txt':
                        self.trigger_bridge_pan_sequence()
                    elif self.map_name.lower() in ['map2.txt', 'map3.txt']:
                        self.trigger_award_animation()
                        
                    if answered_count >= tot_st:
                        self.spawn_portals()
                        self.quiz_state = 0
                    else:
                        self.quiz_state = 0
                else:
                    tot_st = getattr(self, 'active_station_count', len(self.quiz_questions))
                    self.current_question_index += 1
                    if self.current_question_index < tot_st:
                        self.quiz_state = 0
                    else:
                        self.quiz_state = 5
                
                # Auto-save after completing question transitions
                save_student_progress(self.main_menu)

        # State 4: Out of tries reveal screen click (Recorded as wrong; player gets progression piece and continues without retrying)
        elif self.quiz_state == 4:
            box_w, box_h = 760, 350
            box_x = (self.width - box_w) // 2
            box_y = (self.height - box_h) // 2
            box_rect = pygame.Rect(box_x, box_y, box_w, box_h)
            btn_rect = pygame.Rect(box_x + (box_w - 260) // 2, box_y + 275, 260, 50)
            if (hasattr(self, 'out_of_tries_btn_rect') and self.out_of_tries_btn_rect and self.out_of_tries_btn_rect.collidepoint(pos)) or btn_rect.collidepoint(pos) or box_rect.collidepoint(pos):
                self.speed_boost_timer = 3.0
                self.eliminated_choices.clear()
                self.question_attempts[self.active_shape_id] = 0
                if self.is_quiz_map and self.active_shape_id in self.shape_npcs:
                    tot_st = getattr(self, 'active_station_count', len(self.shape_npcs))
                    self.shape_npcs[self.active_shape_id]['answered'] = True
                    answered_count = sum(1 for s in self.shape_npcs.values() if s['answered'])
                    
                    # Determine next unanswered station for non-linear progression
                    unanswered = [sid for sid, s in sorted(self.shape_npcs.items()) if not s.get('answered', False)]
                    if unanswered:
                        self.quiz_station_index = unanswered[0]
                        print(f"[OK] Next active Shape Station: {self.quiz_station_index}")
                    else:
                        self.quiz_station_index = tot_st + 1
                        print(f"[OK] All {tot_st} Shape Station(s) restored!")

                    # Trigger collect animations or bridge pan sequences
                    if self.map_name.lower() == 'map1.txt':
                        self.trigger_bridge_pan_sequence()
                    elif self.map_name.lower() in ['map2.txt', 'map3.txt']:
                        self.trigger_award_animation()
                        
                    if answered_count >= tot_st:
                        self.spawn_portals()
                        self.quiz_state = 0
                    else:
                        self.quiz_state = 0
                else:
                    tot_st = getattr(self, 'active_station_count', len(self.quiz_questions))
                    self.current_question_index += 1
                    if self.current_question_index < tot_st:
                        self.quiz_state = 0
                    else:
                        self.quiz_state = 5
                
                # Auto-save after completing question transitions
                save_student_progress(self.main_menu)
                
        # State 5: Final speech click
        elif self.quiz_state == 5:
            box_w, box_h = 760, 360
            box_x = (self.width - box_w) // 2
            box_y = (self.height - box_h) // 2
            btn_rect = pygame.Rect(box_x + (box_w - 240) // 2, box_y + 280, 240, 50)
            if btn_rect.collidepoint(pos):
                self.quiz_state = 6
                self.npc_oldman_found = False
                print("[NPC] Old Man disappeared from Quarter 1")
                save_student_progress(self.main_menu)
                if not self.portals:
                    self.spawn_portals()
                if hasattr(self.main_menu, 'audio_manager'):
                    self.main_menu.audio_manager.play_sfx("portal_transition")
                self.warp_out_active = True
                self.warp_out_timer = self.warp_out_duration
 
        # State 10: Old Man Warning Dialog OK Click
        elif self.quiz_state == 10:
            box_w, box_h = 720, 300
            box_x = (self.width - box_w) // 2
            box_y = (self.height - box_h) // 2
            btn_rect = pygame.Rect(box_x + (box_w - 240) // 2, box_y + 225, 240, 50)
            if btn_rect.collidepoint(pos):
                self.quiz_state = 0
                self.oldman_interaction_cooldown = 5.0  # 5 seconds to walk away
                self.player_block_timer = 0.0
                save_student_progress(self.main_menu)

        # State 11: Old Man Riddle Dialog Choice Clicks
        elif self.quiz_state == 11:
            box_w, box_h = 780, 480
            box_x = (self.width - box_w) // 2
            box_y = (self.height - box_h) // 2
            
            button_w, button_h = 680, 52
            button_x = box_x + (box_w - button_w) // 2
            button_y_start = box_y + 175
            spacing = 64
            
            riddle_data = getattr(self, 'selected_riddle', self.oldman_riddle_pool[0])
            choices = riddle_data.get("choices", ["A. Triangle", "B. Square", "C. Circle", "D. Rectangle"])
            correct_idx = riddle_data.get("correct", 2)
            
            for i in range(len(choices)):
                b_y = button_y_start + i * spacing
                btn_rect = pygame.Rect(button_x, b_y, button_w, button_h)
                if btn_rect.collidepoint(pos):
                    if i == correct_idx:
                        self.quiz_state = 13  # Correct dialog
                        print("[OK] Riddle correct answer selected!")
                    else:
                        self.quiz_state = 12  # Wrong dialog
                        print("[FAIL] Riddle incorrect answer selected!")
                    break

        # State 12: Old Man Riddle Wrong Retry Click
        elif self.quiz_state == 12:
            box_w, box_h = 720, 300
            box_x = (self.width - box_w) // 2
            box_y = (self.height - box_h) // 2
            btn_rect = pygame.Rect(box_x + (box_w - 240) // 2, box_y + 220, 240, 50)
            if btn_rect.collidepoint(pos):
                self.quiz_state = 11  # Go back to question

        # State 13: Old Man Riddle Correct Click
        elif self.quiz_state == 13:
            box_w, box_h = 720, 300
            box_x = (self.width - box_w) // 2
            box_y = (self.height - box_h) // 2
            btn_rect = pygame.Rect(box_x + (box_w - 240) // 2, box_y + 220, 240, 50)
            if btn_rect.collidepoint(pos):
                self.oldman_riddle_answered = True
                self.quiz_state = 14  # Go to final speech

        # State 14: Old Man Final speech OK Click
        elif self.quiz_state == 14:
            box_w, box_h = 760, 320
            box_x = (self.width - box_w) // 2
            box_y = (self.height - box_h) // 2
            btn_rect = pygame.Rect(box_x + (box_w - 240) // 2, box_y + 240, 240, 50)
            if btn_rect.collidepoint(pos):
                self.speed_boost_timer = 3.0
                self.quiz_state = 6
                self.oldman_interaction_cooldown = 5.0  # 5 seconds to walk away
                self.player_block_timer = 0.0
                if not self.portals:
                    self.spawn_portals()
                if hasattr(self.main_menu, 'audio_manager'):
                    self.main_menu.audio_manager.play_sfx("portal_transition")
                self.warp_out_active = True
                self.warp_out_timer = self.warp_out_duration

        # State 20: Old Man map3 Warning Dialog OK Click
        elif self.quiz_state == 20:
            box_w, box_h = 720, 300
            box_x = (self.width - box_w) // 2
            box_y = (self.height - box_h) // 2
            btn_rect = pygame.Rect(box_x + (box_w - 240) // 2, box_y + 225, 240, 50)
            if btn_rect.collidepoint(pos):
                self.quiz_state = 0
                self.oldman_interaction_cooldown = 5.0  # 5 seconds to walk away
                self.player_block_timer = 0.0

        # State 21: Old Man map3 Solved Dialog OK Click
        elif self.quiz_state == 21:
            box_w, box_h = 720, 300
            box_x = (self.width - box_w) // 2
            box_y = (self.height - box_h) // 2
            btn_rect = pygame.Rect(box_x + (box_w - 240) // 2, box_y + 225, 240, 50)
            if btn_rect.collidepoint(pos):
                self.quiz_state = 6
                if not self.portals:
                    self.spawn_portals()  # Spawn the portal now!
                if hasattr(self.main_menu, 'audio_manager'):
                    self.main_menu.audio_manager.play_sfx("portal_transition")
                self.warp_out_active = True
                self.warp_out_timer = self.warp_out_duration

        # State 22: Old Man map3 Intro Dialog OK Click
        elif self.quiz_state == 22:
            box_w, box_h = 720, 300
            box_x = (self.width - box_w) // 2
            box_y = (self.height - box_h) // 2
            btn_rect = pygame.Rect(box_x + (box_w - 240) // 2, box_y + 225, 240, 50)
            if btn_rect.collidepoint(pos):
                self.quiz_state = 0
                self.puzzle_active = True
                self.state_machine.push(State.CognitivePuzzle, {"puzzle": "jigsaw"})
                if not self.puzzle_pieces:
                    self.init_puzzle()
                self.player_block_timer = 0.5  # brief cooldown

        # Check Portal click or Click-to-Move when exploring the stage (State.Exploration only)
        if self.state_machine.allows_movement() and self.quiz_state in [0, 6] and not getattr(self, 'puzzle_active', False):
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

        # Update celebration particles & victory report card
        if hasattr(self, 'celebration_particles'):
            self.celebration_particles.update(dt)
        if hasattr(self, 'dust_particles'):
            self.dust_particles.update(dt)
        if hasattr(self, 'victory_card') and self.victory_card.active:
            self.victory_card.update(dt)
            return

        # Update instructions modal & greeting dialog
        if hasattr(self, 'instruction_modal') and self.instruction_modal.is_active():
            hold_time = time.time() - self.fist_start_time if getattr(self, 'fist_start_time', 0) > 0 else 0.0
            is_fist = (getattr(self, 'current_gesture', '') == "FIST") or getattr(self, 'fist_closed', False)
            fist_pct = min(1.0, hold_time / self.CLICK_HOLD_TIME) if is_fist and hold_time > 0 else 0.0
            if self.instruction_modal.update(dt, cursor_pos=self.cursor_pos, fist_pct=fist_pct, is_fist=is_fist):
                self.fist_start_time = 0
                if getattr(self, 'main_menu', None):
                    self.main_menu.fist_start_time = time.time()
                    self.main_menu.click_ready = False
                return
            if is_fist and hold_time >= self.CLICK_HOLD_TIME:
                self.instruction_modal.handle_fist_hold(is_fist, hold_time, self.CLICK_HOLD_TIME, cursor_pos=self.cursor_pos)
                self.fist_start_time = 0
                self.sync_ui_state()
            return

        if hasattr(self, 'greeting_dialog') and self.greeting_dialog.is_active():
            self.greeting_dialog.update(dt)
            hold_time = time.time() - self.fist_start_time if self.fist_start_time > 0 else 0.0
            if self.greeting_dialog.handle_fist_hold(self.current_gesture == "FIST", hold_time, self.CLICK_HOLD_TIME):
                self.fist_start_time = 0
                target_sid = getattr(self.greeting_dialog, 'target_station_idx', None) or self.quiz_station_index
                self.quiz_station_index = target_sid
                self.active_shape_id = target_sid
                self.current_question_index = target_sid - 1
                self.quiz_state = 1
                self.selected_choice_index = -1
                self.eliminated_choices.clear()
                self.question_attempts[self.active_shape_id] = 0
                self.sync_ui_state()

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
                missed_ids = [
                self.quiz_questions[int(k) - 1].get("id")
                for k, v in self.first_attempt_correct.items()
                if not v and str(k).isdigit() and 0 <= int(k) - 1 < len(self.quiz_questions) and self.quiz_questions[int(k) - 1].get("id")
            ]
                s_num = getattr(self, 'summative_num', 1)
                if not getattr(self, 'completed', False):
                    self.completed = True
                    from db.save_system import mark_quarter_completed
                    mark_quarter_completed(self.main_menu, "quarter1", score=score, percentage=percentage, total_questions=total_questions, summative_num=s_num, missed_ids=missed_ids, correct_answers=correct_answers)
                self.victory_card.show(total_questions=total_questions, correct_first_try=correct_answers, score=score)
            return

        # 10-Minute Stage Timer (frozen during Cognitive Puzzles or Pause)
        if not getattr(self, 'completed', False) and not self.time_up_dialog_active and not self.state_machine.is_cognitive_puzzle():
            self.stage_time_remaining = max(0.0, self.stage_time_remaining - dt)
            if self.stage_time_remaining <= 60.0 and not getattr(self, 'timer_warning_played', False):
                self.timer_warning_played = True
                if hasattr(self.main_menu, 'audio_manager'):
                    self.main_menu.audio_manager.play_sfx("timer_warning")
            if self.stage_time_remaining <= 0.0:
                self.stage_time_remaining = 0.0
                self.time_up_dialog_active = True
                print("[TIME] Quarter 1 Time's Up!")

        if self.time_up_dialog_active:
            return

        # When in State.CognitivePuzzle, world logic is paused and only puzzle updates
        if self.state_machine.is_cognitive_puzzle() or getattr(self, 'puzzle_active', False):
            self.update_puzzle()
            return

        # Update Pathfinder Visual Guide Trail
        if hasattr(self, 'path_guide'):
            self.path_guide.update(dt)
            
        # Update cooldowns
        if self.teleport_cooldown > 0:
            self.teleport_cooldown -= dt

        if hasattr(self, 'oldman_interaction_cooldown') and self.oldman_interaction_cooldown > 0:
            self.oldman_interaction_cooldown = max(0.0, self.oldman_interaction_cooldown - dt)

        # Update block timer
        if self.player_block_timer > 0:
            self.player_block_timer = max(0.0, self.player_block_timer - dt)

        # Update Area Title animation elapsed time
        if self.title_active:
            self.title_elapsed += dt
            if self.title_elapsed >= self.title_duration:
                self.title_active = False

        # Update Speed Boost & Sparkles
        if hasattr(self, 'speed_boost_timer') and self.speed_boost_timer > 0 and self.quiz_state in [0, 6] and not getattr(self, 'camera_pan_active', False) and not getattr(self, 'puzzle_active', False) and getattr(self, 'player_block_timer', 0) <= 0:
            self.speed_boost_timer = max(0.0, self.speed_boost_timer - dt)

        if hasattr(self, 'speed_sparkles') and self.speed_sparkles:
            surviving_sp = []
            for sp in self.speed_sparkles:
                sp["x"] += sp["vx"]
                sp["y"] += sp["vy"]
                sp["life"] -= dt
                if sp["life"] > 0:
                    surviving_sp.append(sp)
            self.speed_sparkles = surviving_sp


        # Update Shape NPC animation frame
        if self.is_quiz_map:
            self.shape_npc_anim_timer += 1
            if self.shape_npc_anim_timer >= 14:
                self.shape_npc_anim_timer = 0
                self.shape_npc_anim_frame = (self.shape_npc_anim_frame + 1) % 8

        # Proximity interaction check for Shape Station NPCs (Dynamic & Non-Linear)
        if self.quiz_state == 0 and self.is_quiz_map and hasattr(self, 'shape_npcs'):
            nearby_station_found = False
            for station_id, npc in self.shape_npcs.items():
                if npc.get("answered", False):
                    continue
                player_center_x = self.player_x + TILE_SIZE // 2
                player_center_y = self.player_y + TILE_SIZE // 2
                npc_center_x = npc["x"] + TILE_SIZE // 2
                npc_center_y = npc["y"] + TILE_SIZE // 2
                dist = math.hypot(player_center_x - npc_center_x, player_center_y - npc_center_y)
                if dist < TILE_SIZE * 1.5:
                    nearby_station_found = True
                    self.quiz_station_index = station_id
                    self.active_shape_id = station_id
                    self.current_question_index = station_id - 1
                    p_dx = npc["x"] - self.player_x
                    p_dy = npc["y"] - self.player_y
                    if abs(p_dx) > abs(p_dy):
                        self.player_dir = "right" if p_dx > 0 else "left"
                    else:
                        self.player_dir = "down" if p_dy > 0 else "up"
                    
                    # Show NPC Greeting Dialog smoothly
                    if not self.greeting_dialog.is_active() and not self.instruction_modal.is_active():
                        from core.npc_scripts import get_station_script
                        student_name = "Student"
                        if hasattr(self.main_menu, 'selected_student') and self.main_menu.selected_student:
                            student_name = self.main_menu.selected_student.get('first_name', 'Student')
                        script_data = get_station_script("quarter1", self.map_name, station_id, student_name)
                        sprite_frame = None
                        if hasattr(self, 'shape_sprites') and station_id in self.shape_sprites:
                            frames = self.shape_sprites[station_id]
                            if frames:
                                sprite_frame = frames[self.shape_npc_anim_frame % len(frames)]
                        self.greeting_dialog.show(script_data, sprite_frame=sprite_frame, station_idx=station_id, theme="forest")
                    break

            if not nearby_station_found:
                if self.greeting_dialog.is_active() and hasattr(self, 'shape_npcs') and self.greeting_dialog.target_station_idx in self.shape_npcs:
                    self.greeting_dialog.hide()

        # Proximity interaction check for Old Man NPC (All Quarter 1 Maps: map1, map2, map3)
        if self.quiz_state == 0 and self.map_name.lower() in ['map1.txt', 'map2.txt', 'map3.txt'] and self.npc_oldman_found and self.player_block_timer <= 0 and not self.puzzle_solved and getattr(self, 'oldman_interaction_cooldown', 0.0) <= 0:
            player_center_x = self.player_x + TILE_SIZE // 2
            player_center_y = self.player_y + TILE_SIZE // 2
            oldman_center_x = self.npc_oldman_x + TILE_SIZE // 2
            oldman_center_y = self.npc_oldman_y + TILE_SIZE // 2
            dist = math.hypot(player_center_x - oldman_center_x, player_center_y - oldman_center_y)
            req_count = getattr(self, 'active_station_count', len(self.shape_npcs)) if self.is_quiz_map else 0
            answered_count = sum(1 for s in self.shape_npcs.values() if s['answered']) if self.is_quiz_map else req_count
            trigger_dist = TILE_SIZE * 3.5 if answered_count >= req_count else TILE_SIZE * 1.5
            if dist < trigger_dist:
                # Face player towards Old Man
                p_dx = self.npc_oldman_x - self.player_x
                p_dy = self.npc_oldman_y - self.player_y
                if abs(p_dx) > abs(p_dy):
                    self.player_dir = "right" if p_dx > 0 else "left"
                else:
                    self.player_dir = "down" if p_dy > 0 else "up"

                # Check if all active cloud shape questions are answered
                if answered_count < req_count:
                    self.quiz_state = 20  # Warning dialog state
                else:
                    # Let player solve the puzzle! Go to introduction dialog first
                    self.quiz_state = 22
                    self.player_block_timer = 0.5

        self.update_player_movement()
        self.check_portal_teleport_on_hold()

        for portal in self.portals:
            portal.update_animation()

        self.update_camera()

    # ============================================================
    # UPDATE PLAYER MOVEMENT
    # ============================================================
    def update_player_movement(self):
        if not self.state_machine.allows_movement() or self.player_block_timer > 0 or self.camera_pan_active:
            self.anim_frame = 0
            self.click_dest = None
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

        # Check if player tries to walk onto water 'w' on the bridge in map1.txt
        if self.map_name.lower() == 'map1.txt' and vx > 0:
            player_col = int((self.player_x + TILE_SIZE // 2) // TILE_SIZE)
            player_row = int((self.player_y + TILE_SIZE // 2) // TILE_SIZE)
            # Columns 36 to 46 is the bridge area (including start/end bricks)
            if player_row in [3, 4] and 36 <= player_col <= 46:
                if not self.can_move(self.player_x + SPEED, self.player_y):
                    next_col = player_col + 1
                    if next_col <= 46:
                        tile_r3 = self.game_map[3][next_col] if 3 < len(self.game_map) and next_col < len(self.game_map[3]) else ''
                        tile_r4 = self.game_map[4][next_col] if 4 < len(self.game_map) and next_col < len(self.game_map[4]) else ''
                        if tile_r3 == 'w' or tile_r4 == 'w':
                            self.show_bridge_warning("I should answer the questions to build the bridge!")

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
                    terrain_color=(160, 210, 140)
                )
            if self.anim_timer >= (8 if getattr(self, 'speed_boost_timer', 0) > 0 else 12):
                self.anim_timer = 0
                self.anim_frame = (self.anim_frame + 1) % 2
                if hasattr(self.main_menu, 'audio_manager'):
                    self.main_menu.audio_manager.play_sfx("footstep_grass")

            # Spawn celebration sparkles during speed boost sprint
            if getattr(self, 'speed_boost_timer', 0) > 0 and random.random() < 0.4:
                f_cols = [(255, 215, 0), (239, 68, 68), (34, 197, 94), (59, 130, 246), (245, 158, 11)]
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
            if False:  # Disabled autotiling to use solid 100.png directly
                col = int(world_x / TILE_SIZE)
                row = int(world_y / TILE_SIZE)
                idx = self.get_autotile_index(row, col)
                image = self.autotile_images.get(idx, self.tile_images.get('T', self.fallback_tile))
            else:
                image = self.tile_images.get(c, self.fallback_tile)
                if c in ['X', 'Y', 'Z']:
                    w = int(64 * ZOOM)
                    h = int(96 * ZOOM)
                    k = (image, w, h)
                    scaled_image = self._scaled_tile_cache.get(k)
                    if scaled_image is None:
                        scaled_image = pygame.transform.scale(image, (w, h)).convert_alpha()
                        self._scaled_tile_cache[k] = scaled_image
                    screen_y_shifted = screen_y - int(64 * ZOOM)
                    self.screen.blit(scaled_image, (screen_x, screen_y_shifted))
                else:
                    scaled_size = int(TILE_SIZE * ZOOM)
                    scaled_image = self._scaled_tile_cache.get(image)
                    if scaled_image is None:
                        scaled_image = pygame.transform.scale(image, (scaled_size, scaled_size)).convert_alpha()
                        self._scaled_tile_cache[image] = scaled_image
                    self.screen.blit(scaled_image, (screen_x, screen_y))

    def build_prerendered_map(self):
        """Pre-renders Quarter 1 ground and obstacle layers for 60 FPS on target hardware."""
        scaled_size = int(TILE_SIZE * ZOOM)
        map_w = max(1, self.COLS * scaled_size)
        map_h = max(1, self.ROWS * scaled_size)
        self._bg_map_surface = pygame.Surface((map_w, map_h))
        self._fg_obstacles_surface = pygame.Surface((map_w, map_h), pygame.SRCALPHA)
        has_disp = pygame.display.get_surface() is not None

        def get_scaled_sq(c):
            raw = self.tile_images.get(c, self.fallback_tile)
            s = self._scaled_tile_cache.get(raw)
            if s is None:
                s = pygame.transform.scale(raw, (scaled_size, scaled_size))
                if has_disp:
                    try:
                        s = s.convert_alpha()
                    except Exception:
                        pass
                self._scaled_tile_cache[raw] = s
            return s

        def get_scaled_tall(c):
            raw = self.tile_images.get(c, self.fallback_tile)
            w = int(64 * ZOOM)
            h = int(96 * ZOOM)
            k = (raw, w, h)
            s = self._scaled_tile_cache.get(k)
            if s is None:
                s = pygame.transform.scale(raw, (w, h))
                if has_disp:
                    try:
                        s = s.convert_alpha()
                    except Exception:
                        pass
                self._scaled_tile_cache[k] = s
            return s

        grass_img = get_scaled_sq('G')
        for row in range(self.ROWS):
            r_str = self.render_map[row] if row < len(self.render_map) else ""
            py = row * scaled_size
            for col in range(self.COLS):
                px = col * scaled_size
                self._bg_map_surface.blit(grass_img, (px, py))
                if col < len(r_str):
                    tile_char = r_str[col]
                    if tile_char not in ('T', 'X', 'Y', 'Z', 'G'):
                        self._bg_map_surface.blit(get_scaled_sq(tile_char), (px, py))
                    elif tile_char == 'T':
                        self._fg_obstacles_surface.blit(get_scaled_sq('T'), (px, py))

        for row in range(self.ROWS):
            r_str = self.render_map[row] if row < len(self.render_map) else ""
            py = row * scaled_size - int(64 * ZOOM)
            for col in range(len(r_str)):
                tile_char = r_str[col]
                if tile_char in ('X', 'Y', 'Z'):
                    self._fg_obstacles_surface.blit(get_scaled_tall(tile_char), (col * scaled_size, py))

        if has_disp:
            try:
                self._bg_map_surface = self._bg_map_surface.convert()
                self._fg_obstacles_surface = self._fg_obstacles_surface.convert_alpha()
            except Exception:
                pass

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
                    try:
                        scaled_sprite = scaled_sprite.convert_alpha()
                    except Exception:
                        pass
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
                    try:
                        scaled_sprite = scaled_sprite.convert_alpha()
                    except Exception:
                        pass
                self._scaled_sprite_cache[sprite] = scaled_sprite
            self.screen.blit(scaled_sprite, (screen_x, screen_y))

    def draw_answered_checkmark(self, x, y):
        screen_x = (x - self.camera_x) * ZOOM
        screen_y = (y - self.camera_y) * ZOOM
        if (-TILE_SIZE * ZOOM <= screen_x <= self.width + TILE_SIZE * ZOOM and
                -TILE_SIZE * ZOOM <= screen_y <= self.height + TILE_SIZE * ZOOM):
            center_x = screen_x + (TILE_SIZE * ZOOM) // 2
            tip_y = screen_y - int(10 * ZOOM)
            p1 = (center_x - int(6 * ZOOM), tip_y - int(2 * ZOOM))
            p2 = (center_x - int(1 * ZOOM), tip_y + int(4 * ZOOM))
            p3 = (center_x + int(6 * ZOOM), tip_y - int(5 * ZOOM))
            pygame.draw.lines(self.screen, (34, 197, 94), False, [p1, p2, p3], int(3 * ZOOM))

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
    def _draw_q1_post_puzzle_overlays(self):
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
            self._warp_overlay_surf.fill((220, 252, 231, int(progress * 255)))
            center = (self.width // 2, self.height // 2)
            max_r = int(math.hypot(self.width, self.height) / 2)
            r = int(progress * max_r)
            if r > 0:
                pygame.draw.circle(self._warp_overlay_surf, (34, 197, 94, int((1.0 - progress) * 230)), center, r, max(3, int(10 * ZOOM)))
                pygame.draw.circle(self._warp_overlay_surf, (250, 204, 21, int((1.0 - progress) * 200)), center, max(1, r - 8), max(2, int(4 * ZOOM)))
            self.screen.blit(self._warp_overlay_surf, (0, 0))

        # In-Game Universal Pause Button & Modal
        self.pause_menu.draw_button(self.cursor_pos)
        if self.pause_menu.is_paused:
            self.pause_menu.draw_modal(self.cursor_pos)

        # Draw Celebration Particles
        if hasattr(self, 'celebration_particles'):
            self.celebration_particles.draw(self.screen)

        # Draw 3-Star Victory Report Card Modal
        if hasattr(self, 'victory_card') and self.victory_card.active:
            self.victory_card.draw(self.cursor_pos)

        # Draw Proximity NPC Greeting Dialog
        if hasattr(self, 'greeting_dialog') and self.greeting_dialog.is_active():
            hold_pct = (time.time() - self.fist_start_time) / self.CLICK_HOLD_TIME if self.fist_start_time > 0 else 0.0
            self.greeting_dialog.draw(self.cursor_pos, hold_pct)

        # Draw Map Instructions Modal
        if hasattr(self, 'instruction_modal') and self.instruction_modal.is_active():
            hold_pct = (time.time() - self.fist_start_time) / self.CLICK_HOLD_TIME if self.fist_start_time > 0 else 0.0
            self.instruction_modal.draw(self.cursor_pos, hold_pct)

    def draw(self):
        is_puzzle = self.state_machine.is_cognitive_puzzle() or getattr(self, 'puzzle_active', False)
        if not is_puzzle:
            self._puzzle_backdrop_surf = None
        elif getattr(self, '_puzzle_backdrop_surf', None) is not None and self._puzzle_backdrop_surf.get_size() == (self.width, self.height):
            self.screen.blit(self._puzzle_backdrop_surf, (0, 0))
            self.draw_puzzle(skip_dim=True)
            self._draw_q1_post_puzzle_overlays()
            return

        self.screen.fill((0, 0, 0))

        cam_px = int(self.camera_x * ZOOM)
        cam_py = int(self.camera_y * ZOOM)

        # Pass 1: Pre-rendered ground & path layer (ALWAYS IN THE BACK)
        if getattr(self, '_bg_map_surface', None) is not None:
            self.screen.blit(self._bg_map_surface, (-cam_px, -cam_py))
        else:
            start_col = max(0, int(self.camera_x / TILE_SIZE) - 2)
            end_col = min(self.COLS, int((self.camera_x + self.width / ZOOM) / TILE_SIZE) + 3)
            start_row = max(0, int(self.camera_y / TILE_SIZE) - 2)
            end_row = min(self.ROWS, int((self.camera_y + self.height / ZOOM) / TILE_SIZE) + 3)
            for row in range(start_row, end_row):
                for col in range(start_col, end_col):
                    if row < len(self.render_map) and col < len(self.render_map[row]):
                        self.draw_tile('G', col * TILE_SIZE, row * TILE_SIZE)
                        tile_char = self.render_map[row][col]
                        if tile_char not in ['T', 'X', 'Y', 'Z', 'G']:
                            self.draw_tile(tile_char, col * TILE_SIZE, row * TILE_SIZE)

        # Pass 2: Pre-rendered Walls, Trees, and Obstacles (ALWAYS IN THE BACK - Never overlaps floating graphics)
        if getattr(self, '_fg_obstacles_surface', None) is not None:
            self.screen.blit(self._fg_obstacles_surface, (-cam_px, -cam_py))
        else:
            start_col = max(0, int(self.camera_x / TILE_SIZE) - 2)
            end_col = min(self.COLS, int((self.camera_x + self.width / ZOOM) / TILE_SIZE) + 3)
            start_row = max(0, int(self.camera_y / TILE_SIZE) - 2)
            end_row = min(self.ROWS, int((self.camera_y + self.height / ZOOM) / TILE_SIZE) + 3)
            for row in range(start_row, end_row):
                for col in range(start_col, end_col):
                    if row < len(self.render_map) and col < len(self.render_map[row]):
                        tile_char = self.render_map[row][col]
                        if tile_char in ['T', 'X', 'Y', 'Z']:
                            self.draw_tile(tile_char, col * TILE_SIZE, row * TILE_SIZE)

        if not self.is_quiz_map or self.quiz_state == 6 or self.map_name.lower() in ['map1.txt', 'map2.txt', 'map3.txt']:
            for portal in self.portals:
                portal.draw(self.screen, self.camera_x, self.camera_y, ZOOM, self.width, self.height)

        # Draw Hierarchy Pathfinder Visual Guide Trail
        if hasattr(self, 'path_guide'):
            self.path_guide.draw()

        # Draw Click-to-Move Target Beacon
        if getattr(self, 'click_dest', None) is not None:
            cd_screen_x = int((self.click_dest[0] - self.camera_x + TILE_SIZE // 2) * ZOOM)
            cd_screen_y = int((self.click_dest[1] - self.camera_y + TILE_SIZE // 2) * ZOOM)
            pulse = math.sin(self.frame_counter * 0.2) * 3 + 8
            pygame.draw.circle(self.screen, (56, 189, 248), (cd_screen_x, cd_screen_y), int(pulse), 2)
            pygame.draw.circle(self.screen, (255, 255, 255), (cd_screen_x, cd_screen_y), 3)

        # Pass 3: Ground Pedestals and Character / NPC Bodies
        if self.is_quiz_map:
            pulse_phase = self.frame_counter * 0.15
            for num, npc in self.shape_npcs.items():
                cx = (npc["x"] + TILE_SIZE // 2 - self.camera_x) * ZOOM
                cy = (npc["y"] + TILE_SIZE - self.camera_y) * ZOOM
                is_answered = npc.get("answered", False)
                is_active = (num == self.quiz_station_index and not is_answered and self.quiz_state == 0)

                # Ground pedestal & contact shadow
                is_first_correct = self.first_attempt_correct.get(num, True)
                if is_answered:
                    ped_color = (34, 197, 94) if is_first_correct else (239, 68, 68)
                else:
                    ped_color = (250, 204, 21)
                draw_npc_ground_pedestal(
                    self.screen, cx, cy,
                    rx=int(16 * ZOOM), ry=int(8 * ZOOM),
                    is_active=is_active,
                    color=ped_color,
                    pulse_phase=pulse_phase
                )

                # Body Sprite
                sprite_data = self.shape_sprites.get(num)
                if sprite_data:
                    if isinstance(sprite_data, list) and len(sprite_data) > 0:
                        current_frame = sprite_data[self.shape_npc_anim_frame]
                        self.draw_npc_static(npc["x"], npc["y"], current_frame)
                    else:
                        self.draw_npc_static(npc["x"], npc["y"], sprite_data)

        if self.npc_oldman_found:
            om_cx = (self.npc_oldman_x + TILE_SIZE // 2 - self.camera_x) * ZOOM
            om_cy = (self.npc_oldman_y + TILE_SIZE - self.camera_y) * ZOOM
            is_om_active = not self.puzzle_solved and self.quiz_state == 0
            draw_npc_ground_pedestal(self.screen, om_cx, om_cy, rx=int(16 * ZOOM), ry=int(8 * ZOOM), is_active=is_om_active, color=(59, 130, 246), pulse_phase=self.frame_counter * 0.12)
            self.draw_npc_static(self.npc_oldman_x, self.npc_oldman_y, self.npc_oldman_sprite)

        if self.npc_skeleton_found:
            sk_cx = (self.npc_skeleton_x + TILE_SIZE // 2 - self.camera_x) * ZOOM
            sk_cy = (self.npc_skeleton_y + TILE_SIZE - self.camera_y) * ZOOM
            draw_npc_ground_pedestal(self.screen, sk_cx, sk_cy, rx=int(16 * ZOOM), ry=int(8 * ZOOM), is_active=False, color=(168, 85, 247))
            self.draw_npc_static(self.npc_skeleton_x, self.npc_skeleton_y, self.npc_skeleton_sprite)

        if self.npc_knight_found:
            kn_cx = (self.npc_knight_x + TILE_SIZE // 2 - self.camera_x) * ZOOM
            kn_cy = (self.npc_knight_y + TILE_SIZE - self.camera_y) * ZOOM
            is_kn_active = (self.quiz_state == 6)
            draw_npc_ground_pedestal(self.screen, kn_cx, kn_cy, rx=int(16 * ZOOM), ry=int(8 * ZOOM), is_active=is_kn_active, color=(59, 130, 246), pulse_phase=self.frame_counter * 0.12)
            sprites = None
            if self.npc_knight_dir == "left":
                sprites = self.npc_knight_left_sprites
            elif self.npc_knight_dir == "right":
                sprites = self.npc_knight_right_sprites
            elif self.npc_knight_dir == "up":
                sprites = self.npc_knight_up_sprites
            else:
                sprites = self.npc_knight_down_sprites

            if sprites:
                self.draw_npc_static(self.npc_knight_x, self.npc_knight_y, sprites[0])
            elif self.npc_knight_sprite:
                self.draw_npc_static(self.npc_knight_x, self.npc_knight_y, self.npc_knight_sprite)

        self.draw_player()

        # Pass 4: Floating Graphics, Overhead Badges & Beacon Markers (ALWAYS ON TOP)
        if self.is_quiz_map:
            for num, npc in self.shape_npcs.items():
                cx = (npc["x"] + TILE_SIZE // 2 - self.camera_x) * ZOOM
                top_y = (npc["y"] - self.camera_y) * ZOOM
                is_answered = npc.get("answered", False)
                is_active = (num == self.quiz_station_index and not is_answered and self.quiz_state == 0)
                is_first_correct = self.first_attempt_correct.get(num, True)

                if is_answered:
                    if is_first_correct:
                        draw_beacon_marker(self.screen, cx, top_y, color=(34, 197, 94), beacon_type="check", offset_y=int(-30 * ZOOM))
                    else:
                        draw_beacon_marker(self.screen, cx, top_y, color=(239, 68, 68), beacon_type="cross", offset_y=int(-30 * ZOOM))
                else:
                    # Every single unanswered station NPC displays a floating question mark (no names overhead)
                    q_col = (250, 204, 21) if is_active else (251, 191, 36)
                    draw_beacon_marker(self.screen, cx, top_y, color=q_col, beacon_type="question", offset_y=int(-32 * ZOOM))

        if self.npc_oldman_found:
            om_cx = (self.npc_oldman_x + TILE_SIZE // 2 - self.camera_x) * ZOOM
            om_top = (self.npc_oldman_y - self.camera_y) * ZOOM
            is_om_active = not self.puzzle_solved and self.quiz_state == 0
            if is_om_active:
                draw_beacon_marker(self.screen, om_cx, om_top, color=(59, 130, 246), beacon_type="exclamation", offset_y=int(-32 * ZOOM))

        if self.npc_skeleton_found:
            pass

        if self.npc_knight_found:
            kn_cx = (self.npc_knight_x + TILE_SIZE // 2 - self.camera_x) * ZOOM
            kn_top = (self.npc_knight_y - self.camera_y) * ZOOM
            is_kn_active = (self.quiz_state == 6)
            if is_kn_active:
                draw_beacon_marker(self.screen, kn_cx, kn_top, color=(59, 130, 246), beacon_type="exclamation", offset_y=int(-32 * ZOOM))

        self.draw_ui()

        # Draw speed boost sprint sparkles
        if hasattr(self, 'speed_sparkles'):
            for sp in self.speed_sparkles:
                sx = (sp["x"] - self.camera_x) * ZOOM
                sy = (sp["y"] - self.camera_y) * ZOOM
                if 0 <= sx <= self.width and 0 <= sy <= self.height:
                    life_pct = max(0.0, min(1.0, sp.get("life", 0.5) / 0.5))
                    r = max(1, int(sp.get("rad", 3) * life_pct))
                    pygame.draw.circle(self.screen, sp.get("color", (255, 215, 0)), (int(sx), int(sy)), r)

        # Draw jigsaw piece or bridge tile award animation (flies down to bottom-center objectives HUD)
        if self.award_anim_active:
            elapsed = (pygame.time.get_ticks() - self.award_anim_start_time) / 1000.0
            if elapsed >= 0:
                if elapsed > 1.2:
                    self.award_anim_active = False
                else:
                    # Choose sprite and text based on map
                    if self.map_name.lower() == 'map1.txt':
                        sprite_to_draw = self.tile_images.get('B', self.fallback_tile)
                        banner_text = "NEW BRIDGE TILE COMPLETED!"
                    else:
                        # Use the actual shape image if available
                        shape_id = getattr(self, 'award_shape_id', None)
                        if shape_id and shape_id in self.shape_piece_images:
                            sprite_to_draw = self.shape_piece_images[shape_id]
                        else:
                            sprite_to_draw = self.award_piece_sprite
                        
                        shapes_names = {1: "CIRCLE", 2: "HEART", 3: "SQUARE", 4: "STAR", 5: "DIAMOND"}
                        shape_name = shapes_names.get(shape_id, "PIECE")
                        banner_text = f"NEW {shape_name} SHAPE COLLECTED!"
                    
                    if sprite_to_draw:
                        if elapsed <= 0.4:
                            scale = min(1.2, 1.2 * (elapsed / 0.4))
                            alpha = 255
                            x = self.width // 2
                            y = self.height // 2
                        else:
                            t = min(1.0, (elapsed - 0.4) / 0.8)
                            scale = 1.2 * (1.0 - t * 0.85)
                            alpha = int(255 * (1.0 - t))
                            x = self.width // 2
                            y = self.height // 2 + t * (self.height - 60 - self.height // 2)
                            
                        size = int(160 * scale)
                        if size > 0:
                            try:
                                scaled_sprite = pygame.transform.smoothscale(sprite_to_draw, (size, size))
                                if alpha < 255:
                                    scaled_sprite.set_alpha(alpha)
                                self.screen.blit(scaled_sprite, (x - size // 2, y - size // 2))
                            except Exception:
                                pass
                            
                            if elapsed <= 0.4:
                                award_font = pygame.font.SysFont("Comic Sans MS", 18, bold=True)
                                text_surf = award_font.render(banner_text, True, (255, 215, 0))
                                text_bg = pygame.Surface((text_surf.get_width() + 8, text_surf.get_height() + 8))
                                text_bg.set_alpha(180)
                                text_bg.fill((15, 23, 42))
                                self.screen.blit(text_bg, (x - text_surf.get_width() // 2 - 4, y - size // 2 - 34))
                                self.screen.blit(text_surf, (x - text_surf.get_width() // 2, y - size // 2 - 30))

        # Draw floating thought bubble warning above player's head
        if self.bridge_warning_message and pygame.time.get_ticks() - self.bridge_warning_timer < 3000:
            # Calculate player screen coordinates
            screen_x = (self.player_x - self.camera_x) * ZOOM
            screen_y = (self.player_y - self.camera_y) * ZOOM
            
            # Setup bubble dimensions
            bubble_font = pygame.font.SysFont("Comic Sans MS", 12, bold=True)
            text_surf = bubble_font.render(self.bridge_warning_message, True, (15, 23, 42))
            
            # Draw thought bubble shape
            bubble_w = text_surf.get_width() + 16
            bubble_h = text_surf.get_height() + 12
            bubble_x = screen_x + (TILE_SIZE * ZOOM) // 2 - bubble_w // 2
            bubble_y = screen_y - bubble_h - 10
            
            # Keep on screen bounds
            bubble_x = max(10, min(self.width - bubble_w - 10, bubble_x))
            bubble_y = max(10, bubble_y)
            
            # Draw white background and gold border
            pygame.draw.rect(self.screen, (255, 255, 255), (bubble_x, bubble_y, bubble_w, bubble_h), border_radius=6)
            pygame.draw.rect(self.screen, (218, 165, 32), (bubble_x, bubble_y, bubble_w, bubble_h), 2, border_radius=6)
            
            # Draw pointer pointing down to player
            ptr_x = screen_x + (TILE_SIZE * ZOOM) // 2
            ptr_y = screen_y - 10
            pygame.draw.polygon(self.screen, (255, 255, 255), [(ptr_x - 6, ptr_y - 6), (ptr_x + 6, ptr_y - 6), (ptr_x, ptr_y)])
            pygame.draw.polygon(self.screen, (218, 165, 32), [(ptr_x - 6, ptr_y - 6), (ptr_x + 6, ptr_y - 6), (ptr_x, ptr_y)], 2)
            
            self.screen.blit(text_surf, (bubble_x + 8, bubble_y + 6))

        # Draw Active Objective NPC Indicator and Off-Screen Compass Pointer
        self.draw_offscreen_compass_pointer()

        # Centered Dialog overlays for Shape Quiz
        if self.is_quiz_map:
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
            elif self.quiz_state == 10:
                self.draw_oldman_warning_dialog()
            elif self.quiz_state == 11:
                self.draw_oldman_riddle_dialog()
            elif self.quiz_state == 12:
                self.draw_oldman_wrong_dialog()
            elif self.quiz_state == 13:
                self.draw_oldman_correct_dialog()
            elif self.quiz_state == 14:
                self.draw_oldman_final_dialog()
            elif self.quiz_state == 20:
                self.draw_oldman_map3_warning_dialog()
            elif self.quiz_state == 21:
                self.draw_oldman_map3_solved_dialog()
            elif self.quiz_state == 22:
                self.draw_oldman_map3_intro_dialog()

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

        # Draw jigsaw puzzle overlay if active (freeze dimmed backdrop once for 60 FPS on AMD A4-6300)
        if is_puzzle:
            self.screen.blit(self._ensure_q1_puzzle_dim(), (0, 0))
            snap = self.screen.copy()
            if pygame.display.get_surface() is not None:
                try:
                    snap = snap.convert()
                except Exception:
                    pass
            self._puzzle_backdrop_surf = snap
            self.draw_puzzle(skip_dim=True)

        self._draw_q1_post_puzzle_overlays()

        # Draw Tactical Radar Mini-Map (Bottom Right)
        modal_open = (
            getattr(self, 'warp_out_active', False)
            or (hasattr(self, 'victory_card') and self.victory_card.active)
            or (hasattr(self, 'instruction_modal') and self.instruction_modal.is_active())
            or (hasattr(self, 'greeting_dialog') and self.greeting_dialog.is_active())
            or getattr(self.pause_menu, 'is_paused', False)
            or getattr(self, 'time_up_dialog_active', False)
            or getattr(self, 'quiz_state', 0) in [1, 2, 3, 4, 5, 10, 11, 12, 13, 14, 20, 21, 22]
            or self.state_machine.is_cognitive_puzzle()
            or getattr(self, 'puzzle_active', False)
        )
        if hasattr(self, 'minimap') and not modal_open:
            markers = []
            if hasattr(self, 'shape_npcs') and self.shape_npcs:
                for nid, npc in self.shape_npcs.items():
                    answered = npc.get("answered", False) if isinstance(npc, dict) else False
                    status = "completed" if answered else ("active" if nid == self.quiz_station_index else "upcoming")
                    nx = npc.get("x", 0) if isinstance(npc, dict) else 0
                    ny = npc.get("y", 0) if isinstance(npc, dict) else 0
                    markers.append({
                        "x": nx + TILE_SIZE // 2,
                        "y": ny + TILE_SIZE // 2,
                        "type": "station",
                        "status": status,
                        "num": nid,
                        "label": str(nid),
                    })
            elif hasattr(self, 'quiz_stations'):
                for num, pos in self.quiz_stations.items():
                    status = "active" if num == self.quiz_station_index else ("completed" if num < self.quiz_station_index else "upcoming")
                    markers.append({
                        "x": pos[0] * TILE_SIZE + TILE_SIZE // 2,
                        "y": pos[1] * TILE_SIZE + TILE_SIZE // 2,
                        "type": "station",
                        "status": status,
                        "num": num,
                        "label": str(num),
                    })

            if getattr(self, 'npc_oldman_found', False):
                markers.append({
                    "x": self.npc_oldman_x + TILE_SIZE // 2,
                    "y": self.npc_oldman_y + TILE_SIZE // 2,
                    "type": "npc",
                    "label": "!",
                })

            if hasattr(self, 'portals'):
                is_cleared = getattr(self, 'quiz_state', 0) == 6 or self.quiz_station_index > len(getattr(self, 'quiz_stations', {}))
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

    def draw_quiz_dialog(self):
        from core.npc_scripts import get_station_script
        student_name = "Student"
        if hasattr(self.main_menu, 'selected_student') and self.main_menu.selected_student:
            student_name = self.main_menu.selected_student.get('first_name', 'Student')

        q_idx = max(0, min(self.current_question_index, len(self.quiz_questions) - 1)) if self.quiz_questions else 0
        q_data = self.quiz_questions[q_idx] if self.quiz_questions else {"question": "", "choices": [], "correct": 0}
        script_data = get_station_script("quarter1", self.map_name, self.quiz_station_index, student_name)
        tot_st = max(1, getattr(self, 'active_station_count', len(self.quiz_questions)))
        speaker_name = script_data["name"]
        speaker_subtitle = f"{script_data['role']} - Station {self.quiz_station_index} of {tot_st}"
        sprite_frame = None

        if self.is_quiz_map and self.active_shape_id is not None:
            if hasattr(self, 'shape_sprites') and self.active_shape_id in self.shape_sprites:
                frames = self.shape_sprites[self.active_shape_id]
                if frames:
                    sprite_frame = frames[self.shape_npc_anim_frame % len(frames)]

        self.quiz_dialog.update(0.016)
        self.quiz_dialog.draw(
            cursor_pos=self.cursor_pos,
            q_data=q_data,
            speaker_name=speaker_name,
            speaker_subtitle=speaker_subtitle,
            sprite_frame=sprite_frame,
            station_idx=self.quiz_station_index,
            total_stations=tot_st,
            eliminated_choices=self.eliminated_choices
        )

    def draw_wrong_dialog(self):
        from core.npc_scripts import get_station_script
        student_name = "Student"
        if hasattr(self.main_menu, 'selected_student') and self.main_menu.selected_student:
            student_name = self.main_menu.selected_student.get('first_name', 'Student')

        script_data = get_station_script("quarter1", self.map_name, self.quiz_station_index, student_name)
        speaker_name = script_data["name"]

        self._draw_dialog_dim_overlay(150)

        box_w, box_h = 760, 360
        box_x = (self.width - box_w) // 2
        box_y = (self.height - box_h) // 2

        dialog_rect = pygame.Rect(box_x, box_y, box_w, box_h)
        pygame.draw.rect(self.screen, (15, 23, 42), dialog_rect, border_radius=16)
        pygame.draw.rect(self.screen, (220, 38, 38), dialog_rect, 3, border_radius=16)
        pygame.draw.rect(self.screen, (248, 113, 113), dialog_rect.inflate(-6, -6), 1, border_radius=12)

        speaker_font = self.get_ui_font(24, bold=True)
        speaker_surf = speaker_font.render(speaker_name, True, (239, 68, 68))
        self.screen.blit(speaker_surf, (box_x + 28, box_y + 18))

        q_font = self.get_ui_font(18, bold=True)
        retry_lines = self.wrap_text(script_data["wrong_retry"], q_font, box_w - 56)
        y_off = box_y + 54
        for r_line in retry_lines[:2]:
            self.screen.blit(q_font.render(r_line, True, (255, 255, 255)), (box_x + 28, y_off))
            y_off += 24
        self.screen.blit(q_font.render("You have 1 try remaining! Think carefully.", True, (255, 215, 0)), (box_x + 28, y_off))

        # Pedagogical Educational Hint Box
        from core.hints import get_educational_hint
        from core.vector_icons import draw_vector_lightbulb
        current_q = self.quiz_questions[self.current_question_index] if self.current_question_index < len(self.quiz_questions) else {}
        q_text = current_q.get("question", "")
        hint_text = get_educational_hint("quarter1", q_text)

        hint_box = pygame.Rect(box_x + 24, box_y + 128, box_w - 48, 130)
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
        button_y = box_y + 285
        btn_rect = pygame.Rect(button_x, button_y, button_w, button_h)

        is_hovered = btn_rect.collidepoint(self.cursor_pos)
        bg_color = (220, 38, 38) if is_hovered else (30, 41, 59)
        border_col = (255, 255, 255) if is_hovered else (220, 38, 38)

        pygame.draw.rect(self.screen, bg_color, btn_rect, border_radius=12)
        pygame.draw.rect(self.screen, border_col, btn_rect, 2, border_radius=12)

        c_surf = speaker_font.render("Try Again", True, (255, 255, 255))
        c_rect = c_surf.get_rect(center=btn_rect.center)
        self.screen.blit(c_surf, c_rect)

    def draw_out_of_tries_dialog(self):
        from core.npc_scripts import get_station_script
        student_name = "Student"
        if hasattr(self.main_menu, 'selected_student') and self.main_menu.selected_student:
            student_name = self.main_menu.selected_student.get('first_name', 'Student')

        script_data = get_station_script("quarter1", self.map_name, self.quiz_station_index, student_name)
        speaker_name = script_data["name"]

        if not getattr(self, '_out_of_tries_dim_overlay', None) or self._out_of_tries_dim_overlay.get_size() != (self.width, self.height):
            ov = pygame.Surface((self.width, self.height))
            ov.fill((0, 0, 0))
            if pygame.display.get_surface() is not None:
                try:
                    ov = ov.convert()
                except Exception:
                    pass
            ov.set_alpha(160)
            self._out_of_tries_dim_overlay = ov
        self.screen.blit(self._out_of_tries_dim_overlay, (0, 0))

        box_w, box_h = 760, 350
        box_x = (self.width - box_w) // 2
        box_y = (self.height - box_h) // 2

        dialog_rect = pygame.Rect(box_x, box_y, box_w, box_h)
        pygame.draw.rect(self.screen, (15, 23, 42), dialog_rect, border_radius=16)
        pygame.draw.rect(self.screen, (245, 158, 11), dialog_rect, 3, border_radius=16)
        pygame.draw.rect(self.screen, (251, 191, 36), dialog_rect.inflate(-6, -6), 1, border_radius=12)

        speaker_font = self.get_ui_font(24, bold=True)
        speaker_surf = speaker_font.render(f"{speaker_name} — 2 Tries Exhausted", True, (245, 158, 11))
        self.screen.blit(speaker_surf, (box_x + 28, box_y + 18))

        q_font = self.get_ui_font(18, bold=True)
        q_data = self.quiz_questions[self.current_question_index] if self.quiz_questions and self.current_question_index < len(self.quiz_questions) else {}
        choices = q_data.get("choices", []) if isinstance(q_data, dict) else []
        c_idx = q_data.get("correct", 0) if isinstance(q_data, dict) else 0
        if isinstance(c_idx, str) and c_idx.isdigit():
            c_idx = int(c_idx)
        correct_choice_text = choices[c_idx] if isinstance(c_idx, int) and 0 <= c_idx < len(choices) else ""

        if correct_choice_text:
            ans_msg = f"Out of tries! The correct answer was: {correct_choice_text}"
        else:
            ans_msg = "Out of tries! You have used both of your 2 attempts for this challenge."
        ans_lines = self.wrap_text(ans_msg, q_font, box_w - 56)
        
        y_cur = box_y + 60
        for al in ans_lines[:2]:
            self.screen.blit(q_font.render(al, True, (255, 255, 255)), (box_x + 28, y_cur))
            y_cur += 26

        reward_text = script_data.get("out_of_tries", "The question has been recorded as incorrect. Take this quest piece and keep moving forward!")
        wrapped_reward = self.wrap_text(reward_text, q_font, box_w - 56)
        y_cur += 10
        for rw_line in wrapped_reward[:2]:
            msg2 = q_font.render(rw_line, True, (254, 240, 138))
            self.screen.blit(msg2, (box_x + 28, y_cur))
            y_cur += 26

        button_w, button_h = 260, 50
        button_x = box_x + (box_w - button_w) // 2
        button_y = box_y + 275
        btn_rect = pygame.Rect(button_x, button_y, button_w, button_h)
        self.out_of_tries_btn_rect = btn_rect

        is_hovered = btn_rect.collidepoint(self.cursor_pos)
        bg_color = (245, 158, 11) if is_hovered else (30, 41, 59)
        border_col = (255, 255, 255) if is_hovered else (245, 158, 11)

        pygame.draw.rect(self.screen, bg_color, btn_rect, border_radius=12)
        pygame.draw.rect(self.screen, border_col, btn_rect, 2, border_radius=12)

        c_surf = speaker_font.render("Continue Quest >>", True, (255, 255, 255) if not is_hovered else (15, 23, 42))
        c_rect = c_surf.get_rect(center=btn_rect.center)
        self.screen.blit(c_surf, c_rect)

    def draw_correct_dialog(self):
        from core.npc_scripts import get_station_script
        student_name = "Student"
        if hasattr(self.main_menu, 'selected_student') and self.main_menu.selected_student:
            student_name = self.main_menu.selected_student.get('first_name', 'Student')

        script_data = get_station_script("quarter1", self.map_name, self.quiz_station_index, student_name)
        speaker_name = script_data["name"]

        self._draw_dialog_dim_overlay(150)

        box_w, box_h = 740, 320
        box_x = (self.width - box_w) // 2
        box_y = (self.height - box_h) // 2

        dialog_rect = pygame.Rect(box_x, box_y, box_w, box_h)
        pygame.draw.rect(self.screen, (15, 23, 42), dialog_rect, border_radius=16)
        pygame.draw.rect(self.screen, (22, 163, 74), dialog_rect, 3, border_radius=16)
        pygame.draw.rect(self.screen, (74, 222, 128), dialog_rect.inflate(-6, -6), 1, border_radius=12)

        speaker_font = self.get_ui_font(24, bold=True)
        speaker_surf = speaker_font.render(speaker_name, True, (74, 222, 128))
        self.screen.blit(speaker_surf, (box_x + 28, box_y + 20))

        q_font = self.get_ui_font(19, bold=True)
        wrapped_praise = self.wrap_text(self.current_correct_phrase or script_data["correct_praise"], q_font, box_w - 56)
        py = box_y + 70
        for p_line in wrapped_praise[:3]:
            msg_surf = q_font.render(p_line, True, (255, 255, 255))
            self.screen.blit(msg_surf, (box_x + 28, py))
            py += 28

        button_w, button_h = 240, 50
        button_x = box_x + (box_w - button_w) // 2
        button_y = box_y + 235
        btn_rect = pygame.Rect(button_x, button_y, button_w, button_h)

        is_hovered = btn_rect.collidepoint(self.cursor_pos)
        bg_color = (22, 163, 74) if is_hovered else (30, 41, 59)
        border_col = (255, 255, 255) if is_hovered else (22, 163, 74)

        pygame.draw.rect(self.screen, bg_color, btn_rect, border_radius=12)
        pygame.draw.rect(self.screen, border_col, btn_rect, 2, border_radius=12)

        c_surf = speaker_font.render("Continue >>", True, (255, 255, 255))
        c_rect = c_surf.get_rect(center=btn_rect.center)
        self.screen.blit(c_surf, c_rect)

    def draw_final_dialog(self):
        self._draw_dialog_dim_overlay(150)

        box_w, box_h = 760, 360
        box_x = (self.width - box_w) // 2
        box_y = (self.height - box_h) // 2

        dialog_rect = pygame.Rect(box_x, box_y, box_w, box_h)
        pygame.draw.rect(self.screen, (15, 23, 42), dialog_rect, border_radius=16)
        pygame.draw.rect(self.screen, (218, 165, 32), dialog_rect, 3, border_radius=16)
        pygame.draw.rect(self.screen, (255, 215, 0), dialog_rect.inflate(-6, -6), 1, border_radius=12)

        speaker_font = self.get_ui_font(24, bold=True)
        speaker_surf = speaker_font.render("Old Man (Mentor)", True, (218, 165, 32))
        self.screen.blit(speaker_surf, (box_x + 28, box_y + 20))
        pygame.draw.line(self.screen, (218, 165, 32), (box_x + 28, box_y + 54), (box_x + 240, box_y + 54), 2)

        q_font = self.get_ui_font(18, bold=True)
        full_speech = (
            "Outstanding, young adventurer! You know your shapes very well.\n"
            "The Geometry Forest is peaceful once again because of your wisdom.\n"
            "Keep exploring and learning. There are many more adventures waiting for a brave student like you!"
        )
        wrapped_speech = self.wrap_text(full_speech, q_font, box_w - 56)
        
        y_text = box_y + 70
        for line in wrapped_speech[:5]:
            txt_surf = q_font.render(line, True, (255, 255, 255))
            self.screen.blit(txt_surf, (box_x + 28, y_text))
            y_text += 28

        button_w, button_h = 240, 50
        button_x = box_x + (box_w - button_w) // 2
        button_y = box_y + 280
        btn_rect = pygame.Rect(button_x, button_y, button_w, button_h)

        is_hovered = btn_rect.collidepoint(self.cursor_pos)
        if is_hovered:
            bg_color = (255, 215, 0)
            text_color = (0, 0, 0)
        else:
            bg_color = (30, 41, 59)
            text_color = (255, 255, 255)

        pygame.draw.rect(self.screen, bg_color, btn_rect, border_radius=12)
        pygame.draw.rect(self.screen, (255, 255, 255) if is_hovered else (218, 165, 32), btn_rect, 2, border_radius=12)

        c_surf = speaker_font.render("Finish Quest", True, text_color)
        c_rect = c_surf.get_rect(center=btn_rect.center)
        self.screen.blit(c_surf, c_rect)

    def draw_oldman_warning_dialog(self):
        self._draw_dialog_dim_overlay(150)

        box_w, box_h = 740, 320
        box_x = (self.width - box_w) // 2
        box_y = (self.height - box_h) // 2

        dialog_rect = pygame.Rect(box_x, box_y, box_w, box_h)
        pygame.draw.rect(self.screen, (15, 23, 42), dialog_rect, border_radius=16)
        pygame.draw.rect(self.screen, (218, 165, 32), dialog_rect, 3, border_radius=16)
        pygame.draw.rect(self.screen, (255, 215, 0), dialog_rect.inflate(-6, -6), 1, border_radius=12)

        speaker_font = self.get_ui_font(24, bold=True)
        speaker_surf = speaker_font.render("Old Man", True, (218, 165, 32))
        self.screen.blit(speaker_surf, (box_x + 28, box_y + 20))
        pygame.draw.line(self.screen, (218, 165, 32), (box_x + 28, box_y + 54), (box_x + 160, box_y + 54), 2)

        from core.npc_scripts import get_mentor_script
        student_name = "Student"
        if hasattr(self.main_menu, 'selected_student') and self.main_menu.selected_student:
            student_name = self.main_menu.selected_student.get('first_name', 'Student')
        mentor_data = get_mentor_script("quarter1", self.map_name, student_name)

        q_font = self.get_ui_font(18, bold=True)
        speech_lines = self.wrap_text(mentor_data["incomplete"], q_font, box_w - 56)
        
        y_text = box_y + 70
        for line in speech_lines[:4]:
            txt_surf = q_font.render(line, True, (255, 255, 255))
            self.screen.blit(txt_surf, (box_x + 28, y_text))
            y_text += 28

        button_w, button_h = 240, 50
        button_x = box_x + (box_w - button_w) // 2
        button_y = box_y + 240
        btn_rect = pygame.Rect(button_x, button_y, button_w, button_h)

        is_hovered = btn_rect.collidepoint(self.cursor_pos)
        if is_hovered:
            bg_color = (255, 215, 0)
            text_color = (0, 0, 0)
        else:
            bg_color = (30, 41, 59)
            text_color = (255, 255, 255)

        pygame.draw.rect(self.screen, bg_color, btn_rect, border_radius=12)
        pygame.draw.rect(self.screen, (255, 255, 255) if is_hovered else (218, 165, 32), btn_rect, 2, border_radius=12)

        c_surf = speaker_font.render("OK", True, text_color)
        c_rect = c_surf.get_rect(center=btn_rect.center)
        self.screen.blit(c_surf, c_rect)

    def draw_oldman_riddle_dialog(self):
        self._draw_dialog_dim_overlay(150)

        box_w, box_h = 780, 480
        box_x = (self.width - box_w) // 2
        box_y = (self.height - box_h) // 2

        dialog_rect = pygame.Rect(box_x, box_y, box_w, box_h)
        pygame.draw.rect(self.screen, (15, 23, 42), dialog_rect, border_radius=16)
        pygame.draw.rect(self.screen, (218, 165, 32), dialog_rect, 3, border_radius=16)
        pygame.draw.rect(self.screen, (255, 215, 0), dialog_rect.inflate(-6, -6), 1, border_radius=12)

        speaker_font = self.get_ui_font(24, bold=True)
        speaker_surf = speaker_font.render("Old Man - Riddle Challenge", True, (218, 165, 32))
        self.screen.blit(speaker_surf, (box_x + 28, box_y + 20))
        pygame.draw.line(self.screen, (218, 165, 32), (box_x + 28, box_y + 54), (box_x + 360, box_y + 54), 2)

        q_font = self.get_ui_font(20, bold=True)
        riddle_data = getattr(self, 'selected_riddle', self.oldman_riddle_pool[0])
        riddle_text = riddle_data.get("riddle", "I am perfectly round with no straight lines. What am I?")
        wrapped_q = self.wrap_text(riddle_text, q_font, box_w - 56)
        
        y_text = box_y + 70
        for line in wrapped_q[:3]:
            txt_surf = q_font.render(line, True, (255, 255, 255))
            self.screen.blit(txt_surf, (box_x + 28, y_text))
            y_text += 26

        button_w, button_h = 680, 52
        button_x = box_x + (box_w - button_w) // 2
        button_y_start = box_y + 175
        spacing = 64
        
        choice_font = self.get_ui_font(19, bold=True)
        choices = riddle_data.get("choices", ["A. Triangle", "B. Square", "C. Circle", "D. Rectangle"])
        for i, choice in enumerate(choices):
            b_y = button_y_start + i * spacing
            btn_rect = pygame.Rect(button_x, b_y, button_w, button_h)
            is_hovered = btn_rect.collidepoint(self.cursor_pos)
            
            if is_hovered:
                bg_color = (255, 215, 0)
                text_color = (0, 0, 0)
            else:
                bg_color = (30, 41, 59)
                text_color = (255, 255, 255)
            
            pygame.draw.rect(self.screen, bg_color, btn_rect, border_radius=12)
            pygame.draw.rect(self.screen, (255, 255, 255) if is_hovered else (71, 85, 105), btn_rect, 2, border_radius=12)
            
            c_surf = choice_font.render(choice, True, text_color)
            if c_surf.get_width() > button_w - 24:
                small_c_font = self.get_ui_font(16, bold=True)
                c_surf = small_c_font.render(choice, True, text_color)
            c_rect = c_surf.get_rect(center=btn_rect.center)
            self.screen.blit(c_surf, c_rect)

    def draw_oldman_wrong_dialog(self):
        self._draw_dialog_dim_overlay(150)

        box_w, box_h = 720, 300
        box_x = (self.width - box_w) // 2
        box_y = (self.height - box_h) // 2

        dialog_rect = pygame.Rect(box_x, box_y, box_w, box_h)
        pygame.draw.rect(self.screen, (15, 23, 42), dialog_rect, border_radius=16)
        pygame.draw.rect(self.screen, (220, 38, 38), dialog_rect, 3, border_radius=16)
        pygame.draw.rect(self.screen, (248, 113, 113), dialog_rect.inflate(-6, -6), 1, border_radius=12)

        speaker_font = self.get_ui_font(24, bold=True)
        speaker_surf = speaker_font.render("Old Man", True, (220, 38, 38))
        self.screen.blit(speaker_surf, (box_x + 28, box_y + 20))
        pygame.draw.line(self.screen, (220, 38, 38), (box_x + 28, box_y + 54), (box_x + 160, box_y + 54), 2)

        q_font = self.get_ui_font(19, bold=True)
        speech_lines = [
            "That is incorrect, young adventurer!",
            "Think carefully and try again.",
            "Would you like to try again?"
        ]
        
        y_text = box_y + 75
        for line in speech_lines:
            txt_surf = q_font.render(line, True, (255, 255, 255))
            self.screen.blit(txt_surf, (box_x + 28, y_text))
            y_text += 30

        button_w, button_h = 240, 50
        button_x = box_x + (box_w - button_w) // 2
        button_y = box_y + 220
        btn_rect = pygame.Rect(button_x, button_y, button_w, button_h)

        is_hovered = btn_rect.collidepoint(self.cursor_pos)
        if is_hovered:
            bg_color = (255, 215, 0)
            text_color = (0, 0, 0)
        else:
            bg_color = (30, 41, 59)
            text_color = (255, 255, 255)

        pygame.draw.rect(self.screen, bg_color, btn_rect, border_radius=12)
        pygame.draw.rect(self.screen, (255, 255, 255) if is_hovered else (220, 38, 38), btn_rect, 2, border_radius=12)

        c_surf = speaker_font.render("Try Again", True, text_color)
        c_rect = c_surf.get_rect(center=btn_rect.center)
        self.screen.blit(c_surf, c_rect)

    def draw_oldman_correct_dialog(self):
        self._draw_dialog_dim_overlay(150)

        box_w, box_h = 720, 300
        box_x = (self.width - box_w) // 2
        box_y = (self.height - box_h) // 2

        dialog_rect = pygame.Rect(box_x, box_y, box_w, box_h)
        pygame.draw.rect(self.screen, (15, 23, 42), dialog_rect, border_radius=16)
        pygame.draw.rect(self.screen, (34, 197, 94), dialog_rect, 3, border_radius=16)
        pygame.draw.rect(self.screen, (74, 222, 128), dialog_rect.inflate(-6, -6), 1, border_radius=12)

        speaker_font = self.get_ui_font(24, bold=True)
        speaker_surf = speaker_font.render("Old Man", True, (34, 197, 94))
        self.screen.blit(speaker_surf, (box_x + 28, box_y + 20))
        pygame.draw.line(self.screen, (34, 197, 94), (box_x + 28, box_y + 54), (box_x + 160, box_y + 54), 2)

        q_font = self.get_ui_font(19, bold=True)
        riddle_data = getattr(self, 'selected_riddle', self.oldman_riddle_pool[0])
        shape_name = riddle_data.get("shape_name", "Shape")
        speech_lines = [
            f"Correct! That is a {shape_name}!",
            "Outstanding wisdom!",
            "You have solved my riddle!"
        ]
        
        y_text = box_y + 75
        for line in speech_lines:
            txt_surf = q_font.render(line, True, (255, 255, 255))
            self.screen.blit(txt_surf, (box_x + 28, y_text))
            y_text += 30

        button_w, button_h = 240, 50
        button_x = box_x + (box_w - button_w) // 2
        button_y = box_y + 220
        btn_rect = pygame.Rect(button_x, button_y, button_w, button_h)

        is_hovered = btn_rect.collidepoint(self.cursor_pos)
        if is_hovered:
            bg_color = (255, 215, 0)
            text_color = (0, 0, 0)
        else:
            bg_color = (30, 41, 59)
            text_color = (255, 255, 255)

        pygame.draw.rect(self.screen, bg_color, btn_rect, border_radius=12)
        pygame.draw.rect(self.screen, (255, 255, 255) if is_hovered else (34, 197, 94), btn_rect, 2, border_radius=12)

        c_surf = speaker_font.render("Continue >>", True, text_color)
        c_rect = c_surf.get_rect(center=btn_rect.center)
        self.screen.blit(c_surf, c_rect)

    def draw_oldman_final_dialog(self):
        self._draw_dialog_dim_overlay(150)

        box_w, box_h = 760, 320
        box_x = (self.width - box_w) // 2
        box_y = (self.height - box_h) // 2

        dialog_rect = pygame.Rect(box_x, box_y, box_w, box_h)
        pygame.draw.rect(self.screen, (15, 23, 42), dialog_rect, border_radius=16)
        pygame.draw.rect(self.screen, (218, 165, 32), dialog_rect, 3, border_radius=16)
        pygame.draw.rect(self.screen, (255, 215, 0), dialog_rect.inflate(-6, -6), 1, border_radius=12)

        speaker_font = self.get_ui_font(24, bold=True)
        speaker_surf = speaker_font.render("Old Man", True, (218, 165, 32))
        self.screen.blit(speaker_surf, (box_x + 28, box_y + 20))
        pygame.draw.line(self.screen, (218, 165, 32), (box_x + 28, box_y + 54), (box_x + 160, box_y + 54), 2)

        q_font = self.get_ui_font(18, bold=True)
        full_speech = (
            "Outstanding, young adventurer! You have built the bridge and solved my riddle!\n"
            "You may now enter the portal and proceed on your quest. Safe travels!"
        )
        speech_lines = self.wrap_text(full_speech, q_font, box_w - 56)
        
        y_text = box_y + 70
        for line in speech_lines[:3]:
            txt_surf = q_font.render(line, True, (255, 255, 255))
            self.screen.blit(txt_surf, (box_x + 28, y_text))
            y_text += 28

        button_w, button_h = 240, 50
        button_x = box_x + (box_w - button_w) // 2
        button_y = box_y + 240
        btn_rect = pygame.Rect(button_x, button_y, button_w, button_h)

        is_hovered = btn_rect.collidepoint(self.cursor_pos)
        if is_hovered:
            bg_color = (255, 215, 0)
            text_color = (0, 0, 0)
        else:
            bg_color = (30, 41, 59)
            text_color = (255, 255, 255)

        pygame.draw.rect(self.screen, bg_color, btn_rect, border_radius=12)
        pygame.draw.rect(self.screen, (255, 255, 255) if is_hovered else (218, 165, 32), btn_rect, 2, border_radius=12)

        c_surf = speaker_font.render("OK", True, text_color)
        c_rect = c_surf.get_rect(center=btn_rect.center)
        self.screen.blit(c_surf, c_rect)

    def draw_oldman_map3_warning_dialog(self):
        self._draw_dialog_dim_overlay(150)

        box_w, box_h = 740, 320
        box_x = (self.width - box_w) // 2
        box_y = (self.height - box_h) // 2

        dialog_rect = pygame.Rect(box_x, box_y, box_w, box_h)
        pygame.draw.rect(self.screen, (15, 23, 42), dialog_rect, border_radius=16)
        pygame.draw.rect(self.screen, (218, 165, 32), dialog_rect, 3, border_radius=16)
        pygame.draw.rect(self.screen, (255, 215, 0), dialog_rect.inflate(-6, -6), 1, border_radius=12)

        speaker_font = self.get_ui_font(24, bold=True)
        speaker_surf = speaker_font.render("Old Man", True, (218, 165, 32))
        self.screen.blit(speaker_surf, (box_x + 28, box_y + 20))
        pygame.draw.line(self.screen, (218, 165, 32), (box_x + 28, box_y + 54), (box_x + 160, box_y + 54), 2)

        from core.npc_scripts import get_mentor_script
        student_name = "Student"
        if hasattr(self.main_menu, 'selected_student') and self.main_menu.selected_student:
            student_name = self.main_menu.selected_student.get('first_name', 'Student')
        mentor_data = get_mentor_script("quarter1", self.map_name, student_name)

        q_font = self.get_ui_font(18, bold=True)
        speech_lines = self.wrap_text(mentor_data["incomplete"], q_font, box_w - 56)
        
        y_text = box_y + 70
        for line in speech_lines[:4]:
            txt_surf = q_font.render(line, True, (255, 255, 255))
            self.screen.blit(txt_surf, (box_x + 28, y_text))
            y_text += 28

        button_w, button_h = 240, 50
        button_x = box_x + (box_w - button_w) // 2
        button_y = box_y + 240
        btn_rect = pygame.Rect(button_x, button_y, button_w, button_h)

        is_hovered = btn_rect.collidepoint(self.cursor_pos)
        if is_hovered:
            bg_color = (255, 215, 0)
            text_color = (0, 0, 0)
        else:
            bg_color = (30, 41, 59)
            text_color = (255, 255, 255)

        pygame.draw.rect(self.screen, bg_color, btn_rect, border_radius=12)
        pygame.draw.rect(self.screen, (255, 255, 255) if is_hovered else (218, 165, 32), btn_rect, 2, border_radius=12)

        c_surf = speaker_font.render("OK", True, text_color)
        c_rect = c_surf.get_rect(center=btn_rect.center)
        self.screen.blit(c_surf, c_rect)

    def draw_oldman_map3_solved_dialog(self):
        self._draw_dialog_dim_overlay(150)

        box_w, box_h = 740, 320
        box_x = (self.width - box_w) // 2
        box_y = (self.height - box_h) // 2

        dialog_rect = pygame.Rect(box_x, box_y, box_w, box_h)
        pygame.draw.rect(self.screen, (15, 23, 42), dialog_rect, border_radius=16)
        pygame.draw.rect(self.screen, (218, 165, 32), dialog_rect, 3, border_radius=16)
        pygame.draw.rect(self.screen, (255, 215, 0), dialog_rect.inflate(-6, -6), 1, border_radius=12)

        speaker_font = self.get_ui_font(24, bold=True)
        speaker_surf = speaker_font.render("Old Man", True, (218, 165, 32))
        self.screen.blit(speaker_surf, (box_x + 28, box_y + 20))
        pygame.draw.line(self.screen, (218, 165, 32), (box_x + 28, box_y + 54), (box_x + 160, box_y + 54), 2)

        from core.npc_scripts import get_mentor_script
        student_name = "Student"
        if hasattr(self.main_menu, 'selected_student') and self.main_menu.selected_student:
            student_name = self.main_menu.selected_student.get('first_name', 'Student')
        mentor_data = get_mentor_script("quarter1", self.map_name, student_name)

        q_font = self.get_ui_font(18, bold=True)
        solved_text = mentor_data.get("solved", "Well done! The portal is open—step forward!")
        speech_lines = self.wrap_text(solved_text, q_font, box_w - 56)
        
        y_text = box_y + 70
        for line in speech_lines[:4]:
            txt_surf = q_font.render(line, True, (255, 255, 255))
            self.screen.blit(txt_surf, (box_x + 28, y_text))
            y_text += 28

        button_w, button_h = 240, 50
        button_x = box_x + (box_w - button_w) // 2
        button_y = box_y + 240
        btn_rect = pygame.Rect(button_x, button_y, button_w, button_h)

        is_hovered = btn_rect.collidepoint(self.cursor_pos)
        if is_hovered:
            bg_color = (255, 215, 0)
            text_color = (0, 0, 0)
        else:
            bg_color = (30, 41, 59)
            text_color = (255, 255, 255)

        pygame.draw.rect(self.screen, bg_color, btn_rect, border_radius=12)
        pygame.draw.rect(self.screen, (255, 255, 255) if is_hovered else (218, 165, 32), btn_rect, 2, border_radius=12)

        c_surf = speaker_font.render("OK", True, text_color)
        c_rect = c_surf.get_rect(center=btn_rect.center)
        self.screen.blit(c_surf, c_rect)

    def draw_oldman_map3_intro_dialog(self):
        self._draw_dialog_dim_overlay(150)

        box_w, box_h = 740, 320
        box_x = (self.width - box_w) // 2
        box_y = (self.height - box_h) // 2

        dialog_rect = pygame.Rect(box_x, box_y, box_w, box_h)
        pygame.draw.rect(self.screen, (15, 23, 42), dialog_rect, border_radius=16)
        pygame.draw.rect(self.screen, (218, 165, 32), dialog_rect, 3, border_radius=16)
        pygame.draw.rect(self.screen, (255, 215, 0), dialog_rect.inflate(-6, -6), 1, border_radius=12)

        speaker_font = self.get_ui_font(24, bold=True)
        speaker_surf = speaker_font.render("Old Man", True, (218, 165, 32))
        self.screen.blit(speaker_surf, (box_x + 28, box_y + 20))
        pygame.draw.line(self.screen, (218, 165, 32), (box_x + 28, box_y + 54), (box_x + 160, box_y + 54), 2)

        from core.npc_scripts import get_mentor_script
        student_name = "Student"
        if hasattr(self.main_menu, 'selected_student') and self.main_menu.selected_student:
            student_name = self.main_menu.selected_student.get('first_name', 'Student')
        mentor_data = get_mentor_script("quarter1", self.map_name, student_name)

        q_font = self.get_ui_font(18, bold=True)
        speech_lines = self.wrap_text(mentor_data["complete"], q_font, box_w - 56)
        
        y_text = box_y + 70
        for line in speech_lines[:4]:
            txt_surf = q_font.render(line, True, (255, 255, 255))
            self.screen.blit(txt_surf, (box_x + 28, y_text))
            y_text += 28

        button_w, button_h = 240, 50
        button_x = box_x + (box_w - button_w) // 2
        button_y = box_y + 240
        btn_rect = pygame.Rect(button_x, button_y, button_w, button_h)

        is_hovered = btn_rect.collidepoint(self.cursor_pos)
        if is_hovered:
            bg_color = (255, 215, 0)
            text_color = (0, 0, 0)
        else:
            bg_color = (30, 41, 59)
            text_color = (255, 255, 255)

        pygame.draw.rect(self.screen, bg_color, btn_rect, border_radius=12)
        pygame.draw.rect(self.screen, (255, 255, 255) if is_hovered else (218, 165, 32), btn_rect, 2, border_radius=12)

        c_surf = speaker_font.render("OK", True, text_color)
        c_rect = c_surf.get_rect(center=btn_rect.center)
        self.screen.blit(c_surf, c_rect)

    def wrap_text(self, text, font, max_width):
        from core.font_manager import wrap_multiline_text
        return wrap_multiline_text(text, font, max_width)

    def draw_character_completion_status_hud(self):
        """Draws character question completion status card at top-left of the game interface."""
        if not self.is_quiz_map:
            return

        tot_st = getattr(self, 'active_station_count', len(self.shape_npcs))
        completed = sum(1 for s in self.shape_npcs.values() if s.get('answered', False))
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
        correct_count = sum(1 for sid in range(1, tot_st + 1) if ((sid in getattr(self, 'shape_npcs', {}) and self.shape_npcs[sid].get('answered', False)) or (sid <= completed)) and fac.get(sid, True))
        wrong_count = sum(1 for sid in range(1, tot_st + 1) if ((sid in getattr(self, 'shape_npcs', {}) and self.shape_npcs[sid].get('answered', False)) or (sid <= completed)) and not fac.get(sid, True))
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

        # Quest Guide HUD Button (Top-Right, left of Pause)
        guide_btn_rect = self.pause_menu.get_guide_btn_rect()
        is_guide_hov = guide_btn_rect.collidepoint(self.cursor_pos)
        pygame.draw.rect(self.screen, (34, 197, 94) if is_guide_hov else (15, 23, 42), guide_btn_rect, border_radius=8)
        pygame.draw.rect(self.screen, (250, 204, 21), guide_btn_rect, 2, border_radius=8)
        guide_font = get_scaled_font(_hud_names, 12, bold=True, width=self.width, height=self.height)
        guide_surf = guide_font.render("[?] Guide", True, (255, 255, 255) if is_guide_hov else (250, 204, 21))
        self.screen.blit(guide_surf, guide_surf.get_rect(center=guide_btn_rect.center))

        # Draw Objectives HUD Box at the bottom center of the screen
        if self.is_quiz_map:
            _qs = get_ui_scale(self.width, self.height)
            box_w = min(self.width - 40, int(740 * _qs))
            box_h = int(112 * _qs)
            box_x = (self.width - box_w) // 2
            box_y = self.height - box_h - 12
            
            # Translucent slate blue background (alpha = 225, cached once)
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
            
            tot_st = getattr(self, 'active_station_count', len(self.shape_npcs))
            q_count = sum(1 for s in self.shape_npcs.values() if s.get('answered', False))
            fac = getattr(self, 'first_attempt_correct', {})
            correct_count = sum(1 for sid in range(1, tot_st + 1) if ((sid in self.shape_npcs and self.shape_npcs[sid].get('answered', False)) or (sid <= q_count)) and fac.get(sid, True))
            wrong_count = sum(1 for sid in range(1, tot_st + 1) if ((sid in self.shape_npcs and self.shape_npcs[sid].get('answered', False)) or (sid <= q_count)) and not fac.get(sid, True))
            is_complete = (q_count >= tot_st and tot_st > 0)
            
            # Border: Radiant Gold when in progress, Emerald Green when complete
            border_color = (34, 197, 94) if is_complete else (251, 191, 36)
            pygame.draw.rect(self.screen, border_color, (box_x, box_y, box_w, box_h), 2, border_radius=12)
            pygame.draw.rect(self.screen, (51, 65, 85), (box_x + 2, box_y + 2, box_w - 4, box_h - 4), 1, border_radius=10)
            
            # Header title in Gold
            title_font = get_scaled_font("Comic Sans MS", 13, bold=True, width=self.width, height=self.height)
            from db.connect_db import _ORDINALS
            s_num = getattr(self, 'summative_num', 1)
            s_ord = _ORDINALS.get(s_num, f"{s_num}th").upper()
            title_surf = title_font.render(f"★ TERM 1 — {s_ord} SUMMATIVE", True, (255, 215, 0))
            self.screen.blit(title_surf, (box_x + 16, box_y + 8))

            # Progress badge pill on top right (with prominent Wrong indicator if wrong answers exist)
            pill_font = get_scaled_font("Comic Sans MS", 11, bold=True, width=self.width, height=self.height)
            ph = 22
            py_pill = box_y + 7
            if wrong_count > 0:
                # Wrong indicator badge in Crimson Red
                wrong_surf = pill_font.render(f"✗ {wrong_count} Wrong", True, (254, 202, 202))
                pw_w = wrong_surf.get_width() + 16
                px_w = box_x + box_w - pw_w - 14
                pygame.draw.rect(self.screen, (185, 28, 28), (px_w, py_pill, pw_w, ph), border_radius=11)
                pygame.draw.rect(self.screen, (248, 113, 113), (px_w, py_pill, pw_w, ph), 1, border_radius=11)
                self.screen.blit(wrong_surf, wrong_surf.get_rect(center=(px_w + pw_w // 2, py_pill + ph // 2)))

                # Correct / cleared badge
                pill_text = f"✓ {correct_count}/{tot_st}" if tot_st > 0 else "0/0"
                pill_surf = pill_font.render(pill_text, True, (74, 222, 128))
                pw = pill_surf.get_width() + 16
                px_pill = px_w - pw - 8
                pygame.draw.rect(self.screen, (30, 41, 59), (px_pill, py_pill, pw, ph), border_radius=11)
                pygame.draw.rect(self.screen, (52, 211, 153), (px_pill, py_pill, pw, ph), 1, border_radius=11)
                self.screen.blit(pill_surf, pill_surf.get_rect(center=(px_pill + pw // 2, py_pill + ph // 2)))
            else:
                pill_text = f"{q_count}/{tot_st} Cleared" if tot_st > 0 else "0/0"
                pill_text_color = (74, 222, 128) if is_complete else (254, 240, 138)
                pill_surf = pill_font.render(pill_text, True, pill_text_color)
                pw = pill_surf.get_width() + 18
                px_pill = box_x + box_w - pw - 14
                pygame.draw.rect(self.screen, (30, 41, 59), (px_pill, py_pill, pw, ph), border_radius=11)
                pygame.draw.rect(self.screen, border_color, (px_pill, py_pill, pw, ph), 1, border_radius=11)
                self.screen.blit(pill_surf, pill_surf.get_rect(center=(px_pill + pw // 2, py_pill + ph // 2)))
            
            # Row 2: Dedicated Question Status Track Row (supports up to 15 stations cleanly)
            item_font = get_scaled_font("Comic Sans MS", 11, bold=True, width=self.width, height=self.height)
            st_lbl = item_font.render("Questions:", True, (203, 213, 225))
            self.screen.blit(st_lbl, (box_x + 16, box_y + 36))

            if tot_st > 0:
                p_font = get_scaled_font("Comic Sans MS", 9, bold=True, width=self.width, height=self.height)
                pill_w = 23 if tot_st > 10 else 26
                pill_h = 20
                pill_gap = 4 if tot_st > 10 else 6
                start_x = box_x + 24 + st_lbl.get_width()

                for i in range(tot_st):
                    st_num = i + 1
                    is_ans = (st_num in self.shape_npcs and self.shape_npcs[st_num].get('answered', False)) or (st_num <= q_count)
                    is_1st = fac.get(st_num, True)
                    is_cur = (st_num == self.quiz_station_index and not is_ans)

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
                none_surf = item_font.render("No questions assigned (0 in Cloud)", True, (148, 163, 184))
                self.screen.blit(none_surf, (box_x + 95, box_y + 36))

            # Row 3: Actionable Mission / Portal Status line
            if tot_st <= 0:
                obj2 = "Cloud Questions: None Assigned (0 in Cloud)"
                obj2_color = (56, 189, 248)
            elif not is_complete:
                cur_npc_name = f"Station {self.quiz_station_index}"
                rem = max(0, tot_st - q_count)
                if wrong_count > 0:
                    obj2 = f"Mission: Find {cur_npc_name} (?) | Progress: {correct_count}✓ {wrong_count}✗ | Portal: LOCKED ({rem} left)"
                else:
                    piece_label = "Shape Piece" if self.map_name.lower() == 'map2.txt' else "Jigsaw Piece"
                    obj2 = f"Mission: Find {cur_npc_name} (?) for {piece_label} | Portal: LOCKED ({rem} left)"
                obj2_color = (254, 240, 138)
            elif not self.puzzle_solved:
                if wrong_count > 0:
                    obj2 = f"All Questions Answered ({correct_count} Correct, {wrong_count} Wrong)! Speak to Old Man to unlock Exit Portal!"
                    obj2_color = (251, 146, 60)
                else:
                    obj2 = "All Questions Cleared (100% Correct)! Speak to the Old Man to unlock Exit Portal!"
                    obj2_color = (250, 204, 21)
            elif len(self.portals) == 0:
                obj2 = "Exit Portal Status: LOCKED"
                obj2_color = (244, 63, 94)
            else:
                if wrong_count > 0:
                    obj2 = f"Portal OPEN ({correct_count}/{tot_st} Correct, {wrong_count} Wrong)! Step into radiant portal to exit!"
                    obj2_color = (74, 222, 128)
                else:
                    obj2 = "Portal Status: OPEN! Step into the radiant portal to exit!"
                    obj2_color = (34, 197, 94)
            obj2_font = fit_font("Comic Sans MS", obj2, box_w - 32, 11, min_size=10, bold=True, width=self.width, height=self.height)
            obj2_surf = obj2_font.render(obj2, True, obj2_color)
            self.screen.blit(obj2_surf, (box_x + 16, box_y + box_h - obj2_surf.get_height() - int(10 * _qs)))

        if self.show_info:
            npc_status = []
            if self.npc_oldman_found:
                npc_status.append("Oldman")
            if self.npc_skeleton_found:
                npc_status.append("Skeleton")
            if self.npc_knight_found:
                npc_status.append("Knight")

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
        """Cheat/Debug shortcut to complete stations, teleport to Old Man NPC, enable dialogue, and unlock portal."""
        print("[CHEAT] Quarter 1 Complete Objectives shortcut activated!")
        
        # Tier 2: If already talking to Old Man or inside the Bridge/Jigsaw puzzle, solve the puzzle & unlock portal
        if self.quiz_state in [20, 22] or getattr(self, 'puzzle_active', False):
            self.puzzle_solved = True
            self.puzzle_active = False
            self.dragged_piece = None
            for p in getattr(self, 'puzzle_pieces', []):
                p["is_placed"] = True
                p["x"] = p.get("target_x", p.get("x", 0))
                p["y"] = p.get("target_y", p.get("y", 0))
            self.update_bridge_tiles()
            if not self.portals:
                self.spawn_portals()
            self.camera_pan_active = False
            self.player_block_timer = 0
            self.quiz_state = 0
            self.show_bridge_warning("Jigsaw Puzzle Solved! Exit Portal Unlocked!")
            if hasattr(self.main_menu, 'audio_manager') and self.main_menu.audio_manager:
                self.main_menu.audio_manager.play_sfx("victory_fanfare")
        else:
            # Tier 1: Clear all active station questions, build bridge, teleport player directly to Old Man, and open dialog
            tot_st = getattr(self, 'active_station_count', len(getattr(self, 'shape_npcs', {})) or len(getattr(self, 'quiz_questions', [])))
            self.quiz_station_index = tot_st + 1
            self.current_question_index = tot_st
            if hasattr(self, 'shape_npcs'):
                for s in self.shape_npcs.values():
                    s["answered"] = True
                    
            self.update_bridge_tiles()
            self.camera_pan_active = False
            self.player_block_timer = 0
            self.puzzle_solved = False
            self.puzzle_active = False
            self.dragged_piece = None
            self.oldman_interaction_cooldown = 0
            
            # Teleport player directly in front of the Old Man NPC
            if getattr(self, 'npc_oldman_found', False):
                gx, gy = self.npc_oldman_tile_x, self.npc_oldman_tile_y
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
                    self.player_x = self.npc_oldman_x
                    self.player_y = self.npc_oldman_y
                    self.player_tile_x = self.npc_oldman_tile_x
                    self.player_tile_y = self.npc_oldman_tile_y

                if self.player_x < self.npc_oldman_x:
                    self.player_dir = "right"
                    self.npc_oldman_dir = "left"
                elif self.player_x > self.npc_oldman_x:
                    self.player_dir = "left"
                    self.npc_oldman_dir = "right"
                elif self.player_y < self.npc_oldman_y:
                    self.player_dir = "down"
                    self.npc_oldman_dir = "up"
                else:
                    self.player_dir = "up"
                    self.npc_oldman_dir = "down"

                # Snap camera immediately
                self.camera_x = self.player_x - (self.width / (2 * ZOOM)) + TILE_SIZE / 2
                self.camera_y = self.player_y - (self.height / (2 * ZOOM)) + TILE_SIZE / 2
                if hasattr(self, 'lol_camera'):
                    self.lol_camera.camera_x = self.camera_x
                    self.lol_camera.camera_y = self.camera_y

            # Immediately trigger Old Man Guardian Dialog (state 22)
            self.quiz_state = 22
            self.show_bridge_warning("All 5 Questions Answered! Talk to the Old Man across the river!")
            if hasattr(self.main_menu, 'audio_manager') and self.main_menu.audio_manager:
                self.main_menu.audio_manager.play_sfx("success")
            
        if hasattr(self, 'instruction_modal'):
            self.instruction_modal.hide()
        if hasattr(self, 'greeting_dialog'):
            self.greeting_dialog.hide()

    # ============================================================
    # HANDLE EVENT
    # ============================================================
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
        if self.state_machine.is_cognitive_puzzle() or getattr(self, 'puzzle_active', False):
            if event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    self.puzzle_active = False
                    self.dragged_piece = None
                    if self.state_machine.is_cognitive_puzzle():
                        self.state_machine.pop()
                    print("[PUZZLE] Puzzle closed by player via ESC")
                    return "handled"
            elif event.type == pygame.MOUSEBUTTONDOWN:
                if event.button == 1:  # Left click
                    box_w, box_h = 760, 480
                    if self.map_name.lower() == 'map2.txt':
                        box_w, box_h = 800, 520
                    box_x = (self.width - box_w) // 2
                    box_y = (self.height - box_h) // 2
                    close_btn_rect = pygame.Rect(box_x + box_w // 2 - 120, box_y + box_h - 55, 110, 36)
                    reset_btn_rect = pygame.Rect(box_x + box_w // 2 + 10, box_y + box_h - 55, 110, 36)

                    if close_btn_rect.collidepoint(event.pos):
                        self.puzzle_active = False
                        self.dragged_piece = None
                        if self.state_machine.is_cognitive_puzzle():
                            self.state_machine.pop()
                        print("[PUZZLE] Puzzle closed by player")
                        return "handled"
                    elif reset_btn_rect.collidepoint(event.pos):
                        self.reset_puzzle()
                        print("[PUZZLE] Puzzle reset")
                        return "handled"

                    # Check if picking up a jigsaw piece
                    for piece in self.puzzle_pieces:
                        if not piece["is_placed"]:
                            if self.map_name.lower() == 'map2.txt':
                                piece_rect = pygame.Rect(piece["x"], piece["y"], 70, 70)
                            else:
                                piece_rect = pygame.Rect(piece["x"], piece["y"], 60, 300)
                            if piece_rect.collidepoint(event.pos):
                                self.dragged_piece = piece
                                self.drag_offset_x = piece["x"] - event.pos[0]
                                self.drag_offset_y = piece["y"] - event.pos[1]
                                break
            elif event.type == pygame.MOUSEBUTTONUP:
                if event.button == 1 and self.dragged_piece:
                    self.release_dragged_piece()
            elif event.type == pygame.MOUSEMOTION:
                if self.dragged_piece:
                    self.dragged_piece["x"] = event.pos[0] + self.drag_offset_x
                    self.dragged_piece["y"] = event.pos[1] + self.drag_offset_y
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

            if event.key in (pygame.K_SPACE, pygame.K_RETURN, pygame.K_e):
                if hasattr(self, 'instruction_modal') and self.instruction_modal.is_active():
                    self.instruction_modal.hide()
                    self.sync_ui_state()
                    return "blocked"
                if hasattr(self, 'greeting_dialog') and self.greeting_dialog.is_active():
                    self.greeting_dialog.hide()
                    target_sid = getattr(self.greeting_dialog, 'target_station_idx', None) or self.quiz_station_index
                    self.quiz_station_index = target_sid
                    self.active_shape_id = target_sid
                    self.current_question_index = target_sid - 1
                    self.quiz_state = 1
                    self.selected_choice_index = -1
                    self.eliminated_choices.clear()
                    self.question_attempts[self.active_shape_id] = 0
                    self.sync_ui_state()
                    return "blocked"
                elif self.quiz_state == 22:
                    self.quiz_state = 0
                    self.puzzle_active = True
                    self.state_machine.push(State.CognitivePuzzle, {"puzzle": "jigsaw"})
                    if not self.puzzle_pieces:
                        self.init_puzzle()
                    self.player_block_timer = 0.5
                    return "blocked"
                elif self.quiz_state == 20:
                    self.quiz_state = 0
                    self.sync_ui_state()
                    return "blocked"

        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE:
                if self.quiz_state in [1, 2]:
                    self.quiz_state = 0
                    self.eliminated_choices.clear()
                    if hasattr(self, 'active_shape_id'):
                        self.question_attempts[self.active_shape_id] = 0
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
            elif event.key in [pygame.K_SPACE, pygame.K_RETURN]:
                if self.quiz_state == 3:
                    box_h = 320
                    box_y = (self.height - box_h) // 2
                    click_pos = (self.width // 2, box_y + 235 + 25)
                    self.trigger_click(click_pos)
                elif self.quiz_state == 4:
                    click_pos = self.out_of_tries_btn_rect.center if hasattr(self, 'out_of_tries_btn_rect') and self.out_of_tries_btn_rect else (self.width // 2, self.height // 2)
                    self.trigger_click(click_pos)
                elif self.quiz_state in [5, 10, 12, 13, 14, 20, 21, 22]:
                    box_h = 360 if self.quiz_state == 5 else (320 if self.quiz_state == 14 else 300)
                    box_y = (self.height - box_h) // 2
                    btn_offset = 280 if self.quiz_state == 5 else (240 if self.quiz_state == 14 else 225)
                    ok_pos = (self.width // 2, box_y + btn_offset + 25)
                    self.trigger_click(ok_pos)
                elif self.quiz_state in [1, 2, 11]:
                    self.trigger_click(self.cursor_pos)
                elif self.quiz_state == 0:
                    if not self.check_portal_teleport_on_hold():
                        self.lol_camera.recenter()
        elif event.type == pygame.MOUSEBUTTONDOWN:
            if event.button == 1:  # Left click
                self.cursor_pos = event.pos
                self.trigger_click(event.pos)
        elif event.type == pygame.MOUSEMOTION:
            if not getattr(self, 'hand_detected', False) or getattr(self, 'current_gesture', 'NO HAND') in ['NO HAND', 'NO HAND (GRACE)']:
                self.cursor_pos = event.pos
        return None

    def _draw_dialog_dim_overlay(self, alpha=150):
        """Blits a cached full-screen dim overlay instead of allocating 920KB per frame."""
        if not hasattr(self, '_dialog_dim_cache'):
            self._dialog_dim_cache = {}
        key = (self.width, self.height, alpha)
        surf = self._dialog_dim_cache.get(key)
        if surf is None:
            surf = pygame.Surface((self.width, self.height))
            surf.fill((0, 0, 0))
            surf.set_alpha(alpha)
            if pygame.display.get_surface() is not None:
                try:
                    surf = surf.convert()
                except Exception:
                    pass
            self._dialog_dim_cache[key] = surf
        self.screen.blit(surf, (0, 0))

    def get_ui_font(self, size, bold=False):
        """Returns a high-legibility system font for UI elements"""
        from core.font_manager import get_font
        return get_font(["Segoe UI", "Tahoma", "Verdana", "Calibri", "Arial", "Comic Sans MS"], size, bold=bold)

    def draw_offscreen_compass_pointer(self):
        """Draw Active Objective NPC Indicator and Off-Screen Compass Pointer for Quarter 1"""
        from core.settings_manager import is_objective_finder_enabled
        if not is_objective_finder_enabled():
            return

        # 1. Target determination
        target_info = None
        
        if self.quiz_state == 0 and self.is_quiz_map:
            # 1 to 5 sequential hierarchy target determination across all maps
            if hasattr(self, 'shape_npcs') and self.quiz_station_index in self.shape_npcs and not self.shape_npcs[self.quiz_station_index]['answered']:
                npc_data = self.shape_npcs[self.quiz_station_index]
                target_info = (npc_data["tile_x"], npc_data["tile_y"], f"Station {self.quiz_station_index}: {npc_data['name'].capitalize()}")
            elif not self.puzzle_solved and self.npc_oldman_found:
                target_info = (self.npc_oldman_tile_x, self.npc_oldman_tile_y, "Old Man")
            elif self.portals:
                target_info = (self.portals[0].get_world_x() // TILE_SIZE, self.portals[0].get_world_y() // TILE_SIZE, "Exit Portal")

        if target_info:
            st_x, st_y, npc_name = target_info
            screen_npc_x = (st_x * TILE_SIZE - self.camera_x) * ZOOM
            screen_npc_y = (st_y * TILE_SIZE - self.camera_y) * ZOOM

            # Off-Screen Directional Compass Pointer (Guides Grade 2 student when NPC is off-screen)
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
        is_stage_completed = (self.quiz_state == 6) or self.puzzle_solved
        if is_stage_completed and self.portals:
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
        time_str = f"TIME  {mins:02d}:{secs:02d}"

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
        self._fg_obstacles_surface = None
        self._puzzle_backdrop_surf = None
        self._puzzle_panel_surf = None
        if hasattr(self, '_puzzle_btn_cache'):
            self._puzzle_btn_cache.clear()
        if hasattr(self, '_scaled_tile_cache'):
            self._scaled_tile_cache.clear()
        if hasattr(self, '_scaled_sprite_cache'):
            self._scaled_sprite_cache.clear()
        from core.font_manager import trim_transient_font_caches
        trim_transient_font_caches()
        cv2.destroyAllWindows()