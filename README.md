# PULSE

لعبة خاصة لاتنين، على موبايلين، على نفس الواي فاي أو من برّه بالرابط. مفيش حسابات، ومفيش سيرفر برّه.

## التثبيت

ويندوز، سطر واحد في PowerShell:

    powershell -c "irm https://raw.githubusercontent.com/MohamedHasan211/pulse/main/install.ps1 | iex"

أو نزّل `Pulse-Setup.exe` من صفحة الريليز ودوس مرتين.

أو من غير تثبيت: نزّل `pulse.zip`، فكّه، ودبل كليك على `run-windows.bat` (محتاج بايثون من python.org).

## بياناتك

كل حاجة في `%APPDATA%\Pulse`: الجلسات، البطاقات، الصور والصوت. التحديث بيبدّل ملفات البرنامج بس، ومش بيلمس المجلد ده.

وزرار التحديث جوّه التطبيق بيجيب آخر نسخة من غير ما حد يمسك ملف.

## التشغيل من الكود

    python3 server.py

السيرفر بيطبع رابط محلي للواي فاي ورابط عام. `--no-tunnel` لو محلي بس.

## الملفات

    server.py        المحرك + الـ API + التخزين
    content.py       المحتوى
    index.html       الواجهة (عربي، RTL، موبايل أول)
    run-windows.bat  التشغيل على ويندوز
    install.ps1      سطر التثبيت
    installer.iss    مثبّت Inno Setup
    VERSION          رقم النسخة اللي الـ workflow بيقراه

## الاختبارات

    migrate_test.py   ترحيل بيانات النسخة القديمة
    update_test.py    التحديث: الكود بيتبدّل والبيانات بتفضل
    browser_test.py   الدخول بمتصفح حقيقي: غرفة، لاعب تاني، جهاز تالت بيترفض
    reconnect_test.py الرجوع بعد قفل التاب
    simulate.py       مشي كامل للجلسة

    python3 server.py --port 8200 &
    PULSE_URL=http://127.0.0.1:8200 python3 browser_test.py

`browser_test.py` و`reconnect_test.py` و`simulate.py` محتاجين كروم: `PULSE_CHROME` لو مش في الـPATH.

التفاصيل الكاملة للتثبيت والمسارات في `SETUP.md`.
