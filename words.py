"""Mini ilova: «Lug'atlarim» va «So'zlarni takrorlash».

Manba — learned_items: suhbat oxirida (/finish yoki «Davom etish») bot bergan maqsad so'z/iboralar yoziladi.
Lug'atga faqat o'quvchi kamida bir marta ISHLATGANLARI kiradi (used_count > 0).

Takrorlash — oddiy Leitner tizimi:
  to'g'ri javob -> keyingi «quti» (1, 3, 7, 14, 30 kundan keyin qaytadi)
  xato          -> 1-quti (ertaga qaytadi)
Yangi ishlatilgan so'z ertasiga birinchi marta so'raladi.
"""
import random
import re
from datetime import date, timedelta

from database import db, _add_col

INTERVALS = [1, 3, 7, 14, 30]


def init_words(c):
    _add_col(c, "learned_items", "box", "INTEGER DEFAULT 0")
    _add_col(c, "learned_items", "due", "TEXT")
    _add_col(c, "learned_items", "correct", "INTEGER DEFAULT 0")
    _add_col(c, "learned_items", "wrong", "INTEGER DEFAULT 0")
    _add_col(c, "learned_items", "first_used", "TEXT")
    _add_col(c, "learned_items", "stress", "TEXT")
    # Lug'atlarim'dagi mavzu: so'z BIRINCHI ishlatilgan mavzu (topic esa bot uchun oxirgi ko'rilgan mavzu bo'lib qoladi)
    _add_col(c, "learned_items", "first_topic", "TEXT")
    c.execute("CREATE INDEX IF NOT EXISTS idx_learned_due ON learned_items (telegram_id, due)")
    # Eski yozuvlar: ishlatilganlarga «ertaga» muddati
    c.execute("UPDATE learned_items SET due=date(last_seen, '+1 day'), first_used=COALESCE(first_used, date(last_seen)) "
              "WHERE used_count > 0 AND due IS NULL")
    c.execute("UPDATE learned_items SET first_topic=topic WHERE used_count > 0 AND first_topic IS NULL")


def on_used(c, item_id):
    """record_items so'z ishlatilganda chaqiradi: birinchi marta bo'lsa — ertaga takrorlashga qo'yadi."""
    today = date.today()
    c.execute("UPDATE learned_items SET first_used=COALESCE(first_used, ?), first_topic=COALESCE(first_topic, topic), "
              "due=COALESCE(due, ?) WHERE id=?", (str(today), str(today + timedelta(days=1)), item_id))


def topic_info(topic):
    """'A1 · Oila' -> ('Oila', 'A1'); 'A1 · 4-kun · Семья' -> ('Семья', 'Kunlik dars · 4-kun'); 'Erkin suhbat' -> ('Erkin suhbat', '')."""
    t = (topic or "").strip()
    m = re.match(r"^(A1|B1)\s*·\s*(\d+)-kun\s*·\s*(.*)$", t)
    if m:
        return (m.group(3).strip() or f"{m.group(2)}-kun"), f"Kunlik dars · {m.group(2)}-kun"
    m = re.match(r"^(A1|B1)\s*·\s*(.*)$", t)
    if m:
        return m.group(2).strip(), m.group(1)
    return (t or "Boshqa"), ""


def topic_start_param(topic):
    """«Shu mavzuda botda gaplashish» uchun bot start parametri."""
    t = (topic or "").strip()
    m = re.match(r"^(A1|B1)\s*·\s*(\d+)-kun", t)
    if m:
        return f"d_{m.group(1).lower()}_{m.group(2)}"
    c = db()
    r = c.execute("SELECT id FROM topics WHERE title=? AND active=1", (t,)).fetchone()
    c.close()
    if r:
        return f"t_{r['id']}"
    m = re.match(r"^(A1|B1)", t)
    return "f_" + (m.group(1) if m else "A1")


def summary(tid):
    c = db()
    rows = c.execute("""SELECT COALESCE(first_topic, topic) AS topic, kind, COUNT(*) n, MAX(last_seen) last FROM learned_items
        WHERE telegram_id=? AND used_count > 0 GROUP BY COALESCE(first_topic, topic), kind""", (tid,)).fetchall()
    due = c.execute("SELECT COUNT(*) FROM learned_items WHERE telegram_id=? AND used_count > 0 AND due <= ?",
                    (tid, str(date.today()))).fetchone()[0]
    week = c.execute("SELECT COUNT(*) FROM learned_items WHERE telegram_id=? AND used_count > 0 AND first_used >= ?",
                     (tid, str(date.today() - timedelta(days=7)))).fetchone()[0]
    c.close()
    topics = {}
    for r in rows:
        t = topics.setdefault(r["topic"], {"key": r["topic"], "words": 0, "phrases": 0, "last": ""})
        t["words" if r["kind"] == "word" else "phrases"] += r["n"]
        t["last"] = max(t["last"], r["last"] or "")
    out = []
    for t in sorted(topics.values(), key=lambda x: x["last"], reverse=True):
        title, label = topic_info(t["key"])
        out.append(dict(t, title=title, label=label))
    return {"topics": out, "words": sum(t["words"] for t in out), "phrases": sum(t["phrases"] for t in out),
            "due": due, "week": week}


