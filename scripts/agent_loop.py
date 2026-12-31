"""Safe, bounded agent loop for GitHub Actions."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path, PurePosixPath

ROOT = Path.cwd().resolve()
MAX_RESPONSE_BYTES = 2_000_000
MAX_RETRIES = 4
PROTECTED_PARTS = {".git", ".github", "__pycache__"}
PROTECTED_NAMES = {".env", ".env.local", "agent_loop.py"}
FENCE = chr(96) * 3
FILE_BLOCK = re.compile(
    r"^### FILE: ([^\r\n]+)\r?\n"
    + re.escape(FENCE)
    + r"[^\r\n]*\r?\n(.*?)^"
    + re.escape(FENCE)
    + r"[ \t]*$",
    re.MULTILINE | re.DOTALL,
)


class NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, new_url):
        return None


def required_env(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise ValueError(f"Missing required environment variable: {name}")
    return value


API_KEY = required_env("AI_API_KEY")
BASE_URL = required_env("BASE_URL").rstrip("/")
MODEL = required_env("MODEL")
INSTRUCTION = required_env("INSTRUCTION")
RAW_TARGETS = required_env("TARGETS")
CHECK_PROFILE = os.environ.get("CHECK_PROFILE", "none").strip().lower() or "none"

try:
    MAX_ITERS = int(os.environ.get("MAX_ITERS", "4"))
except ValueError as exc:
    raise ValueError("MAX_ITERS must be an integer from 1 to 8") from exc

if not 1 <= MAX_ITERS <= 8:
    raise ValueError("MAX_ITERS must be between 1 and 8")
if CHECK_PROFILE not in {"none", "python"}:
    raise ValueError("Check profile must be 'none' or 'python'")

parsed_base = urllib.parse.urlparse(BASE_URL)
if (
    parsed_base.scheme != "https"
    or parsed_base.hostname != "integrate.api.nvidia.com"
    or parsed_base.port not in {None, 443}
    or parsed_base.username
    or parsed_base.password
    or parsed_base.query
    or parsed_base.fragment
):
    raise ValueError("BASE_URL must be the approved NVIDIA HTTPS API endpoint")


def safe_relative_path(raw: str) -> str:
    raw = raw.strip()
    if "\\" in raw:
        raise ValueError(f"Backslashes are not allowed in target paths: {raw!r}")
    path = PurePosixPath(raw)
    if not raw or path.is_absolute() or any(part in {"", ".", ".."} for part in path.parts):
        raise ValueError(f"Unsafe target path: {raw!r}")
    if any(part in PROTECTED_PARTS for part in path.parts):
        raise ValueError(f"Protected directory cannot be targeted: {raw!r}")
    if path.name in PROTECTED_NAMES or path.suffix == ".pyc":
        raise ValueError(f"Protected file cannot be targeted: {raw!r}")

    candidate = (ROOT / Path(*path.parts)).resolve()
    if candidate != ROOT and ROOT not in candidate.parents:
        raise ValueError(f"Target escapes repository: {raw!r}")

    current = ROOT
    for part in path.parts:
        current = current / part
        if current.is_symlink():
            raise ValueError(f"Symlink targets are not allowed: {raw!r}")
    return path.as_posix()


TARGETS = list(dict.fromkeys(safe_relative_path(p) for p in RAW_TARGETS.split(",") if p.strip()))
if not TARGETS:
    raise ValueError("TARGETS must contain at least one relative file path")
if len(TARGETS) > 30:
    raise ValueError("At most 30 target files may be specified")


def call_llm(messages: list[dict[str, str]]) -> str:
    url = f"{BASE_URL}/chat/completions"
    payload = json.dumps(
        {"model": MODEL, "messages": messages, "temperature": 0.2}
    ).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=payload,
        headers={
            "Authorization": f"Bearer {API_KEY}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    opener = urllib.request.build_opener(NoRedirectHandler())

    for attempt in range(MAX_RETRIES):
        try:
            with opener.open(request, timeout=120) as response:
                raw = response.read(MAX_RESPONSE_BYTES + 1)
            if len(raw) > MAX_RESPONSE_BYTES:
                raise RuntimeError("Model response exceeded the 2 MB safety limit")
            data = json.loads(raw.decode("utf-8"))
            content = data["choices"][0]["message"]["content"]
            if not isinstance(content, str) or not content.strip():
                raise RuntimeError("Model returned an empty or invalid message")
            return content
        except urllib.error.HTTPError as exc:
            body = exc.read(2000).decode("utf-8", errors="replace")
            if exc.code not in {429, 500, 502, 503, 504} or attempt == MAX_RETRIES - 1:
                raise RuntimeError(f"Model API returned HTTP {exc.code}: {body}") from exc
            retry_after = exc.headers.get("Retry-After", "")
            delay = min(30, int(retry_after)) if retry_after.isdigit() else 2 ** attempt
            time.sleep(delay)
        except (urllib.error.URLError, TimeoutError) as exc:
            if attempt == MAX_RETRIES - 1:
                raise RuntimeError(f"Model API request failed: {exc}") from exc
            time.sleep(2 ** attempt)

    raise RuntimeError("Model API retry limit reached")


def read_files() -> dict[str, str]:
    result: dict[str, str] = {}
    for relative in TARGETS:
        path = ROOT / relative
        if path.is_file():
            if path.stat().st_size > MAX_RESPONSE_BYTES:
                raise RuntimeError(f"Target file is too large to send to model: {relative}")
            result[relative] = path.read_text(encoding="utf-8", errors="replace")
        else:
            result[relative] = ""
    return result


def apply_files(reply: str) -> list[str]:
    blocks = FILE_BLOCK.findall(reply)
    changed: list[str] = []
    for raw_path, content in blocks:
        relative = safe_relative_path(raw_path)
        if relative not in TARGETS:
            raise RuntimeError(f"Model attempted to edit an unapproved target: {relative}")

        path = ROOT / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.is_symlink():
            raise RuntimeError(f"Refusing to overwrite symlink: {relative}")

        old = path.read_text(encoding="utf-8", errors="replace") if path.is_file() else None
        if old != content:
            path.write_text(content, encoding="utf-8", newline="\n")
            changed.append(relative)
    return changed


def run_check() -> tuple[int, str]:
    if CHECK_PROFILE == "none":
        return 0, "No automated check selected."

    python_files = sorted(
        relative
        for relative in TARGETS
        if relative.endswith(".py") and (ROOT / relative).is_file()
    )
    if not python_files:
        return 0, "Python check selected; no targeted Python files exist."

    env = dict(os.environ)
    env["PYTHONPYCACHEPREFIX"] = "/tmp/studio-ai-pycache"
    result = subprocess.run(
        [sys.executable, "-m", "py_compile", *python_files],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    return result.returncode, (result.stdout + "\n" + result.stderr).strip()


SYSTEM_MESSAGE = (
    "أنت منفذ تعديلات برمجية. التزم بالملفات المسموح بها فقط. "
    "عند تعديل ملف، أخرج محتواه الكامل بهذا التنسيق الحرفي:\n"
    "### FILE: المسار\n" + FENCE + "lang\nالمحتوى الكامل\n" + FENCE + "\n"
    "لا تكتب أوامر طرفية ولا تحاول تعديل ملفات غير مذكورة. "
    "لا تكتب DONE إلا بعد تحقق المطلوب وعدم وجود أخطاء."
)


def main() -> int:
    files = read_files()
    messages: list[dict[str, str]] = [
        {"role": "system", "content": SYSTEM_MESSAGE},
        {
            "role": "user",
            "content": (
                f"المطلوب:\n{INSTRUCTION}\n\n"
                f"الملفات المسموح بها ومحتواها:\n"
                f"{json.dumps(files, ensure_ascii=False)}"
            ),
        },
    ]

    for iteration in range(1, MAX_ITERS + 1):
        reply = call_llm(messages)
        changed = apply_files(reply)
        code, logs = run_check()
        messages.append({"role": "assistant", "content": reply})

        if code != 0:
            messages.append(
                {
                    "role": "user",
                    "content": (
                        f"الدورة {iteration}: فشل الفحص (exit={code}).\n"
                        f"{logs[-4000:]}\nأصلح الأخطاء في الملفات المسموح بها فقط."
                    ),
                }
            )
            continue

        verification_messages = messages + [
            {
                "role": "user",
                "content": (
                    f"الدورة {iteration}: الفحص انتهى بنجاح. "
                    f"الملفات التي تغيرت: {changed}. "
                    f"نتيجة الفحص: {logs[-2000:]}. "
                    "راجع المطلوب والملفات. إذا اكتمل فعلاً فاكتب DONE في سطر مستقل، "
                    "وإلا أخرج التعديلات الناقصة بتنسيق FILE المحدد."
                ),
            }
        ]
        verify = call_llm(verification_messages)
        if re.search(r"(?m)^DONE\s*$", verify):
            print(f"Finished at iteration {iteration}; changed {len(changed)} file(s).")
            return 0

        messages.append({"role": "assistant", "content": verify})
        next_changed = apply_files(verify)
        if next_changed:
            check_code, check_logs = run_check()
            if check_code != 0:
                messages.append(
                    {
                        "role": "user",
                        "content": f"فشل الفحص بعد التحقق:\n{check_logs[-4000:]}",
                    }
                )

    print("Reached MAX_ITERS without verified DONE.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"agent-loop error: {exc}", file=sys.stderr)
        raise SystemExit(2)
