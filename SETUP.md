# Pulse — التجهيز (نسخة 1.0.0)

**في سطر واحد: بياناتك كلها في `%APPDATA%\Pulse`، والتحديث بيبدّل ملفات البرنامج بس ومش بيمسحها.**

## اللي المستخدم بيعمله

**ويندوز، سطر واحد** في PowerShell:

```powershell
powershell -c "irm https://raw.githubusercontent.com/MohamedHasan211/pulse/main/install.ps1 | iex"
```

بينزّل آخر نسخة، بيفكها في `%LOCALAPPDATA%\Pulse\app`، بيعمل شورت كت على الديسكتوب
والستارت بأيقونة، وبعدين بيشغّلها. تشغيله تاني = تحديث.

لو لسه مفيش ريليز، نفس السطر بينزّل الريبو نفسه ويشتغل. أول ما ينزل ريليز بيستعمله.

أو من غير سطر: نزّل `Pulse-Setup.exe` من صفحة الريليز ودوس مرتين.

## لينكات الريليز

- آخر نسخة (المثبّت): `https://github.com/MohamedHasan211/pulse/releases/latest/download/Pulse-Setup.exe`
- آخر نسخة (zip محمول): `https://github.com/MohamedHasan211/pulse/releases/latest/download/pulse.zip`
- ملف التحديث: `https://github.com/MohamedHasan211/pulse/releases/latest/download/latest.json`

## الترقية من النسخة القديمة

النسخة القديمة كانت بتكتب بياناتها جوه مجلد البرنامج. أول تشغيل للنسخة الجديدة بيدوّر عليها
هناك، وبيضمها لـ `%APPDATA%\Pulse`: الغرف والجلسات، بنكه، وبطاقاته اللي كتبها جوه غرفة
(بتدخل بنكه)، والصور والصوت. مفيش حاجة موجودة في `%APPDATA%` بتتكتب عليها، والملفات القديمة
بتفضل مكانها زي ما هي. الترتيب ده بيحصل مرة واحدة، ولو شغّل النسخة القديمة تاني بعدين
هيلقط الجديد منها كمان.

## فين بياناته

| الحاجة | المكان |
|---|---|
| الجلسات والبطاقات والغرف | `%APPDATA%\Pulse\pulse-state.json` |
| بنكه الشخصي (اللي بيحفظه) | `%APPDATA%\Pulse\my-cards.json` |
| الصور والصوت | `%APPDATA%\Pulse\media\` |
| إعدادات النفق | `%APPDATA%\Pulse\pulse-config.json` |
| الكود | `%LOCALAPPDATA%\Pulse\app` |

التحديث بيبدّل مجلد الكود بس. `%APPDATA%\Pulse` مش بيتلمس، فبطاقاته وبنكه وجلساته
بتفضل زي ما هي.

## التحديث

- البرنامج بيقرا `VERSION` وبيوريها.
- زرار ↻ في الهيدر بيقارن نسخته بملف `latest.json` على الريليز، ولو فيه أحدث بينزّل
  الـ zip ويتحقق من البصمة (sha256) ويبدّل ملفات الكود. بيطلب منه يقفل ويفتح.
- التحديث بيدوّر على `PULSE_UPDATE_URL` أو `updateUrl` اللي بيرجعه `/api/v1/version`.
- سطر التثبيت لوحده بيعمل نفس الحاجة: بينزّل آخر نسخة ويفكها من الأول.

## النفق (الوصول من شبكة تانية)

`pulse-config.json`:

```json
{"tunnel": {"mode": "quick", "token": "", "hostname": "", "command": ""}}
```

| mode | بيعمل إيه | محتاج |
|---|---|---|
| `quick` | cloudflared quick tunnel، رابط `*.trycloudflare.com` جديد كل مرة | مفيش حاجة |
| `command` | بيشغّل الأمر اللي تكتبه وبياخد أول رابط https من مخرجاته | الأمر نفسه |
| `token` | cloudflared named tunnel بتوكن | حساب Cloudflare + دومين |
| `none` | شبكة محلية بس | مفيش |

مثال Tailscale Funnel (عنوان ثابت، مجاني):

```json
{"tunnel": {"mode": "command", "command": "tailscale funnel 8099"}}
```

الرابط اللي بيتنسخ في شاشة الانتظار هو العنوان الثابت ده، مش عنوان الجهاز.

## بناء الريليز

`.github/workflows/release.yml` بيشتغل على `windows-latest` لما ترفع تاج `v1.0.0`:

1. بيجهّز `dist/pulse` من ملفات الكود.
2. `dist/pulse.zip` — ده اللي سطر التثبيت والمحدّث بينزّلوه.
3. `Pulse-Setup.exe` — Inno Setup، بيسطّب في `%LOCALAPPDATA%` من غير أدمن.
4. `dist/latest.json` — النسخة + الرابط + البصمة.

الملفات دي بتترفع على الريليز. **الـ .exe بيتبني على ويندوز في الـ CI**، مش على الماكينة
اللي كتبت الكود.
