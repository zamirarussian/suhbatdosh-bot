"""To'lov manbasi (payments) va foydalanuvchi segmentlari.

payments.source:
  tolov   — pul to'lagan (admin Premium berganda «To'lov» tanlagan)
  sovga   — sovg'a (Ommaviy Premium, so'rovnoma sovg'asi, admin «Sovg'a» tanlagan)
  promo   — promokod bilan (avtomatik)
  nomalum — eski Premium foydalanuvchilar: bu jadval paydo bo'lishidan oldin berilgan,
            to'lovmi yoki sovg'ami — noma'lum (adminkada qo'lda aniqlashtiriladi)
"""
import json
from datetime import date, datetime, timedelta

from database import db, _add_col

SOURCES = {"tolov": "To'lov", "sovga": "Sovg'a", "promo": "Promokod", "nomalum": "Noma'lum"}
METHODS = ["Click", "Payme", "Karta", "Naqd"]
PRICES = {30: 99000, 90: 179000}


def init_payments(c):
    c.execute("""CREATE TABLE IF NOT EXISTS payments (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        telegram_id INTEGER, source TEXT, amount INTEGER DEFAULT 0,
        method TEXT DEFAULT '', days INTEGER, note TEXT DEFAULT '',
        created_at TEXT DEFAULT (datetime('now'))
    )""")
    c.execute("CREATE INDEX IF NOT EXISTS idx_pay_user ON payments (telegram_id, source)")
    # Premium tugagan sana (segment: «oxirgi 30 kunda tugagan») va dostupsiz urinish (segment: «faol, lekin dostupsiz»)
    _add_col(c, "users", "premium_ended", "TEXT")
    _add_col(c, "users", "last_denied", "TEXT")
    _add_col(c, "users", "denied_count", "INTEGER DEFAULT 0")
    if not c.execute("SELECT 1 FROM settings WHERE key='v6_payments'").fetchone():
        # Bir martalik: promokod tarixi -> payments; hozir Premiumda, lekin promokodsiz -> «nomalum»
        for r in c.execute("SELECT r.telegram_id, r.code, r.redeemed_at, p.days FROM promo_redemptions r "
                           "LEFT JOIN promo_codes p ON p.code=r.code").fetchall():
            c.execute("INSERT INTO payments (telegram_id,source,days,note,created_at) VALUES (?,?,?,?,?)",
                      (r["telegram_id"], "promo", r["days"], r["code"], r["redeemed_at"]))
        for r in c.execute("SELECT telegram_id FROM users WHERE status='premium' AND telegram_id NOT IN "
                           "(SELECT telegram_id FROM promo_redemptions)").fetchall():
            c.execute("INSERT INTO payments (telegram_id,source,note) VALUES (?,?,?)",
                      (r["telegram_id"], "nomalum", "eski Premium — manbasini aniqlang"))
        c.execute("INSERT OR REPLACE INTO settings VALUES ('v6_payments','1')")


def add_payment(tid, source, days=None, amount=0, method="", note="", c=None):
    own = c is None
    c = c or db()
    c.execute("INSERT INTO payments (telegram_id,source,amount,method,days,note) VALUES (?,?,?,?,?,?)",
              (tid, source if source in SOURCES else "nomalum", int(amount or 0), method or "", days, note or ""))
    if own:
        c.commit(); c.close()


def user_payments(tid):
    c = db()
    rows = c.execute("SELECT * FROM payments WHERE telegram_id=? ORDER BY id DESC", (tid,)).fetchall()
    c.close()
    return [dict(r) for r in rows]


def set_payment_source(pid, source, amount=None, method=None):
    c = db()
    c.execute("UPDATE payments SET source=?, amount=COALESCE(?,amount), method=COALESCE(?,method) WHERE id=?",
              (source, amount, method, pid))
    c.commit(); c.close()


def extend_premium(tid, days, c=None):
    """Premiumni `days` kunga uzaytiradi (amaldagi muddat ustiga). Doimiy Premiumga tegmaydi. Yangi tugash sanasini qaytaradi."""
    own = c is None
    c = c or db()
    u = c.execute("SELECT status, premium_until FROM users WHERE telegram_id=?", (tid,)).fetchone()
    until = None
    if u and not (u["status"] == "premium" and not u["premium_until"]):
        base = date.today()
        if u["status"] == "premium" and u["premium_until"]:
            try:
                cur = datetime.strptime(u["premium_until"], "%Y-%m-%d").date()
                base = max(base, cur)
            except ValueError:
                pass
        until = str(base + timedelta(days=int(days)))
        c.execute("UPDATE users SET status='premium', premium_until=?, trial_notified=1 WHERE telegram_id=?", (until, tid))
    if own:
        c.commit(); c.close()
    return until


