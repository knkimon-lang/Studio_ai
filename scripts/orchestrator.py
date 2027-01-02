"""NVIDIA-only planner, executor and independent-role reviewer for Studio_ai."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path, PurePosixPath

ROOT = Path.cwd().resolve()
MAX_FILE_BYTES = 500_000
MAX_CONTEXT_BYTES = 1_500_000
MAX_REPLY_BYTES = 2_000_000
MAX_SCORE = 100
PASS_SCORE = 95
COMPLETION_SIGNAL = "STUDIO_AI_COMPLETE"
FENCE = chr(96) * 3
try:
    from .response_parser import ResponseFormatError, parse_file_blocks
except ImportError:  # direct script execution from the target repository
    from response_parser import ResponseFormatError, parse_file_blocks
try:
    from .json_contract import JSONContractError, parse_object
    from .transactional_write import apply_atomically
except ImportError:  # direct script execution from the target repository
    from json_contract import JSONContractError, parse_object
    from transactional_write import apply_atomically
try:
    from .executor_recovery import ExecutorFormatExhausted, apply_with_format_recovery
except ImportError:  # direct script execution from the target repository
    from executor_recovery import ExecutorFormatExhausted, apply_with_format_recovery
try:
    from .build_manifest_guard import BuildManifestError, validate_candidate, validate_task_scope
except ImportError:  # direct script execution from the target repository
    from build_manifest_guard import BuildManifestError, validate_candidate, validate_task_scope
try:
    from .review_contract import has_semantic_file_delta, is_duplicate_task, usable_review, valid_planner_plan
except ImportError:  # direct script execution from the target repository
    from review_contract import has_semantic_change, is_duplicate_task, usable_review, valid_planner_plan
try:
    from .model_roles import ModelRoleError, select_distinct_reviewer_model
except ImportError:  # direct script execution from the target repository
    from model_roles import ModelRoleError, select_distinct_reviewer_model
PROTECTED_DIRS = {".git", ".github", "__pycache__", ".venv", "venv", "node_modules"}
PROTECTED_FILES = {".env", ".env.local", ".env.production", "agent_loop.py", "orchestrator.py"}

def env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()

def required(name: str) -> str:
    value = env(name)
    if not value:
        raise ValueError(f"Missing required secret or input: {name}")
    return value


def bounded_timeout(limit: int) -> int:
    if CYCLE_DEADLINE is None:
        return limit
    remaining = CYCLE_DEADLINE - time.monotonic()
    if remaining <= 1:
        raise RuntimeError("CYCLE_BUDGET_EXHAUSTED: cycle time budget is exhausted.")
    return max(1, min(limit, int(remaining)))

NVIDIA_KEY = env("NVIDIA_API_KEY") or required("AI_API_KEY")
NVIDIA_BASE = env("NVIDIA_BASE_URL", "https://integrate.api.nvidia.com/v1").rstrip("/")
NVIDIA_MODEL = env("NVIDIA_MODEL", "auto")
NVIDIA_REVIEWER_MODEL = env("NVIDIA_REVIEWER_MODEL", "auto")
SELECTED_NVIDIA_MODEL = ""
SELECTED_REVIEWER_MODEL = ""
CYCLE_DEADLINE: float | None = None
GOAL = required("PROJECT_GOAL")
RAW_TARGETS = required("TARGETS")
CHECK_PROFILE = env("CHECK_PROFILE", "python").lower()
MAX_STEPS = int(env("MAX_STEPS", "8"))
MAX_FIX_ROUNDS = int(env("MAX_FIX_ROUNDS", "5"))
CYCLE_INDEX = int(env("CYCLE_INDEX", "1"))
MAX_CYCLES = int(env("MAX_CYCLES", "5"))
PRIOR_CYCLE_SUMMARY = env("PRIOR_CYCLE_SUMMARY", "")
TARGET_REPOSITORY = env("TARGET_REPOSITORY", "knkimon-lang/mupen64plus-libretro-nx")
TARGET_REF = env("TARGET_REF", "n64-local-netplay")
TARGET_BASE_REF = env("TARGET_BASE_REF", "n64-local-netplay")

if not 1 <= MAX_STEPS <= 20:
    raise ValueError("MAX_STEPS must be between 1 and 20")
if not 1 <= MAX_FIX_ROUNDS <= 5:
    raise ValueError("MAX_FIX_ROUNDS must be between 1 and 5")
if not 1 <= MAX_CYCLES <= 10 or not 1 <= CYCLE_INDEX <= MAX_CYCLES:
    raise ValueError("CYCLE_INDEX/MAX_CYCLES must satisfy 1 <= cycle <= max_cycles <= 10")
if TARGET_REPOSITORY != "knkimon-lang/mupen64plus-libretro-nx":
    raise ValueError("N64 profile is locked to the reviewed target repository")
if TARGET_BASE_REF != "n64-local-netplay":
    raise ValueError("N64 completion PR base must remain n64-local-netplay")
if CHECK_PROFILE not in {"none", "python", "n64-android-arm64", "n64-full"}:
    raise ValueError("CHECK_PROFILE must be none, python, n64-android-arm64, or n64-full")

parsed = urllib.parse.urlparse(NVIDIA_BASE)
if (parsed.scheme != "https" or parsed.hostname != "integrate.api.nvidia.com"
        or parsed.port not in {None, 443} or parsed.username or parsed.password
        or parsed.query or parsed.fragment):
    raise ValueError("NVIDIA_BASE_URL must use the approved NVIDIA HTTPS endpoint")

def safe_path(raw: str) -> str:
    raw = raw.strip()
    if not raw or "\\" in raw:
        raise ValueError(f"Invalid target path: {raw!r}")
    path = PurePosixPath(raw)
    if path.is_absolute() or any(part in {"", ".", ".."} for part in path.parts):
        raise ValueError(f"Unsafe target path: {raw!r}")
    if any(part in PROTECTED_DIRS for part in path.parts):
        raise ValueError(f"Protected directory: {raw!r}")
    if path.name in PROTECTED_FILES or path.suffix in {".pyc", ".pyo"}:
        raise ValueError(f"Protected file: {raw!r}")
    current = ROOT
    for part in path.parts:
        current = current / part
        if current.is_symlink():
            raise ValueError(f"Symlink target forbidden: {raw!r}")
    resolved = (ROOT / Path(*path.parts)).resolve()
    if resolved != ROOT and ROOT not in resolved.parents:
        raise ValueError(f"Target escapes repository: {raw!r}")
    return path.as_posix()

TARGETS = list(dict.fromkeys(safe_path(p) for p in RAW_TARGETS.split(",") if p.strip()))
if not TARGETS or len(TARGETS) > 64:
    raise ValueError("TARGETS must contain 1..64 explicit paths")
if env("PROJECT_PROFILE", "generic").lower() == "n64-netplay":
    expected_targets_sha256 = "89884829d59dc0b8f430f39da70ad9c8cd01e3dc86d2f53d7f5911f23657e6ef"
    actual_targets_sha256 = hashlib.sha256(RAW_TARGETS.encode("utf-8")).hexdigest()
    if actual_targets_sha256 != expected_targets_sha256:
        raise ValueError(
            "N64 target list differs from the reviewed fixed allowlist; "
            "change the allowlist through a reviewed Studio_ai update, not workflow inputs."
        )

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, new_url):
        return None

PREFERRED_NVIDIA_MODELS = (
    "nvidia/nemotron-3-ultra-550b-a55b",
    "deepseek-ai/deepseek-v4-pro",
    "nvidia/nemotron-3-super-120b-a12b",
    "z-ai/glm5.3",
    "moonshotai/kimi-k3",
    "minimaxai/minimax-m2.7",
    "openai/gpt-oss-120b",
)

def _nvidia_chat_request(model: str, messages: list[dict[str, str]], role: str,
                         max_tokens: int | None = None, timeout: int = 150) -> str:
    payload = {
        "model": model,
        "messages": messages,
        "temperature": 0.1 if role == "reviewer" else 0.15,
    }
    if max_tokens is not None:
        payload["max_tokens"] = max_tokens
    request = urllib.request.Request(
        f"{NVIDIA_BASE}/chat/completions",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Authorization": f"Bearer {NVIDIA_KEY}",
                 "Content-Type": "application/json", "Accept": "application/json"},
        method="POST",
    )
    opener = urllib.request.build_opener(NoRedirect())
    for attempt in range(4):
        try:
            request_timeout = bounded_timeout(timeout)
            with opener.open(request, timeout=request_timeout) as response:
                raw = response.read(MAX_REPLY_BYTES + 1)
            if len(raw) > MAX_REPLY_BYTES:
                raise RuntimeError(f"NVIDIA {role} response exceeded size limit")
            data = json.loads(raw.decode("utf-8"))
            message = data.get("choices", [{}])[0].get("message", {})
            content = message.get("content") or message.get("reasoning_content")
            if not isinstance(content, str) or not content.strip():
                raise RuntimeError(f"NVIDIA {role} returned an empty message")
            return content.strip()
        except urllib.error.HTTPError as exc:
            detail = exc.read(1000).decode("utf-8", errors="replace")
            if exc.code not in {429, 500, 502, 503, 504} or attempt == 3:
                raise RuntimeError(f"NVIDIA {role} HTTP {exc.code}: {detail}") from exc
            retry = exc.headers.get("Retry-After", "")
            delay = min(20, int(retry)) if retry.isdigit() else 2 ** attempt
            if CYCLE_DEADLINE is not None:
                delay = min(delay, max(0, CYCLE_DEADLINE - time.monotonic()))
            if delay > 0:
                time.sleep(delay)
        except (urllib.error.URLError, TimeoutError) as exc:
            if attempt == 3:
                raise RuntimeError(f"NVIDIA {role} connection failed: {exc}") from exc
            delay = 2 ** attempt
            if CYCLE_DEADLINE is not None:
                delay = min(delay, max(0, CYCLE_DEADLINE - time.monotonic()))
            if delay > 0:
                time.sleep(delay)
    raise RuntimeError(f"NVIDIA {role} retry limit reached")


def validate_nvidia_model() -> str:
    """Select an exact catalog model and prove its chat endpoint works before planning."""
    request = urllib.request.Request(
        f"{NVIDIA_BASE}/models",
        headers={"Authorization": f"Bearer {NVIDIA_KEY}", "Accept": "application/json"},
        method="GET",
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            raw = response.read(1_000_000)
    except urllib.error.HTTPError as exc:
        detail = exc.read(2000).decode("utf-8", errors="replace")
        raise RuntimeError(f"NVIDIA model catalog HTTP {exc.code}: {detail}") from exc
    except (urllib.error.URLError, TimeoutError) as exc:
        raise RuntimeError(f"NVIDIA model catalog connection failed: {exc}") from exc
    try:
        payload = json.loads(raw.decode("utf-8"))
        available = {
            item.get("id") for item in payload.get("data", [])
            if isinstance(item, dict) and isinstance(item.get("id"), str)
        }
    except (UnicodeDecodeError, json.JSONDecodeError, AttributeError) as exc:
        raise RuntimeError("NVIDIA /models returned an invalid response") from exc

    if NVIDIA_MODEL.lower() == "auto":
        candidates = [model for model in PREFERRED_NVIDIA_MODELS if model in available]
    else:
        if NVIDIA_MODEL not in available:
            raise RuntimeError(
                f"Requested NVIDIA model is not listed by this API key: {NVIDIA_MODEL}. "
                "Set model=auto or choose an exact ID from the live catalog."
            )
        candidates = [NVIDIA_MODEL]

    if not candidates:
        shortlist = ", ".join(PREFERRED_NVIDIA_MODELS)
        raise RuntimeError(
            "No preferred coding/reasoning model from the Studio_ai shortlist is present "
            f"in this NVIDIA account's live catalog. Preferred IDs: {shortlist}"
        )

    failures = []
    for model in candidates:
        try:
            probe = _nvidia_chat_request(
                model,
                [
                    {"role": "system", "content": "You are checking API availability. Reply only with the exact token requested."},
                    {"role": "user", "content": "Reply exactly: STUDIO_AI_NVIDIA_PREFLIGHT_OK"},
                ],
                "preflight", max_tokens=32, timeout=60,
            )
            if "STUDIO_AI_NVIDIA_PREFLIGHT_OK" not in probe:
                raise RuntimeError("model answered, but did not return the required smoke-test token")
            print(f"NVIDIA preflight: PASS — selected model {model}")
            return model
        except Exception as exc:
            failures.append(f"{model}: {type(exc).__name__}: {exc}")
            if NVIDIA_MODEL.lower() != "auto":
                break

    detail = " | ".join(failures)
    raise RuntimeError(
        "No NVIDIA model passed the live chat-completion smoke test; "
        "the agent was not started. " + detail
    )



def validate_reviewer_model(primary_model: str) -> tuple[str, bool]:
    """Require a separately smoke-tested model for independent code review."""
    request = urllib.request.Request(
        f"{NVIDIA_BASE}/models",
        headers={"Authorization": f"Bearer {NVIDIA_KEY}", "Accept": "application/json"},
        method="GET",
    )
    try:
        with urllib.request.urlopen(request, timeout=bounded_timeout(30)) as response:
            raw = response.read(1_000_000)
        payload = json.loads(raw.decode("utf-8"))
        available = {
            item.get("id") for item in payload.get("data", [])
            if isinstance(item, dict) and isinstance(item.get("id"), str)
        }
    except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError,
            UnicodeDecodeError, json.JSONDecodeError, AttributeError) as exc:
        raise RuntimeError(f"NVIDIA reviewer model catalog check failed: {type(exc).__name__}: {exc}") from exc

    remaining = set(available)
    failures = []
    while remaining:
        try:
            candidate = select_distinct_reviewer_model(
                remaining, primary_model, NVIDIA_REVIEWER_MODEL, PREFERRED_NVIDIA_MODELS
            )
        except ModelRoleError as exc:
            if NVIDIA_REVIEWER_MODEL.lower() == "auto":
                print(
                    "NVIDIA reviewer preflight: WARNING — no distinct model is available; "
                    "using a second-pass review with the primary model and recording it as non-independent."
                )
                return primary_model, False
            detail = " | ".join(failures)
            raise RuntimeError(
                "The explicitly requested distinct reviewer model is unavailable or failed its smoke test. "
                + detail
            ) from exc
        try:
            probe = _nvidia_chat_request(
                candidate,
                [
                    {"role": "system", "content": "You are checking reviewer API availability. Reply only with the exact token requested."},
                    {"role": "user", "content": "Reply exactly: STUDIO_AI_REVIEWER_PREFLIGHT_OK"},
                ],
                "preflight", max_tokens=32, timeout=60,
            )
            if "STUDIO_AI_REVIEWER_PREFLIGHT_OK" not in probe:
                raise RuntimeError("reviewer model did not return the required smoke-test token")
            print(f"NVIDIA reviewer preflight: PASS — selected independent model {candidate}")
            return candidate, True
        except Exception as exc:
            failures.append(f"{candidate}: {type(exc).__name__}: {exc}")
            if NVIDIA_REVIEWER_MODEL.lower() != "auto":
                break
            remaining.discard(candidate)
    if NVIDIA_REVIEWER_MODEL.lower() == "auto":
        print(
            "NVIDIA reviewer preflight: WARNING — all alternate models failed smoke tests; "
            "using a second-pass review with the primary model and recording it as non-independent."
        )
        return primary_model, False
    raise RuntimeError(
        "The explicitly requested distinct NVIDIA reviewer model failed its live chat-completion smoke test. "
        + " | ".join(failures)
    )

def call_nvidia(messages: list[dict[str, str]], role: str) -> str:
    if not SELECTED_NVIDIA_MODEL:
        raise RuntimeError("NVIDIA model was not selected by the preflight")
    model = SELECTED_REVIEWER_MODEL if role == "reviewer" else SELECTED_NVIDIA_MODEL
    if role == "reviewer" and not model:
        raise RuntimeError("Reviewer model was not selected")
    return _nvidia_chat_request(model, messages, role)

def parse_json_reply(reply: str) -> dict:
    try:
        return parse_object(reply)
    except JSONContractError as exc:
        raise RuntimeError(f"Model response contract rejected: {exc}") from exc

def read_targets() -> dict[str, str]:
    result, total = {}, 0
    for name in TARGETS:
        path = ROOT / name
        content = ""
        if path.is_file():
            if path.stat().st_size > MAX_FILE_BYTES:
                raise RuntimeError(f"Target file too large: {name}")
            content = path.read_text(encoding="utf-8", errors="replace")
        total += len(content.encode("utf-8"))
        if total > MAX_CONTEXT_BYTES:
            raise RuntimeError("Selected files exceed context size limit")
        result[name] = content
    return result

def apply_response(reply: str, task: str = "") -> list[str]:
    blocks = parse_file_blocks(reply)
    validated, seen = [], set()
    for raw, content in blocks:
        name = safe_path(raw)
        if name not in TARGETS:
            raise RuntimeError(f"Executor attempted unapproved file: {name}")
        if name in seen:
            raise RuntimeError(f"Duplicate FILE block: {name}")
        seen.add(name)
        validated.append((name, content))
    # Validate every proposed file, including build manifests, before any write.
    prepared = []
    for name, content in validated:
        path = ROOT / name
        old = path.read_text(encoding="utf-8", errors="replace") if path.is_file() else None
        validate_task_scope(name, task)
        validate_candidate(name, old, content, ROOT)
        prepared.append((name, content, old))

    return apply_atomically(ROOT, prepared)

def response_diagnostics(reply: str) -> dict:
    # Store only metadata and a one-way digest; never persist raw model output.
    return {"response_chars": len(reply),
            "response_sha256": hashlib.sha256(reply.encode("utf-8", errors="replace")).hexdigest(),
            "file_headers": len(re.findall(r"(?m)^### FILE:", reply))}

def run_checks() -> tuple[bool, str]:
    if CHECK_PROFILE == "none":
        return True, "No automated check selected; reviewer must not claim tests passed."

    logs = []
    if CHECK_PROFILE == "n64-full":
        for suite in ("netplay/tests", "viewport/tests"):
            clean_before = subprocess.run(
                ["make", "-C", suite, "clean"],
                cwd=ROOT, capture_output=True, text=True,
                timeout=bounded_timeout(60), check=False,
            )
            logs.append(
                f"=== {suite} pre-test clean ===\n"
                f"{clean_before.stdout}\n{clean_before.stderr}"
            )
            if clean_before.returncode != 0:
                logs.append(f"Pre-test clean failed for {suite}: {clean_before.returncode}")
                return False, "\n".join(logs)[-30000:]

            proc = subprocess.run(
                ["make", "-C", suite, "test"],
                cwd=ROOT, capture_output=True, text=True,
                timeout=bounded_timeout(600), check=False,
            )
            logs.append(f"=== {suite} ===\n{proc.stdout}\n{proc.stderr}")

            clean_after = subprocess.run(
                ["make", "-C", suite, "clean"],
                cwd=ROOT, capture_output=True, text=True,
                timeout=bounded_timeout(60), check=False,
            )
            logs.append(
                f"=== {suite} post-test clean ===\n"
                f"{clean_after.stdout}\n{clean_after.stderr}"
            )
            if proc.returncode != 0 or clean_after.returncode != 0:
                logs.append(
                    f"{suite}: test_exit={proc.returncode}, post_clean_exit={clean_after.returncode}"
                )
                return False, "\n".join(logs)[-30000:]

    if CHECK_PROFILE in {"n64-android-arm64", "n64-full"}:
        ndk_home = env("ANDROID_NDK_HOME") or env("ANDROID_NDK_ROOT")
        if not ndk_home:
            return False, "ANDROID_NDK_HOME is not configured; ARM64 NDK build cannot run."
        ndk_build = Path(ndk_home) / "ndk-build"
        if not ndk_build.is_file():
            return False, f"ndk-build was not found at {ndk_build}"
        if not (ROOT / "libretro/jni/Android.mk").is_file():
            return False, "N64 Android project file libretro/jni/Android.mk was not found."
        obj_dir = Path("/tmp/studio-ai-ndk-obj")
        libs_dir = Path("/tmp/studio-ai-ndk-libs")
        # Never let a previous repair attempt's objects or .so satisfy this build.
        shutil.rmtree(obj_dir, ignore_errors=True)
        shutil.rmtree(libs_dir, ignore_errors=True)
        proc = subprocess.run(
            [
                str(ndk_build), "-C", str(ROOT / "libretro/jni"),
                f"NDK_OUT={obj_dir}", f"NDK_LIBS_OUT={libs_dir}",
                "APP_ABI=arm64-v8a", "APP_PLATFORM=android-21",
            ],
            cwd=ROOT, capture_output=True, text=True, timeout=bounded_timeout(1200), check=False,
        )
        logs.append(f"=== Android ARM64 NDK build ===\n{proc.stdout}\n{proc.stderr}")
        output = libs_dir / "arm64-v8a" / "libretro.so"
        if proc.returncode == 0 and not output.is_file():
            return False, ("\n".join(logs) + f"\nExpected ARM64 output missing: {output}")[-30000:]
        if proc.returncode != 0:
            return False, "\n".join(logs)[-30000:]
        elf_header = output.read_bytes()[:20]
        if len(elf_header) < 20 or elf_header[:4] != b"\x7fELF":
            return False, ("\n".join(logs) + "\nNDK output is not a valid ELF shared library.")[-30000:]
        machine = int.from_bytes(elf_header[18:20], "little")
        if machine != 183:
            return False, ("\n".join(logs) + f"\nExpected ELF AArch64 machine=183, got {machine}.")[-30000:]
        return True, "\n".join(logs)[-30000:]

    if CHECK_PROFILE == "python":
        files = [p for p in TARGETS if p.endswith(".py") and (ROOT / p).is_file()]
        if not files:
            return True, "Python syntax check skipped: no targeted Python files."
        env_copy = dict(os.environ)
        env_copy["PYTHONPYCACHEPREFIX"] = "/tmp/studio-ai-pycache"
        proc = subprocess.run(
            [sys.executable, "-m", "py_compile", *files],
            cwd=ROOT, env=env_copy, capture_output=True, text=True,
            timeout=bounded_timeout(90), check=False,
        )
        log = (proc.stdout + "\n" + proc.stderr).strip()
        return proc.returncode == 0, log or f"py_compile exit code: {proc.returncode}"
    return True, "All configured checks passed."

def git_diff() -> str:
    proc = subprocess.run(
        ["git", "diff", "--no-ext-diff", "--", *TARGETS],
        cwd=ROOT, capture_output=True, text=True, timeout=30, check=False,
    )
    return proc.stdout[-60000:]


def write_report(report: dict) -> None:
    """Atomically persist a recoverable checkpoint after each completed stage."""
    now = int(time.time())
    report["updated_at_epoch"] = now
    if report.get("decision") != "in_progress":
        report["finished_at_epoch"] = now
    destination = Path("/tmp/studio_ai_report.json")
    temporary = destination.with_suffix(".json.tmp")
    temporary.write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    temporary.replace(destination)
    summary = env("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as handle:
            handle.write("\n## Studio_ai completion review\n\n")
            handle.write(f"- Status: {report.get('decision')}\n")
            handle.write(f"- NVIDIA model: {report.get('nvidia_model', 'not selected')}\n")
            handle.write(f"- NVIDIA preflight: {report.get('nvidia_preflight', 'not passed')}\n")
            handle.write(f"- Score: {report.get('score', 'not awarded')}/100\n")
            handle.write(f"- Completed steps: {report.get('completed_steps', 0)}\n")
            handle.write(f"- Completion signal: {report.get('completion_signal', 'absent')}\n")
            handle.write(f"- Review: {report.get('final_review', 'No final review')}\n")

def load_prompt(relative: str, fallback: str = "") -> str:
    studio_home = Path(env("STUDIO_AI_HOME", str(Path(__file__).resolve().parents[1]))).resolve()
    prompt_path = studio_home / "prompts" / relative
    try:
        if prompt_path.is_file() and prompt_path.stat().st_size <= 100_000:
            return prompt_path.read_text(encoding="utf-8")
    except OSError:
        pass
    return fallback

ENGINEERING_CHARTER = load_prompt("engineering-charter.md")
CREATIVE_PLAYBOOK = load_prompt("creative-playbook.md")
PROJECT_PROFILE = env("PROJECT_PROFILE", "generic").lower()
PROJECT_BRIEF = ""
if PROJECT_PROFILE == "n64-netplay":
    PROJECT_BRIEF = "\n\n".join(filter(None, [
        load_prompt("projects/n64-netplay.md"),
        load_prompt("projects/n64-forge-vision.md"),
    ]))
elif PROJECT_PROFILE != "generic":
    raise ValueError(f"Unknown PROJECT_PROFILE: {PROJECT_PROFILE}")

PLANNER_SYSTEM = "\n\n".join(filter(None, [
    ENGINEERING_CHARTER,
    CREATIVE_PLAYBOOK,
    PROJECT_BRIEF,
    load_prompt("roles/planner.md", "Plan one bounded, evidence-backed implementation task. Return strict JSON."),
]))
EXECUTOR_SYSTEM = "\n\n".join(filter(None, [
    ENGINEERING_CHARTER,
    CREATIVE_PLAYBOOK,
    PROJECT_BRIEF,
    load_prompt("roles/executor.md", "Implement only the current task and output complete authorized file replacements."),
    "Authorized writable files: " + ", ".join(TARGETS),
]))
REVIEWER_SYSTEM = "\n\n".join(filter(None, [
    ENGINEERING_CHARTER,
    CREATIVE_PLAYBOOK,
    PROJECT_BRIEF,
    load_prompt("roles/reviewer.md", "Review the actual diff and checks skeptically. Return strict JSON and never invent evidence."),
]))

def main() -> int:
    global SELECTED_NVIDIA_MODEL, SELECTED_REVIEWER_MODEL, CYCLE_DEADLINE
    CYCLE_DEADLINE = time.monotonic() + 4 * 60 * 60 + 30 * 60
    report = {
        "goal": GOAL, "targets": TARGETS, "steps": [],
        "target_repository": TARGET_REPOSITORY, "target_ref": TARGET_REF,
        "target_base_ref": TARGET_BASE_REF, "project_profile": PROJECT_PROFILE,
        "check_profile": CHECK_PROFILE, "cycle_index": CYCLE_INDEX,
        "max_cycles": MAX_CYCLES, "prior_cycle_summary": PRIOR_CYCLE_SUMMARY,
        "base_url": NVIDIA_BASE, "model": NVIDIA_MODEL,
        "max_steps": MAX_STEPS, "max_fix_rounds": MAX_FIX_ROUNDS,
        "completed_steps": 0, "decision": "in_progress",
        "score": None, "completion_signal": "", "current_stage": "nvidia_preflight",
    }
    history = []
    # Write an initial checkpoint before contacting the model provider. This survives
    # most runner interruptions and distinguishes preflight from mid-cycle failures.
    write_report(report)
    try:
        selected_model = validate_nvidia_model()
        SELECTED_NVIDIA_MODEL = selected_model
        report.update(nvidia_model=selected_model, nvidia_preflight="passed")
        report["current_stage"] = "reviewer_preflight"
        selected_reviewer_model, reviewer_independent = validate_reviewer_model(selected_model)
        SELECTED_REVIEWER_MODEL = selected_reviewer_model
        report.update(
            reviewer_model=selected_reviewer_model,
            reviewer_model_request=NVIDIA_REVIEWER_MODEL,
            reviewer_independent=reviewer_independent,
            reviewer_preflight="passed" if reviewer_independent else "same_model_fallback",
        )
        report["current_stage"] = "planner"
        plan = parse_json_reply(call_nvidia([
            {"role": "system", "content": PLANNER_SYSTEM},
            {"role": "user", "content": json.dumps({
                "phase": "initial_plan", "original_user_goal": GOAL,
                "allowed_files": read_targets(),
                "prior_cycle_summary": PRIOR_CYCLE_SUMMARY,
                "instruction": ("ابدأ بخطوة عملية واحدة تحقق جزءاً من الهدف. راجع سجل الدورات السابقة، ولا تكرر مهمة أُنجزت واختبارها نجح إلا إذا ظهر تراجع مثبت. " if PRIOR_CYCLE_SUMMARY else "ابدأ بخطوة عملية واحدة تحقق جزءاً من الهدف. ") + "لا تنهِ المشروع هنا.",
            }, ensure_ascii=False)},
        ], "planner"))
        if not valid_planner_plan(plan):
            raise RuntimeError("NVIDIA planner response did not satisfy the strict decision contract")
        if plan.get("decision") == "blocked":
            report.update(decision="blocked", final_review=str(plan.get("review", "Planner blocked.")))
            return 1
        task = plan["next_instruction"].strip()

        for step in range(1, MAX_STEPS + 1):
            # Snapshot the authorized source tree at this task boundary. A previous
            # task's cumulative git diff must never count as progress for this task.
            step_before = read_targets()
            step_before_exists = {name: (ROOT / name).is_file() for name in TARGETS}
            changed_all, check_ok, check_log = [], True, "Not run"
            for fix_round in range(1, MAX_FIX_ROUNDS + 1):
                prompt = (
                    f"الهدف النهائي الأصلي للمستخدم (لا تفقده):\n{GOAL}\n\n"
                    f"المهمة الحالية:\n{task}\n\n"
                    f"الدورة: {step}/{MAX_STEPS} — محاولة الإصلاح: {fix_round}/{MAX_FIX_ROUNDS}\n"
                    f"الملفات المسموح بها ومحتواها:\n{json.dumps(read_targets(), ensure_ascii=False)}"
                )
                if not check_ok and check_log != "Not run":
                    prompt += f"\nأخطاء الفحص السابق:\n{check_log[-12000:]}\nأصلحها."
                report["current_stage"] = "executor"
                messages = [
                    {"role": "system", "content": EXECUTOR_SYSTEM},
                    {"role": "user", "content": prompt},
                ]
                reply = call_nvidia(messages, "executor")
                report["executor_diagnostics"] = response_diagnostics(reply)
                recovery_messages = messages + [
                    {"role": "assistant", "content": reply[:MAX_REPLY_BYTES]},
                ]
                report["executor_recovery_diagnostics"] = []

                last_executor_reply = reply

                def request_executor_format_retry(attempt: int, error: str) -> str:
                    nonlocal last_executor_reply
                    report["current_stage"] = "executor_format_recovery"
                    recovery_messages.extend([
                        {"role": "user", "content": (
                            f"FORMAT RECOVERY ATTEMPT {attempt}/2. The previous response was rejected: {error}. "
                            "Return complete replacement files only. For each file use exactly: "
                            "### FILE: authorized/repository/path then a fenced code block with the "
                            "entire file content. No prose, JSON, summaries, placeholders, omitted "
                            "content, or unapproved paths. Preserve every existing behavior not part "
                            "of the assigned task. If you cannot produce a complete file, return no "
                            "partial implementation and explain the blocker in a strict JSON object."
                        )},
                    ])
                    recovered = call_nvidia(recovery_messages, "executor")
                    report["executor_recovery_diagnostics"].append(response_diagnostics(recovered))
                    recovery_messages.append({"role": "assistant", "content": recovered[:MAX_REPLY_BYTES]})
                    last_executor_reply = recovered
                    return recovered

                try:
                    changed, format_errors = apply_with_format_recovery(
                        reply,
                        lambda candidate: apply_response(candidate, task),
                        request_executor_format_retry,
                        max_attempts=3,
                    )
                    if format_errors:
                        report["executor_diagnostics"]["format_retries"] = len(format_errors)
                        report["executor_diagnostics"]["format_errors"] = format_errors
                except ExecutorFormatExhausted as format_error:
                    report.update(
                        decision="blocked",
                        failed_stage="executor_format_recovery",
                        failure_kind="executor_contract",
                        executor_format_errors=format_error.errors,
                        final_review=(
                            "Executor output did not contain complete authorized file blocks after "
                            "three bounded attempts. No file was applied for this response; "
                            "the cycle stopped without treating a format failure as a test failure."
                        ),
                        completion_signal="",
                    )
                    write_report(report)
                    return 1
                except BuildManifestError as guard_error:
                    report["executor_diagnostics"]["preapply_rejection"] = str(guard_error)
                    check_ok = False
                    check_log = "PRE-APPLY BUILD-MANIFEST REJECTION: " + str(guard_error)
                    continue
                changed_all.extend(p for p in changed if p not in changed_all)
                step_after = read_targets()
                step_after_exists = {name: (ROOT / name).is_file() for name in TARGETS}
                if not has_semantic_file_delta(
                    step_before, step_after, step_before_exists, step_after_exists
                ):
                    check_ok = False
                    check_log = (
                        "SEMANTIC_CHANGE_REQUIRED: this task produced no semantic change relative "
                        "to its own starting snapshot. Earlier cycle diffs do not count as progress. "
                        "Implement the assigned behavior or test gap; do not make cosmetic edits."
                    )
                else:
                    report["current_stage"] = "automated_checks"
                    check_ok, check_log = run_checks()
                if check_ok:
                    break
            if not check_ok:
                report["steps"].append({
                    "step": step, "task": task, "changed": changed_all,
                    "checks_passed": False, "check_log": check_log,
                    "failure_kind": (
                        "semantic_progress" if check_log.startswith("SEMANTIC_CHANGE_REQUIRED")
                        else "automated_checks"
                    ),
                })
                report.update(
                    decision="blocked", final_review="Automated checks still fail after repair limit.",
                    completed_steps=step - 1,
                )
                return 1

            review_payload = {
                "phase": "independent_review_after_step",
                "original_user_goal": GOAL,
                "current_task": task,
                "changed_file_contents": {
                    name: (ROOT / name).read_text(encoding="utf-8", errors="replace")
                    for name in changed_all if (ROOT / name).is_file()
                },
                "changed_files": changed_all,
                "git_diff": git_diff(),
                "automated_checks": {
                    "profile": CHECK_PROFILE, "passed": check_ok, "log": check_log,
                },
                "previous_reviews": history,
                "prior_cycle_summary": PRIOR_CYCLE_SUMMARY,
                "instruction": (
                    "قيّم مدى تحقق الهدف الأصلي بالكامل. إذا لم يكتمل، أعط مهمة تالية محددة. "
                    "لا ترسل إشارة الاكتمال لمجرد نجاح هذه الخطوة."
                ),
            }
            report["current_stage"] = "reviewer"
            reviewer_messages = [
                {"role": "system", "content": REVIEWER_SYSTEM},
                {"role": "user", "content": json.dumps(review_payload, ensure_ascii=False)},
            ]
            review = {}
            reviewer_recovery_errors = []
            for reviewer_attempt in range(3):
                try:
                    raw_review = call_nvidia(reviewer_messages, "reviewer")
                    review = parse_json_reply(raw_review)
                    attempted_tasks = [str(item.get("task", "")) for item in history] + [task]
                    if (usable_review(review) and (
                            review.get("decision") != "continue"
                            or not is_duplicate_task(str(review.get("next_instruction", "")), attempted_tasks))):
                        break
                    reviewer_recovery_errors.append(
                        f"attempt {reviewer_attempt + 1}: reviewer JSON did not satisfy the decision contract or proposed a duplicate task"
                    )
                except (RuntimeError, ValueError, json.JSONDecodeError) as review_error:
                    reviewer_recovery_errors.append(
                        f"attempt {reviewer_attempt + 1}: {type(review_error).__name__}: {review_error}"
                    )
                    raw_review = ""
                reviewer_messages.extend([
                    {"role": "assistant", "content": raw_review[:MAX_REPLY_BYTES]},
                    {"role": "user", "content": (
                        "REVIEW CONTRACT RECOVERY. Return one strict JSON object matching the "
                        "reviewer schema. If not proven complete, decision must be continue and "
                        "next_instruction must be one concrete non-duplicate engineering task. "
                        "Use blocked only for a real blocker and explain it. Do not omit fields."
                    )},
                ])

            attempted_tasks = [str(item.get("task", "")) for item in history] + [task]
            review_task_is_duplicate = (
                isinstance(review, dict) and review.get("decision") == "continue"
                and is_duplicate_task(str(review.get("next_instruction", "")), attempted_tasks)
            )
            if not usable_review(review) or review_task_is_duplicate:
                report["current_stage"] = "planner_recovery"
                completed_tasks = [str(item.get("task", "")) for item in history] + [task]
                recovery_payload = {
                    "phase": "reviewer_contract_recovery",
                    "original_user_goal": GOAL,
                    "current_task_already_checked": task,
                    "reviewer_recovery_errors": reviewer_recovery_errors,
                    "reviewer_response": review,
                    "current_diff": git_diff(),
                    "completed_or_attempted_tasks": completed_tasks,
                    "prior_cycle_summary": PRIOR_CYCLE_SUMMARY,
                    "instruction": (
                        "The reviewer failed its output contract after three attempts. Select exactly one next, "
                        "distinct, evidence-backed implementation task from the original goal and "
                        "current source. Do not repeat listed tasks. Return strict JSON with "
                        "decision=continue and a non-empty next_instruction, or blocked only for "
                        "a concrete blocker. Never claim completion in this recovery response."
                    ),
                }
                recovery = None
                recovery_errors = []
                recovery_messages = [
                    {"role": "system", "content": PLANNER_SYSTEM},
                    {"role": "user", "content": json.dumps(recovery_payload, ensure_ascii=False)},
                ]
                for recovery_attempt in range(2):
                    try:
                        raw_recovery = call_nvidia(recovery_messages, "planner")
                        candidate = parse_json_reply(raw_recovery)
                        candidate_task = str(candidate.get("next_instruction", "")).strip()
                        if (valid_planner_plan(candidate)
                                and candidate.get("decision") == "continue"
                                and candidate_task
                                and not is_duplicate_task(candidate_task, completed_tasks)):
                            recovery = candidate
                            break
                        recovery_errors.append(
                            f"attempt {recovery_attempt + 1}: planner response was not a distinct continue task"
                        )
                    except (RuntimeError, ValueError, json.JSONDecodeError) as recovery_error:
                        recovery_errors.append(
                            f"attempt {recovery_attempt + 1}: {type(recovery_error).__name__}: {recovery_error}"
                        )
                        raw_recovery = ""
                    recovery_messages.extend([
                        {"role": "assistant", "content": raw_recovery[:MAX_REPLY_BYTES]},
                        {"role": "user", "content": (
                            "PLANNER RECOVERY CONTRACT FAILED. Return exactly one JSON object with "
                            "decision='continue' and a concrete, non-empty next_instruction that is "
                            "different from every attempted task. Do not use markdown fences or prose. "
                            "Do not claim completion. If no safe task exists, return decision='blocked' "
                            "with a specific blocker and review explanation."
                        )},
                    ])
                if recovery is None:
                    report.update(
                        decision="blocked",
                        final_review=(
                            "Reviewer contract failed after three attempts and planner recovery "
                            "failed after two validated attempts. No unreviewed result can be published."
                        ),
                        reviewer_recovery_errors=reviewer_recovery_errors,
                        planner_recovery_errors=recovery_errors,
                        completion_signal="",
                    )
                    return 1
                recovered_task = str(recovery["next_instruction"]).strip()
                review = {
                    "score": 0, "goal_met": False, "decision": "continue",
                    "completion_signal": "",
                    "review": "Reviewer output contract recovered through validated planner fallback.",
                    "evidence": [],
                    "unmet_requirements": ["Project acceptance criteria remain unproven."],
                    "acceptance_checks": [],
                    "next_instruction": recovered_task,
                }
                report["planner_recovery_diagnostics"] = response_diagnostics(
                    json.dumps(recovery, ensure_ascii=False)
                )
                report["planner_recovery_errors"] = recovery_errors
            try:
                score = int(review.get("score", 0))
            except (TypeError, ValueError):
                score = 0
            score = max(0, min(MAX_SCORE, score))
            unmet = review.get("unmet_requirements", [])
            evidence = review.get("evidence", [])
            checks = review.get("acceptance_checks", [])
            checks_pass = isinstance(checks, list) and bool(checks) and all(
                isinstance(item, dict) and item.get("passed") is True for item in checks
            )
            signal = str(review.get("completion_signal", "")).strip()
            valid_completion = (
                review.get("decision") == "complete"
                and review.get("goal_met") is True
                and score >= PASS_SCORE
                and signal == COMPLETION_SIGNAL
                and isinstance(evidence, list) and bool(evidence)
                and isinstance(unmet, list) and not unmet
                and checks_pass
            )
            entry = {
                "step": step, "task": task, "changed": changed_all,
                "checks_passed": check_ok, "check_profile": CHECK_PROFILE,
                "check_log": check_log, "score": score,
                "goal_met": review.get("goal_met") is True,
                "decision": review.get("decision", "continue"),
                "review": str(review.get("review", "")),
                "evidence": evidence, "unmet_requirements": unmet,
                "acceptance_checks": checks,
                "completion_signal": signal if valid_completion else "",
            }
            report["steps"].append(entry)
            report["completed_steps"] = step
            report["score"] = score
            report["final_review"] = entry["review"]
            history.append(entry)
            # Persist the last fully checked and reviewed checkpoint before any next model call.
            write_report(report)

            if valid_completion:
                report.update(decision="complete", completion_signal=COMPLETION_SIGNAL)
                return 0

            if review.get("decision") == "blocked":
                report.update(decision="blocked", completion_signal="")
                return 1

            task = str(review.get("next_instruction", "")).strip()
            previous_tasks = [str(item.get("task", "")) for item in history]
            if not task or is_duplicate_task(task, previous_tasks):
                report.update(
                    decision="blocked",
                    final_review=(
                        "Reviewer/planner did not provide a distinct next task. "
                        "Duplicate or empty tasks are rejected to prevent repeated cycles."
                    ),
                    completion_signal="",
                )
                return 1

        report.update(
            decision="limit_reached", completion_signal="",
            final_review=f"Reached MAX_STEPS={MAX_STEPS}; verified tasks are ready for the next cycle.",
        )
        return 0
    except Exception as exc:
        report.update(
            decision="error",
            error_type=type(exc).__name__,
            failed_stage=report.get("current_stage", "unknown"),
            final_review=f"Cycle stopped safely: {exc}",
            completion_signal="",
        )
        return 2
    finally:
        write_report(report)

if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"Studio_ai orchestrator error: {exc}", file=sys.stderr)
        raise SystemExit(2)
