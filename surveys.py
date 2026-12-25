"""So'rovnomalar.

Oqim:
  1) Admin so'rovnoma tuzadi (taklif xabari + tugma matni + savollar) va segment tanlaydi.
  2) «Yuborish»: segmentdagi har bir odamga FAQAT taklif xabari tugma bilan boradi (survey_recipients.status='sent').
  3) Tugmani bosgan odamga 1-savol (Telegram poll, anonim emas) boradi -> status='joined'.
  4) Har bir savolga javob kelgandan keyingina keyingi savol boradi. Oxirgisidan keyin -> 'done',
     rahmat xabari va (sozlangan bo'lsa) Premium sovg'a.
Telegram cheklovlari: savol 300 belgigacha, variantlar 2-10 ta, har biri 100 belgigacha.
"""
import json
import os
import threading
import time
from datetime import datetime, timedelta, timezone

from database import db, _add_col

# Toshkent: UTC+5, yozgi vaqt yo'q — tzdata'ga bog'lanmaslik uchun qat'iy siljish
TASHKENT = timezone(timedelta(hours=5))


def now_tashkent():
    return datetime.now(TASHKENT).replace(tzinfo=None)

Q_MAX, OPT_MAX, OPTS_MIN, OPTS_MAX = 300, 100, 2, 10
CAPTION_MAX, TEXT_MAX = 1024, 4096        # Telegram: rasm izohi 1024, oddiy xabar 4096 belgi
PHOTO_MAX_BYTES = 10 * 1024 * 1024        # Telegram sendPhoto: 10 MB gacha
MEDIA_DIR = os.path.join(os.path.dirname(os.path.abspath(os.environ.get("DB_PATH", "zamira.db"))), "survey_media")
last_error = ""                            # oxirgi yuborish xatosi (sinov xabarida ko'rsatish uchun)


def init_surveys(c):
    c.execute("""CREATE TABLE IF NOT EXISTS surveys (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT, intro_text TEXT, button_text TEXT DEFAULT 'Qatnashaman',
        thanks_text TEXT DEFAULT '', reward_days INTEGER DEFAULT 0,
        filters TEXT DEFAULT '{}', status TEXT DEFAULT 'draft',
        created_at TEXT DEFAULT (datetime('now')), sent_at TEXT
    )""")
    # Rejalashtirilgan yuborish vaqti (Toshkent vaqti, 'YYYY-MM-DD HH:MM'); status='scheduled'
    _add_col(c, "surveys", "scheduled_at", "TEXT")
    # Taklif xabari rasmi: diskdagi fayl (DB yonidagi survey_media/) + Telegram file_id (bir marta yuklab, keyin qayta ishlatiladi)
    _add_col(c, "surveys", "photo_path", "TEXT")
    _add_col(c, "surveys", "photo_file_id", "TEXT")
    c.execute("""CREATE TABLE IF NOT EXISTS survey_questions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        survey_id INTEGER, ord INTEGER, text TEXT, options TEXT, multi INTEGER DEFAULT 0
    )""")
    c.execute("""CREATE TABLE IF NOT EXISTS survey_recipients (
        survey_id INTEGER, telegram_id INTEGER, status TEXT DEFAULT 'sent',
        q_index INTEGER DEFAULT 0, rewarded INTEGER DEFAULT 0, test INTEGER DEFAULT 0,
        sent_at TEXT DEFAULT (datetime('now')), joined_at TEXT, done_at TEXT,
        PRIMARY KEY (survey_id, telegram_id)
    )""")
    c.execute("""CREATE TABLE IF NOT EXISTS survey_polls (
        poll_id TEXT PRIMARY KEY, survey_id INTEGER, question_id INTEGER, telegram_id INTEGER
    )""")
    c.execute("""CREATE TABLE IF NOT EXISTS survey_answers (
        survey_id INTEGER, question_id INTEGER, telegram_id INTEGER, options TEXT,
        created_at TEXT DEFAULT (datetime('now')),
        PRIMARY KEY (survey_id, question_id, telegram_id)
    )""")


