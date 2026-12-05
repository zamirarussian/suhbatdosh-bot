import json
import sqlite3
import os
from datetime import date, datetime, timedelta

DB = os.environ.get("DB_PATH", "zamira.db")


def db():
    conn = sqlite3.connect(DB, timeout=30)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA busy_timeout=30000")
    except sqlite3.Error:
        pass
    return conn


def _add_col(c, table, col, coltype):
    try:
        c.execute(f"ALTER TABLE {table} ADD COLUMN {col} {coltype}")
    except sqlite3.OperationalError:
        pass  # ustun allaqachon bor


def init():
    c = db()
    c.execute("""CREATE TABLE IF NOT EXISTS users (
        telegram_id INTEGER PRIMARY KEY,
        name TEXT, username TEXT,
        status TEXT DEFAULT 'trial',
        trial_start TEXT, trial_days INTEGER DEFAULT 3,
        streak INTEGER DEFAULT 0,
        last_active TEXT,
        msg_today INTEGER DEFAULT 0,
        msg_date TEXT,
        created_at TEXT DEFAULT (date('now'))
    )""")
    # Dars-asosli suhbat/imtihon holati uchun yangi ustunlar (mavjud bazaga migratsiya)
    _add_col(c, "users", "mode", "TEXT DEFAULT ''")
    _add_col(c, "users", "cur_level", "TEXT DEFAULT ''")
    _add_col(c, "users", "cur_day", "INTEGER")
    _add_col(c, "users", "cur_week", "INTEGER")
    _add_col(c, "users", "exam_step", "INTEGER DEFAULT 0")
    # Har bir user uchun alohida kunlik xabar limiti: NULL = standart (free_limit),
    # 0 = cheksiz, musbat son = shu userga xos limit
    _add_col(c, "users", "daily_limit", "INTEGER")
    # Premium'ga muddat berish uchun (NULL = doimiy premium, sana bo'lsa o'sha kuni tugaydi)
    _add_col(c, "users", "premium_until", "TEXT")
    # Har bir userga alohida imtihon savollar soni: NULL = standart (exam_questions), son = maxsus
    _add_col(c, "users", "exam_limit", "INTEGER")

    _add_col(c, "users", "trial_notified", "INTEGER DEFAULT 0")

    # Suhbat maqsadlari (5 so'z + 5 ibora) va yakuniy natijalar
    c.execute("""CREATE TABLE IF NOT EXISTS session_targets (
        telegram_id INTEGER PRIMARY KEY,
        topic TEXT, level TEXT,
        words TEXT, phrases TEXT,
        turns INTEGER DEFAULT 0,
        created_at TEXT DEFAULT (datetime('now'))
    )""")
    c.execute("""CREATE TABLE IF NOT EXISTS learned_items (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        telegram_id INTEGER, kind TEXT, topic TEXT,
        ru TEXT, uz TEXT,
        status TEXT DEFAULT 'review',
        seen_count INTEGER DEFAULT 0, used_count INTEGER DEFAULT 0,
        last_seen TEXT DEFAULT (datetime('now'))
    )""")
    c.execute("CREATE INDEX IF NOT EXISTS idx_learned_user ON learned_items (telegram_id, kind)")
    c.execute("""CREATE TABLE IF NOT EXISTS promo_codes (
        code TEXT PRIMARY KEY,
        days INTEGER DEFAULT 7,
        max_uses INTEGER DEFAULT 0,
        used INTEGER DEFAULT 0,
        expires_on TEXT,
        active INTEGER DEFAULT 1,
        note TEXT DEFAULT '',
        created_at TEXT DEFAULT (datetime('now'))
    )""")
    c.execute("""CREATE TABLE IF NOT EXISTS promo_redemptions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        code TEXT, telegram_id INTEGER,
        redeemed_at TEXT DEFAULT (datetime('now')),
        premium_until TEXT,
        notified INTEGER DEFAULT 0, reminded INTEGER DEFAULT 0,
        UNIQUE(code, telegram_id)
    )""")
    c.execute("""CREATE TABLE IF NOT EXISTS target_results (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        telegram_id INTEGER, topic TEXT,
        used_words INTEGER, total_words INTEGER,
        used_phrases INTEGER, total_phrases INTEGER,
        created_at TEXT DEFAULT (datetime('now'))
    )""")

    c.execute("""CREATE TABLE IF NOT EXISTS settings (
        key TEXT PRIMARY KEY, value TEXT
    )""")
    c.execute("""CREATE TABLE IF NOT EXISTS streak_msgs (
        id INTEGER PRIMARY KEY,
        range_start INTEGER, range_end INTEGER,
        message TEXT
    )""")
    c.execute("""CREATE TABLE IF NOT EXISTS topics (
        id INTEGER PRIMARY KEY,
        title TEXT, description TEXT,
        ord INTEGER DEFAULT 0, active INTEGER DEFAULT 1
    )""")
    c.execute("""CREATE TABLE IF NOT EXISTS history (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        telegram_id INTEGER, role TEXT, content TEXT,
        created_at TEXT DEFAULT (datetime('now'))
    )""")
    c.commit()
    _seed(c)
    c.close()


