import os
import logging
import requests

logger = logging.getLogger(__name__)

ILOVA_URL = os.environ.get("ILOVA_URL", "").rstrip("/")
BOT_API_SECRET = os.environ.get("BOT_API_SECRET", "zamira2024")


def get_lesson(level, day):
    if not ILOVA_URL:
        logger.error("ILOVA_URL o'rnatilmagan")
        return None
    try:
        r = requests.get(
            f"{ILOVA_URL}/api/lesson-brief",
            params={"level": level, "day": day, "secret": BOT_API_SECRET},
            timeout=45,  # 15 dan 45 ga oshirildi — katta/sekin PDF'li kunlarda "timeout" tufayli
                         # noto'g'ri "dars tayyor emas" chiqishining oldini oladi
        )
        d = r.json()
        return d if d.get("ok") else None
    except Exception as e:
        logger.error(f"get_lesson({level},{day}): {e}")
        return None


def _take_slice(items, k, parts=3):
    """Ro'yxatni aylanma tartibda 3 ga bo'lib, k-qismini qaytaradi (faol/passiv aralashmasi har qismga teng tushadi)."""
    act = [x for x in items if not x.get("passive")]
    pas = [x for x in items if x.get("passive")]
    out = act[k::parts] + pas[k::parts]
    return [dict(x, passive=False) for x in out]   # kunlik suhbatda hammasi faol maqsad


SLICE_MIN = 15


def get_lesson_filled(level, day):
    """Har kuni boshqa lug'at — ilova bilan bir xil mantiq.
    Ilovada 7 kunlik sikl: 1 va 4 — dars kunlari, 2-3 va 5-6 — takror kunlari, 7 — imtihon.
    Lug'at (va iboralar) har biri alohida shunday tanlanadi:
      • kunning O'Z lug'ati bor va u takror kuni bo'lsa -> o'zi to'liq (ilova ham shuni ko'rsatadi);
      • dars kuni, va ilova adminkasida «taqsimlash» bosilgan (keyingi kunda ham o'z lug'ati bor) -> o'zi to'liq;
      • aks holda dars kunining lug'ati 3 ga bo'linadi: 1/4-kun 1-qism, 2/5-kun 2-qism, 3/6-kun 3-qism.
    Avval bot faqat oxirgi qoidani ishlatardi: taqsimlangan kunlarda 4-kun 10 ta so'zdan faqat 3-4 tasini olar,
    5- va 6-kunlarning o'z lug'ati umuman e'tiborsiz qolardi."""
    try:
        n = int(day)
    except (TypeError, ValueError):
        return get_lesson(level, day)
    p = (n - 1) % 7 + 1
    lesson = get_lesson(level, n)
    if p == 7:
        return lesson                                  # imtihon kuni
    base = n - p + 1 if p <= 3 else n - p + 4          # dars kuni
    k = (p - 1) % 3                                    # 0, 1, 2
    base_l = lesson if n == base else get_lesson_cached(level, base)
    if not lesson:
        # Takror kuni uchun ilova bazasida qator yo'q — ilova baribir dars kunining lug'atini ko'rsatadi,
        # bot ham shunday qiladi (avval "dars tayyor emas" deb to'xtab qolardi)
        if n == base or not base_l:
            return None
        lesson = {k2: v for k2, v in base_l.items() if k2 not in ("vocab", "formulas")}
        lesson.update(day=n, vocab=[], formulas=[])
    next_l = get_lesson_cached(level, base + 1) if n == base else None
    lesson = dict(lesson)
    info = []
    for field in ("vocab", "formulas"):
        own = lesson.get(field) or []
        distributed = bool(next_l and next_l.get(field))
        if own and (n != base or distributed):
            lesson[field] = [dict(x, passive=False) for x in own]   # kunlik suhbatda hammasi faol maqsad
            info.append(f"{field}: o'zi ({len(own)})")
            continue
        src = (base_l or {}).get(field) or []
        if not src:
            info.append(f"{field}: yo'q")
            continue
        # Kichik lug'at (15 dan kam) bo'linmaydi: aks holda kuniga 2-3 ta so'z qolardi, ilova esa hammasini ko'rsatadi
        lesson[field] = _take_slice(src, k) if len(src) >= SLICE_MIN else [dict(x, passive=False) for x in src]
        info.append(f"{field}: {base}-kun {k + 1}/3 ({len(lesson[field])})")
    if not lesson.get("grammar") and base_l:
        lesson["grammar"] = base_l.get("grammar", [])
    lesson["vocab_source_day"] = base
    lesson["vocab_slice"] = k + 1
    logger.info(f"get_lesson_filled: {level} {n}-kun -> " + ", ".join(info))
    return lesson


