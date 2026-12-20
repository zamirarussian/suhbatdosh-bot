import os
import logging
import requests
from datetime import datetime, date, timedelta
from apscheduler.schedulers.background import BackgroundScheduler
from database import gs, get_users_for_broadcast

logger = logging.getLogger(__name__)
TOKEN = os.environ.get("TELEGRAM_TOKEN", "")


def tg_send(chat_id, text="", media_type="", file_id="", reply_markup=None):
    base = f"https://api.telegram.org/bot{TOKEN}"
    try:
        if media_type == "photo" and file_id:
            requests.post(f"{base}/sendPhoto", json={"chat_id":chat_id,"photo":file_id,"caption":text}, timeout=10)
        elif media_type == "video" and file_id:
            requests.post(f"{base}/sendVideo", json={"chat_id":chat_id,"video":file_id,"caption":text}, timeout=10)
        elif media_type == "audio" and file_id:
            requests.post(f"{base}/sendAudio", json={"chat_id":chat_id,"audio":file_id,"caption":text}, timeout=10)
        elif media_type == "voice" and file_id:
            requests.post(f"{base}/sendVoice", json={"chat_id":chat_id,"voice":file_id,"caption":text}, timeout=10)
        elif text:
            payload = {"chat_id": chat_id, "text": text, "parse_mode": "HTML"}
            if reply_markup:
                payload["reply_markup"] = reply_markup
            requests.post(f"{base}/sendMessage", json=payload, timeout=10)
    except Exception as e:
        logger.error(f"tg_send {chat_id}: {e}")


def daily_message():
    if gs("daily_enabled") != "1":
        return
    send_time = gs("daily_time") or "09:00"
    if datetime.now().strftime("%H:%M") != send_time:
        return
    text = gs("daily_text") or ""
    mt = gs("daily_media_type") or ""
    mid = gs("daily_media_file_id") or ""
    target = gs("daily_target") or "all"
    tids = get_users_for_broadcast(target)
    for tid in tids:
        tg_send(tid, text, mt, mid)
    logger.info(f"Kundalik xabar: {len(tids)} ta")


PREMIUM_LINK = "https://t.me/m/06u2bDsNM2Ri"


def check_trial_expired():
    """Sinov (bepul davr) tugagan foydalanuvchilarga Premium taklifini O'ZI yuboradi (bir martadan)."""
    from database import db
    conn = db()
    users = conn.execute(
        "SELECT telegram_id, status, trial_start, trial_days, trial_notified FROM users "
        "WHERE status IN ('trial','expired') "
        "AND telegram_id NOT IN (SELECT telegram_id FROM promo_redemptions)").fetchall()
    text = gs("trial_expired_text") or "Bepul davringiz tugadi. Premiumga o'ting."
    link = gs("premium_link") or PREMIUM_LINK
    kb = {"inline_keyboard": [[{"text": "⭐ Premium olish", "url": link}]]}
    sent = 0
    for u in users:
        if u["trial_notified"]:
            continue
        try:
            start = datetime.strptime(u["trial_start"], "%Y-%m-%d").date()
            ended = date.today() > start + timedelta(days=u["trial_days"] or 7)
            if u["status"] == "expired" or ended:
                conn.execute("UPDATE users SET status='expired', trial_notified=1 WHERE telegram_id=?", (u["telegram_id"],))
                tg_send(u["telegram_id"], text, reply_markup=kb)
                sent += 1
        except Exception as e:
            logger.error(f"trial check: {e}")
    conn.commit()
    conn.close()
    if sent:
        logger.info(f"Sinov tugadi xabari: {sent} ta")


def check_promo_expiry():
    """Promokod bilan olingan Premium: oxirgi kunda eslatma, tugagach taklif (bir martadan)."""
    from database import db
    conn = db()
    today = date.today()
    link = gs("premium_link") or PREMIUM_LINK
    kb = {"inline_keyboard": [[{"text": "⭐ Premium olish", "url": link}]]}
    rows = conn.execute("SELECT r.id, r.telegram_id, r.premium_until, r.notified, r.reminded FROM promo_redemptions r").fetchall()
    for r in rows:
        try:
            until = datetime.strptime(r["premium_until"], "%Y-%m-%d").date()
            if until == today and not r["reminded"]:
                tg_send(r["telegram_id"], "⏳ Promokod bilan olgan Premium muddatingiz bugun tugaydi. Davom ettirish uchun 👇", reply_markup=kb)
                conn.execute("UPDATE promo_redemptions SET reminded=1 WHERE id=?", (r["id"],))
            elif today > until and not r["notified"]:
                conn.execute("UPDATE users SET status='expired', premium_until=NULL, premium_ended=? WHERE telegram_id=? "
                             "AND status='premium' AND premium_until IS NOT NULL AND premium_until < ?",
                             (str(today), r["telegram_id"], str(today)))
                u = conn.execute("SELECT status FROM users WHERE telegram_id=?", (r["telegram_id"],)).fetchone()
                if u and u["status"] == "expired":
                    tg_send(r["telegram_id"], gs("promo_expired_text") or "Premium muddatingiz tugadi.", reply_markup=kb)
                conn.execute("UPDATE promo_redemptions SET notified=1 WHERE id=?", (r["id"],))
        except Exception as e:
            logger.error(f"promo expiry: {e}")
    conn.commit()
    conn.close()


def run_scheduled_surveys():
    """Rejalashtirilgan so'rovnomalar: vaqti kelsa taklif xabarlari yuboriladi."""
    try:
        from surveys import run_due_schedules
        started = run_due_schedules()
        if started:
            logger.info(f"Rejalashtirilgan so'rovnoma(lar) yuborilmoqda: {started}")
    except Exception as e:
        logger.error(f"run_scheduled_surveys: {e}")


def start_scheduler():
    s = BackgroundScheduler()
    s.add_job(daily_message, "interval", minutes=1)
    s.add_job(check_trial_expired, "interval", hours=1)
    s.add_job(check_promo_expiry, "interval", hours=1)
    s.add_job(run_scheduled_surveys, "interval", minutes=1)
    s.start()
    logger.info("Scheduler ishga tushdi")
    return s