RTK_TOPICS = [
    # (sarlavha, rus tilidagi tavsif)
    ("A1 · Tanishuv", "Знакомство: имя, страна, профессия, возраст"),
    ("A1 · Oila", "Семья: члены семьи, состав семьи"),
    ("A1 · Kasblar va ish kuni", "Профессии и рабочий день"),
    ("A1 · Kun tartibi", "Распорядок дня: время, действия дня"),
    ("A1 · Supermarket", "Продукты и покупки в супермаркете"),
    ("A1 · Kiyim va bozor", "Одежда, рынок и торг"),
    ("A1 · Kafe va restoran", "Кафе и ресторан: заказ еды, готовка дома"),
    ("A1 · Ob-havo va fasllar", "Погода и времена года"),
    ("A1 · Transport va taksi", "Транспорт и такси"),
    ("A1 · Shahar va yo'l topish", "Город и ориентация на местности"),
    ("A1 · Uy ijarasi", "Аренда жилья"),
    ("A1 · Kommunal xizmatlar", "Коммунальные услуги и оплата"),
    ("A1 · Poliklinika", "Поликлиника: визит к врачу"),
    ("A1 · Dorixona", "Аптека: покупка лекарств"),
    ("A1 · Hujjatlar va patent", "Документы, миграционная карта, патент"),
    ("A1 · Bank va pul o'tkazmalari", "Банк и денежные переводы"),
    ("A1 · Ta'til va sayohat", "Отпуск, путешествия и планы на будущее"),
    ("A1 · Telefon va hamkasblar", "Телефонные разговоры, общение с коллегами и начальником"),
    ("B1 · O'zingiz haqingizda", "Подробный рассказ о себе: характер, интересы, ценности"),
    ("B1 · Oila va an'analar", "Семья: члены, состав, отношения, ценности и традиции"),
    ("B1 · Kasb va karyera", "Профессия: карьера, обязанности, профессиональное общение"),
    ("B1 · Ish kuni", "Рабочий день: плюсы и минусы профессий, рабочие ситуации"),
    ("B1 · Xaridlar va taqqoslash", "Покупки, сравнение товаров, потребительские привычки"),
    ("B1 · Shikoyat va qaytarish", "Жалоба, возврат товара, права потребителя"),
    ("B1 · Kafe va ovqat buyurtma", "Кафе, ресторан, вкусы, оценка сервиса; заказ еды; готовка дома"),
    ("B1 · Ob-havo va iqlim", "Погода, климат, сезоны"),
    ("B1 · Shahar hayoti va transport", "Городская жизнь и городские проблемы. Транспорт и такси"),
    ("B1 · Yo'nalish va shahar haqida fikr", "Описание маршрута, ориентация, мнение о городе"),
    ("B1 · Ijara va ko'chib o'tish", "Аренда, переезд, обустройство жилья"),
    ("B1 · Kommunal muammolar", "Проблемы ЖКХ, спор с хозяином, ремонт"),
    ("B1 · Salomatlik va poliklinika", "Здоровье и образ жизни. Поликлиника: визит к врачу"),
    ("B1 · Sog'lom odatlar va dorixona", "Здоровые привычки и советы. Аптека: покупка лекарств"),
    ("B1 · Hujjatlar va migratsiya", "Документы, миграционная карта, патент"),
    ("B1 · Bank va pul o'tkazmalari", "Банк и денежные переводы"),
    ("B1 · Ta'til, sayohat, rejalar", "Отпуск, путешествия, планы и мнения (свободная дискуссия)"),
    ("B1 · Telefon va muzokaralar", "Телефон, общение с коллегами и начальником, переговоры"),
]