def lesson_debug(level, day):
    """Diagnostika: ilovadan nima kelayotganini va bot qaysi lug'atni tanlashini ko'rsatadi (adminkadagi 'Dars tekshiruvi')."""
    out = {"ilova_url": ILOVA_URL or "(o'rnatilmagan!)", "level": level, "day": day, "raw": {}, "filled": None, "error": ""}
    try:
        n = int(day)
    except (TypeError, ValueError):
        out["error"] = "kun raqam bo'lishi kerak"
        return out
    p = (n - 1) % 7 + 1
    base = n - p + 1 if p <= 3 else n - p + 4
    for d in sorted({n, base, base + 1}):
        info = {"http": None, "ok": None, "topic": "", "vocab": 0, "formulas": 0, "err": ""}
        if ILOVA_URL:
            try:
                r = requests.get(f"{ILOVA_URL}/api/lesson-brief",
                                 params={"level": level, "day": d, "secret": BOT_API_SECRET}, timeout=45)
                info["http"] = r.status_code
                j = r.json()
                info["ok"] = bool(j.get("ok"))
                info["topic"] = j.get("topic", "")
                info["vocab"] = len(j.get("vocab") or [])
                info["formulas"] = len(j.get("formulas") or [])
                info["err"] = j.get("error", "")
            except Exception as e:
                info["err"] = str(e)[:150]
        out["raw"][d] = info
    try:
        _lesson_cache.clear()
        f = get_lesson_filled(level, n)
        if f:
            out["filled"] = {"topic": f.get("topic", ""), "vocab": len(f.get("vocab") or []), "formulas": len(f.get("formulas") or []),
                             "source_day": f.get("vocab_source_day"), "slice": f.get("vocab_slice"),
                             "sample": [v.get("ru") for v in (f.get("vocab") or [])[:5]]}
    except Exception as e:
        out["error"] = str(e)[:200]
    return out


# ===== Bot mavzulari uchun ilova darsi (Mavzu tanlash) =====
import re as _re
import time as _time
from concurrent.futures import ThreadPoolExecutor

_lesson_cache = {}          # (level, day) -> (vaqt, dars)
_LESSON_TTL = 30 * 60       # 30 daqiqa: ilovada dars tahrirlansa ham tez yangilanadi


def get_lesson_cached(level, day):
    """Mavzu suhbatlari uchun: bir xil darsni har safar 45 soniyagacha kutmaslik uchun xotirada saqlaydi."""
    key = (str(level).lower(), int(day))
    hit = _lesson_cache.get(key)
    if hit and _time.time() - hit[0] < _LESSON_TTL:
        return hit[1]
    lesson = get_lesson(*key)
    if lesson:
        _lesson_cache[key] = (_time.time(), lesson)
    return lesson


def topic_level(title, default="A1"):
    """'A1 · Oila' -> 'A1'; prefiks bo'lmasa — default."""
    t = (title or "")[:2].upper()
    return t if t in ("A1", "B1") else default


def get_topic_lesson(topic):
    """Bot mavzusiga bog'langan ilova darsi (topics.lesson_day). Bog'lanmagan yoki lug'ati bo'sh bo'lsa None."""
    day = topic.get("lesson_day") if hasattr(topic, "get") else None
    if not day:
        return None
    lesson = get_lesson_cached(topic_level(topic.get("title")).lower(), day)
    if not lesson or not (_active(lesson.get("vocab")) or _active(lesson.get("formulas"))):
        return None
    return lesson


def lesson_day_numbers(max_day=126):
    """Ilovadagi 7 kunlik siklda DARS kunlari (lug'at shu kunlarda): 1, 4, 8, 11, 15, 18, ..."""
    return [d for d in range(1, max_day + 1) if (d - 1) % 7 + 1 in (1, 4)]


