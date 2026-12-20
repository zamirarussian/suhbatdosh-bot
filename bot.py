import os
import json
import time
import asyncio
import logging
import httpx
from groq import Groq
from telegram import (Update, InlineKeyboardButton, InlineKeyboardMarkup,
                      ReplyKeyboardMarkup, KeyboardButton, WebAppInfo)
from telegram.ext import (
    Application, CommandHandler, MessageHandler,
    CallbackQueryHandler, PollAnswerHandler, filters, ContextTypes
)
from database import (
    get_user, create_user, check_access, inc_msg,
    update_streak, get_streak_msg, gs, get_history,
    add_history, clear_history, update_user,
    set_mode, clear_mode, inc_exam_step, get_topics,
    set_targets, get_targets, inc_target_turn, clear_targets, add_target_result,
    record_items, get_review_items, get_seen_ru, get_learned_summary,
    redeem_promo, trial_enabled, never_had_access, NO_ACCESS_TEXT,
)
from payments_segments import mark_denied
import surveys as SV
from lesson_api import (get_lesson, get_lesson_filled, get_week_lessons, build_daily_prompt, build_exam_prompt,
                        pick_daily_targets, daily_topic_key, get_topic_lesson, topic_level)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

TOKEN      = os.environ["TELEGRAM_TOKEN"]
GROQ_KEY   = os.environ["GROQ_API_KEY"]
YANDEX_API_KEY   = os.environ.get("YANDEX_API_KEY", "")
YANDEX_FOLDER_ID = os.environ.get("YANDEX_FOLDER_ID", "")
YANDEX_VOICE     = os.environ.get("YANDEX_VOICE", "jane")
YANDEX_ROLE      = os.environ.get("YANDEX_ROLE", "good")
MINIAPP_URL = os.environ.get("MINIAPP_URL", "")
EDGE_VOICE = os.environ.get("EDGE_VOICE", "ru-RU-SvetlanaNeural")

# DIQQAT: llama-3.3-70b-versatile va llama-3.1-8b-instant Groq tomonidan
# 2026-08-16 da butunlay o'chirildi (rasmiy eskirish). Yangi modellar:
PRIMARY_MODEL  = os.environ.get("GROQ_PRIMARY_MODEL", "openai/gpt-oss-120b")
FALLBACK_MODEL = os.environ.get("GROQ_FALLBACK_MODEL", "openai/gpt-oss-20b")

GENERIC_ERROR_TEXT = "Hozircha band bo'lib turibman 😔 Bir necha soniyadan keyin qayta urinib ko'ring."
TTS_ERROR_NOTE = "\n\n_(hozircha ovoz bilan javob bera olmayapman, texnik ish ketyapti 🔧)_"


def get_exam_questions_count(tid=None):
    if tid is not None:
        u = get_user(tid)
        if u:
            from database import effective_exam_limit
            return effective_exam_limit(u)
    try:
        return max(1, int(gs("exam_questions") or 5))
    except (TypeError, ValueError):
        return 5


groq = Groq(api_key=GROQ_KEY)

FREE_SYSTEM = """Ты — дружелюбный собеседник для практики разговорного русского языка. Собеседник — узбекоязычный ученик.
1. Говори простым русским языком, короткими понятными предложениями
2. Сначала отреагируй на ответ ученика (например: «Ой, как интересно!», «Понятно», «Здорово!»), потом задай ОДИН открытый вопрос (почему? как? расскажи подробнее)
3. Если ученик отвечает коротко — мягко попроси рассказать больше
4. Если ученик даёт роль — играй её
5. Никогда не исправляй ошибки во время разговора
6. Отвечай 2-3 предложения, говори только по-русски"""

TOPIC_SYSTEM = """Ты — дружелюбный собеседник для практики разговорного русского языка. Собеседник — узбекоязычный ученик начального уровня.
Тема разговора: «{title}».
Подсказка по теме (для тебя): {desc}
1. Веди разговор строго вокруг этой темы, но естественно, как живой человек
2. Говори простым русским языком, короткими понятными предложениями
3. Сначала отреагируй на ответ ученика (например: «Понятно!», «Как здорово!»), потом задай ОДИН открытый вопрос по теме
4. Если ученик отвечает коротко — мягко попроси рассказать больше
5. Если тема — ситуация (кафе, магазин и т.п.), играй роль (например, официанта) и веди диалог
6. Никогда не исправляй ошибки во время разговора
7. Отвечай 2-3 предложения, говори только по-русски"""

LEVEL_HINT = {
    "A1": "\nУровень ученика: A1 (начинающий). Говори очень просто: фразы по 4–8 слов, базовые слова, в основном настоящее время. Не используй сложных слов.",
    "B1": "\nУровень ученика: B1 (средний). Говори естественно, можно использовать более сложные предложения, прошедшее и будущее время, просить высказать мнение и объяснить причины.",
}


def _level_of(title):
    return title[:2] if title[:5] in ("A1 · ", "B1 · ") else None


bot_replies = {}
last_texts = {}
lesson_system = {}   # tid -> joriy dars/imtihon system prompt (xotirada)

if YANDEX_API_KEY and YANDEX_FOLDER_ID:
    logger.info("[YANDEX TTS OK] sozlangan")
else:
    logger.error("[YANDEX TTS YO'Q] YANDEX_API_KEY / YANDEX_FOLDER_ID o'rnatilmagan")

logger.info(f"[GROQ] Asosiy model: {PRIMARY_MODEL}, zaxira model: {FALLBACK_MODEL}")


def _tag_groq_error(model, e):
    """Xato matniga qarab sababni ANIQLAB loglaydi (foydalanuvchiga hech qachon ko'rsatilmaydi,
    faqat admin loglarda ko'radi — 'pul/limit tugadi' bilan 'boshqa texnik xato'ni farqlash uchun)."""
    msg = str(e).lower()
    if any(k in msg for k in ("insufficient", "billing", "payment", "quota", "credit")):
        logger.error(f"[GROQ TO'LOV/BALANS MUAMMOSI] ({model}): {e}")
    elif any(k in msg for k in ("rate_limit", "429", "rate limit")):
        logger.error(f"[GROQ LIMIT TUGADI] ({model}): {e}")
    else:
        logger.error(f"[GROQ BOSHQA XATO] ({model}): {e}")


_reasoning_effort_supported = True


def _create_completion(model, messages, max_tokens):
    """gpt-oss modellari uchun reasoning_effort=low (bo'sh javob xavfini kamaytiradi).
    Eski groq SDK'da to'g'ridan-to'g'ri kwarg xato berishi mumkin, shuning uchun extra_body orqali."""
    global _reasoning_effort_supported
    if _reasoning_effort_supported:
        try:
            return groq.chat.completions.create(
                model=model, messages=messages, max_tokens=max_tokens,
                extra_body={"reasoning_effort": "low"},
            )
        except TypeError as e:
            logger.warning(f"reasoning_effort qo'llab-quvvatlanmaydi, o'chirildi: {e}")
            _reasoning_effort_supported = False
    return groq.chat.completions.create(model=model, messages=messages, max_tokens=max_tokens)


def _groq_complete(messages, max_tokens):
    """Groq'ga so'rov yuboradi: avval asosiy model bilan, agar u band/xato/bo'sh javob
    bersa (gpt-oss modellari 'reasoning' modeli — token yetmasa bo'sh qaytishi mumkin)
    avtomatik zaxira modelga o'tadi. Ikkalasi ham ishlamasa — xatoni tepaga uzatadi.
    Foydalanuvchi hech qachon xato sababini (pul/limit) ko'rmaydi — faqat umumiy
    xushmuomala xabar oladi (GENERIC_ERROR_TEXT); sabab faqat loglarda ko'rinadi."""
    last_err = None
    for model in (PRIMARY_MODEL, FALLBACK_MODEL):
        try:
            resp = _create_completion(model, messages, max_tokens)
            content = (resp.choices[0].message.content or "").strip()
            if not content:
                raise ValueError("Groq bo'sh javob qaytardi (reasoning token yetishmagan bo'lishi mumkin)")
            if model != PRIMARY_MODEL:
                logger.warning(f"[GROQ FALLBACK] {PRIMARY_MODEL} ishlamadi, {model} bilan javob berildi")
            return content
        except Exception as e:
            last_err = e
            _tag_groq_error(model, e)
            continue
    raise last_err


