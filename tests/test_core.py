import unittest

from turbulence_x import TurbulenceConfig, TurbulenceEngine, strength_from_altitude


class CoreTests(unittest.TestCase):
    def test_altitude_envelope(self):
        self.assertEqual(strength_from_altitude(0), 1.0)
        self.assertEqual(strength_from_altitude(12000), 1.0)
        self.assertAlmostEqual(strength_from_altitude(16000), 0.5)
        self.assertEqual(strength_from_altitude(20000), 0.0)
        self.assertEqual(strength_from_altitude(float("nan")), 0.0)

    def test_outputs_are_bounded_and_deterministic(self):
        a = TurbulenceEngine(seed=1234)
        b = TurbulenceEngine(seed=1234)
        for i in range(1, 2000):
            now = i / 60.0
            state = 3 if i > 500 else 0
            fa = a.update(now=now, altitude=500.0, storm_state=state)
            fb = b.update(now=now, altitude=500.0, storm_state=state)
            self.assertEqual(fa, fb)
            for value in (fa.roll, fa.pitch, fa.yaw):
                self.assertLessEqual(abs(value), 0.95)

    def test_space_and_inactive_are_zero(self):
        engine = TurbulenceEngine(seed=1)
        self.assertFalse(engine.update(now=1.0, altitude=25000).active)
        frame = engine.update(now=2.0, altitude=100.0, active=False)
        self.assertFalse(frame.active)
        self.assertEqual((frame.roll, frame.pitch, frame.yaw), (0.0, 0.0, 0.0))

    def test_config_rejects_out_of_range(self):
        with self.assertRaises(ValueError):
            TurbulenceConfig(roll_amplitude=0.5)


if __name__ == "__main__":
    unittest.main()