def _seed_rtk_topics(c):
    """Rus Tili Har Kuni mavzularini bir marta qo'shadi (admindan o'chirilsa qayta qo'shilmaydi)."""
    done = c.execute("SELECT value FROM settings WHERE key='rtk_topics_seeded'").fetchone()
    if done:
        return
    # oldingi xatolik tufayli paydo bo'lgan takroriy mavzularni tozalash
    c.execute("DELETE FROM topics WHERE id NOT IN (SELECT MIN(id) FROM topics GROUP BY title)")
    base = 100
    for i, (t, d) in enumerate(RTK_TOPICS):
        if not c.execute("SELECT 1 FROM topics WHERE title=?", (t,)).fetchone():
            c.execute("INSERT INTO topics (title,description,ord) VALUES (?,?,?)", (t, d, base + i))
    c.execute("INSERT OR REPLACE INTO settings VALUES ('rtk_topics_seeded','1')")


def _seed(c):
    defs = {
        "free_limit": "3",
        "exam_questions": "5",
        "daily_start_text": "Salom! Bugun «{topic}» mavzusida gaplashamiz. Tayyormisiz?",
        "admin_login": "admin",
        "admin_password": "zamira2024",
        "welcome_text": "Salom! 👋 Men Zamira — rus tili muallimingizman.\n\n3 kunlik bepul sinov boshlaylikmi? 🚀",
        "welcome_media_type": "", "welcome_media_file_id": "",
        "daily_text": "Bugun ham mashq qilish vaqti! 🔥",
        "daily_media_type": "", "daily_media_file_id": "",
        "daily_time": "09:00", "daily_enabled": "1", "daily_target": "all",
        "trial_expired_text": "Sinov muddatingiz tugadi 😔\nAdmin bilan bog'laning!",
    }
    for k, v in defs.items():
        c.execute("INSERT OR IGNORE INTO settings VALUES (?,?)", (k, v))
    streaks = [
        (1,2,"1-kunlik mashq! Ajoyib start 💪"),
        (3,4,"{streak} kundan beri tinmayapsiz! Davom eting 🎯"),
        (5,9,"Qoyilman! {streak} kun bo'ldi 🔥"),
        (10,19,"{streak} kun ketma-ket. Dahshat! 🚀"),
        (20,29,"{streak} kun! Haqiqiy chempion 🏆"),
        (30,None,"Legendar {streak} kun! 👑"),
    ]
    for rs, re, m in streaks:
        c.execute("INSERT OR IGNORE INTO streak_msgs (range_start,range_end,message) VALUES (?,?,?)", (rs,re,m))
    # Standart mavzular faqat jadval bo'sh bo'lsa qo'shiladi (har ishga tushganda takrorlanmasin)
    if c.execute("SELECT COUNT(*) FROM topics").fetchone()[0] == 0:
        tops = [
            ("O'zingni tanishtir","Ism, kasb, shahar",1),
            ("Do'st topish","Yangi tanishuvlar",2),
            ("Kafeda buyurtma","Ovqat, ichimlik",3),
            ("Ish haqida","Kasb, ish joyi",4),
            ("Sayohat","Shaharlar, reyslar",5),
        ]
        for t,d,o in tops:
            c.execute("INSERT INTO topics (title,description,ord) VALUES (?,?,?)", (t,d,o))
    _seed_rtk_topics(c)
    # Bir martalik: 7 kunlik bepul davr. Eski tugagan foydalanuvchilarga xabar ketmasin.
    if not c.execute("SELECT 1 FROM settings WHERE key='v2_trial7'").fetchone():
        c.execute("UPDATE users SET trial_notified=1 WHERE status!='trial'")
        c.execute("INSERT OR REPLACE INTO settings VALUES ('trial_days','7')")
        c.execute("INSERT OR REPLACE INTO settings VALUES ('free_limit','0')")
        old = c.execute("SELECT value FROM settings WHERE key='trial_expired_text'").fetchone()
        if (not old) or ("Admin bilan" in (old["value"] or "")):
            c.execute("INSERT OR REPLACE INTO settings VALUES ('trial_expired_text', ?)", (
                "⏰ 7 kunlik bepul davringiz tugadi.\n\nSuhbatdoshda gaplashishni davom ettirish uchun Premiumga o'ting:\n"
                "• 1 oy — 99 000 so'm\n• 3 oy — 179 000 so'm (121 000 so'm tejaysiz)",))
        c.execute("INSERT OR REPLACE INTO settings VALUES ('v2_trial7','1')")
    if not c.execute("SELECT 1 FROM settings WHERE key='v3_promo'").fetchone():
        old = c.execute("SELECT value FROM settings WHERE key='welcome_text'").fetchone()
        if (not old) or ("3 kunlik" in (old["value"] or "")):
            c.execute("INSERT OR REPLACE INTO settings VALUES ('welcome_text', ?)", (
                "Xush kelibsiz! 👋 Men Zamira — rus tili muallimingizman.\n\nSizda promokod bormi, yoki 7 kunlik bepul sinovni boshlaymizmi? 🚀",))
        c.execute("INSERT OR REPLACE INTO settings VALUES ('promo_expired_text', ?)", (
            "⏰ Promokod bilan olgan Premium muddatingiz tugadi.\n\nGaplashishni davom ettirish uchun:\n"
            "• 1 oy — 99 000 so'm\n• 3 oy — 179 000 so'm (121 000 so'm tejaysiz)",))
        c.execute("INSERT OR REPLACE INTO settings VALUES ('v3_promo','1')")
    c.commit()