def validate_questions(questions):
    """[(text, [opts], multi)] -> xatolar ro'yxati (bo'sh = hammasi joyida)."""
    errs = []
    if not questions:
        errs.append("Kamida bitta savol kerak.")
    for i, (t, opts, _m) in enumerate(questions, 1):
        if not t.strip():
            errs.append(f"{i}-savol matni bo'sh.")
        if len(t) > Q_MAX:
            errs.append(f"{i}-savol {len(t)} belgi — Telegram {Q_MAX} tagacha ruxsat beradi.")
        if not (OPTS_MIN <= len(opts) <= OPTS_MAX):
            errs.append(f"{i}-savolda {len(opts)} ta variant — {OPTS_MIN} dan {OPTS_MAX} tagacha bo'lishi kerak.")
        for o in opts:
            if len(o) > OPT_MAX:
                errs.append(f"{i}-savol: «{o[:30]}…» varianti {len(o)} belgi — {OPT_MAX} tagacha bo'lishi kerak.")
        if len(set(opts)) != len(opts):
            errs.append(f"{i}-savolda bir xil variantlar bor.")
    return errs


def save_survey(sid, title, intro, button, thanks, reward_days, filters, questions):
    c = db()
    if sid:
        c.execute("UPDATE surveys SET title=?, intro_text=?, button_text=?, thanks_text=?, reward_days=?, filters=? WHERE id=?",
                  (title, intro, button, thanks, int(reward_days or 0), json.dumps(filters, ensure_ascii=False), sid))
        # Javoblar savol id siga bog'langan: yuborilgan so'rovnomada savollar o'zgartirilmaydi (admin.py tekshiradi)
        c.execute("DELETE FROM survey_questions WHERE survey_id=?", (sid,))
    else:
        cur = c.execute("INSERT INTO surveys (title,intro_text,button_text,thanks_text,reward_days,filters) VALUES (?,?,?,?,?,?)",
                        (title, intro, button, thanks, int(reward_days or 0), json.dumps(filters, ensure_ascii=False)))
        sid = cur.lastrowid
    for i, (t, opts, multi) in enumerate(questions):
        c.execute("INSERT INTO survey_questions (survey_id,ord,text,options,multi) VALUES (?,?,?,?,?)",
                  (sid, i, t.strip(), json.dumps(opts, ensure_ascii=False), 1 if multi else 0))
    c.commit(); c.close()
    return sid


def get_survey(sid):
    c = db()
    s = c.execute("SELECT * FROM surveys WHERE id=?", (sid,)).fetchone()
    if not s:
        c.close(); return None
    qs = c.execute("SELECT * FROM survey_questions WHERE survey_id=? ORDER BY ord", (sid,)).fetchall()
    c.close()
    d = dict(s)
    d["filters"] = json.loads(d.get("filters") or "{}")
    d["questions"] = [dict(q, options=json.loads(q["options"])) for q in qs]
    return d


def list_surveys():
    c = db()
    rows = c.execute("""SELECT s.*,
        (SELECT COUNT(*) FROM survey_questions q WHERE q.survey_id=s.id) AS n_q,
        (SELECT COUNT(*) FROM survey_recipients r WHERE r.survey_id=s.id AND r.test=0) AS n_sent,
        (SELECT COUNT(*) FROM survey_recipients r WHERE r.survey_id=s.id AND r.test=0 AND r.status IN ('joined','done')) AS n_joined,
        (SELECT COUNT(*) FROM survey_recipients r WHERE r.survey_id=s.id AND r.test=0 AND r.status='done') AS n_done
        FROM surveys s ORDER BY s.id DESC""").fetchall()
    c.close()
    return [dict(r) for r in rows]


