# Absolute Flight integration proposal

This is a maintainer-facing proposal, not a patch against the AF repository. It intentionally leaves AF's native hook ownership, executable guards, leases and restoration paths untouched.

## Verified current-source touchpoints

The inspected Absolute Flight source currently:

1. Runs the flight worker in `absolute_hotas.py::_run` at approximately 4 ms intervals.
2. Builds the six-axis mailbox in `FlightControl.step`; `MAILBOX_ORDER` is `('yaw', 'pitch', 'roll', 'throttle', 'strafe-lateral', 'strafe-vertical')`.
3. Publishes that tuple to `self.box.publish(...)` after its watchdog/fail-safe handling.
4. Runs `additive_rotation.worker_tick(...)` in the same worker.
5. Uses `additive_rotation.air_state(...)` to produce `(nose_authority_scale, damping, pitch_rate, yaw_rate)` from fresh `flight_consumer.latest['planetary']` data.
6. Uses `planetary_flight.planet_state(...)` to provide altitude and atmospheric density to the admitted planetary flight consumer.

Relevant source files: `mod/release/absolute_hotas.py`, `mod/hotas_control.py`, `mod/additive_rotation.py`, and `mod/planetary_flight.py` in SultanDesync/AbsoluteFlight.

## Proposed wiring (for maintainer review)

### 1. Instantiate the adapter

In `AbsoluteHOTAS.__init__`, instantiate one `AbsoluteFlightAdapter` and keep it on the runtime, for example `self.turbulence_x`. Do not create a second process handle or independent native patcher.

### 2. Sample once per worker tick

After AF has resolved `reason`, `piloting`, `recovering`, and `tick`, and after the current planetary consumer data is available, sample the adapter with:

- `now_ms=tick`;
- `now_seconds=time.perf_counter()`;
- `active=True` only when AF is actively piloting, focused, not in a menu/capture/recovery, `planetary_on` is true, the flight consumer is admitted, and the game is not handing control to another owner.

The adapter itself rejects missing or stale planetary telemetry (250 ms maximum age).

### 3. Add roll at the mailbox boundary

After the watchdog has had its chance to zero the tuple, and immediately before `self.box.publish(values, ...)`, call `values = self.turbulence_x.apply_mailbox(values, frame)`. The mailbox order is yaw, pitch, roll, so roll is index 2. Keep the normal AF watchdog/fail-safe after any later refactor; a watchdog reset must always win over turbulence.

### 4. Add pitch/yaw through the existing air-term owner

When `AdditiveRotation` owns the pitch/yaw native sites, mailbox pitch/yaw are not a reliable injection point: the additive-rotation bridge independently shapes the live pitch/yaw device frames. Instead, in `additive_rotation.air_state(...)`, after computing the normal four-value tuple, the maintainer can add the adapter's pitch/yaw rate deltas to tuple elements 2 and 3. This retains one native hook owner and composes with AF's existing air response.

The `pitch_rate_scale` and `yaw_rate_scale` values in `AdapterConfig` are initial engineering knobs only. They must be calibrated with the maintainer before release; they are not claimed to be a verified conversion from the old v3.9 native output units.

### 5. Storm-state provider

The inspected public AF interfaces expose fresh planetary altitude/density but do not provide a documented storm-state field to this adapter. Do not reuse v3.9's old hard-coded memory offsets. The maintainer should either expose a version-validated weather-state value through AF telemetry or explicitly approve a separate weather provider. Until then, the adapter uses calm state `0` and only the baseline atmospheric layer runs.

### 6. Lifecycle and status

- Reset/zero the adapter when planetary flight becomes inactive, the pilot leaves the ship, focus is lost, the game enters a menu, or the runtime shuts down.
- Add `self.turbulence_x.status()` to AF's status object only if the maintainer wants the extra diagnostics.
- Any exception in the optional turbulence adapter must be caught locally and must not enter AF's core flight-worker recovery path; on failure, publish the unmodified AF values.

## What this proposal does not do

- It does not install, replace, or chain native hooks.
- It does not modify NMS executable bytes or memory.
- It does not bypass AF's input leases, native admission guards, watchdog or restore logic.
- It does not yet provide a supported storm-state reader.
- It does not claim live NMS/VR validation. Offline unit tests only validate the pure math and adapter contract.