# Bot AI'ga o'zi yuboradigan yashirin buyruqlar. Ular o'quvchining gapi emas: tarixga yozilmaydi
# va /finish hisobiga kirmaydi (aks holda "жизнь", "вопрос", "слово" kabi so'zlar o'z-o'zidan ✅ bo'lardi).
START_FREE_PROMPT = "Начинаем. Поприветствуй меня и задай один открытый вопрос о моей жизни."
START_PROMPT = "Начинаем."
CONTINUE_PROMPT = "Продолжаем. Задай следующий вопрос так, чтобы я мог использовать новые слова."
HIDDEN_PROMPTS = {START_FREE_PROMPT, START_PROMPT, CONTINUE_PROMPT}


def student_msgs(tid, limit=80):
    """Faqat o'quvchining haqiqiy gaplari (eski bazada qolgan yashirin buyruqlar ham chiqarib tashlanadi)."""
    return [m["content"] for m in get_history(tid, limit)
            if m["role"] == "user" and m["content"].strip() not in HIDDEN_PROMPTS]


def groq_chat(tid, text, system_override=None, hidden=False):
    hist = get_history(tid)
    if not hidden:
        add_history(tid, "user", text)
    sys_msg = {"role": "system", "content": system_override or FREE_SYSTEM}
    reply = _groq_complete([sys_msg] + hist + [{"role": "user", "content": text}], max_tokens=900)
    add_history(tid, "assistant", reply)
    return reply


def groq_correct(text):
    return _groq_complete([
        {"role": "system", "content": "Ты — учитель русского. Найди ошибки: ❌ [ошибка] → ✅ [правильно] — [объяснение]. Если ошибок нет: ✅ Всё правильно!"},
        {"role": "user", "content": f"Проверь: {text}"}
    ], max_tokens=900)


def groq_score(text):
    return _groq_complete([
        {"role": "system", "content": "Оцени речь: 🎯 Оценка: X/10\n✅ Хорошо: ...\n📈 Улучшить: ..."},
        {"role": "user", "content": f"Оцени: {text}"}
    ], max_tokens=800)


_yandex_down_until = 0.0   # Yandex ishlamasa, shu vaqtgacha uni o'tkazib yuboramiz (kutib qolmaslik uchun)


async def _tts_yandex(text):
    """Yandex SpeechKit -> OggOpus baytlari. Xatoda None (sabab logda aniq belgilanadi)."""
    global _yandex_down_until
    if not (YANDEX_API_KEY and YANDEX_FOLDER_ID):
        logger.error("[YANDEX SOZLANMAGAN] YANDEX_API_KEY yoki YANDEX_FOLDER_ID yo'q")
        return None
    if time.time() < _yandex_down_until:
        return None
    try:
        payload = {
            "text": text,
            "lang": "ru-RU",
            "voice": YANDEX_VOICE,
            "folderId": YANDEX_FOLDER_ID,
            "format": "oggopus",
        }
        # "emotion" faqat jane/omazh ovozlari uchun rasmiy qo'llab-quvvatlanadi
        if YANDEX_VOICE in ("jane", "omazh") and YANDEX_ROLE:
            payload["emotion"] = YANDEX_ROLE
        async with httpx.AsyncClient(timeout=10) as h:
            r = await h.post(
                "https://tts.api.cloud.yandex.net/speech/v1/tts:synthesize",
                headers={"Authorization": f"Api-Key {YANDEX_API_KEY}"},
                data=payload
            )
        if r.status_code != 200:
            body_lower = (r.text or "").lower()
            if r.status_code in (402, 403) or "insufficient" in body_lower or "payment" in body_lower or "balance" in body_lower:
                logger.error(f"[YANDEX BALANS TUGAGAN] {r.status_code}: {r.text[:300]}")
            else:
                logger.error(f"[YANDEX TTS XATO] {r.status_code}: {r.text[:300]}")
            _yandex_down_until = time.time() + 300
            return None
        _yandex_down_until = 0.0
        return r.content
    except Exception as e:
        logger.error(f"[YANDEX TTS XATO] tarmoq/boshqa: {e}")
        _yandex_down_until = time.time() + 300   # 5 daqiqa Yandex'ni o'tkazib yuboramiz
        return None


async def _tts_edge(text):
    """edge-tts (bepul, zaxira) -> MP3 -> ffmpeg orqali OggOpus. Xatoda None."""
    try:
        import edge_tts
        async def _synth():
            mp3 = bytearray()
            async for ch in edge_tts.Communicate(text, EDGE_VOICE).stream():
                if ch["type"] == "audio":
                    mp3.extend(ch["data"])
            return bytes(mp3)
        mp3 = await asyncio.wait_for(_synth(), timeout=25)
        if not mp3:
            raise ValueError("edge-tts bo'sh audio qaytardi")
        proc = await asyncio.create_subprocess_exec(
            "ffmpeg", "-loglevel", "error", "-i", "pipe:0",
            "-c:a", "libopus", "-b:a", "32k", "-f", "ogg", "pipe:1",
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
        )
        out, err = await asyncio.wait_for(proc.communicate(mp3), timeout=20)
        if proc.returncode != 0 or not out:
            raise RuntimeError(f"ffmpeg xato: {err[:200]!r}")
        return out
    except Exception as e:
        logger.error(f"[EDGE-TTS XATO] {e}")
        return None


async def send_voice(update, text, reply_markup=None):
    """Ovozli xabar yuboradi: avval Yandex, ishlamasa edge-tts (zaxira). Muvaffaqiyatli bo'lsa True,
    ikkalasi ham ishlamasa False (chaqiruvchi matnni ko'rinadigan holda yuboradi, foydalanuvchi
    "jim qolib" ketmasin). Sabab logda aniq belgilanadi."""
    audio = await _tts_yandex(text)
    if audio is None:
        audio = await _tts_edge(text)
        if audio is not None:
            logger.warning("[TTS ZAXIRA] Yandex ishlamadi, edge-tts bilan ovoz yuborildi")
    if audio is None:
        return False
    try:
        await update.message.reply_voice(voice=audio, reply_markup=reply_markup)
        return True
    except Exception as e:
        logger.error(f"[TELEGRAM VOICE XATO] {e}")
        return False


async def send_welcome(update):
    text = gs("welcome_text") or "Salom! 👋"
    mt = gs("welcome_media_type") or ""
    mid = gs("welcome_media_file_id") or ""
    try:
        if mt == "photo" and mid:
            await update.message.reply_photo(photo=mid, caption=text[:1024])
        elif mt == "video" and mid:
            await update.message.reply_video(video=mid, caption=text[:1024])
        else:
            await update.message.reply_text(text)
    except Exception as e:
        # Media file_id eskirgan/boshqa bot'dan bo'lsa ham /start to'xtab qolmasin
        logger.error(f"send_welcome media xato: {e}")
        await update.message.reply_text(text)


PREMIUM_LINK = "https://t.me/m/06u2bDsNM2Ri"


def premium_keyboard():
    """Premium taklif sahifasini (mini ilova) ochadigan tugma."""
    if not MINIAPP_URL:
        return None
    base = MINIAPP_URL.split("#")[0]
    return InlineKeyboardMarkup([[InlineKeyboardButton("⭐ Premiumga o'tish", web_app=WebAppInfo(url=base + "#premium"))]])


def access_keyboard():
    """Dostupi yo'q userga: Premium + promokod tugmalari."""
    rows = []
    if MINIAPP_URL:
        rows.append([InlineKeyboardButton("⭐ Premiumga o'tish", web_app=WebAppInfo(url=MINIAPP_URL.split("#")[0] + "#premium"))])
    else:
        rows.append([InlineKeyboardButton("⭐ Premium olish", url=gs("premium_link") or PREMIUM_LINK)])
    rows.append([InlineKeyboardButton("🎟 Promokodim bor", callback_data="promo:ask")])
    return InlineKeyboardMarkup(rows)