def survey_stats(sid):
    """Har bir savol bo'yicha variantlar soni + so'rovnomadan keyin Premium (to'lov) olganlar."""
    s = get_survey(sid)
    if not s:
        return None
    c = db()
    base = c.execute("""SELECT
        SUM(CASE WHEN test=0 THEN 1 ELSE 0 END) AS sent,
        SUM(CASE WHEN test=0 AND status IN ('joined','done') THEN 1 ELSE 0 END) AS joined,
        SUM(CASE WHEN test=0 AND status='done' THEN 1 ELSE 0 END) AS done
        FROM survey_recipients WHERE survey_id=?""", (sid,)).fetchone()
    paid_after = c.execute("""SELECT COUNT(DISTINCT p.telegram_id) FROM payments p JOIN survey_recipients r
        ON r.telegram_id=p.telegram_id AND r.survey_id=? AND r.test=0
        WHERE p.source='tolov' AND p.created_at >= r.sent_at""", (sid,)).fetchone()[0]
    out = {"survey": s, "sent": base["sent"] or 0, "joined": base["joined"] or 0, "done": base["done"] or 0,
           "paid_after": paid_after, "questions": []}
    for q in s["questions"]:
        rows = c.execute("SELECT options FROM survey_answers WHERE survey_id=? AND question_id=? AND telegram_id IN "
                         "(SELECT telegram_id FROM survey_recipients WHERE survey_id=? AND test=0)",
                         (sid, q["id"], sid)).fetchall()
        counts = [0] * len(q["options"])
        for r in rows:
            for x in (r["options"] or "").split(","):
                if x.strip().isdigit() and int(x) < len(counts):
                    counts[int(x)] += 1
        out["questions"].append({"q": q, "total": len(rows), "counts": counts})
    c.close()
    return out


def answer_rows(sid):
    """CSV uchun: har bir qatnashchi — har bir savolga javobi matn ko'rinishida."""
    s = get_survey(sid)
    c = db()
    recips = c.execute("""SELECT r.telegram_id, r.status, u.name, u.username FROM survey_recipients r
        LEFT JOIN users u ON u.telegram_id=r.telegram_id WHERE r.survey_id=? AND r.test=0 AND r.status IN ('joined','done')""",
                       (sid,)).fetchall()
    ans = {}
    for a in c.execute("SELECT * FROM survey_answers WHERE survey_id=?", (sid,)).fetchall():
        ans[(a["telegram_id"], a["question_id"])] = a["options"]
    c.close()
    head = ["Telegram ID", "Ism", "Username", "Holat"] + [q["text"] for q in s["questions"]]
    rows = []
    for r in recips:
        row = [r["telegram_id"], r["name"] or "", r["username"] or "", r["status"]]
        for q in s["questions"]:
            v = ans.get((r["telegram_id"], q["id"]))
            row.append("; ".join(q["options"][int(x)] for x in (v or "").split(",") if x.isdigit() and int(x) < len(q["options"])))
        rows.append(row)
    return head, rows


def set_status(sid, status):
    c = db()
    c.execute("UPDATE surveys SET status=?, sent_at=COALESCE(sent_at, CASE WHEN ?='sending' THEN datetime('now') END) WHERE id=?",
              (status, status, sid))
    c.commit(); c.close()


def add_recipient(sid, tid, test=False):
    """True — yangi qo'shildi (taklif yuborish kerak). Bir odamga bitta so'rovnoma bir marta."""
    c = db()
    if test:
        # Sinov: avvalgi sinov javoblari o'chadi, qaytadan boshlash mumkin
        c.execute("DELETE FROM survey_answers WHERE survey_id=? AND telegram_id=? AND telegram_id IN "
                  "(SELECT telegram_id FROM survey_recipients WHERE survey_id=? AND telegram_id=? AND test=1)", (sid, tid, sid, tid))
        c.execute("DELETE FROM survey_recipients WHERE survey_id=? AND telegram_id=? AND test=1", (sid, tid))
    cur = c.execute("INSERT OR IGNORE INTO survey_recipients (survey_id, telegram_id, test) VALUES (?,?,?)", (sid, tid, 1 if test else 0))
    c.commit(); c.close()
    return cur.rowcount > 0


def remove_recipient(sid, tid):
    """Taklif yetib bormadi (bot bloklangan va h.k.) — sanoqqa kirmasin."""
    c = db()
    c.execute("DELETE FROM survey_recipients WHERE survey_id=? AND telegram_id=? AND status='sent'", (sid, tid))
    c.commit(); c.close()