def topic_items(tid, topic):
    c = db()
    rows = c.execute("""SELECT id, kind, ru, uz, stress, used_count, status, due FROM learned_items
        WHERE telegram_id=? AND COALESCE(first_topic, topic)=? AND used_count > 0 ORDER BY kind DESC, used_count DESC, ru""", (tid, topic)).fetchall()
    c.close()
    title, label = topic_info(topic)
    today = str(date.today())
    items = [{"id": r["id"], "kind": r["kind"], "ru": r["stress"] or r["ru"], "uz": r["uz"] or "",
              "used": r["used_count"], "review": (r["status"] == "review") or bool(r["due"] and r["due"] <= today)}
             for r in rows]
    return {"key": topic, "title": title, "label": label, "start": topic_start_param(topic), "items": items}


def search(tid, q):
    q = (q or "").strip().lower()
    if not q:
        return []
    c = db()
    rows = c.execute("""SELECT id, kind, COALESCE(first_topic, topic) AS topic, ru, uz, stress, used_count FROM learned_items
        WHERE telegram_id=? AND used_count > 0 AND (LOWER(ru) LIKE ? OR LOWER(uz) LIKE ?) LIMIT 50""",
                     (tid, f"%{q}%", f"%{q}%")).fetchall()
    c.close()
    return [{"id": r["id"], "kind": r["kind"], "ru": r["stress"] or r["ru"], "uz": r["uz"] or "",
             "used": r["used_count"], "topic": topic_info(r["topic"])[0]} for r in rows]


def build_quiz(tid, scope="due", topic=None, n=10, mode="ru_uz"):
    """Savollar ro'yxati. mode: ru_uz | uz_ru | listen (ovozni eshitib, o'zbekcha tarjimani tanlash).
    Noto'g'ri variantlar avval o'quvchining boshqa so'zlaridan, yetmasa umumiy zaxiradan olinadi."""
    n = max(1, min(30, int(n or 10)))
    c = db()
    base = "SELECT id, kind, COALESCE(first_topic, topic) AS topic, ru, uz, stress FROM learned_items WHERE telegram_id=? AND used_count > 0 AND uz != ''"
    if scope == "topic" and topic:
        pool = c.execute(base + " AND COALESCE(first_topic, topic)=? ORDER BY due, RANDOM()", (tid, topic)).fetchall()
    elif scope == "all":
        pool = c.execute(base + " ORDER BY RANDOM()", (tid,)).fetchall()
    else:
        pool = c.execute(base + " AND due <= ? ORDER BY due, RANDOM()", (tid, str(date.today()))).fetchall()
    every = c.execute(base, (tid,)).fetchall()
    c.close()
    pool = list(pool)[:n]
    qs = []
    for r in pool:
        same = [x for x in every if x["id"] != r["id"] and x["kind"] == r["kind"]]
        if mode == "uz_ru":
            prompt, answer = r["uz"], (r["stress"] or r["ru"])
            wrong = [x["stress"] or x["ru"] for x in same]
            spare = SPARE_RU
        else:
            prompt, answer = (r["stress"] or r["ru"]), r["uz"]
            wrong = [x["uz"] for x in same]
            spare = SPARE_UZ
        wrong = [w for w in dict.fromkeys(wrong) if w and w.lower() != answer.lower()]
        random.shuffle(wrong)
        if len(wrong) < 3:
            extra = [w for w in spare if w.lower() != answer.lower() and w not in wrong]
            random.shuffle(extra)
            wrong += extra[: 3 - len(wrong)]
        opts = wrong[:3] + [answer]
        random.shuffle(opts)
        title, _ = topic_info(r["topic"])
        qs.append({"id": r["id"], "mode": mode, "prompt": prompt, "ru": r["ru"], "options": opts,
                   "answer": opts.index(answer), "topic": title})
    return qs


def record_review(tid, item_id, correct):
    c = db()
    r = c.execute("SELECT box FROM learned_items WHERE id=? AND telegram_id=?", (item_id, tid)).fetchone()
    if not r:
        c.close(); return None
    box = min((r["box"] or 0) + 1, len(INTERVALS) - 1) if correct else 0
    due = str(date.today() + timedelta(days=INTERVALS[box] if correct else 1))
    c.execute(f"UPDATE learned_items SET box=?, due=?, {'correct' if correct else 'wrong'}=COALESCE({'correct' if correct else 'wrong'},0)+1 "
              "WHERE id=?", (box, due, item_id))
    c.commit(); c.close()
    return due


# O'quvchining so'zlari 4 tadan kam bo'lsa — noto'g'ri variantlar uchun umumiy A1 zaxira
SPARE_UZ = ["uy", "kitob", "suv", "non", "do'st", "ish", "shahar", "maktab", "vaqt", "ovqat", "yo'l", "kun",
            "ona", "ota", "aka", "opa", "bola", "xona", "choy", "pul", "katta", "kichik", "yaxshi", "yangi"]
SPARE_RU = ["дом", "книга", "вода", "хлеб", "друг", "работа", "город", "школа", "время", "еда", "дорога", "день",
            "мама", "папа", "брат", "сестра", "ребёнок", "комната", "чай", "деньги", "большой", "маленький", "хороший", "новый"]
