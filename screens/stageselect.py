# screens/stageselect.py - Stage Selection Screen (Using Main Menu's Gesture System)

import pygame
import os
import sys
import cv2
import numpy as np
import time
import math
import random
from screens.map_loader import MapLoader
from screens.quarter1 import Quarter1
from screens.quarter2 import Quarter2
from screens.quarter3 import Quarter3
from screens.quarter4 import Quarter4
from core.camera_system import LoLCamera
from core.pathfinder_guide import QuestPathfinderGuide
from core.font_manager import get_font, get_scaled_font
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
from core.vector_icons import (
    draw_vector_star,
    draw_vector_arrow,
    draw_vector_replay,
    draw_vector_gem,
)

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
    'right': (2, 3),  # 2 tiles wide, 3 tiles tall (vertical strip matching east corridor)
    'left': (2, 3),   # 2 tiles wide, 3 tiles tall (vertical strip matching west corridor)
    'up': (3, 2),     # 3 tiles wide, 2 tiles tall (horizontal strip matching south corridor)
    'down': (3, 2)    # 3 tiles wide, 2 tiles tall (horizontal strip matching north corridor)
}


class StageSelect:
    def refresh_fonts(self):
        from core.font_manager import get_font_generation
        # Modal Fonts (Cached once at startup and on font-setting changes for 60 FPS APU rendering)
        self.modal_title_font = get_scaled_font("Comic Sans MS", 22, bold=True, width=self.width, height=self.height)
        self.modal_subtitle_font = get_scaled_font("Comic Sans MS", 14, width=self.width, height=self.height)
        self.modal_realm_tag_font = get_scaled_font("Comic Sans MS", 12, bold=True, width=self.width, height=self.height)
        self.modal_card_title_font = get_scaled_font("Comic Sans MS", 18, bold=True, width=self.width, height=self.height)
        self.modal_card_subtitle_font = get_scaled_font("Comic Sans MS", 12, width=self.width, height=self.height)
        self.modal_card_info_font = get_scaled_font("Comic Sans MS", 12, width=self.width, height=self.height)
        self.modal_card_bold_font = get_scaled_font("Comic Sans MS", 13, bold=True, width=self.width, height=self.height)
        self.modal_btn_font = get_scaled_font("Comic Sans MS", 14, bold=True, width=self.width, height=self.height)
        self.modal_close_font = get_scaled_font("Comic Sans MS", 16, bold=True, width=self.width, height=self.height)
        self._font_gen = get_font_generation()

    def __init__(self, screen, main_menu):
        self.screen = screen
        self.main_menu = main_menu
        self.width, self.height = screen.get_size()

        # ============================================================
        # GESTURE SYSTEM - USE MAIN MENU'S DATA
        # ============================================================
        self.cursor_pos = (self.width // 2, self.height // 2)
        self.current_gesture = "NO HAND"
        self.fist_start_time = 0
        self.CLICK_HOLD_TIME = 0.9
        self.hand_detected = False
        self.fist_closed = False
        self.back_button = pygame.Rect(self.width - 200, self.height - 56, 184, 42)
        self.peace_start_time = 0

        # For tracking clicks to prevent multiple triggers
        self.last_click_time = 0
        self.click_cooldown = 0.5
        self.locked_portal_banner_msg = ""
        self.locked_portal_banner_timer = 0.0

        # Developer Shortcut / Cheat State (Ctrl+Shift+B)
        self.barriers_lifted = False

        # Grand Finale Celebration State
        self.grand_finale_active = False
        self.grand_finale_dismissed = False
        self.grand_finale_fanfare_played = False
        self.confetti_particles = []

        from db.save_system import get_completed_quarters, is_game_completed
        student_id = getattr(self.main_menu, 'student_id', None)
        self.completed_quarters = get_completed_quarters(student_id)
        if is_game_completed(student_id):
            self.grand_finale_active = True

        # Portal Warp Screen Transition State (3-Second Black Loading Screen)
        self.portal_transition_active = False
        self.portal_transition_timer = 0.0
        self.portal_transition_duration = 3.0
        self.portal_transition_target = None
        self.portal_transition_summative_num = 1
        self.portal_transition_origin = (self.width // 2, self.height // 2)
        self.portal_transition_particles = []
        self.portal_transition_stars = []
        self.portal_transition_theme = None
        self.portal_transition_surface = pygame.Surface((self.width, self.height), pygame.SRCALPHA)
        self.portal_loaded_screen = None
        self.portal_loading_done = False

        # Assessment Selection Modal State (Term 1-3)
        self.summative_modal_active = False
        self.summative_modal_term = 1
        self.summative_modal_cards = []
        self.summative_modal_cooldown = 0.0
        self.summative_modal_hovered_slot = None
        self._summ_modal_overlay = None
        self._summ_modal_frame_rect = None
        self._summ_modal_close_rect = None
        self._summ_modal_back_rect = None

        self.refresh_fonts()

        # Typewriter Dialogue State
        self.dialogue_char_index = 0.0
        self.dialogue_typing_speed = 38.0  # characters per second
        self.dialogue_active_key = None
        self.dialogue_sound_timer = 0.0
        self.dialogue_auto_advance_timer = 0.0
        self.dialogue_auto_advance_delay = 2.8  # seconds before auto-advancing to next line

        # Performance Caches
        self._scaled_tile_cache = {}
        self._scaled_sprite_cache = {}
        self._barrier_cache = {}
        self._dim_overlay = None
        self._bg_map_surface = None
        self._fg_trees_surface = None
        self._cached_num_cleared = -1
        self._cached_t_surf = None
        self._completed_quarters = {}
        self._last_cq_time = 0.0

        # Visual Effects & Dust Particle System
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

        self.MAP_PATH = os.path.join(self.BASE_DIR, "assets", "map", "map.txt")

        # ============================================================
        # MAP LOADER
        # ============================================================
        self.map_loader = MapLoader(self.BASE_DIR)

        # Load initial map (map.txt)
        if not self.map_loader.load_map("map.txt"):
            # Fallback to default map if loading fails
            self._create_default_map()
        else:
            # Use the loaded map data
            self.game_map = self.map_loader.game_map
            self.ROWS = self.map_loader.rows
            self.COLS = self.map_loader.cols
            self.MAP_WIDTH = self.COLS * TILE_SIZE
            self.MAP_HEIGHT = self.ROWS * TILE_SIZE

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
        # Seamless grass fallback so missing/unmapped characters never show error boxes
        self.fallback_tile = self.tile_images.get('G')
        if not self.fallback_tile:
            self.fallback_tile = pygame.Surface((TILE_SIZE, TILE_SIZE))
            self.fallback_tile.fill((34, 197, 94))

        # ============================================================
        # WALKABLE TILES
        # ============================================================
        self.WALKABLE_TILES = {"G", "#", "1", "2", "3", "4", "5", "6", "7", "8", "P", "l", "r", "u", "d", "+", "-", "/", "*", "E"}

        # ============================================================
        # LOAD PLAYER SPRITES
        # ============================================================
        self.player_sprites = self.load_player_sprites()
        self.anim_frame = 0
        self.anim_timer = 0

        # ============================================================
        # LOAD NPC SPRITES
        # ============================================================
        # Bromen NPC (animated & interactive)
        self.npc_bromen_sprites = self.load_npc_sprites_animated(self.NPC_PATH_BROMEN, "bromen")
        self.npc_bromen_teleport_sprites = self.load_bromen_teleport_sprites()
        self.npc_bromen_up_sprites = []
        self.npc_bromen_dir = "down"
        self.npc_bromen_anim_frame = 0
        self.npc_bromen_anim_timer = 0
        self.npc_bromen_x = 0
        self.npc_bromen_y = 0
        self.npc_bromen_tile_x = 0
        self.npc_bromen_tile_y = 0
        self.npc_bromen_found = False
        self.bromen_dialogue_state = 0  # 0: idle, 1: dialogue active, 2: walking to portal, 3: disappeared
        self.bromen_dialogue_index = 0
        self.bromen_teleport_frame = 0
        self.bromen_teleport_timer = 0
        self.player_following_target = None  # 'oldman', 'skeleton', 'knight', 'bromen', or None

        # Oldman NPC (static & interactive)
        self.npc_oldman_sprite = None
        self.npc_oldman_x = 0
        self.npc_oldman_y = 0
        self.npc_oldman_tile_x = 0
        self.npc_oldman_tile_y = 0
        self.npc_oldman_found = False
        self.oldman_dialogue_state = 0  # 0: idle, 1: dialogue active, 2: walking, 3: disappeared, 4: completed speech
        self.oldman_dialogue_index = 0
        self.npc_oldman_left_sprites = []
        self.npc_oldman_down_sprites = []
        self.npc_oldman_right_sprites = []
        self.npc_oldman_up_sprites = []
        self.npc_oldman_dir = "down"
        self.npc_oldman_anim_frame = 0
        self.npc_oldman_anim_timer = 0
        self.player_block_timer = 0
        all_completed = (self.is_quarter_completed('quarter1') and self.is_quarter_completed('quarter2') and 
                         self.is_quarter_completed('quarter3'))
        self.all_quarters_completed = all_completed
        student_name = "Student"
        if hasattr(self, 'main_menu') and self.main_menu and getattr(self.main_menu, 'selected_student', None):
            student_name = self.main_menu.selected_student.get('first_name', 'Student')

        if self.is_quarter_completed('quarter4'):
            self.bromen_dialogue_lines = [
                ("Bromen", f"Magnificent achievement, {student_name}! You have mastered the Remedial Stage (The Water Temple)!"),
                ("Bromen", "Speak with the Old Man at the central sanctuary to celebrate your Grand Champion victory!")
            ]
        else:
            self.bromen_dialogue_lines = [
                ("Bromen", f"Greetings, voyager {student_name}! I am Bromen, guardian of the celestial Water Temple."),
                ("Student", "Are you guarding the entrance to the Remedial Stage?"),
                ("Bromen", "Indeed! In the sunken aqueducts, you can review missed questions, solve rudder equations, and balance the elemental waterways."),
                ("Student", "I will restore harmony to the temple!"),
                ("Bromen", "Spoken like a true champion! Follow me to the north portal to enter the Remedial Stage."),
                ("Bromen", "Let us go!")
            ]

        if all_completed:
            self.dialogue_lines = [
                ("Old Man", f"Hail, Master Mathematician {student_name}! Look how far you have journeyed:"),
                ("Old Man", "You built bridges and solved geometric riddles in Term 1 (Geometry Forest)!"),
                ("Old Man", "You united communities through fair trade and Bayanihan in Term 2 (Barangay Kalye)!"),
                ("Old Man", "You unlocked ancient treasures in Term 3 (Monetary Desert)!"),
                ("Old Man", "You have discovered the greatest truth of all:"),
                ("Old Man", "Math is the ultimate magic, and with logic, courage, and perseverance, there is no problem in this world you cannot solve!"),
                ("Old Man", "Congratulations on completing Cognitive Quest!")
            ]
        elif self.is_quarter_completed('quarter1'):
            self.dialogue_lines = [
                ("Old Man", f"Well done on mastering Term 1, {student_name}!"),
                ("Old Man", "The path south to Term 2 (Barangay Kalye) is now open!"),
                ("Old Man", "Remember, each completed term brings you closer to becoming a Master Mathematician!")
            ]
        else:
            self.dialogue_lines = [
                ("Old Man", "Stop right there!"),
                ("Student", "Huh? Why?"),
                ("Old Man", f"I see in you such greatness, {student_name}! Someday you will do these lands great good. But only when trained. For now, it is only potential."),
                ("Student", "What shall I do?"),
                ("Old Man", "Come! Come! Join me in my realm. Enter this portal and let's train your mind. You shall learn the ways of math! You see, it is like magic, but it runs on logic instead of spells!"),
                ("Student", "That's amazing! I want to learn!"),
                ("Old Man", "I like your enthusiasm! Follow me into the portal!")
            ]

        # Skeleton NPC (static & interactive)
        self.npc_skeleton_sprite = None
        self.npc_skeleton_x = 0
        self.npc_skeleton_y = 0
        self.npc_skeleton_tile_x = 0
        self.npc_skeleton_tile_y = 0
        self.npc_skeleton_found = False
        self.skeleton_dialogue_state = 0  # 0: idle, 1: dialogue active, 2: walking, 3: disappeared, 4: completed speech
        self.skeleton_dialogue_index = 0
        self.npc_skeleton_left_sprites = []
        self.npc_skeleton_down_sprites = []
        self.npc_skeleton_right_sprites = []
        self.npc_skeleton_up_sprites = []
        self.npc_skeleton_dir = "down"
        self.npc_skeleton_anim_frame = 0
        self.npc_skeleton_anim_timer = 0
        if self.is_quarter_completed('quarter3'):
            self.skeleton_dialogue_lines = [
                ("Skeleton", f"Incredible wisdom across the sands, {student_name}! You have mastered Term 3 (Monetary Desert)!"),
                ("Skeleton", "Speak with the Old Man at the central sanctuary to celebrate your Grand Champion victory!")
            ]
        else:
            self.skeleton_dialogue_lines = [
                ("Skeleton", f"Greetings, brave traveler {student_name}! I am the Desert Guardian of the Ancient Sands."),
                ("Student", "What lies beyond this eastern portal?"),
                ("Skeleton", "The great Monetary Desert! Ancient ruins filled with trade tablets, golden currency calculations, and the Pharaoh's Vault."),
                ("Student", "Are the sands dangerous?"),
                ("Skeleton", "Only to those without mathematical courage! Decode the trade seals and solve the multiplication puzzles to uncover the lost treasures."),
                ("Student", "I am ready to brave the desert!"),
                ("Skeleton", "Walk through the eastern portal to begin your expedition. May the sun guide your journey!")
            ]

        # Knight NPC (static & interactive)
        self.npc_knight_sprite = None
        self.npc_knight_x = 0
        self.npc_knight_y = 0
        self.npc_knight_tile_x = 0
        self.npc_knight_tile_y = 0
        self.npc_knight_found = False
        self.knight_dialogue_state = 0  # 0: idle, 1: dialogue active, 2: walking, 3: disappeared, 4: completed speech
        self.knight_dialogue_index = 0
        self.npc_knight_left_sprites = []
        self.npc_knight_down_sprites = []
        self.npc_knight_right_sprites = []
        self.npc_knight_up_sprites = []
        self.npc_knight_dir = "down"
        self.npc_knight_anim_frame = 0
        self.npc_knight_anim_timer = 0
        if self.is_quarter_completed('quarter2'):
            self.knight_dialogue_lines = [
                ("Knight", f"Outstanding valor, {student_name}! You have mastered Term 2 (Barangay Kalye)!"),
                ("Knight", "Head east through the corridor to explore the Monetary Desert in Term 3!")
            ]
        else:
            self.knight_dialogue_lines = [
                ("Knight", f"Mabuhay, young adventurer {student_name}! Beyond this southern gate lies Barangay Kalye."),
                ("Student", "What kind of challenges await me there?"),
                ("Knight", "You shall discover the power of Bayanihan! Measure perimeters, calculate fair market prices, and help build a Bahay Kubo with the community."),
                ("Student", "I am ready to help the barangay!"),
                ("Knight", "Walk through the southern portal down below to proceed. Best of luck on your quest!")
            ]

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

        # Safety clamp: if spawned in blocked north corridor (row <= 11 in cols 25-27), reset to central plaza
        if int(self.player_x // TILE_SIZE) in (25, 26, 27) and int(self.player_y // TILE_SIZE) <= 11:
            self.player_x = 26 * TILE_SIZE
            self.player_y = 13 * TILE_SIZE

        # Initialize NPC positions from map data
        self._init_npc_positions()

        # Center camera directly on player spawn without sliding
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

        # ============================================================
        # UI
        # ============================================================
        self.show_info = False
        self.font = pygame.font.SysFont("Comic Sans MS", 16)
        self.small_font = pygame.font.SysFont("Comic Sans MS", 12)

        # Clock for delta time
        self.clock = pygame.time.Clock()
        self.frame_counter = 0

        print(f"[OK] StageSelect initialized with map: {self.ROWS}x{self.COLS}")
        print(f"   Walkable tiles: {self.WALKABLE_TILES}")
        print(f"   Portals loaded: {len(self.portals)}")
        print(f"   Bromen NPC found: {self.npc_bromen_found}")
        print(f"   Oldman NPC found: {self.npc_oldman_found}")
        print(f"   Skeleton NPC found: {self.npc_skeleton_found}")
        print(f"   Knight NPC found: {self.npc_knight_found}")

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
            margin_y=105,
        )

        # ============================================================
        # AREA TITLE ANIMATION (test.py logic)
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

        self.title_text = "Spawn Plains"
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

        # ============================================================
        # INTERACTIVE OBJECTS IN ENHANCED SPACES
        # ============================================================
        self._init_interactive_objects()

        # Dynamic Hierarchy Pathfinder & Starlight Visual Trail Guide
        self.path_guide = QuestPathfinderGuide(self, quarter_id="stageselect", theme="forest")

        # Build full-map pre-rendered surfaces for 60 FPS performance on low-end CPUs
        self.build_prerendered_map()

    def build_prerendered_map(self):
        """Pre-renders the entire stage map ground and tree layers for 60 FPS performance on low-end CPUs."""
        scaled_size = int(TILE_SIZE * ZOOM)
        map_w = self.COLS * scaled_size
        map_h = self.ROWS * scaled_size
        self._bg_map_surface = pygame.Surface((map_w, map_h))
        has_disp = pygame.display.get_surface() is not None

        def get_scaled(c):
            raw = self.tile_images.get(c, self.fallback_tile)
            if raw not in self._scaled_tile_cache:
                s = pygame.transform.scale(raw, (scaled_size, scaled_size))
                if has_disp:
                    try:
                        s = s.convert_alpha()
                    except Exception:
                        pass
                self._scaled_tile_cache[raw] = s
            return self._scaled_tile_cache[raw]

        grass_img = get_scaled('G')
        tree_img = get_scaled('T')

        for row in range(self.ROWS):
            for col in range(self.COLS):
                px = col * scaled_size
                py = row * scaled_size
                if row < len(self.render_map) and col < len(self.render_map[row]):
                    tile_char = self.render_map[row][col]
                    if tile_char == 'T':
                        if grass_img:
                            self._bg_map_surface.blit(grass_img, (px, py))
                        if tree_img:
                            self._bg_map_surface.blit(tree_img, (px, py))
                    else:
                        img = get_scaled(tile_char)
                        if img:
                            self._bg_map_surface.blit(img, (px, py))
                else:
                    if grass_img:
                        self._bg_map_surface.blit(grass_img, (px, py))

        # Pathway Directional Markings - Pure single-line text aligned along each pathway corridor
        path_markings = [
            {
                "tile_x": 17.5, "tile_y": 13.5,
                "text": "<- Term 1: Geometry Forest",
                "rotation": 0,
                "color": (255, 245, 150)
            },
            {
                "tile_x": 26.5, "tile_y": 20.0,
                "text": "v Term 2: Barangay Kalye v",
                "rotation": -90,
                "color": (255, 245, 150)
            },
            {
                "tile_x": 35.5, "tile_y": 13.5,
                "text": "Term 3: Monetary Desert ->",
                "rotation": 0,
                "color": (255, 245, 150)
            },
            {
                "tile_x": 26.5, "tile_y": 6.0,
                "text": "^ Remedial Stage (Closed) ^",
                "rotation": 90,
                "color": (180, 180, 180)
            }
        ]

        font_marking = get_font("Comic Sans MS", max(14, int(16 * ZOOM)), bold=True)

        for m in path_markings:
            cx = int(m["tile_x"] * scaled_size)
            cy = int(m["tile_y"] * scaled_size)

            raw_txt = font_marking.render(m["text"], True, m["color"])
            raw_sh = font_marking.render(m["text"], True, (0, 0, 0))

            rot = m.get("rotation", 0)
            if rot != 0:
                txt = pygame.transform.rotate(raw_txt, rot)
                sh = pygame.transform.rotate(raw_sh, rot)
            else:
                txt = raw_txt
                sh = raw_sh

            tw, th = txt.get_size()
            lx = cx - tw // 2
            ly = cy - th // 2

            # Deep 8-way drop shadow for maximum contrast and high visibility on ground
            for ox, oy in [(-2, 0), (2, 0), (0, -2), (0, 2), (-2, -2), (2, -2), (-2, 2), (2, 2), (-1, -1), (1, 1), (-1, 1), (1, -1), (0, 3)]:
                self._bg_map_surface.blit(sh, (lx + ox, ly + oy))

            # Main text painted directly onto pathway ground tiles
            self._bg_map_surface.blit(txt, (lx, ly))

        try:
            self._bg_map_surface = self._bg_map_surface.convert()
        except Exception:
            pass

    def _init_interactive_objects(self):
        """Initializes rich interactive entities across the hub's quadrants."""
        def safe_load_scale(rel_path, target_size):
            p = os.path.join(self.BASE_DIR, *rel_path.split("/"))
            try:
                img = pygame.image.load(p).convert_alpha()
                return pygame.transform.scale(img, target_size)
            except Exception:
                surf = pygame.Surface(target_size, pygame.SRCALPHA)
                surf.fill((251, 191, 36))
                return surf

        self.interactable_fountain_sprite = safe_load_scale(
            "assets/images/sprites/objects/tiles/quarter4tiles/fountain.png", (44, 44)
        )
        self.interactable_statue_sprite = safe_load_scale(
            "assets/images/sprites/objects/tiles/quarter4tiles/statue.png", (42, 50)
        )
        self.interactable_chest_frames = [
            safe_load_scale(f"assets/images/sprites/objects/tiles/quarter2tiles/chest_green_{i}.png", (36, 32))
            for i in range(4)
        ]

        # Pre-scaled interactable sprites at hub ZOOM to avoid scaling during draw
        ow_f = int(44 * ZOOM)
        oh_f = int(44 * ZOOM)
        self._scaled_fountain = pygame.transform.scale(self.interactable_fountain_sprite, (ow_f, oh_f))
        self._fountain_glow = pygame.Surface((ow_f + 16, oh_f + 16), pygame.SRCALPHA)
        pygame.draw.ellipse(self._fountain_glow, (56, 189, 248), (0, 0, ow_f + 16, oh_f + 16))

        ow_s = int(42 * ZOOM)
        oh_s = int(50 * ZOOM)
        self._scaled_statue = pygame.transform.scale(self.interactable_statue_sprite, (ow_s, oh_s))
        self._statue_glow = pygame.Surface((ow_s + 16, oh_s + 16), pygame.SRCALPHA)
        pygame.draw.ellipse(self._statue_glow, (251, 191, 36), (0, 0, ow_s + 16, oh_s + 16))

        ow_c = int(36 * ZOOM)
        oh_c = int(32 * ZOOM)
        self._scaled_chest_frames = [
            pygame.transform.scale(f, (ow_c, oh_c)) for f in self.interactable_chest_frames
        ]
        self._ripple_surf = pygame.Surface((70, 70), pygame.SRCALPHA)

        self.interactables = [
            {
                "id": "fountain",
                "name": "Fountain of Clarity",
                "world_x": 7 * TILE_SIZE - 6,
                "world_y": 6 * TILE_SIZE - 6,
                "width": 44,
                "height": 44,
                "type": "fountain",
                "prompt": "Gaze into Fountain of Clarity",
                "sfx": "chime",
                "dialogue": [
                    ("Fountain of Clarity", "The crystalline water reflects the golden sky, radiating ancient mathematical clarity..."),
                    ("Fountain of Clarity", "'Geometry Secret: A polygon with 5 sides is a Pentagon, 6 is a Hexagon, and 8 is an Octagon! All triangles have interior angles that sum to 180 degrees.'"),
                    ("Student", "My mind feels crystal clear!")
                ]
            },
            {
                "id": "chest",
                "name": "Explorer's Supply Chest",
                "world_x": 9 * TILE_SIZE,
                "world_y": 20 * TILE_SIZE + 2,
                "width": 36,
                "height": 32,
                "type": "chest",
                "opened": False,
                "opening": False,
                "frame": 0,
                "anim_timer": 0.0,
                "prompt": "Open Explorer's Supply Chest",
                "sfx": "wood_snap",
                "dialogue": [
                    ("Supply Chest", "You pop open the brass latch of the weathered merchant's chest..."),
                    ("Supply Chest", "Inside lies an old market receipt: 'Barrio Fiesta Tip: When paying with a 50-peso bill for a 35-peso treat, subtract 35 from 50. Your sukli (change) is exactly 15 pesos!'"),
                    ("Student", "That will come in handy at the market!")
                ]
            },
            {
                "id": "monolith",
                "name": "Sun Monolith Statue",
                "world_x": 40 * TILE_SIZE - 5,
                "world_y": 20 * TILE_SIZE - 10,
                "width": 42,
                "height": 50,
                "type": "statue",
                "prompt": "Read Ancient Sun Monolith",
                "sfx": "portal_warp",
                "dialogue": [
                    ("Sun Monolith", "Ancient hieroglyphic carvings carved into the sun-warmed stone glow with solar energy..."),
                    ("Sun Monolith", "'Tablet of Fractions: A fraction represents parts of a whole! The numerator counts the pieces you hold, while the denominator tells how many equal pieces make the complete whole.'"),
                    ("Student", "The ancient builders truly understood fractions!")
                ]
            },
            {
                "id": "lake",
                "name": "Wishing Lake Pier",
                "world_x": 37 * TILE_SIZE,
                "world_y": 5 * TILE_SIZE + 4,
                "width": 32,
                "height": 32,
                "type": "lake",
                "prompt": "Toss Coin into Wishing Lake",
                "sfx": "coin",
                "dialogue": [
                    ("Wishing Lake", "You stand at the edge of the pier and cast a lucky copper coin into the azure water..."),
                    ("Wishing Lake", "PLINK! Concentric ripple rings spread outwards. An inspiring whisper echoes: 'Mental Math Secret: To multiply any number by 5 with lightning speed, divide it by 2 and multiply by 10! (e.g. 48 x 5 = 24 x 10 = 240).'"),
                    ("Student", "What a clever shortcut! I feel energized.")
                ]
            }
        ]

        self.nearby_interactable = None
        self.active_interactable = None
        self.interactable_dialogue_state = 0  # 0: idle, 1: dialogue active
        self.interactable_dialogue_index = 0
        self.interactable_standoff = None  # Tracks object ID to prevent dialogue looping until player steps away
        self.hub_particles = []

    def trigger_interactable(self, obj):
        """Starts interaction with a nearby interactive object in the hub."""
        if not obj or self.interactable_dialogue_state != 0:
            return

        self.interactable_standoff = None
        self.active_interactable = obj
        self.interactable_dialogue_state = 1
        self.interactable_dialogue_index = 0
        self.dialogue_char_index = 0.0
        self.dialogue_sound_timer = 0.0
        self.dialogue_active_key = None

        if hasattr(self.main_menu, 'audio_manager') and self.main_menu.audio_manager:
            sfx = obj.get("sfx")
            if sfx:
                try:
                    self.main_menu.audio_manager.play_sfx(sfx)
                except Exception:
                    pass

        if obj.get("type") == "chest":
            obj["opened"] = True
            obj["opening"] = True
            obj["frame"] = 1
            obj["anim_timer"] = 0.0

        # Burst particles on interaction
        cx = obj["world_x"] + obj["width"] // 2
        cy = obj["world_y"] + obj["height"] // 2
        p_col = (56, 189, 248) if obj["type"] in ("fountain", "lake") else (251, 191, 36)
        for _ in range(12):
            ang = random.uniform(0, 2 * math.pi)
            spd = random.uniform(20, 60)
            self.hub_particles.append({
                "x": cx,
                "y": cy,
                "vx": math.cos(ang) * spd,
                "vy": math.sin(ang) * spd,
                "color": p_col,
                "life": 0.8,
                "max_life": 0.8,
                "radius": random.randint(2, 4)
            })

    # ============================================================
    # NEW METHOD - Create default map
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
    # NEW METHOD - Initialize NPC positions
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
                if marker == 'B':
                    self.npc_bromen_tile_x = x
                    self.npc_bromen_tile_y = y
                    self.npc_bromen_x = x * TILE_SIZE
                    self.npc_bromen_y = y * TILE_SIZE
                    self.npc_bromen_found = True
                    print(f"Bromen NPC at: ({x}, {y})")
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
            print(f"[WARNING] NPC path does not exist: {npc_path}")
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

    def load_bromen_teleport_sprites(self):
        frames = []
        for i in range(8):
            filename = f"sprite_bromen_teleport{i:02d}.png"
            path = os.path.join(self.NPC_PATH_BROMEN, filename)
            if os.path.exists(path):
                img = pygame.image.load(path).convert_alpha()
                scaled = pygame.transform.scale(img, (TILE_SIZE, TILE_SIZE))
                frames.append(scaled)
                print(f"[OK] Loaded Bromen teleport frame: {filename}")
        return frames

    # ============================================================
    # LOAD STATIC NPC SPRITES (Oldman, Skeleton, Knight)
    # ============================================================
    def load_static_npc_sprites(self):
        # Load Bromen walking up sprites
        self.npc_bromen_up_sprites = []
        for name in ["bromen_up_1.png", "bromen_up_2.png"]:
            path = os.path.join(self.NPC_PATH_BROMEN, name)
            if os.path.exists(path):
                img = pygame.image.load(path).convert_alpha()
                scaled = pygame.transform.scale(img, (TILE_SIZE, TILE_SIZE))
                self.npc_bromen_up_sprites.append(scaled)
                print(f"[OK] Loaded Bromen up frame: {name}")

        # Load Oldman
        oldman_path = os.path.join(self.NPC_PATH_OLDMAN, "oldman.png")
        try:
            if os.path.exists(oldman_path):
                img = pygame.image.load(oldman_path).convert_alpha()
                self.npc_oldman_sprite = pygame.transform.scale(img, (TILE_SIZE, TILE_SIZE))
                print(f"[OK] Loaded Oldman sprite")
            else:
                print(f"[WARNING] Oldman sprite not found at: {oldman_path}")
                placeholder = pygame.Surface((TILE_SIZE, TILE_SIZE))
                placeholder.fill((200, 200, 200))
                pygame.draw.circle(placeholder, (0, 0, 0), (TILE_SIZE // 2, TILE_SIZE // 2), 12)
                pygame.draw.circle(placeholder, (255, 255, 255), (TILE_SIZE // 2 - 4, TILE_SIZE // 2 - 4), 3)
                pygame.draw.circle(placeholder, (255, 255, 255), (TILE_SIZE // 2 + 4, TILE_SIZE // 2 - 4), 3)
                font = pygame.font.SysFont(None, 10)
                text = font.render("OLD", True, (0, 0, 0))
                placeholder.blit(text, (4, TILE_SIZE - 12))
                self.npc_oldman_sprite = placeholder
            
            # Load Old Man walking left sprites
            self.npc_oldman_left_sprites = []
            for name in ["oldmanleft.png", "oldmanleft1.png", "oldmanleft2.png"]:
                path = os.path.join(self.NPC_PATH_OLDMAN, name)
                if os.path.exists(path):
                    img = pygame.image.load(path).convert_alpha()
                    scaled = pygame.transform.scale(img, (TILE_SIZE, TILE_SIZE))
                    self.npc_oldman_left_sprites.append(scaled)
                    print(f"[OK] Loaded Old Man walking frame: {name}")
                else:
                    print(f"[WARNING] Walking frame not found at: {path}")

            # Load Old Man walking down sprites
            self.npc_oldman_down_sprites = []
            for name in ["oldman.png", "oldmandown1.png", "oldmandown2.png"]:
                path = os.path.join(self.NPC_PATH_OLDMAN, name)
                if os.path.exists(path):
                    img = pygame.image.load(path).convert_alpha()
                    scaled = pygame.transform.scale(img, (TILE_SIZE, TILE_SIZE))
                    self.npc_oldman_down_sprites.append(scaled)
                    print(f"[OK] Loaded Old Man down frame: {name}")
                else:
                    print(f"[WARNING] Down frame not found at: {path}")

            # Load Old Man walking right sprites
            self.npc_oldman_right_sprites = []
            for name in ["oldmanright.png", "oldmanright1.png", "oldmanright2.png"]:
                path = os.path.join(self.NPC_PATH_OLDMAN, name)
                if os.path.exists(path):
                    img = pygame.image.load(path).convert_alpha()
                    scaled = pygame.transform.scale(img, (TILE_SIZE, TILE_SIZE))
                    self.npc_oldman_right_sprites.append(scaled)
                    print(f"[OK] Loaded Old Man right frame: {name}")
                else:
                    print(f"[WARNING] Right frame not found at: {path}")

            # Load Old Man walking up sprites
            self.npc_oldman_up_sprites = []
            for name in ["oldmanup.png", "oldmanup1.png", "oldmanup2.png"]:
                path = os.path.join(self.NPC_PATH_OLDMAN, name)
                if os.path.exists(path):
                    img = pygame.image.load(path).convert_alpha()
                    scaled = pygame.transform.scale(img, (TILE_SIZE, TILE_SIZE))
                    self.npc_oldman_up_sprites.append(scaled)
                    print(f"[OK] Loaded Old Man up frame: {name}")
                else:
                    print(f"[WARNING] Up frame not found at: {path}")
        except Exception as e:
            print(f"[ERROR] Error loading Oldman: {e}")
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
                print(f"[WARNING] Skeleton sprite not found at: {skeleton_path}")
                placeholder = pygame.Surface((TILE_SIZE, TILE_SIZE))
                placeholder.fill((255, 255, 255))
                self.npc_skeleton_sprite = placeholder

            # Load Skeleton walking left sprites
            self.npc_skeleton_left_sprites = []
            for name in ["skeleton_left.png", "skeleton_left_1.png", "skeleton_left_2.png"]:
                path = os.path.join(self.NPC_PATH_SKELETON, name)
                if os.path.exists(path):
                    img = pygame.image.load(path).convert_alpha()
                    scaled = pygame.transform.scale(img, (TILE_SIZE, TILE_SIZE))
                    self.npc_skeleton_left_sprites.append(scaled)
                    print(f"[OK] Loaded Skeleton left frame: {name}")

            # Load Skeleton walking down sprites
            self.npc_skeleton_down_sprites = []
            for name in ["skeleton_down.png", "skeleton_down_1.png", "skeleton_down_2.png"]:
                path = os.path.join(self.NPC_PATH_SKELETON, name)
                if os.path.exists(path):
                    img = pygame.image.load(path).convert_alpha()
                    scaled = pygame.transform.scale(img, (TILE_SIZE, TILE_SIZE))
                    self.npc_skeleton_down_sprites.append(scaled)
                    print(f"[OK] Loaded Skeleton down frame: {name}")

            # Load Skeleton walking right sprites
            self.npc_skeleton_right_sprites = []
            for name in ["skeleton_right.png", "skeleton_right_1.png", "skeleton_right_2.png"]:
                path = os.path.join(self.NPC_PATH_SKELETON, name)
                if os.path.exists(path):
                    img = pygame.image.load(path).convert_alpha()
                    scaled = pygame.transform.scale(img, (TILE_SIZE, TILE_SIZE))
                    self.npc_skeleton_right_sprites.append(scaled)
                    print(f"[OK] Loaded Skeleton right frame: {name}")

            # Load Skeleton walking up sprites
            self.npc_skeleton_up_sprites = []
            for name in ["skeleton_up.png", "skeleton_up_1.png", "skeleton_up_2.png"]:
                path = os.path.join(self.NPC_PATH_SKELETON, name)
                if os.path.exists(path):
                    img = pygame.image.load(path).convert_alpha()
                    scaled = pygame.transform.scale(img, (TILE_SIZE, TILE_SIZE))
                    self.npc_skeleton_up_sprites.append(scaled)
                    print(f"[OK] Loaded Skeleton up frame: {name}")
        except Exception as e:
            print(f"[ERROR] Error loading Skeleton: {e}")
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
                print(f"[WARNING] Knight sprite not found at: {knight_path}")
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
            print(f"[ERROR] Error loading Knight: {e}")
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
            scaled_w = int(self.width * ZOOM)
            scaled_h = int(self.height * ZOOM)
            self.scaled_frames = [
                pygame.transform.scale(f, (scaled_w, scaled_h)) for f in frames
            ] if frames else []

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
            scaled_width = int(self.width * zoom)
            scaled_height = int(self.height * zoom)

            if (-scaled_width <= screen_x <= screen_width + scaled_width and
                    -scaled_height <= screen_y <= screen_height + scaled_height):
                if self.scaled_frames and self.current_frame < len(self.scaled_frames):
                    screen.blit(self.scaled_frames[self.current_frame], (screen_x, screen_y))
                else:
                    portal_img = self.get_current_image()
                    if portal_img:
                        scaled_img = pygame.transform.scale(portal_img, (scaled_width, scaled_height))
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
            self.animation = StageSelect.PortalSpriteAnimation(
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

        def draw(self, screen, camera_x, camera_y, zoom, screen_width, screen_height, is_completed=False):
            screen_x = (self.get_world_x() - camera_x) * zoom
            screen_y = (self.get_world_y() - camera_y) * zoom
            scaled_width = int(self.get_width_pixels() * zoom)
            scaled_height = int(self.get_height_pixels() * zoom)

            # Cull completely off-screen portals
            if (-scaled_width - 30 <= screen_x <= screen_width + 30 and
                    -scaled_height - 30 <= screen_y <= screen_height + 30):
                # Cached radiant aura glow behind portal (avoids creating new Surface every frame)
                target_glow_size = (scaled_width + 20, scaled_height + 20)
                if (not hasattr(self, '_glow_surf') or
                        getattr(self, '_glow_size', None) != target_glow_size or
                        getattr(self, '_glow_completed', None) != is_completed):
                    self._glow_surf = pygame.Surface(target_glow_size, pygame.SRCALPHA)
                    self._glow_size = target_glow_size
                    self._glow_completed = is_completed
                    if is_completed:
                        aura_rgb = (255, 215, 0)  # Shimmering Gold for CLEARED
                    else:
                        aura_rgb = (34, 197, 94) if self.direction == 'left' else (
                            (59, 130, 246) if self.direction == 'up' else (
                                (245, 158, 11) if self.direction == 'right' else (168, 85, 247)
                            )
                        )
                    self._glow_surf.fill((0, 0, 0, 0))
                    pygame.draw.ellipse(self._glow_surf, (*aura_rgb, 100), (0, 0, scaled_width + 20, scaled_height + 20))

                pulse = (math.sin(pygame.time.get_ticks() * 0.005) + 1.0) * 0.5
                alpha = int(70 + 45 * pulse)
                self._glow_surf.set_alpha(alpha)
                screen.blit(self._glow_surf, (screen_x - 10, screen_y - 10))

                if self.animation:
                    self.animation.draw(screen, camera_x, camera_y, zoom, screen_width, screen_height)

        def contains_position(self, world_x, world_y):
            portal_left = self.get_world_x()
            portal_right = portal_left + self.get_width_pixels()
            portal_top = self.get_world_y()
            portal_bottom = portal_top + self.get_height_pixels()
            return (portal_left <= world_x < portal_right and
                    portal_top <= world_y < portal_bottom)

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
    # LOAD STATIC PORTALS - Detect from game_map
    # ============================================================
    def load_static_portals(self):
        self.portals = []
        # Use game_map for portal detection so markers are never lost
        for y, row in enumerate(self.game_map):
            row_list = list(self.render_map[y]) if y < len(self.render_map) else []
            modified = False
            for x, c in enumerate(row):
                if c == 'r':
                    portal = self.Portal(x, y, 'right', is_static=True)
                    portal.set_animation(self.portal_frames_cache['right'])
                    self.portals.append(portal)
                    if row_list and x < len(row_list):
                        row_list[x] = '6'
                        modified = True
                elif c == 'l':
                    portal = self.Portal(x, y, 'left', is_static=True)
                    portal.set_animation(self.portal_frames_cache['left'])
                    self.portals.append(portal)
                    if row_list and x < len(row_list):
                        row_list[x] = '6'
                        modified = True
                elif c == 'u':
                    portal = self.Portal(x, y, 'up', is_static=True)
                    portal.set_animation(self.portal_frames_cache['up'])
                    self.portals.append(portal)
                    if row_list and x < len(row_list):
                        row_list[x] = '7'
                        modified = True
                elif c == 'd':
                    portal = self.Portal(x, y, 'down', is_static=True)
                    portal.set_animation(self.portal_frames_cache['down'])
                    self.portals.append(portal)
                    if row_list and x < len(row_list):
                        row_list[x] = '7'
                        modified = True
            if modified and y < len(self.render_map):
                self.render_map[y] = ''.join(row_list)

    # ============================================================
    # QUARTER PROGRESSION & UNLOCK STATUS
    # ============================================================
    @staticmethod
    def _is_dict_completed(source, key):
        if not isinstance(source, dict):
            return False
        val = source.get(key)
        if isinstance(val, dict):
            return bool(val.get("completed", False))
        return bool(val)

    def is_quarter_completed(self, qid):
        """Returns True if the specified quarter/term is recorded as fully completed.
        Memoized per render frame (frame_counter > 0) so hot draw() loops never repeat disk/DB reads,
        while direct calls between frames or in unit tests always observe fresh state."""
        student_id = getattr(self.main_menu, 'student_id', None)
        fc = getattr(self, 'frame_counter', 0)
        cache = getattr(self, '_quarter_completion_cache', None)
        if cache is None:
            cache = {}
            self._quarter_completion_cache = cache
        cache_key = (student_id, qid)
        if fc > 0:
            cached = cache.get(cache_key)
            if cached is not None and cached[0] == fc:
                return cached[1]

        from db.save_system import load_student_progress, get_completed_quarters
        save_data = load_student_progress(student_id) or {}
        comp_summs = save_data.get("completed_summatives", {})
        comp_qs = get_completed_quarters(student_id) or {}

        result = False
        q_map = {"quarter1": 1, "quarter2": 2, "quarter3": 3, "quarter4": 4}
        term_num = q_map.get(qid)
        if term_num in (1, 2, 3):
            from db.connect_db import db
            available = []
            if db:
                try:
                    available = list(db.get_available_summatives_for_term(term_num) or [])
                except Exception:
                    available = []
            if not available:
                result = False
            else:
                # Term is completed only if ALL available uploaded summatives for this term are completed
                has_summ_records = any(f"t{term_num}_s{s}" in comp_summs for s in range(1, 5))
                if has_summ_records:
                    result = all(self._is_dict_completed(comp_summs, f"t{term_num}_s{s}") for s in available)
                else:
                    # Legacy fallback if no summative records exist in save file
                    result = bool(self._is_dict_completed(comp_qs, qid))
        elif qid == "quarter4":
            missed = save_data.get("missed_questions", [])
            q4_done = self._is_dict_completed(comp_qs, "quarter4") or self._is_dict_completed(comp_summs, "remedial")
            if len(missed) > 0:
                result = False  # Still has missed questions to remediate!
            else:
                result = bool(q4_done)
        else:
            result = bool(self._is_dict_completed(comp_qs, qid))

        if fc > 0:
            cache[cache_key] = (fc, result)
        return result

    def refresh_completed_quarters(self):
        from db.save_system import get_completed_quarters
        self._quarter_completion_cache = {}
        student_id = getattr(self.main_menu, 'student_id', None)
        self._completed_quarters = get_completed_quarters(student_id)
        self._last_cq_time = time.time()
        self.completed_quarters = self._completed_quarters

    def is_quarter_unlocked(self, qid):
        """Sequential gating: Q1 is open; Q2 requires ALL available Q1 assessments;
        Q3 requires ALL available Q2 assessments; Q4 requires ALL available Q3 assessments.
        If barriers_lifted override is active (Ctrl+Shift+B), all quarter corridors and portals are unlocked."""
        if getattr(self, 'barriers_lifted', False):
            return True
        if qid == "quarter1":
            return True

        if qid == "quarter2":
            return self.is_quarter_completed("quarter1")
        elif qid == "quarter3":
            return self.is_quarter_completed("quarter2")
        elif qid == "quarter4":
            return self.is_quarter_completed("quarter3")
        return False

    # ============================================================
    # COLLISION - MODIFIED to use npc_positions_data & Sequential Path Gating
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

        npc_positions = []
        for marker, positions in self.npc_positions_data.items():
            npc_positions.extend(positions)

        for cx, cy in corners:
            col = int(cx // TILE_SIZE)
            row = int(cy // TILE_SIZE)
            if row < 0 or row >= self.ROWS or col < 0 or col >= self.COLS:
                return False
            if row >= len(self.game_map) or col >= len(self.game_map[row]):
                return False
            tile = self.game_map[row][col]

            # Check if tile is walkable
            if tile not in self.WALKABLE_TILES:
                return False

            # Sequential Corridor Barriers:
            # 1. South Corridor to Term 2 (Row >= 16 in cols 25-27)
            if col in (25, 26, 27) and row >= 16:
                if not self.is_quarter_unlocked("quarter2"):
                    if self.locked_portal_banner_timer <= 0:
                        self.locked_portal_banner_msg = "Complete all available Term 1 assessments to unlock the path to Term 2!"
                        self.locked_portal_banner_timer = 2.5
                    return False

            # 2. East Corridor to Term 3 (Col >= 28 in rows 12-14)
            if row in (12, 13, 14) and col >= 28:
                if not self.is_quarter_unlocked("quarter3"):
                    if self.locked_portal_banner_timer <= 0:
                        self.locked_portal_banner_msg = "Complete all available Term 2 assessments to unlock the path to Term 3!"
                        self.locked_portal_banner_timer = 2.5
                    return False

            # 3. North Corridor to Remedial Stage (Row <= 11 in cols 25-27) - Closed unless barriers_lifted cheat active
            if col in (25, 26, 27) and row <= 11:
                if not getattr(self, 'barriers_lifted', False):
                    if self.locked_portal_banner_timer <= 0:
                        self.locked_portal_banner_msg = "The path to the Remedial Stage is currently closed."
                        self.locked_portal_banner_timer = 2.5
                    return False

            for npc_col, npc_row in npc_positions:
                if col == npc_col and row == npc_row:
                    player_col = int(self.player_x // TILE_SIZE)
                    player_row = int(self.player_y // TILE_SIZE)
                    # Allow if player is already on this NPC tile (teleport case)
                    if player_col == npc_col and player_row == npc_row:
                        continue
                    return False  # Block movement into NPC

        return True

    def save_ss_state(self):
        """Helper to save Stage Select states to main_menu"""
        if self.main_menu:
            self.main_menu.last_stage_select_data = {
                "player_x": self.player_x,
                "player_y": self.player_y,
                "oldman_dialogue_state": self.oldman_dialogue_state,
                "knight_dialogue_state": self.knight_dialogue_state,
                "skeleton_dialogue_state": self.skeleton_dialogue_state,
                "bromen_dialogue_state": self.bromen_dialogue_state,
                "player_following_target": self.player_following_target,
                "barriers_lifted": getattr(self, 'barriers_lifted', False)
            }

    def _preload_quarter_worker(self, qid, summative_num=1):
        """
        Pre-warms database questions & assessment IDs off-thread during the 3s portal transition.
        Avoids thread-unsafe SDL2 surface/font creation and dual-core CPU starvation on target hardware;
        the Quarter screen itself is constructed cleanly once on the main thread in _finish_portal_transition().
        """
        try:
            q_map = {"quarter1": 1, "quarter2": 2, "quarter3": 3, "quarter4": 4}
            q_num = q_map.get(qid)
            if q_num is not None:
                from db.connect_db import db
                if db:
                    if q_num == 4:
                        db.get_questions(4, summative="remedial")
                        db.get_assessment_id(4, summative="remedial")
                    else:
                        db.get_questions(q_num, summative=summative_num)
                        db.get_assessment_id(q_num, summative=summative_num)
        except Exception as e:
            print(f"[STAGE WARN] DB pre-warm exception for {qid}: {e}")
        finally:
            self.portal_loading_done = True

    def enter_quarter(self, qid, summative_num=1, allow_replay=False):
        """Initiate centralized portal transition with 3-second black LOADING screen and background preload."""
        if getattr(self, 'portal_transition_active', False):
            return

        self._quarter_completion_cache = {}

        # Prevent re-entry if quarter is already completed (unless replaying explicitly via summative modal)
        if not allow_replay and self.is_quarter_completed(qid):
            q_names = {"quarter1": "Quarter 1", "quarter2": "Quarter 2", "quarter3": "Quarter 3", "quarter4": "Quarter 4"}
            q_name = q_names.get(qid, qid.capitalize())
            self.locked_portal_banner_msg = f"{q_name} is already completed!"
            self.locked_portal_banner_timer = 2.0
            return

        # Remedial Stage (quarter4) is closed for normal progression unless dev barriers are lifted
        if qid == "quarter4" and not getattr(self, 'barriers_lifted', False):
            self.locked_portal_banner_msg = "The Remedial Stage is currently closed."
            self.locked_portal_banner_timer = 2.0
            return

        self.portal_transition_active = True
        self.portal_transition_timer = 0.0
        self.portal_transition_duration = 3.0  # 3 seconds as requested
        self.portal_transition_target = qid
        self.portal_transition_summative_num = summative_num
        self.portal_loading_done = False
        self.portal_loaded_screen = None
        self.player_following_target = False  # Stop walking follow

        # Compute screen position of player/portal for radial effect center
        center_x = int((self.player_x - self.camera_x + TILE_SIZE / 2) * ZOOM)
        center_y = int((self.player_y - self.camera_y + TILE_SIZE / 2) * ZOOM)
        if not (0 <= center_x <= self.width and 0 <= center_y <= self.height):
            center_x, center_y = self.width // 2, self.height // 2
        self.portal_transition_origin = (center_x, center_y)

        # Initialize particles, LOADING letter models, and theme
        self._init_portal_transition_fx(qid)

        # Start asynchronous pre-load worker in a background thread to hide all loading delay
        import threading
        threading.Thread(target=self._preload_quarter_worker, args=(qid, summative_num), daemon=True).start()

        # Play transition sound effect
        if hasattr(self.main_menu, 'audio_manager'):
            snd = self.main_menu.audio_manager.play_sfx("portal_transition")
            if snd is None:
                self.main_menu.audio_manager.play_sfx("portal_warp")

    def _finish_portal_transition(self):
        """Execute screen change to target quarter once warp transition completes."""
        qid = self.portal_transition_target
        s_num = getattr(self, 'portal_transition_summative_num', 1)
        self.portal_transition_active = False

        self.save_ss_state()
        from db.save_system import save_student_progress
        save_student_progress(self.main_menu)

        # Free hub map surfaces BEFORE constructing target Quarter to prevent 2x peak RAM spike on 4GB APUs
        loaded_screen = self.portal_loaded_screen
        self.portal_loaded_screen = None
        self.main_menu.stage_select = None
        self.cleanup()

        # Use pre-loaded instance from background thread or fallback to direct load
        if qid == "quarter1":
            if loaded_screen:
                self.main_menu.quarter1 = loaded_screen
            else:
                map_name = random.choice(["map1.txt", "map2.txt", "map3.txt"])
                print(f"[STAGE] Entering Term 1 S{s_num} - {map_name}")
                from screens.quarter1 import Quarter1
                self.main_menu.quarter1 = Quarter1(self.screen, self.main_menu, map_name, summative_num=s_num)
            if self.main_menu.quarter1:
                self.main_menu.quarter1.update_gesture(
                    self.main_menu.cursor_pos,
                    self.main_menu.fist_start_time,
                    self.main_menu.CLICK_HOLD_TIME,
                    self.main_menu.current_gesture
                )
            self.main_menu.current_screen = "quarter1"
        elif qid == "quarter2":
            if loaded_screen:
                self.main_menu.quarter2 = loaded_screen
            else:
                map_name = random.choice(["map4.txt", "map5.txt", "map6.txt"])
                print(f"[STAGE] Entering Term 2 S{s_num} - {map_name}")
                from screens.quarter2 import Quarter2
                self.main_menu.quarter2 = Quarter2(self.screen, self.main_menu, map_name, summative_num=s_num)
            if self.main_menu.quarter2:
                self.main_menu.quarter2.update_gesture(
                    self.main_menu.cursor_pos,
                    self.main_menu.fist_start_time,
                    self.main_menu.CLICK_HOLD_TIME,
                    self.main_menu.current_gesture
                )
            self.main_menu.current_screen = "quarter2"
        elif qid == "quarter3":
            if loaded_screen:
                self.main_menu.quarter3 = loaded_screen
            else:
                map_name = random.choice(["map7.txt", "map8.txt", "map9.txt"])
                print(f"[STAGE] Entering Term 3 S{s_num} - {map_name}")
                from screens.quarter3 import Quarter3
                self.main_menu.quarter3 = Quarter3(self.screen, self.main_menu, map_name, summative_num=s_num)
            if self.main_menu.quarter3:
                self.main_menu.quarter3.update_gesture(
                    self.main_menu.cursor_pos,
                    self.main_menu.fist_start_time,
                    self.main_menu.CLICK_HOLD_TIME,
                    self.main_menu.current_gesture
                )
            self.main_menu.current_screen = "quarter3"
        elif qid == "quarter4":
            if loaded_screen:
                self.main_menu.quarter4 = loaded_screen
            else:
                map_name = random.choice(["map10.txt", "map11.txt", "map12.txt"])
                print(f"[STAGE] Entering Remedial Stage - {map_name}")
                from screens.quarter4 import Quarter4
                self.main_menu.quarter4 = Quarter4(self.screen, self.main_menu, map_name)
            if self.main_menu.quarter4:
                self.main_menu.quarter4.update_gesture(
                    self.main_menu.cursor_pos,
                    self.main_menu.fist_start_time,
                    self.main_menu.CLICK_HOLD_TIME,
                    self.main_menu.current_gesture
                )
            self.main_menu.current_screen = "quarter4"

    def _init_portal_transition_fx(self, qid):
        """Initialize theme palettes, pre-composited LOADING text, pre-rendered HUD, and star particles."""
        s_num = getattr(self, 'portal_transition_summative_num', 1)
        ord_names = {1: "1st", 2: "2nd", 3: "3rd", 4: "4th"}
        s_ord = ord_names.get(s_num, f"{s_num}th")
        palettes = {
            "quarter1": {
                "name": f"TERM 1 ({s_ord.upper()} SUMMATIVE)",
                "title": "GEOMETRY FOREST",
                "realm": "2D Shapes & Composite Figures",
                "primary": (34, 197, 94),
                "secondary": (56, 189, 248),
                "accent": (250, 204, 21),
                "void": (6, 32, 20),
            },
            "quarter2": {
                "name": f"TERM 2 ({s_ord.upper()} SUMMATIVE)",
                "title": "BARANGAY KALYE",
                "realm": "Money, Bayanihan & Word Problems",
                "primary": (245, 158, 11),
                "secondary": (239, 68, 68),
                "accent": (253, 224, 71),
                "void": (36, 15, 6),
            },
            "quarter3": {
                "name": f"TERM 3 ({s_ord.upper()} SUMMATIVE)",
                "title": "MONETARY DESERT",
                "realm": "Trade Tablets & Currency",
                "primary": (234, 179, 8),
                "secondary": (249, 115, 22),
                "accent": (254, 240, 138),
                "void": (40, 24, 6),
            },
            "quarter4": {
                "name": "REMEDIAL STAGE",
                "title": "WATER TEMPLE",
                "realm": "Targeted Concept Mastery",
                "primary": (56, 189, 248),
                "secondary": (168, 85, 247),
                "accent": (216, 180, 254),
                "void": (10, 20, 42),
            },
        }
        self.portal_transition_theme = palettes.get(qid, palettes["quarter1"])

        # Pre-composite LOADING... letters into single baked surfaces (sized properly for clean separation)
        theme_glow = self.portal_transition_theme.get("primary", (180, 180, 180))
        self.loading_text = "LOADING..."
        self.loading_spacing = 8
        self.loading_letters = []
        pad = 5
        try:
            loading_font = pygame.font.Font(self.pixel_font_path, 44)
        except Exception:
            loading_font = pygame.font.SysFont("Consolas", 44, bold=True)

        for ch in self.loading_text:
            glow = loading_font.render(ch, False, theme_glow)
            outline = loading_font.render(ch, False, (0, 0, 0))
            main = loading_font.render(ch, False, (255, 255, 255))
            gw, gh = glow.get_width(), glow.get_height()

            comp_surf = pygame.Surface((gw + pad * 2, gh + pad * 2), pygame.SRCALPHA)
            for gx, gy in ((-4, 0), (4, 0), (0, -4), (0, 4)):
                comp_surf.blit(glow, (pad + gx, pad + gy))
            for ox, oy in ((-2, 0), (2, 0), (0, -2), (0, 2)):
                comp_surf.blit(outline, (pad + ox, pad + oy))
            comp_surf.blit(main, (pad, pad))

            self.loading_letters.append({
                "surf": comp_surf,
                "pad": pad,
                "width": main.get_width()
            })
        self.loading_total_width = sum(l["width"] for l in self.loading_letters) + self.loading_spacing * (len(self.loading_text) - 1)

        # Destination Realm Subtitle Banner (Pre-rendered inside non-overlapping glassmorphic pill badge)
        dest_name = self.portal_transition_theme.get("name", "STAGE")
        dest_title = self.portal_transition_theme.get("title", "")
        dest_str = f"WARPING TO {dest_name}: {dest_title}" if dest_title else f"WARPING TO {dest_name}"
        sub_font = get_font("Comic Sans MS", 14, bold=True)
        raw_text_surf = sub_font.render(dest_str, True, self.portal_transition_theme.get("accent", (250, 204, 21)))
        tw, th = raw_text_surf.get_size()
        pill_w, pill_h = tw + 36, th + 14
        pill_surf = pygame.Surface((pill_w, pill_h), pygame.SRCALPHA)
        pygame.draw.rect(pill_surf, (15, 23, 42, 220), (0, 0, pill_w, pill_h), border_radius=12)
        border_col = self.portal_transition_theme.get("primary", (56, 189, 248))
        pygame.draw.rect(pill_surf, (*border_col, 180), (0, 0, pill_w, pill_h), 2, border_radius=12)
        pill_surf.blit(raw_text_surf, (18, 7))

        self._cached_dest_surf = pill_surf
        self._cached_dest_rect = self._cached_dest_surf.get_rect(center=(self.width // 2, self.height // 2 + 38))

        # Objectives HUD Dimensions
        box_w = min(480, self.width - 40)
        box_h = 80
        box_x = (self.width - box_w) // 2
        box_y = self.height - box_h - 20
        self._cached_hud_pos = (box_x - 12, box_y - 12)
        primary_col = self.portal_transition_theme.get("primary", (56, 189, 248))
        accent_col = self.portal_transition_theme.get("accent", (250, 204, 21))

        # Pre-render Entire Static HUD Surface
        hud_surf = pygame.Surface((box_w + 24, box_h + 24), pygame.SRCALPHA)
        # Ambient neon glow behind HUD
        pygame.draw.rect(hud_surf, (*primary_col, 35), (0, 0, box_w + 24, box_h + 24), border_radius=16)
        # Translucent dark slate background
        pygame.draw.rect(hud_surf, (15, 23, 42, 220), (12, 12, box_w, box_h), border_radius=10)
        # Objectives HUD borders (Gold / Primary)
        pygame.draw.rect(hud_surf, (218, 165, 32), (12, 12, box_w, box_h), 2, border_radius=10)
        pygame.draw.rect(hud_surf, (0, 0, 0, 120), (14, 14, box_w - 4, box_h - 4), 1, border_radius=8)

        # Header title in Gold
        obj_title_font = get_font("Comic Sans MS", 12, bold=True)
        obj_title_surf = obj_title_font.render("CURRENT OBJECTIVES", True, (255, 215, 0))
        hud_surf.blit(obj_title_surf, (12 + 16, 12 + 8))

        # Realm descriptor tag on top-right of Objectives box
        realm_text = self.portal_transition_theme.get("realm", "")
        if realm_text:
            realm_font = get_font("Comic Sans MS", 10, bold=True)
            realm_surf = realm_font.render(realm_text, True, (148, 163, 184))
            realm_rect = realm_surf.get_rect(topright=(12 + box_w - 16, 12 + 10))
            hud_surf.blit(realm_surf, realm_rect)

        # Track background (Deep metallic glass)
        bar_x = box_x + 16
        bar_y = box_y + 36
        bar_w = box_w - 32
        bar_h = 24
        self._cached_bar_rect = (bar_x, bar_y, bar_w, bar_h)

        pygame.draw.rect(hud_surf, (15, 23, 42), (12 + 16, 12 + 36, bar_w, bar_h), border_radius=12)
        pygame.draw.rect(hud_surf, (51, 65, 85), (12 + 16, 12 + 36, bar_w, bar_h), 2, border_radius=12)
        pygame.draw.rect(hud_surf, primary_col, (12 + 16, 12 + 36, bar_w, bar_h), 1, border_radius=12)
        self._cached_hud_surf = hud_surf

        # Pre-render 100% Fill Bar Texture
        inner_margin = 3
        max_fill_w = bar_w - inner_margin * 2
        fill_h = bar_h - inner_margin * 2
        self._cached_inner_margin = inner_margin
        self._cached_max_fill_w = max_fill_w
        self._cached_fill_h = fill_h

        fill_texture = pygame.Surface((max_fill_w, fill_h))
        for col_i in range(max_fill_w):
            ratio = col_i / float(max(1, max_fill_w))
            blend_r = int(primary_col[0] + (accent_col[0] - primary_col[0]) * ratio)
            blend_g = int(primary_col[1] + (accent_col[1] - primary_col[1]) * ratio)
            blend_b = int(primary_col[2] + (accent_col[2] - primary_col[2]) * ratio)
            pygame.draw.line(fill_texture, (blend_r, blend_g, blend_b), (col_i, 0), (col_i, fill_h))

        # Specular top shine baked directly into texture
        shine_overlay = pygame.Surface((max_fill_w, fill_h // 2), pygame.SRCALPHA)
        shine_overlay.fill((255, 255, 255, 65))
        fill_texture.blit(shine_overlay, (0, 0))
        self._cached_fill_bar_surf = fill_texture

        # Pre-render percentage labels (0% to 100%)
        self._cached_pct_surfs = {}
        pct_font = get_font("Comic Sans MS", 12, bold=True)
        for p in range(101):
            p_str = f"{p}%"
            p_shd = pct_font.render(p_str, True, (0, 0, 0))
            p_txt = pct_font.render(p_str, True, (255, 255, 255))
            pw, ph = p_txt.get_width(), p_txt.get_height()
            p_surf = pygame.Surface((pw + 2, ph + 2), pygame.SRCALPHA)
            p_surf.blit(p_shd, (2, 2))
            p_surf.blit(p_txt, (1, 1))
            self._cached_pct_surfs[p] = p_surf

        # Ambient floating particle stars (Lightweight, 20 stars drawn directly, zero alpha surfaces)
        self.portal_transition_stars = []
        for _ in range(20):
            star_ang = random.uniform(0, 2 * math.pi)
            speed = random.uniform(60, 160)
            color = random.choice([
                (255, 255, 255),
                self.portal_transition_theme["accent"],
                self.portal_transition_theme["primary"]
            ])
            self.portal_transition_stars.append({
                "angle": star_ang,
                "dist": random.uniform(20, self.width // 2),
                "speed": speed,
                "color": color,
                "radius": random.randint(1, 2)
            })

    def _update_portal_transition(self, dt):
        """Update positions of ambient drifting particles."""
        for s in self.portal_transition_stars:
            s["dist"] += s["speed"] * dt

    # ============================================================
    # ASSESSMENT SELECTION MODAL (Terms 1 - 3)
    # ============================================================
    def open_summative_modal(self, term_num):
        """Open the Assessment Selection Modal for Term 1, 2, or 3."""
        if getattr(self, 'portal_transition_active', False):
            return
        self._quarter_completion_cache = {}
        self.summative_modal_active = True
        self.summative_modal_term = term_num
        self.summative_modal_cooldown = 0.05
        self.teleport_cooldown = 2.0
        self.click_dest = None
        self.path = []
        self.summative_modal_hovered_slot = None
        self._refresh_summative_modal_data()
        if hasattr(self.main_menu, 'audio_manager') and self.main_menu.audio_manager:
            self.main_menu.audio_manager.play_sfx("snap")

    def _refresh_summative_modal_data(self):
        term = self.summative_modal_term
        from db.connect_db import db
        available_summs = []
        if db:
            try:
                available_summs = list(db.get_available_summatives_for_term(term, force_refresh=True) or [])
            except TypeError:
                available_summs = list(db.get_available_summatives_for_term(term) or [])

        from db.save_system import load_student_progress, _extract_student_id
        student_id = _extract_student_id(self.main_menu) or getattr(self.main_menu, 'student_id', None)
        save_data = load_student_progress(student_id) or {}
        comp_summs = save_data.get("completed_summatives", {})

        self.summative_modal_cards = []
        barriers_lifted = getattr(self, 'barriers_lifted', False)

        # Precompute modal frame and button geometries for immediate collision detection
        modal_w = min(1080, max(680, self.width - 60))
        modal_h = min(490, max(420, self.height - 60))
        modal_x = (self.width - modal_w) // 2
        modal_y = (self.height - modal_h) // 2
        self._summ_modal_frame_rect = pygame.Rect(modal_x, modal_y, modal_w, modal_h)
        self._summ_modal_close_rect = pygame.Rect(modal_x + modal_w - 48, modal_y + 16, 32, 32)
        back_w, back_h = 240, 40
        back_y = modal_y + modal_h - 52
        self._summ_modal_back_rect = pygame.Rect(modal_x + (modal_w - back_w) // 2, back_y, back_w, back_h)

        card_gap = 14
        card_w = (modal_w - 48 - (card_gap * 3)) // 4
        cards_y = modal_y + 92
        card_h = modal_h - 150

        prev_completed = True
        for s in range(1, 5):
            slot_key = f"t{term}_s{s}"
            is_available = (s in available_summs)
            s_data = comp_summs.get(slot_key, {})
            is_completed = bool(isinstance(s_data, dict) and s_data.get("completed", False))
            raw_score = int(s_data.get("score", 0)) if is_completed else 0
            pct = float(s_data.get("percentage", 0.0)) if is_completed else 0.0

            # Dynamically determine questions count for this assessment slot strictly from web app database
            slot_qs = db.get_questions(term, summative=s) if (db and is_available) else []
            if not is_available:
                q_count = 0
                tot = 0
            else:
                q_count = len(slot_qs) if slot_qs else (int(s_data.get("total_questions", 5)) if is_completed else 5)
                tot = int(s_data.get("total_questions", q_count)) if is_completed else q_count

            # Accurately compute correct answers count:
            # 1. If explicit 'correct_answers' is stored in s_data, use it.
            # 2. If raw_score <= tot, raw_score was already stored as the question count (e.g., 5/5, 9/10).
            # 3. If raw_score > tot, raw_score is points/percentage on 100-pt scale (e.g. 20, 80, 100 PTS).
            if is_completed:
                if "correct_answers" in s_data and s_data["correct_answers"] is not None:
                    correct_count = int(s_data["correct_answers"])
                elif raw_score <= tot:
                    correct_count = raw_score
                elif tot > 0:
                    effective_pct = pct if pct > 0 else float(raw_score)
                    correct_count = int(round((effective_pct / 100.0) * tot))
                else:
                    correct_count = 0
                correct_count = max(0, min(correct_count, tot))
                points = raw_score if raw_score > tot else int(round(pct if pct > 0 else (correct_count / float(tot) * 100.0 if tot > 0 else 100.0)))
            else:
                correct_count = 0
                points = 0

            # Sequential assessment unlocking:
            # An unavailable slot (0 cloud questions) stays locked unless developer barriers_lifted is active.
            if barriers_lifted:
                is_unlocked = True
            elif not is_available:
                is_unlocked = False
            elif s == 1:
                is_unlocked = True
            else:
                is_unlocked = prev_completed

            c_x = modal_x + 24 + (s - 1) * (card_w + card_gap)
            c_rect = pygame.Rect(c_x, cards_y, card_w, card_h)
            btn_rect = pygame.Rect(c_x + 14, cards_y + card_h - 48, card_w - 28, 38)

            self.summative_modal_cards.append({
                "summative_num": s,
                "slot_key": slot_key,
                "title": f"Assessment {s}",
                "completed": is_completed,
                "unlocked": is_unlocked,
                "available_in_cloud": is_available,
                "q_count": q_count,
                "score": correct_count,
                "correct_answers": correct_count,
                "raw_score": raw_score,
                "points": points,
                "percentage": pct,
                "total": tot,
                "rect": c_rect,
                "btn_rect": btn_rect,
            })

            if is_available:
                prev_completed = is_completed
            else:
                prev_completed = False

    def close_summative_modal(self):
        self.summative_modal_active = False
        self.summative_modal_hovered_slot = None
        self.teleport_cooldown = 2.0  # Prevent immediate portal re-triggering loop
        self.click_dest = None
        self.path = []

        # Nudge player safely 1 tile away from portal toward plaza center so they exit trigger zone
        term = getattr(self, 'summative_modal_term', 1)
        if term == 1:    # Left portal -> nudge East
            self.player_x = min(self.MAP_WIDTH - TILE_SIZE, self.player_x + TILE_SIZE)
        elif term == 2:  # South portal (Term 2) -> nudge North toward plaza center
            self.player_y = max(0, self.player_y - TILE_SIZE)
        elif term == 3:  # Right portal -> nudge West
            self.player_x = max(0, self.player_x - TILE_SIZE)

        if hasattr(self.main_menu, 'audio_manager') and self.main_menu.audio_manager:
            self.main_menu.audio_manager.play_sfx("click")

    def handle_summative_modal_click(self, pos):
        if not self.summative_modal_active:
            return False

        # 0. Close button (top right '✕')
        if hasattr(self, '_summ_modal_close_rect') and self._summ_modal_close_rect and self._summ_modal_close_rect.collidepoint(pos):
            self.close_summative_modal()
            return True

        # 1. Back button (bottom '✕ BACK TO PLAZA')
        if hasattr(self, '_summ_modal_back_rect') and self._summ_modal_back_rect and self._summ_modal_back_rect.collidepoint(pos):
            self.close_summative_modal()
            return True

        # 2. Backdrop click outside modal dialog smoothly dismisses
        if hasattr(self, '_summ_modal_frame_rect') and self._summ_modal_frame_rect and not self._summ_modal_frame_rect.collidepoint(pos):
            self.close_summative_modal()
            return True

        # 3. Check cards & buttons
        for card in self.summative_modal_cards:
            rect = card.get("rect")
            btn_rect = card.get("btn_rect")
            if (rect and rect.collidepoint(pos)) or (btn_rect and btn_rect.collidepoint(pos)):
                s_num = card["summative_num"]
                if not card.get("available_in_cloud", False):
                    self.locked_portal_banner_msg = f"No questions have been uploaded for {card['title']} yet!"
                    self.locked_portal_banner_timer = 2.5
                    if hasattr(self.main_menu, 'audio_manager') and self.main_menu.audio_manager:
                        self.main_menu.audio_manager.play_sfx("deny")
                    return True
                if not card.get("unlocked", False):
                    self.locked_portal_banner_msg = f"Complete Assessment {s_num - 1} first to unlock {card['title']}!"
                    self.locked_portal_banner_timer = 2.5
                    if hasattr(self.main_menu, 'audio_manager') and self.main_menu.audio_manager:
                        self.main_menu.audio_manager.play_sfx("deny")
                    return True

                self.summative_modal_active = False
                self.teleport_cooldown = 2.0
                term_q = f"quarter{self.summative_modal_term}"
                self.enter_quarter(term_q, summative_num=s_num, allow_replay=True)
                return True
        return True

    def draw_summative_modal(self):
        """Render the redesigned kid-friendly Assessment Selection Modal with 60 FPS APU memoization."""
        now = pygame.time.get_ticks()
        term = self.summative_modal_term

        term_themes = {
            1: {
                "label": "TERM 1",
                "realm": "GEOMETRY FOREST",
                "topic": "2D Shapes & Composite Figures",
                "accent": (16, 185, 129),        # Emerald
                "accent_light": (52, 211, 153),  # Mint
                "header_bg": (6, 78, 59),        # Forest Green
                "border": (52, 211, 153),
                "badge_bg": (4, 120, 87),
            },
            2: {
                "label": "TERM 2",
                "realm": "BARANGAY KALYE",
                "topic": "Philippine Money, Bayanihan & Word Problems",
                "accent": (245, 158, 11),        # Amber
                "accent_light": (251, 191, 36),  # Sun Gold
                "header_bg": (120, 53, 15),      # Deep Amber
                "border": (251, 191, 36),
                "badge_bg": (180, 83, 9),
            },
            3: {
                "label": "TERM 3",
                "realm": "MONETARY DESERT",
                "topic": "Ancient Trade Tablets & Currency",
                "accent": (217, 119, 6),         # Desert Bronze
                "accent_light": (56, 189, 248),  # Oasis Cyan
                "header_bg": (67, 56, 202),      # Twilight Indigo
                "border": (251, 191, 36),
                "badge_bg": (79, 70, 229),
            },
        }
        theme = term_themes.get(term, term_themes[1])

        # 1. Dark semi-transparent overlay (memoized for 60 FPS APU budget)
        if not hasattr(self, '_summ_modal_overlay') or self._summ_modal_overlay is None or self._summ_modal_overlay.get_size() != (self.width, self.height):
            self._summ_modal_overlay = pygame.Surface((self.width, self.height), pygame.SRCALPHA)
            self._summ_modal_overlay.fill((0, 0, 0, 205))
            if pygame.display.get_surface() is not None:
                try:
                    self._summ_modal_overlay = self._summ_modal_overlay.convert_alpha()
                except Exception:
                    pass
        self.screen.blit(self._summ_modal_overlay, (0, 0))

        # Check fist charging for camera gesture controls
        cursor_active = hasattr(self, 'cursor_pos') and self.cursor_pos is not None
        is_fist_charging = (
            cursor_active
            and getattr(self, 'hand_detected', False)
            and getattr(self, 'current_gesture', "") in ("FIST", "CLOSED_FIST")
            and getattr(self, 'fist_start_time', 0) > 0
        )
        hold_pct = 0.0
        if is_fist_charging:
            hold_pct = min(1.0, max(0.0, (time.time() - self.fist_start_time) / max(0.01, getattr(self, 'CLICK_HOLD_TIME', 0.9))))

        from core.font_manager import get_ui_scale, fit_font
        s = get_ui_scale(self.width, self.height)

        # 2. Modal Frame
        modal_w = min(int(1160 * s), max(680, self.width - 40))
        modal_h = min(int(560 * s), max(460, self.height - 32))
        modal_x = (self.width - modal_w) // 2
        modal_y = (self.height - modal_h) // 2
        modal_rect = pygame.Rect(modal_x, modal_y, modal_w, modal_h)
        self._summ_modal_frame_rect = modal_rect

        # Deep Navy rounded body
        pygame.draw.rect(self.screen, (15, 23, 42), modal_rect, border_radius=22)
        # Glowing themed border
        pygame.draw.rect(self.screen, theme["border"], modal_rect, 3, border_radius=22)
        # Inner subtle bezel
        inner_rect = modal_rect.inflate(-4, -4)
        pygame.draw.rect(self.screen, (30, 41, 59), inner_rect, 1, border_radius=20)

        # 3. Inner Header Bar
        hdr_h = int(84 * s)
        hdr_rect = pygame.Rect(modal_x + 8, modal_y + 8, modal_w - 16, hdr_h)
        pygame.draw.rect(self.screen, theme["header_bg"], hdr_rect, border_top_left_radius=16, border_top_right_radius=16, border_bottom_left_radius=10, border_bottom_right_radius=10)
        # Top shine sheen line
        pygame.draw.line(self.screen, theme["accent_light"], (hdr_rect.x + 16, hdr_rect.y + 2), (hdr_rect.right - 16, hdr_rect.y + 2), 2)

        # Realm Tag Badge (Left)
        tag_rect = pygame.Rect(modal_x + 22, modal_y + int(18 * s), int(108 * s), int(30 * s))
        pygame.draw.rect(self.screen, theme["badge_bg"], tag_rect, border_radius=8)
        pygame.draw.rect(self.screen, theme["accent_light"], tag_rect, 1, border_radius=8)
        tag_surf = self.modal_realm_tag_font.render(theme["label"], True, (255, 255, 255))
        self.screen.blit(tag_surf, tag_surf.get_rect(center=tag_rect.center))

        # Header Title (Centered)
        title_txt = f"{theme['realm']} : ASSESSMENT SELECTION"
        max_title_w = max(240, modal_w - int(290 * s))
        title_font = fit_font("Comic Sans MS", title_txt, max_title_w, 22, min_size=16, bold=True, width=self.width, height=self.height)
        t_surf = title_font.render(title_txt, True, (251, 191, 36))
        t_rect = t_surf.get_rect(center=(modal_x + modal_w // 2, modal_y + int(31 * s)))
        self.screen.blit(t_surf, t_rect)

        # Star emblems on sides of title
        draw_vector_star(self.screen, t_rect.left - int(20 * s), t_rect.centery, radius=int(8 * s), color=(251, 191, 36), outline_color=(255, 255, 255))
        draw_vector_star(self.screen, t_rect.right + int(20 * s), t_rect.centery, radius=int(8 * s), color=(251, 191, 36), outline_color=(255, 255, 255))

        # Header Subtitle (Centered)
        sub_txt = f"Realm: {theme['topic']}  •  Choose your assessment quest!"
        sub_font = fit_font("Comic Sans MS", sub_txt, modal_w - int(120 * s), 14, min_size=12, width=self.width, height=self.height)
        sub_surf = sub_font.render(sub_txt, True, (226, 232, 240))
        self.screen.blit(sub_surf, sub_surf.get_rect(center=(modal_x + modal_w // 2, modal_y + int(64 * s))))

        # Close Button (Top Right 'X')
        c_sz = int(34 * s)
        self._summ_modal_close_rect = pygame.Rect(modal_x + modal_w - c_sz - 16, modal_y + int(16 * s), c_sz, c_sz)
        close_hov = cursor_active and self._summ_modal_close_rect.collidepoint(self.cursor_pos)
        close_bg = (225, 29, 72) if close_hov else (51, 65, 85)
        close_bdr = (255, 255, 255) if close_hov else (148, 163, 184)
        pygame.draw.rect(self.screen, close_bg, self._summ_modal_close_rect, border_radius=c_sz // 2)
        pygame.draw.rect(self.screen, close_bdr, self._summ_modal_close_rect, 2 if close_hov else 1, border_radius=c_sz // 2)
        c_txt = self.modal_close_font.render("✕", True, (255, 255, 255))
        self.screen.blit(c_txt, c_txt.get_rect(center=self._summ_modal_close_rect.center))

        if close_hov and is_fist_charging and hold_pct > 0.05:
            arc_r = int(15 * s)
            pygame.draw.arc(self.screen, (253, 224, 71), pygame.Rect(self._summ_modal_close_rect.centerx - arc_r, self._summ_modal_close_rect.centery - arc_r, arc_r * 2, arc_r * 2), 0, math.pi * 2 * hold_pct, 3)

        # 4. 4 Assessment Cards side by side
        card_gap = int(14 * s)
        card_w = (modal_w - int(48 * s) - (card_gap * 3)) // 4
        cards_y = modal_y + hdr_h + int(18 * s)
        card_h = modal_h - hdr_h - int(84 * s)

        for i, card in enumerate(self.summative_modal_cards):
            c_x = modal_x + 24 + i * (card_w + card_gap)
            c_rect = pygame.Rect(c_x, cards_y, card_w, card_h)
            card["rect"] = c_rect

            is_hov = cursor_active and c_rect.collidepoint(self.cursor_pos)
            unlocked = card.get("unlocked", False)
            completed = card.get("completed", False)
            available = card.get("available_in_cloud", True)
            score = card.get("score", 0)
            pct = card.get("percentage", 0.0)
            tot = card.get("total", 10)
            points = card.get("points", int(round(pct)))
            s_num = card["summative_num"]

            # Card background & border
            if not available:
                card_bg = (20, 29, 47)
                border_col = (51, 65, 85)
                border_w = 1
            elif not unlocked:
                card_bg = (23, 33, 53)
                border_col = (71, 85, 105)
                border_w = 1
            elif completed:
                card_bg = (16, 44, 38) if not is_hov else (22, 58, 48)
                border_col = (34, 197, 94) if not is_hov else (74, 222, 128)
                border_w = 2 if not is_hov else 3
            else:
                card_bg = (30, 41, 59) if not is_hov else (45, 60, 85)
                border_col = (245, 158, 11) if not is_hov else (251, 191, 36)
                border_w = 2 if not is_hov else 3

            pygame.draw.rect(self.screen, card_bg, c_rect, border_radius=16)
            pygame.draw.rect(self.screen, border_col, c_rect, border_w, border_radius=16)

            # Card Top Highlight Bevel for active cards
            if unlocked and available:
                c_top_sheen = pygame.Rect(c_rect.x + 3, c_rect.y + 3, c_rect.width - 6, 12)
                sheen_col = (74, 222, 128) if completed else (251, 191, 36)
                pygame.draw.line(self.screen, sheen_col, (c_top_sheen.x + 8, c_top_sheen.y), (c_top_sheen.right - 8, c_top_sheen.y), 1)

            # Top Status Pill
            pill_rect = pygame.Rect(c_x + 14, cards_y + int(12 * s), card_w - 28, int(28 * s))
            if not available:
                pygame.draw.rect(self.screen, (30, 41, 59), pill_rect, border_radius=8)
                pygame.draw.rect(self.screen, (51, 65, 85), pill_rect, 1, border_radius=8)
                pill_txt = self.modal_card_info_font.render("AWAITING CLOUD", True, (148, 163, 184))
                self.screen.blit(pill_txt, pill_txt.get_rect(center=pill_rect.center))
            elif not unlocked:
                pygame.draw.rect(self.screen, (30, 41, 59), pill_rect, border_radius=8)
                pygame.draw.rect(self.screen, (71, 85, 105), pill_rect, 1, border_radius=8)
                pill_txt = self.modal_card_info_font.render("LOCKED", True, (148, 163, 184))
                self.screen.blit(pill_txt, pill_txt.get_rect(center=pill_rect.center))
            elif completed:
                pygame.draw.rect(self.screen, (22, 101, 52), pill_rect, border_radius=8)
                pygame.draw.rect(self.screen, (74, 222, 128), pill_rect, 1, border_radius=8)
                pill_txt = self.modal_card_info_font.render("MASTERED", True, (255, 255, 255))
                pt_rect = pill_txt.get_rect(center=(pill_rect.centerx + 7, pill_rect.centery))
                self.screen.blit(pill_txt, pt_rect)
                draw_vector_star(self.screen, pt_rect.left - 10, pill_rect.centery, radius=5, color=(251, 191, 36), outline_color=(255, 255, 255))
            else:
                pulse = (math.sin(now * 0.007 + i) + 1) / 2
                pill_bg = (180, 83, 9) if pulse > 0.5 else (146, 64, 14)
                pygame.draw.rect(self.screen, pill_bg, pill_rect, border_radius=8)
                pygame.draw.rect(self.screen, (251, 191, 36), pill_rect, 1, border_radius=8)
                pill_txt = self.modal_card_info_font.render("READY TO PLAY", True, (255, 255, 255))
                self.screen.blit(pill_txt, pill_txt.get_rect(center=pill_rect.center))

            # Emblem Circle (Center Icon)
            emblem_cx = c_x + card_w // 2
            emblem_cy = cards_y + int(68 * s)
            emblem_r = int(22 * s)

            if not available:
                pygame.draw.circle(self.screen, (23, 33, 53), (emblem_cx, emblem_cy), emblem_r)
                pygame.draw.circle(self.screen, (51, 65, 85), (emblem_cx, emblem_cy), emblem_r, 1)
                q_surf = self.modal_card_title_font.render("?", True, (100, 116, 139))
                self.screen.blit(q_surf, q_surf.get_rect(center=(emblem_cx, emblem_cy)))
            elif not unlocked:
                pygame.draw.circle(self.screen, (30, 41, 59), (emblem_cx, emblem_cy), emblem_r)
                pygame.draw.circle(self.screen, (71, 85, 105), (emblem_cx, emblem_cy), emblem_r, 1)
                # Native vector padlock icon
                pygame.draw.arc(self.screen, (148, 163, 184), pygame.Rect(emblem_cx - 6, emblem_cy - 12, 12, 12), 0, math.pi, 2)
                pygame.draw.line(self.screen, (148, 163, 184), (emblem_cx - 6, emblem_cy - 6), (emblem_cx - 6, emblem_cy - 2), 2)
                pygame.draw.line(self.screen, (148, 163, 184), (emblem_cx + 6, emblem_cy - 6), (emblem_cx + 6, emblem_cy - 2), 2)
                pygame.draw.rect(self.screen, (148, 163, 184), (emblem_cx - 8, emblem_cy - 2, 16, 12), border_radius=3)
                pygame.draw.circle(self.screen, (30, 41, 59), (emblem_cx, emblem_cy + 3), 2)
                pygame.draw.line(self.screen, (30, 41, 59), (emblem_cx, emblem_cy + 3), (emblem_cx, emblem_cy + 7), 2)
            elif completed:
                pygame.draw.circle(self.screen, (20, 83, 45), (emblem_cx, emblem_cy), emblem_r)
                pygame.draw.circle(self.screen, (74, 222, 128), (emblem_cx, emblem_cy), emblem_r, 2)
                draw_vector_star(self.screen, emblem_cx, emblem_cy, radius=12, color=(255, 215, 0), outline_color=(254, 240, 138))
            else:
                pygame.draw.circle(self.screen, (30, 58, 138), (emblem_cx, emblem_cy), emblem_r)
                pygame.draw.circle(self.screen, (251, 191, 36), (emblem_cx, emblem_cy), emblem_r, 2)
                draw_vector_arrow(self.screen, emblem_cx - 1, emblem_cy, size=13, direction="right", color=(251, 191, 36), line_width=3)

            # Assessment Title
            st_col = (255, 255, 255) if (unlocked and available) else (148, 163, 184)
            st_font = fit_font("Comic Sans MS", card["title"], card_w - 20, 18, min_size=13, bold=True, width=self.width, height=self.height)
            st_surf = st_font.render(card["title"], True, st_col)
            self.screen.blit(st_surf, st_surf.get_rect(center=(emblem_cx, cards_y + int(106 * s))))

            # Capacity / PTS Badge
            cap_col = (56, 189, 248) if (unlocked and available) else (71, 85, 105)
            card_q_cnt = card.get("q_count", 0)
            if not available:
                cap_text = "0 Questions • Not Uploaded"
            else:
                q_word = "Question" if card_q_cnt == 1 else "Questions"
                cap_text = f"{card_q_cnt} {q_word} • 100 PTS"
            cap_font = fit_font("Comic Sans MS", cap_text, card_w - 20, 12, min_size=10, width=self.width, height=self.height)
            cap_surf = cap_font.render(cap_text, True, cap_col)
            self.screen.blit(cap_surf, cap_surf.get_rect(center=(emblem_cx, cards_y + int(134 * s))))

            # Divider line
            divider_y = cards_y + int(152 * s)
            pygame.draw.line(self.screen, border_col, (c_x + 16, divider_y), (c_x + card_w - 16, divider_y), 1)

            # Middle Stats / Description Area
            row_step = int(26 * s)
            if not available:
                u_f = fit_font("Comic Sans MS", "Not yet uploaded in cloud", card_w - 22, 12, min_size=10, width=self.width, height=self.height)
                u_txt1 = u_f.render("Awaiting Questions", True, (148, 163, 184))
                u_txt2 = u_f.render("Not yet uploaded in cloud", True, (100, 116, 139))
                u_txt3 = u_f.render("by teacher yet", True, (100, 116, 139))
                self.screen.blit(u_txt1, u_txt1.get_rect(center=(emblem_cx, divider_y + row_step)))
                self.screen.blit(u_txt2, u_txt2.get_rect(center=(emblem_cx, divider_y + row_step * 2)))
                self.screen.blit(u_txt3, u_txt3.get_rect(center=(emblem_cx, divider_y + row_step * 3)))
            elif not unlocked:
                l_f = fit_font("Comic Sans MS", "Challenge Tier Locked", card_w - 22, 12, min_size=10, width=self.width, height=self.height)
                l_bf = fit_font("Comic Sans MS", f"Pass Assessment {s_num - 1}", card_w - 22, 13, min_size=11, bold=True, width=self.width, height=self.height)
                l_txt1 = l_f.render("Challenge Tier Locked", True, (148, 163, 184))
                l_txt2 = l_bf.render(f"Pass Assessment {s_num - 1}", True, (245, 158, 11))
                l_txt3 = l_f.render("to unlock this quest!", True, (148, 163, 184))
                self.screen.blit(l_txt1, l_txt1.get_rect(center=(emblem_cx, divider_y + row_step)))
                self.screen.blit(l_txt2, l_txt2.get_rect(center=(emblem_cx, divider_y + row_step * 2)))
                self.screen.blit(l_txt3, l_txt3.get_rect(center=(emblem_cx, divider_y + row_step * 3)))
            elif completed:
                s_f = fit_font("Comic Sans MS", f"Best Score: {score}/{tot}", card_w - 22, 13, min_size=11, bold=True, width=self.width, height=self.height)
                p_f = fit_font("Comic Sans MS", f"Accuracy: {pct:.0f}% ({points} PTS)", card_w - 22, 12, min_size=10, width=self.width, height=self.height)
                s_txt = s_f.render(f"Best Score: {score}/{tot}", True, (74, 222, 128))
                p_txt = p_f.render(f"Accuracy: {pct:.0f}% ({points} PTS)", True, (226, 232, 240))
                self.screen.blit(s_txt, s_txt.get_rect(center=(emblem_cx, divider_y + row_step)))
                self.screen.blit(p_txt, p_txt.get_rect(center=(emblem_cx, divider_y + row_step * 2)))

                # 3 Stars based on accuracy tier
                if pct >= 80.0:
                    star_count = 3
                elif pct >= 60.0:
                    star_count = 2
                else:
                    star_count = 1

                star_y = divider_y + row_step * 3 + int(4 * s)
                draw_vector_star(self.screen, emblem_cx - int(22 * s), star_y, radius=int(7 * s),
                                 color=(251, 191, 36) if star_count >= 2 else (51, 65, 85),
                                 outline_color=(254, 240, 138) if star_count >= 2 else (71, 85, 105))
                draw_vector_star(self.screen, emblem_cx, star_y, radius=int(9 * s),
                                 color=(251, 191, 36) if star_count >= 1 else (51, 65, 85),
                                 outline_color=(255, 255, 255) if star_count >= 1 else (71, 85, 105))
                draw_vector_star(self.screen, emblem_cx + int(22 * s), star_y, radius=int(7 * s),
                                 color=(251, 191, 36) if star_count >= 3 else (51, 65, 85),
                                 outline_color=(254, 240, 138) if star_count >= 3 else (71, 85, 105))
            else:
                r_f = fit_font("Comic Sans MS", f"{card_q_cnt} Interactive Problems", card_w - 22, 12, min_size=10, width=self.width, height=self.height)
                r_bf = fit_font("Comic Sans MS", "Earn Up to 100 PTS ★", card_w - 22, 13, min_size=11, bold=True, width=self.width, height=self.height)
                r_txt1 = r_f.render("Grade 2 Math Quest", True, (226, 232, 240))
                r_txt2 = r_f.render(f"{card_q_cnt} Interactive Problems", True, (148, 163, 184))
                r_txt3 = r_bf.render("Earn Up to 100 PTS ★", True, (251, 191, 36))
                self.screen.blit(r_txt1, r_txt1.get_rect(center=(emblem_cx, divider_y + row_step)))
                self.screen.blit(r_txt2, r_txt2.get_rect(center=(emblem_cx, divider_y + row_step * 2)))
                self.screen.blit(r_txt3, r_txt3.get_rect(center=(emblem_cx, divider_y + row_step * 3)))

            # Card Button at bottom
            btn_h = int(42 * s)
            btn_rect = pygame.Rect(c_x + 14, cards_y + card_h - btn_h - int(10 * s), card_w - 28, btn_h)
            card["btn_rect"] = btn_rect
            if not available:
                pygame.draw.rect(self.screen, (30, 41, 59), btn_rect, border_radius=10)
                pygame.draw.rect(self.screen, (51, 65, 85), btn_rect, 1, border_radius=10)
                btn_txt = self.modal_btn_font.render("UNASSIGNED 🔒", True, (100, 116, 139))
            elif not unlocked:
                pygame.draw.rect(self.screen, (30, 41, 59), btn_rect, border_radius=10)
                pygame.draw.rect(self.screen, (71, 85, 105), btn_rect, 1, border_radius=10)
                btn_txt = self.modal_btn_font.render("LOCKED 🔒", True, (100, 116, 139))
            elif completed:
                btn_bg = (34, 197, 94) if is_hov else (22, 101, 52)
                btn_bdr = (255, 255, 255) if is_hov else (74, 222, 128)
                pygame.draw.rect(self.screen, btn_bg, btn_rect, border_radius=10)
                pygame.draw.rect(self.screen, btn_bdr, btn_rect, 2 if is_hov else 1, border_radius=10)
                btn_top = pygame.Rect(btn_rect.x + 2, btn_rect.y + 2, btn_rect.width - 4, btn_rect.height // 2)
                pygame.draw.rect(self.screen, (74, 222, 128) if is_hov else (34, 197, 94), btn_top, border_top_left_radius=8, border_top_right_radius=8)
                btn_txt = self.modal_btn_font.render("REPLAY QUEST ↺", True, (255, 255, 255))
            else:
                btn_bg = (245, 158, 11) if is_hov else (217, 119, 6)
                btn_bdr = (255, 255, 255) if is_hov else (251, 191, 36)
                pygame.draw.rect(self.screen, btn_bg, btn_rect, border_radius=10)
                pygame.draw.rect(self.screen, btn_bdr, btn_rect, 2 if is_hov else 1, border_radius=10)
                btn_top = pygame.Rect(btn_rect.x + 2, btn_rect.y + 2, btn_rect.width - 4, btn_rect.height // 2)
                pygame.draw.rect(self.screen, (251, 191, 36) if is_hov else (245, 158, 11), btn_top, border_top_left_radius=8, border_top_right_radius=8)
                btn_txt = self.modal_btn_font.render("START QUEST ▶", True, (15, 23, 42))

            self.screen.blit(btn_txt, btn_txt.get_rect(center=btn_rect.center))

            # Fist Gesture Charging Progress Meter on Button
            if is_hov and is_fist_charging and hold_pct > 0.05:
                bar_w = int((btn_rect.width - 8) * hold_pct)
                bar_rect = pygame.Rect(btn_rect.x + 4, btn_rect.bottom - 5, bar_w, 3)
                pygame.draw.rect(self.screen, (253, 224, 71), bar_rect, border_radius=2)

        # 5. Bottom Action Bar: Back to Plaza button & Keyboard hints
        back_w, back_h = int(260 * s), int(44 * s)
        back_y = modal_y + modal_h - back_h - int(12 * s)
        self._summ_modal_back_rect = pygame.Rect(modal_x + (modal_w - back_w) // 2, back_y, back_w, back_h)
        back_hov = cursor_active and self._summ_modal_back_rect.collidepoint(self.cursor_pos)
        back_bg = (71, 85, 105) if back_hov else (51, 65, 85)
        back_bdr = (255, 255, 255) if back_hov else (148, 163, 184)
        pygame.draw.rect(self.screen, back_bg, self._summ_modal_back_rect, border_radius=12)
        pygame.draw.rect(self.screen, back_bdr, self._summ_modal_back_rect, 2 if back_hov else 1, border_radius=12)
        b_surf = self.modal_btn_font.render("✕ BACK TO PLAZA", True, (255, 255, 255))
        self.screen.blit(b_surf, b_surf.get_rect(center=self._summ_modal_back_rect.center))

        if back_hov and is_fist_charging and hold_pct > 0.05:
            bar_w = int((self._summ_modal_back_rect.width - 8) * hold_pct)
            bar_rect = pygame.Rect(self._summ_modal_back_rect.x + 4, self._summ_modal_back_rect.bottom - 5, bar_w, 3)
            pygame.draw.rect(self.screen, (253, 224, 71), bar_rect, border_radius=2)

        # Left & Right non-overlapping navigation hints
        hint_left = self.modal_card_info_font.render("[1 - 4] Quick-Start Quest", True, (148, 163, 184))
        self.screen.blit(hint_left, (modal_x + 24, back_y + (back_h - hint_left.get_height()) // 2))

        hint_right = self.modal_card_info_font.render("[ESC] Close  •  Click outside to dismiss", True, (148, 163, 184))
        self.screen.blit(hint_right, hint_right.get_rect(right=modal_x + modal_w - 24, centery=back_y + back_h // 2))

    # ============================================================
    # CHECK PORTAL TELEPORT - Load Quarter1, Quarter2, Quarter3, or Quarter4
    # ============================================================
    def check_portal_teleport_on_hold(self):
        current_portal = None
        for portal in self.portals:
            if portal.contains_position(self.player_x, self.player_y):
                current_portal = portal
                break

        if current_portal and self.fist_closed and self.teleport_cooldown <= 0:
            # Check if it's a left portal (goes to Term 1)
            if current_portal.direction == 'left':
                if self.oldman_dialogue_state == 0 and not self.is_quarter_completed('quarter1') and not getattr(self, 'barriers_lifted', False):
                    print("[LOCKED] Term 1 Portal Locked! Talk to the Old Man first.")
                    self.locked_portal_banner_msg = "Talk to the Old Man first to unlock Term 1!"
                    self.locked_portal_banner_timer = 2.5
                    return False
                self.open_summative_modal(1)
                return True
            # Check if it's an up portal (goes to Term 2)
            elif current_portal.direction == 'up':
                if not self.is_quarter_unlocked('quarter2'):
                    print("[LOCKED] Term 2 Locked! Complete all available Term 1 assessments first.")
                    self.locked_portal_banner_msg = "Complete all available Term 1 assessments to unlock Term 2!"
                    self.locked_portal_banner_timer = 2.5
                    return False
                if self.knight_dialogue_state == 0 and not self.is_quarter_completed('quarter2') and not getattr(self, 'barriers_lifted', False):
                    print("[LOCKED] Term 2 Portal Locked! Talk to the Knight first.")
                    self.locked_portal_banner_msg = "Talk to the Knight first to unlock Term 2!"
                    self.locked_portal_banner_timer = 2.5
                    return False
                self.open_summative_modal(2)
                return True
            # Check if it's a right portal (goes to Term 3)
            elif current_portal.direction == 'right':
                if not self.is_quarter_unlocked('quarter3'):
                    print("[LOCKED] Term 3 Locked! Complete all available Term 2 assessments first.")
                    self.locked_portal_banner_msg = "Complete all available Term 2 assessments to unlock Term 3!"
                    self.locked_portal_banner_timer = 2.5
                    return False
                if self.skeleton_dialogue_state == 0 and not self.is_quarter_completed('quarter3') and not getattr(self, 'barriers_lifted', False):
                    print("[LOCKED] Term 3 Portal Locked! Talk to the Skeleton first.")
                    self.locked_portal_banner_msg = "Talk to the Skeleton first to unlock Term 3!"
                    self.locked_portal_banner_timer = 2.5
                    return False
                self.open_summative_modal(3)
                return True
            # Check if it's a down portal (goes to Remedial Stage) - Disabled
            elif current_portal.direction == 'down':
                self.locked_portal_banner_msg = "The Remedial Stage is currently closed."
                self.locked_portal_banner_timer = 2.5
                return False
            # Regular portal teleport (to another portal on same map)
            other_portals = [p for p in self.portals if p != current_portal]
            if other_portals:
                target_portal = other_portals[0]
                self.player_x = target_portal.get_center_x() - TILE_SIZE // 2
                self.player_y = target_portal.get_center_y() - TILE_SIZE // 2
                self.teleport_cooldown = self.TELEPORT_COOLDOWN_TIME
                return True
        return False

    # ============================================================
    # NEW METHOD - Switch to new map (kept for compatibility)
    # ============================================================
    def _switch_to_new_map(self):
        """Switch to a newly loaded map"""
        # Update map data
        self.game_map = self.map_loader.game_map
        self.ROWS = self.map_loader.rows
        self.COLS = self.map_loader.cols
        self.MAP_WIDTH = self.COLS * TILE_SIZE
        self.MAP_HEIGHT = self.ROWS * TILE_SIZE
        self.render_map = self.map_loader.replace_npc_markers_with_walkable_tiles()
        self.npc_positions_data = self.map_loader.npc_positions

        # Spawn player at new start position
        if self.map_loader.player_start:
            start_x, start_y = self.map_loader.player_start
            self.player_x = start_x * TILE_SIZE
            self.player_y = start_y * TILE_SIZE
            print(f"Player teleported to: ({start_x}, {start_y})")
        else:
            # Fallback: find P in map
            for y, row in enumerate(self.game_map):
                for x, c in enumerate(row):
                    if c == "P":
                        self.player_x = x * TILE_SIZE
                        self.player_y = y * TILE_SIZE
                        break
                if self.player_x != 0:
                    break

        # Reset and reload portals
        self.portals = []
        self.load_static_portals()

        # Re-initialize NPC positions
        self._init_npc_positions()

        # Center camera directly on player without sliding
        self.lol_camera.snap_to(self.player_x, self.player_y, TILE_SIZE, self.MAP_WIDTH, self.MAP_HEIGHT)
        self.camera_x = self.lol_camera.camera_x
        self.camera_y = self.lol_camera.camera_y

        # Re-bake Tactical Radar Mini-Map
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
            margin_y=105,
        )

        print(f"[OK] Switched to new map: {self.map_loader.current_map_name}")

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

    def return_to_main_menu(self):
        """Saves student progress and returns to the Main Menu."""
        if hasattr(self.main_menu, 'audio_manager') and self.main_menu.audio_manager:
            self.main_menu.audio_manager.play_sfx("click")
        if self.main_menu:
            from db.save_system import save_student_progress
            self.main_menu.current_screen = "menu"
            save_student_progress(self.main_menu)
            self.main_menu.stage_select = None
            self.cleanup()
            if hasattr(self.main_menu, 'setup_buttons'):
                self.main_menu.setup_buttons()
        return "back"

    # ============================================================
    # UPDATE GESTURE (called from main_menu)
    # ============================================================
    def update_gesture(self, cursor_pos, fist_start_time, CLICK_HOLD_TIME, current_gesture, peace_start_time=0):
        """Update gesture data from main menu"""
        self.cursor_pos = cursor_pos
        self.fist_start_time = fist_start_time
        self.peace_start_time = peace_start_time
        self.CLICK_HOLD_TIME = CLICK_HOLD_TIME
        self.current_gesture = current_gesture

        # Check if hand is detected (not NO HAND)
        self.hand_detected = current_gesture != "NO HAND"

        # Check if fist is closed (fist_start_time > 0 means fist is being held)
        self.fist_closed = fist_start_time > 0

        # Standalone or direct gesture trigger for peace sign return to menu
        if current_gesture == "PEACE" and peace_start_time > 0:
            if (time.time() - peace_start_time) >= CLICK_HOLD_TIME:
                return self.return_to_main_menu()

    # ============================================================
    # ADVANCE DIALOGUE / SKIP CUTSCENE
    # ============================================================
    def advance_dialogue(self):
        """Advances active NPC dialogue. If dialogue finishes, triggers NPC move & player follow.
        If player is already following, calling advance immediately enters the portal."""
        if getattr(self, 'portal_transition_active', False):
            return True

        if self.player_following_target:
            # Skip follow cutscene and enter immediately
            target = self.player_following_target
            self.player_following_target = None
            if target == 'oldman':
                self.open_summative_modal(1)
            elif target == 'knight':
                self.open_summative_modal(2)
            elif target == 'skeleton':
                self.open_summative_modal(3)
            elif target == 'bromen':
                self.enter_quarter("quarter4")
            return True

        # Check if active dialogue line is still typing: fast forward on first press
        active_line_len = None
        if self.oldman_dialogue_state == 1 and self.oldman_dialogue_index < len(self.dialogue_lines):
            active_line_len = len(self.dialogue_lines[self.oldman_dialogue_index][1])
        elif self.skeleton_dialogue_state == 1 and self.skeleton_dialogue_index < len(self.skeleton_dialogue_lines):
            active_line_len = len(self.skeleton_dialogue_lines[self.skeleton_dialogue_index][1])
        elif self.knight_dialogue_state == 1 and self.knight_dialogue_index < len(self.knight_dialogue_lines):
            active_line_len = len(self.knight_dialogue_lines[self.knight_dialogue_index][1])
        elif self.bromen_dialogue_state == 1 and self.bromen_dialogue_index < len(self.bromen_dialogue_lines):
            active_line_len = len(self.bromen_dialogue_lines[self.bromen_dialogue_index][1])
        elif self.interactable_dialogue_state == 1 and self.active_interactable:
            lines = self.active_interactable.get("dialogue", [])
            if self.interactable_dialogue_index < len(lines):
                active_line_len = len(lines[self.interactable_dialogue_index][1])

        if active_line_len is not None and self.dialogue_char_index < active_line_len:
            self.dialogue_char_index = float(active_line_len)
            return True

        # Text is fully typed: reset typewriter and advance to next line or action
        self.dialogue_char_index = 0.0
        self.dialogue_sound_timer = 0.0
        self.dialogue_active_key = None

        if self.oldman_dialogue_state == 1:
            self.oldman_dialogue_index += 1
            if self.oldman_dialogue_index >= len(self.dialogue_lines):
                if getattr(self, 'all_quarters_completed', False) or self.is_quarter_completed('quarter1'):
                    self.oldman_dialogue_state = 4
                    self.oldman_dialogue_index = 0
                    print("[Old Man] Speech complete! Old Man remains at hub.")
                else:
                    self.oldman_dialogue_state = 2
                    self.player_following_target = 'oldman'
                    self.player_block_timer = 0
                    if 'O' in self.npc_positions_data:
                        self.npc_positions_data['O'] = []
                    print("[Old Man] Dialog complete! Old Man starts moving left and player follows.")
                    self.save_ss_state()
                    from db.save_system import save_student_progress
                    save_student_progress(self.main_menu)
            return True

        if self.skeleton_dialogue_state == 1:
            self.skeleton_dialogue_index += 1
            if self.skeleton_dialogue_index >= len(self.skeleton_dialogue_lines):
                if self.is_quarter_completed('quarter3'):
                    self.skeleton_dialogue_state = 4
                    self.skeleton_dialogue_index = 0
                    print("[Skeleton] Dialogue complete! Quarter 3 is already completed.")
                else:
                    self.skeleton_dialogue_state = 2
                    self.player_following_target = 'skeleton'
                    self.player_block_timer = 0
                    if 'S' in self.npc_positions_data:
                        self.npc_positions_data['S'] = []
                    print("[Skeleton] Dialog complete! Skeleton starts moving right to portal and player follows.")
                    self.save_ss_state()
                    from db.save_system import save_student_progress
                    save_student_progress(self.main_menu)
            return True

        if self.knight_dialogue_state == 1:
            self.knight_dialogue_index += 1
            if self.knight_dialogue_index >= len(self.knight_dialogue_lines):
                if self.is_quarter_completed('quarter2'):
                    self.knight_dialogue_state = 4
                    self.knight_dialogue_index = 0
                    print("[Knight] Dialogue complete! Quarter 2 is already completed.")
                else:
                    self.knight_dialogue_state = 2
                    self.player_following_target = 'knight'
                    self.player_block_timer = 0
                    if 'K' in self.npc_positions_data:
                        self.npc_positions_data['K'] = []
                    if '1' in self.npc_positions_data:
                        self.npc_positions_data['1'] = []
                    print("[Knight] Dialog complete! Knight starts moving down to portal and player follows.")
                    self.save_ss_state()
                    from db.save_system import save_student_progress
                    save_student_progress(self.main_menu)
            return True

        if self.bromen_dialogue_state == 1:
            self.bromen_dialogue_index += 1
            if self.bromen_dialogue_index >= len(self.bromen_dialogue_lines):
                if self.is_quarter_completed('quarter4'):
                    self.bromen_dialogue_state = 4
                    self.bromen_dialogue_index = 0
                    print("[Bromen] Dialogue complete! Quarter 4 is already completed.")
                else:
                    self.bromen_dialogue_state = 2
                    self.player_following_target = 'bromen'
                    self.player_block_timer = 0
                    if 'B' in self.npc_positions_data:
                        self.npc_positions_data['B'] = []
                    print("* Dialogue complete! Bromen starts moving north to portal and player follows.")
                    self.save_ss_state()
                    from db.save_system import save_student_progress
                    save_student_progress(self.main_menu)
            return True

        if self.interactable_dialogue_state == 1 and self.active_interactable:
            self.interactable_dialogue_index += 1
            lines = self.active_interactable.get("dialogue", [])
            if self.interactable_dialogue_index >= len(lines):
                finished_id = self.active_interactable.get("id")
                self.interactable_dialogue_state = 0
                self.active_interactable = None
                self.interactable_standoff = finished_id
                self.teleport_cooldown = 1.0
            return True

        return False

    # ============================================================
    # TRIGGER CLICK (called from main_menu)
    # ============================================================
    def trigger_click(self, pos=None):
        if pos is None:
            pos = self.cursor_pos
        if getattr(self, 'portal_transition_active', False):
            return

        # Check Summative modal interaction
        if getattr(self, 'summative_modal_active', False):
            self.handle_summative_modal_click(pos)
            return

        # Check Grand Finale modal interaction BEFORE underlying HUD/Back/Minimap buttons
        if self.grand_finale_active:
            card_w, card_h = 760, 520
            card_x = (self.width - card_w) // 2
            card_y = (self.height - card_h) // 2
            btn_rect = pygame.Rect(card_x + (card_w - 320) // 2, card_y + 445, 320, 50)
            if btn_rect.collidepoint(pos):
                self.grand_finale_active = False
                self.grand_finale_dismissed = True
                if hasattr(self.main_menu, 'audio_manager') and self.main_menu.audio_manager:
                    self.main_menu.audio_manager.play_sfx("click")
            return

        # 0. Back button to Menu
        if hasattr(self, 'back_button') and self.back_button.collidepoint(pos):
            return self.return_to_main_menu()

        # Mini-map widget click / fist toggle
        if hasattr(self, 'minimap') and self.minimap.handle_click(pos):
            if hasattr(self.main_menu, 'audio_manager') and self.main_menu.audio_manager:
                self.main_menu.audio_manager.play_sfx("click")
            return "minimap_toggle"

        from db.save_system import is_game_completed
        if is_game_completed(getattr(self.main_menu, 'student_id', None)):
            finale_btn_rect = pygame.Rect(self.width - 180, 12, 160, 42)
            if finale_btn_rect.collidepoint(pos):
                self.grand_finale_active = True
                if hasattr(self.main_menu, 'audio_manager') and self.main_menu.audio_manager:
                    self.main_menu.audio_manager.play_sfx("victory_fanfare")
                return

        # Advance active dialogue or skip cutscene
        if self.advance_dialogue():
            return

        # Trigger interaction if clicking nearby interactable object (and not standing off from just finishing)
        if self.nearby_interactable and self.interactable_dialogue_state == 0 and (getattr(self, 'interactable_standoff', None) != self.nearby_interactable.get("id")):
            obj = self.nearby_interactable
            screen_ox = (obj["world_x"] - self.camera_x + obj["width"] / 2) * ZOOM
            screen_oy = (obj["world_y"] - self.camera_y + obj["height"] / 2) * ZOOM
            if math.hypot(pos[0] - screen_ox, pos[1] - screen_oy) < 70 * ZOOM:
                self.trigger_interactable(obj)
                return

        # 1. Click interaction for Sanctuary NPCs
        # Old Man NPC
        if self.npc_oldman_found and self.oldman_dialogue_state in (0, 4):
            om_sx = (self.npc_oldman_x - self.camera_x + TILE_SIZE // 2) * ZOOM
            om_sy = (self.npc_oldman_y - self.camera_y + TILE_SIZE // 2) * ZOOM
            if math.hypot(pos[0] - om_sx, pos[1] - om_sy) < 50 * ZOOM:
                dist = math.hypot(self.player_x - self.npc_oldman_x, self.player_y - self.npc_oldman_y)
                if dist < TILE_SIZE * 3.5:
                    self.oldman_dialogue_state = 1
                    self.oldman_dialogue_index = 0
                    if hasattr(self.main_menu, 'audio_manager') and self.main_menu.audio_manager:
                        self.main_menu.audio_manager.play_sfx("dialogue_blip")
                else:
                    self.click_dest = (self.npc_oldman_x + TILE_SIZE, self.npc_oldman_y)
                return

        # Bromen NPC
        if self.npc_bromen_found and self.bromen_dialogue_state in (0, 4):
            bro_sx = (self.npc_bromen_x - self.camera_x + TILE_SIZE // 2) * ZOOM
            bro_sy = (self.npc_bromen_y - self.camera_y + TILE_SIZE // 2) * ZOOM
            if math.hypot(pos[0] - bro_sx, pos[1] - bro_sy) < 50 * ZOOM:
                dist = math.hypot(self.player_x - self.npc_bromen_x, self.player_y - self.npc_bromen_y)
                if dist < TILE_SIZE * 3.5:
                    if not self.is_quarter_unlocked('quarter4'):
                        self.locked_portal_banner_msg = "The Remedial Stage is currently closed."
                        self.locked_portal_banner_timer = 2.0
                    else:
                        self.bromen_dialogue_state = 1
                        self.bromen_dialogue_index = 0
                        if hasattr(self.main_menu, 'audio_manager') and self.main_menu.audio_manager:
                            self.main_menu.audio_manager.play_sfx("dialogue_blip")
                else:
                    self.click_dest = (self.npc_bromen_x, self.npc_bromen_y + TILE_SIZE)
                return

        # Skeleton NPC
        if self.npc_skeleton_found and self.skeleton_dialogue_state in (0, 4):
            sk_sx = (self.npc_skeleton_x - self.camera_x + TILE_SIZE // 2) * ZOOM
            sk_sy = (self.npc_skeleton_y - self.camera_y + TILE_SIZE // 2) * ZOOM
            if math.hypot(pos[0] - sk_sx, pos[1] - sk_sy) < 50 * ZOOM:
                dist = math.hypot(self.player_x - self.npc_skeleton_x, self.player_y - self.npc_skeleton_y)
                if dist < TILE_SIZE * 3.5:
                    if not self.is_quarter_unlocked('quarter3'):
                        self.locked_portal_banner_msg = "Complete Quarter 2 to unlock Quarter 3!"
                        self.locked_portal_banner_timer = 2.0
                    else:
                        self.skeleton_dialogue_state = 1
                        self.skeleton_dialogue_index = 0
                        if hasattr(self.main_menu, 'audio_manager') and self.main_menu.audio_manager:
                            self.main_menu.audio_manager.play_sfx("dialogue_blip")
                else:
                    self.click_dest = (self.npc_skeleton_x - TILE_SIZE, self.npc_skeleton_y)
                return

        # Knight NPC
        if self.npc_knight_found and self.knight_dialogue_state in (0, 4):
            kn_sx = (self.npc_knight_x - self.camera_x + TILE_SIZE // 2) * ZOOM
            kn_sy = (self.npc_knight_y - self.camera_y + TILE_SIZE // 2) * ZOOM
            if math.hypot(pos[0] - kn_sx, pos[1] - kn_sy) < 50 * ZOOM:
                dist = math.hypot(self.player_x - self.npc_knight_x, self.player_y - self.npc_knight_y)
                if dist < TILE_SIZE * 3.5:
                    if not self.is_quarter_unlocked('quarter2'):
                        self.locked_portal_banner_msg = "Complete Quarter 1 to unlock Quarter 2!"
                        self.locked_portal_banner_msg = "Complete all available Term 1 assessments to unlock Term 2!"
                        self.locked_portal_banner_timer = 2.0
                    else:
                        self.knight_dialogue_state = 1
                        self.knight_dialogue_index = 0
                        if hasattr(self.main_menu, 'audio_manager') and self.main_menu.audio_manager:
                            self.main_menu.audio_manager.play_sfx("dialogue_blip")
                else:
                    self.click_dest = (self.npc_knight_x, self.npc_knight_y - TILE_SIZE)
                return

        # 2. Check clicking on or standing on Portals
        clicked_portal = None
        for portal in self.portals:
            p_sx = (portal.get_world_x() - self.camera_x) * ZOOM
            p_sy = (portal.get_world_y() - self.camera_y) * ZOOM
            p_sw = int(portal.get_width_pixels() * ZOOM)
            p_sh = int(portal.get_height_pixels() * ZOOM)
            p_rect = pygame.Rect(p_sx - 20, p_sy - 20, p_sw + 40, p_sh + 40)
            if p_rect.collidepoint(pos) or portal.contains_position(self.player_x, self.player_y):
                clicked_portal = portal
                break
        
        if clicked_portal and self.teleport_cooldown <= 0:
            if clicked_portal.direction == 'left':
                if self.oldman_dialogue_state == 0 and not self.is_quarter_completed('quarter1') and not getattr(self, 'barriers_lifted', False):
                    self.locked_portal_banner_msg = "Talk to the Old Man first to unlock Term 1!"
                    self.locked_portal_banner_timer = 2.0
                    if self.npc_oldman_found:
                        self.click_dest = (self.npc_oldman_x + TILE_SIZE, self.npc_oldman_y)
                else:
                    self.open_summative_modal(1)
                return
            elif clicked_portal.direction == 'up':
                if not self.is_quarter_unlocked('quarter2'):
                    self.locked_portal_banner_msg = "Complete all available Term 1 assessments to unlock Term 2!"
                    self.locked_portal_banner_timer = 2.0
                elif self.knight_dialogue_state == 0 and not self.is_quarter_completed('quarter2') and not getattr(self, 'barriers_lifted', False):
                    self.locked_portal_banner_msg = "Talk to the Knight first to unlock Term 2!"
                    self.locked_portal_banner_timer = 2.0
                    if self.npc_knight_found:
                        self.click_dest = (self.npc_knight_x, self.npc_knight_y - TILE_SIZE)
                else:
                    self.open_summative_modal(2)
                return
            elif clicked_portal.direction == 'right':
                if not self.is_quarter_unlocked('quarter3'):
                    self.locked_portal_banner_msg = "Complete all available Term 2 assessments to unlock Term 3!"
                    self.locked_portal_banner_timer = 2.0
                elif self.skeleton_dialogue_state == 0 and not self.is_quarter_completed('quarter3') and not getattr(self, 'barriers_lifted', False):
                    self.locked_portal_banner_msg = "Talk to the Skeleton first to unlock Term 3!"
                    self.locked_portal_banner_timer = 2.0
                    if self.npc_skeleton_found:
                        self.click_dest = (self.npc_skeleton_x - TILE_SIZE, self.npc_skeleton_y)
                else:
                    self.open_summative_modal(3)
                return
            elif clicked_portal.direction == 'down':
                self.locked_portal_banner_msg = "The Remedial Stage is currently closed."
                self.locked_portal_banner_timer = 2.0
                return

        # 3. Click-to-Move navigation on map ground
        world_x = pos[0] / ZOOM + self.camera_x
        world_y = pos[1] / ZOOM + self.camera_y
        col = int(world_x // TILE_SIZE)
        row = int(world_y // TILE_SIZE)
        if 0 <= row < self.ROWS and 0 <= col < self.COLS:
            self.click_dest = (world_x, world_y)

    # ============================================================
    # UPDATE
    # ============================================================
    def update(self, dt=None):
        if dt is None:
            dt = min(0.05, max(0.001, self.clock.tick() / 1000.0))
        self.frame_counter += 1

        # Check Portal Warp Screen Transition (3-second black LOADING screen)
        if self.portal_transition_active:
            self.portal_transition_timer += dt
            self._update_portal_transition(dt)
            if self.portal_transition_timer >= self.portal_transition_duration and (getattr(self, 'portal_loading_done', False) or self.portal_transition_timer >= 5.0):
                self._finish_portal_transition()
            return

        # Check Summative Selection Modal
        if getattr(self, 'summative_modal_active', False):
            if self.summative_modal_cooldown > 0:
                self.summative_modal_cooldown = max(0.0, self.summative_modal_cooldown - dt)
            elif self.hand_detected and self.current_gesture in ("FIST", "CLOSED_FIST") and self.fist_start_time > 0:
                if (time.time() - self.fist_start_time) >= self.CLICK_HOLD_TIME:
                    self.handle_summative_modal_click(self.cursor_pos)
                    self.summative_modal_cooldown = 0.3
            return

        # Update Grand Finale Confetti & Fanfare (pause world movement/portals while active)
        if self.grand_finale_active:
            if not self.grand_finale_fanfare_played:
                self.grand_finale_fanfare_played = True
                mgr = getattr(self.main_menu, 'audio_manager', None)
                if mgr is not None:
                    try:
                        mgr.play_sfx("victory_fanfare")
                    except Exception:
                        pass
            if len(self.confetti_particles) < 60:
                self.confetti_particles.append({
                    "x": random.randint(0, self.width),
                    "y": random.randint(-40, 0),
                    "vx": random.uniform(-1.5, 1.5),
                    "vy": random.uniform(2.0, 5.0),
                    "color": random.choice([(255, 215, 0), (59, 130, 246), (34, 197, 94), (239, 68, 68), (168, 85, 247), (236, 72, 153)]),
                    "size": random.randint(4, 8)
                })
            for p in self.confetti_particles:
                p["x"] += p["vx"]
                p["y"] += p["vy"]
                if p["y"] > self.height:
                    p["y"] = random.randint(-20, 0)
                    p["x"] = random.randint(0, self.width)
            return

        # Update Area Title animation elapsed time
        if self.title_active:
            self.title_elapsed += dt
            if self.title_elapsed >= self.title_duration:
                self.title_active = False

        # Update Pathfinder Visual Guide Trail
        if hasattr(self, 'path_guide'):
            self.path_guide.update(dt)

        # Update Dust Particle System
        if hasattr(self, 'dust_particles'):
            self.dust_particles.update(dt)

        # Update cooldowns
        if self.teleport_cooldown > 0:
            self.teleport_cooldown -= dt

        # Update block timer
        if self.player_block_timer > 0:
            self.player_block_timer = max(0.0, self.player_block_timer - dt)

        # Update locked portal banner timer
        if self.locked_portal_banner_timer > 0:
            self.locked_portal_banner_timer = max(0.0, self.locked_portal_banner_timer - dt)

        # Update Typewriter Dialogue
        active_dialogue_text = None
        current_dialogue_key = None
        if self.oldman_dialogue_state == 1 and self.oldman_dialogue_index < len(self.dialogue_lines):
            active_dialogue_text = self.dialogue_lines[self.oldman_dialogue_index][1]
            current_dialogue_key = ('oldman', self.oldman_dialogue_index)
        elif self.skeleton_dialogue_state == 1 and self.skeleton_dialogue_index < len(self.skeleton_dialogue_lines):
            active_dialogue_text = self.skeleton_dialogue_lines[self.skeleton_dialogue_index][1]
            current_dialogue_key = ('skeleton', self.skeleton_dialogue_index)
        elif self.knight_dialogue_state == 1 and self.knight_dialogue_index < len(self.knight_dialogue_lines):
            active_dialogue_text = self.knight_dialogue_lines[self.knight_dialogue_index][1]
            current_dialogue_key = ('knight', self.knight_dialogue_index)
        elif self.bromen_dialogue_state == 1 and self.bromen_dialogue_index < len(self.bromen_dialogue_lines):
            active_dialogue_text = self.bromen_dialogue_lines[self.bromen_dialogue_index][1]
            current_dialogue_key = ('bromen', self.bromen_dialogue_index)
        elif self.interactable_dialogue_state == 1 and self.active_interactable:
            lines = self.active_interactable.get("dialogue", [])
            if self.interactable_dialogue_index < len(lines):
                active_dialogue_text = lines[self.interactable_dialogue_index][1]
                current_dialogue_key = (self.active_interactable["id"], self.interactable_dialogue_index)

        if current_dialogue_key != self.dialogue_active_key:
            self.dialogue_active_key = current_dialogue_key
            self.dialogue_char_index = 0.0
            self.dialogue_sound_timer = 0.0
            self.dialogue_auto_advance_timer = 0.0

        if active_dialogue_text:
            text_len = len(active_dialogue_text)
            if self.dialogue_char_index < text_len:
                prev_char_int = int(self.dialogue_char_index)
                self.dialogue_char_index = min(float(text_len), self.dialogue_char_index + self.dialogue_typing_speed * dt)
                new_char_int = int(self.dialogue_char_index)
                self.dialogue_sound_timer += dt
                if new_char_int > prev_char_int and self.dialogue_sound_timer >= 0.045:
                    self.dialogue_sound_timer = 0.0
                    char_just_typed = active_dialogue_text[min(new_char_int - 1, text_len - 1)]
                    if char_just_typed not in (' ', '\t', '\n'):
                        if hasattr(self.main_menu, 'audio_manager'):
                            self.main_menu.audio_manager.play_sfx("dialogue_blip")
                self.dialogue_auto_advance_timer = 0.0
            else:
                # Text is fully displayed: count auto-advance timer for seamless continuous dialogue
                self.dialogue_auto_advance_timer += dt
                # Dynamic reading delay proportional to sentence length (min 2.4s, max 3.8s)
                reading_delay = max(2.4, min(3.8, text_len * 0.042))
                if self.dialogue_auto_advance_timer >= reading_delay:
                    self.dialogue_auto_advance_timer = 0.0
                    self.advance_dialogue()
        else:
            self.dialogue_auto_advance_timer = 0.0

        # Update Bromen NPC idle animation
        if self.npc_bromen_sprites and self.npc_bromen_found and self.bromen_dialogue_state == 0:
            self.npc_bromen_anim_timer += 1
            if self.npc_bromen_anim_timer >= 14:
                self.npc_bromen_anim_timer = 0
                self.npc_bromen_anim_frame = (self.npc_bromen_anim_frame + 1) % len(self.npc_bromen_sprites)

        # Proximity interaction check for Bromen NPC
        if self.npc_bromen_found:
            player_center_x = self.player_x + TILE_SIZE // 2
            player_center_y = self.player_y + TILE_SIZE // 2
            bromen_center_x = self.npc_bromen_x + TILE_SIZE // 2
            bromen_center_y = self.npc_bromen_y + TILE_SIZE // 2
            dist = math.hypot(player_center_x - bromen_center_x, player_center_y - bromen_center_y)
            if self.is_quarter_completed('quarter4') and self.bromen_dialogue_state == 4:
                if dist >= TILE_SIZE * 3.5:
                    self.bromen_dialogue_state = 0

            if self.bromen_dialogue_state == 0:
                if dist < TILE_SIZE * 2.5:
                    if not self.is_quarter_unlocked('quarter4'):
                        if self.locked_portal_banner_timer <= 0:
                            self.locked_portal_banner_msg = "The Remedial Stage is currently closed."
                            self.locked_portal_banner_timer = 2.0
                    else:
                        self.bromen_dialogue_state = 1
                        self.bromen_dialogue_index = 0
                        
                        # Face each other
                        dx = self.npc_bromen_x - self.player_x
                        dy = self.npc_bromen_y - self.player_y
                        if abs(dx) > abs(dy):
                            self.player_dir = "left" if dx < 0 else "right"
                        else:
                            self.player_dir = "up" if dy < 0 else "down"

        # Update Bromen walking to north portal (y <= 0)
        if self.bromen_dialogue_state == 2:
            if self.npc_bromen_y > 0:
                self.npc_bromen_y -= 2
                self.npc_bromen_dir = "up"
                self.npc_bromen_anim_timer += 1
                if self.npc_bromen_anim_timer >= 15:
                    self.npc_bromen_anim_timer = 0
                    if self.npc_bromen_up_sprites:
                        self.npc_bromen_anim_frame = (self.npc_bromen_anim_frame + 1) % len(self.npc_bromen_up_sprites)
            else:
                self.npc_bromen_y = 0
                self.bromen_dialogue_state = 3
                self.npc_bromen_found = False
                
                # Remove NPC collision obstacle so player can pass
                if 'B' in self.npc_positions_data:
                    self.npc_positions_data['B'] = []
                
                # Update self.game_map so the player can walk through
                for r_idx, r_str in enumerate(self.game_map):
                    if 'B' in r_str:
                        self.game_map[r_idx] = r_str.replace('B', '8')
                        
                print("* Bromen reached north portal and disappeared from stage select!")


        # Proximity interaction check for Old Man NPC
        if self.npc_oldman_found:
            player_center_x = self.player_x + TILE_SIZE // 2
            player_center_y = self.player_y + TILE_SIZE // 2
            oldman_center_x = self.npc_oldman_x + TILE_SIZE // 2
            oldman_center_y = self.npc_oldman_y + TILE_SIZE // 2
            dist = math.hypot(player_center_x - oldman_center_x, player_center_y - oldman_center_y)
            if (getattr(self, 'all_quarters_completed', False) or self.is_quarter_completed('quarter1')) and self.oldman_dialogue_state == 4:
                if dist >= TILE_SIZE * 3.5:
                    self.oldman_dialogue_state = 0

            if self.oldman_dialogue_state == 0:
                if dist < TILE_SIZE * 2.5:
                    self.oldman_dialogue_state = 1
                    self.oldman_dialogue_index = 0
                    
                    # Face the Old Man
                    dx = self.npc_oldman_x - self.player_x
                    dy = self.npc_oldman_y - self.player_y
                    if abs(dx) > abs(dy):
                        self.player_dir = "left" if dx < 0 else "right"
                    else:
                        self.player_dir = "up" if dy < 0 else "down"
                        
                    # Face the Player
                    dx_om = self.player_x - self.npc_oldman_x
                    dy_om = self.player_y - self.npc_oldman_y
                    if abs(dx_om) > abs(dy_om):
                        self.npc_oldman_dir = "right" if dx_om > 0 else "left"
                    else:
                        self.npc_oldman_dir = "down" if dy_om > 0 else "up"
                else:
                    self.npc_oldman_dir = "down"

        # Update Old Man walking to left portal (x = 0)
        if self.oldman_dialogue_state == 2:
            target_y = (self.npc_oldman_tile_y + 1) * TILE_SIZE
            if self.npc_oldman_y < target_y:
                # Walk 1 tile down first
                self.npc_oldman_y += 2
                self.npc_oldman_dir = "down"
                self.npc_oldman_anim_timer += 1
                if self.npc_oldman_anim_timer >= 15:
                    self.npc_oldman_anim_timer = 0
                    if self.npc_oldman_down_sprites:
                        self.npc_oldman_anim_frame = (self.npc_oldman_anim_frame + 1) % len(self.npc_oldman_down_sprites)
            else:
                # Face left and walk to the left portal
                self.npc_oldman_x -= 2
                self.npc_oldman_dir = "left"
                self.npc_oldman_anim_timer += 1
                if self.npc_oldman_anim_timer >= 15:
                    self.npc_oldman_anim_timer = 0
                    if self.npc_oldman_left_sprites:
                        self.npc_oldman_anim_frame = (self.npc_oldman_anim_frame + 1) % len(self.npc_oldman_left_sprites)


            if self.npc_oldman_x <= 0:
                self.npc_oldman_x = 0
                self.oldman_dialogue_state = 3
                self.npc_oldman_found = False
                
                # Remove NPC collision obstacle so player can pass
                if 'O' in self.npc_positions_data:
                    self.npc_positions_data['O'] = []
                
                # Update self.game_map so the player can walk through
                row_list = list(self.game_map[12])
                if row_list[5] == 'O':
                    row_list[5] = '6'
                    self.game_map[12] = "".join(row_list)
                    
                print("[Old Man] Old Man reached portal and disappeared from stage select!")

        # Proximity interaction check for Skeleton NPC
        if self.npc_skeleton_found:
            player_center_x = self.player_x + TILE_SIZE // 2
            player_center_y = self.player_y + TILE_SIZE // 2
            skeleton_center_x = self.npc_skeleton_x + TILE_SIZE // 2
            skeleton_center_y = self.npc_skeleton_y + TILE_SIZE // 2
            dist = math.hypot(player_center_x - skeleton_center_x, player_center_y - skeleton_center_y)
            if self.is_quarter_completed('quarter3') and self.skeleton_dialogue_state == 4:
                if dist >= TILE_SIZE * 3.5:
                    self.skeleton_dialogue_state = 0

            if self.skeleton_dialogue_state == 0:
                if dist < TILE_SIZE * 2.5:
                    if not self.is_quarter_unlocked('quarter3'):
                        if self.locked_portal_banner_timer <= 0:
                            self.locked_portal_banner_msg = "Complete Quarter 2 to unlock Quarter 3!"
                            self.locked_portal_banner_msg = "Complete all available Term 2 assessments to unlock Term 3!"
                            self.locked_portal_banner_timer = 2.0
                    else:
                        self.skeleton_dialogue_state = 1
                        self.skeleton_dialogue_index = 0
                        
                        # Face the Skeleton
                        dx = self.npc_skeleton_x - self.player_x
                        dy = self.npc_skeleton_y - self.player_y
                        if abs(dx) > abs(dy):
                            self.player_dir = "left" if dx < 0 else "right"
                        else:
                            self.player_dir = "up" if dy < 0 else "down"
                            
                        # Face the Player
                        dx_sk = self.player_x - self.npc_skeleton_x
                        dy_sk = self.player_y - self.npc_skeleton_y
                        if abs(dx_sk) > abs(dy_sk):
                            self.npc_skeleton_dir = "right" if dx_sk > 0 else "left"
                        else:
                            self.npc_skeleton_dir = "down" if dy_sk > 0 else "up"
                else:
                    self.npc_skeleton_dir = "down"

        # Update Skeleton walking to right portal
        if self.skeleton_dialogue_state == 2:
            target_y = (self.npc_skeleton_tile_y + 1) * TILE_SIZE
            target_x_max = (len(self.game_map[0]) - 1) * TILE_SIZE
            if self.npc_skeleton_y < target_y:
                # Walk 1 tile down first if needed
                self.npc_skeleton_y += 2
                self.npc_skeleton_dir = "down"
                self.npc_skeleton_anim_timer += 1
                if self.npc_skeleton_anim_timer >= 15:
                    self.npc_skeleton_anim_timer = 0
                    if self.npc_skeleton_down_sprites:
                        self.npc_skeleton_anim_frame = (self.npc_skeleton_anim_frame + 1) % len(self.npc_skeleton_down_sprites)
            else:
                # Face right and walk to the right portal
                self.npc_skeleton_x += 2
                self.npc_skeleton_dir = "right"
                self.npc_skeleton_anim_timer += 1
                if self.npc_skeleton_anim_timer >= 15:
                    self.npc_skeleton_anim_timer = 0
                    if self.npc_skeleton_right_sprites:
                        self.npc_skeleton_anim_frame = (self.npc_skeleton_anim_frame + 1) % len(self.npc_skeleton_right_sprites)

            if self.npc_skeleton_x >= target_x_max:
                self.npc_skeleton_x = target_x_max
                self.skeleton_dialogue_state = 3
                self.npc_skeleton_found = False
                
                # Remove NPC collision obstacle so player can pass
                if 'S' in self.npc_positions_data:
                    self.npc_positions_data['S'] = []
                
                # Update self.game_map so the player can walk through
                for r_idx, r_str in enumerate(self.game_map):
                    if 'S' in r_str:
                        self.game_map[r_idx] = r_str.replace('S', '6')
                        
                print("[Skeleton] Skeleton reached portal and disappeared from stage select!")

        # Proximity interaction check for Knight NPC
        if self.npc_knight_found:
            player_center_x = self.player_x + TILE_SIZE // 2
            player_center_y = self.player_y + TILE_SIZE // 2
            knight_center_x = self.npc_knight_x + TILE_SIZE // 2
            knight_center_y = self.npc_knight_y + TILE_SIZE // 2
            dist = math.hypot(player_center_x - knight_center_x, player_center_y - knight_center_y)
            if self.is_quarter_completed('quarter2') and self.knight_dialogue_state == 4:
                if dist >= TILE_SIZE * 3.5:
                    self.knight_dialogue_state = 0

            if self.knight_dialogue_state == 0:
                if dist < TILE_SIZE * 2.5:
                    if not self.is_quarter_unlocked('quarter2'):
                        if self.locked_portal_banner_timer <= 0:
                            self.locked_portal_banner_msg = "Complete Quarter 1 to unlock Quarter 2!"
                            self.locked_portal_banner_msg = "Complete all available Term 1 assessments to unlock Term 2!"
                            self.locked_portal_banner_timer = 2.0
                    else:
                        self.knight_dialogue_state = 1
                        self.knight_dialogue_index = 0
                        
                        # Face the Knight
                        dx = self.npc_knight_x - self.player_x
                        dy = self.npc_knight_y - self.player_y
                        if abs(dx) > abs(dy):
                            self.player_dir = "left" if dx < 0 else "right"
                        else:
                            self.player_dir = "up" if dy < 0 else "down"
                            
                        # Face the Player
                        dx_kn = self.player_x - self.npc_knight_x
                        dy_kn = self.player_y - self.npc_knight_y
                        if abs(dx_kn) > abs(dy_kn):
                            self.npc_knight_dir = "right" if dx_kn > 0 else "left"
                        else:
                            self.npc_knight_dir = "down" if dy_kn > 0 else "up"
                else:
                    self.npc_knight_dir = "down"

        # Update Knight walking to down portal
        if self.knight_dialogue_state == 2:
            target_y_max = (len(self.game_map) - 1) * TILE_SIZE
            if self.npc_knight_y < target_y_max:
                self.npc_knight_y += 2
                self.npc_knight_dir = "down"
                self.npc_knight_anim_timer += 1
                if self.npc_knight_anim_timer >= 15:
                    self.npc_knight_anim_timer = 0
                    if self.npc_knight_down_sprites:
                        self.npc_knight_anim_frame = (self.npc_knight_anim_frame + 1) % len(self.npc_knight_down_sprites)

            if self.npc_knight_y >= target_y_max:
                self.npc_knight_y = target_y_max
                self.knight_dialogue_state = 3
                self.npc_knight_found = False
                
                # Remove NPC collision obstacle so player can pass
                if 'K' in self.npc_positions_data:
                    self.npc_positions_data['K'] = []
                
                # Update self.game_map so the player can walk through
                for r_idx, r_str in enumerate(self.game_map):
                    if 'K' in r_str:
                        self.game_map[r_idx] = r_str.replace('K', '7')
                        
                print("[Knight] Knight reached down portal and disappeared from stage select!")

        # Update interactable animations (e.g. chest opening)
        for obj in self.interactables:
            if obj.get("type") == "chest" and obj.get("opening"):
                obj["anim_timer"] += dt
                if obj["anim_timer"] >= 0.12:
                    obj["anim_timer"] = 0.0
                    if obj["frame"] < len(self.interactable_chest_frames) - 1:
                        obj["frame"] += 1
                    else:
                        obj["opening"] = False

        # Update ambient hub particles
        dt_part = dt
        for p in self.hub_particles[:]:
            p["life"] -= dt_part
            p["x"] += p.get("vx", 0) * dt_part
            p["y"] += p.get("vy", 0) * dt_part
            if p["life"] <= 0:
                self.hub_particles.remove(p)

        # Ambiently spawn gentle sparkles around fountain and sun monolith
        if random.random() < 0.25:
            self.hub_particles.append({
                "x": 7 * TILE_SIZE + random.uniform(8, 28),
                "y": 6 * TILE_SIZE + random.uniform(8, 28),
                "vx": random.uniform(-6, 6),
                "vy": random.uniform(-15, -5),
                "color": (56, 189, 248),
                "life": 0.9,
                "max_life": 0.9,
                "radius": random.randint(1, 3)
            })
        if random.random() < 0.2:
            self.hub_particles.append({
                "x": 40 * TILE_SIZE + random.uniform(6, 30),
                "y": 20 * TILE_SIZE + random.uniform(6, 36),
                "vx": random.uniform(-4, 4),
                "vy": random.uniform(-10, -2),
                "color": (251, 191, 36),
                "life": 1.1,
                "max_life": 1.1,
                "radius": random.randint(1, 2)
            })

        # Proximity check for interactive objects
        if self.interactable_dialogue_state == 0:
            p_cx = self.player_x + TILE_SIZE // 2
            p_cy = self.player_y + TILE_SIZE // 2
            closest_obj = None
            closest_dist = TILE_SIZE * 2.8
            for obj in self.interactables:
                obj_cx = obj["world_x"] + obj["width"] // 2
                obj_cy = obj["world_y"] + obj["height"] // 2
                d = math.hypot(p_cx - obj_cx, p_cy - obj_cy)
                if d < closest_dist:
                    closest_dist = d
                    closest_obj = obj
            self.nearby_interactable = closest_obj

            # Clear standoff once player steps away from the interactable (or moves near another)
            if self.interactable_standoff:
                if not self.nearby_interactable or closest_dist >= TILE_SIZE * 3.5 or (self.nearby_interactable and self.nearby_interactable.get("id") != self.interactable_standoff):
                    self.interactable_standoff = None

            # If player holds fist near interactable, trigger interaction (only if not in standoff)
            if self.nearby_interactable and self.fist_closed and self.teleport_cooldown <= 0 and (self.interactable_standoff != self.nearby_interactable.get("id")):
                self.trigger_interactable(self.nearby_interactable)
                self.teleport_cooldown = 1.0

        # Update player following NPC
        if self.player_following_target:
            self.update_player_following()
        else:
            # Update player movement using cursor from main menu
            self.update_player_movement()

        # Check automatic portal teleport when touching a portal
        if self.teleport_cooldown <= 0:
            for portal in self.portals:
                p_rect = pygame.Rect(self.player_x + 4, self.player_y + 4, TILE_SIZE - 8, TILE_SIZE - 8)
                port_rect = pygame.Rect(portal.get_world_x(), portal.get_world_y(), portal.get_width_pixels(), portal.get_height_pixels())
                if port_rect.colliderect(p_rect) or portal.contains_position(self.player_x + TILE_SIZE // 2, self.player_y + TILE_SIZE // 2):
                    if portal.direction == 'left':
                        if self.oldman_dialogue_state >= 2 or self.is_quarter_completed('quarter1') or self.player_following_target == 'oldman' or getattr(self, 'barriers_lifted', False):
                            self.player_following_target = None
                            self.open_summative_modal(1)
                            return
                        elif self.oldman_dialogue_state == 0 and self.locked_portal_banner_timer <= 0:
                            self.locked_portal_banner_msg = "Talk to the Old Man first to unlock Term 1!"
                            self.locked_portal_banner_timer = 2.0
                    elif portal.direction == 'right':
                        if not self.is_quarter_unlocked('quarter3'):
                            if self.locked_portal_banner_timer <= 0:
                                self.locked_portal_banner_msg = "Complete all available Term 2 assessments to unlock Term 3!"
                                self.locked_portal_banner_timer = 2.0
                        elif self.skeleton_dialogue_state >= 2 or self.is_quarter_completed('quarter3') or self.player_following_target == 'skeleton' or getattr(self, 'barriers_lifted', False):
                            self.player_following_target = None
                            self.open_summative_modal(3)
                            return
                        elif self.skeleton_dialogue_state == 0 and self.locked_portal_banner_timer <= 0:
                            self.locked_portal_banner_msg = "Talk to the Skeleton first to unlock Term 3!"
                            self.locked_portal_banner_timer = 2.0
                    elif portal.direction == 'up':
                        if not self.is_quarter_unlocked('quarter2'):
                            if self.locked_portal_banner_timer <= 0:
                                self.locked_portal_banner_msg = "Complete all available Term 1 assessments to unlock Term 2!"
                                self.locked_portal_banner_timer = 2.0
                        elif self.knight_dialogue_state >= 2 or self.is_quarter_completed('quarter2') or self.player_following_target == 'knight' or getattr(self, 'barriers_lifted', False):
                            self.player_following_target = None
                            self.open_summative_modal(2)
                            return
                        elif self.knight_dialogue_state == 0 and self.locked_portal_banner_timer <= 0:
                            self.locked_portal_banner_msg = "Talk to the Knight first to unlock Term 2!"
                            self.locked_portal_banner_timer = 2.0
                    elif portal.direction == 'down':
                        if self.locked_portal_banner_timer <= 0:
                            self.locked_portal_banner_msg = "The Remedial Stage is currently closed."
                            self.locked_portal_banner_timer = 2.0

        # Update portal animations
        for portal in self.portals:
            portal.update_animation()

        # Update camera
        self.update_camera()

    # ============================================================
    # UPDATE PLAYER FOLLOWING (Auto-follow NPC towards portal)
    # ============================================================
    def update_player_following(self):
        if not self.player_following_target:
            return

        moved = False

        if self.player_following_target == 'oldman':
            # Follow Old Man leftwards towards Left Portal (x=0, y=13*TILE_SIZE)
            hallway_y = 13 * TILE_SIZE
            follow_speed = 3.5 if (not self.npc_oldman_found or self.oldman_dialogue_state >= 3) else 2.0
            if abs(self.player_y - hallway_y) > 2:
                if self.player_y < hallway_y:
                    self.player_y += follow_speed
                    self.player_dir = "down"
                else:
                    self.player_y -= follow_speed
                    self.player_dir = "up"
                moved = True
            else:
                self.player_y = hallway_y
                if self.npc_oldman_found and self.oldman_dialogue_state == 2:
                    target_x = self.npc_oldman_x + 36
                else:
                    target_x = 0
                
                if self.player_x > target_x:
                    self.player_x -= follow_speed
                    self.player_dir = "left"
                    moved = True
                else:
                    self.player_following_target = None
                    self.open_summative_modal(1)
                    return

        elif self.player_following_target == 'skeleton':
            # Follow Skeleton rightwards towards Right Portal (x=52*TILE_SIZE, y=13*TILE_SIZE)
            hallway_y = 13 * TILE_SIZE
            follow_speed = 3.5 if (not self.npc_skeleton_found or self.skeleton_dialogue_state >= 3) else 2.0
            if abs(self.player_y - hallway_y) > 2:
                if self.player_y < hallway_y:
                    self.player_y += follow_speed
                    self.player_dir = "down"
                else:
                    self.player_y -= follow_speed
                    self.player_dir = "up"
                moved = True
            else:
                self.player_y = hallway_y
                if self.npc_skeleton_found and self.skeleton_dialogue_state == 2:
                    target_x = self.npc_skeleton_x - 36
                else:
                    target_x = (self.COLS - 1) * TILE_SIZE
                
                if self.player_x < target_x:
                    self.player_x += follow_speed
                    self.player_dir = "right"
                    moved = True
                else:
                    self.player_following_target = None
                    self.open_summative_modal(3)
                    return

        elif self.player_following_target == 'knight':
            # Follow Knight downwards towards Down Portal (x=25*TILE_SIZE, y=25*TILE_SIZE)
            corridor_x = 25 * TILE_SIZE
            follow_speed = 3.5 if (not self.npc_knight_found or self.knight_dialogue_state >= 3) else 2.0
            if abs(self.player_x - corridor_x) > 2:
                if self.player_x < corridor_x:
                    self.player_x += follow_speed
                    self.player_dir = "right"
                else:
                    self.player_x -= follow_speed
                    self.player_dir = "left"
                moved = True
            else:
                self.player_x = corridor_x
                if self.npc_knight_found and self.knight_dialogue_state == 2:
                    target_y = self.npc_knight_y - 36
                else:
                    target_y = (self.ROWS - 1) * TILE_SIZE
                
                if self.player_y < target_y:
                    self.player_y += follow_speed
                    self.player_dir = "down"
                    moved = True
                else:
                    self.player_following_target = None
                    self.open_summative_modal(2)
                    return

        elif self.player_following_target == 'bromen':
            # Follow Bromen upwards towards North Portal (x=25*TILE_SIZE, y=0)
            corridor_x = 25 * TILE_SIZE
            follow_speed = 3.5 if (not self.npc_bromen_found or self.bromen_dialogue_state >= 3) else 2.0
            if abs(self.player_x - corridor_x) > 2:
                if self.player_x < corridor_x:
                    self.player_x += follow_speed
                    self.player_dir = "right"
                else:
                    self.player_x -= follow_speed
                    self.player_dir = "left"
                moved = True
            else:
                self.player_x = corridor_x
                if self.npc_bromen_found and self.bromen_dialogue_state == 2:
                    target_y = self.npc_bromen_y + 36
                else:
                    target_y = 0
                
                if self.player_y > target_y:
                    self.player_y -= follow_speed
                    self.player_dir = "up"
                    moved = True
                else:
                    self.player_following_target = None
                    self.enter_quarter("quarter4")
                    return

        # Animate player while moving
        if moved:
            self.anim_timer += 1
            if self.anim_timer >= 12:
                self.anim_timer = 0
                self.anim_frame = (self.anim_frame + 1) % 2
                if hasattr(self.main_menu, 'audio_manager'):
                    self.main_menu.audio_manager.play_sfx("footstep_stone")
        else:
            self.anim_frame = 0

    # ============================================================
    # UPDATE PLAYER MOVEMENT
    # ============================================================
    def update_player_movement(self):
        # Block manual movement during active dialogue, while following an NPC, or during block timer
        if self.oldman_dialogue_state == 1 or self.skeleton_dialogue_state == 1 or self.knight_dialogue_state == 1 or self.bromen_dialogue_state == 1 or self.interactable_dialogue_state == 1 or self.player_following_target or self.player_block_timer > 0:
            return

        vx, vy = 0, 0
        current_speed = 6.0 if getattr(self, 'dev_superspeed', False) or (self.main_menu and getattr(self.main_menu, 'dev_superspeed', False)) else SPEED

        # 1. Keyboard Controls (Development & Accessibility Fallback)
        keys = pygame.key.get_pressed() if hasattr(pygame.key, 'get_pressed') else None
        has_key_input = False
        if keys is not None:
            has_key_input = bool(
                keys[pygame.K_LEFT] or keys[pygame.K_a] or keys[pygame.K_RIGHT] or keys[pygame.K_d] or
                keys[pygame.K_UP] or keys[pygame.K_w] or keys[pygame.K_DOWN] or keys[pygame.K_s]
            )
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

        # 2. Click-to-Move Destination Tracking
        elif getattr(self, 'click_dest', None) is not None:
            cdx = self.click_dest[0] - (self.player_x + TILE_SIZE // 2)
            cdy = self.click_dest[1] - (self.player_y + TILE_SIZE // 2)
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

        # 3. Universal Hand Gesture / Cursor Steering
        if getattr(self, 'click_dest', None) is None and not has_key_input:
            is_active_input = (self.hand_detected and self.current_gesture != "NO HAND") or getattr(self.main_menu, 'mouse_active', False)
            if is_active_input:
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

        # Apply movement with collision
        moved_x, moved_y = False, False
        if vx != 0 and self.can_move(self.player_x + vx, self.player_y):
            self.player_x += vx
            moved_x = True
        if vy != 0 and self.can_move(self.player_x, self.player_y + vy):
            self.player_y += vy
            moved_y = True

        if getattr(self, 'click_dest', None) is not None and (vx != 0 or vy != 0):
            if not moved_x and not moved_y:
                self.click_dest = None

        # Animation & Dust Footstep Emission
        if moved_x or moved_y:
            self.anim_timer += 1
            if hasattr(self, 'dust_particles') and self.anim_timer % 8 == 0:
                self.dust_particles.emit_footstep(
                    (self.player_x + TILE_SIZE // 2) * ZOOM,
                    (self.player_y + TILE_SIZE - 2) * ZOOM,
                    direction=self.player_dir,
                    speed_boost=getattr(self, 'speed_boost_active', False),
                    terrain_color=(190, 180, 150)
                )
            if self.anim_timer >= 12:
                self.anim_timer = 0
                self.anim_frame = (self.anim_frame + 1) % 2
                if hasattr(self.main_menu, 'audio_manager'):
                    self.main_menu.audio_manager.play_sfx("footstep_stone")
        else:
            self.anim_frame = 0

    # ============================================================
    # DRAW CORRIDOR BARRIERS FOR LOCKED QUARTERS (Simple & Static)
    # ============================================================
    def _create_simple_barrier_surface(self, bw, bh, axis):
        """Creates a clean, static, non-animated simple barrier surface cached for 60 FPS performance."""
        surf = pygame.Surface((bw, bh), pygame.SRCALPHA)
        if axis == 'horizontal':
            pygame.draw.rect(surf, (0, 0, 0, 80), (4, bh // 2 + 4, bw - 8, 12), border_radius=6)
            post_w = int(12 * ZOOM)
            post_h = int(24 * ZOOM)
            post_y = (bh - post_h) // 2
            rail_top_y = post_y + int(4 * ZOOM)
            rail_bot_y = post_y + post_h - int(8 * ZOOM)
            rail_h = int(5 * ZOOM)
            rail_x = post_w // 2
            rail_w = bw - post_w
            # Main rails (top and bottom)
            pygame.draw.rect(surf, (185, 28, 28), (rail_x, rail_top_y, rail_w, rail_h), border_radius=2)
            pygame.draw.rect(surf, (239, 68, 68), (rail_x, rail_top_y, rail_w, rail_h), 1, border_radius=2)
            pygame.draw.rect(surf, (185, 28, 28), (rail_x, rail_bot_y, rail_w, rail_h), border_radius=2)
            pygame.draw.rect(surf, (239, 68, 68), (rail_x, rail_bot_y, rail_w, rail_h), 1, border_radius=2)
            sec_w = rail_w / 3.0
            for i in range(3):
                sx = int(rail_x + i * sec_w)
                ex = int(sx + sec_w)
                pygame.draw.line(surf, (220, 38, 38), (sx + 2, rail_top_y + 2), (ex - 2, rail_bot_y + rail_h - 2), 2)
                pygame.draw.line(surf, (220, 38, 38), (sx + 2, rail_bot_y + rail_h - 2), (ex - 2, rail_top_y + 2), 2)
            for px in (0, bw - post_w):
                post_rect = pygame.Rect(px, post_y, post_w, post_h)
                pygame.draw.rect(surf, (30, 41, 59), post_rect, border_radius=4)
                pygame.draw.rect(surf, (100, 116, 139), post_rect, 2, border_radius=4)
                pygame.draw.circle(surf, (251, 191, 36), (px + post_w // 2, post_y + int(5 * ZOOM)), int(3 * ZOOM))
            badge_w = int(24 * ZOOM)
            badge_h = int(24 * ZOOM)
            badge_x = (bw - badge_w) // 2
            badge_y = (bh - badge_h) // 2
            badge_rect = pygame.Rect(badge_x, badge_y, badge_w, badge_h)
            pygame.draw.rect(surf, (15, 23, 42), badge_rect, border_radius=6)
            pygame.draw.rect(surf, (251, 191, 36), badge_rect, 2, border_radius=6)
            shackle_w = int(10 * ZOOM)
            shackle_h = int(9 * ZOOM)
            shackle_x = badge_x + (badge_w - shackle_w) // 2
            shackle_y = badge_y + int(3 * ZOOM)
            pygame.draw.rect(surf, (226, 232, 240), (shackle_x, shackle_y, shackle_w, shackle_h), 2, border_top_left_radius=int(5 * ZOOM), border_top_right_radius=int(5 * ZOOM))
            body_w = int(14 * ZOOM)
            body_h = int(10 * ZOOM)
            body_x = badge_x + (badge_w - body_w) // 2
            body_y = badge_y + int(9 * ZOOM)
            pygame.draw.rect(surf, (245, 158, 11), (body_x, body_y, body_w, body_h), border_radius=3)
            pygame.draw.rect(surf, (217, 119, 6), (body_x, body_y, body_w, body_h), 1, border_radius=3)
            pygame.draw.circle(surf, (15, 23, 42), (body_x + body_w // 2, body_y + body_h // 2), int(1.5 * ZOOM))
        else:
            pygame.draw.rect(surf, (0, 0, 0, 80), (bw // 2 + 4, 4, 12, bh - 8), border_radius=6)
            post_w = int(24 * ZOOM)
            post_h = int(12 * ZOOM)
            post_x = (bw - post_w) // 2
            rail_left_x = post_x + int(4 * ZOOM)
            rail_right_x = post_x + post_w - int(8 * ZOOM)
            rail_w = int(5 * ZOOM)
            rail_y = post_h // 2
            rail_h = bh - post_h
            pygame.draw.rect(surf, (185, 28, 28), (rail_left_x, rail_y, rail_w, rail_h), border_radius=2)
            pygame.draw.rect(surf, (239, 68, 68), (rail_left_x, rail_y, rail_w, rail_h), 1, border_radius=2)
            pygame.draw.rect(surf, (185, 28, 28), (rail_right_x, rail_y, rail_w, rail_h), border_radius=2)
            pygame.draw.rect(surf, (239, 68, 68), (rail_right_x, rail_y, rail_w, rail_h), 1, border_radius=2)
            sec_h = rail_h / 3.0
            for i in range(3):
                sy = int(rail_y + i * sec_h)
                ey = int(sy + sec_h)
                pygame.draw.line(surf, (220, 38, 38), (rail_left_x + 2, sy + 2), (rail_right_x + rail_w - 2, ey - 2), 2)
                pygame.draw.line(surf, (220, 38, 38), (rail_left_x + 2, ey - 2), (rail_right_x + rail_w - 2, sy + 2), 2)
            for py in (0, bh - post_h):
                post_rect = pygame.Rect(post_x, py, post_w, post_h)
                pygame.draw.rect(surf, (30, 41, 59), post_rect, border_radius=4)
                pygame.draw.rect(surf, (100, 116, 139), post_rect, 2, border_radius=4)
                pygame.draw.circle(surf, (251, 191, 36), (post_x + int(5 * ZOOM), py + post_h // 2), int(3 * ZOOM))
            badge_w = int(24 * ZOOM)
            badge_h = int(24 * ZOOM)
            badge_x = (bw - badge_w) // 2
            badge_y = (bh - badge_h) // 2
            badge_rect = pygame.Rect(badge_x, badge_y, badge_w, badge_h)
            pygame.draw.rect(surf, (15, 23, 42), badge_rect, border_radius=6)
            pygame.draw.rect(surf, (251, 191, 36), badge_rect, 2, border_radius=6)
            shackle_w = int(10 * ZOOM)
            shackle_h = int(9 * ZOOM)
            shackle_x = badge_x + (badge_w - shackle_w) // 2
            shackle_y = badge_y + int(3 * ZOOM)
            pygame.draw.rect(surf, (226, 232, 240), (shackle_x, shackle_y, shackle_w, shackle_h), 2, border_top_left_radius=int(5 * ZOOM), border_top_right_radius=int(5 * ZOOM))
            body_w = int(14 * ZOOM)
            body_h = int(10 * ZOOM)
            body_x = badge_x + (badge_w - body_w) // 2
            body_y = badge_y + int(9 * ZOOM)
            pygame.draw.rect(surf, (245, 158, 11), (body_x, body_y, body_w, body_h), border_radius=3)
            pygame.draw.rect(surf, (217, 119, 6), (body_x, body_y, body_w, body_h), 1, border_radius=3)
            pygame.draw.circle(surf, (15, 23, 42), (body_x + body_w // 2, body_y + body_h // 2), int(1.5 * ZOOM))
        if pygame.display.get_surface() is not None:
            try:
                surf = surf.convert_alpha()
            except Exception:
                pass
        return surf

    def draw_corridor_barriers(self):
        """Renders simple static barricades across locked corridors (no animations)."""
        if getattr(self, 'barriers_lifted', False):
            return
        barriers = []
        # Quarter 2 (South corridor): row 16, cols 25, 26, 27
        if not self.is_quarter_unlocked('quarter2'):
            barriers.append({
                'world_x': 25 * TILE_SIZE,
                'world_y': 16 * TILE_SIZE,
                'width_tiles': 3,
                'height_tiles': 1,
                'pylon_axis': 'horizontal'
            })

        # Quarter 3 (East corridor): col 28, rows 12, 13, 14
        if not self.is_quarter_unlocked('quarter3'):
            barriers.append({
                'world_x': 28 * TILE_SIZE,
                'world_y': 12 * TILE_SIZE,
                'width_tiles': 1,
                'height_tiles': 3,
                'pylon_axis': 'vertical'
            })

        # Quarter 4 (North corridor): row 11, cols 25, 26, 27 - Permanently blocked
        barriers.append({
            'world_x': 25 * TILE_SIZE,
            'world_y': 11 * TILE_SIZE,
            'width_tiles': 3,
            'height_tiles': 1,
            'pylon_axis': 'horizontal'
        })

        for b in barriers:
            bx = (b['world_x'] - self.camera_x) * ZOOM
            by = (b['world_y'] - self.camera_y) * ZOOM
            bw = int(b['width_tiles'] * TILE_SIZE * ZOOM)
            bh = int(b['height_tiles'] * TILE_SIZE * ZOOM)

            # Only draw if on screen
            if -bw <= bx <= self.width + bw and -bh <= by <= self.height + bh:
                cache_key = (bw, bh, b['pylon_axis'])
                if cache_key not in self._barrier_cache:
                    self._barrier_cache[cache_key] = self._create_simple_barrier_surface(bw, bh, b['pylon_axis'])
                self.screen.blit(self._barrier_cache[cache_key], (bx, by))

    def is_dialogue_active(self):
        """Returns True if any NPC, lore object, or modal dialogue is currently active."""
        return bool(
            self.oldman_dialogue_state == 1 or
            self.skeleton_dialogue_state == 1 or
            self.knight_dialogue_state == 1 or
            self.bromen_dialogue_state == 1 or
            self.interactable_dialogue_state == 1 or
            getattr(self, 'grand_finale_active', False)
        )

    # ============================================================
    # DRAW CROSSROAD DIRECTIONAL ROAD SIGNS (Minimalist Mode)
    # ============================================================
    def draw_crossroad_guide_signs(self):
        """Minimalist Mode: Suppressed to keep the central plaza completely clean and uncluttered."""
        pass

    # ============================================================
    # DRAW TILE
    # ============================================================
    def draw_tile(self, c, world_x, world_y):
        screen_x = (world_x - self.camera_x) * ZOOM
        screen_y = (world_y - self.camera_y) * ZOOM

        margin = TILE_SIZE * ZOOM * 2
        if (-margin <= screen_x <= self.width + margin and
                -margin <= screen_y <= self.height + margin):
            # Gracefully fallback to grass G tile so missing character boxes never render
            image = self.tile_images.get(c, self.tile_images.get('G', self.fallback_tile))
            scaled_size = int(TILE_SIZE * ZOOM)
            scaled_image = self._scaled_tile_cache.get(image)
            if scaled_image is None:
                scaled_image = pygame.transform.scale(image, (scaled_size, scaled_size))
                if pygame.display.get_surface() is not None:
                    try:
                        scaled_image = scaled_image.convert_alpha()
                    except Exception:
                        pass
                self._scaled_tile_cache[image] = scaled_image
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
    # DRAW - Clean Layering Pipeline (No tree overlapping text/dialogues)
    # ============================================================
    def draw(self):
        from core.font_manager import get_font_generation
        if getattr(self, "_font_gen", -1) != get_font_generation():
            self.refresh_fonts()
        # 0. Early return during Portal Loading Screen (eliminates 100% of background map rendering overhead)
        if self.portal_transition_active:
            self.draw_portal_transition()
            return

        self.screen.fill((0, 0, 0))

        cam_pixel_x = int(self.camera_x * ZOOM)
        cam_pixel_y = int(self.camera_y * ZOOM)

        # 1. Draw visible pre-rendered background (60 FPS on low-end CPUs)
        if getattr(self, '_bg_map_surface', None):
            self.screen.blit(self._bg_map_surface, (-cam_pixel_x, -cam_pixel_y))
        else:
            start_col = max(0, int(self.camera_x / TILE_SIZE) - 2)
            end_col = min(self.COLS, int((self.camera_x + self.width / ZOOM) / TILE_SIZE) + 3)
            start_row = max(0, int(self.camera_y / TILE_SIZE) - 2)
            end_row = min(self.ROWS, int((self.camera_y + self.height / ZOOM) / TILE_SIZE) + 3)
            for row in range(start_row, end_row):
                for col in range(start_col, end_col):
                    if row < len(self.render_map) and col < len(self.render_map[row]):
                        tile_char = self.render_map[row][col]
                        self.draw_tile(tile_char, col * TILE_SIZE, row * TILE_SIZE)

        DIR_MAP = {
            'left': 'quarter1',
            'up': 'quarter2',
            'right': 'quarter3',
            'down': 'quarter4'
        }
        # 2. Draw portals
        for portal in self.portals:
            qid = DIR_MAP.get(portal.direction)
            is_comp = bool(qid and self.is_quarter_completed(qid))
            portal.draw(self.screen, self.camera_x, self.camera_y, ZOOM, self.width, self.height, is_completed=is_comp)

        # 3. Draw Interactive Objects & Lore Artifacts
        t_ticks = pygame.time.get_ticks() * 0.001
        for obj in self.interactables:
            ox = (obj["world_x"] - self.camera_x) * ZOOM
            oy = (obj["world_y"] - self.camera_y) * ZOOM
            ow = int(obj["width"] * ZOOM)
            oh = int(obj["height"] * ZOOM)

            # Check screen visibility
            if -ow <= ox <= self.width + ow and -oh <= oy <= self.height + oh:
                if obj["type"] == "fountain":
                    if hasattr(self, '_fountain_glow'):
                        self._fountain_glow.set_alpha(int(40 + 20 * math.sin(t_ticks * 3.0)))
                        self.screen.blit(self._fountain_glow, (ox - 8, oy - 8))
                    f_sprite = getattr(self, '_scaled_fountain', self.interactable_fountain_sprite)
                    self.screen.blit(f_sprite, (ox, oy))
                elif obj["type"] == "statue":
                    if hasattr(self, '_statue_glow'):
                        self._statue_glow.set_alpha(int(45 + 25 * math.sin(t_ticks * 2.5)))
                        self.screen.blit(self._statue_glow, (ox - 8, oy - 8))
                    s_sprite = getattr(self, '_scaled_statue', self.interactable_statue_sprite)
                    self.screen.blit(s_sprite, (ox, oy))
                elif obj["type"] == "chest":
                    pygame.draw.ellipse(self.screen, (0, 0, 0, 80), (ox + 2, oy + oh - 6, ow - 4, 8))
                    chest_frames = getattr(self, '_scaled_chest_frames', self.interactable_chest_frames)
                    frame_idx = min(len(chest_frames) - 1, obj.get("frame", 0))
                    self.screen.blit(chest_frames[frame_idx], (ox, oy))
                elif obj["type"] == "lake":
                    # Expanding ripples (reused surface)
                    for r_i in range(3):
                        r_phase = (t_ticks * 0.8 + r_i * 0.4) % 1.2
                        r_rad = int(r_phase * 20 * ZOOM)
                        r_alpha = max(0, int((1.0 - r_phase / 1.2) * 160))
                        if hasattr(self, '_ripple_surf'):
                            self._ripple_surf.fill((0, 0, 0, 0))
                            pygame.draw.ellipse(self._ripple_surf, (94, 234, 212, r_alpha), (2, 2, r_rad * 2, max(2, int(r_rad * 1.3))), 2)
                            self.screen.blit(self._ripple_surf, (ox + ow // 2 - r_rad - 2, oy + oh // 2 - int(r_rad * 0.65) - 2))
                    lotus_rad = max(4, int(5 * ZOOM))
                    pygame.draw.circle(self.screen, (251, 191, 36), (int(ox + ow // 2), int(oy + oh // 2)), lotus_rad)
                    pygame.draw.circle(self.screen, (254, 240, 138), (int(ox + ow // 2), int(oy + oh // 2)), max(2, lotus_rad - 2))

        # 4. Draw Ambient Hub Particles
        for p in self.hub_particles:
            px = (p["x"] - self.camera_x) * ZOOM
            py = (p["y"] - self.camera_y) * ZOOM
            if 0 <= px <= self.width and 0 <= py <= self.height:
                pygame.draw.circle(self.screen, p["color"], (int(px), int(py)), p["radius"])

        # 5. Draw NPC Sprites (Bromen, Oldman, Skeleton, Knight)
        if self.npc_bromen_found:
            b_cx = (self.npc_bromen_x - self.camera_x + TILE_SIZE // 2) * ZOOM
            b_cy = (self.npc_bromen_y - self.camera_y + TILE_SIZE) * ZOOM
            draw_npc_ground_pedestal(self.screen, b_cx, b_cy, rx=int(16 * ZOOM), ry=int(8 * ZOOM), is_active=True, color=(20, 184, 166), pulse_phase=self.frame_counter * 0.12)
            if self.bromen_dialogue_state == 2:
                if self.npc_bromen_up_sprites:
                    self.draw_npc_animated(self.npc_bromen_x, self.npc_bromen_y,
                                           self.npc_bromen_up_sprites, self.npc_bromen_anim_frame)
                elif self.npc_bromen_sprites:
                    self.draw_npc_animated(self.npc_bromen_x, self.npc_bromen_y,
                                           self.npc_bromen_sprites, self.npc_bromen_anim_frame)
            else:
                if self.npc_bromen_sprites:
                    self.draw_npc_animated(self.npc_bromen_x, self.npc_bromen_y,
                                           self.npc_bromen_sprites, self.npc_bromen_anim_frame)

        if self.npc_oldman_found:
            om_cx = (self.npc_oldman_x - self.camera_x + TILE_SIZE // 2) * ZOOM
            om_cy = (self.npc_oldman_y - self.camera_y + TILE_SIZE) * ZOOM
            draw_npc_ground_pedestal(self.screen, om_cx, om_cy, rx=int(16 * ZOOM), ry=int(8 * ZOOM), is_active=True, color=(251, 191, 36), pulse_phase=self.frame_counter * 0.12)
            if self.oldman_dialogue_state == 2:
                target_y = (self.npc_oldman_tile_y + 1) * TILE_SIZE
                if self.npc_oldman_y < target_y and self.npc_oldman_down_sprites:
                    self.draw_npc_animated(self.npc_oldman_x, self.npc_oldman_y,
                                           self.npc_oldman_down_sprites, self.npc_oldman_anim_frame)
                elif self.npc_oldman_left_sprites:
                    self.draw_npc_animated(self.npc_oldman_x, self.npc_oldman_y,
                                           self.npc_oldman_left_sprites, self.npc_oldman_anim_frame)
                else:
                    self.draw_npc_static(self.npc_oldman_x, self.npc_oldman_y,
                                         self.npc_oldman_sprite)
            else:
                sprites = None
                if self.npc_oldman_dir == "left":
                    sprites = self.npc_oldman_left_sprites
                elif self.npc_oldman_dir == "right":
                    sprites = self.npc_oldman_right_sprites
                elif self.npc_oldman_dir == "up":
                    sprites = self.npc_oldman_up_sprites
                else:
                    sprites = self.npc_oldman_down_sprites

                if sprites:
                    self.draw_npc_static(self.npc_oldman_x, self.npc_oldman_y,
                                         sprites[0])
                else:
                    self.draw_npc_static(self.npc_oldman_x, self.npc_oldman_y,
                                         self.npc_oldman_sprite)

        if self.npc_skeleton_found:
            sk_cx = (self.npc_skeleton_x - self.camera_x + TILE_SIZE // 2) * ZOOM
            sk_cy = (self.npc_skeleton_y - self.camera_y + TILE_SIZE) * ZOOM
            draw_npc_ground_pedestal(self.screen, sk_cx, sk_cy, rx=int(16 * ZOOM), ry=int(8 * ZOOM), is_active=True, color=(168, 85, 247), pulse_phase=self.frame_counter * 0.12)
            if self.skeleton_dialogue_state == 2:
                target_y = (self.npc_skeleton_tile_y + 1) * TILE_SIZE
                if self.npc_skeleton_y < target_y and self.npc_skeleton_down_sprites:
                    self.draw_npc_animated(self.npc_skeleton_x, self.npc_skeleton_y,
                                           self.npc_skeleton_down_sprites, self.npc_skeleton_anim_frame)
                elif self.npc_skeleton_right_sprites:
                    self.draw_npc_animated(self.npc_skeleton_x, self.npc_skeleton_y,
                                           self.npc_skeleton_right_sprites, self.npc_skeleton_anim_frame)
                else:
                    self.draw_npc_static(self.npc_skeleton_x, self.npc_skeleton_y,
                                         self.npc_skeleton_sprite)
            else:
                sprites = None
                if self.npc_skeleton_dir == "left":
                    sprites = self.npc_skeleton_left_sprites
                elif self.npc_skeleton_dir == "right":
                    sprites = self.npc_skeleton_right_sprites
                elif self.npc_skeleton_dir == "up":
                    sprites = self.npc_skeleton_up_sprites
                else:
                    sprites = self.npc_skeleton_down_sprites

                if sprites:
                    self.draw_npc_static(self.npc_skeleton_x, self.npc_skeleton_y,
                                         sprites[0])
                else:
                    self.draw_npc_static(self.npc_skeleton_x, self.npc_skeleton_y,
                                         self.npc_skeleton_sprite)

        if self.npc_knight_found:
            kn_cx = (self.npc_knight_x - self.camera_x + TILE_SIZE // 2) * ZOOM
            kn_cy = (self.npc_knight_y - self.camera_y + TILE_SIZE) * ZOOM
            draw_npc_ground_pedestal(self.screen, kn_cx, kn_cy, rx=int(16 * ZOOM), ry=int(8 * ZOOM), is_active=True, color=(59, 130, 246), pulse_phase=self.frame_counter * 0.12)
            if self.knight_dialogue_state == 2:
                if self.npc_knight_down_sprites:
                    self.draw_npc_animated(self.npc_knight_x, self.npc_knight_y,
                                           self.npc_knight_down_sprites, self.npc_knight_anim_frame)
                else:
                    self.draw_npc_static(self.npc_knight_x, self.npc_knight_y,
                                         self.npc_knight_sprite)
            else:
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
                    self.draw_npc_static(self.npc_knight_x, self.npc_knight_y,
                                         sprites[0])
                else:
                    self.draw_npc_static(self.npc_knight_x, self.npc_knight_y,
                                         self.npc_knight_sprite)

        # Draw Animated Quest Beacons and Badges above Sanctuary NPCs
        if not self.is_dialogue_active():
            if self.npc_oldman_found:
                cx = (self.npc_oldman_x - self.camera_x + TILE_SIZE // 2) * ZOOM
                cy = (self.npc_oldman_y - self.camera_y) * ZOOM
                draw_beacon_marker(self.screen, cx, cy, color=(251, 191, 36), beacon_type="exclamation", offset_y=int(-30 * ZOOM))
                draw_npc_overhead_badge(self.screen, cx, cy, "Elder Mentor", is_active=True, badge_color=(251, 191, 36), offset_y=int(-10 * ZOOM))
            if self.npc_skeleton_found:
                cx = (self.npc_skeleton_x - self.camera_x + TILE_SIZE // 2) * ZOOM
                cy = (self.npc_skeleton_y - self.camera_y) * ZOOM
                draw_beacon_marker(self.screen, cx, cy, color=(168, 85, 247), beacon_type="exclamation", offset_y=int(-30 * ZOOM))
                draw_npc_overhead_badge(self.screen, cx, cy, "Portal Sentry", is_active=True, badge_color=(168, 85, 247), offset_y=int(-10 * ZOOM))
            if self.npc_knight_found:
                cx = (self.npc_knight_x - self.camera_x + TILE_SIZE // 2) * ZOOM
                cy = (self.npc_knight_y - self.camera_y) * ZOOM
                draw_beacon_marker(self.screen, cx, cy, color=(59, 130, 246), beacon_type="exclamation", offset_y=int(-30 * ZOOM))
                draw_npc_overhead_badge(self.screen, cx, cy, "Grand Knight", is_active=True, badge_color=(59, 130, 246), offset_y=int(-10 * ZOOM))
            if self.npc_bromen_found:
                cx = (self.npc_bromen_x - self.camera_x + TILE_SIZE // 2) * ZOOM
                cy = (self.npc_bromen_y - self.camera_y) * ZOOM
                draw_beacon_marker(self.screen, cx, cy, color=(20, 184, 166), beacon_type="exclamation", offset_y=int(-30 * ZOOM))
                draw_npc_overhead_badge(self.screen, cx, cy, "Sage Bromen", is_active=True, badge_color=(20, 184, 166), offset_y=int(-10 * ZOOM))

        # 6. Draw Corridor Energy Forcefields for Locked Quarters
        self.draw_corridor_barriers()

        # 7. Draw Hierarchy Pathfinder Visual Guide Trail
        if hasattr(self, 'path_guide') and not self.is_dialogue_active():
            self.path_guide.draw()

        # 8. Draw player (on top of map, trees, and ground guides)
        self.draw_player()

        # Draw Click-to-Move Destination Starlight Beacon
        if getattr(self, 'click_dest', None) is not None and not self.is_dialogue_active():
            cd_sx = int((self.click_dest[0] - self.camera_x) * ZOOM)
            cd_sy = int((self.click_dest[1] - self.camera_y) * ZOOM)
            pulse_rad = int(8 + 3 * math.sin(self.frame_counter * 0.15))
            pygame.draw.circle(self.screen, (56, 189, 248), (cd_sx, cd_sy), pulse_rad + 2, 2)
            pygame.draw.circle(self.screen, (255, 255, 255), (cd_sx, cd_sy), 3)

        # Draw Minimal Proximity Inspection Prompt Badge above active nearby interactable
        if self.nearby_interactable and self.interactable_dialogue_state == 0 and not self.is_dialogue_active() and (getattr(self, 'interactable_standoff', None) != self.nearby_interactable.get("id")):
            n_obj = self.nearby_interactable
            nx = (n_obj["world_x"] - self.camera_x + n_obj["width"] / 2) * ZOOM
            ny = (n_obj["world_y"] - self.camera_y) * ZOOM
            prompt_bob = math.sin(self.frame_counter * 0.12) * 2
            prompt_font = get_font("Comic Sans MS", max(11, int(11 * ZOOM)), bold=True)
            prompt_str = f"[Space] {n_obj['prompt']}"
            p_text = prompt_font.render(prompt_str, True, (255, 255, 255))

            pw = p_text.get_width() + 18
            ph = p_text.get_height() + 8
            px = nx - pw // 2
            py = ny - ph - 8 + prompt_bob
            badge_r = pygame.Rect(int(px), int(py), pw, ph)

            # Drop shadow & minimal pill
            pygame.draw.rect(self.screen, (0, 0, 0, 140), badge_r.move(1, 1), border_radius=6)
            pygame.draw.rect(self.screen, (15, 23, 42, 220), badge_r, border_radius=6)
            pygame.draw.rect(self.screen, (251, 191, 36), badge_r, 1, border_radius=6)

            self.screen.blit(p_text, p_text.get_rect(center=badge_r.center))

        # Draw NPC Quest Exclamation Marks (!) - Rendered above trees for crisp visibility
        if not self.is_dialogue_active():
            excl_font = get_font("Comic Sans MS", int(24 * ZOOM), bold=True)
            bounce = math.sin(self.frame_counter * 0.1) * 4 * ZOOM
            player_center_x = self.player_x + TILE_SIZE // 2
            player_center_y = self.player_y + TILE_SIZE // 2

            # Bromen exclamation
            if self.npc_bromen_found and self.bromen_dialogue_state == 0 and self.is_quarter_unlocked('quarter4'):
                bro_center_x = self.npc_bromen_x + TILE_SIZE // 2
                bro_center_y = self.npc_bromen_y + TILE_SIZE // 2
                if math.hypot(player_center_x - bro_center_x, player_center_y - bro_center_y) < TILE_SIZE * 3.0:
                    screen_x = (self.npc_bromen_x - self.camera_x) * ZOOM
                    screen_y = (self.npc_bromen_y - self.camera_y) * ZOOM
                    excl_surf = excl_font.render("!", True, (255, 0, 0))
                    excl_x = screen_x + (TILE_SIZE * ZOOM) // 2 - excl_surf.get_width() // 2
                    excl_y = screen_y - excl_surf.get_height() - 4 * ZOOM + bounce
                    shadow_surf = excl_font.render("!", True, (0, 0, 0))
                    self.screen.blit(shadow_surf, (excl_x + 1, excl_y + 1))
                    self.screen.blit(excl_surf, (excl_x, excl_y))

            # Old Man exclamation
            if self.npc_oldman_found and self.oldman_dialogue_state == 0:
                oldman_center_x = self.npc_oldman_x + TILE_SIZE // 2
                oldman_center_y = self.npc_oldman_y + TILE_SIZE // 2
                if math.hypot(player_center_x - oldman_center_x, player_center_y - oldman_center_y) < TILE_SIZE * 3.0:
                    screen_x = (self.npc_oldman_x - self.camera_x) * ZOOM
                    screen_y = (self.npc_oldman_y - self.camera_y) * ZOOM
                    excl_surf = excl_font.render("!", True, (255, 0, 0))
                    excl_x = screen_x + (TILE_SIZE * ZOOM) // 2 - excl_surf.get_width() // 2
                    excl_y = screen_y - excl_surf.get_height() - 4 * ZOOM + bounce
                    shadow_surf = excl_font.render("!", True, (0, 0, 0))
                    self.screen.blit(shadow_surf, (excl_x + 1, excl_y + 1))
                    self.screen.blit(excl_surf, (excl_x, excl_y))

            # Skeleton exclamation
            if self.npc_skeleton_found and self.skeleton_dialogue_state == 0 and self.is_quarter_unlocked('quarter3'):
                skel_center_x = self.npc_skeleton_x + TILE_SIZE // 2
                skel_center_y = self.npc_skeleton_y + TILE_SIZE // 2
                if math.hypot(player_center_x - skel_center_x, player_center_y - skel_center_y) < TILE_SIZE * 3.0:
                    screen_x = (self.npc_skeleton_x - self.camera_x) * ZOOM
                    screen_y = (self.npc_skeleton_y - self.camera_y) * ZOOM
                    excl_surf = excl_font.render("!", True, (255, 0, 0))
                    excl_x = screen_x + (TILE_SIZE * ZOOM) // 2 - excl_surf.get_width() // 2
                    excl_y = screen_y - excl_surf.get_height() - 4 * ZOOM + bounce
                    shadow_surf = excl_font.render("!", True, (0, 0, 0))
                    self.screen.blit(shadow_surf, (excl_x + 1, excl_y + 1))
                    self.screen.blit(excl_surf, (excl_x, excl_y))

            # Knight exclamation
            if self.npc_knight_found and self.knight_dialogue_state == 0 and self.is_quarter_unlocked('quarter2'):
                knt_center_x = self.npc_knight_x + TILE_SIZE // 2
                knt_center_y = self.npc_knight_y + TILE_SIZE // 2
                if math.hypot(player_center_x - knt_center_x, player_center_y - knt_center_y) < TILE_SIZE * 3.0:
                    screen_x = (self.npc_knight_x - self.camera_x) * ZOOM
                    screen_y = (self.npc_knight_y - self.camera_y) * ZOOM
                    excl_surf = excl_font.render("!", True, (255, 0, 0))
                    excl_x = screen_x + (TILE_SIZE * ZOOM) // 2 - excl_surf.get_width() // 2
                    excl_y = screen_y - excl_surf.get_height() - 4 * ZOOM + bounce
                    shadow_surf = excl_font.render("!", True, (0, 0, 0))
                    self.screen.blit(shadow_surf, (excl_x + 1, excl_y + 1))
                    self.screen.blit(excl_surf, (excl_x, excl_y))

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

        # Draw UI
        self.draw_ui()

        # Draw Dialogue Box
        self.draw_dialogue_box()

        # Draw Summative Selection Modal
        if getattr(self, 'summative_modal_active', False):
            self.draw_summative_modal()

        # Draw Portal Warp Transition
        if self.portal_transition_active:
            self.draw_portal_transition()

    def draw_portal_transition(self):
        """Renders ultra-optimized 3-second black loading screen with 0 per-frame heap allocations."""
        if not self.portal_transition_active or not self.portal_transition_theme:
            return

        # 1. Solid Pure Black Background
        self.screen.fill((0, 0, 0))

        timer = self.portal_transition_timer
        progress = max(0.0, min(1.0, timer / self.portal_transition_duration))

        # 2. Ambient drifting star sparkles (Direct circle drawing, 0 surface allocations)
        cx, cy = self.width // 2, self.height // 2
        for s in self.portal_transition_stars:
            sx = int(cx + math.cos(s["angle"]) * (s["dist"] % cx))
            sy = int(cy + math.sin(s["angle"]) * (s["dist"] % cy))
            if 0 <= sx < self.width and 0 <= sy < self.height:
                pygame.draw.circle(self.screen, s["color"], (sx, sy), s["radius"])

        # 3. Pre-composited Animated "LOADING..." Title (Single blit per letter, zero overlap with subtitle)
        base_y = cy - 85
        x = cx - self.loading_total_width // 2
        for i, data in enumerate(self.loading_letters):
            phase = timer * 7.0 - i * 0.45
            offset = math.sin(phase) * 8
            pad = data["pad"]
            self.screen.blit(data["surf"], (x - pad, int(base_y + offset) - pad))
            x += data["width"] + self.loading_spacing

        # 4. Destination Realm Subtitle Banner (Cached Blit)
        if hasattr(self, '_cached_dest_surf'):
            self.screen.blit(self._cached_dest_surf, self._cached_dest_rect)

        # 5. Objectives HUD Box & Track (Single Pre-rendered Cached Blit)
        if hasattr(self, '_cached_hud_surf'):
            self.screen.blit(self._cached_hud_surf, self._cached_hud_pos)

        # 6. Fill Progress (Hardware-fast sub-surface slice blit)
        bar_x, bar_y, bar_w, bar_h = self._cached_bar_rect
        inner_margin = self._cached_inner_margin
        max_fill_w = self._cached_max_fill_w
        fill_h = self._cached_fill_h
        fill_w = int(max_fill_w * progress)

        if fill_w > 0 and hasattr(self, '_cached_fill_bar_surf'):
            fill_sub = pygame.Rect(0, 0, fill_w, fill_h)
            self.screen.blit(self._cached_fill_bar_surf, (bar_x + inner_margin, bar_y + inner_margin), area=fill_sub)

            # Glowing energy tip spark at head of the progress bar (Direct circle drawing)
            accent_col = self.portal_transition_theme.get("accent", (250, 204, 21))
            spark_x = bar_x + inner_margin + fill_w
            spark_y = bar_y + bar_h // 2
            pulse_rad = int(math.sin(timer * 12.0) * 2 + 5)
            pygame.draw.circle(self.screen, accent_col, (spark_x, spark_y), pulse_rad + 3)
            pygame.draw.circle(self.screen, (255, 255, 255), (spark_x, spark_y), max(2, pulse_rad - 1))

        # 7. Crisp Centered Percentage Label (Cached LUT Blit)
        pct_val = int(progress * 100)
        pct_surf = self._cached_pct_surfs.get(pct_val)
        if pct_surf:
            self.screen.blit(pct_surf, pct_surf.get_rect(center=(bar_x + bar_w // 2, bar_y + bar_h // 2)))

    # ============================================================
    # DRAW UI
    # ============================================================
    def draw_ui(self):
        # Use cached completed quarters status
        completed = getattr(self, '_completed_quarters', None)
        if completed is None:
            from db.save_system import get_completed_quarters
            student_id = getattr(self.main_menu, 'student_id', None)
            completed = get_completed_quarters(student_id)
            self._completed_quarters = completed
            self.completed_quarters = completed

        from core.font_manager import get_ui_scale
        _hs = get_ui_scale(self.width, self.height)
        hud_font = get_scaled_font("Comic Sans MS", 16, bold=True, width=self.width, height=self.height)
        # Draw Top HUD Stage Progress Tracker (Enlarged for Grade 2 with generous breathing room)
        num_cleared = min(3, sum(1 for q in ['quarter1', 'quarter2', 'quarter3'] if self.is_quarter_completed(q)))
        hud_w = int(420 * _hs)
        hud_h = max(int(44 * _hs), hud_font.get_height() + 14)
        hud_x = (self.width - hud_w) // 2
        hud_y = 12
        hud_rect = pygame.Rect(hud_x, hud_y, hud_w, hud_h)
        pygame.draw.rect(self.screen, (15, 23, 42), hud_rect, border_radius=10)
        pygame.draw.rect(self.screen, (255, 215, 0), hud_rect, 2, border_radius=10)

        if getattr(self, '_cached_num_cleared', None) != num_cleared:
            self._cached_num_cleared = num_cleared
            self._cached_t_surf = hud_font.render(f"Quarters Mastered: {num_cleared}/3", True, (241, 245, 249))
        self.screen.blit(self._cached_t_surf, (hud_x + int(18 * _hs), hud_y + (hud_h - self._cached_t_surf.get_height()) // 2))

        # 3 Golden Stars / Gem Medals (Native Vector Iconography Engine - Enlarged for Grade 2)
        from core.vector_icons import draw_vector_star
        star_x = hud_x + int(312 * _hs)
        for i in range(3):
            is_on = i < num_cleared
            cx = star_x + i * int(30 * _hs)
            cy = hud_y + hud_h // 2
            if is_on:
                draw_vector_star(self.screen, cx, cy, radius=8, color=(255, 215, 0), outline_color=(254, 240, 138))
            else:
                draw_vector_star(self.screen, cx, cy, radius=7, color=(51, 65, 85), outline_color=(71, 85, 105))

        # Draw Locked Notification Banner if active (Enlarged for Grade 2)
        if self.locked_portal_banner_timer > 0 and self.locked_portal_banner_msg:
            banner_font = get_font("Comic Sans MS", 16, bold=True)
            if getattr(self, '_cached_banner_msg', None) != self.locked_portal_banner_msg:
                self._cached_banner_msg = self.locked_portal_banner_msg
                msg_surf = banner_font.render(self.locked_portal_banner_msg, True, (254, 242, 242))
                sh_surf = banner_font.render(self.locked_portal_banner_msg, True, (0, 0, 0))
                bw = msg_surf.get_width() + 48
                bh = 44
                b_surf = pygame.Surface((bw, bh), pygame.SRCALPHA)
                b_surf.fill((15, 23, 42, 238))
                if getattr(self, 'barriers_lifted', False) and ("Lifted" in self.locked_portal_banner_msg or "Unlocked" in self.locked_portal_banner_msg):
                    border_color = (34, 197, 94)  # Emerald green for barriers lifted & stages unlocked
                elif "Restored" in self.locked_portal_banner_msg:
                    border_color = (245, 158, 11)  # Amber for barriers restored
                else:
                    border_color = (239, 68, 68)  # Ruby red for locked alerts
                pygame.draw.rect(b_surf, border_color, (0, 0, bw, bh), 2, border_radius=10)
                b_surf.blit(sh_surf, (25, 11))
                b_surf.blit(msg_surf, (24, 10))
                if pygame.display.get_surface() is not None:
                    try:
                        b_surf = b_surf.convert_alpha()
                    except Exception:
                        pass
                self._cached_banner_surf = b_surf

            bw, bh = self._cached_banner_surf.get_size()
            bx = (self.width - bw) // 2
            by = 62
            self.screen.blit(self._cached_banner_surf, (bx, by))

        # Reopen Grand Finale Button if all 3 terms completed (matches is_game_completed hitbox)
        if (num_cleared >= 3) and not self.grand_finale_active:
            btn_r = pygame.Rect(self.width - 180, 12, 160, 42)
            hov = btn_r.collidepoint(self.cursor_pos)
            bg = (245, 158, 11) if hov else (217, 119, 6)
            pygame.draw.rect(self.screen, bg, btn_r, border_radius=10)
            pygame.draw.rect(self.screen, (255, 255, 255), btn_r, 2, border_radius=10)
            btn_font = get_font("Comic Sans MS", 15, bold=True)
            btn_txt = btn_font.render("Victory Card", True, (255, 255, 255))
            self.screen.blit(btn_txt, btn_txt.get_rect(center=btn_r.center))

        # Draw Grand Finale Modal if active
        if self.grand_finale_active:
            self.draw_grand_finale_popup()

        # Draw Back to Menu Action Button (Bottom Right)
        if hasattr(self, 'back_button') and not self.is_dialogue_active():
            hov = self.back_button.collidepoint(self.cursor_pos)
            is_peace = (getattr(self, 'current_gesture', '') == "PEACE")
            bg = (30, 41, 59) if not (hov or is_peace) else (51, 65, 85)
            border_col = (148, 163, 184) if not (hov or is_peace) else ((34, 197, 94) if is_peace else (255, 215, 0))
            pygame.draw.rect(self.screen, bg, self.back_button, border_radius=10)
            pygame.draw.rect(self.screen, border_col, self.back_button, 2, border_radius=10)

            # Hold progress filling when peace sign is being held
            if is_peace:
                peace_start = getattr(self.main_menu, 'peace_start_time', 0) if self.main_menu else getattr(self, 'peace_start_time', 0)
                if peace_start > 0:
                    hold_time = time.time() - peace_start
                    pct = min(1.0, max(0.0, hold_time / getattr(self, 'CLICK_HOLD_TIME', 0.9)))
                    fill_w = int(self.back_button.width * pct)
                    if fill_w > 0:
                        full_size = (self.back_button.width, self.back_button.height)
                        if getattr(self, '_peace_fill_surf', None) is None or self._peace_fill_surf.get_size() != full_size:
                            s = pygame.Surface(full_size, pygame.SRCALPHA)
                            s.fill((34, 197, 94, 120))
                            if pygame.display.get_surface() is not None:
                                try:
                                    s = s.convert_alpha()
                                except Exception:
                                    pass
                            self._peace_fill_surf = s
                        self.screen.blit(self._peace_fill_surf, (self.back_button.x, self.back_button.y), (0, 0, fill_w, self.back_button.height))

            btn_font = get_font("Comic Sans MS", 13, bold=True)
            txt = btn_font.render("✌️ MENU [Peace]", True, (255, 255, 255) if not (hov or is_peace) else (255, 215, 0))
            self.screen.blit(txt, txt.get_rect(center=self.back_button.center))

            hint_font = get_font("Comic Sans MS", 11)
            hint_txt = hint_font.render("✌️ Peace: Main Menu", True, (148, 163, 184))
            self.screen.blit(hint_txt, (self.back_button.x + 8, self.back_button.y - 18))

        # Tactical Radar Mini-Map (Bottom Right, above menu button)
        if hasattr(self, 'minimap') and not self.is_dialogue_active() and not getattr(self, 'portal_transition_active', False):
            markers = []
            if hasattr(self, 'portals'):
                for p in self.portals:
                    markers.append({
                        "x": p.get_center_x(),
                        "y": p.get_center_y(),
                        "type": "portal",
                        "status": "unlocked",
                    })
            if getattr(self, 'npc_oldman_found', False):
                markers.append({"x": self.npc_oldman_x + TILE_SIZE // 2, "y": self.npc_oldman_y + TILE_SIZE // 2, "type": "npc", "label": "!"})
            if getattr(self, 'npc_bromen_found', False):
                markers.append({"x": self.npc_bromen_x + TILE_SIZE // 2, "y": self.npc_bromen_y + TILE_SIZE // 2, "type": "npc", "label": "!"})
            if getattr(self, 'npc_skeleton_found', False):
                markers.append({"x": self.npc_skeleton_x + TILE_SIZE // 2, "y": self.npc_skeleton_y + TILE_SIZE // 2, "type": "npc", "label": "!"})
            if getattr(self, 'npc_knight_found', False):
                markers.append({"x": self.npc_knight_x + TILE_SIZE // 2, "y": self.npc_knight_y + TILE_SIZE // 2, "type": "npc", "label": "!"})

            hold_pct = 0.0
            fist_start = getattr(self, 'fist_start_time', 0) or (getattr(self.main_menu, 'fist_start_time', 0) if self.main_menu else 0)
            if fist_start > 0:
                hold_pct = min(1.0, max(0.0, (time.time() - fist_start) / getattr(self, 'CLICK_HOLD_TIME', 0.9)))

            self.minimap.draw(
                surface=self.screen,
                player_pos=(self.player_x + TILE_SIZE // 2, self.player_y + TILE_SIZE // 2),
                camera_pos=(self.camera_x, self.camera_y),
                zoom=ZOOM,
                markers=markers,
                cursor_pos=self.cursor_pos,
                hold_pct=hold_pct,
            )

        # Info panel (toggled with 'I')
        if self.show_info:
            npc_status = []
            if self.npc_bromen_found:
                npc_status.append("Bromen")
            if self.npc_oldman_found:
                npc_status.append("Oldman")
            if self.npc_skeleton_found:
                npc_status.append("Skeleton")
            if self.npc_knight_found:
                npc_status.append("Knight")

            npc_text = ", ".join(npc_status) if npc_status else "None"

            info_lines = [
                f"Zoom: {ZOOM}x (Permanent)",
                f"Position: ({self.player_x // TILE_SIZE}, {self.player_y // TILE_SIZE})",
                f"Portals: {len(self.portals)}",
                f"NPCs: {npc_text}",
                f"Hand: {'YES' if self.hand_detected else 'NO'}",
                f"Gesture: {self.current_gesture}",
                f"Left Portal >> Term 1 (Geometry) | Up Portal >> Term 2 (Kalye)",
                f"Right Portal >> Term 3 (Monetary) | Down Portal >> Remedial Stage"
            ]

            y_offset = 95
            rendered_lines = [self.small_font.render(line, True, (255, 255, 255)) for line in info_lines]
            max_lw = max((t.get_width() for t in rendered_lines), default=120)
            panel_size = (max_lw + 12, len(rendered_lines) * 18 + 8)
            if getattr(self, '_info_panel_bg', None) is None or self._info_panel_bg.get_size() != panel_size:
                bg = pygame.Surface(panel_size)
                bg.set_alpha(180)
                bg.fill((0, 0, 0))
                if pygame.display.get_surface() is not None:
                    try:
                        bg = bg.convert()
                    except Exception:
                        pass
                self._info_panel_bg = bg
            self.screen.blit(self._info_panel_bg, (6, y_offset - 4))
            for text in rendered_lines:
                self.screen.blit(text, (10, y_offset))
                y_offset += 18

    # ============================================================
    # DRAW DIALOGUE BOX (Authentic GBA Pokemon Emerald Style)
    # ============================================================
    def draw_dialogue_box(self):
        if self.oldman_dialogue_state == 1 and 0 <= self.oldman_dialogue_index < len(self.dialogue_lines):
            speaker, text = self.dialogue_lines[self.oldman_dialogue_index]
        elif self.skeleton_dialogue_state == 1 and 0 <= self.skeleton_dialogue_index < len(self.skeleton_dialogue_lines):
            speaker, text = self.skeleton_dialogue_lines[self.skeleton_dialogue_index]
        elif self.knight_dialogue_state == 1 and 0 <= self.knight_dialogue_index < len(self.knight_dialogue_lines):
            speaker, text = self.knight_dialogue_lines[self.knight_dialogue_index]
        elif self.bromen_dialogue_state == 1 and 0 <= self.bromen_dialogue_index < len(self.bromen_dialogue_lines):
            speaker, text = self.bromen_dialogue_lines[self.bromen_dialogue_index]
        elif self.interactable_dialogue_state == 1 and self.active_interactable:
            lines = self.active_interactable.get("dialogue", [])
            if 0 <= self.interactable_dialogue_index < len(lines):
                speaker, text = lines[self.interactable_dialogue_index]
            else:
                return
        else:
            return

        from core.gba_dialogue import draw_gba_dialogue
        student_info = getattr(self.main_menu, 'selected_student', None) if hasattr(self, 'main_menu') and self.main_menu else None
        draw_gba_dialogue(
            screen=self.screen,
            screen_width=self.width,
            screen_height=self.height,
            speaker_name=speaker,
            text_content=text,
            char_index=self.dialogue_char_index,
            student_info=student_info,
            frame_counter=self.frame_counter,
            show_portrait=True
        )

    # ============================================================
    # HANDLE EVENT
    # ============================================================
    def handle_event(self, event):
        # Allow LoL camera to process middle mouse drag or Spacebar recentering
        self.lol_camera.handle_event(event)

        if getattr(self, 'portal_transition_active', False):
            return "handled"

        if getattr(self, 'summative_modal_active', False):
            if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                self.handle_summative_modal_click(event.pos)
                return "handled"
            elif event.type == pygame.MOUSEMOTION:
                self.cursor_pos = event.pos
                return "handled"
            elif event.type == pygame.KEYDOWN:
                if event.key in [pygame.K_ESCAPE, pygame.K_BACKSPACE]:
                    self.close_summative_modal()
                    return "handled"
                elif event.key in [pygame.K_1, pygame.K_KP1]:
                    if len(self.summative_modal_cards) >= 1:
                        c = self.summative_modal_cards[0]
                        if c.get("rect"):
                            self.handle_summative_modal_click(c["rect"].center)
                    return "handled"
                elif event.key in [pygame.K_2, pygame.K_KP2]:
                    if len(self.summative_modal_cards) >= 2:
                        c = self.summative_modal_cards[1]
                        if c.get("rect"):
                            self.handle_summative_modal_click(c["rect"].center)
                    return "handled"
                elif event.key in [pygame.K_3, pygame.K_KP3]:
                    if len(self.summative_modal_cards) >= 3:
                        c = self.summative_modal_cards[2]
                        if c.get("rect"):
                            self.handle_summative_modal_click(c["rect"].center)
                    return "handled"
                elif event.key in [pygame.K_4, pygame.K_KP4]:
                    if len(self.summative_modal_cards) >= 4:
                        c = self.summative_modal_cards[3]
                        if c.get("rect"):
                            self.handle_summative_modal_click(c["rect"].center)
                    return "handled"
                elif event.key in [pygame.K_RETURN, pygame.K_SPACE]:
                    # Activate hovered card, or first ready card
                    clicked = False
                    for c in self.summative_modal_cards:
                        if c.get("rect") and c["rect"].collidepoint(self.cursor_pos):
                            self.handle_summative_modal_click(c["rect"].center)
                            clicked = True
                            break
                    if not clicked and hasattr(self, '_summ_modal_close_rect') and self._summ_modal_close_rect and self._summ_modal_close_rect.collidepoint(self.cursor_pos):
                        self.close_summative_modal()
                        clicked = True
                    if not clicked and hasattr(self, '_summ_modal_back_rect') and self._summ_modal_back_rect and self._summ_modal_back_rect.collidepoint(self.cursor_pos):
                        self.close_summative_modal()
                        clicked = True
                    return "handled"
                elif (event.key in [pygame.K_u, pygame.K_F8, pygame.K_F9]
                      or ((event.mod & (pygame.KMOD_CTRL | pygame.KMOD_SHIFT)) and event.key in [pygame.K_b, pygame.K_c])):
                    self.barriers_lifted = not getattr(self, 'barriers_lifted', False)
                    self._refresh_summative_modal_data()
                    return "handled"
            return "handled"

        if self.grand_finale_active:
            if event.type == pygame.KEYDOWN and event.key in [pygame.K_ESCAPE, pygame.K_SPACE, pygame.K_RETURN]:
                self.grand_finale_active = False
                self.grand_finale_dismissed = True
                return "handled"
            if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                self.trigger_click(event.pos)
                return "handled"

        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            if hasattr(self, 'back_button') and self.back_button.collidepoint(event.pos):
                return self.return_to_main_menu()
            if not self.hand_detected or self.current_gesture == "NO HAND":
                self.cursor_pos = event.pos
            res = self.trigger_click(event.pos)
            if res == "back":
                return "back"
            return "handled"
        elif event.type == pygame.MOUSEMOTION:
            if not self.hand_detected or self.current_gesture == "NO HAND":
                self.cursor_pos = event.pos

        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_m:
                if hasattr(self, 'minimap'):
                    self.minimap.toggle()
                    if hasattr(self.main_menu, 'audio_manager') and self.main_menu.audio_manager:
                        self.main_menu.audio_manager.play_sfx("click")
                    return "minimap_toggle"

            # Shortcut: Unlock All Stages & Portals (U, Ctrl+U, Ctrl+Shift+U, F8, F9, Ctrl+Shift+B, Ctrl+B)
            mods = pygame.key.get_mods() if hasattr(pygame.key, 'get_mods') else 0
            event_mod = getattr(event, 'mod', 0)
            combined_mod = mods | event_mod
            ctrl_pressed = bool(combined_mod & pygame.KMOD_CTRL)
            shift_pressed = bool(combined_mod & pygame.KMOD_SHIFT)

            pressed_keys = pygame.key.get_pressed() if hasattr(pygame.key, 'get_pressed') else None
            if pressed_keys is not None:
                if pressed_keys[pygame.K_LCTRL] or pressed_keys[pygame.K_RCTRL]:
                    ctrl_pressed = True
                if pressed_keys[pygame.K_LSHIFT] or pressed_keys[pygame.K_RSHIFT]:
                    shift_pressed = True

            is_unlock_shortcut = (
                event.key in [pygame.K_u, pygame.K_F7, pygame.K_F8, pygame.K_F9, pygame.K_F10]
                or ((ctrl_pressed or shift_pressed) and event.key in [pygame.K_b, pygame.K_c, pygame.K_o])
                or (not getattr(self, 'dialogue_active_key', None) and event.key == pygame.K_u)
            )

            if is_unlock_shortcut:
                self.barriers_lifted = not getattr(self, 'barriers_lifted', False)
                if self.barriers_lifted:
                    print("[STAGE SELECT CHEAT] Unlock All Stages shortcut activated: All Quarters (1-4) & Portals Unlocked!")
                    self.locked_portal_banner_msg = "Shortcut: All Stages & Portals Unlocked! (Q1-Q4)"
                    if hasattr(self.main_menu, 'audio_manager') and self.main_menu.audio_manager:
                        self.main_menu.audio_manager.play_sfx("success")
                else:
                    print("[STAGE SELECT CHEAT] Unlock shortcut toggled off: Barriers & Progression Restored!")
                    self.locked_portal_banner_msg = "Shortcut: Stage Barriers & Progression Restored!"
                    if hasattr(self.main_menu, 'audio_manager') and self.main_menu.audio_manager:
                        self.main_menu.audio_manager.play_sfx("snap")
                self.locked_portal_banner_timer = 3.0
                return "barriers_toggled"

            if event.key in [pygame.K_SPACE, pygame.K_RETURN]:
                if self.advance_dialogue():
                    return "dialogue_advance"

                # Trigger nearby interactive element if present (and not standing off from just finishing)
                if self.nearby_interactable and self.interactable_dialogue_state == 0 and (getattr(self, 'interactable_standoff', None) != self.nearby_interactable.get("id")):
                    self.trigger_interactable(self.nearby_interactable)
                    return "interactable_triggered"

                # If standing on a portal, allow Space/Enter to enter
                current_portal = None
                for portal in self.portals:
                    if portal.contains_position(self.player_x, self.player_y):
                        current_portal = portal
                        break
                if current_portal and self.teleport_cooldown <= 0:
                    if current_portal.direction == 'left':
                        if self.oldman_dialogue_state >= 2 or self.is_quarter_completed('quarter1') or getattr(self, 'barriers_lifted', False):
                            self.open_summative_modal(1)
                            return "quarter_entered"
                        elif self.oldman_dialogue_state == 0:
                            self.locked_portal_banner_msg = "Talk to the Old Man first to unlock Term 1!"
                            self.locked_portal_banner_timer = 2.0
                    elif current_portal.direction == 'up':
                        if not self.is_quarter_unlocked('quarter2'):
                            self.locked_portal_banner_msg = "Complete all available Term 1 assessments to unlock Term 2!"
                            self.locked_portal_banner_timer = 2.0
                        elif self.knight_dialogue_state >= 2 or self.is_quarter_completed('quarter2') or getattr(self, 'barriers_lifted', False):
                            self.open_summative_modal(2)
                            return "quarter_entered"
                        elif self.knight_dialogue_state == 0:
                            self.locked_portal_banner_msg = "Talk to the Knight first to unlock Term 2!"
                            self.locked_portal_banner_timer = 2.0
                    elif current_portal.direction == 'right':
                        if not self.is_quarter_unlocked('quarter3'):
                            self.locked_portal_banner_msg = "Complete all available Term 2 assessments to unlock Term 3!"
                            self.locked_portal_banner_timer = 2.0
                        elif self.skeleton_dialogue_state >= 2 or self.is_quarter_completed('quarter3') or getattr(self, 'barriers_lifted', False):
                            self.open_summative_modal(3)
                            return "quarter_entered"
                        elif self.skeleton_dialogue_state == 0:
                            self.locked_portal_banner_msg = "Talk to the Skeleton first to unlock Term 3!"
                            self.locked_portal_banner_timer = 2.0
                    elif current_portal.direction == 'down':
                        self.locked_portal_banner_msg = "The Remedial Stage is currently closed."
                        self.locked_portal_banner_timer = 2.0

            if event.key == pygame.K_ESCAPE:
                return self.return_to_main_menu()
            elif event.key == pygame.K_i:
                self.show_info = not self.show_info
        return None

    # ============================================================
    # GRAND FINALE CEREMONY POPUP
    # ============================================================
    def draw_grand_finale_popup(self):
        # 1. Semi-transparent backdrop overlay
        if self._dim_overlay is None or self._dim_overlay.get_size() != (self.width, self.height):
            self._dim_overlay = pygame.Surface((self.width, self.height), pygame.SRCALPHA)
            self._dim_overlay.fill((0, 0, 0, 205))
        self.screen.blit(self._dim_overlay, (0, 0))

        # 2. Render Confetti & Celebration Sparkles
        for p in self.confetti_particles:
            pygame.draw.circle(self.screen, p["color"], (int(p["x"]), int(p["y"])), p["size"])

        # 3. Centered Victory Modal Card
        card_w, card_h = 760, 520
        card_x = (self.width - card_w) // 2
        card_y = (self.height - card_h) // 2
        card_rect = pygame.Rect(card_x, card_y, card_w, card_h)
        pygame.draw.rect(self.screen, (15, 23, 42), card_rect, border_radius=18)
        pygame.draw.rect(self.screen, (255, 215, 0), card_rect, 4, border_radius=18)

        # Fonts
        t_font = pygame.font.SysFont("Comic Sans MS", 25, bold=True)
        sub_font = pygame.font.SysFont("Comic Sans MS", 15)
        row_font = pygame.font.SysFont("Comic Sans MS", 16, bold=True)

        # Title Header
        title = t_font.render("QUEST COMPLETE: GRAND CHAMPION!", True, (255, 215, 0))
        self.screen.blit(title, title.get_rect(center=(card_x + card_w // 2, card_y + 38)))

        sub = sub_font.render("Outstanding achievement! You have mastered all 3 Terms of Cognitive Maze!", True, (226, 232, 240))
        self.screen.blit(sub, sub.get_rect(center=(card_x + card_w // 2, card_y + 70)))

        # Summary rows for Terms 1-3
        quarters_info = [
            ("quarter1", "Term 1: Geometry Forest", "Shapes & Composite Figures"),
            ("quarter2", "Term 2: Barangay Kalye", "Money & Word Problems"),
            ("quarter3", "Term 3: Monetary Desert", "Equal Groups & Fractions"),
        ]

        row_y = card_y + 98
        total_pts = 0
        for qid, title_str, desc_str in quarters_info:
            qdata = self.completed_quarters.get(qid, {})
            score = qdata.get("score", 100)
            pct = qdata.get("percentage", 100.0)
            total_pts += score

            row_rect = pygame.Rect(card_x + 30, row_y, card_w - 60, 60)
            pygame.draw.rect(self.screen, (30, 41, 59), row_rect, border_radius=10)
            pygame.draw.rect(self.screen, (51, 65, 85), row_rect, 1, border_radius=10)

            lbl_surf = row_font.render(f"{title_str}  ({desc_str})", True, (248, 250, 252))
            self.screen.blit(lbl_surf, (card_x + 45, row_y + 10))

            val_str = f"[Cleared]  Score: {score} pts  ({pct:.0f}%)"
            val_surf = sub_font.render(val_str, True, (255, 215, 0))
            self.screen.blit(val_surf, (card_x + 45, row_y + 34))

            row_y += 66

        # Total Cumulative Mastery Summary
        total_txt = row_font.render(f"Cumulative Score: {total_pts} / 300 pts   -   Rank: Cognitive Master (Master Tier)", True, (52, 211, 153))
        self.screen.blit(total_txt, total_txt.get_rect(center=(card_x + card_w // 2, card_y + 398)))

        # Close / Celebrate Button
        btn_rect = pygame.Rect(card_x + (card_w - 320) // 2, card_y + 445, 320, 50)
        hov = btn_rect.collidepoint(self.cursor_pos)
        bg = (34, 197, 94) if hov else (22, 163, 74)
        pygame.draw.rect(self.screen, bg, btn_rect, border_radius=12)
        pygame.draw.rect(self.screen, (134, 239, 172), btn_rect, 2, border_radius=12)
        btn_lbl = row_font.render("Celebrate & Explore!", True, (255, 255, 255))
        self.screen.blit(btn_lbl, btn_lbl.get_rect(center=btn_rect.center))

    # ============================================================
    # CLEANUP
    # ============================================================
    def cleanup(self):
        self._bg_map_surface = None
        self._fg_obstacles_surface = None
        if hasattr(self, '_scaled_tile_cache'):
            self._scaled_tile_cache.clear()
        if hasattr(self, '_scaled_sprite_cache'):
            self._scaled_sprite_cache.clear()
        from core.font_manager import trim_transient_font_caches
        trim_transient_font_caches()
        cv2.destroyAllWindows()


StageSelectScreen = StageSelect
