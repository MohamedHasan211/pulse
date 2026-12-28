#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""بريف الرجوع: عميل بيقفل في نص الجلسة ويرجع بنفس الكود والاسم.

  PULSE_AWAY_SECONDS=8 python3 server.py --port 8280 &
  PULSE_URL=http://127.0.0.1:8280 python3 reconnect_test.py
"""
import os
import time

from playwright.sync_api import sync_playwright

BASE = os.environ.get("PULSE_URL", "http://127.0.0.1:8280")
SHOTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "shots")
os.makedirs(SHOTS, exist_ok=True)


def ctx(b):
    c = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2,
                      locale="ar-EG", is_mobile=True, has_touch=True)
    return c, c.new_page()


with sync_playwright() as p:
    b = p.chromium.launch(executable_path=os.environ.get("PULSE_CHROME") or None,
                          args=["--no-sandbox", "--disable-gpu"])

    # A: الهوست
    ca, a = ctx(b)
    a.goto(BASE, wait_until="domcontentloaded")
    a.click("text=أنا فوق ١٨ وموافق")
    a.click("text=مفيش كود؟ اعمل غرفة جديدة")
    a.fill("#nm", "محمد")
    a.click("text=اعمل جلسة")
    a.wait_for_selector(".code", timeout=8000)
    code = a.inner_text(".code").strip()
    print("A: الغرفة", code)

    # B: يدخل
    cb, pb = ctx(b)
    pb.goto("%s/?code=%s" % (BASE, code), wait_until="domcontentloaded")
    pb.click("text=أنا فوق ١٨ وموافق")
    pb.fill("#nm", "نور")
    pb.click("text=ادخل")
    pb.wait_for_selector("text=الكلمة الآمنة", timeout=8000)
    print("B: دخل ✓")

    # الاتنين يكتبوا الكلمة الآمنة عشان الجلسة تبدأ بجد
    a.fill("#sw", "باب")
    a.click("text=تمام")
    pb.fill("#sw", "باب")
    pb.click("text=تمام")
    a.wait_for_selector("text=التناغم", timeout=8000)
    print("A: الجلسة بدأت ✓")

    role_before = pb.evaluate("document.body.innerText.length")

    # نقفل B في نص الجلسة
    cb.close()
    print("B: التاب اتقفل. بنستنى السيرفر يحس...")

    a.wait_for_selector("text=مش موجود دلوقتي", timeout=40000)
    print("A: شاف «مش موجود دلوقتي» ✓")
    a.screenshot(path=os.path.join(SHOTS, "rc1_away.png"))

    # B يرجع بنفس الكود والاسم، في تاب جديد تماماً
    cb2, pb2 = ctx(b)
    pb2.goto("%s/?code=%s" % (BASE, code), wait_until="domcontentloaded")
    pb2.click("text=أنا فوق ١٨ وموافق")
    pb2.fill("#nm", "نور")
    pb2.click("text=ادخل")
    pb2.wait_for_selector("text=التناغم", timeout=15000)
    print("B: رجع مكانه ✓")
    pb2.screenshot(path=os.path.join(SHOTS, "rc2_back.png"))

    # A يرجع طبيعي لوحده
    a.wait_for_selector("text=التناغم", timeout=15000)
    print("A: رجع لشاشته عادي من غير ريفريش ✓")
    a.screenshot(path=os.path.join(SHOTS, "rc3_normal.png"))

    # تاب تاني لنفس اللاعب = بياخد المقعد، والقديم بيخرج
    cb3, pb3 = ctx(b)
    pb3.goto("%s/?code=%s" % (BASE, code), wait_until="domcontentloaded")
    pb3.click("text=أنا فوق ١٨ وموافق")
    pb3.fill("#nm", "نور")
    pb3.click("text=ادخل")
    pb3.wait_for_selector("text=التناغم", timeout=15000)
    time.sleep(3)
    print("B: تاب تاني خد المقعد ✓")
    b.close()

print("done")