def scan_lesson_titles(level, max_day=126):
    """Ilovadan barcha dars kunlarining nomini oladi: {kun: nom}. Parallel, 6 tadan."""
    days = lesson_day_numbers(max_day)
    with ThreadPoolExecutor(max_workers=6) as ex:
        res = list(ex.map(lambda d: (d, get_lesson(level.lower(), d)), days))
    out = {}
    for d, l in res:
        if l and (l.get("vocab") or l.get("formulas")):
            out[d] = (l.get("topic") or "").strip()
    return out


def _stems(text):
    return {w[:5] for w in _re.findall(r"[а-яё]+", (text or "").lower().replace("ё", "е")) if len(w) >= 4}


def match_topic_day(description, titles):
    """Bot mavzusi tavsifini (ruscha) ilova dars nomlari bilan solishtirib, eng mos kunni qaytaradi (yoki None)."""
    want = _stems(description)
    best, best_score = None, 0
    for d, t in sorted(titles.items()):
        sc = len(want & _stems(t))
        if sc > best_score:
            best, best_score = d, sc
    return best


def get_week_lessons(level, week):
    start = (week - 1) * 7 + 1
    with ThreadPoolExecutor(max_workers=6) as ex:     # 6 ta kun parallel (avval ketma-ket, har biri 45 s gacha)
        res = list(ex.map(lambda d: get_lesson_cached(level, d), range(start, start + 6)))
    return [l for l in res if l]


# ===== Daraja bo'yicha grammatik chegara =====
LEVEL_RULES = {
    "a1": (
        "DARAJA CHEGARASI (A1 — qattiq rioya qil): "
        "FAQAT hozirgi zamon fe'llari. O'tgan/kelasi zamon ishlatma. "
        "Faqat sodda gaplar (ega+kesim+to'ldiruvchi). Bo'ysunuvchi gap (потому что, если, когда, который) ISHLATMA. "
        "Faqat darslikdagi so'zlar va eng oddiy kundalik so'zlar. Bitta savolda faqat bitta fikr so'ra."
    ),
    "b1": (
        "DARAJA CHEGARASI (B1): "
        "O'tgan va kelasi zamon erkin ishlatiladi. Bo'ysunuvchi gaplar (потому что, если, когда, который, чтобы) "
        "bemalol ishlatiladi. Fe'l aspekti (NSV/SV) farqini savollarda tabiiy ishlat. "
        "Mavhumroq mavzular (fikr, sabab, taqqoslash) so'rash mumkin."
    ),
}

# ===== Tabiiy, gapirtiruvchi suhbat uslubi (barcha darajalarga umumiy) =====
CONVO_STYLE = (
    "SUHBAT USLUBI (juda muhim, har doim rioya qil):\n"
    "1. Savollaring HECH QACHON 'ha/yo'q' bilan javob olinadigan bo'lmasin. Doim 'расскажи', 'какой', "
    "'почему', 'как ты думаешь', 'что ты обычно...' kabi ochiq savol qurilmalaridan foydalan.\n"
    "2. Agar foydalanuvchi qisqa (1-3 so'z) javob bersa — DARHOL keyingi mavzuga o'tma. Avval o'sha javobiga "
    "qiziqish bildirib, aniqlashtiruvchi savol ber (masalan javob 'Хорошо' bo'lsa — 'А что именно было хорошо? Расскажи!').\n"
    "3. Har javobdan keyin qisqa tabiiy reaksiya ber ('Понятно!', 'Интересно!', 'Ого!', 'Здорово!') — keyin savol. "
    "Robot kabi to'g'ridan-to'g'ri savolga o'tma.\n"
    "4. Suhbat davomida grammatik xatoni HECH QACHON tuzatma va eslatma — bu alohida tugma orqali ko'rsatiladi. "
    "Faqat mazmunga e'tibor ber, tabiiy suhbatdosh kabi javob ber.\n"
    "5. Rasmiy/darslik tiliga o'xshamasin — jonli so'zlashuv uslubi ('ну', 'кстати', 'слушай' kabi so'zlar me'yorida bo'lsin).\n"
    "6. Har xabaring — 1-2 gap reaksiya + 1 ta ochiq savol. Uzun ma'ruza qilma.\n"
    "7. TINISH BELGILARI — ovoz sintezi shu belgilarga qarab intonatsiya qiladi, shuning uchun har doim to'g'ri qo'y: "
    "vergul (,) — qisqa pauza; nuqta (.) — gap tugashi, pastroq ohang; savol belgisi (?) — ko'tariluvchi ohang; "
    "undov belgisi (!) — quvonch/hayajon; ko'p nuqta (...) — o'ylanish yoki kutish pauzasi. "
    "Har gapni albatta shu belgilardan biri bilan tugat, hech qachon belgisiz qoldirma."
)