# ===== SETTINGS =====
def gs(key):
    c = db(); r = c.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone(); c.close()
    return r["value"] if r else None

def ss(key, val):
    c = db(); c.execute("INSERT OR REPLACE INTO settings VALUES (?,?)", (key,val)); c.commit(); c.close()


# ===== USERS =====
def get_user(tid):
    c = db(); r = c.execute("SELECT * FROM users WHERE telegram_id=?", (tid,)).fetchone(); c.close(); return r

def create_user(tid, name, username):
    c = db()
    try:
        td = int(gs("trial_days") or 7)
    except ValueError:
        td = 7
    c.execute("INSERT OR IGNORE INTO users (telegram_id,name,username,trial_start,trial_days) VALUES (?,?,?,?,?)",
              (tid, name, username, str(date.today()), td))
    c.commit(); c.close()

def update_user(tid, **kw):
    if not kw: return
    f = ",".join(f"{k}=?" for k in kw)
    c = db(); c.execute(f"UPDATE users SET {f} WHERE telegram_id=?", list(kw.values())+[tid]); c.commit(); c.close()

def delete_user(tid):
    """Userni va uning BUTUN izini (suhbat tarixi) bazadan qaytarib bo'lmas holda o'chiradi.
    Sozlamalar (settings), streak_msgs, topics kabi umumiy jadvallarga tegmaydi —
    faqat shu userga tegishli qatorlar o'chadi."""
    c = db()
    c.execute("DELETE FROM users WHERE telegram_id=?", (tid,))
    c.execute("DELETE FROM history WHERE telegram_id=?", (tid,))
    c.execute("DELETE FROM learned_items WHERE telegram_id=?", (tid,))
    c.commit(); c.close()

def effective_daily_limit(u):
    """None = cheksiz, son = shu userga qo'llanadigan kunlik xabar limiti.
    u['daily_limit']: NULL -> standart qiymat ishlatiladi (status'ga qarab),
    0 -> cheksiz, musbat son -> shu userga xos aniq limit (statusdan qat'i nazar)."""
    dl = u["daily_limit"] if "daily_limit" in u.keys() else None
    if dl is not None:
        return None if dl == 0 else dl
    if u["status"] == "premium":
        return None
    try:
        fl = int(gs("free_limit") or 3)
    except ValueError:
        fl = 3
    return None if fl <= 0 else fl

def check_access(tid):
    u = get_user(tid)
    if not u: return "new"
    if u["status"] == "blocked": return "blocked"
    if u["status"] == "trial":
        start = datetime.strptime(u["trial_start"], "%Y-%m-%d").date()
        if date.today() > start + timedelta(days=u["trial_days"] or 3):
            update_user(tid, status="expired"); return "expired"
    elif u["status"] == "expired":
        return "expired"
    elif u["status"] == "premium":
        pu = u["premium_until"] if "premium_until" in u.keys() else None
        if pu:
            try:
                end = datetime.strptime(pu, "%Y-%m-%d").date()
                if date.today() > end:
                    update_user(tid, status="expired", premium_until=None)
                    return "expired"
            except (TypeError, ValueError):
                pass
    limit = effective_daily_limit(u)
    if limit is not None:
        today = str(date.today())
        count = u["msg_today"] if u["msg_date"] == today else 0
        if count >= limit:
            return "limit"
    return "ok"