def join(sid, tid):
    """Tugma bosildi. Natija: ('ok', 1-savol) | ('already', joriy savol yoki None) | ('closed'|'none'|'not_invited', None)."""
    s = get_survey(sid)
    if not s or not s["questions"]:
        return "none", None
    c = db()
    r = c.execute("SELECT * FROM survey_recipients WHERE survey_id=? AND telegram_id=?", (sid, tid)).fetchone()
    if not r:
        c.close(); return "not_invited", None
    if s["status"] == "stopped" and not r["test"]:
        c.close(); return "closed", None
    if r["status"] != "sent":
        c.close()
        if r["status"] == "done":
            return "done", None
        return "already", s["questions"][r["q_index"]] if r["q_index"] < len(s["questions"]) else None
    c.execute("UPDATE survey_recipients SET status='joined', joined_at=datetime('now'), q_index=0 WHERE survey_id=? AND telegram_id=?",
              (sid, tid))
    c.commit(); c.close()
    return "ok", s["questions"][0]


def remember_poll(poll_id, sid, qid, tid):
    c = db()
    c.execute("INSERT OR REPLACE INTO survey_polls VALUES (?,?,?,?)", (str(poll_id), sid, qid, tid))
    c.commit(); c.close()


def record_answer(poll_id, tid, option_ids):
    """Poll javobi. Natija: (survey, keyingi_savol | None, tugadimi). Noma'lum poll — (None, None, False).
    Javob qaytarib olinsa (option_ids bo'sh) — javob o'chadi, keyingi savol yuborilmaydi."""
    c = db()
    p = c.execute("SELECT * FROM survey_polls WHERE poll_id=?", (str(poll_id),)).fetchone()
    if not p or p["telegram_id"] != tid:
        c.close(); return None, None, False
    sid, qid = p["survey_id"], p["question_id"]
    if not option_ids:
        c.execute("DELETE FROM survey_answers WHERE survey_id=? AND question_id=? AND telegram_id=?", (sid, qid, tid))
        c.commit(); c.close(); return None, None, False
    c.execute("INSERT OR REPLACE INTO survey_answers (survey_id,question_id,telegram_id,options) VALUES (?,?,?,?)",
              (sid, qid, tid, ",".join(str(int(x)) for x in option_ids)))
    c.commit(); c.close()
    s = get_survey(sid)
    ids = [q["id"] for q in s["questions"]]
    if qid not in ids:
        return s, None, False
    idx = ids.index(qid)
    c = db()
    r = c.execute("SELECT * FROM survey_recipients WHERE survey_id=? AND telegram_id=?", (sid, tid)).fetchone()
    if not r:
        c.close(); return s, None, False
    # Faqat joriy savolga javob keyingisini ochadi (eski poll'ni qayta bosish ikki marta yubormasin)
    if r["status"] == "done" or idx != r["q_index"]:
        c.close(); return s, None, False
    if idx + 1 < len(ids):
        c.execute("UPDATE survey_recipients SET q_index=? WHERE survey_id=? AND telegram_id=?", (idx + 1, sid, tid))
        c.commit(); c.close()
        return s, s["questions"][idx + 1], False
    c.execute("UPDATE survey_recipients SET status='done', done_at=datetime('now'), q_index=? WHERE survey_id=? AND telegram_id=?",
              (len(ids), sid, tid))
    c.commit(); c.close()
    return s, None, True


def take_reward(sid, tid):
    """Sovg'ani bir marta beradi. Natija: tugash sanasi | 'permanent' | None (sovg'a yo'q yoki berilgan)."""
    s = get_survey(sid)
    if not s or not s["reward_days"]:
        return None
    from payments_segments import extend_premium, add_payment
    c = db()
    r = c.execute("SELECT rewarded, test FROM survey_recipients WHERE survey_id=? AND telegram_id=?", (sid, tid)).fetchone()
    if not r or r["rewarded"] or r["test"]:
        c.close(); return None
    c.execute("UPDATE survey_recipients SET rewarded=1 WHERE survey_id=? AND telegram_id=?", (sid, tid))
    until = extend_premium(tid, s["reward_days"], c=c)
    add_payment(tid, "sovga", days=s["reward_days"], note=f"So'rovnoma: {s['title']}", c=c)
    c.commit(); c.close()
    return until or "permanent"