def mark_denied(tid):
    c = db()
    c.execute("UPDATE users SET last_denied=?, denied_count=COALESCE(denied_count,0)+1 WHERE telegram_id=?", (str(date.today()), tid))
    c.commit(); c.close()


# ===================== SEGMENTLAR =====================
# filters (dict) — adminkadagi filtr paneli shuni yuboradi. Guruh ichidagi variantlar «yoki», guruhlar «va».
#   pay:      ["paid","never","promo","gift"]     pay_not: shu ro'yxatdagilar chiqarib tashlanadi
#   status:   ["premium","noaccess","trial"]
#   prem_end: "3"|"7"|"14" (shuncha kun ichida tugaydi) | "ended30" (oxirgi 30 kunda tugagan)
#   active:   ["today","idle3","idle5","idle7","idle14","recent7","recent30"]
#   min_msgs, min_streak: son
#   did:      ["daily","topic","free","exam"]      level: ["A1","B1"]
#   promo:    "" | "*" (har qanday) | kod
#   joined:   "7"|"30"|"90"  (shuncha kun ichida qo'shilgan)
#   denied:   "7" (oxirgi 7 kunda dostupsiz holda yozishga uringan)
#   answers:  [{"s": survey_id, "q": question_id, "o": variant_index}, ...]  (hammasi bajarilishi kerak)

PAY_SQL = {
    "paid": "EXISTS (SELECT 1 FROM payments p WHERE p.telegram_id=u.telegram_id AND p.source='tolov')",
    "never": "NOT EXISTS (SELECT 1 FROM payments p WHERE p.telegram_id=u.telegram_id AND p.source IN ('tolov','nomalum'))",
    "promo": "EXISTS (SELECT 1 FROM payments p WHERE p.telegram_id=u.telegram_id AND p.source='promo')",
    "gift": "EXISTS (SELECT 1 FROM payments p WHERE p.telegram_id=u.telegram_id AND p.source='sovga')",
}
STATUS_SQL = {"premium": "u.status='premium'", "noaccess": "u.status='expired'", "trial": "u.status='trial'"}
MODE_KEYS = {"daily": "daily", "topic": "topic", "free": "free", "exam": "exam"}


def _int(v):
    try:
        return int(str(v).strip())
    except (TypeError, ValueError):
        return None


def build_segment_sql(f):
    f = f or {}
    today = date.today()
    where, args = ["u.status != 'blocked'"], []

    pay = [k for k in (f.get("pay") or []) if k in PAY_SQL]
    if pay:
        where.append("(" + " OR ".join(PAY_SQL[k] for k in pay) + ")")
    for k in (f.get("pay_not") or []):
        if k in PAY_SQL:
            where.append("NOT " + PAY_SQL[k])

    st = [k for k in (f.get("status") or []) if k in STATUS_SQL]
    if st:
        where.append("(" + " OR ".join(STATUS_SQL[k] for k in st) + ")")

    pe = str(f.get("prem_end") or "")
    if pe in ("3", "7", "14"):
        where.append("u.status='premium' AND u.premium_until IS NOT NULL AND u.premium_until >= ? AND u.premium_until <= ?")
        args += [str(today), str(today + timedelta(days=int(pe)))]
    elif pe == "ended30":
        where.append("u.status='expired' AND u.premium_ended IS NOT NULL AND u.premium_ended >= ?")
        args.append(str(today - timedelta(days=30)))

    act = f.get("active") or []
    if isinstance(act, str):
        act = [act]
    ors = []
    for a in act:
        if a == "today":
            ors.append("u.last_active = ?"); args.append(str(today))
        elif a.startswith("idle") and _int(a[4:]):
            ors.append("(u.last_active IS NULL OR u.last_active < ?)"); args.append(str(today - timedelta(days=_int(a[4:]))))
        elif a.startswith("recent") and _int(a[6:]):
            ors.append("u.last_active >= ?"); args.append(str(today - timedelta(days=_int(a[6:]))))
    if ors:
        where.append("(" + " OR ".join(ors) + ")")

    mm = _int(f.get("min_msgs"))
    if mm:
        where.append("(SELECT COUNT(*) FROM chat_log l WHERE l.telegram_id=u.telegram_id AND l.role='user') >= ?")
        args.append(mm)
    ms = _int(f.get("min_streak"))
    if ms:
        where.append("COALESCE(u.streak,0) >= ?"); args.append(ms)

    did = [MODE_KEYS[k] for k in (f.get("did") or []) if k in MODE_KEYS]
    if did:
        where.append("EXISTS (SELECT 1 FROM chat_log l WHERE l.telegram_id=u.telegram_id AND l.role='user' AND l.mode IN (%s))"
                     % ",".join("?" * len(did)))
        args += did
    lv = [k for k in (f.get("level") or []) if k in ("A1", "B1")]
    if lv:
        where.append("(" + " OR ".join(
            "EXISTS (SELECT 1 FROM chat_log l WHERE l.telegram_id=u.telegram_id AND l.topic LIKE ?) OR UPPER(COALESCE(u.cur_level,''))=?"
            for _ in lv) + ")")
        for k in lv:
            args += [k + "%", k]

    pr = (f.get("promo") or "").strip()
    if pr == "*":
        where.append("EXISTS (SELECT 1 FROM promo_redemptions r WHERE r.telegram_id=u.telegram_id)")
    elif pr:
        where.append("EXISTS (SELECT 1 FROM promo_redemptions r WHERE r.telegram_id=u.telegram_id AND r.code=?)")
        args.append(pr.upper())

    jd = _int(f.get("joined"))
    if jd:
        where.append("u.created_at >= ?"); args.append(str(today - timedelta(days=jd)))
    dn = _int(f.get("denied"))
    if dn:
        where.append("u.last_denied >= ?"); args.append(str(today - timedelta(days=dn)))

    for a in (f.get("answers") or []):
        s, q, o = _int(a.get("s")), _int(a.get("q")), _int(a.get("o"))
        if s is None or q is None or o is None:
            continue
        where.append("EXISTS (SELECT 1 FROM survey_answers sa WHERE sa.telegram_id=u.telegram_id AND sa.survey_id=? "
                     "AND sa.question_id=? AND (',' || sa.options || ',') LIKE ?)")
        args += [s, q, f"%,{o},%"]

    return "SELECT u.telegram_id FROM users u WHERE " + " AND ".join(where), args