def grant_access(tid, mode, days=None):
    """mode: 'premium_permanent' | 'premium_dated' | 'trial' | 'blocked' | 'unblock'
    days: 'premium_dated' uchun necha kunga (3/30/60...), 'trial' uchun sinov kunlari soni"""
    today = date.today()
    if mode == "premium_permanent":
        update_user(tid, status="premium", premium_until=None)
    elif mode == "premium_dated":
        until = str(today + timedelta(days=int(days or 3)))
        update_user(tid, status="premium", premium_until=until)
    elif mode == "trial":
        update_user(tid, status="trial", trial_start=str(today), trial_days=int(days or 3))
    elif mode == "blocked":
        update_user(tid, status="blocked")
    elif mode == "unblock":
        update_user(tid, status="trial", trial_start=str(today), trial_days=3)

def effective_exam_limit(u):
    """None emas — har doim son qaytaradi. u['exam_limit'] bo'lsa o'sha, aks holda global sozlama."""
    el = u["exam_limit"] if "exam_limit" in u.keys() else None
    if el:
        return el
    try:
        return max(1, int(gs("exam_questions") or 5))
    except (TypeError, ValueError):
        return 5

def set_exam_limit(tid, value):
    """value: None -> standart, musbat son -> shu userga xos imtihon savollari soni"""
    update_user(tid, exam_limit=value)

def set_daily_limit(tid, value):
    """value: None -> standart qiymatga qaytarish, 0 -> cheksiz, musbat son -> shu userga xos limit"""
    update_user(tid, daily_limit=value)

def inc_msg(tid):
    today = str(date.today())
    u = get_user(tid)
    if not u: return
    count = u["msg_today"] if u["msg_date"] == today else 0
    update_user(tid, msg_today=count+1, msg_date=today, last_active=today)

def update_streak(tid):
    u = get_user(tid)
    if not u: return 0
    today = str(date.today())
    yesterday = str(date.today() - timedelta(days=1))
    if u["last_active"] == today: return u["streak"] or 0
    new_streak = (u["streak"] or 0) + 1 if u["last_active"] == yesterday else 1
    update_user(tid, streak=new_streak, last_active=today)
    return new_streak

def get_streak_msg(streak):
    c = db()
    rows = c.execute("SELECT * FROM streak_msgs ORDER BY range_start").fetchall()
    c.close()
    for r in rows:
        if r["range_end"] is None:
            if streak >= r["range_start"]: return r["message"].replace("{streak}", str(streak))
        elif r["range_start"] <= streak <= r["range_end"]:
            return r["message"].replace("{streak}", str(streak))
    return None


# ===== DARS-ASOSLI SUHBAT / IMTIHON HOLATI =====
def set_mode(tid, mode, level=None, day=None, week=None):
    kw = {"mode": mode, "exam_step": 0}
    if level is not None: kw["cur_level"] = level
    if day is not None: kw["cur_day"] = day
    if week is not None: kw["cur_week"] = week
    update_user(tid, **kw)

def clear_mode(tid):
    update_user(tid, mode="", cur_level="", cur_day=None, cur_week=None, exam_step=0)

def inc_exam_step(tid):
    u = get_user(tid)
    step = (u["exam_step"] or 0) + 1 if u else 1
    update_user(tid, exam_step=step)
    return step


# ===== HISTORY =====
def get_history(tid, limit=20):
    c = db()
    rows = c.execute("SELECT role,content FROM history WHERE telegram_id=? ORDER BY id DESC LIMIT ?", (tid,limit)).fetchall()
    c.close()
    return [{"role":r["role"],"content":r["content"]} for r in reversed(rows)]

def add_history(tid, role, content):
    c = db(); c.execute("INSERT INTO history (telegram_id,role,content) VALUES (?,?,?)", (tid,role,content)); c.commit(); c.close()

def clear_history(tid):
    c = db(); c.execute("DELETE FROM history WHERE telegram_id=?", (tid,)); c.commit(); c.close()


