# N64 FORGE — Master Product Vision and Engineering Reference

**Product:** Extensible N64 emulator, game-engineering, reverse-engineering and interactive C development environment.  
**Repository:** `knkimon-lang/mupen64plus-libretro-nx`  
**Primary working ref:** `n64-local-netplay`  
**Protected refs:** `develop`, `master`  
**Platform priority:** Android ARM64; preserve desktop and other configured targets.  
**Core technologies:** C, Libretro, MIPS/Dynarec, OpenGL ES, GLSL, GLideN64.

This document is the long-term product vision. It guides architecture and prioritization; it is not permission to implement the entire vision in one cycle. The immediate engineering priority remains **P1 Netplay stabilization**, as defined by the active project profile and user goal. Never expand scope at the expense of correctness or verified current work.

## 1. Central vision

N64 Forge should progressively become both a reliable N64 gaming application and an optional, low-overhead engineering laboratory. Users should be able to move from playing a game to observing it, understanding it, experimenting with it, programming controlled modifications, and packaging reusable game-specific profiles.

Long-term capabilities:
- Accurate emulation and local multiplayer.
- Memory inspection, search, watch lists, breakpoints, MIPS disassembly and bounded execution tracing.
- Dynarec-aware diagnostics and safe memory/code modification.
- Interactive C experiment authoring, compilation, validation, controlled execution and logging.
- GLSL shader authoring, post-processing, color grading, texture replacement and graphics experiments.
- Camera, geometry, transformation, physics and gameplay investigation.
- Reusable, revision-aware per-game profiles and eventually a safe scripting/plugin ecosystem.
- Android-friendly frontend and documentation that teach through practical experiments.

These are future capabilities unless repository evidence proves otherwise. Never claim a proposed API or feature already exists.

## 2. Non-negotiable principles

1. Preserve original emulation, Libretro behavior, ABI, save-state behavior and existing working features.
2. Experimental systems are default-off, independently activatable and reversible.
3. No broad rewrite or architecture split for aesthetics. Make incremental, evidence-backed changes.
4. Inspect actual source, call paths, lifecycle, thread ownership, build configuration and tests before implementation.
5. Measure performance and memory costs. Inactive tools should impose negligible overhead.
6. Avoid unnecessary permanent threads, continuous scans, unbounded buffers/caches, frame-path allocations, arbitrary sleeps and avoidable CPU/GPU synchronization.
7. Do not weaken tests or manufacture compatibility, runtime, benchmark or device-test claims.
8. Keep risky operations explicitly permissioned. Native C is not sandboxed merely because it uses a narrow API.
9. Preserve a clear distinction between implemented, built, unit-tested, CI-tested, Android-built and real-device-tested.
10. If an integration point is not supported by source evidence, classify it as unknown or experimental rather than inventing it.

## 3. Target architecture — conceptual, not a mandatory rewrite

- **Emulation core:** CPU, Dynarec, memory, RSP/RDP integration, controllers, timing, save states and lifecycle.
- **Rendering:** GLideN64, shader programs, textures, post-processing, framebuffers and geometry inspection.
- **Engineering API:** memory, debugger, CPU inspection, runtime hooks and game identity.
- **Experiment runtime:** C modules or scripts, profiles, permissions, lifecycle and resource limits.
- **Netplay:** session, transport, synchronized input and verified viewport identity.
- **Frontend:** Android UI, game library, controller, laboratory panels and profile management.

The current repository is a Libretro core. Do not assume it contains a complete Android app or Java/Kotlin frontend. Frontend-dependent work must be identified and scoped to the correct repository or integration boundary.

Prefer versioned, context-based interfaces over exposing emulator globals. Create API headers only when a real implementation needs them; do not generate speculative empty modules.

## 4. Core, CPU and debugging requirements

Preserve the existing CPU execution paths and Dynarec as first-class paths. Investigate:
- MIPS instructions, PC, registers, memory accesses, exceptions and execution timing.
- Recompiled block lookup, code-region tracking, memory-write invalidation and interpreter/Dynarec differences.
- Safe breakpoint and watchpoint behavior under Dynarec.
- Frame lifecycle: frame begin, CPU, RSP, RDP, VI, completion, presentation and controller polling.
- Save-state checkpoints and comparison, respecting actual serialization and Netplay restrictions.

A memory editor must not silently modify executable memory while leaving stale translated code. Coordinate writes with the real recompiler invalidation API. Do not force global interpreter mode for ordinary inspection unless a specific operation demonstrably requires it.

Memory tools should eventually support typed reads (8/16/32/64-bit, signed/unsigned, float), navigation, region information, exact/unknown/changed/increased/decreased/unchanged/range searches, bookmarks, watch lists and bounded history. Candidate addresses are not confirmed semantic variables. Do not label an address as health, gravity, speed or camera state without evidence.

Debugger tools may include breakpoints, conditional/temporary breakpoints where supported, hit counters, MIPS disassembly, nearby instructions, branch targets, selected-register tracing and bounded ring-buffer event traces. Avoid global high-cost tracing by default.

