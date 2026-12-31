# Project profile: Mupen64Plus-Next Android / LAN Netplay

Target repository: knkimon-lang/mupen64plus-libretro-nx
Default working ref: n64-local-netplay
Protected refs: develop and master. Never push to or rewrite either protected ref. Work only on a new isolated Studio_ai branch based on the explicitly selected feature ref. Never merge automatically.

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