# ===== OYLIK STATISTIKA (nechta odam gaplashdi, nechta savol-javob, taxminiy vaqt) =====
def get_available_months():
    """History'da ma'lumot bor barcha oylar ro'yxati ('YYYY-MM'), yangisidan eskisiga."""
    c = db()
    rows = c.execute(
        "SELECT DISTINCT substr(created_at,1,7) as m FROM history WHERE role='user' ORDER BY m DESC"
    ).fetchall()
    c.close()
    return [r["m"] for r in rows]


def get_monthly_stats(month=None):
    """Berilgan oy ('YYYY-MM', None bo'lsa — joriy oy) uchun statistika.
    Qaytaradi: {month, total_users, total_messages, total_est_minutes, users: [...]}
    'est_minutes' — TAXMINIY faollik vaqti: har kunda foydalanuvchining birinchi va oxirgi
    xabari orasidagi farq asosida hisoblanadi (aniq sekund darajasida kuzatilmagani uchun
    100% aniq emas, lekin foydali taxmin beradi)."""
    if month is None:
        month = date.today().strftime("%Y-%m")
    c = db()
    total_users = c.execute(
        "SELECT COUNT(DISTINCT telegram_id) as n FROM history WHERE role='user' AND substr(created_at,1,7)=?",
        (month,)
    ).fetchone()["n"]
    total_messages = c.execute(
        "SELECT COUNT(*) as n FROM history WHERE role='user' AND substr(created_at,1,7)=?",
        (month,)
    ).fetchone()["n"]

    rows = c.execute("""
        SELECT telegram_id, substr(created_at,1,10) as d,
               MIN(created_at) as t0, MAX(created_at) as t1, COUNT(*) as cnt
        FROM history
        WHERE role='user' AND substr(created_at,1,7)=?
        GROUP BY telegram_id, d
    """, (month,)).fetchall()
    c.close()

    per_user = {}
    for r in rows:
        tid = r["telegram_id"]
        st = per_user.setdefault(tid, {"messages": 0, "minutes": 0.0, "days": 0})
        st["messages"] += r["cnt"]
        st["days"] += 1
        try:
            t0 = datetime.strptime(r["t0"], "%Y-%m-%d %H:%M:%S")
            t1 = datetime.strptime(r["t1"], "%Y-%m-%d %H:%M:%S")
            diff = (t1 - t0).total_seconds() / 60
            st["minutes"] += max(diff, 1.0)  # bitta xabar bo'lsa ham kamida 1 daqiqa deb hisoblanadi
        except (TypeError, ValueError):
            st["minutes"] += 1.0

    c2 = db()
    users_list = []
    for tid, stat in per_user.items():
        u = c2.execute("SELECT name, username FROM users WHERE telegram_id=?", (tid,)).fetchone()
        users_list.append({
            "tid": tid,
            "name": ((u["name"] if u else "") or "").strip() or "—",
            "username": (u["username"] if u else "") or "",
            "messages": stat["messages"],
            "active_days": stat["days"],
            "est_minutes": round(stat["minutes"]),
        })
    c2.close()
    users_list.sort(key=lambda x: -x["messages"])

    return {
        "month": month,
        "total_users": total_users,
        "total_messages": total_messages,
        "total_est_minutes": sum(u["est_minutes"] for u in users_list),
        "users": users_list,
    }


# ===== TOPICS =====
def get_topics():
    c = db(); rows = c.execute("SELECT * FROM topics WHERE active=1 ORDER BY ord").fetchall(); c.close()
    return [dict(r) for r in rows]


# ===== BROADCAST =====
def get_users_for_broadcast(target):
    c = db()
    today = str(date.today())
    if target == "all":
        rows = c.execute("SELECT telegram_id FROM users WHERE status!='blocked'").fetchall()
    elif target == "premium":
        rows = c.execute("SELECT telegram_id FROM users WHERE status='premium'").fetchall()
    elif target == "trial":
        rows = c.execute("SELECT telegram_id FROM users WHERE status='trial'").fetchall()
    elif target == "expired":
        rows = c.execute("SELECT telegram_id FROM users WHERE status='expired'").fetchall()
    elif target == "promo_all":
        rows = c.execute("SELECT DISTINCT telegram_id FROM promo_redemptions").fetchall()
    elif target.startswith("promo:"):
        rows = c.execute("SELECT DISTINCT telegram_id FROM promo_redemptions WHERE code=?", (target[6:].upper(),)).fetchall()
    elif target.startswith("inactive_"):
        days = int(target.split("_")[1])
        cutoff = str(date.today() - timedelta(days=days))
        rows = c.execute("SELECT telegram_id FROM users WHERE status!='blocked' AND (last_active < ? OR last_active IS NULL)", (cutoff,)).fetchall()
    elif target.startswith("streak_"):
        s = int(target.split("_")[1])
        rows = c.execute("SELECT telegram_id FROM users WHERE streak=?", (s,)).fetchall()
    else:
        rows = []
    c.close()
    return [r["telegram_id"] for r in rows]


