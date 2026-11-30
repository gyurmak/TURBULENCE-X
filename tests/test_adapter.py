import unittest
from types import SimpleNamespace

from turbulence_x import AbsoluteFlightAdapter, AdapterConfig, TurbulenceFrame


class AdapterTests(unittest.TestCase):
    def test_mailbox_order_is_yaw_pitch_roll(self):
        adapter = AbsoluteFlightAdapter(seed=3)
        frame = TurbulenceFrame(roll=0.1, pitch=0.2, yaw=-0.1, active=True)
        out = adapter.apply_mailbox((0, 0, 0, 0, 0, 0), frame)
        self.assertEqual(out[:3], (-0.1, 0.2, 0.1))

    def test_air_terms_add_pitch_yaw_only(self):
        adapter = AbsoluteFlightAdapter(adapter_config=AdapterConfig(pitch_rate_scale=0.1, yaw_rate_scale=0.2))
        frame = TurbulenceFrame(pitch=0.5, yaw=-0.25, active=True)
        out = adapter.apply_air_terms((1.0, 0.8, 0.2, 0.1), frame)
        self.assertEqual(out, (1.0, 0.8, 0.25, 0.05))

    def test_runtime_requires_fresh_planetary_data(self):
        adapter = AbsoluteFlightAdapter(seed=2)
        runtime = SimpleNamespace(flight_consumer=SimpleNamespace(latest={
            "admitted": True, "planetary": {"tick": 1000, "altitude": 500.0}
        }))
        frame = adapter.sample_runtime(runtime, now_ms=1100, now_seconds=1.1, active=True)
        self.assertTrue(frame.active)
        stale = adapter.sample_runtime(runtime, now_ms=2000, now_seconds=2.0, active=True)
        self.assertFalse(stale.active)


if __name__ == "__main__":
    unittest.main()