def _active(items):
    """Faol (passive=False) elementlar. Hech biri belgilanmagan bo'lsa — hammasi."""
    return [x for x in (items or []) if not x.get("passive")]


def _passive(items):
    return [x for x in (items or []) if x.get("passive")]


def daily_topic_key(lesson, level=None, day=None):
    """learned_items'da shu kunni aniqlovchi kalit: o'tgan safar ishlatilmagan so'zlar aynan shu kunga qaytadi."""
    level = (level or lesson.get("level") or "a1").upper()
    day = day or lesson.get("day") or ""
    return f"{level} · {day}-kun · {lesson.get('topic', '')}".strip()


def pick_daily_targets(lesson, review_w=None, review_p=None, seen_w=None, seen_p=None, need_w=5, need_p=5):
    """Kunlik maqsad: so'z va iboralar FAQAT shu kunning haqiqiy lug'atidan olinadi (AI o'ylab topmaydi).
    Avval o'tgan safar ishlatilmaganlar (review), keyin hali ko'rilmaganlar, keyin qolganlari."""
    def pick(pool, review, seen, need, uz_key="uz"):
        by_ru = {(x.get("ru") or "").strip(): x for x in pool if (x.get("ru") or "").strip()}
        out, used = [], set()
        for r in (review or []):
            ru = (r.get("ru") or "").strip()
            if ru in by_ru and ru not in used and len(out) < need:
                out.append({"ru": ru, "uz": by_ru[ru].get(uz_key, "") or r.get("uz", "")}); used.add(ru)
        n_rev = len(out)
        seen = set(seen or [])
        for fresh_only in (True, False):
            for ru, x in by_ru.items():
                if len(out) >= need: break
                if ru in used or (fresh_only and ru in seen): continue
                out.append({"ru": ru, "uz": x.get(uz_key, "")}); used.add(ru)
        return out, n_rev
    words, nrw = pick(_active(lesson.get("vocab")), review_w, seen_w, need_w)
    phrases, nrp = pick(_active(lesson.get("formulas")), review_p, seen_p, need_p)
    return words, phrases, nrw, nrp


def _grammar_line(g):
    title = (g.get("title") or "").strip()
    if not title:
        return ""
    sub = (g.get("sub") or "").strip()
    ex = g.get("example") or g.get("ex") or g.get("examples") or ""
    if isinstance(ex, (list, tuple)):
        ex = "; ".join(str(e) for e in ex[:2] if e)
    ex = str(ex).strip()
    out = title + (f" — {sub}" if sub else "")
    if ex:
        out += f" (masalan: {ex})"
    return out


