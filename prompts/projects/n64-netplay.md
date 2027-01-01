# Project profile: Mupen64Plus-Next Android / LAN Netplay

Target repository: knkimon-lang/mupen64plus-libretro-nx
Default working ref: n64-local-netplay
Protected refs: develop and master. Never push to or rewrite either protected ref. Work only on a new isolated Studio_ai branch based on the explicitly selected feature ref. Allow conditional auto-merge after all required checks pass.

## North-star objective
Deliver reliable, low-latency local multiplayer over the same LAN or phone hotspot for supported N64 games, integrated into the existing libretro core with accurate game-layout handling. The implementation must be maintainable, testable, and honest about compatibility.

## Mandatory product behavior
- Support direct local network play over LAN/hotspot; no cloud relay, central matchmaking server, or mandatory internet service.
- Preserve the original game simulation and input semantics. Remote player input must be delivered through the existing libretro/controller path as if it came from the corresponding local controller port.
- Detect split-screen/multi-viewport games from reliable game-specific or runtime evidence. Do not split every game by default.
- For games that already render separate player viewports, map each player's actual viewport to that player's display without duplicating or arbitrarily cropping the image.
- For single-screen games (including Super Smash Bros. as a required regression case), preserve the original full-screen image and layout. Multiplayer input may be networked, but the video must remain visually untouched.
- Unknown or ambiguous layouts must default to the original full-screen presentation. Never guess a split layout.
- Keep local input port identity separate from remote player slot identity. Validate all mappings and reject invalid or stale values.

## Protocol and simulation constraints
- Favor bounded-delay lockstep over an unproven rollback implementation. The prior design direction selected D=3 bounded-delay lockstep because serialized state was observed to be approximately 16.8 MB; re-verify the current serialization size and relevant code before relying on this figure.
- Preserve deterministic frame ordering and define behavior for late, duplicate, reordered, stale-generation, and malformed packets.
- Handle host departure, late join, timeout, packet loss, and peer disconnect explicitly. Degrade or neutralize input only through a documented, deterministic state transition.
- Use wrap-safe frame comparisons and explicit protocol-version negotiation.
- Do not introduce video streaming, cloud services, arbitrary sleeps, uncontrolled retransmission, large per-frame allocations, or additional worker threads without measured justification.
- Do not claim rollback, full compatibility, or production readiness unless implemented and tested.

## Android and build constraints
- ARM64 Android is a primary target. The repository has an Android NDK build under libretro/jni and supports arm64-v8a in Application.mk / Android.mk; inspect current build scripts before changing them.
- Use the repository's existing NDK/toolchain and CI conventions. Do not replace working ABI settings or break other supported ABIs.
- Keep Android-specific changes guarded and preserve desktop builds.
- A successful ARM64 compile is not proof of runtime netplay correctness. Runtime validation on at least two Android devices and a real LAN/hotspot is still required for final release claims.

## Existing repository evidence to re-verify
- The current feature branch already contains substantial work: `libretro/netplay_glue.c`, `netplay/netplay_proto.c`, `netplay/netplay_session.c`, `netplay/netplay_transport_udp.c`, and the `viewport/` subsystem. Do not treat netplay or viewport detection as blank-slate features.
- The current documentation describes protocol v2, bounded-delay lockstep, generation-aware stale-packet handling, and explicit DEGRADE behavior. Verify the actual source and tests before relying on those claims.
- The documented native test entry points are `make -C netplay/tests test` and `make -C viewport/tests test`. Inspect the Makefiles and run them; do not rely on historical pass counts.
- `Makefile.common` wires the netplay and viewport C sources into the core. Confirm that the Android NDK build includes the same sources.
- `libretro/libretro.c` connects `npgl_begin_frame()`, `npgl_end_frame()`, and the viewport detector to the libretro execution loop. Trace this integration and the controller input plugin before changing semantics.
- `retro_serialize_size()` currently reports a state size around 16.8 MB in the branch inspected previously. Re-read the current implementation and do not assume the value or infer that rollback is viable from it alone.

## Acceptance criteria
1. **Network model:** two or more devices on the same LAN/hotspot can discover or connect directly without a cloud relay, and session setup rejects incompatible protocol, ROM identity, or core build.
2. **Input correctness:** local controller ports and remote player slots are distinct; every frame serves immutable, correctly mapped controller states; malformed, duplicate, reordered, stale-generation, and stale-frame packets cannot corrupt current input.
3. **Pacing:** bounded-delay lockstep remains deterministic; frame wraparound, 60-vs-30 pacing, packet loss, stall/recovery, and host departure are covered by reproducible tests.
4. **Lifecycle:** start, join, late join, disconnect, host exit, reset, content unload, and repeated create/destroy paths leave no stale session state, socket, or viewport target.
5. **Viewport safety:** a game is isolated only when reliable identity and runtime evidence establish a stable player-to-viewport mapping. Unknown, dynamic, custom, contested, or single-screen layouts remain full-screen.
6. **Single-screen regression:** Super Smash Bros. 64 and other single-screen cases retain the original video composition exactly; netplay changes input only.
7. **Build compatibility:** ARM64 Android builds; desktop/native builds and other configured ABIs remain intact; no unapproved dependency is added.
8. **Tests and evidence:** native netplay and viewport test suites pass; Android ARM64 build passes; new behavior has focused regression tests; unperformed two-device/gameplay checks are explicitly listed as NOT RUN.
9. **Reviewability:** changes are small, source-backed, documented where necessary, and pushed only to a new isolated branch. No merge or protected-branch update occurs.

## Engineering workflow
1. Map existing netplay, input, serialization, viewport, ROM database, and libretro callback paths before editing.
2. Identify existing partial work and avoid duplicating it.
3. Build a verified feature map and gap list with source references.
4. Define protocol invariants and test cases before implementation.
5. Implement in small vertical slices, each with deterministic tests.
6. Build ARM64 Android and all relevant native/test targets where available.
7. Test single-screen preservation and split-screen viewport mapping separately.
8. Test host/client lifecycle, 60-vs-30 pacing, packet loss, stale packets, late join, and host departure.
9. Produce a final report listing changed files, commits, exact checks and outputs, known limitations, and device tests not performed.

## Explicit non-goals
- No automatic modification of develop or master.
- No automatic merge.
- No video/audio streaming.
- No central/cloud relay dependency.
- No rollback netcode unless a later evidence-based design review explicitly authorizes it.
- No blanket split-screen layout for all games.
- No false compatibility list or unsupported claims.
