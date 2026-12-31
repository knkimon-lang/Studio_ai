import json, os, re, subprocess, sys, urllib.request

API_KEY = os.environ["AI_API_KEY"]
BASE_URL = os.environ["BASE_URL"].rstrip("/")
MODEL = os.environ["MODEL"]
INSTRUCTION = os.environ["INSTRUCTION"]
TARGETS = [p.strip() for p in os.environ["TARGETS"].split(",") if p.strip()]
CHECK_CMD = os.environ.get("CHECK_CMD", "").strip()
MAX_ITERS = int(os.environ.get("MAX_ITERS", "4"))

def call_llm(messages):
    url = f"{BASE_URL}/chat/completions"
    payload = json.dumps({"model": MODEL, "messages": messages, "temperature": 0.2}).encode()
    req = urllib.request.Request(
        url, data=payload,
        headers={"Authorization": f"Bearer {API_KEY}", "Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=120) as r:
        data = json.loads(r.read().decode())
    return data["choices"][0]["message"]["content"]

def read_files():
    out = {}
    for p in TARGETS:
        if os.path.exists(p):
            with open(p, "r", encoding="utf-8", errors="replace") as f:
                out[p] = f.read()
    return out

def apply_files(reply):
    blocks = re.findall(r"### FILE:\s*([^\n]+)\n```[^\n]*\n(.*?)```", reply, flags=re.S)
    for path, content in blocks:
        path = path.strip()
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(content)
    return len(blocks)

def run_check():
    if not CHECK_CMD:
        return 0, "No check command configured."
    p = subprocess.run(CHECK_CMD, shell=True, capture_output=True, text=True)
    return p.returncode, (p.stdout + "\n" + p.stderr).strip()

system_msg = (
    "أنت منفذ تعديلات برمجية. عند تعديل أي ملف، اكتب:\n"
    "### FILE: المسار\n```lang\nالمحتوى الكامل\n```\n"
    "وعندما يكتمل المطلوب ولا توجد أخطاء، اكتب في سطر مستقل: DONE"
)

files = read_files()
messages = [
    {"role": "system", "content": system_msg},
    {"role": "user", "content": f"المطلوب:\n{INSTRUCTION}\n\nالملفات:\n{json.dumps(files, ensure_ascii=False)}"},
]

for i in range(1, MAX_ITERS + 1):
    reply = call_llm(messages)
    changed = apply_files(reply)
    code, logs = run_check()

    if code != 0:
        messages.append({"role": "assistant", "content": reply})
        messages.append({"role": "user", "content": f"الدورة {i}: فشل الفحص (exit={code}). الأخطاء:\n{logs[-4000:]}\nأصلحها."})
        continue

    messages.append({"role": "assistant", "content": reply})
    messages.append({
        "role": "user",
        "content": f"الدورة {i}: لا توجد أخطاء (تم تحديث {changed} ملف). المخرجات:\n{logs[-2000:]}\nهل اكتمل المطلوب بدقة؟ إن نعم فاكتب DONE، وإلا أكمل التعديل."
    })
    verify = call_llm(messages)
    if re.search(r"\bDONE\b", verify):
        print(f"Finished at iteration {i}")
        sys.exit(0)
    messages.append({"role": "assistant", "content": verify})

print("Reached max iterations without DONE")
sys.exit(1)
