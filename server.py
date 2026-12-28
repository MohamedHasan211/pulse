#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PULSE — سيرفر محلي. الموبايلين بيفتحوه على نفس الواي فاي (أو من بره بالـ IP).
كل حاجة في الرام + ملف pulse-state.json جنب السيرفر.
الملف بيتمسح خالص لما الجلسة تخلص، إلا لو الاتنين طلبوا يحتفظوا بملخص.

  python3 server.py
  python3 server.py --port 9000
"""
import json
import os
import random
import socket
import subprocess
import sys
import base64
import re
import shutil
import urllib.request
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

import content as C

HERE = os.path.dirname(os.path.abspath(__file__))
APP_VERSION = "1.0.0"
UPDATE_MANIFEST = (os.environ.get("PULSE_UPDATE_URL") or
                   "https://github.com/MohamedHasan211/pulse/releases/latest/download/latest.json")

# بيانات المستخدم بره الكود: التحديث بيمسح الكود بس، مش بياناته
def _data_dir():
    if os.environ.get("PULSE_DATA"):
        d = os.environ["PULSE_DATA"]
    elif os.name == "nt":
        d = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "Pulse")
    else:
        d = os.path.join(os.path.expanduser("~"), ".pulse")
    os.makedirs(d, exist_ok=True)
    return d

DATA_DIR = _data_dir()
STATE_FILE = os.path.join(DATA_DIR, "pulse-state.json")
MY_CARDS_FILE = os.path.join(DATA_DIR, "my-cards.json")
LIVE_FILE = os.path.join(DATA_DIR, "rooms-live.json")

# النسخة القديمة كانت بتكتب جوه مجلد البرنامج. بنقرا منها مرة واحدة وبننقلها،
# وبنسيبها في مكانها — مش بنمسح حاجة من عنده أبدًا.
LEGACY_STATE = os.path.join(HERE, "pulse-state.json")
LEGACY_LIVE = os.path.join(HERE, "rooms-live.json")
LEGACY_MY = os.path.join(HERE, "my-cards.json")
LEGACY_MEDIA = os.path.join(HERE, "media")
LOCK = threading.Lock()
GAMES = {}
ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"

PER_WAVE = 4
HOLD = {1: 20, 2: 25, 3: 30, 4: 40}
REBEL_COST = {1: 1, 2: 1, 3: 2, 4: 2}
LEVELS = {"light": 2, "mid": 3, "heavy": 4}
LEVEL_AR = {"light": "خفيف", "mid": "متوسط", "heavy": "عنيف"}
AWAY_SECONDS = int(os.environ.get("PULSE_AWAY_SECONDS", "25"))   # سكوت = بعيد
GONE_SECONDS = int(os.environ.get("PULSE_GONE_SECONDS", "600"))  # ١٠ دقايق = خلاص
MEDIA_DIR = os.path.join(DATA_DIR, "media")
CONFIG_FILE = os.path.join(DATA_DIR, "pulse-config.json")

# نفق ثابت: quick = رابط عشوائي كل مرة، token = نفق مسمّى بـ cloudflared،
# command = أي أمر بيطلع رابط (tailscale funnel / ngrok / غيره)، none = شبكة محلية بس
CONFIG_DEFAULT = {"tunnel": {"mode": "quick", "token": "", "hostname": "", "command": ""}}


def config():
    cfg = json.loads(json.dumps(CONFIG_DEFAULT))
    try:
        with open(CONFIG_FILE, encoding="utf-8") as f:
            user = json.load(f)
        if isinstance(user.get("tunnel"), dict):
            cfg["tunnel"].update({k: v for k, v in user["tunnel"].items() if v is not None})
    except FileNotFoundError:
        try:
            with open(CONFIG_FILE, "w", encoding="utf-8") as f:
                json.dump(cfg, f, ensure_ascii=False, indent=1)
        except Exception:
            pass
    except Exception:
        pass
    return cfg
PUBLIC = {"url": None, "proc": None}
CF_URL = os.environ.get("PULSE_CF_URL") or "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-%s"


# ---------- helpers ----------
def new_code():
    while True:
        c = "".join(random.choice(ALPHABET) for _ in range(4))
        if c not in GAMES:
            return c


def new_token():
    return "".join(random.choice(ALPHABET + ALPHABET.lower()) for _ in range(18))


def db_new():
    """شكل قاعدة البيانات اللي طلبه: كل جدول مربوط بالغرفة، وكل حاجة بتتمسح معاها."""
    return {"rooms": {}, "room_players": {}, "cards": {}, "room_harmony": {},
            "played_cards": {}, "power_actions": {}, "media_uploads": {}, "session_logs": {}}


DB = db_new()
_seeded = False


def _read_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def migrate_legacy():
    """لو النسخة القديمة سابت بياناتها جوه مجلد البرنامج، بنجيبها هنا.
    مفيش حاجة بتتمسح، ومفيش حاجة موجودة هنا بتتكتب عليها: بنضم الناقص بس."""
    moved = {"rooms": 0, "cards": 0, "bank": 0, "media": 0, "state": False}

    old = _read_json(LEGACY_STATE)
    if isinstance(old, dict):
        cur = _read_json(STATE_FILE)
        if not isinstance(cur, dict):
            cur = db_new()
            moved["state"] = True
        for table in db_new().keys():
            if not isinstance(old.get(table), dict):
                continue
            for k, v in old[table].items():
                if k not in cur.get(table, {}):
                    cur.setdefault(table, {})[k] = v
                    if table == "rooms":
                        moved["rooms"] += 1
                    if table == "cards":
                        moved["cards"] += 1
        try:
            tmp = STATE_FILE + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(cur, f, ensure_ascii=False, indent=1, default=list)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, STATE_FILE)
        except Exception as e:
            print("!! مش قادر أنقل الحالة القديمة:", repr(e), flush=True)

    # بنك بطاقاته: ضم بالكلام، مش استبدال
    old_bank = _read_json(LEGACY_MY)
    if isinstance(old_bank, list) and old_bank:
        cur_bank = my_cards()
        seen = {str(r.get("text", "")).strip() for r in cur_bank}
        for r in old_bank:
            t = str(r.get("text", "")).strip()
            if t and t not in seen:
                cur_bank.append(r)
                seen.add(t)
                moved["bank"] += 1
        try:
            with open(MY_CARDS_FILE, "w", encoding="utf-8") as f:
                json.dump(cur_bank, f, ensure_ascii=False, indent=1)
        except Exception:
            pass

    # بطاقاته اللي كتبها جوه غرفة في النسخة القديمة: بندخلها بنكه
    old_state = _read_json(LEGACY_STATE)
    if isinstance(old_state, dict):
        cur_bank = my_cards()
        seen = {str(r.get("text", "")).strip() for r in cur_bank}
        added = 0
        for c in (old_state.get("cards") or {}).values():
            if not isinstance(c, dict) or not c.get("room_id"):
                continue
            t = str(c.get("text") or "").strip()
            if t and t not in seen:
                cur_bank.append({"text": t, "wave": max(1, min(4, int(c.get("wave") or 1))),
                                 "type": c.get("type") or "use", "at": time.time(),
                                 "from": "old"})
                seen.add(t)
                added += 1
        if added:
            try:
                with open(MY_CARDS_FILE, "w", encoding="utf-8") as f:
                    json.dump(cur_bank, f, ensure_ascii=False, indent=1)
            except Exception:
                pass
            moved["bank"] += added

    # الصور والصوت: نسخ الناقص بس، والأصل بيفضل مكانه
    if os.path.isdir(LEGACY_MEDIA):
        try:
            os.makedirs(MEDIA_DIR, exist_ok=True)
            for name in os.listdir(LEGACY_MEDIA):
                src = os.path.join(LEGACY_MEDIA, name)
                dst = os.path.join(MEDIA_DIR, name)
                if os.path.isfile(src) and not os.path.exists(dst):
                    shutil.copy2(src, dst)
                    moved["media"] += 1
        except Exception:
            pass

    if any(moved[k] for k in ("rooms", "cards", "bank", "media")) or moved["state"]:
        print("  >>> لقيت بيانات من النسخة القديمة ونقلتها: %s" % moved, flush=True)
    return moved


def load_state():
    """بنرجّع الغرف اللي كانت شغالة، والجداول اللي كانت متخزنة."""
    raw = _read_json(LIVE_FILE)
    if isinstance(raw, dict):
        for code, g in (raw.get("games") or {}).items():
            if isinstance(g, dict) and g.get("code"):
                GAMES[code] = g
    st = _read_json(STATE_FILE)
    if isinstance(st, dict):
        for table in db_new().keys():
            if isinstance(st.get(table), dict):
                DB[table].update(st[table])
    return len(GAMES)


def seed_bank():
    """بنك البطاقات اللي بيتشحن مع اللعبة: cards بـ room_id = null."""
    global _seeded
    if _seeded:
        return
    for i, row in enumerate(C.CARDS + C.HIS_CARDS + [(a, b, c, d) for (a, b, c, d, *_) in C.HIS_CARDS_2 + C.REMOTE]):
        w, t, m, f = row
        _bid = "bank:%d" % i
        if _bid in DB["cards"]:
            continue
        DB["cards"][_bid] = {"id": _bid, "room_id": None, "created_by": None,
                                      "type": t, "wave": w, "intensity": w,
                                      "text": f or m, "text_m": m, "text_f": f or m, "authored_by": "him" if i >= len(C.CARDS) else None,
                                      "is_mandatory": False, "is_shadow": False, "is_used": False}
    _seeded = True


def project(g):
    """بنكتب الجداول من حالة اللعبة. الملف هو الشكل، والرام هو المحرك."""
    code = g["code"]
    seed_bank()
    DB["rooms"][code] = {
        "id": code, "code": code, "max_intensity": g["level"], "allow_media": g["visual"],
        "safe_word": g.get("safeword"), "current_wave": g["wave"],
        "status": "waiting" if g["phase"] == "lobby" else ("finished" if g["phase"] in ("ending", "kept", "done") else "active"),
        "created_at": g["created"], "expires_at": g["created"] + 6 * 3600,
    }
    for i, p in enumerate(g["players"]):
        DB["room_players"]["%s:%d" % (code, i)] = {
            "id": "%s:%d" % (code, i), "room_id": code, "idx": i,
            "temp_name": p["name"], "display_name": p["title"],
            "role": "holder" if g["holder"] == i else "receiver",
            "is_host": i == 0, "is_connected": True, "token": p["token"],
            "rebellions": p["rebellions"], "shadow_used": p["shadow_used"],
        }
        sec = p.get("secrets") or {}
        if sec:
            DB["room_harmony"]["%s:%d" % (code, i)] = {
                "id": "%s:%d" % (code, i), "room_id": code, "player_idx": i,
                "want_most": sec.get("want", {}).get("t", ""),
                "willing": sec.get("take", {}).get("t", ""),
                "not_willing": sec.get("no", {}).get("t", ""),
                "want_chips": sec.get("want", {}).get("chips", []),
                "take_chips": sec.get("take", {}).get("chips", []),
                "no_chips": sec.get("no", {}).get("chips", []),
            }
    for c in g["custom"]:
        DB["cards"]["%s:%s" % (code, c["id"])] = {
            "id": "%s:%s" % (code, c["id"]), "room_id": code, "created_by": c.get("by"),
            "type": c["t"], "wave": c["w"], "intensity": c["w"],
            "text": c["m"], "is_mandatory": False, "is_shadow": False, "is_used": True,
        }
    for m in g.get("media", []):
        DB["media_uploads"]["%s:%s" % (code, m["id"])] = {
            "id": "%s:%s" % (code, m["id"]), "room_id": code, "file": m["id"] + "." + m["ext"],
            "uploaded_by": m.get("by"), "created_at": m["at"],
            "expires_at": m["at"] + 6 * 3600, "is_deleted": False}
    for row in g.get("played_cards", []):
        DB["played_cards"]["%s:%s" % (code, row["id"])] = row
    for row in g.get("power_actions", []):
        DB["power_actions"]["%s:%s" % (code, row["id"])] = row
    for i, e in enumerate(g["log"]):
        DB["session_logs"]["%s:%d" % (code, i)] = {
            "id": "%s:%d" % (code, i), "room_id": code, "event_type": e["k"],
            "event_data": {"who": e["who"], "text": e["text"], "wave": e["w"]},
            "created_at": e["t"]}


def save():
    try:
        for g in GAMES.values():
            project(g)
        tmp = STATE_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(DB, f, ensure_ascii=False, indent=1, default=list)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, STATE_FILE)
        try:
            tmp2 = LIVE_FILE + ".tmp"
            with open(tmp2, "w", encoding="utf-8") as f:
                json.dump({"games": GAMES}, f, ensure_ascii=False, default=list)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp2, LIVE_FILE)
        except Exception as e:
            print("!! مش قادر أكتب الغرف:", repr(e), flush=True)
    except Exception as e:
        print("!! مش قادر أكتب الحالة:", repr(e), flush=True)


def wipe(code):
    """مسح الغرفة: كل صف مربوط بيها في كل جدول بيروح. البنك (room_id=null) بيفضل."""
    g_old = GAMES.pop(code, None)
    if g_old:
        for m in g_old.get("media", []):
            try:
                os.remove(os.path.join(MEDIA_DIR, m["id"] + "." + m["ext"]))
            except Exception:
                pass
    removed = 0
    for table in ("rooms", "room_players", "cards", "room_harmony",
                  "played_cards", "power_actions", "media_uploads", "session_logs"):
        for k in [k for k, v in DB[table].items() if v.get("room_id") == code or k == code]:
            DB[table].pop(k, None)
            removed += 1
    if GAMES:
        save()
    else:
        DB.update(db_new())
        globals()['_seeded'] = False
        seed_bank()
        try:
            os.remove(STATE_FILE)
        except FileNotFoundError:
            pass
    print("  اتمسح %s: %d صف" % (code, removed))


def other(p):
    return 1 - p


def bank_card(i, row):
    w, t, m, f = row
    return {"id": "b%d" % i, "w": w, "t": t, "m": m, "f": f or m, "src": "bank"}


def theme_card(tid, w):
    _, label, m, f = C.THEME_BY_ID[tid]
    return {"id": "s" + tid, "w": w, "t": C.USE, "m": m, "f": f or m, "src": "harmony", "label": label}


def text_of(card, gender):
    return card["f"] if gender == "f" else card["m"]


def my_cards():
    try:
        with open(MY_CARDS_FILE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return []


def save_my_card(text, wave, kind="use"):
    rows = my_cards()
    rows.append({"text": text, "wave": max(1, min(4, int(wave or 1))), "type": kind,
                 "at": time.time()})
    with open(MY_CARDS_FILE, "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=1)
    return rows


def build_deck(g, w):
    pool = [bank_card(i, r) for i, r in enumerate(C.CARDS)
            if r[0] == w and ("b%d" % i) not in g["hidden"]]
    pool += [{"id": "h%d" % i, "w": r[0], "t": r[1], "m": r[2], "f": r[3] or r[2],
              "src": "him", "tag": None}
             for i, r in enumerate(C.HIS_CARDS) if r[0] == w and ("h%d" % i) not in g["hidden"]]
    for i, r in enumerate(C.HIS_CARDS_2):
        tag = r[4] if len(r) > 4 else None
        if r[0] != w or ("h2%d" % i) in g["hidden"]:
            continue
        if tag == "voice" and not g.get("visual"):
            continue
        pool.append({"id": "h2%d" % i, "w": r[0], "t": r[1], "m": r[2], "f": r[3] or r[2],
                     "src": "him", "tag": tag})
    for i, r in enumerate(my_cards()):
        if r.get("wave") != w or ("m%d" % i) in g["hidden"]:
            continue
        pool.append({"id": "m%d" % i, "w": w, "t": r.get("type", C.USE),
                     "m": r["text"], "f": r["text"], "src": "mine", "tag": None})
    for i, r in enumerate(C.REMOTE):
        tag = r[4] if len(r) > 4 else None
        if r[0] != w or ("r%d" % i) in g["hidden"]:
            continue
        if tag == "voice" and not g.get("visual"):
            continue
        pool.append({"id": "r%d" % i, "w": r[0], "t": r[1], "m": r[2], "f": r[3] or r[2],
                     "src": "remote", "tag": tag})
    pool += [c for c in g["session_cards"] if c["w"] == w]
    pool += [c for c in g["custom"] if c["w"] == w]
    random.shuffle(pool)
    return pool


def draw(g, n=1):
    return [g["deck"].pop(0) for _ in range(min(n, len(g["deck"])))]


def pname(g, pid):
    p = g["players"][pid]
    return p["title"] or p["name"]


def log(g, kind, text, pid=None):
    g["log"].append({"t": time.time(), "w": g["wave"], "k": kind,
                     "who": g["players"][pid]["name"] if pid is not None else "",
                     "text": text})
    g["log"] = g["log"][-60:]


def start_wave(g, w, first=False):
    g["wave"] = w
    g["played"] = 0
    g["gate"] = [None, None]
    g["final"] = False
    g["hand"] = []
    g["current"] = None
    g["deck"] = build_deck(g, w)
    for p in g["players"]:
        p["title"] = None          # الاسم الحقير مؤقت، بيقع مع الموجة
    if first:
        g["holder"] = random.randint(0, 1)
    else:
        g["holder"] = other(g["holder"]) if random.random() < 0.7 else g["holder"]
    if w == 4 and not g["submission_used"]:
        g["deck"].insert(0, {"id": "sub", "w": 4, "t": C.COL,
                             "m": C.HIS_SUBMISSION, "f": C.HIS_SUBMISSION, "src": "him"})
    g["phase"] = "wave_start"


def compute_overlap(g):
    a, b = g["players"]
    def ids(p, slot):
        return set((p.get("secrets") or {}).get(slot, {}).get("chips", []))
    shared = (ids(a, "want") | ids(a, "take")) & (ids(b, "want") | ids(b, "take"))
    banned = ids(a, "no") | ids(b, "no")
    shared -= banned
    g["session_cards"] = [theme_card(t, 2) for t in shared]
    g["overlap"] = {"shared": [C.THEME_BY_ID[t][1] for t in shared],
                    "removed": len(banned), "cards": len(shared)}


# ---------- view ----------
def view_for(g, pid):
    if g["phase"] == "lobby":
        return {"screen": "lobby", "code": g["code"],
                "joined": [p["name"] for p in g["players"]],
                "level": LEVEL_AR.get(g["level"], "متوسط"), "visual": g["visual"]}

    me, oth = g["players"][pid], g["players"][other(pid)]
    w = C.WAVES[min(g["wave"], 4) - 1]
    v = {
        "code": g["code"], "wave": g["wave"], "wave_name": w["name"], "wave_en": w["en"],
        "wave_line": w["line"], "accent": w["accent"], "bg1": w["bg1"], "bg2": w["bg2"],
        "played": g["played"], "per_wave": PER_WAVE,
        "holder": pname(g, g["holder"]), "i_hold": g["holder"] == pid,
        "me": {"name": me["name"], "title": me["title"], "g": me["g"],
               "rebellions": me["rebellions"]},
        "other": {"name": oth["name"], "title": oth["title"], "g": oth["g"],
                  "rebellions": oth["rebellions"]},
        "safeword": g.get("safeword"),
        "log": [{"w": e["w"], "k": e["k"], "who": e["who"], "text": e["text"]} for e in g["log"]],
        "final": g["final"],
        "version": APP_VERSION,
        "other_away": (not oth.get("connected", True)) and not oth.get("gone"),
        "other_gone": bool(oth.get("gone")),
        "away_left": int(max(0, GONE_SECONDS - (time.time() - oth["away_since"]))) if oth.get("away_since") else GONE_SECONDS,
        "solo": bool(g.get("solo")),
        "i_am_here": True,
        "media": [{"id": m["id"], "at": m["at"], "kind": m.get("kind", "photo")} for m in g.get("media", [])],
        "titles": C.TITLES_F if oth["g"] == "f" else C.TITLES_M,
    }
    ph = g["phase"]

    if ph == "safeword":
        v["screen"] = "safeword"
        v["submitted"] = me["sw_submitted"]
        v["other_submitted"] = oth["sw_submitted"]
        v["mismatch"] = g.get("sw_mismatch")

    elif ph == "harmony":
        v["screen"] = "harmony"
        v["submitted"] = me["submitted"]
        v["other_submitted"] = oth["submitted"]
        v["themes"] = [{"id": t[0], "label": t[1]} for t in C.THEMES]

    elif ph == "reveal":
        v["screen"] = "reveal"
        v["overlap"] = g["overlap"]

    elif ph == "wave_start":
        v["screen"] = "wave_start"

    elif ph == "turn":
        v["screen"] = "turn"
        if g["holder"] == pid:
            v["hand"] = [{"i": i, "t": C.TYPE_AR.get(c["t"], c["t"]),
                          "text": text_of(c, oth["g"]), "src": c["src"],
                          "tag": c.get("tag")} for i, c in enumerate(g["hand"])]
        else:
            v["wait"] = "%s بيختار البطاقة." % oth["name"]

    elif ph == "respond":
        c = g["current"]
        v["screen"] = "respond"
        v["card"] = {"t": C.TYPE_AR.get(c["t"], c["t"]), "text": text_of(c, me["g"]),
                     "src": c["src"], "tag": c.get("tag")}
        v["rebel_cost"] = REBEL_COST[g["wave"]]
        v["can_rebel"] = me["rebellions"] > 0
        v["i_respond"] = g["holder"] != pid
        if g["holder"] == pid:
            v["wait"] = "%s قدام البطاقة." % oth["name"]

    elif ph == "shadow":
        v["screen"] = "shadow"
        sh = g["shadow"]
        if sh["to"] == pid:
            v["shadow_text"] = sh["text"]
            v["shadow_from"] = pname(g, sh["by"])
            v["i_target"] = True
        else:
            v["i_target"] = False
            v["wait"] = "%s قدام بطاقتك." % oth["name"]

    elif ph == "apology":
        v["screen"] = "apology"
        rb = g["rebel"]
        if rb["by"] == pid:
            v["cost_cards"] = rb["cards"]
            v["i_pay"] = True
        else:
            v["i_pay"] = False
            v["wait"] = "%s بيدفع تمن العصيان." % oth["name"]

    elif ph == "after":
        v["screen"] = "after"
        v["left"] = max(0, int(g["after_until"] - time.time()))
        v["hold"] = HOLD[g["wave"]]

    elif ph == "gate":
        v["screen"] = "gate"
        v["i_voted"] = g["gate"][pid]
        v["other_voted"] = g["gate"][other(pid)]
        v["can_up"] = g["wave"] < g["max_wave"]
        v["level"] = LEVEL_AR.get(g["level"], "متوسط")

    elif ph == "final_pick":
        v["screen"] = "final_pick"

    elif ph == "ending":
        v["screen"] = "ending"
        v["ended_by"] = g.get("ended_by", "")
        v["reason"] = g.get("end_reason", "")
        v["i_chose"] = g["ending"][pid]
        v["other_chose"] = g["ending"][other(pid)]

    elif ph == "kept":
        v["screen"] = "kept"
        v["file"] = g.get("summary_file", "")

    elif ph == "done":
        v["screen"] = "done"
        v["summary"] = {"wave": g["wave"], "wave_name": C.WAVES[g["wave"] - 1]["name"],
                        "played": g["played"], "flips": g.get("flips", 0),
                        "refusals": g.get("refusals", 0),
                        "shared": (g.get("overlap") or {}).get("shared", [])}
    return v


# ---------- actions ----------
def act_harmony(g, pid, a):
    s = a.get("secrets") or {}
    clean = {}
    for slot in ("want", "take", "no"):
        item = s.get(slot) or {}
        chips = [c for c in (item.get("chips") or []) if c in C.THEME_BY_ID][:2]
        clean[slot] = {"t": (item.get("t") or "").strip()[:140], "chips": chips}
    g["players"][pid]["secrets"] = clean
    g["players"][pid]["submitted"] = True
    if all(p["submitted"] for p in g["players"]):
        compute_overlap(g)
        g["phase"] = "reveal"


def begin_turn(g):
    sh = g["shadow"]
    if sh and sh["to"] == g["holder"]:
        g["shadow_ctx"] = "turn"
        g["phase"] = "shadow"
        return
    g["hand"] = draw(g, 2)
    if not g["hand"]:
        g["deck"] = build_deck(g, g["wave"])
        g["hand"] = draw(g, 2)
    g["phase"] = "turn"


def after_card(g):
    g["played"] += 1
    g["after_until"] = time.time() + HOLD[g["wave"]]
    g["phase"] = "after"


def finish_turn(g):
    if g["final"]:
        g["phase"] = "done"
        return
    if g["played"] >= PER_WAVE:
        g["gate"] = [None, None]
        g["phase"] = "gate"
        return
    begin_turn(g)


def act(g, pid, a):
    k = a.get("a")
    solo = bool(g.get("solo"))
    ph = g["phase"]
    me = g["players"][pid]

    # ---- kill switch: في أي وقت ----
    if k == "kill" and ph not in ("lobby", "ending", "kept", "deleted"):
        g["phase"] = "ending"
        g["ending"] = [None, None]
        g["ended_by"] = me["name"]
        g["end_reason"] = a.get("reason") or "kill"
        log(g, "system", "الجلسة اتقفلت.")
        return

    if k == "sw" and ph == "safeword":
        word = (a.get("word") or "").strip()[:30]
        if not word:
            raise ValueError("اكتب كلمة.")
        me["safeword"] = word
        me["sw_submitted"] = True
        a_p, b_p = g["players"]
        if a_p["sw_submitted"] and b_p["sw_submitted"]:
            if a_p["safeword"] == b_p["safeword"]:
                g["safeword"] = a_p["safeword"]
                g["sw_mismatch"] = False
                g["phase"] = "harmony"
            else:
                g["sw_mismatch"] = True
                for p in g["players"]:
                    p["sw_submitted"] = False
                    p["safeword"] = None
        return

    if k == "harmony" and ph == "harmony":
        return act_harmony(g, pid, a)

    if k == "begin" and ph == "reveal":
        start_wave(g, 1, first=True)
        return

    if k == "wave_go" and ph == "wave_start":
        begin_turn(g)
        return

    if k == "pick" and ph == "turn" and (g["holder"] == pid or solo):
        i = int(a.get("i", 0))
        if i < 0 or i >= len(g["hand"]):
            raise ValueError("مفيش بطاقة كده.")
        card = g["hand"].pop(i)
        if card["id"] == "sub":
            g["submission_used"] = True
        g["current"] = card
        log(g, "card", text_of(card, g["players"][other(pid)]["g"]), pid)
        if g["shadow"] and g["shadow"]["to"] == other(pid):
            g["shadow_ctx"] = "respond"
            g["pending_card"] = card
            g["phase"] = "shadow"
            return
        g["phase"] = "respond"
        return

    if k == "obey" and ph == "respond" and (g["holder"] != pid or solo):
        log(g, "reply", "اتنفذت.", pid)
        after_card(g)
        return

    if k == "rebel" and ph == "respond" and (g["holder"] != pid or solo):
        if me["rebellions"] <= 0:
            raise ValueError("مفيش تمرد فاضل معاك.")
        me["rebellions"] -= 1
        n = REBEL_COST[g["wave"]]
        picks = random.sample(C.APOLOGIES, min(n, len(C.APOLOGIES)))
        g["rebel"] = {"by": pid, "cards": [text_of({"m": x[0], "f": x[1]}, me["g"]) for x in picks]}
        g["phase"] = "apology"
        log(g, "reply", "عصيان. التمن: اعتذار.", pid)
        return

    if k == "paid" and ph == "apology" and (g["rebel"]["by"] == pid or solo):
        g["holder"] = other(g["holder"])
        g["refusals"] = g.get("refusals", 0) + 1
        g["flips"] = g.get("flips", 0) + 1
        g["rebel"] = None
        after_card(g)
        return

    if k == "force_submit" and ph in ("turn", "respond"):
        if g["holder"] != pid and not solo:
            raise ValueError("اللي ماسك بس هو اللي بيستخدم الخضوع الكامل.")
        if g["submission_used"]:
            raise ValueError("الخضوع الكامل اتستخدم خلاص.")
        g["submission_used"] = True
        g["current"] = {"id": "sub", "w": 4, "t": C.COL, "m": C.SUBMISSION["m"],
                        "f": C.SUBMISSION["f"], "src": "bank"}
        log(g, "card", text_of(g["current"], g["players"][other(pid)]["g"]), pid)
        g["phase"] = "respond"
        return

    if k == "shadow_done" and ph == "shadow" and (g["shadow"]["to"] == pid or solo):
        obey = bool(a.get("obey", True))
        g["shadow"] = None
        g["holder"] = other(g["holder"])
        g["flips"] = g.get("flips", 0) + 1
        if not obey:
            g["refusals"] = g.get("refusals", 0) + 1
            me["rebellions"] = max(0, me["rebellions"] - 1)
        if g["shadow_ctx"] == "respond" and g.get("pending_card"):
            g["current"] = g["pending_card"]
            g["pending_card"] = None
        after_card(g)
        return

    if k == "next" and ph == "after":
        g["current"] = None
        finish_turn(g)
        return

    if k == "gate" and ph == "gate":
        up = bool(a.get("up"))
        g["gate"][pid] = "up" if up else "stop"
        if all(g["gate"]):
            if g["gate"][0] == "up" and g["gate"][1] == "up" and g["wave"] < g["max_wave"]:
                for p in g["players"]:
                    p["rebellions"] += 1     # مكافأة الطلوع
                start_wave(g, g["wave"] + 1)
            else:
                g["final"] = True
                g["phase"] = "final_pick"
                g["hand"] = draw(g, 1)
                g["current"] = None
        return

    if k == "final_pick" and ph == "final_pick" and (g["holder"] == pid or solo):
        if not g["hand"]:
            g["deck"] = build_deck(g, g["wave"])
            g["hand"] = draw(g, 1)
        g["current"] = g["hand"][0]
        log(g, "card", text_of(g["current"], g["players"][other(pid)]["g"]), pid)
        g["phase"] = "respond"
        return

    if k == "write" and ph in ("turn", "respond", "after", "wave_start"):
        txt = (a.get("text") or "").strip()[:220]
        if not txt:
            raise ValueError("اكتب حاجة.")
        w = max(1, min(4, int(a.get("w") or g["wave"])))
        card = {"id": "c%d" % (len(g["custom"]) + 1), "w": w, "t": a.get("t") or C.USE,
                "m": txt, "f": txt, "src": "you", "by": pid}
        g["custom"].append(card)
        if w == g["wave"]:
            g["deck"].insert(random.randint(0, len(g["deck"])), card)
        return

    if k == "shadow_write" and ph in ("turn", "respond", "after", "wave_start"):
        txt = (a.get("text") or "").strip()[:220]
        if not txt:
            raise ValueError("اكتب حاجة.")
        if me["shadow_used"] >= 1:
            raise ValueError("بطاقة الظل بتاعتك اتلعبت الموجة دي.")
        if g["shadow"]:
            raise ValueError("في بطاقة ظل مستنية في النص.")
        me["shadow_used"] += 1
        g["shadow"] = {"by": pid, "to": other(pid), "text": txt}
        return

    if k == "rename" and ph in ("turn", "respond", "after", "wave_start", "shadow", "apology", "gate"):
        if g["holder"] != pid and not solo:
            raise ValueError("اللي ماسك بس هو اللي بيغيّر الاسم.")
        nm = (a.get("name") or "").strip()[:20]
        g["players"][other(pid)]["title"] = nm or None
        log(g, "system", "الاسم اتغيّر: %s" % (nm or "رجع زي ما كان"))
        return

    if k == "card_del":
        cid = a.get("id")
        g["custom"] = [c for c in g["custom"] if c["id"] != cid]
        g["deck"] = [c for c in g["deck"] if c["id"] != cid]
        if cid and str(cid).startswith("b"):
            g["hidden"].add(cid)
            g["deck"] = [c for c in g["deck"] if c["id"] != cid]
        return

    if k == "card_edit":
        cid, txt = a.get("id"), (a.get("text") or "").strip()[:220]
        for c in g["custom"]:
            if c["id"] == cid and txt:
                c["m"] = c["f"] = txt
        return

    if k == "end_choice" and ph == "ending":
        keep = bool(a.get("keep"))
        if not keep:
            log(g, "system", "اتمسح.")
            g["wiped"] = True
            g["phase"] = "deleted"
            return "__wipe__"
        g["ending"][pid] = "keep"
        if all(x == "keep" for x in g["ending"]):
            g["phase"] = "kept"
            g["summary_file"] = write_summary(g)
        return

    raise ValueError("مش وقته.")


def write_summary(g):
    path = os.path.join(HERE, "pulse-summary-%s.txt" % g["code"])
    with open(path, "w", encoding="utf-8") as f:
        f.write("PULSE · %s\n" % g["code"])
        f.write("الموجات: %s\n\n" % " ← ".join(w["name"] for w in C.WAVES[:g["wave"]]))
        for e in g["log"]:
            f.write("[%d] %s%s\n" % (e["w"], (e["who"] + ": ") if e["who"] else "", e["text"]))
    return path


def new_player(name, gender):
    return {"name": (name or "أنا").strip()[:20], "title": None,
            "g": "f" if gender == "f" else "m", "token": new_token(),
            "rebellions": 2, "shadow_used": 0, "submitted": False,
            "sw_submitted": False, "safeword": None, "secrets": {},
            "connected": True, "last_seen": time.time(), "away_since": None,
            "gone": False, "tabs": 1}


def touch(p):
    p["last_seen"] = time.time()
    p["connected"] = True
    p["away_since"] = None


def seat_by_name(g, name):
    n = (name or "").strip().lower()
    for i, p in enumerate(g["players"]):
        if p["name"].strip().lower() == n:
            return i
    return None


def presence_sweep():
    """السكوت = بعيد. عشر دقايق = خلاص."""
    while True:
        now = time.time()
        with LOCK:
            for g in GAMES.values():
                for p in g["players"]:
                    if p.get("gone"):
                        continue
                    if p["connected"] and now - p["last_seen"] > AWAY_SECONDS:
                        p["connected"] = False
                        p["away_since"] = now
                    elif (not p["connected"]) and p.get("away_since") and \
                            now - p["away_since"] > GONE_SECONDS:
                        p["gone"] = True
        time.sleep(3)


def new_game(level, visual, name, gender):
    return {
        "code": new_code(), "created": time.time(),
        "players": [new_player(name, gender)],
        "level": level, "max_wave": LEVELS.get(level, 3), "visual": bool(visual),
        "phase": "lobby", "wave": 1, "holder": 0, "played": 0,
        "deck": [], "hand": [], "current": None, "shadow": None, "rebel": None,
        "custom": [], "session_cards": [], "overlap": None, "hidden": set(),
        "gate": [None, None], "final": False, "flips": 0, "refusals": 0,
        "submission_used": False, "after_until": 0,
        "shadow_ctx": None, "pending_card": None,
        "safeword": None, "sw_mismatch": False, "log": [],
        "ending": [None, None], "ended_by": "", "end_reason": "", "wiped": False,
        "ver": 0, "media": [],
    }


# ---------- http ----------
def find_player(g, token):
    return next((i for i, p in enumerate(g["players"]) if p["token"] == token), None)


class H(BaseHTTPRequestHandler):
    """REST تحت /api/v1، بنفس الشكل: success / data / error{code,message}."""
    server_version = "Pulse/3.0"

    def log_message(self, *a):
        pass

    def ok(self, data, code=200):
        self._send(code, {"success": True, "data": data})

    def fail(self, code, err, msg):
        self._send(code, {"success": False, "error": {"code": err, "message": msg}})

    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False, default=list)
        raw = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(raw)
        except (BrokenPipeError, ConnectionResetError):
            # التاب اتقفل والرد في النص. عادي، مش خطأ.
            return

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n).decode("utf-8")) if n else {}

    def _token(self, q):
        return self.headers.get("X-Room-Token") or (q.get("token") or [""])[0]

    def auth(self, code, q):
        g = GAMES.get(code)
        if not g:
            self.fail(404, "room_not_found", "مفيش غرفة بالكود ده.")
            return None, None
        tok = self._token(q)
        if not tok:
            self.fail(401, "no_token", "مفيش توكن.")
            return None, None
        pid = find_player(g, tok)
        if pid is None:
            self.fail(403, "not_in_room", "إنت مش لاعب في الغرفة دي.")
            return None, None
        return g, pid

    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        if u.path in ("/", "/index.html"):
            try:
                with open(os.path.join(HERE, "index.html"), encoding="utf-8") as f:
                    html = f.read().replace("__VERSION__", APP_VERSION)
                return self._send(200, html, "text/html; charset=utf-8")
            except FileNotFoundError:
                return self.fail(404, "no_ui", "index.html مش موجود")
        parts = [x for x in u.path.split("/") if x]
        if parts[:3] != ["api", "v1", "rooms"] or len(parts) < 4:
            return self.fail(404, "no_route", "مفيش مسار كده.")
        code = parts[3].upper()

        # بروب الباب: موجود؟ كامل؟ من غير أي بيانات غرفة
        if len(parts) == 5 and parts[4] == "status":
            with LOCK:
                g = GAMES.get(code)
                if not g:
                    return self.fail(404, "room_not_found", "مفيش غرفة بالكود ده.")
                return self.ok({"exists": True, "full": len(g["players"]) >= 2})

        # long-poll: القفل بيتفتح بين كل نظرة، مش بيتقفل ٢٠ ثانية
        if len(parts) == 5 and parts[4] == "wait":
            with LOCK:
                g, pid = self.auth(code, q)
                if g is None:
                    return
                since = int((q.get("since") or ["-1"])[0])
                deadline = time.time() + min(25, int((q.get("timeout") or ["20"])[0]))
            while True:
                with LOCK:
                    g = GAMES.get(code)
                    if g is None:
                        return self.fail(404, "room_not_found", "الغرفة اتمسحت.")
                    if g.get("ver", 0) != since or time.time() >= deadline:
                        return self.ok({"room": view_for(g, pid), "ver": g.get("ver", 0)})
                time.sleep(0.25)

        with LOCK:
            g, pid = self.auth(code, q)
            if g is None:
                return
            if len(parts) == 4:
                return self.ok({"room": view_for(g, pid), "ver": g.get("ver", 0)})
            if parts[4] == "media" and len(parts) == 6:
                mid = parts[5]
                for m in g.get("media", []):
                    if m["id"] == mid:
                        fp = os.path.join(MEDIA_DIR, mid + "." + m["ext"])
                        if os.path.exists(fp):
                            with open(fp, "rb") as f:
                                ct = {"jpg": "image/jpeg", "png": "image/png", "webp": "image/webp",
                                      "weba": "audio/webm", "m4a": "audio/mp4", "mp3": "audio/mpeg",
                                      "ogg": "audio/ogg", "mp4": "video/mp4",
                                      "webm": "video/webm"}.get(m["ext"], "application/octet-stream")
                                return self._send(200, f.read(), ct)
                return self.fail(404, "no_media", "الصورة مش موجودة.")
            if parts[4] == "version":
                return self.ok({"version": APP_VERSION, "dataDir": DATA_DIR,
                                "updateUrl": UPDATE_MANIFEST})
            if parts[4] == "logs":
                return self.ok({"logs": g["log"]})
            if parts[4] == "cards":
                return self.ok({"wave": g["wave"]})
            return self.fail(404, "no_route", "مفيش مسار كده.")

    def do_POST(self):
        self.route("POST")

    def do_PATCH(self):
        self.route("PATCH")

    def do_DELETE(self):
        self.route("DELETE")

    def route(self, method):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        try:
            b = self._body()
        except Exception:
            return self.fail(400, "bad_request", "الجسم مش JSON صالح.")
        parts = [x for x in u.path.split("/") if x]

        if method == "POST" and parts == ["api", "v1", "rooms"]:
            if not b.get("ageOk"):
                return self.fail(403, "age_required", "18+ مطلوب.")
            with LOCK:
                g = new_game(b.get("maxIntensity") or "mid", b.get("allowMedia"),
                             (b.get("tempName") or "أنا").strip()[:20],
                             "f" if b.get("gender") == "f" else "m")
                GAMES[g["code"]] = g
                g["ver"] = 1
                save()
                host = self.headers.get("Host") or "localhost:8099"
                if PUBLIC.get("url"):
                    # الرابط اللي بيتنسخ هو العنوان الثابت، مش عنوان الجهاز اللي فتح الصفحة
                    link = "%s/?code=%s" % (PUBLIC["url"].rstrip("/"), g["code"])
                else:
                    link = "http://%s/?code=%s" % (host, g["code"])
                print("\n  غرفة %s\n  الرابط التاني: %s\n" % (g["code"], link))
                return self.ok({"roomCode": g["code"], "token": g["players"][0]["token"],
                                "joinUrl": link,
                                "room": view_for(g, 0)}, 201)

        if parts[:3] != ["api", "v1", "rooms"] or len(parts) < 4:
            return self.fail(404, "no_route", "مفيش مسار كده.")

        code = parts[3].upper()
        rest = parts[4:]

        if method == "POST" and rest == ["save-card"]:
            with LOCK:
                g, pid = self.auth(code, q)
                if g is None:
                    return
                txt = (b.get("text") or "").strip()[:220]
                if not txt:
                    return self.fail(400, "empty", "مفيش نص.")
                rows = save_my_card(txt, b.get("wave") or g["wave"], b.get("type") or C.USE)
                return self.ok({"saved": len(rows)})

        if method == "POST" and rest == ["rejoin"]:
            if not b.get("ageOk"):
                return self.fail(403, "age_required", "18+ مطلوب.")
            with LOCK:
                g = GAMES.get(code)
                if not g:
                    return self.fail(404, "room_not_found", "مفيش غرفة بالكود ده.")
                idx = seat_by_name(g, b.get("tempName"))
                if idx is None:
                    return self.fail(404, "no_seat", "مفيش لاعب بالاسم ده في الغرفة.")
                p = g["players"][idx]
                if p.get("gone"):
                    return self.fail(410, "seat_gone", "المقعد ده اتقفل بعد الغياب.")
                p["token"] = new_token()      # تاب جديد بياخد المقعد، القديم بيخرج
                p["tabs"] = p.get("tabs", 1) + 1
                touch(p)
                g["ver"] = g.get("ver", 0) + 1
                save()
                return self.ok({"roomCode": code, "token": p["token"],
                                "room": view_for(g, idx)}, 200)

        if method == "POST" and rest == ["abandon"]:
            with LOCK:
                g, pid = self.auth(code, q)
                if g is None:
                    return
                others = [i for i, p in enumerate(g["players"]) if i != pid and p.get("gone")]
                if not others:
                    return self.fail(409, "not_gone", "التاني لسه موجود.")
                if b.get("choice") == "solo":
                    g["solo"] = True
                    g["ver"] = g.get("ver", 0) + 1
                    save()
                    return self.ok({"room": view_for(g, pid)})
                g["phase"] = "ending"
                g["ending"] = [None, None]
                g["ended_by"] = g["players"][pid]["name"]
                g["end_reason"] = "abandoned"
                g["ver"] = g.get("ver", 0) + 1
                save()
                return self.ok({"room": view_for(g, pid)})

        if method == "POST" and rest == ["join"]:
            if not b.get("ageOk"):
                return self.fail(403, "age_required", "18+ مطلوب.")
            with LOCK:
                g = GAMES.get(code)
                if not g:
                    return self.fail(404, "room_not_found", "مفيش غرفة بالكود ده.")
                if len(g["players"]) >= 2:
                    return self.fail(409, "room_full", "الغرفة كاملة.")
                g["players"].append(new_player(b.get("tempName"), b.get("gender")))
                g["phase"] = "safeword"
                g["ver"] = g.get("ver", 0) + 1
                save()
                return self.ok({"roomCode": code, "token": g["players"][1]["token"],
                                "room": view_for(g, 1)}, 201)

        with LOCK:
            g, pid = self.auth(code, q)
            if g is None:
                return
            touch(g["players"][pid])
            if rest and rest[0] not in ("heartbeat", "end", "abandon", "update"):
                oth = g["players"][1 - pid] if len(g["players"]) > 1 else None
                if oth and (not oth.get("connected", True)) and not oth.get("gone") and not g.get("solo"):
                    return self.fail(409, "other_away", "التاني مش موجود دلوقتي.")
            if method == "POST" and rest == ["update"]:
                return self.ok(do_update())
            if rest == ["heartbeat"]:
                g["ver"] = g.get("ver", 0) + 1
                save()
                return self.ok({"room": view_for(g, pid)})
            try:
                self.dispatch(method, g, pid, rest, b)
            except Exception as e:
                return self.fail(409, "invalid_state", str(e) or "مش وقته.")
            g["ver"] = g.get("ver", 0) + 1
            save()

    def dispatch(self, method, g, pid, rest, b):
        def do(**kw):
            r = act(g, pid, kw)
            if r == "__wipe__":
                wipe(g["code"])
                return self.ok({"gone": True})
            return self.ok({"room": view_for(g, pid)})

        if not rest:
            return self.ok({"room": view_for(g, pid)})

        head = rest[0]
        if head == "safe-word" and method == "POST":
            return do(a="sw", word=b.get("word"))
        if head == "harmony" and method == "POST":
            return do(a="harmony", secrets={
                "want": {"t": b.get("wantMost", ""), "chips": b.get("wantChips", [])},
                "take": {"t": b.get("willing", ""), "chips": b.get("willingChips", [])},
                "no": {"t": b.get("notWilling", ""), "chips": b.get("notWillingChips", [])}})
        if head == "start" and method == "POST":
            return do(a="begin")
        if head == "wave" and method == "POST":
            return do(a="wave_go")
        if head == "wave" and method == "PATCH":
            return do(a="gate", up=bool(b.get("upgrade")))
        if head == "cards" and len(rest) == 1 and method == "POST":
            return do(a="write", text=b.get("text"), w=b.get("wave"), t=b.get("type"))
        if head == "cards" and len(rest) >= 2 and rest[1] == "play" and method == "POST":
            return do(a="pick", i=b.get("index", 0))
        if head == "cards" and len(rest) == 2 and method == "DELETE":
            return do(a="card_del", id=rest[1])
        if head == "cards" and len(rest) == 2 and method == "PATCH":
            return do(a="card_edit", id=rest[1], text=b.get("text"))
        if head == "media" and method == "POST":
            data = b.get("data") or ""
            m = re.match(r"data:((?:image|audio|video)/[a-z0-9.+-]+);base64,(.+)", data, re.S)
            if not m:
                raise ValueError("الصورة مش مقروءة.")
            raw = base64.b64decode(m.group(2)[:8 * 1024 * 1024])
            kind = m.group(1).split("/")[0]
            ext = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp",
                   "audio/webm": "weba", "audio/mp4": "m4a", "audio/mpeg": "mp3",
                   "audio/ogg": "ogg", "video/mp4": "mp4", "video/webm": "webm"}.get(m.group(1), "bin")
            os.makedirs(MEDIA_DIR, exist_ok=True)
            mid = "%s-%d" % (g["code"], int(time.time() * 1000) % 10 ** 9)
            with open(os.path.join(MEDIA_DIR, mid + "." + ext), "wb") as f:
                f.write(raw)
            g.setdefault("media", []).append({"id": mid, "ext": ext, "at": time.time(),
                                              "kind": kind, "by": pid})
            g["ver"] = g.get("ver", 0) + 1
            return self.ok({"room": view_for(g, pid), "mediaId": mid})

        if head == "media" and len(rest) == 2 and method == "DELETE":
            for m in list(g.get("media", [])):
                if m["id"] == rest[1]:
                    try:
                        os.remove(os.path.join(MEDIA_DIR, m["id"] + "." + m["ext"]))
                    except FileNotFoundError:
                        pass
                    g["media"].remove(m)
            return self.ok({"room": view_for(g, pid)})

        if head == "shadow" and method == "POST":
            return do(a="shadow_write", text=b.get("text"))
        if head == "played-cards" and method == "POST":
            st = b.get("status")
            if g["phase"] == "shadow":
                return do(a="shadow_done", obey=(st == "accepted"))
            if st == "completed":
                return do(a="paid")
            if st == "accepted":
                return do(a="obey")
            if st == "rejected":
                return do(a="rebel")
        if head == "power" and len(rest) > 1:
            if rest[1] == "rebel" and method == "POST":
                return do(a="rebel")
            if rest[1] == "name" and method == "PATCH":
                return do(a="rename", name=b.get("displayName"))
            if rest[1] == "force-submit" and method == "POST":
                return do(a="force_submit")
        if head == "players" and len(rest) == 2 and method == "PATCH":
            if rest[1] == "me":
                if b.get("tempName"):
                    g["players"][pid]["name"] = str(b["tempName"]).strip()[:20]
                return self.ok({"room": view_for(g, pid)})
            if rest[1] == "other":
                return do(a="rename", name=b.get("displayName"))
        if head == "turn" and len(rest) == 2 and rest[1] == "next" and method == "POST":
            return do(a="next")
        if head == "final-card" and method == "POST":
            return do(a="final_pick")
        if head == "end" and method == "POST":
            return do(a="kill", reason=b.get("reason"))
        if head == "end-choice" and method == "POST":
            return do(a="end_choice", keep=bool(b.get("keep")))
        return self.fail(404, "no_route", "مفيش مسار كده.")


_AR_OK = None


def ar_ok():
    global _AR_OK
    if _AR_OK is None:
        enc = getattr(sys.stdout, "encoding", None) or "ascii"
        try:
            "\u0639".encode(enc)
            _AR_OK = True
        except Exception:
            _AR_OK = False
    return _AR_OK


def say(en, ar=None):
    lines = [en]
    if ar and ar_ok():
        lines.append("      " + ar)
    for ln in lines:
        try:
            print(ln, flush=True)
        except Exception:
            try:
                print(ln.encode("ascii", "replace").decode("ascii"), flush=True)
            except Exception:
                pass


def cf_platform():
    if os.name == "nt":
        return "windows-amd64.exe"
    mach = os.uname().machine
    if os.uname().sysname.lower() == "darwin":
        return "darwin-arm64" if mach in ("arm64", "aarch64") else "darwin-amd64"
    return "linux-arm64" if mach in ("arm64", "aarch64") else "linux-amd64"


def download_cf(dest, plat):
    url = CF_URL % plat if "%s" in CF_URL else CF_URL
    res = {"ok": False, "err": None}

    def work():
        try:
            urllib.request.urlretrieve(url, dest)
            res["ok"] = True
        except Exception as e:
            res["err"] = e

    t = threading.Thread(target=work, daemon=True)
    t.start()
    t0 = time.time()
    while t.is_alive():
        time.sleep(5)
        if t.is_alive():
            n = int(time.time() - t0)
            say("      ... downloading (%ds)" % n, "... بنزّل (%d ثانية)" % n)
    t.join(1)
    return res["ok"], res["err"]


def ensure_cf():
    name = "cloudflared.exe" if os.name == "nt" else "cloudflared"
    local = os.path.join(HERE, "bin", name)
    if os.path.exists(local):
        say("      cloudflared is already installed here.", "cloudflared متسطّب خلاص.")
        return local, None
    if shutil.which("cloudflared"):
        say("      Using cloudflared from PATH.")
        return shutil.which("cloudflared"), None
    plat = cf_platform()
    say("      Downloading cloudflared, about 40 MB. This happens once, not every time.",
        "بننزّل cloudflared، حوالي ٤٠ ميجا. المرة دي بس.")
    say("      From: github.com/cloudflare/cloudflared/releases")
    try:
        os.makedirs(os.path.dirname(local), exist_ok=True)
    except Exception as e:
        return None, "cannot create the bin folder: %s" % e
    ok, err = download_cf(local, plat)
    if not ok:
        try:
            if os.path.exists(local):
                os.remove(local)
        except Exception:
            pass
        return None, err
    if os.name != "nt":
        try:
            os.chmod(local, 0o755)
        except Exception:
            pass
    say("      Downloaded.", "خلص التحميل.")
    return local, None


def tunnel_start(port, timeout=45):
    tcfg = config()["tunnel"]
    mode = (tcfg.get("mode") or "quick").lower()

    if mode == "none":
        return None, "tunnel off (mode=none)"

    if mode == "command":
        cmd = tcfg.get("command") or ""
        if not cmd:
            return None, "mode=command بس مفيش command في pulse-config.json"
        say("      Starting your tunnel command...", "بشغّل أمر النفق بتاعك...")
        try:
            pr = subprocess.Popen(cmd, shell=True, stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT, text=True, bufsize=1, errors="replace")
        except Exception as e:
            return None, "command did not start: %s" % e
        PUBLIC["proc"] = pr
        if tcfg.get("hostname"):
            PUBLIC["url"] = tcfg["hostname"].rstrip("/")
            return pr, None

        def reader_cmd():
            try:
                for line in pr.stdout:
                    m = re.search(r"https://[^\s\"']+", line or "")
                    if m and not PUBLIC["url"]:
                        PUBLIC["url"] = m.group(0).rstrip("/")
            except Exception:
                pass

        threading.Thread(target=reader_cmd, daemon=True).start()
        t0 = time.time()
        while time.time() - t0 < timeout:
            if PUBLIC["url"]:
                return pr, None
            if pr.poll() is not None:
                return None, "your tunnel command exited with code %s" % pr.returncode
            time.sleep(0.3)
        return pr, "no public link after %ds" % timeout

    cf, err = ensure_cf()
    if not cf:
        return None, "download failed: %s" % err
    say("      Starting the tunnel...", "بشغّل النفق...")
    if mode == "token":
        tok = tcfg.get("token") or ""
        if not tok:
            return None, "mode=token بس مفيش token في pulse-config.json"
        host = (tcfg.get("hostname") or "").rstrip("/")
        say("      Starting your named tunnel...", "بشغّل النفق المسمّى...")
        try:
            pr = subprocess.Popen([cf, "tunnel", "--no-autoupdate", "run", "--token", tok],
                                  stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                                  text=True, bufsize=1, errors="replace")
        except Exception as e:
            return None, "cloudflared did not start: %s" % e
        PUBLIC["proc"] = pr
        if host:
            PUBLIC["url"] = host
            return pr, None
        return pr, "mode=token محتاج hostname في pulse-config.json"

    try:
        pr = subprocess.Popen([cf, "tunnel", "--url", "http://127.0.0.1:%d" % port,
                               "--no-autoupdate"],
                              stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                              text=True, bufsize=1, errors="replace")
    except Exception as e:
        return None, "cloudflared did not start: %s" % e
    PUBLIC["proc"] = pr

    def reader():
        try:
            for line in pr.stderr:
                m = re.search(r"https://[a-z0-9-]+\.trycloudflare\.com", line or "")
                if m and not PUBLIC["url"]:
                    PUBLIC["url"] = m.group(0)
        except Exception:
            pass

    threading.Thread(target=reader, daemon=True).start()
    t0 = time.time()
    while time.time() - t0 < timeout:
        if PUBLIC["url"]:
            return pr, None
        if pr.poll() is not None:
            return None, "cloudflared exited with code %s" % pr.returncode
        if int(time.time() - t0) in (10, 20, 30, 40):
            say("      ... waiting for the public link (%ds)" % int(time.time() - t0),
                "... مستني الرابط العام (%d ثانية)" % int(time.time() - t0))
            time.sleep(1)
        time.sleep(0.3)
    return pr, "no public link after %ds" % timeout


def tunnel_watchdog(port):
    while True:
        pr = PUBLIC.get("proc")
        if pr is None or pr.poll() is not None:
            PUBLIC["url"] = None
            say("")
            say("  !! The tunnel dropped. Restarting it...", "النفق وقع. برجّعه...")
            pr2, err = tunnel_start(port, timeout=45)
            if pr2 and PUBLIC["url"]:
                say("  >>> NEW PUBLIC URL: " + PUBLIC["url"])
            else:
                say("  !! Could not restore the tunnel: %s" % err)
                say("  !! The wifi link above still works. Restart the program to try again.")
        time.sleep(5)


CODE_FILES = ("server.py", "index.html", "content.py", "run-windows.bat", "pulse.ico", "VERSION")


def do_update():
    """بينزّل نسخة جديدة ويبدّل الكود بس. بيانات المستخدم في DATA_DIR ومش بتتمسح."""
    if not UPDATE_MANIFEST:
        return {"ok": False, "error": "مفيش رابط تحديث متظبط."}
    try:
        with urllib.request.urlopen(UPDATE_MANIFEST, timeout=20) as r:
            man = json.loads(r.read().decode())
    except Exception as e:
        return {"ok": False, "error": "مش قادر يقرا ملف التحديث: %s" % e}
    new_ver = str(man.get("version") or "")
    url = man.get("url") or ""
    if not new_ver or not url:
        return {"ok": False, "error": "ملف التحديث ناقص."}
    if new_ver == APP_VERSION:
        return {"ok": True, "updated": False, "version": APP_VERSION, "note": "إنت على آخر نسخة."}

    tmp = os.path.join(DATA_DIR, "update.zip")
    stage = os.path.join(DATA_DIR, "staging")
    try:
        urllib.request.urlretrieve(url, tmp)
    except Exception as e:
        return {"ok": False, "error": "التحميل فشل: %s" % e}
    want = (man.get("sha256") or "").lower()
    if want:
        import hashlib
        h = hashlib.sha256(open(tmp, "rb").read()).hexdigest()
        if h != want:
            return {"ok": False, "error": "الملف مش مطابق للبصمة."}
    try:
        if os.path.isdir(stage):
            shutil.rmtree(stage)
        os.makedirs(stage, exist_ok=True)
        import zipfile
        with zipfile.ZipFile(tmp) as z:
            z.extractall(stage)
        root = stage
        if not os.path.exists(os.path.join(root, "server.py")):
            for d in os.listdir(stage):
                cand = os.path.join(stage, d)
                if os.path.isdir(cand) and os.path.exists(os.path.join(cand, "server.py")):
                    root = cand
                    break
        if not os.path.exists(os.path.join(root, "server.py")):
            return {"ok": False, "error": "الملف اللي نزل مش نسخة Pulse."}
        for f in CODE_FILES:
            src = os.path.join(root, f)
            if os.path.exists(src):
                shutil.copy2(src, os.path.join(HERE, f))
    except Exception as e:
        return {"ok": False, "error": "التبديل فشل: %s" % e}
    return {"ok": True, "updated": True, "from": APP_VERSION, "to": new_ver,
            "note": "الكود اتحدّث. اقفل البرنامج وشغّله تاني. بياناتك وبطاقاتك زي ما هي."}


def lan_ips():
    ips = []
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ips.append(s.getsockname()[0])
        s.close()
    except Exception:
        pass
    try:
        for ip in socket.gethostbyname_ex(socket.gethostname())[2]:
            if ip not in ips and not ip.startswith("127."):
                ips.append(ip)
    except Exception:
        pass
    return ips


def main():
    port = 8099
    if "--port" in sys.argv:
        port = int(sys.argv[sys.argv.index("--port") + 1])

    # بيانات النسخة القديمة (لو كانت جوه مجلد البرنامج) بتيجي هنا الأول،
    # وبعدين بنرجّع الغرف اللي كانت شغالة.
    migrate_legacy()
    back = load_state()
    seed_bank()

    srv = ThreadingHTTPServer(("0.0.0.0", port), H)

    say("")
    say("  ==================================================")
    say("   P U L S E")
    say("  ==================================================")
    say("")
    say("[1/3] Server started.", "السيرفر اشتغل.")
    if back:
        say("      Restored %d room(s) from last time." % back,
            "رجّعت %d غرفة من آخر مرة." % back)
    say("[2/3] Same wifi:", "نفس الواي فاي:")
    for ip in lan_ips():
        say("      http://%s:%d" % (ip, port))
    say("")

    if (config()["tunnel"].get("mode") or "quick").lower() == "none":
        say("[3/3] Tunnel off (mode=none in pulse-config.json). Wifi only.",
            "[3/3] النفق مقفول. شبكة محلية بس.")
        say("")
    elif "--no-tunnel" not in sys.argv:
        say("[3/3] Public link, so a phone on mobile data can reach this computer.",
            "رابط عام، عشان موبايل على الداتا يوصل للجهاز ده.")
        pr, err = tunnel_start(port)
        if PUBLIC["url"]:
            say("")
            say("  >>> PUBLIC URL (works from anywhere):")
            say("  >>> " + PUBLIC["url"])
            say("      Anyone with this link AND the 4-letter code can get in.",
                "أي حد معاه الرابط والكود يقدر يدخل.")
            say("")
            threading.Thread(target=tunnel_watchdog, args=(port,), daemon=True).start()
        else:
            say("")
            say("  !! THE TUNNEL DID NOT COME UP.", "النفق ماجاش.")
            say("  !! Step that failed: %s" % err)
            e = str(err)
            if "download" in e:
                say("  !! No internet, or GitHub is blocked. The game still works on")
                say("  !! your wifi with the link above. Run it again to retry the download.")
            elif "exited" in e:
                say("  !! cloudflared is installed but closed itself. Usually a network")
                say("  !! or firewall block. The wifi link above still works.")
            else:
                say("  !! cloudflared is running but Cloudflare did not give a link in time.")
                say("  !! The wifi link above still works. Run it again to retry.")
            say("")
    else:
        say("[3/3] Tunnel skipped (--no-tunnel). Wifi only.")
        say("")

    say("  --------------------------------------------------")
    say("  State: RAM + %s" % STATE_FILE)
    say("  Stop with Ctrl+C", "اقفل بـ Ctrl+C")
    say("  --------------------------------------------------")
    say("")
    threading.Thread(target=presence_sweep, daemon=True).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        say("  bye.")


if __name__ == "__main__":
    main()