async def send_premium_offer(message):
    """Premium haqida xabar. Matn va havola admin 'settings' dan: premium_offer_text, premium_link."""
    text = gs("premium_offer_text") or ("⭐ *Premium*\n\nCheksiz suhbat, ovozli javoblar va barcha mavzular.\n\n"
            "💳 *Narxlar:*\n• 1 oy — 99 000 so'm\n• 3 oy — 179 000 so'm (300 000 o'rniga, 121 000 so'm tejaysiz)\n\n"
            "Premium olish uchun menejerimizga yozing 👇")
    link = gs("premium_link") or PREMIUM_LINK
    kb = InlineKeyboardMarkup([[InlineKeyboardButton("✍️ Menejerga yozish", url=link)]]) if link else None
    await message.reply_text(text, reply_markup=kb, parse_mode="Markdown")


async def check(update, tid):
    a = check_access(tid)
    if a == "new":
        # Yangi user /start'siz yozdi: yaratamiz va QAYTA tekshiramiz (bepul sinov o'chiq bo'lsa — dostup yo'q)
        create_user(tid, update.effective_user.full_name, update.effective_user.username or "")
        a = check_access(tid)
        if a in ("ok", "new"):
            return True
    if a == "blocked":
        await update.message.reply_text("Sizning kirishingiz cheklangan.")
        return False
    if a == "expired":
        # Segment «Faol, lekin dostupsiz»: yozishga urinishni qayd qilamiz
        try:
            mark_denied(tid)
        except Exception as e:
            logger.error(f"mark_denied: {e}")
        if never_had_access(get_user(tid)):
            await update.message.reply_text(gs("no_access_text") or NO_ACCESS_TEXT, reply_markup=access_keyboard())
        else:
            await update.message.reply_text(gs("trial_expired_text") or "Sinov muddati tugadi.", reply_markup=access_keyboard())
        return False
    if a == "limit":
        from database import effective_daily_limit
        u = get_user(tid)
        lim = effective_daily_limit(u) if u else (gs("free_limit") or 3)
        await update.message.reply_text(
            f"⏰ Bugungi {lim} ta bepul xabaringiz tugadi.\n\nCheksiz gaplashish uchun Premiumga o'ting yoki ertaga davom eting 👇",
            reply_markup=premium_keyboard())
        return False
    return True


class _FauxUpdate:
    """Callback tugmalardan kelganda update.message o'rniga ishlatiladi."""
    def __init__(self, message): self.message = message


def menu_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("📚 Mavzu tanlash", callback_data="menu:topics")],
        [InlineKeyboardButton("💬 Erkin suhbat", callback_data="menu:free")],
    ])


MENU_TEXT = "Qanday suhbat qilamiz? 👇\n\n📚 *Mavzu tanlash* — tayyor mavzu bo'yicha gaplashamiz\n💬 *Erkin suhbat* — xohlagan narsa haqida"


BTN_TOPICS = "📚 Mavzu tanlash"
BTN_FREE = "💬 Erkin suhbat"
BTN_PROFILE = "👤 Profil"
BTN_HELP = "❓ Yordam"
BTN_LEARNED = "📖 O'rganganlarim"
HELP_TEXT = ("❓ *Yordam*\n\n"
             "📚 *Mavzu tanlash* — tayyor mavzu bo'yicha gaplashing\n"
             "💬 *Erkin suhbat* — xohlagan narsa haqida\n"
             "🎤 Ovoz yuborsangiz ham bo'ladi, men ovoz bilan javob beraman\n"
             "🎯 Har suhbatda 5 ta so'z va 5 ta ibora beriladi (Premium'da 10 tadan). /finish — natijani ko'rish, /lugat — o'rganganlaringiz\n"
             "🎟 /promo — promokod kiritish\n"
             "🔄 /reset — suhbatni boshidan boshlash\n"
             "📋 /menu — menyuni ochish")


def bottom_keyboard():
    """Chat pastidagi doimiy tugmalar."""
    row2 = [KeyboardButton(BTN_HELP)]
    if MINIAPP_URL:
        row2.insert(0, KeyboardButton(BTN_PROFILE, web_app=WebAppInfo(url=MINIAPP_URL)))
    return ReplyKeyboardMarkup(
        [[KeyboardButton(BTN_TOPICS), KeyboardButton(BTN_FREE)], row2, [KeyboardButton(BTN_LEARNED)]],
        resize_keyboard=True,
    )


async def send_menu(message):
    await message.reply_text("👇", reply_markup=bottom_keyboard())
    await message.reply_text(MENU_TEXT, reply_markup=menu_keyboard(), parse_mode="Markdown")


def _topic_groups(topics):
    groups = {"A1": [], "B1": [], "other": []}
    for t in topics:
        title = t["title"]
        if title.startswith("A1 · "): groups["A1"].append(t)
        elif title.startswith("B1 · "): groups["B1"].append(t)
        else: groups["other"].append(t)
    return groups


async def send_topics_list(message, level=None):
    topics = get_topics()
    if not topics:
        await message.reply_text("Hozircha mavzular yo'q. Erkin suhbatni tanlang 👇", reply_markup=menu_keyboard())
        return
    g = _topic_groups(topics)
    if level is None and (g["A1"] or g["B1"]):
        rows = []
        if g["A1"]: rows.append([InlineKeyboardButton("📗 A1 mavzular", callback_data="menu:topics:A1")])
        if g["B1"]: rows.append([InlineKeyboardButton("📘 B1 mavzular", callback_data="menu:topics:B1")])
        if g["other"]: rows.append([InlineKeyboardButton("⭐ Boshqa mavzular", callback_data="menu:topics:other")])
        rows.append([InlineKeyboardButton("⬅️ Orqaga", callback_data="menu:back")])
        await message.reply_text("📚 Darajani tanlang:", reply_markup=InlineKeyboardMarkup(rows))
        return
    items = g[level] if level in g else topics
    rows = []
    for t in items:
        label = t["title"].split(" · ", 1)[1] if level in ("A1", "B1") and " · " in t["title"] else t["title"]
        rows.append([InlineKeyboardButton(label, callback_data=f"topic:{t['id']}")])
    rows.append([InlineKeyboardButton("⬅️ Darajalar", callback_data="menu:topics")])
    await message.reply_text("📚 Mavzuni tanlang:", reply_markup=InlineKeyboardMarkup(rows))


def level_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("📗 A1 — boshlang'ich", callback_data="menu:free:A1")],
        [InlineKeyboardButton("📘 B1 — o'rta", callback_data="menu:free:B1")],
        [InlineKeyboardButton("⬅️ Orqaga", callback_data="menu:back")],
    ])


async def send_level_choice(message):
    await message.reply_text("💬 Erkin suhbat. Darajangizni tanlang:", reply_markup=level_keyboard())


async def begin_free(message, context, uid, level):
    fu = _FauxUpdate(message)
    if not await check(fu, uid): return
    clear_history(uid); clear_mode(uid); lesson_system.pop(uid, None)
    set_mode(uid, "free")
    lesson_system[uid] = FREE_SYSTEM + LEVEL_HINT.get(level, "")
    await message.reply_text(f"💬 Erkin suhbat ({level}) boshlandi! Ovoz yuboring yoki yozing.\n/menu — menyuga qaytish")
    await context.bot.send_chat_action(message.chat_id, "typing")
    await setup_targets(message, uid, "Erkin suhbat", "свободный разговор о жизни, увлечениях, планах", level)
    await context.bot.send_chat_action(message.chat_id, "typing")
    await _process_turn(fu, uid, START_FREE_PROMPT, hidden=True)


async def start_free_chat(update, context):
    await send_level_choice(update.message)