# ===== SUHBAT MAQSADLARI (so'z va iboralar) =====
def set_targets(tid, topic, level, words, phrases):
    c = db()
    c.execute("INSERT OR REPLACE INTO session_targets (telegram_id,topic,level,words,phrases,turns) VALUES (?,?,?,?,?,0)",
              (tid, topic, level, json.dumps(words, ensure_ascii=False), json.dumps(phrases, ensure_ascii=False)))
    c.commit(); c.close()

def get_targets(tid):
    c = db(); r = c.execute("SELECT * FROM session_targets WHERE telegram_id=?", (tid,)).fetchone(); c.close()
    if not r: return None
    return {"topic": r["topic"], "level": r["level"], "turns": r["turns"],
            "words": json.loads(r["words"] or "[]"), "phrases": json.loads(r["phrases"] or "[]")}

def inc_target_turn(tid):
    c = db(); c.execute("UPDATE session_targets SET turns=turns+1 WHERE telegram_id=?", (tid,))
    r = c.execute("SELECT turns FROM session_targets WHERE telegram_id=?", (tid,)).fetchone()
    c.commit(); c.close()
    return r["turns"] if r else 0

def clear_targets(tid):
    c = db(); c.execute("DELETE FROM session_targets WHERE telegram_id=?", (tid,)); c.commit(); c.close()

def add_target_result(tid, topic, uw, tw, up, tp):
    c = db()
    c.execute("INSERT INTO target_results (telegram_id,topic,used_words,total_words,used_phrases,total_phrases) VALUES (?,?,?,?,?,?)",
              (tid, topic, uw, tw, up, tp))
    c.commit(); c.close()


# ===== O'RGANILGAN SO'Z VA IBORALAR =====
def record_items(tid, topic, kind, items, used_flags):
    """Suhbat oxirida har bir so'z/ibora holatini yozadi: ishlatilgan -> learned, aks holda review."""
    c = db()
    for it, used in zip(items, used_flags):
        ru = (it.get("ru") or "").strip()
        if not ru: continue
        r = c.execute("SELECT id FROM learned_items WHERE telegram_id=? AND kind=? AND ru=?", (tid, kind, ru)).fetchone()
        st = "learned" if used else "review"
        if r:
            c.execute("UPDATE learned_items SET status=?, topic=?, uz=?, seen_count=seen_count+1, used_count=used_count+?, "
                      "last_seen=datetime('now') WHERE id=?", (st, topic, it.get("uz", ""), 1 if used else 0, r["id"]))
        else:
            c.execute("INSERT INTO learned_items (telegram_id,kind,topic,ru,uz,status,seen_count,used_count) VALUES (?,?,?,?,?,?,1,?)",
                      (tid, kind, topic, ru, it.get("uz", ""), st, 1 if used else 0))
    c.commit(); c.close()

def get_review_items(tid, topic, kind, limit=2):
    c = db()
    rows = c.execute("SELECT ru,uz FROM learned_items WHERE telegram_id=? AND kind=? AND topic=? AND status='review' "
                     "ORDER BY last_seen ASC LIMIT ?", (tid, kind, topic, limit)).fetchall()
    c.close()
    return [{"ru": r["ru"], "uz": r["uz"]} for r in rows]

def get_seen_ru(tid, kind, topic=None, limit=80):
    c = db()
    if topic:
        rows = c.execute("SELECT ru FROM learned_items WHERE telegram_id=? AND kind=? AND topic=? ORDER BY last_seen DESC LIMIT ?",
                         (tid, kind, topic, limit)).fetchall()
    else:
        rows = c.execute("SELECT ru FROM learned_items WHERE telegram_id=? AND kind=? ORDER BY last_seen DESC LIMIT ?",
                         (tid, kind, limit)).fetchall()
    c.close()
    return [r["ru"] for r in rows]

