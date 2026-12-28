# -*- coding: utf-8 -*-
"""اختبار التحديث: الكود بيتبدّل، بياناته ما بتتمسحش."""
import json, os, shutil, subprocess, sys, tempfile, time, urllib.request, zipfile, hashlib, socket, io

SRC = os.environ.get("PULSE_SRC") or os.path.dirname(os.path.abspath(__file__))
TMP = os.path.join(tempfile.gettempdir(), "pulse-updtest")
APP = os.path.join(TMP, "app")
DATA = os.path.join(TMP, "data")
REL = os.path.join(TMP, "release")
PORT = 8931
MAN_PORT = 8932


def free(p):
    s = socket.socket()
    try:
        s.bind(("127.0.0.1", p)); return True
    except OSError:
        return False
    finally:
        s.close()


def req(url, data=None, hdr=None, timeout=15):
    r = urllib.request.Request(url, data=json.dumps(data).encode() if data is not None else None,
                               headers=dict({"Content-Type": "application/json"}, **(hdr or {})))
    try:
        with urllib.request.urlopen(r, timeout=timeout) as f:
            return json.loads(f.read().decode())
    except urllib.error.HTTPError as e:
        return json.loads(e.read().decode())


shutil.rmtree(TMP, ignore_errors=True)
os.makedirs(APP); os.makedirs(DATA); os.makedirs(REL)
for f in ("server.py", "index.html", "content.py", "VERSION", "pulse.ico"):
    if os.path.exists(os.path.join(SRC, f)):
        shutil.copy2(os.path.join(SRC, f), os.path.join(APP, f))

env = dict(os.environ, PULSE_DATA=DATA, PULSE_UPDATE_URL="http://127.0.0.1:%d/latest.json" % MAN_PORT)
env.pop("PULSE_URL", None)
srv = subprocess.Popen([sys.executable, os.path.join(APP, "server.py"), "--port", str(PORT), "--no-tunnel"],
                       env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
time.sleep(1.6)
B = "http://127.0.0.1:%d/api/v1" % PORT
ok = True


def check(name, cond, extra=""):
    global ok
    print(("  PASS  " if cond else "  FAIL  ") + name + (("  " + str(extra)) if extra else ""))
    if not cond:
        ok = False


try:
    print("1. البيانات في مجلد المستخدم")
    check("state file مش في مجلد الكود", not os.path.exists(os.path.join(APP, "pulse-state.json")))

    r = req(B + "/rooms", {"tempName": "محمد", "gender": "m", "maxIntensity": "heavy",
                           "allowMedia": False, "ageOk": True})
    d = r.get("data") or {}
    code, tok = d.get("roomCode"), d.get("token")
    check("الغرفة اتعملت", bool(code), r.get("error"))
    H = {"X-Room-Token": tok}
    time.sleep(0.3)
    sp = os.path.join(DATA, "pulse-state.json")
    st = json.load(open(sp, encoding="utf-8"))
    # بطاقة كتبها جوه اللعبة (زي اللي بتتحفظ في غرفته)
    st["cards"]["c_user_1"] = {"id": "c_user_1", "room_id": code, "type": "use", "wave": 1,
                               "text": "بطاقة كتبتها بنفسي", "text_m": "بطاقة كتبتها بنفسي",
                               "text_f": "بطاقة كتبتها بنفسي", "created_by": "p0"}
    json.dump(st, open(sp, "w", encoding="utf-8"), ensure_ascii=False)
    check("بطاقته موجودة قبل التحديث", "c_user_1" in st["cards"])

    print("2. بنك شخصي بيفضل بعد التحديث")
    r = req(B + "/rooms/%s/save-card" % code, {"text": "حاجة من بنكي", "wave": 2}, H)
    check("اتحفظت في البنك", (r.get("data") or {}).get("saved") == 1, r.get("error"))
    check("ملف البنك موجود", os.path.exists(os.path.join(DATA, "my-cards.json")))

    v = req(B + "/rooms/%s/version" % code, None, H)
    check("نسخة 1.0.0", (v.get("data") or {}).get("version") == "1.0.0", v)

    print("3. نسخة جديدة بتنزل")
    stage = os.path.join(REL, "pulse")
    os.makedirs(stage)
    for f in ("server.py", "index.html", "content.py", "pulse.ico"):
        shutil.copy2(os.path.join(APP, f), os.path.join(stage, f))
    s2 = open(os.path.join(stage, "server.py"), encoding="utf-8").read().replace(
        'APP_VERSION = "1.0.0"', 'APP_VERSION = "1.0.1"')
    open(os.path.join(stage, "server.py"), "w", encoding="utf-8").write(s2)
    h2 = open(os.path.join(stage, "index.html"), encoding="utf-8").read().replace(
        "<title>", "<!-- v1.0.1 --><title>")
    open(os.path.join(stage, "index.html"), "w", encoding="utf-8").write(h2)
    zp = os.path.join(REL, "pulse.zip")
    with zipfile.ZipFile(zp, "w") as z:
        for f in os.listdir(stage):
            z.write(os.path.join(stage, f), "pulse/" + f)
    sha = hashlib.sha256(open(zp, "rb").read()).hexdigest()
    json.dump({"version": "1.0.1", "url": "http://127.0.0.1:%d/pulse.zip" % MAN_PORT,
               "sha256": sha}, open(os.path.join(REL, "latest.json"), "w"))

    man = subprocess.Popen([sys.executable, "-m", "http.server", str(MAN_PORT), "--directory", REL],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(1.0)
    try:
        r = req(B + "/rooms/%s/update" % code, {}, H, timeout=40)
        d = r.get("data") or {}
        check("التحديث نجح", d.get("updated") is True, r)
        check("النسخة الجديدة 1.0.1", d.get("to") == "1.0.1")
        disk = open(os.path.join(APP, "index.html"), encoding="utf-8").read()
        check("الكود على الديسك اتغيّر", "<!-- v1.0.1 -->" in disk)
        sv = open(os.path.join(APP, "server.py"), encoding="utf-8").read()
        check("server.py الجديد", 'APP_VERSION = "1.0.1"' in sv)

        print("4. بياناته بعد التحديث")
        st2 = json.load(open(os.path.join(DATA, "pulse-state.json"), encoding="utf-8"))
        check("الغرفة لسه موجودة", code in st2["rooms"])
        check("بطاقته لسه موجودة", "c_user_1" in st2["cards"]
              and "بنفسي" in st2["cards"]["c_user_1"]["text"])
        bk = json.load(open(os.path.join(DATA, "my-cards.json"), encoding="utf-8"))
        check("بنكه لسه موجود", len(bk) == 1 and "بنكي" in bk[0]["text"])
        check("مفيش ملف حالة في مجلد الكود", not os.path.exists(os.path.join(APP, "pulse-state.json")))
    finally:
        man.terminate()
finally:
    srv.terminate()
    try:
        srv.wait(timeout=5)
    except Exception:
        srv.kill()

print("\n" + ("كله عدّى" if ok else "فيه فشل"))
sys.exit(0 if ok else 1)