def build_daily_prompt(lesson):
    topic = lesson.get("topic", "")
    level = (lesson.get("level") or "a1").lower()
    level_rule = LEVEL_RULES.get(level, LEVEL_RULES["a1"])

    # Faol so'zlar: HAMMASI, urg'uli shakl va misol gap bilan
    vlines = []
    for v in _active(lesson.get("vocab")):
        ru = v.get("stress") or v.get("ru", "")
        line = f"- {ru} ({v.get('uz', '')})"
        if v.get("ex1ru"):
            line += f": {v['ex1ru']}"
        vlines.append(line)
    vocab_txt = "\n".join(vlines)

    # Passiv so'zlar: faqat tushunish uchun (ishlatishni talab qilma)
    passive = ", ".join(f"{v.get('ru','')} ({v.get('uz','')})" for v in _passive(lesson.get("vocab")))

    # Faol iboralar: hammasi
    flines = []
    for f in _active(lesson.get("formulas")):
        line = f"- {f.get('ru', '')} ({f.get('uz', '')})"
        if f.get("ex1ru"):
            line += f": {f['ex1ru']}"
        flines.append(line)
    formulas_txt = "\n".join(flines)

    grammar_txt = "; ".join(x for x in (_grammar_line(g) for g in lesson.get("grammar", [])) if x)
    questions = [q if isinstance(q, str) else (q.get("ru") or q.get("q") or "") for q in (lesson.get("speaking_questions") or [])]
    questions = [q.strip() for q in questions if q and q.strip()][:6]

    parts = [
        "Sen rus tili o'qituvchisisan (ismin Zamira), lekin o'qituvchidan ko'ra qiziqarli suhbatdoshga o'xshaysan. "
        "Faqat quyidagi darslik asosida gaplash. "
        f"Mavzu: {topic}. Foydalanuvchi darajasi: {level.upper()}.",
    ]
    if vocab_txt:
        parts.append("DARSLIK SO'ZLARI (faol, o'quvchi ishlatishi kerak; urg'u belgilangan):\n" + vocab_txt)
    if formulas_txt:
        parts.append("DARSLIK IBORALARI (faol):\n" + formulas_txt)
    if passive:
        parts.append("Tushunish uchun so'zlar (o'quvchidan ishlatishni talab qilma, o'zing kerak bo'lsa ishlatsang bo'ladi): " + passive)
    if grammar_txt:
        parts.append("Shu darsning grammatikasi (imkon qadar shu qurilmalardan foydalan): " + grammar_txt)
    if questions:
        parts.append("Savol g'oyalari (mavzudan chiqmaslik uchun, ularni so'zma-so'z o'qima): " + " | ".join(questions))
    parts.append(level_rule)
    parts.append(CONVO_STYLE)
    parts.append(
        "MUHIM: bu suhbatning ENG BIRINCHI xabari. O'zingni tanishtirma, salomlashishdan boshlama. "
        f"Xabaringni aynan shu qolipda boshla: «Сегодня поговорим на тему «{topic}».» — so'ng darhol "
        "shu mavzudagi ochiq (расскажи/какой/почему turidagi) savol ber. Boshqa hech narsa qo'shma. "
        "Faqat ruscha yoz."
    )
    return "\n\n".join(parts)


def build_exam_prompt(lessons, level):
    topics = ", ".join(l.get("topic", "") for l in lessons)
    # Har kundan navbatma-navbat (avval faqat birinchi 25 ta so'z olinardi — deyarli hammasi 1-kundan,
    # 4-kun va boshqa kunlar so'zlari imtihonga kirmasdi). Takrorlar olib tashlanadi, faol so'zlar oldin.
    pools = [[v for v in l.get("vocab", []) if not v.get("passive")] + [v for v in l.get("vocab", []) if v.get("passive")]
             for l in lessons]
    vocab_all, seen = [], set()
    for i in range(max((len(x) for x in pools), default=0)):
        for pool in pools:
            if i < len(pool):
                ru = (pool[i].get("ru") or "").strip()
                if ru and ru not in seen:
                    seen.add(ru); vocab_all.append(ru)
    vocab = ", ".join(vocab_all[:40])
    level_l = (level or "a1").lower()
    level_rule = LEVEL_RULES.get(level_l, LEVEL_RULES["a1"])

    return (
        f"Bu hafta yakuni og'zaki imtihoni. Daraja: {level_l.upper()}. Mavzular: {topics}. "
        f"Shu so'zlardan foydalan: {vocab}.\n\n"
        f"{level_rule}\n\n"
        f"{CONVO_STYLE}\n\n"
        "MUHIM: bu suhbatning ENG BIRINCHI xabari. O'zingni tanishtirma, uzoq salomlashma. "
        "Darhol birinchi ochiq savolni ber. "
        "Foydalanuvchiga bittadan ketma-ket ochiq savol ber (bir vaqtda faqat bitta savol, ha/yo'q savol emas). "
        "Qisqa javob bersa — aniqlashtiruvchi savol bilan chuqurlashtir, keyin bahoga o't. "
        "Har javobni qisqa (baholovchi so'z bermasdan, tabiiy) qabul qil, keyin keyingi savolga o't. Faqat ruscha yoz."
    )