## 5. Interactive C Workshop

The long-term goal is a practical C workspace where a user can create a small experiment, edit code, compile, validate, activate it, inspect logs, change it and save a profile.

A conceptual example API may include a context type, logging, validated memory reads/writes and frame callbacks, but names and signatures in examples are proposals only. Implement only after tracing actual core lifecycle and thread ownership.

A real experiment API must define:
- API and module versions, ABI and architecture.
- Memory ownership, callback lifecycle, unloading and error handling.
- Allowed thread/context and synchronization rules.
- Address/range permissions and active-game identity checks.
- Write safety and Dynarec invalidation.
- Resource limits, explicit user permissions and failure recovery.

Investigate Android compilation options rather than assuming arbitrary native C can be compiled and safely loaded on-device. Compare ahead-of-time modules, controlled native modules, embedded interpreters or bytecode. Native modules are powerful and unsafe; do not call them sandboxed without a genuine isolation boundary.

Learning should be practical and progressive: values and conditions; functions, arrays, structs and pointers; memory and bit operations; callbacks; MIPS/Dynarec concepts; rendering and profiling. Provide templates, syntax support, compiler diagnostics, API docs and logs only as the actual frontend/runtime supports them.

## 6. Graphics and shader laboratory

Standard GPU shaders are not standard C. Use GLSL for the existing OpenGL ES / GLideN64 path. C may control parameters or experiments. Any future C-like shader language must be described as a separate authoring/transpilation layer.

Investigate the actual renderer pipeline, GLSL version and GLES2/GLES3 capability boundaries before implementation. Long-term features:
- Shader source editing, compilation diagnostics, controlled reload, uniform inspection and per-game profiles.
- Post-processing and color grading: exposure, contrast, saturation, brightness, gamma, temperature, tint, color balance, highlights, shadows, vignette and optional tone mapping.
- Lighting experiments grounded in actual GLideN64 paths; do not assume all N64 lighting maps to a modern programmable pipeline.
- Texture inspection/dumping/replacement using existing CRC/cache and replacement infrastructure rather than creating duplicate systems.
- Geometry/camera experiments based on real RSP/RDP, display-list, vertex, model-view/projection and renderer integration points.

Shader compilation/reload must be event-driven, not per-frame. Measure compilation time, runtime GPU cost, cache behavior, frame time, synchronization and resource use. Distinguish modifying game camera state from changing the renderer view. Framebuffer cropping is not geometry editing; draw-call visibility is not proof of game-object identity.

## 7. Game behavior, mods and profiles

Long-term experiments may investigate movement, velocity, acceleration, gravity, jumping, friction, collision, camera, animation and object behavior. Begin with memory search and observation; use game-specific code hooks or patches only after identifying reliable routines and reversible patch points.

Profiles should be game- and revision-aware. A conceptual profile can include identity, ROM hash (e.g. MD5 where appropriate), region/revision, profile/API version, renderer requirements, dependencies, permissions, scripts, shaders, textures, patches and documentation. Do not activate sensitive patches based on title alone.

Compatibility states should distinguish DETECTED, CANDIDATE, VERIFIED, UNSUPPORTED and INVALIDATED. Only verified configurations may trigger sensitive automatic behavior. Imported content is untrusted by default and must be validated. Users must be able to disable an experiment and restore original behavior, with cleanup on game changes and incompatible identity detection.

## 8. Netplay — independent critical subsystem

Netplay must remain reliable while the laboratory evolves:
- Direct LAN, Wi-Fi and Android hotspot operation; no cloud relay, central server dependency or video/audio streaming.
- Each device renders locally. Remote input enters the correct Libretro controller port.
- Separate local controller-port identity from network player-slot identity.
- Preserve single-screen games (including Super Smash Bros. 64) visually unchanged: no crop, split or layout alteration; exchange input only.
- Split-screen isolation only when game identity and runtime evidence establish a stable player-to-viewport mapping. Unknown, custom, dynamic, ambiguous or contradictory layouts remain original full-screen.
- Explicit policies for modified gameplay state, profile/script version negotiation and local-only visual post-processing.
- Continue evidence-based bounded-delay lockstep. Re-check current serialization size, determinism and performance before relying on historical measurements or considering rollback.
- Test frame ordering/wraparound, 60-vs-30 pacing, loss, jitter, late join, stale/duplicate/reordered packets, generation changes, disconnect, host loss, reset and repeated session lifecycle.

Never break Netplay while building laboratory features. Netplay remains the immediate P1 priority.

## 9. Android-first frontend and operating modes

The future product may expose Game Library, Gameplay, Controller/Netplay, Memory Lab, CPU Debugger, C Workshop, Shader Studio, Texture Lab, Geometry Lab, Mod Profiles, Diagnostics and Documentation. Build these progressively; do not assume this core repository owns the complete frontend.

Use explicit laboratory mode and compact touch-friendly panels. Proposed runtime modes: INACTIVE, MONITORING, RECORDING, EXPERIMENT, SHADER EDITING and PROFILING. Each mode activates only the resources it needs. Keep UI operations off the emulation thread unless the existing architecture explicitly requires otherwise.