def segment_ids(f):
    sql, args = build_segment_sql(f)
    c = db()
    rows = c.execute(sql, args).fetchall()
    c.close()
    return [r[0] for r in rows]


def segment_rows(f, limit=None):
    """Ro'yxat/CSV uchun: asosiy ma'lumotlar bilan."""
    sql, args = build_segment_sql(f)
    sql = ("SELECT u.telegram_id, u.name, u.username, u.status, u.premium_until, u.streak, u.last_active, u.created_at, "
           "(SELECT COUNT(*) FROM chat_log l WHERE l.telegram_id=u.telegram_id AND l.role='user') AS msgs, "
           "(SELECT GROUP_CONCAT(DISTINCT source) FROM payments p WHERE p.telegram_id=u.telegram_id) AS sources "
           "FROM users u WHERE u.telegram_id IN (" + sql + ") ORDER BY u.last_active DESC")
    if limit:
        sql += f" LIMIT {int(limit)}"
    c = db()
    rows = c.execute(sql, args).fetchall()
    c.close()
    return [dict(r) for r in rows]


PRESETS = [
    ("never", "Hech to'lamaganlar", "Botga kirgan, hech qachon to'lamagan, promokod ishlatmagan",
     "Taklif: birinchi oyga chegirma", {"pay": ["never"], "pay_not": ["promo", "gift"]}),
    ("ending7", "Premiumi 7 kunda tugaydi", "Premium faol, tugash sanasi 7 kun ichida",
     "Taklif: 3 oylik paketga o'tish", {"prem_end": "7"}),
    ("paid_ended", "To'lagan, lekin tugagan", "Avval pul to'lagan, hozir Premiumi yo'q",
     "Taklif: «Qaytib keling» chegirmasi", {"pay": ["paid"], "status": ["noaccess"]}),
    ("promo_unpaid", "Promokoddan keyin to'lamagan", "Promokod bilan Premium olgan, muddat tugagan, to'lamagan",
     "Taklif: 1 oy 99 000 dan", {"pay": ["promo"], "pay_not": ["paid"], "status": ["noaccess"]}),
    ("denied", "Faol, lekin dostupsiz", "Premiumi yo'q, oxirgi 7 kunda botga yozishga uringan",
     "Taklif: shu kunning o'zida, eng issiq", {"status": ["noaccess"], "denied": "7"}),
    ("fans", "Muxlislar", "Premium faol, streak 5+",
     "Taklif: do'st taklif qilsa bonus", {"status": ["premium"], "min_streak": "5"}),
    ("idle_premium", "Premiumda, lekin kirmayapti", "Premium faol, 5+ kun yozmagan",
     "Eslatma: tugashidan oldin qaytarish", {"status": ["premium"], "active": ["idle5"]}),
]


def preset(key):
    for p in PRESETS:
        if p[0] == key:
            return p
    return None


def parse_filters(raw):
    if isinstance(raw, dict):
        return raw
    try:
        f = json.loads(raw or "{}")
        return f if isinstance(f, dict) else {}
    except (TypeError, ValueError):
        return {}
