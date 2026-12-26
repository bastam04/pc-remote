"""Tests for monitors in HDR mode: the colors, turned monitors, and what happens when Windows says no.

The drawing runs in software on made up pictures, so no HDR monitor is needed and nothing of your screen is read.
"""
import ctypes
import struct
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
import hdr  # noqa: E402

WHITE = 4.25  # normal white at 340 nits


def light(v):
    """How bright an sRGB color value (0 to 255) is, from 0 to 1."""
    v /= 255
    return v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4


class Drawing(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.painter = hdr.Painter(software=True)

    @classmethod
    def tearDownClass(cls):
        cls.painter.close()

    def draw(self, pixels, width, to=None, desk=None, turned=1, white=WHITE):
        """pixels are (r, g, b) where 1 is 80 nits. Gives back rows of (r, g, b) from 0 to 255."""
        height = len(pixels) // width
        raw = b"".join(struct.pack("<4e", *p, 1) for p in pixels)

        class Start(ctypes.Structure):
            _fields_ = [("data", ctypes.c_char_p), ("row", ctypes.c_uint), ("all", ctypes.c_uint)]

        texture = self.painter.texture(width, height, hdr.FLOAT16, 0, 8, 0, ctypes.byref(Start(raw, width * 8, 0)))
        view = self.painter.view(texture)
        try:
            desk = desk or (width, height)
            to = to or desk
            out = self.painter.draw(view, desk, to, white, turned)
        finally:
            hdr.release(view)
            hdr.release(texture)
        self.assertEqual(len(out), to[0] * to[1] * 4)
        return [[tuple(out[(y * to[0] + x) * 4 + c] for c in (2, 1, 0)) for x in range(to[0])] for y in range(to[1])]

    def test_normal_colors_stay_exactly_the_same(self):
        for white in (1.0, WHITE, 6.0):
            row = self.draw([(light(v) * white, light(255 - v) * white, light(v // 2) * white) for v in range(256)], 256, white=white)[0]
            for v, (r, g, b) in enumerate(row):
                self.assertLessEqual(max(abs(r - v), abs(g - (255 - v)), abs(b - v // 2)), 1, (white, v))

    def test_bright_parts_keep_their_color(self):
        orange, red, white, sun = self.draw([(2.5 * WHITE, 1.1 * WHITE, .1 * WHITE), (2 * WHITE, .3 * WHITE, 0), (3 * WHITE,) * 3, (60000,) * 3], 4)[0]
        self.assertEqual(white, (255, 255, 255))
        self.assertEqual(sun, (255, 255, 255))
        self.assertEqual(orange[0], 255)
        self.assertTrue(120 < orange[2] + 40 < orange[1] < 215, orange)  # still orange, not yellow
        self.assertTrue(red[2] < red[1] < 150, red)                      # still red

    def test_colors_outside_the_normal_range_are_not_strange(self):
        got = self.draw([(-.5, WHITE, -.2), (-1, -1, -1)], 2)[0]
        self.assertEqual(got, [(0, 255, 0), (0, 0, 0)])
        self.assertEqual(self.draw([(float("inf"),) * 3], 1)[0][0], (255, 255, 255))

    def test_smaller_pictures_are_the_average(self):
        half = self.draw([(0,) * 3, (WHITE,) * 3] * 2, 2, to=(1, 1))[0][0]
        self.assertTrue(all(126 <= v <= 129 for v in half), half)
        # 3 to 2: each pixel is one and a half old ones
        a, b = self.draw([(0,) * 3, (WHITE,) * 3, (0,) * 3], 3, to=(2, 1))[0]
        self.assertTrue(all(83 <= v <= 87 for v in a + b), (a, b))

    def test_turned_monitors(self):
        # Windows hands over the picture as the panel has it: 3 wide and 2 high
        a, b, c, d, e, f = colors = [(light(v) * WHITE,) * 3 for v in (0, 50, 100, 150, 200, 250)]
        flat = lambda rows: [[round(p[0] / 50) for p in row] for row in rows]
        self.assertEqual(flat(self.draw(colors, 3)), [[0, 1, 2], [3, 4, 5]])
        self.assertEqual(flat(self.draw(colors, 3, desk=(2, 3), turned=2)), [[3, 0], [4, 1], [5, 2]])
        self.assertEqual(flat(self.draw(colors, 3, turned=3)), [[5, 4, 3], [2, 1, 0]])
        self.assertEqual(flat(self.draw(colors, 3, desk=(2, 3), turned=4)), [[2, 5], [1, 4], [0, 3]])

    def test_changing_the_size_again_and_again(self):
        for w in (3, 7, 16, 3):
            self.assertEqual(self.draw([(WHITE,) * 3] * 256, 16, to=(w, w)), [[(255, 255, 255)] * w] * w)


class WhenToUseIt(unittest.TestCase):
    def setUp(self):
        hdr.open_monitors.clear()
        hdr.failed.clear()
        hdr.looked = -hdr.LOOK_AGAIN
        self.levels = {"ONE": WHITE}
        self.monitor = MagicMock()
        self.monitor.return_value.grab.return_value = b"picture"
        for p in (patch.object(hdr, "white_levels", lambda: self.levels), patch.object(hdr, "Monitor", self.monitor),
                  patch.object(hdr, "LOOK_AGAIN", 0), patch("builtins.print")):
            p.start()
            self.addCleanup(p.stop)

    def grab(self, name="ONE"):
        return hdr.grab(name, (4, 4), (2, 2))

    def test_only_monitors_in_hdr_mode(self):
        self.assertEqual(self.grab(), b"picture")
        self.assertIsNone(self.grab("TWO"))
        self.monitor.assert_called_once_with("ONE")

    def test_the_switch_in_windows_is_followed(self):
        self.grab()
        self.levels = {}
        self.assertIsNone(self.grab())
        self.monitor.return_value.close.assert_called_once()
        self.levels = {"ONE": 2.5}
        self.assertEqual(self.grab(), b"picture")
        self.monitor.return_value.grab.assert_called_with((4, 4), (2, 2), 2.5)

    def test_a_lost_picture_is_opened_again_at_once(self):
        self.grab()
        self.monitor.return_value.grab.side_effect = [OSError("0x887A0026"), b"new"]
        self.assertEqual(self.grab(), b"new")
        self.assertEqual(self.monitor.call_count, 2)

    def test_the_usual_way_when_it_does_not_work(self):
        self.monitor.side_effect = OSError("0x80070005")
        self.assertIsNone(self.grab())
        self.assertIsNone(self.grab())
        self.assertEqual(self.monitor.call_count, 1)  # not tried again for every picture
        hdr.failed["ONE"] = 0, 0
        self.monitor.side_effect = None
        self.assertEqual(self.grab(), b"picture")

    def test_a_short_refusal_after_it_worked_is_over_soon(self):
        self.grab()
        self.monitor.return_value.grab.side_effect = OSError("0x887A0026")
        self.monitor.side_effect = OSError("0x887A0025")
        with patch.object(hdr, "SOON", 0):
            self.assertIsNone(self.grab())
            self.monitor.side_effect = self.monitor.return_value.grab.side_effect = None
            self.assertEqual(self.grab(), b"picture")
        self.assertEqual(hdr.failed, {})

    def test_it_does_not_try_quickly_for_ever(self):
        self.grab()
        self.monitor.return_value.grab.side_effect = self.monitor.side_effect = OSError("0x887A0025")
        with patch.object(hdr, "SOON", 0):
            for _ in range(50):
                self.assertIsNone(self.grab())
        self.assertLess(self.monitor.call_count, hdr.TRIES + 4)

    def test_hdr_turned_off_while_watching(self):
        with patch.object(hdr, "LOOK_AGAIN", 100):
            self.grab()
            self.levels = {}  # the old brightness is still remembered when Windows takes the picture away
            self.monitor.return_value.grab.side_effect = OSError("0x887A0026")
            self.assertIsNone(self.grab())
        self.assertEqual(self.monitor.call_count, 1)

    def test_a_monitor_nobody_looks_at_is_let_go(self):
        self.grab()
        with patch.object(hdr, "UNUSED", -1):
            self.assertIsNone(self.grab("TWO"))
        self.assertEqual(hdr.open_monitors, {})
        self.monitor.return_value.close.assert_called_once()

    def test_closing_lets_go_of_everything(self):
        self.grab()
        hdr.close()
        self.monitor.return_value.close.assert_called_once()
        self.assertEqual(hdr.open_monitors, {})

    def test_asking_windows_never_fails(self):
        self.assertIsInstance(WHITE_LEVELS(), dict)


WHITE_LEVELS = hdr.white_levels  # the real one, before the tests replace it

if __name__ == "__main__":
    unittest.main()