## 10. Security and safety

Imported scripts and profiles are untrusted. Memory writes, native modules, hooks and patches require explicit activation and permission. Define lifecycle, validation, identity checks, limits, error handling and cleanup. Isolate risky operations in another process or restricted runtime where practical. Do not overstate sandbox guarantees.

A failed experiment must not permanently corrupt normal emulator state or ordinary configuration. Preserve original values only where the actual semantics make restoration valid; avoid blindly restoring stale values after the game has changed.

## 11. Diagnostics and performance

Diagnostics default OFF. Potential modes: OFF, BASIC, RECORDING and EXPERT. Potential metrics include frame time, CPU execution, GPU wait, shader compile, texture upload, cache behavior, allocations, Netplay wait, input delay, frame pacing and laboratory overhead.

Compare baseline with each optional subsystem enabled. Use bounded recording and ring buffers. Measure sustained Android behavior, thermal throttling, memory pressure, GPU driver behavior and GLES capabilities. Avoid hardcoded device-wide assumptions and unmeasured tuning.

## 12. Documentation and evidence

Documentation should cover architecture, APIs, debugger, memory search, C experiments, shader workflow, graphics architecture, Netplay, profiles, compatibility and troubleshooting. Every implemented feature documents purpose, requirements, activation, example, limitations, safety, compatibility and disable/restore procedure.

For each proposed feature, classify it:
- EXISTING AND USABLE
- EXISTING BUT NOT EXPOSED
- PARTIALLY IMPLEMENTED
- REQUIRES EXTENSION
- REQUIRES NEW SUBSYSTEM
- FRONTEND DEPENDENT
- EXPERIMENTAL OR UNVERIFIED
- NOT CURRENTLY PRACTICAL

For each proposal, state source files/functions, integration point, API, runtime and memory cost, threading, platform constraints, compatibility risks, tests and acceptance criteria.

## 13. Long-term phased roadmap

- **P0 — Repository recovery and architecture baseline:** preserve work, verify refs/HEAD, establish tests and document evidence.
- **P1 — Netplay stabilization:** fix confirmed protocol, lifecycle, input and viewport issues with adversarial regression tests.
- **P2 — Integration boundaries:** define only necessary Core/Renderer/Netplay/Debugger/Frontend interfaces.
- **P3 — Android Netplay validation:** two-device LAN/hotspot, controller mapping, lifecycle and verified viewport behavior.
- **P4 — Debugger and memory laboratory:** inspector, search, watch lists, breakpoints, disassembly and safe edits.
- **P5 — C Workshop:** controlled runtime, editor/compiler workflow, small API, logs and profiles.
- **P6 — Shader Studio:** post-processing, color grading, shader editing/reload, texture workflow and measured graphics experiments.
- **P7 — Gameplay/physics experiments:** reversible, game-specific and verified.
- **P8 — Advanced geometry and visual engineering:** camera, transformations, geometry inspection and RSP/RDP research.
- **P9 — Scripting/extensibility:** evaluate Lua or another runtime with permissions and resource limits.
- **P10 — Integrated environment:** unify frontend, Netplay, labs, profiles and docs.

Do not start later phases merely because they appear in this roadmap. Each phase requires its own source investigation, scope, tests and acceptance evidence.

## 14. Repository and delivery rules

Repository: `knkimon-lang/mupen64plus-libretro-nx`. Work from the explicitly selected feature ref, normally `n64-local-netplay`, and push only to a new isolated `studio-ai/cycle-...` branch. Never write to, reset, rebase or merge into `develop` or `master`. Do not automatically merge PRs.

Use small logical commits, inspect diffs, run focused tests then broader checks, verify pushed commits and CI, and record exact SHAs. Keep documentation synchronized. No secrets or generated artifacts in source commits.

A successful Android `.so` build is not an APK and does not prove device compatibility. CI cannot prove hotspot reliability, touch usability, sustained thermal performance or visual correctness on a particular GPU.

## 15. Immediate agent instructions

1. Read the actual repository, current branch/HEAD, relevant history, build files and existing engineering reports.
2. Compare implementation with this vision and the active P1 Netplay profile.
3. Identify existing capabilities and gaps using the classifications above.
4. Preserve all valid work and protected refs.
5. Complete P1 stabilization first; do not start Memory Lab, C Workshop, Shader Studio or broad architecture work during P1 unless a strictly necessary integration boundary is proven.
6. For each task, state the invariant, source evidence, minimal files and regression tests before editing.
7. Run real checks and report exact commands/results. Mark unavailable device checks NOT RUN.
8. Commit/push only verified, scoped changes to an isolated branch.
9. Continue only while each next task is valuable, bounded and evidence-backed; stop on a real blocker or exhausted safe limits.
10. Final reports must distinguish implemented, built, tested, CI-tested, Android-built and device-tested.

**Defining product progression:** Playing → Observing → Understanding → Experimenting → Programming modifications → Building reusable tools and mods.
