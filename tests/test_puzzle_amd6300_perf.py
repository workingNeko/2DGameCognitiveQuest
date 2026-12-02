import os
import unittest
from unittest.mock import patch

os.environ["SDL_VIDEODRIVER"] = "dummy"
os.environ["SDL_AUDIODRIVER"] = "dummy"

import pygame

pygame.init()
pygame.font.init()
screen = pygame.display.set_mode((1280, 720))

from core.font_manager import install_font_cache
install_font_cache()

from screens.main_menu import MainMenu
from screens.quarter1 import Quarter1
from screens.quarter2 import Quarter2
from screens.quarter3 import Quarter3
from screens.quarter4 import Quarter4


class TestPuzzleAmd6300Optimization(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.menu = MainMenu(screen, enable_camera=False)
        cls.menu.selected_student = {"id": 1, "student_id": "S-1", "first_name": "Alex", "last_name": "Reyes"}
        cls.menu.student_id = "S-1"

    def _make_q1(self, map_name="map1.txt"):
        q1 = Quarter1(screen, self.menu, map_name)
        q1.instruction_modal.hide()
        q1.title_active = False
        q1.init_puzzle()
        q1.puzzle_active = True
        return q1

    def _make_q2(self):
        q2 = Quarter2(screen, self.menu, "map4.txt")
        q2.instruction_modal.hide()
        q2.title_active = False
        q2.init_currency_matching_puzzle()
        q2.currency_puzzle_active = True
        q2.guardian_knight_state = 3
        return q2

    def _make_q3(self):
        q3 = Quarter3(screen, self.menu, "map7.txt")
        q3.instruction_modal.hide()
        q3.title_active = False
        q3.init_fraction_match()
        q3.fraction_match_active = True
        q3.solar_array_puzzle_active = True
        q3.guardian_skeleton_state = 3
        return q3

    def _make_q4(self, map_name="map10.txt"):
        q4 = Quarter4(screen, self.menu, map_name)
        q4.instruction_modal.hide()
        q4.title_active = False
        q4.key_puzzle_active = True
        if getattr(q4, "is_map12", False):
            q4.init_addition_puzzle()
        else:
            q4.init_key_puzzle()
        return q4

    def test_frozen_backdrop_snapshot_skips_world_redraw_across_all_quarters(self):
        """While a puzzle is open, Frame 2+ must reuse _puzzle_backdrop_surf instead of re-rendering the map."""
        cases = [
            ("Q1 Jigsaw", self._make_q1("map1.txt"), "puzzle_active"),
            ("Q1 Shape", self._make_q1("map2.txt"), "puzzle_active"),
            ("Q2 Currency", self._make_q2(), "currency_puzzle_active"),
            ("Q3 Fraction", self._make_q3(), "fraction_match_active"),
            ("Q4 KeyLock", self._make_q4("map10.txt"), "key_puzzle_active"),
            ("Q4 Addition", self._make_q4("map12.txt"), "key_puzzle_active"),
        ]
        for label, scr, flag in cases:
            with self.subTest(puzzle=label):
                # Frame 1 captures backdrop snapshot
                scr.draw()
                self.assertIsNotNone(
                    getattr(scr, "_puzzle_backdrop_surf", None),
                    f"{label} did not capture _puzzle_backdrop_surf on frame 1",
                )
                # Poison _bg_map_surface with bright magenta; Frame 2 must NOT read _bg_map_surface
                orig_bg = scr._bg_map_surface
                poison = pygame.Surface(orig_bg.get_size())
                poison.fill((255, 0, 255))
                scr._bg_map_surface = poison
                scr.draw()
                # Corner pixel (2, 2) is dimmed background outside centered puzzle box
                px = screen.get_at((2, 2))[:3]
                self.assertNotEqual(
                    px,
                    (255, 0, 255),
                    f"{label} re-blitted _bg_map_surface on puzzle frame 2 instead of using _puzzle_backdrop_surf",
                )
                # Closing puzzle must clear snapshot so world resumes normal rendering
                scr._bg_map_surface = orig_bg
                setattr(scr, flag, False)
                if hasattr(scr, "solar_array_puzzle_active"):
                    scr.solar_array_puzzle_active = False
                    scr.fraction_bakery_active = False
                    scr.guardian_skeleton_state = 0
                if hasattr(scr, "emblem_puzzle_active"):
                    scr.emblem_puzzle_active = False
                scr.draw()
                self.assertIsNone(
                    getattr(scr, "_puzzle_backdrop_surf", None),
                    f"{label} did not clear _puzzle_backdrop_surf after puzzle closed",
                )
                scr.cleanup()

    def test_zero_per_frame_surface_allocations_while_dragging_puzzle_pieces(self):
        """Active piece dragging across steady-state puzzle frames must allocate 0 new pygame.Surface objects."""
        q1_jig = self._make_q1("map1.txt")
        if q1_jig.puzzle_pieces:
            q1_jig.dragged_piece = q1_jig.puzzle_pieces[0]

        q1_shp = self._make_q1("map2.txt")
        if q1_shp.puzzle_pieces:
            q1_shp.dragged_piece = q1_shp.puzzle_pieces[0]

        q2 = self._make_q2()
        if q2.currency_puzzle_pieces:
            q2.dragged_currency_piece = q2.currency_puzzle_pieces[0]

        q3 = self._make_q3()
        if q3.fraction_match_pieces:
            q3.dragged_fraction_piece = q3.fraction_match_pieces[0]

        q4_key = self._make_q4("map10.txt")
        if q4_key.key_puzzle_pieces:
            q4_key.dragged_key = q4_key.key_puzzle_pieces[0]

        q4_add = self._make_q4("map12.txt")
        if q4_add.addition_pieces:
            q4_add.dragged_addition_piece = q4_add.addition_pieces[0]

        real_surface = pygame.Surface
        alloc_counts = {}

        for label, scr in [
            ("Q1 Jigsaw", q1_jig),
            ("Q1 Shape", q1_shp),
            ("Q2 Currency", q2),
            ("Q3 Fraction", q3),
            ("Q4 KeyLock", q4_key),
            ("Q4 Addition", q4_add),
        ]:
            # Warm up caches for 2 frames (frame 1 backdrop + static panel/glow caches)
            scr.cursor_pos = (640, 360)
            scr.draw()
            scr.draw()

            count = 0

            def counting_surface(*args, **kwargs):
                nonlocal count
                count += 1
                return real_surface(*args, **kwargs)

            with patch.object(pygame, "Surface", side_effect=counting_surface):
                for step in range(8):
                    scr.frame_counter += 1
                    scr.cursor_pos = (500 + step * 15, 320 + step * 5)
                    scr.draw()

            alloc_counts[label] = count
            scr.cleanup()

        for label, cnt in alloc_counts.items():
            self.assertEqual(
                cnt,
                0,
                f"{label} allocated {cnt} new pygame.Surface instance(s) over 8 steady-state drag frames",
            )


if __name__ == "__main__":
    unittest.main()
