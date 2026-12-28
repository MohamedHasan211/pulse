#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""اختبار الانضمام زي ما بيعمله إنسان: تلات سياقات متصفح منفصلة.

A بيعمل غرفة، B بيفتح رابط ?code ويدخل، C بيرفض. وكمان A بيتحدّث لوحده.

  python3 server.py --port 8260 &
  PULSE_URL=http://127.0.0.1:8260 python3 browser_test.py
"""
import os

from playwright.sync_api import sync_playwright

BASE = os.environ.get("PULSE_URL", "http://127.0.0.1:8260")
SHOTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "shots")
os.makedirs(SHOTS, exist_ok=True)


def ctx(b):
    c = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2,
                      locale="ar-EG", is_mobile=True, has_touch=True)
    return c, c.new_page()


with sync_playwright() as p:
    b = p.chromium.launch(executable_path=os.environ.get("PULSE_CHROME") or None,
                          args=["--no-sandbox", "--disable-gpu"])

    ca, a = ctx(b)
    a.goto(BASE, wait_until="domcontentloaded")
    a.click("text=أنا فوق ١٨ وموافق")
    a.wait_for_selector("#cd", timeout=5000)
    a.click("text=مفيش كود؟ اعمل غرفة جديدة")
    a.fill("#nm", "محمد")
    a.click("text=اعمل جلسة")
    a.wait_for_selector(".code", timeout=8000)
    code = a.inner_text(".code").strip()
    print("A: الغرفة", code)
    a.screenshot(path=os.path.join(SHOTS, "r1_host_waiting.png"))

    cb, pb = ctx(b)
    pb.goto("%s/?code=%s" % (BASE, code), wait_until="domcontentloaded")
    pb.click("text=أنا فوق ١٨ وموافق")
    pb.wait_for_selector("#cd", timeout=5000)
    assert pb.input_value("#cd") == code, "الكود مش متعبي"
    pb.screenshot(path=os.path.join(SHOTS, "r2_join_form.png"))
    pb.fill("#nm", "نور")
    pb.click("text=ادخل")
    pb.wait_for_selector("text=الكلمة الآمنة", timeout=8000)
    print("B: دخل ✓")

    a.wait_for_selector("text=الكلمة الآمنة", timeout=8000)
    print("A: اتحدّث من غير ريفريش ✓")

    cc, c = ctx(b)
    c.goto("%s/?code=%s" % (BASE, code), wait_until="domcontentloaded")
    c.click("text=أنا فوق ١٨ وموافق")
    c.wait_for_selector("text=الغرفة كاملة", timeout=8000)
    c.screenshot(path=os.path.join(SHOTS, "r5_full.png"))
    print("C: مرفوض ✓")

    b.close()
print("done")
