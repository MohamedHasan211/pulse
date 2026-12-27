# PULSE

لعبة جنسية لاتنين بالغين، موبايلين، على نفس الواي فاي (أو من بره بالـ IP).
صريحة وقذرة، بأربع موجات، وقوة بتتقلب.

## التشغيل

    cd sallama
    python3 server.py

السيرفر بيطبع رابطين: محلي `http://192.168.x.x:8099` للواي فاي، وعام
`https://xxx.trycloudflare.com` بيشتغل من أي مكان.

- النفق بيتفتح لوحده مع نفس الأمر، وأول مرة بينزّل cloudflared لوحده.
- لو النفق وقع بيرجع لوحده ويطبع رابط جديد.
- `--no-tunnel` لو عايز محلي بس.
- الرابط العام مفتوح لأي حد معاه، والكود (٤ حروف) هو القفل، وإجباري دايماً.

المزامنة long-poll: الاتصال بيفضل مفتوح لحد ما يحصل تغيير، مش polling كل ثانية.

بورت تاني: `python3 server.py --port 9000`

## فين الحالة

- في الرام، وفي ملف واحد جنب السيرفر: `pulse-state.json`.
- الملف على شكل الجداول اللي طلبتها: `rooms`, `room_players`, `cards`,
  `room_harmony`, `played_cards`, `power_actions`, `media_uploads`, `session_logs`.
  كل صف فيهم فيه `room_id`.
- بنك البطاقات اللي بيتشحن مع اللعبة هو `cards` بـ `room_id = null`. بطاقات الجلسة
  (اللي بتتكتبوا) هي نفس الجدول بـ `room_id` بتاع الغرفة.
- المحتوى مش بيتخزن بره اللابتوب. النفق بيوصّل الطلب وخلاص، ومفيش حسابات.

## لو النت قطع أو التاب اتقفل

- اللاعب اللي بيغيب بيتعلّم «بعيد»، مش «خرج». التاني بيشوف شاشة «مستني» وعداد ١٠ دقايق.
- الرجوع: نفس الرابط + نفس الاسم، وهيرجع نفس المقعد بنفس الدور.
- بعد ١٠ دقايق: اللي فاضل يختار يقفل الغرفة أو يكمّل لوحده.
- تاب واحد لكل لاعب: لو فتح تاب تاني، التاب القديم بيخرج والتاني بياخد المقعد.

## المسح

زرار «أنهي» في أي لحظة، أو نهاية الجلسة. بعدها كل لاعب بيختار يمسح أو يحتفظ بملخص:

- **مسح**: `wipe()` بتشيل كل صف مربوط بالغرفة من كل جدول (٨ جداول)، والغرفة نفسها،
  والسيرفر بيرد `404` على الكود من بعدها. الملف نفسه بيفضل موجود، بس من غير أي صف
  مربوط بالغرفة، ومحتوى الغرفة بيتمسح من الرام.
  البنك (`room_id = null`) بيفضل، لأنه محتوى اللعبة مش محتوى الجلسة.
- **ملخص**: مايحصلش غير لو الاتنين طلبوه. بيتكتب ملف `pulse-summary-<code>.txt`
  فيه السجل، ومحتويات الغرفة في الرام بتتمسح برضه.

## الـ API

تحت `/api/v1`، وكل رد `{success, data}` أو `{success:false, error:{code, message}}`.
التوكن بيتبعت في هيدر `X-Room-Token`، والغرفة في المسار. أي حد مش لاعب في الغرفة
بياخد `403 not_in_room`.

    POST   /rooms                          {tempName, gender, maxIntensity, allowMedia, ageOk}
    POST   /rooms/:code/join               {tempName, gender, ageOk}
    GET    /rooms/:code                    الحالة الكاملة للاعب
    POST   /rooms/:code/safe-word          {word}
    POST   /rooms/:code/harmony            {wantMost, willing, notWilling, ...Chips}
    POST   /rooms/:code/start
    POST   /rooms/:code/wave               يبدأ الموجة
    PATCH  /rooms/:code/wave               {upgrade}
    POST   /rooms/:code/cards              {text, wave, type}
    DELETE /rooms/:code/cards/:id
    PATCH  /rooms/:code/cards/:id          {text}
    POST   /rooms/:code/cards/play         {index}
    POST   /rooms/:code/shadow             {text}
    POST   /rooms/:code/played-cards       {status: accepted|rejected|completed}
    POST   /rooms/:code/power/rebel
    PATCH  /rooms/:code/power/name         {displayName}
    POST   /rooms/:code/power/force-submit
    PATCH  /rooms/:code/players/me         {tempName}
    PATCH  /rooms/:code/players/other      {displayName}
    POST   /rooms/:code/turn/next
    POST   /rooms/:code/final-card
    POST   /rooms/:code/end                {reason}
    POST   /rooms/:code/end-choice         {keep}
    GET    /rooms/:code/logs

المزامنة polling كل ١.٢ ثانية. مفيش websockets في النسخة دي.

## الملفات

    server.py     المحرك + الـ API + التخزين
    content.py    بنك البطاقات (٥٦ بطاقة)، الاعتذارات، الأسماء، شرائح التناغم
    index.html    الواجهة (RTL، عربي، موبايل أول)
    simulate.py   عميلين + عميل تالت بره الغرفة، بياخدوا سكرين شوت لكل شاشة
    shots/        السكرين شوتس

## التجربة

    python3 server.py --port 8200 &
    PULSE_URL=http://127.0.0.1:8200 python3 simulate.py