# ===================== RASM =====================
def image_ext(data):
    """Faqat JPG / PNG / WEBP qabul qilinadi (fayl boshidagi belgilardan aniqlanadi)."""
    if data[:3] == b"\xff\xd8\xff":
        return "jpg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


def set_photo(sid, data):
    """(True, '') | (False, xato matni)."""
    if not data:
        return False, "Rasm bo'sh."
    if len(data) > PHOTO_MAX_BYTES:
        return False, "Rasm 10 MB dan katta — kichikroq rasm tanlang."
    ext = image_ext(data)
    if not ext:
        return False, "Faqat JPG, PNG yoki WEBP rasm yuklash mumkin."
    os.makedirs(MEDIA_DIR, exist_ok=True)
    old = (get_survey(sid) or {}).get("photo_path")
    path = os.path.join(MEDIA_DIR, f"survey_{sid}_{int(time.time())}.{ext}")
    with open(path, "wb") as f:
        f.write(data)
    c = db(); c.execute("UPDATE surveys SET photo_path=?, photo_file_id=NULL WHERE id=?", (path, sid)); c.commit(); c.close()
    _rm(old)
    return True, ""


def clear_photo(sid):
    old = (get_survey(sid) or {}).get("photo_path")
    c = db(); c.execute("UPDATE surveys SET photo_path=NULL, photo_file_id=NULL WHERE id=?", (sid,)); c.commit(); c.close()
    _rm(old)


def copy_photo(src_sid, dst_sid):
    s = get_survey(src_sid) or {}
    p = s.get("photo_path")
    if p and os.path.exists(p):
        with open(p, "rb") as f:
            set_photo(dst_sid, f.read())
    if s.get("photo_file_id"):
        c = db(); c.execute("UPDATE surveys SET photo_file_id=? WHERE id=?", (s["photo_file_id"], dst_sid)); c.commit(); c.close()


def has_photo(s):
    return bool(s.get("photo_file_id") or (s.get("photo_path") and os.path.exists(s["photo_path"])))


def text_limit(s):
    return CAPTION_MAX if has_photo(s) else TEXT_MAX


def _rm(p):
    try:
        if p and os.path.exists(p) and os.path.dirname(os.path.abspath(p)) == os.path.abspath(MEDIA_DIR):
            os.remove(p)
    except OSError:
        pass


# ===================== YUBORISH =====================
def _post(method, **kw):
    import requests
    try:
        r = requests.post(f"https://api.telegram.org/bot{os.environ.get('TELEGRAM_TOKEN', '')}/{method}", json=kw, timeout=15)
        return r.json()
    except Exception as e:
        return {"ok": False, "description": str(e)}


def _post_file(method, files, **kw):
    import requests
    try:
        data = {k: (json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v) for k, v in kw.items()}
        r = requests.post(f"https://api.telegram.org/bot{os.environ.get('TELEGRAM_TOKEN', '')}/{method}",
                          data=data, files=files, timeout=60)
        return r.json()
    except Exception as e:
        return {"ok": False, "description": str(e)}


def _send_photo(s, tid, markup):
    """Avval saqlangan file_id bilan (tez, qayta yuklamaydi); bo'lmasa fayldan yuklab, file_id ni saqlab qo'yadi."""
    fid = s.get("photo_file_id")
    if not fid:
        c = db(); row = c.execute("SELECT photo_file_id FROM surveys WHERE id=?", (s["id"],)).fetchone(); c.close()
        fid = row and row[0]
    if fid:
        r = _post("sendPhoto", chat_id=tid, photo=fid, caption=s["intro_text"], reply_markup=markup)
        if r.get("ok") or not (s.get("photo_path") and os.path.exists(s["photo_path"])):
            return r
    with open(s["photo_path"], "rb") as f:
        r = _post_file("sendPhoto", {"photo": (os.path.basename(s["photo_path"]), f)},
                       chat_id=tid, caption=s["intro_text"], reply_markup=markup)
    try:
        sizes = r["result"]["photo"]
        new_fid = max(sizes, key=lambda x: x.get("file_size", 0) or x.get("width", 0))["file_id"]
        c = db(); c.execute("UPDATE surveys SET photo_file_id=? WHERE id=?", (new_fid, s["id"])); c.commit(); c.close()
        s["photo_file_id"] = new_fid
    except (KeyError, TypeError, ValueError):
        pass
    return r


