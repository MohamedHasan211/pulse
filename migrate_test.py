# -*- coding: utf-8 -*-
"""الترحيل: بيانات النسخة القديمة (جوه مجلد البرنامج) لازم تظهر في الجديدة."""
import json, os, shutil, subprocess, sys, tempfile, time, urllib.request

SRC = os.environ.get("PULSE_SRC") or os.path.dirname(os.path.abspath(__file__))
TMP = os.path.join(tempfile.gettempdir(), "pulse-migtest")
APP = os.path.join(TMP, "app")
DATA = os.path.join(TMP, "data")
PORT = 8991
ok = True


def check(name, cond, extra=""):
    global ok
    print(("  PASS  " if cond else "  FAIL  ") + name + (("  " + str(extra)) if extra else ""))
    if not cond:
        ok = False


def req(url, data=None, hdr=None, timeout=12):
    r = urllib.request.Request(url, data=json.dumps(data).encode() if data is not None else None,
                               headers=dict({"Content-Type": "application/json"}, **(hdr or {})))
    try:
        with urllib.request.urlopen(r, timeout=timeout) as f:
            return json.loads(f.read().decode())
    except urllib.error.HTTPError as e:
        return json.loads(e.read().decode())


shutil.rmtree(TMP, ignore_errors=True)
os.makedirs(APP); os.makedirs(DATA)
for f in ("server.py", "index.html", "content.py", "VERSION", "pulse.ico"):
    if os.path.exists(os.path.join(SRC, f)):
        shutil.copy2(os.path.join(SRC, f), os.path.join(APP, f))

# --- الشكل القديم: الملفات جوه مجلد البرنامج ---
legacy_state = {
    "rooms": {"OLD1": {"id": "OLD1", "code": "OLD1", "max_intensity": "heavy",
                       "allow_media": False, "safe_word": "قهوة", "current_wave": 2,
                       "status": "active", "created_at": time.time() - 3600,
                       "expires_at": time.time() + 3600}},
    "room_players": {"OLD1:0": {"id": "OLD1:0", "room_id": "OLD1", "idx": 0,
                                "temp_name": "محمد", "display_name": "محمد", "role": "holder",
                                "is_host": True, "is_connected": True, "token": "OLDTOKEN1234567890",
                                "rebellions": 0, "shadow_used": 0}},
    "cards": {"OLD1:c1": {"id": "OLD1:c1", "room_id": "OLD1", "type": "use", "wave": 2,
                          "text": "بطاقة كتبتها أمس", "created_by": "p0"},
              "bank:0": {"id": "bank:0", "room_id": None, "type": "q", "wave": 1,
                         "text": "بطاقة من بنك اللعبة"}},
    "room_harmony": {}, "played_cards": {}, "power_actions": {}, "media_uploads": {}, "session_logs": {},
}
json.dump(legacy_state, open(os.path.join(APP, "pulse-state.json"), "w", encoding="utf-8"),
          ensure_ascii=False)
json.dump([{"text": "بطاقة بنكه القديمة", "wave": 1, "type": "use", "at": time.time()}],
          open(os.path.join(APP, "my-cards.json"), "w", encoding="utf-8"), ensure_ascii=False)
os.makedirs(os.path.join(APP, "media"))
open(os.path.join(APP, "media", "m1.jpg"), "wb").write(b"\xff\xd8\xff\xd9")

before = {f: open(os.path.join(APP, f), "rb").read()
          for f in ("pulse-state.json", "my-cards.json")}

env = dict(os.environ, PULSE_DATA=DATA)
env.pop("PULSE_URL", None)


def start():
    p = subprocess.Popen([sys.executable, os.path.join(APP, "server.py"), "--port", str(PORT),
                          "--no-tunnel"], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    time.sleep(2.2)
    return p


def stop(p):
    p.terminate()
    try:
        return p.communicate(timeout=6)[0].decode(errors="replace")
    except Exception:
        p.kill()
        return ""


print("1. أول تشغيل بعد التحديث: مفيش حاجة في %APPDATA%، والقديم موجود")
p = start()
try:
    st = json.load(open(os.path.join(DATA, "pulse-state.json"), encoding="utf-8"))
    check("الغرفة القديمة وصلت", "OLD1" in st["rooms"])
    check("لاعبها وصل", "OLD1:0" in st["room_players"])
    check("كلمة الأمان زي ما هي", st["rooms"]["OLD1"]["safe_word"] == "قهوة")
    bank = json.load(open(os.path.join(DATA, "my-cards.json"), encoding="utf-8"))
    texts = [r["text"] for r in bank]
    check("بنكه القديم وصل", "بطاقة بنكه القديمة" in texts, texts)
    check("بطاقته اللي كتبها جوه الغرفة بقت في بنكه", "بطاقة كتبتها أمس" in texts)
    check("مفيش تكرار", len(texts) == len(set(texts)))
    check("الصورة اتنقلت", os.path.exists(os.path.join(DATA, "media", "m1.jpg")))
    check("الأصل لسه مكانه", os.path.exists(os.path.join(APP, "media", "m1.jpg")))
finally:
    log = stop(p)
print("   ", [l.strip() for l in log.splitlines() if ">>>" in l or "Restored" in l][:3])

print("2. ملفات النسخة القديمة ما اتلمستش")
for f, raw in before.items():
    check("%s زي ما هو" % f, open(os.path.join(APP, f), "rb").read() == raw)

print("3. تشغيل تاني: مفيش تكرار")
p = start()
try:
    bank2 = json.load(open(os.path.join(DATA, "my-cards.json"), encoding="utf-8"))
    check("البنك ما اتضاعفش", len(bank2) == len(bank), "%d -> %d" % (len(bank), len(bank2)))
    st2 = json.load(open(os.path.join(DATA, "pulse-state.json"), encoding="utf-8"))
    check("الغرفة لسه واحدة", "OLD1" in st2["rooms"])
finally:
    stop(p)

print("4. عنده بيانات في الاتنين: الجديد ما يتكتبش عليه")
fresh = req  # noqa
json.dump({"rooms": {"NEW1": {"id": "NEW1", "code": "NEW1", "max_intensity": "mid",
                              "allow_media": True, "safe_word": "شاي", "current_wave": 1,
                              "status": "waiting", "created_at": time.time(),
                              "expires_at": time.time() + 3600}},
           "room_players": {}, "cards": {}, "room_harmony": {}, "played_cards": {},
           "power_actions": {}, "media_uploads": {}, "session_logs": {}},
          open(os.path.join(DATA, "pulse-state.json"), "w", encoding="utf-8"), ensure_ascii=False)
p = start()
try:
    st3 = json.load(open(os.path.join(DATA, "pulse-state.json"), encoding="utf-8"))
    check("الغرفة الجديدة موجودة", "NEW1" in st3["rooms"])
    check("القديمة اتضافت معاها", "OLD1" in st3["rooms"])
    check("كلمة سر الجديدة ما اتغيرتش", st3["rooms"]["NEW1"]["safe_word"] == "شاي")
finally:
    stop(p)

print("\n" + ("كله عدّى" if ok else "فيه فشل"))
sys.exit(0 if ok else 1)
