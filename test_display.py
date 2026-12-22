import unittest
from app import display_scale


class DisplayScaleTests(unittest.TestCase):
    def test_windows_dpi_and_available_space(self):
        self.assertEqual(display_scale(96, 1920, 1080), 1)
        self.assertEqual(display_scale(144, 2560, 1440), 1.5)
        self.assertAlmostEqual(display_scale(192, 1920, 1080), 970 / 720)
        self.assertEqual(display_scale(0, 2560, 1440), 1)
