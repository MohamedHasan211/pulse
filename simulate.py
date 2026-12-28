#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""بريف PULSE: عميلين محاكيين + عميل تالت بره الغرفة.

بيغطي: التناغم، الأربع موجات، عصيان + اعتذار، ظل + رفض، الكلمة الآمنة،
المسح، ورفض أي حد مش لاعب في الغرفة.

  python3 server.py &
  python3 simulate.py
"""
import json
import os
import shutil
import socket as _sock
import subprocess
import tempfile
import time
import urllib.error
import urllib.request

BASE = os.environ.get("PULSE_URL", "http://127.0.0.1:8099")
HERE = os.path.dirname(os.path.abspath(__file__))
SHOTS = os.path.join(HERE, "shots")
# نفس قاعدة السيرفر بالحرف: PULSE_DATA، وإلا %APPDATA%\Pulse (أو ~/Pulse على لينكس)
DATA = (os.environ.get("PULSE_DATA")
        or os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "Pulse"))
STATE = os.path.join(DATA, "pulse-state.json")
os.makedirs(SHOTS, exist_ok=True)
# كروم من البيئة أو من الـPATH، مش مسار مثبّت على جهاز حد
CHROME = (os.environ.get("PULSE_CHROME")
          or shutil.which("google-chrome") or shutil.which("google-chrome-stable")
          or shutil.which("chromium") or shutil.which("chromium-browser"))
PIN = os.environ.get("PULSE_DNS_PIN")
if PIN:
    _h, _ip = PIN.split("=")
    _orig = _sock.getaddrinfo
    def _gai(host, port, *a, **k):
        return _orig(_ip if host == _h else host, port, *a, **k)
    _sock.getaddrinfo = _gai
CODE = None


def api(method, path, body=None, token=None):
    data = json.dumps(body).encode() if body is not None else None
    h = {"content-type": "application/json"}
    if token:
        h["X-Room-Token"] = token
    req = urllib.request.Request(BASE + "/api/v1" + path, data=data, headers=h, method=method)
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode())


ROUTES = {
    "sw": ("POST", "/safe-word"), "harmony": ("POST", "/harmony"),
    "begin": ("POST", "/start"), "wave_go": ("POST", "/wave"),
    "pick": ("POST", "/cards/play"), "obey": ("POST", "/played-cards"),
    "rebel": ("POST", "/power/rebel"), "paid": ("POST", "/played-cards"),
    "shadow_done": ("POST", "/played-cards"), "next": ("POST", "/turn/next"),
    "gate": ("PATCH", "/wave"), "final_pick": ("POST", "/final-card"),
    "write": ("POST", "/cards"), "shadow_write": ("POST", "/shadow"),
    "rename": ("PATCH", "/players/other"), "kill": ("POST", "/end"),
    "end_choice": ("POST", "/end-choice"),
}


def shape(a, b):
    if a == "pick": return {"index": b["i"]}
    if a == "obey": return {"status": "accepted"}
    if a == "paid": return {"status": "completed"}
    if a == "shadow_done": return {"status": "accepted" if b.get("obey", True) else "rejected"}
    if a == "gate": return {"upgrade": bool(b.get("up"))}
    if a == "write": return {"text": b.get("text"), "wave": b.get("w")}
    if a == "rename": return {"displayName": b.get("name")}
    if a == "end_choice": return {"keep": bool(b.get("keep"))}
    if a == "kill": return {"reason": b.get("reason", "kill")}
    if a == "sw": return {"word": b.get("word")}
    if a == "harmony":
        q = b["secrets"]
        return {"wantMost": q["want"]["t"], "wantChips": q["want"]["chips"],
                "willing": q["take"]["t"], "willingChips": q["take"]["chips"],
                "notWilling": q["no"]["t"], "notWillingChips": q["no"]["chips"]}
    if a == "shadow_write": return {"text": b.get("text")}
    return {}


class P:
    def __init__(self, label):
        self.label = label; self.token = None; self.view = None

    def act(self, **kw):
        a = kw.pop("a")
        m, p = ROUTES[a]
        st, j = api(m, "/rooms/%s%s" % (CODE, p), shape(a, kw), self.token)
        if not j.get("success"):
            raise SystemExit("!! %s %s -> %s %s" % (self.label, a, st, j.get("error")))
        d = j["data"]
        if d.get("gone"):
            self.view = None; return {"screen": "gone"}
        self.view = d["room"]; return self.view

    def look(self):
        st, j = api("GET", "/rooms/%s" % CODE, None, self.token)
        if st in (403, 404):
            self.view = None; return {"screen": "gone"}
        self.view = j["data"]["room"]; return self.view

    def shot(self, tag):
        if os.environ.get("NO_SHOTS"):
            print("   (shot %s skipped)" % tag)
            return None
        if not CHROME:
            print("   (shot %s skipped: مفيش كروم، حط PULSE_CHROME)" % tag)
            return None
        path = os.path.join(SHOTS, "%s.png" % tag)
        extra = []
        if PIN:
            extra = ["--host-resolver-rules=MAP %s %s" % (_h, _ip)]
        subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--no-sandbox",
                        "--hide-scrollbars", "--window-size=390,844",
                        "--force-device-scale-factor=2", "--virtual-time-budget=6000",
                        "--user-data-dir=" + tempfile.mkdtemp(prefix="pulse-chrome-"),
                        "--screenshot=" + path] + extra + [
                        "%s/?code=%s&token=%s" % (BASE, CODE, self.token)],
                       check=True, capture_output=True)
        print("   shot %s" % os.path.basename(path))


def check(c, m):
    if not c:
        raise SystemExit("!! " + m)


print("\n=== 1 · الغرفة ===")
st, j = api("POST", "/rooms", {"tempName": "محمد", "gender": "m", "maxIntensity": "heavy",
                               "allowMedia": False, "ageOk": True})
check(j["success"], "الغرفة ما اتعملتش")
CODE = j["data"]["roomCode"]
me = P("p0"); me.token = j["data"]["token"]; me.view = j["data"]["room"]
print("كود %s · %s · HTTP %s" % (CODE, j["data"]["joinUrl"], st))

st, j = api("POST", "/rooms/%s/join" % CODE, {"tempName": "نور", "gender": "f", "ageOk": True})
her = P("p1"); her.token = j["data"]["token"]; her.view = j["data"]["room"]
print("دخلت · الشاشة: %s" % her.view["screen"])

print("\n=== 1ب · عميل بره الغرفة ===")
st1, j1 = api("GET", "/rooms/%s" % CODE, None, "BOGUSTOKEN123456789")
st2, j2 = api("GET", "/rooms/%s" % CODE, None, None)
print("توكن غلط → %s %s | من غير توكن → %s %s" % (st1, j1["error"]["code"], st2, j2["error"]["code"]))
check(st1 == 403 and j1["error"]["code"] == "not_in_room", "الغريب ما اترفضش")
check(st2 == 401, "من غير توكن ما اترفضش")
st3, j3 = api("GET", "/rooms/ZZZZ", None, me.token)
check(st3 == 404, "غرفة مش موجودة ما اترفضتش")

print("\n=== 2 · الكلمة الآمنة ===")
her.shot("01_safeword_p1")
me.act(a="sw", word="باب")
v = her.act(a="sw", word="شباك")
check(v.get("mismatch") is True, "الاختلاف ما اتظبطش")
print("اختلفت → رجّعهم. بنتفق:")
me.act(a="sw", word="باب")
v = her.act(a="sw", word="باب")
check(v["screen"] == "harmony", "التناغم مبدأش")
print("الكلمة الآمنة: باب")

print("\n=== 3 · التناغم ===")
her.shot("02_harmony_p1")
me.act(a="harmony", secrets={"want": {"t": "كلام قذر", "chips": ["talk", "degrade"]},
                            "take": {"t": "أوامر", "chips": ["orders", "power"]},
                            "no": {"t": "مفاجآت", "chips": ["surprise"]}})
her.act(a="harmony", secrets={"want": {"t": "كلام قذر", "chips": ["talk", "serve"]},
                             "take": {"t": "طاعة", "chips": ["orders"]},
                             "no": {"t": "مفاجآت", "chips": ["surprise"]}})
v = me.look()
print("المشترك:", v["overlap"]["shared"], "| اتشال:", v["overlap"]["removed"], "| بطاقات:", v["overlap"]["cards"])
check(v["screen"] == "reveal", "مفيش كشف")
me.shot("03_reveal_p0"); her.shot("03_reveal_p1")

print("\n=== 4 · اللعب ===")
me.act(a="begin")
v = me.act(a="wave_go")
print("الموجة 1 · الماسك: %s" % v["holder"])
me.shot("04_wave1_p0"); her.shot("04_wave1_p1")

seen, responds, rebels, obeyed, shadows, refusals = set(), 0, 0, 0, 0, 0
cards, wrote_shadow, renamed, guard = [], False, False, 0

while guard < 300:
    guard += 1
    v = me.look(); s = v.get("screen")
    if s in ("gone", "done"): break
    holder = me if v["i_hold"] else her
    resp = her if v["i_hold"] else me

    if s == "wave_start":
        print("\n-- موجة %s: %s | الماسك: %s" % (v["wave"], v["wave_name"], v["holder"]))
        if "ws%d" % v["wave"] not in seen:
            seen.add("ws%d" % v["wave"]); me.shot("05_wave%d_start" % v["wave"])
        me.act(a="wave_go")

    elif s == "turn":
        if "turn" not in seen:
            seen.add("turn"); holder.shot("06_turn_holder"); resp.shot("06_turn_other")
        if not renamed:
            holder.act(a="rename", name="شرموطة" if v["other"]["g"] == "f" else "شرموط")
            renamed = True; print("   الاسم الحقير اتحدد")
        if not wrote_shadow and v["wave"] >= 2:
            resp.act(a="shadow_write", text="قول الاسم اللي إديتك ١٠ مرات، وبص في عينيا، ومتبطّلش.")
            wrote_shadow = True; print("   بطاقة ظل في النص")
        holder.act(a="pick", i=0)

    elif s == "respond":
        responds += 1
        if "respond" not in seen:
            seen.add("respond"); resp.shot("07_respond_card"); holder.shot("07_respond_wait")
        cards.append(v["card"]["text"])
        print("   بطاقة %d [%s]: %s" % (responds, v["card"]["t"], v["card"]["text"][:60]))
        if rebels == 0 and responds >= 3 and v["can_rebel"]:
            v2 = resp.act(a="rebel"); rebels += 1
            print("      عصيان (تمن %d)" % v["rebel_cost"])
            if v2.get("screen") == "apology":
                resp.shot("08_apology_price")
                for c in v2["cost_cards"]:
                    print("        تمن:", c[:58])
                resp.act(a="paid")
        else:
            resp.act(a="obey"); obeyed += 1

    elif s == "shadow":
        shadows += 1
        tgt = me if v["i_target"] else her
        print("   الظل اتكشف لـ %s" % tgt.label)
        tgt.shot("09_shadow_reveal")
        if refusals == 0:
            tgt.act(a="shadow_done", obey=False); refusals += 1
        else:
            tgt.act(a="shadow_done", obey=True)

    elif s == "apology":
        (me if v["i_pay"] else her).act(a="paid")

    elif s == "after":
        if "after" not in seen:
            seen.add("after"); holder.shot("10_silence")
        holder.act(a="next")

    elif s == "gate":
        print("\n-- آخر الموجة %s" % v["wave"])
        if "gate" not in seen:
            seen.add("gate"); me.shot("11_gate_p0"); her.shot("11_gate_p1")
        up = v["can_up"] and v["wave"] < 4
        me.act(a="gate", up=up)
        her.act(a="gate", up=up)

    elif s == "final_pick":
        if "final" not in seen:
            seen.add("final"); me.shot("12_final_pick")
        (me if v["i_hold"] else her).act(a="final_pick")

    else:
        time.sleep(0.2)

v = me.look()
print("\n=== 5 · الخلاصة ===")
print(json.dumps(v.get("summary", {}), ensure_ascii=False))
check(v["screen"] == "done", "الجلسة ما خلصتش: %s" % v["screen"])
check(obeyed >= 8 and rebels >= 1 and shadows >= 1 and refusals >= 1, "ناقص سلوك")
check(v["summary"]["wave"] == 4, "ما وصلناش للموجة 4")

print("\n=== 6 · الكلمة الآمنة بتقفل ===")
her.shot("13_done_p1")
v = me.act(a="kill", reason="safeword")
print("الشاشة: %s | اللي قفلها: %s" % (v["screen"], v.get("ended_by")))
me.shot("14_ending_p0"); her.shot("14_ending_p1")

print("\n=== 7 · المسح ===")
raw_before = ''
for _ in range(20):
    try:
        raw_before = open(STATE, encoding="utf-8").read()
        db_before = json.loads(raw_before)
        break
    except Exception:
        time.sleep(0.15)
print("قبل: %d صف في الغرف · %d بطاقة · %d سطر سجل"
      % (len(db_before["rooms"]), len(db_before["cards"]), len(db_before["session_logs"])))

her.act(a="end_choice", keep=False)
st, j = api("GET", "/rooms/%s" % CODE, None, her.token)
print("السيرفر: %s %s" % (st, j.get("error", {}).get("code")))
check(st == 404, "الغرفة لسه موجودة")

gone_file = not os.path.exists(STATE)
print("ملف الحالة: %s" % ("اتمسح خالص" if gone_file else "لسه موجود"))
if not gone_file:
    raw = open(STATE, encoding="utf-8").read()
    db = json.loads(raw)
    leaked = [t for t in db if any(v.get("room_id") == CODE for v in db[t].values())]
    check(not leaked, "في صفوف لسه مربوطة بالغرفة: %s" % leaked)
    check(CODE not in raw, "كود الغرفة لسه في الملف")
    check("باب" not in raw, "الكلمة الآمنة لسه في الملف")
    bank = [v for v in db["cards"].values() if v.get("room_id") is None]
    print("مفيش صف واحد بالغرفة. البنك (%d بطاقة بـ room_id=null) فضل زي ما هو." % len(bank))
her.shot("15_wiped_p1")

print("\nبرهان:")
print("  بطاقات %d · تنفيذ %d · عصيان %d · ظل %d · رفض %d" % (len(cards), obeyed, rebels, shadows, refusals))
print("  عميل بره الغرفة: 403 not_in_room · 401 من غير توكن · 404 غرفة مش موجودة")
print("  الكلمة الآمنة قفلت · المسح شال كل صف مربوط بالغرفة · السيرفر رد 404")
print("\n✅ كله تمام.")