def invite_markup(s):
    return {"inline_keyboard": [[{"text": s["button_text"] or "Qatnashaman", "callback_data": f"sv:{s['id']}"}]]}


def send_invite(s, tid, test=False):
    """Faqat taklif xabari (tugma bilan). Savollar tugma bosilgandagina boradi."""
    if not add_recipient(s["id"], tid, test=test):
        return True  # allaqachon taklif qilingan
    global last_error
    last_error = ""
    if has_photo(s):
        r = _send_photo(s, tid, invite_markup(s))
    else:
        r = _post("sendMessage", chat_id=tid, text=s["intro_text"], reply_markup=invite_markup(s))
    if not r.get("ok"):
        last_error = str(r.get("description") or "")
        remove_recipient(s["id"], tid)
        return False
    return True


def send_all(sid):
    """Segmentdagi hammaga taklif. Telegram cheklovi ~30 xabar/soniya — biz 20 tadan oshmaymiz."""
    from payments_segments import segment_ids
    s = get_survey(sid)
    try:
        for tid in segment_ids(s["filters"]):
            cur = get_survey(sid)
            if cur and cur["status"] == "stopped":
                return
            send_invite(s, tid)
            time.sleep(0.05)
    finally:
        cur = get_survey(sid)
        if cur and cur["status"] == "sending":
            set_status(sid, "active")


def start_sending(sid):
    """Fon oqimida yuborishni boshlaydi (adminkadan darhol yoki rejalashtiruvchidan)."""
    set_status(sid, "sending")
    threading.Thread(target=send_all, args=(sid,), daemon=True).start()


def schedule(sid, when):
    """when: 'YYYY-MM-DDTHH:MM' yoki 'YYYY-MM-DD HH:MM' (Toshkent vaqti). Natija: (True, matn) | (False, xato)."""
    try:
        dt = datetime.strptime((when or "").strip().replace("T", " ")[:16], "%Y-%m-%d %H:%M")
    except ValueError:
        return False, "Sana va vaqtni to'g'ri kiriting."
    if dt <= now_tashkent() + timedelta(minutes=1):
        return False, "Rejalashtirilgan vaqt hozirdan keyin bo'lishi kerak (Toshkent vaqti)."
    c = db()
    c.execute("UPDATE surveys SET status='scheduled', scheduled_at=? WHERE id=?", (dt.strftime("%Y-%m-%d %H:%M"), sid))
    c.commit(); c.close()
    return True, dt.strftime("%d.%m.%Y %H:%M")


def unschedule(sid):
    c = db()
    c.execute("UPDATE surveys SET status='draft', scheduled_at=NULL WHERE id=? AND status='scheduled'", (sid,))
    c.commit(); c.close()


def run_due_schedules():
    """Rejalashtiruvchi har daqiqada chaqiradi: vaqti kelgan so'rovnomalarni yuboradi."""
    now = now_tashkent().strftime("%Y-%m-%d %H:%M")
    c = db()
    rows = c.execute("SELECT id FROM surveys WHERE status='scheduled' AND scheduled_at <= ?", (now,)).fetchall()
    # Ikki marta ishga tushmasligi uchun avval holatni almashtiramiz
    started = []
    for r in rows:
        cur = c.execute("UPDATE surveys SET status='sending', sent_at=datetime('now') WHERE id=? AND status='scheduled'", (r["id"],))
        if cur.rowcount:
            started.append(r["id"])
    c.commit(); c.close()
    for sid in started:
        threading.Thread(target=send_all, args=(sid,), daemon=True).start()
    return started