def get_learned_summary(tid):
    c = db()
    rows = c.execute("SELECT kind,topic,ru,uz,status,seen_count,used_count FROM learned_items WHERE telegram_id=? "
                     "ORDER BY last_seen DESC", (tid,)).fetchall()
    c.close()
    out = {"learned": [], "review": []}
    for r in rows:
        out["learned" if r["status"] == "learned" else "review"].append(
            {"kind": r["kind"], "topic": r["topic"], "ru": r["ru"], "uz": r["uz"],
             "seen": r["seen_count"], "used": r["used_count"]})
    return out


# ===== PROMOKODLAR =====
import re as _re

def norm_code(code):
    return (code or "").strip().upper().replace(" ", "")

def create_promo(code, days, max_uses=0, expires_on=None, note=""):
    code = norm_code(code)
    if not _re.fullmatch(r"[A-Z0-9_\-]{1,30}", code):
        return False, "Kod faqat harf, raqam, _ va - dan iborat bo'lsin (1–30 belgi)"
    c = db()
    if c.execute("SELECT 1 FROM promo_codes WHERE code=?", (code,)).fetchone():
        c.close(); return False, "Bunday kod allaqachon bor"
    c.execute("INSERT INTO promo_codes (code,days,max_uses,expires_on,note) VALUES (?,?,?,?,?)",
              (code, int(days), int(max_uses or 0), expires_on or None, note or ""))
    c.commit(); c.close()
    return True, code

def list_promos():
    c = db()
    rows = c.execute("SELECT p.*, (SELECT COUNT(*) FROM promo_redemptions r WHERE r.code=p.code) AS cnt "
                     "FROM promo_codes p ORDER BY p.created_at DESC").fetchall()
    c.close()
    return rows

def toggle_promo(code):
    c = db(); c.execute("UPDATE promo_codes SET active=1-active WHERE code=?", (norm_code(code),)); c.commit(); c.close()

def delete_promo(code):
    c = db(); c.execute("DELETE FROM promo_codes WHERE code=?", (norm_code(code),)); c.commit(); c.close()

def promo_participants(code):
    c = db()
    rows = c.execute("""SELECT r.redeemed_at, r.premium_until AS promo_until, u.telegram_id, u.name, u.username,
                               u.status, u.premium_until, u.streak, u.last_active
                        FROM promo_redemptions r LEFT JOIN users u ON u.telegram_id=r.telegram_id
                        WHERE r.code=? ORDER BY r.id DESC""", (norm_code(code),)).fetchall()
    c.close()
    return rows

def redeem_promo(tid, code):
    """Natija: (status, info). status: ok | invalid | inactive | expired | full | already | blocked | permanent"""
    code = norm_code(code)
    c = db()
    p = c.execute("SELECT * FROM promo_codes WHERE code=?", (code,)).fetchone()
    if not p:
        c.close(); return "invalid", None
    if not p["active"]:
        c.close(); return "inactive", None
    today = date.today()
    if p["expires_on"]:
        try:
            if today > datetime.strptime(p["expires_on"], "%Y-%m-%d").date():
                c.close(); return "expired", None
        except ValueError:
            pass
    if p["max_uses"] and p["used"] >= p["max_uses"]:
        c.close(); return "full", None
    if c.execute("SELECT 1 FROM promo_redemptions WHERE telegram_id=?", (tid,)).fetchone():
        c.close(); return "already", None
    u = c.execute("SELECT * FROM users WHERE telegram_id=?", (tid,)).fetchone()
    if not u:
        c.close(); return "invalid", None
    if u["status"] == "blocked":
        c.close(); return "blocked", None
    base = today
    if u["status"] == "premium":
        if not u["premium_until"]:
            c.close(); return "permanent", None
        try:
            cur = datetime.strptime(u["premium_until"], "%Y-%m-%d").date()
            if cur > base: base = cur
        except ValueError:
            pass
    until = str(base + timedelta(days=int(p["days"])))
    c.execute("UPDATE users SET status='premium', premium_until=?, trial_notified=1 WHERE telegram_id=?", (until, tid))
    c.execute("INSERT INTO promo_redemptions (code,telegram_id,premium_until) VALUES (?,?,?)", (code, tid, until))
    c.execute("UPDATE promo_codes SET used=used+1 WHERE code=?", (code,))
    c.commit(); c.close()
    return "ok", {"days": int(p["days"]), "until": until}