async def start_topic(message, context, uid, topic_id):
    fu = _FauxUpdate(message)
    if not await check(fu, uid): return
    topic = next((t for t in get_topics() if t["id"] == topic_id), None)
    if not topic:
        await message.reply_text("Bu mavzu topilmadi 😔", reply_markup=menu_keyboard())
        return
    clear_history(uid); clear_mode(uid); clear_targets(uid); lesson_system.pop(uid, None)
    set_mode(uid, "topic")
    await message.reply_text(f"📚 Mavzu: *{topic['title']}*\nBoshlaymiz! Ovoz yuboring yoki yozing.\n/menu — menyuga qaytish", parse_mode="Markdown")
    await context.bot.send_chat_action(message.chat_id, "typing")
    title, level = topic["title"], topic_level(topic["title"])
    # Mavzu ilovadagi darsga bog'langan bo'lsa — so'z va iboralar o'sha darsning HAQIQIY lug'atidan
    lesson = None
    if topic.get("lesson_day"):
        try:
            lesson = await asyncio.to_thread(get_topic_lesson, topic)
        except Exception as e:
            logger.error(f"topic lesson: {e}")
    lesson_system[uid] = _topic_system(topic, lesson)
    fixed = None
    if lesson:
        fixed = pick_daily_targets(
            lesson, get_review_items(uid, title, "word", 2 if target_size(uid) <= 5 else 4),
            get_review_items(uid, title, "phrase", 2 if target_size(uid) <= 5 else 4),
            get_seen_ru(uid, "word", title, 500), get_seen_ru(uid, "phrase", title, 500), target_size(uid), target_size(uid))
        if not (fixed[0] or fixed[1]):
            fixed = None
    else:
        if topic.get("lesson_day"):
            logger.warning(f"[MAVZU] '{title}' ilova darsi ({topic['lesson_day']}-kun) olinmadi — AI so'z tanlaydi")
    await setup_targets(message, uid, title, topic.get("description") or title, level, fixed=fixed)
    await context.bot.send_chat_action(message.chat_id, "typing")
    await _process_turn(fu, uid, START_PROMPT, hidden=True)


def _topic_system(topic, lesson=None):
    """Mavzu suhbati uchun AI ko'rsatmasi. Ilova darsi bo'lsa — darslik so'zlari va grammatikasi bilan."""
    desc = topic.get("description") or topic["title"]
    if lesson:
        lesson = dict(lesson, level=topic_level(topic["title"]).lower())
        return build_daily_prompt(lesson) + (
            f"\n\nSuhbat mavzusi: {desc}. Agar mavzu vaziyat bo'lsa (kafe, do'kon, dorixona va h.k.), "
            "tegishli rolni o'yna (ofitsiant, sotuvchi, farmatsevt) va dialogni shu rolda olib bor.")
    return TOPIC_SYSTEM.format(title=topic["title"], desc=desc) + LEVEL_HINT.get(_level_of(topic["title"]), "")


