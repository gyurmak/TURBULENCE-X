# TURBULENCE X — Absolute Flight integration project

**Version:** 0.1.0 (integration prototype)  
**Status:** pure turbulence core and adapter contract prepared; not yet wired into Absolute Flight.

TURBULENCE X is an atmospheric disturbance model for No Man's Sky. This project ports the tested signal-generation behaviour from the user's v3.9 prototype into a clean Python module that can be called by Absolute Flight's in-process runtime.

## What is included

- `turbulence_x/core.py` — pure, testable signal engine; no game-memory access.
- `turbulence_x/absolute_flight_adapter.py` — adapter for Absolute Flight's published planetary telemetry and six-axis mailbox / additive-air terms.
- `tests/` — offline tests for altitude fade, deterministic output, bounds, stale telemetry and axis mapping.
- `docs/ABSOLUTE_FLIGHT_INTEGRATION.md` — proposed host-side wiring points and maintainer review notes.

## Preserved v3.9 behaviour

- Independent smooth random signals for roll, pitch and yaw.
- Slow anti-drift bias cancellation on the smooth layer.
- Faster, irregular gust layer while storm intensity is present.
- Storm-state levels: `0 -> 0.00`, `1 -> 0.18`, `2 -> 0.62`, `3 -> 1.00`, `4 -> 0.22`.
- Storm multiplier: `1.0 + 1.2 * storm_level`.
- Planet proximity envelope: full strength through 12,000u, smooth fade to zero at 20,000u; no effect outside -1,000u..20,000u.
- Default amplitudes retained from v3.9: roll `0.16`, pitch `0.08`, yaw `0.05`.

## Important integration boundary

The v3.9 executable patcher is **not** included in this package. It attaches to `NMS.exe`, writes native code/data and uses build-specific RVAs. Those operations must not be carried into the Absolute Flight plugin as a second hook owner.

The current Absolute Flight source has its own additive-rotation owner and already publishes fresh planetary altitude/density to the flight consumer. The adapter uses that published state. Storm-state acquisition is injected as a provider; if no provider is supplied, it safely uses calm state `0` (baseline turbulence remains available). The current public AF source inspected for this prototype does not expose a supported storm-state provider to third-party modules.

The pitch/yaw conversion into AF's angular-rate air terms is configurable and has **not** been live-flight calibrated. Do not enable those values in a live game until the AF maintainer has reviewed the integration and the scale has been tested in short, controlled flights.

## Offline tests

From this folder:

```powershell
py -m unittest discover -s tests -v
```

No `pymem`, `psutil`, pyMHF, NMS process or Windows API is required to run the tests.

## License

No license is assigned yet. The repository owner should choose one before public release or accepting outside contributions.