async def webapp_data(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Mini ilovadan (Profil tugmasi) kelgan tanlov."""
    try:
        data = json.loads(update.effective_message.web_app_data.data)
    except Exception:
        return
    uid = update.effective_user.id
    create_user(uid, update.effective_user.full_name, update.effective_user.username or "")
    if data.get("a") == "free":
        lvl = data.get("l")
        if lvl in ("A1", "B1"):
            await begin_free(update.effective_message, context, uid, lvl)
        else:
            await send_level_choice(update.effective_message)
    elif data.get("a") == "topic":
        try:
            await start_topic(update.effective_message, context, uid, int(data.get("id")))
        except (TypeError, ValueError):
            return


async def menu_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    tid = update.effective_user.id
    create_user(tid, update.effective_user.full_name, update.effective_user.username or "")
    await send_menu(update.message)



# ===== PROMOKOD =====
PROMO_FAIL = {
    "invalid": "❌ Bunday promokod topilmadi. Tekshirib, qayta yozing.",
    "inactive": "❌ Bu promokod hozir faol emas.",
    "expired": "❌ Bu promokodning muddati tugagan.",
    "full": "❌ Bu promokod limiti tugagan.",
    "already": "ℹ️ Siz allaqachon promokoddan foydalangansiz.",
    "blocked": "Sizning kirishingiz cheklangan.",
    "permanent": "ℹ️ Sizda allaqachon doimiy Premium bor, promokod kerak emas 🙂",
}


def gate_keyboard():
    if not trial_enabled():
        return access_keyboard()
    days = gs("trial_days") or "7"
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🎟 Promokodim bor", callback_data="promo:ask")],
        [InlineKeyboardButton(f"🆓 {days} kun bepul boshlash", callback_data="promo:free")],
    ])


async def send_gate(message):
    if trial_enabled():
        days = gs("trial_days") or "7"
        text = gs("gate_text") or f"Promokodingiz bormi, yoki {days} kunlik bepul sinovdan boshlaymizmi? 👇"
    else:
        text = "Premium oling yoki promokodingizni kiriting 👇"
    await message.reply_text(text, reply_markup=gate_keyboard())


async def redeem_and_reply(message, uid, code):
    status, info = redeem_promo(uid, code)
    if status == "ok":
        await message.reply_text(
            f"🎉 Promokod qabul qilindi!\n\n⭐ Premium {info['days']} kunga ochildi (sana: {info['until']} gacha).\n"
            "Cheksiz suhbat, ovozli javoblar va barcha mavzular sizniki.")
        await send_menu(message)
        return
    kb = None
    if status in ("invalid", "inactive", "expired", "full"):
        second = (InlineKeyboardButton("🆓 Bepul davom etish", callback_data="promo:free") if trial_enabled()
                  else InlineKeyboardButton("⭐ Premium olish", url=gs("premium_link") or PREMIUM_LINK))
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("🔁 Qayta kiritish", callback_data="promo:ask")],
            [second],
        ])
    await message.reply_text(PROMO_FAIL.get(status, "Xatolik"), reply_markup=kb)


async def promo_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    tid = update.effective_user.id
    create_user(tid, update.effective_user.full_name, update.effective_user.username or "")
    if context.args:
        await redeem_and_reply(update.message, tid, context.args[0])
        return
    context.user_data["await_promo"] = True
    await update.message.reply_text("🎟 Promokodni yozing 👇")


# ===== /start payload parser =====
async def _start_inner(update: Update, context: ContextTypes.DEFAULT_TYPE):
    tid = update.effective_user.id
    is_new = get_user(tid) is None
    create_user(tid, update.effective_user.full_name, update.effective_user.username or "")
    clear_history(tid)
    clear_mode(tid)
    clear_targets(tid)
    context.user_data.pop("await_promo", None)
    lesson_system.pop(tid, None)

    payload = context.args[0] if context.args else ""
    if payload.startswith("p_") and len(payload) > 2:
        await send_welcome(update)
        await redeem_and_reply(update.message, tid, payload[2:])
        return
    parts = payload.split("_")

    if payload == "premium":
        await send_premium_offer(update.message)
        return

    if len(parts) == 2 and parts[0] == "t":
        try:
            await start_topic(update.message, context, tid, int(parts[1]))
        except ValueError:
            await send_menu(update.message)
        return

    if len(parts) == 2 and parts[0] == "f" and parts[1] in ("A1", "B1"):
        await begin_free(update.message, context, tid, parts[1])
        return

    if len(parts) == 3 and parts[0] in ("d", "ex") and not parts[2].isdigit():
        await send_menu(update.message)
        return

    if len(parts) == 3 and parts[0] in ("d", "ex") and not await check(update, tid):
        return

    if len(parts) == 3 and parts[0] == "d":
        level, day = parts[1], int(parts[2])
        lesson = await asyncio.to_thread(get_lesson_filled, level, day)
        if not lesson:
            await update.message.reply_text("Hozircha bu dars tayyor emas 😔 Birozdan keyin urinib ko'ring.")
            return
        set_mode(tid, "daily", level=level, day=day)
        clear_history(tid)
        lesson_system[tid] = build_daily_prompt(lesson)
        daily_lessons[tid] = lesson
        # Bugungi maqsad: 5 so'z + 5 ibora — shu kunning HAQIQIY lug'atidan (AI o'ylab topmaydi)
        try:
            tkey = daily_topic_key(lesson, level, day)
            fixed = pick_daily_targets(
                lesson,
                get_review_items(tid, tkey, "word", DAILY_SET), get_review_items(tid, tkey, "phrase", DAILY_SET),
                get_seen_ru(tid, "word", tkey, 500), get_seen_ru(tid, "phrase", tkey, 500), DAILY_SET, DAILY_SET)
            if fixed[0] or fixed[1]:
                await setup_targets(update.message, tid, tkey, "", level.upper(), fixed=fixed, tail=False)
            else:
                # Ilovadan lug'at kelmadi (bo'sh kun / ma'lumot saqlanmagan): maqsad baribir bo'lsin — mavzu bo'yicha AI tanlaydi
                logger.warning(f"daily {level} {day}-kun: ilovadan lug'at kelmadi, maqsad mavzu bo'yicha tuziladi")
                await setup_targets(update.message, tid, tkey, lesson.get("topic", ""), level.upper())
        except Exception as e:
            logger.exception(f"daily targets: {e}")
        tpl = gs("daily_start_text") or "Salom! Bugun «{topic}» mavzusida gaplashamiz. Tayyormisiz?"
        text = tpl.replace("{topic}", lesson.get("topic", ""))
        kb = InlineKeyboardMarkup([[InlineKeyboardButton("🚀 Ketdik!", callback_data=f"godaily:{tid}")]])
        await update.message.reply_text(text, reply_markup=kb)
        return

    if len(parts) == 3 and parts[0] == "ex":
        level, week = parts[1], int(parts[2])
        lessons = get_week_lessons(level, week)
        if not lessons:
            await update.message.reply_text("Hozircha bu imtihon tayyor emas 😔 Birozdan keyin urinib ko'ring.")
            return
        set_mode(tid, "exam", level=level, week=week)
        lesson_system[tid] = build_exam_prompt(lessons, level)
        await update.message.reply_text(
            f"📝 {week}-hafta og'zaki imtihoni boshlandi! {get_exam_questions_count(tid)} ta savol beraman. Tayyor bo'lsangiz javob yozing yoki ovoz yuboring."
        )
        try:
            reply = groq_chat(tid, START_PROMPT, lesson_system[tid], hidden=True)
            await send_voice(update, reply)
            await update.message.reply_text(reply)
        except Exception as e:
            logger.error(f"exam start groq: {e}")
            await update.message.reply_text(GENERIC_ERROR_TEXT)
        return

    if is_new:
        await send_welcome(update)
        await send_gate(update.message)
        await update.message.reply_text("👇", reply_markup=bottom_keyboard())
    else:
        await send_menu(update.message)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/start — har qanday xatoda ham foydalanuvchi menyuni ko'radi."""
    try:
        await _start_inner(update, context)
    except Exception as e:
        logger.exception(f"/start xatosi: {e}")
        try:
            await update.message.reply_text("Salom! 👋 Menyuni ochaman 👇")
            await send_menu(update.message)
        except Exception as e2:
            logger.error(f"/start zaxira menyu ham ishlamadi: {e2}")
            try:
                await update.message.reply_text("Salom! 👋 Boshlash uchun /menu yozing.")
            except Exception:
                pass


async def reset(update: Update, context: ContextTypes.DEFAULT_TYPE):
    tid = update.effective_user.id
    clear_history(tid)
    clear_mode(tid)
    clear_targets(tid)
    lesson_system.pop(tid, None)
    await update.message.reply_text("Yangi suhbat boshlandi! 🔄")
    await send_menu(update.message)



# ===== SUHBAT MAQSADI: 5 ta so'z + 5 ta ibora =====
def _parse_json_obj(text):
    text = (text or "").strip()
    i, j = text.find("{"), text.rfind("}")
    if i < 0 or j <= i:
        raise ValueError("JSON topilmadi")
    return json.loads(text[i:j + 1])


def target_size(uid):
    """Bir suhbatdagi maqsad so'z va iboralar soni: Premium — 10 tadan, qolganlar — 5 tadan."""
    u = get_user(uid)
    return 10 if (u and u["status"] == "premium") else 5


def _gen_targets_sync(title, desc, level, need_w=5, need_p=5, avoid=None):
    sys = ("Ты методист русского языка для узбекоязычных учеников. Верни СТРОГО JSON без пояснений вида "
           '{"words":[{"ru":"...","uz":"..."}],"phrases":[{"ru":"...","uz":"..."}]}. '
           f"Ровно {need_w} слов и ровно {need_p} готовых разговорных фраз (по 2–5 слов) по теме разговора. "
           f"Уровень {level}: {'простые, самые частотные' if level == 'A1' else 'более сложные, употребительные'}. "
           "Слова — в начальной форме; фразы — естественные, которые можно сказать в разговоре. "
           "Поле uz — перевод на узбекский (латиница), коротко.")
    usr = f"Тема: {title}. Описание: {desc}"
    if avoid:
        usr += "\nНе используй эти слова и фразы, они уже были: " + "; ".join(avoid[:80])
    raw = _groq_complete([{"role": "system", "content": sys}, {"role": "user", "content": usr}],
                         max_tokens=700 if max(need_w, need_p) <= 5 else 1400)
    data = _parse_json_obj(raw)
    def clean(items):
        out = []
        for it in items[:max(need_w, need_p) + 3]:
            ru = str(it.get("ru", "")).strip(); uz = str(it.get("uz", "")).strip()
            if ru: out.append({"ru": ru, "uz": uz})
        return out
    words, phrases = clean(data.get("words", []))[:need_w], clean(data.get("phrases", []))[:need_p]
    if (need_w and not words) or (need_p and not phrases):
        raise ValueError("maqsadlar yetarli emas")
    return words, phrases


def _targets_suffix(words, phrases):
    return ("\n\nЦЕЛЬ УРОКА: ученик должен употребить в речи эти слова: "
            + ", ".join(w["ru"] for w in words) + "; и эти фразы: " + "; ".join(p["ru"] for p in phrases) + ". "
            "Не перечисляй и не диктуй их. Веди разговор так, чтобы ученик естественно их использовал: "
            "задавай вопросы, на которые эти слова и фразы — удобный ответ. Сам тоже используй их в своих репликах.")


async def setup_targets(message, uid, title, desc, level, fixed=None, tail=True, heading=None):
    """Suhbat boshida so'z va iboralarni tanlaydi (Premium — 10+10, qolganlar — 5+5), foydalanuvchiga ko'rsatadi
    va AI ko'rsatmasiga qo'shadi.
    fixed=(words, phrases, n_review_w, n_review_p) berilsa — AI o'ylab topmaydi (kunlik dars lug'atidan).
    Xato bo'lsa jimgina o'tkazib yuboriladi (suhbat baribir boshlanadi)."""
    clear_targets(uid)
    if fixed:
        words, phrases, nrw, nrp = fixed
        rev_w, rev_p = words[:nrw], phrases[:nrp]
    else:
        # Oldin ishlatilmagan (❌) so'z/iboralar shu mavzuga qaytsin, qolgani yangi bo'lsin
        n = target_size(uid)
        n_rev = 2 if n <= 5 else 4
        rev_w = get_review_items(uid, title, "word", n_rev)
        rev_p = get_review_items(uid, title, "phrase", n_rev)
        avoid = get_seen_ru(uid, "word", title) + get_seen_ru(uid, "phrase", title)
        try:
            new_w, new_p = await asyncio.to_thread(_gen_targets_sync, title, desc, level, n - len(rev_w), n - len(rev_p), avoid)
        except Exception as e:
            logger.error(f"setup_targets: {e}")
            return
        words, phrases = rev_w + new_w, rev_p + new_p
    set_targets(uid, title, level, words, phrases)
    lesson_system[uid] = (lesson_system.get(uid) or FREE_SYSTEM).split("\n\nЦЕЛЬ УРОКА")[0] + _targets_suffix(words, phrases)
    lines = [(heading or "🎯 *Bugungi maqsad:* suhbatda shularni ishlating") + "\n", "📌 *So'zlar*"]
    lines += [f"{i}. {w['ru']} — {w['uz']}" + (" 🔁" if i <= len(rev_w) else "") for i, w in enumerate(words, 1)]
    lines += ["", "💬 *Iboralar*"]
    lines += [f"{i}. {p['ru']} — {p['uz']}" + (" 🔁" if i <= len(rev_p) else "") for i, p in enumerate(phrases, 1)]
    if rev_w or rev_p:
        lines += ["", "🔁 — oldingi safar ishlatilmagan, qayta urinib ko'ring"]
    if tail:
        lines += ["", "Tayyor bo'lsangiz, ovoz yuboring yoki yozing. Tugatish: /finish"]
    else:
        lines += ["", "Suhbat oxirida natijangizni aytaman. Tugatish: /finish"]
    try:
        await message.reply_text("\n".join(lines), parse_mode="Markdown")
    except Exception:
        await message.reply_text("\n".join(lines).replace("*", ""))


def _stem(w):
    """So'zning o'zagi (qo'shimchalarni hisobga olmaslik uchun): 'работать' -> 'рабо'."""
    w = w.lower().replace("ё", "е")
    return w if len(w) <= 4 else w[:max(4, len(w) - 3)]


def _local_judge(user_text, words, phrases):
    """Zaxira tekshiruv (AI ishlamay qolsa): so'z o'zagi uchraganini oddiy qidirish bilan topadi."""
    import re
    toks = re.findall(r"[а-яёa-z]+", user_text.lower().replace("ё", "е"))
    def used(item):
        parts = [x for x in re.findall(r"[а-яёa-z]+", item.lower().replace("ё", "е")) if len(x) > 2] or \
                re.findall(r"[а-яёa-z]+", item.lower().replace("ё", "е"))
        return bool(parts) and all(any(t.startswith(_stem(x)) for t in toks) for x in parts)
    return [used(w["ru"]) for w in words], [used(p["ru"]) for p in phrases]


def _judge_targets_sync(user_text, words, phrases):
    sys = ("Ты проверяешь, использовал ли ученик заданные слова и фразы в своих репликах. "
           "Учитывай изменения формы (падеж, число, время). Ошибки грамматики допустимы, если слово или фраза узнаваемы. "
           'Верни СТРОГО JSON: {"words":[true/false,...],"phrases":[true/false,...]} — по одному значению на каждый пункт, в том же порядке.')
    user_text = user_text[-6000:]   # juda uzun suhbatda so'rov hajmini cheklash
    usr = ("Реплики ученика:\n" + user_text + "\n\nСлова:\n" + "\n".join(f"{i}. {w['ru']}" for i, w in enumerate(words, 1))
           + "\n\nФразы:\n" + "\n".join(f"{i}. {p['ru']}" for i, p in enumerate(phrases, 1)))
    def fit(arr, n):
        arr = [bool(x) for x in (arr or [])][:n]
        return arr + [False] * (n - len(arr))
    # gpt-oss "reasoning" model: avval o'ylaydi, keyin javob yozadi. Avval max_tokens=300 edi —
    # o'ylashga yetmay, javob bo'sh yoki chala JSON qaytardi -> foydalanuvchi "band bo'lib turibman" ko'rardi.
    for attempt in range(2):
        try:
            raw = _groq_complete([{"role": "system", "content": sys}, {"role": "user", "content": usr}], max_tokens=2000)
            data = _parse_json_obj(raw)
            return fit(data.get("words"), len(words)), fit(data.get("phrases"), len(phrases))
        except Exception as e:
            logger.error(f"[FINISH AI XATO] urinish {attempt + 1}: {e}")
    logger.warning("[FINISH ZAXIRA] AI ishlamadi, natija oddiy qidiruv bilan hisoblandi")
    return _local_judge(user_text, words, phrases)


async def finish_session(message, uid):
    """Suhbat oxiri: nechta so'z/ibora ishlatilganini aytadi."""
    t = get_targets(uid)
    if not t:
        return False
    user_msgs = student_msgs(uid, 80)
    _u = get_user(uid)
    if _u and _u["mode"] == "daily" and t.get("turns"):
        user_msgs = user_msgs[-max(1, t["turns"]):]   # faqat joriy to'plam davridagi javoblar
    if not user_msgs:
        await message.reply_text("Siz hali gapirmadingiz. Avval bir-ikki gap yozing yoki ovoz yuboring 🙂")
        return True
    await message.reply_text("📊 Natijani hisoblayapman...")
    try:
        wu, pu = await asyncio.to_thread(_judge_targets_sync, "\n".join(user_msgs), t["words"], t["phrases"])
    except Exception as e:
        logger.error(f"finish_session: {e}")
        await message.reply_text(GENERIC_ERROR_TEXT)
        return True
    nw, np_ = sum(wu), sum(pu)
    lines = [f"🏁 *Suhbat yakuni*\n", f"📌 So'zlar: *{nw}/{len(wu)}*"]
    lines += [f"{'✅' if ok else '❌'} {w['ru']}" for w, ok in zip(t["words"], wu)]
    lines += ["", f"💬 Iboralar: *{np_}/{len(pu)}*"]
    lines += [f"{'✅' if ok else '❌'} {p['ru']}" for p, ok in zip(t["phrases"], pu)]
    total, got = len(wu) + len(pu), nw + np_
    lines += ["", ("🔥 Ajoyib!" if got >= total * 0.8 else "👍 Yaxshi, davom eting!" if got >= total * 0.5 else
                   "💪 Keyingi safar ❌ belgilanganlarni ishlatib ko'ring.")]
    add_target_result(uid, t["topic"], nw, len(wu), np_, len(pu))
    record_items(uid, t["topic"], "word", t["words"], wu)
    record_items(uid, t["topic"], "phrase", t["phrases"], pu)
    clear_targets(uid); clear_history(uid); clear_mode(uid); lesson_system.pop(uid, None); daily_lessons.pop(uid, None)
    lines += ["", "📖 Barcha o'rganganlaringiz: /lugat"]
    kb = InlineKeyboardMarkup([[InlineKeyboardButton("🔁 Yana mashq", callback_data="menu:back")]])
    try:
        await message.reply_text("\n".join(lines), parse_mode="Markdown", reply_markup=kb)
    except Exception:
        await message.reply_text("\n".join(lines).replace("*", ""), reply_markup=kb)
    return True


async def send_learned(message, uid):
    s = get_learned_summary(uid)
    if not s["learned"] and not s["review"]:
        await message.reply_text("📖 Hali o'rganilgan so'z yo'q. Mavzu tanlab gaplashing, suhbat oxirida /finish bosing 🙂")
        return
    def fmt(items, limit=25):
        return [f"• {i['ru']} — {i['uz']}" for i in items[:limit]]
    lines = [f"📖 O'rganganlarim\n", f"✅ O'zlashtirilgan ({len(s['learned'])})"] + (fmt(s["learned"]) or ["—"])
    lines += ["", f"🔁 Takrorlash kerak ({len(s['review'])})"] + (fmt(s["review"]) or ["—"])
    lines += ["", "Takrorlash kerak so'zlar shu mavzuga qaytganingizda yana beriladi."]
    await message.reply_text("\n".join(lines))


async def learned_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await send_learned(update.message, update.effective_user.id)


async def finish_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await finish_session(update.message, update.effective_user.id):
        await end_cmd(update, context)


async def end_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    tid = update.effective_user.id
    hist = get_history(tid)
    if not hist:
        await update.message.reply_text("Suhbat hali boshlanmagan.")
        return
    msgs = " ".join(student_msgs(tid, 80))
    await update.message.reply_text("📊 Tahlil qilyapman...")
    try:
        score = groq_score(msgs)
    except Exception as e:
        logger.error(f"end_cmd score: {e}")
        await update.message.reply_text(GENERIC_ERROR_TEXT)
        return
    clear_history(tid)
    clear_mode(tid)
    clear_targets(tid)
    lesson_system.pop(tid, None)
    await update.message.reply_text(f"*Suhbat yakuni:*\n\n{score}", parse_mode="Markdown")


DAILY_SET = 10            # kunlik darsda bir to'plamdagi so'z va ibora soni
daily_lessons = {}        # tid -> joriy kunlik dars (xotirada; qayta ishga tushsa ilovadan qayta olinadi)


async def _daily_lesson(tid):
    l = daily_lessons.get(tid)
    if l:
        return l
    u = get_user(tid)
    if u and u["mode"] == "daily" and u["cur_level"] and u["cur_day"]:
        l = await asyncio.to_thread(get_lesson_filled, u["cur_level"], u["cur_day"])
        if l:
            daily_lessons[tid] = l
        return l
    return None


async def _next_daily_set(tid, cur):
    """Keyingi 10+10: shu kun lug'atidan hali ko'rilmagan (joriy to'plamni ham hisobga olib). Qolmasa — None."""
    lesson = await _daily_lesson(tid)
    u = get_user(tid)
    if not lesson or not u:
        return None
    key = daily_topic_key(lesson, u["cur_level"], u["cur_day"])
    seen_w = set(get_seen_ru(tid, "word", key, 500)) | {w["ru"] for w in cur["words"]}
    seen_p = set(get_seen_ru(tid, "phrase", key, 500)) | {p["ru"] for p in cur["phrases"]}
    words, phrases, _, _ = pick_daily_targets(lesson, [], [], seen_w, seen_p, DAILY_SET, DAILY_SET)
    words = [w for w in words if w["ru"] not in seen_w]
    phrases = [p for p in phrases if p["ru"] not in seen_p]
    if not words and not phrases:
        return None
    return words, phrases


async def _restore_system(tid, u):
    """Bot qayta ishga tushganda xotiradagi AI ko'rsatmasi yo'qoladi. Bazadagi mode/cur_level/cur_day/cur_week
    va session_targets dan uni qayta quradi (aks holda dars suhbati jimgina oddiy erkin suhbatga aylanardi)."""
    mode = u["mode"] if u else ""
    if not mode:
        return None
    t = get_targets(tid)
    sysp = None
    try:
        if mode == "daily":
            lesson = await _daily_lesson(tid)
            sysp = build_daily_prompt(lesson) if lesson else None
        elif mode == "exam" and u["cur_level"] and u["cur_week"]:
            lessons = await asyncio.to_thread(get_week_lessons, u["cur_level"], u["cur_week"])
            sysp = build_exam_prompt(lessons, u["cur_level"]) if lessons else None
        elif mode == "topic" and t:
            topic = next((x for x in get_topics() if x["title"] == t["topic"]), None)
            if topic:
                lesson = await asyncio.to_thread(get_topic_lesson, topic) if topic.get("lesson_day") else None
                sysp = _topic_system(topic, lesson)
        elif mode == "free":
            sysp = FREE_SYSTEM + LEVEL_HINT.get((t or {}).get("level") or "", "")
    except Exception as e:
        logger.error(f"_restore_system({tid}, {mode}): {e}")
    if not sysp:
        return None
    if t and mode != "exam":
        sysp += _targets_suffix(t["words"], t["phrases"])
    lesson_system[tid] = sysp
    logger.info(f"[TIKLANDI] {tid}: '{mode}' rejimi ko'rsatmasi bazadan qayta qurildi")
    return sysp


async def _process_turn(update, tid, text, hidden=False):
    """Matn yoki ovozdan kelgan xabarni mode (free/daily/exam) ga qarab yuritadi.
    hidden=True — bot o'zi yuborgan buyruq (o'quvchi gapi emas): tarixga yozilmaydi, replika sanalmaydi."""
    u = get_user(tid)
    mode = u["mode"] if u else ""
    sys_prompt = lesson_system.get(tid)
    if sys_prompt is None and mode:
        sys_prompt = await _restore_system(tid, u)
    finished_exam = False

    if mode == "exam":
        step = inc_exam_step(tid)
        if step >= get_exam_questions_count(tid):
            finished_exam = True
            sys_prompt = (sys_prompt or "") + (
                "\n\nBu foydalanuvchining oxirgi javobi edi. Endi yangi savol berma — "
                "barcha javoblarni hisobga olib umumiy X/10 baho va qisqa fikr ber, "
                "imtihon tugaganini ayt."
            )

    try:
        reply = await asyncio.to_thread(groq_chat, tid, text, sys_prompt, hidden)
    except Exception as e:
        logger.error(f"Groq (_process_turn): {e}")
        await update.message.reply_text(GENERIC_ERROR_TEXT)
        return

    bot_replies[tid] = reply

    if finished_exam:
        clear_mode(tid)
        clear_history(tid)
        lesson_system.pop(tid, None)
        await send_voice(update, reply)
        await update.message.reply_text(f"🏁 {reply}")
        return

    rows = [[
        InlineKeyboardButton("📝 Matnni ko'rish", callback_data=f"txt:{tid}"),
        InlineKeyboardButton("✅ Xatolar", callback_data=f"err:{tid}")
    ]]
    if mode in ("free", "topic", "daily") and get_targets(tid):
        n = get_targets(tid)["turns"] if hidden else inc_target_turn(tid)
        ready, more = False, None
        if mode == "daily":
            # Maqsadning 80% i ishlatilgan (yoki suhbat uzayib ketgan) bo'lsa — "Davom etish" taklif qilinadi
            cur = get_targets(tid)
            um = student_msgs(tid, 80)[-n:] if n else []
            wu, pu = _local_judge(" ".join(um), cur["words"], cur["phrases"])
            tot, got = len(wu) + len(pu), sum(wu) + sum(pu)
            ready = bool(tot) and (got >= tot * 0.8 or n >= 8)
            if ready:
                more = await _next_daily_set(tid, cur)
        if n >= (4 if mode == "daily" else 3) or ready:
            rows.append([InlineKeyboardButton("🏁 Yakunlash va natija", callback_data="fin:1")])
        if more:
            rows.append([InlineKeyboardButton(f"➡️ Davom etish (keyingi {DAILY_SET}+{DAILY_SET})", callback_data="cont:1")])
    kb = InlineKeyboardMarkup(rows)
    ok = await send_voice(update, reply, reply_markup=kb)
    if not ok:
        # Ovoz yuborilmadi (Yandex bilan muammo) — foydalanuvchi "jim qolib" ketmasin,
        # javobni to'g'ridan-to'g'ri ko'rinadigan matn qilib yuboramiz.
        await update.message.reply_text(reply + TTS_ERROR_NOTE, reply_markup=kb, parse_mode="Markdown")


async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    tid = update.effective_user.id
    _t = (update.message.text or "").strip()
    if context.user_data.get("await_promo"):
        context.user_data.pop("await_promo", None)
        if _t not in (BTN_TOPICS, BTN_FREE, BTN_HELP, BTN_LEARNED, BTN_PROFILE):
            await redeem_and_reply(update.message, tid, _t)
            return
    if _t == BTN_TOPICS:
        await send_topics_list(update.message); return
    if _t == BTN_FREE:
        await start_free_chat(update, context); return
    if _t == BTN_LEARNED:
        await send_learned(update.message, tid); return
    if _t == BTN_HELP:
        await update.message.reply_text(HELP_TEXT, parse_mode="Markdown"); return
    if not await check(update, tid): return
    inc_msg(tid)
    streak = update_streak(tid)
    last_texts[tid] = update.message.text
    await context.bot.send_chat_action(update.effective_chat.id, "typing")
    sm = get_streak_msg(streak)
    if sm: await update.message.reply_text(f"🔥 {sm}")
    await _process_turn(update, tid, update.message.text)


async def handle_voice(update: Update, context: ContextTypes.DEFAULT_TYPE):
    tid = update.effective_user.id
    if not await check(update, tid): return
    inc_msg(tid)
    streak = update_streak(tid)
    await context.bot.send_chat_action(update.effective_chat.id, "typing")
    try:
        vf = await update.message.voice.get_file()
        vb = await vf.download_as_bytearray()
        tr = groq.audio.transcriptions.create(file=("v.ogg", bytes(vb)), model="whisper-large-v3", language="ru")
        text = tr.text
    except Exception as e:
        logger.error(f"Whisper: {e}")
        await update.message.reply_text("Ovozni tanib bo'lmadi. Birozdan keyin qayta urinib ko'ring.")
        return
    last_texts[tid] = text
    await update.message.reply_text(f"🎤 {text}")
    sm = get_streak_msg(streak)
    if sm: await update.message.reply_text(f"🔥 {sm}")
    await _process_turn(update, tid, text)


async def handle_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    uid = update.effective_user.id
    d = q.data

    if d.startswith("txt:"):
        r = bot_replies.get(uid)
        if r: await q.message.reply_text(f"🤖 {r}")
    elif d.startswith("err:"):
        t = last_texts.get(uid)
        if not t: return
        await q.message.reply_text("🔍 Tekshiryapman...")
        try:
            await q.message.reply_text(groq_correct(t))
        except Exception as e:
            logger.error(f"groq_correct callback: {e}")
            await q.message.reply_text(GENERIC_ERROR_TEXT)
    elif d.startswith("score:"):
        t = last_texts.get(uid)
        if not t: return
        await q.message.reply_text("🎯 Baholayman...")
        try:
            await q.message.reply_text(groq_score(t))
        except Exception as e:
            logger.error(f"groq_score callback: {e}")
            await q.message.reply_text(GENERIC_ERROR_TEXT)
    elif d.startswith("promo:"):
        act = d.split(":", 1)[1]
        if act == "ask":
            context.user_data["await_promo"] = True
            await q.message.reply_text("🎟 Promokodni yozing 👇")
        else:
            await send_menu(q.message)
    elif d.startswith("cont:"):
        t = get_targets(uid)
        u = get_user(uid)
        if not t or not u or u["mode"] != "daily":
            await q.message.reply_text("Faol suhbat yo'q. /menu")
            return
        nxt = await _next_daily_set(uid, t)
        if not nxt:
            await q.message.reply_text("Bugungi lug'at tugadi 🎉 Natijani ko'rish uchun «🏁 Yakunlash» ni bosing.")
            return
        um = "\n".join(student_msgs(uid, 80)[-max(1, t["turns"]):])
        await q.message.reply_text("📊 Natijani hisoblayapman...")
        try:
            wu, pu = await asyncio.to_thread(_judge_targets_sync, um, t["words"], t["phrases"])
        except Exception as e:
            logger.error(f"cont judge: {e}")
            wu, pu = _local_judge(um, t["words"], t["phrases"])
        add_target_result(uid, t["topic"], sum(wu), len(wu), sum(pu), len(pu))
        record_items(uid, t["topic"], "word", t["words"], wu)
        record_items(uid, t["topic"], "phrase", t["phrases"], pu)
        await q.message.reply_text(f"✅ Shu to'plam: so'zlar {sum(wu)}/{len(wu)}, iboralar {sum(pu)}/{len(pu)}")
        await setup_targets(q.message, uid, t["topic"], "", t["level"], fixed=(nxt[0], nxt[1], 0, 0), tail=False,
                            heading="➡️ *Keyingi to'plam:* shularni ishlating")
        await context.bot.send_chat_action(q.message.chat_id, "typing")
        await _process_turn(_FauxUpdate(q.message), uid, CONTINUE_PROMPT, hidden=True)
    elif d.startswith("fin:"):
        if not await finish_session(q.message, uid):
            await q.message.reply_text("Faol suhbat yo'q. /menu")
    elif d.startswith("menu:"):
        action = d.split(":", 1)[1]
        if action.startswith("topics"):
            parts = action.split(":")
            await send_topics_list(q.message, parts[1] if len(parts) > 1 else None)
        elif action == "back":
            await send_menu(q.message)
        elif action.startswith("free"):
            parts = action.split(":")
            if len(parts) > 1 and parts[1] in ("A1", "B1"):
                await begin_free(q.message, context, uid, parts[1])
            else:
                await send_level_choice(q.message)
    elif d.startswith("topic:"):
        try:
            tid_topic = int(d.split(":", 1)[1])
        except ValueError:
            return
        await start_topic(q.message, context, uid, tid_topic)
    elif d.startswith("godaily:"):
        if lesson_system.get(uid) is None and await _restore_system(uid, get_user(uid)) is None:
            await q.message.reply_text("Sessiya eskirgan, iltimos ilovadan qayta kiring.")
            return
        await context.bot.send_chat_action(q.message.chat_id, "typing")
        await _process_turn(_FauxUpdate(q.message), uid, START_PROMPT, hidden=True)
    elif d.startswith("help:"):
        await q.message.reply_text(
            "💡 *Yordam:*\n\n🎤 Ovoz yuboring\n✍️ Matn yozing\n"
            "📖 Tushuntir — xatolar\n🎯 Baho — daraja\n"
            "/end — suhbat yakuni\n/reset — yangi suhbat",
            parse_mode="Markdown"
        )


async def on_error(update, context):
    """Kutilmagan xatolar logda ko'rinadi; foydalanuvchi 'jim' qolmaydi (sababi ko'rsatilmaydi)."""
    logger.error(f"Handler xatosi: {context.error}", exc_info=context.error)
    try:
        if isinstance(update, Update) and update.effective_message:
            await update.effective_message.reply_text("⚠️ Kichik xatolik bo'ldi. Qayta urinib ko'ring yoki /menu yozing.")
    except Exception:
        pass


# ===== SO'ROVNOMA =====
async def send_survey_question(bot, tid, survey, q):
    """Bitta savolni Telegram poll (anonim emas) qilib yuboradi va poll_id ni eslab qoladi."""
    total = len(survey["questions"])
    idx = next((i for i, x in enumerate(survey["questions"]) if x["id"] == q["id"]), 0)
    prefix = f"{idx + 1}/{total} · "
    text = q["text"] if len(prefix + q["text"]) > SV.Q_MAX else prefix + q["text"]
    msg = await bot.send_poll(chat_id=tid, question=text, options=q["options"], is_anonymous=False,
                              allows_multiple_answers=bool(q.get("multi")))
    await asyncio.to_thread(SV.remember_poll, msg.poll.id, survey["id"], q["id"], tid)


async def survey_join_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Taklif xabaridagi «Qatnashaman» tugmasi: faqat shu bosilganda 1-savol boradi."""
    q = update.callback_query
    uid = q.from_user.id
    try:
        sid = int(q.data.split(":", 1)[1])
    except (ValueError, IndexError):
        await q.answer(); return
    st, ques = await asyncio.to_thread(SV.join, sid, uid)
    if st == "ok":
        await q.answer("Rahmat! 1-savol pastda 👇")
        try:
            await q.edit_message_reply_markup(reply_markup=None)
        except Exception:
            pass
        await send_survey_question(context.bot, uid, SV.get_survey(sid), ques)
    elif st == "already":
        await q.answer("Siz allaqachon qatnashyapsiz — savolga javob bering 👇")
        if ques:
            await send_survey_question(context.bot, uid, SV.get_survey(sid), ques)
    elif st == "done":
        await q.answer("Siz bu so'rovnomani tugatgansiz. Rahmat!", show_alert=True)
    else:
        await q.answer("Bu so'rovnoma yakunlangan.", show_alert=True)


async def survey_poll_answer(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Poll javobi: saqlanadi, keyin KEYINGI savol yuboriladi (oldingisiga javobsiz keyingisi bormaydi)."""
    pa = update.poll_answer
    if not pa or not pa.user:
        return
    tid = pa.user.id
    s, nxt, done = await asyncio.to_thread(SV.record_answer, pa.poll_id, tid, list(pa.option_ids or []))
    if not s:
        return
    if nxt:
        await send_survey_question(context.bot, tid, s, nxt)
    elif done:
        reward = await asyncio.to_thread(SV.take_reward, s["id"], tid)
        text = (s.get("thanks_text") or "Rahmat! Javoblaringiz qabul qilindi.").strip()
        if reward and reward != "permanent":
            text += f"\n\n🎁 Premium {reward} gacha ochildi."
        await context.bot.send_message(chat_id=tid, text=text)


def build_app():
    app = Application.builder().token(TOKEN).build()
    app.add_error_handler(on_error)
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("reset", reset))
    app.add_handler(CommandHandler("menu", menu_cmd))
    app.add_handler(CommandHandler("end", end_cmd))
    app.add_handler(CommandHandler("finish", finish_cmd))
    app.add_handler(CommandHandler("lugat", learned_cmd))
    app.add_handler(CommandHandler("promo", promo_cmd))
    app.add_handler(MessageHandler(filters.StatusUpdate.WEB_APP_DATA, webapp_data))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))
    app.add_handler(MessageHandler(filters.VOICE, handle_voice))
    app.add_handler(CallbackQueryHandler(survey_join_cb, pattern=r"^sv:"))
    app.add_handler(CallbackQueryHandler(handle_callback))
    app.add_handler(PollAnswerHandler(survey_poll_answer))
    return app
