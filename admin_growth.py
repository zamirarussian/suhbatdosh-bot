"""Adminka: So'rovnomalar, Segmentlar (filtr paneli), to'lov manbasi va mini ilova uchun Lug'atlarim API.
admin.py oxirida import qilinadi va o'sha `app` ga yo'llarni qo'shadi."""
import csv
import hashlib
import hmac
import io
import json
import os
import threading
import time
from urllib.parse import parse_qsl, quote

from flask import request, redirect, jsonify, Response

from admin import app, lr, pg, TOKEN, _h
from database import get_user, list_promos, db
import payments_segments as PS
import surveys as SV
import words as W

TG = f"https://api.telegram.org/bot{TOKEN}"


def esc(x):
    return _h.escape(str(x if x is not None else ""))


# ======================================================================
#  SEGMENT FILTR PANELI (Xabar yuborish va So'rovnoma sahifalarida bir xil)
# ======================================================================
CHIP_CSS = """<style>
.sg-g{margin-bottom:16px}.sg-g h4{margin:0 0 8px;font-size:13px;font-weight:600;color:#2b3245}
.sg-chips{display:flex;flex-wrap:wrap;gap:8px}
.sg-chip{min-height:36px;padding:0 14px;border-radius:999px;border:1px solid #c9d2e4;background:#fff;color:#2b3245;font:500 13px inherit;cursor:pointer}
.sg-chip.on{background:#1f54e0;border-color:#1f54e0;color:#fff;font-weight:600}
.sg-row{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:12px}
.sg-ans{display:flex;align-items:center;gap:8px;border:1px solid #d5dcea;border-radius:8px;padding:8px 10px;margin-bottom:8px;font-size:13px}
.sg-ans span{flex:1}.sg-ans button{border:0;background:none;cursor:pointer;font-size:16px;color:#7a8398;min-width:32px;min-height:32px}
.sg-bar{position:sticky;bottom:0;background:#fff;border:1px solid #e3e8f2;border-radius:12px;padding:12px 16px;display:flex;align-items:center;gap:12px;flex-wrap:wrap;box-shadow:0 -4px 14px rgba(20,30,60,.06);margin-top:8px}
.sg-bar b{font-size:22px}.sg-bar a{font-weight:600;color:#1f54e0;text-decoration:none;font-size:13px}
.sg-note{font-size:12px;color:#5f6880;line-height:1.45}
</style>"""


def _chips(group, items, sel):
    return '<div class="sg-chips">' + "".join(
        f'<button type="button" class="sg-chip{" on" if v in sel else ""}" data-g="{group}" data-v="{v}">{esc(l)}</button>'
        for v, l in items) + "</div>"


def _sel(name, items, cur):
    return f'<select data-k="{name}">' + "".join(
        f'<option value="{esc(v)}"{" selected" if str(cur or "") == str(v) else ""}>{esc(l)}</option>' for v, l in items) + "</select>"


def survey_choices():
    """So'rovnoma javobi sharti uchun: yuborilgan so'rovnomalar va ularning savol/variantlari."""
    out = []
    for s in SV.list_surveys():
        if s["status"] == "draft":
            continue
        full = SV.get_survey(s["id"])
        out.append({"id": s["id"], "title": s["title"],
                    "qs": [{"id": q["id"], "t": q["text"], "o": q["options"]} for q in full["questions"]]})
    return out


def seg_widget(f=None, field="filters"):
    f = f or {}
    promos = [("", "Farqi yo'q"), ("*", "Har qanday promokod")] + [(p["code"], p["code"]) for p in list_promos()]
    data = json.dumps(survey_choices(), ensure_ascii=False).replace("</", "<\\/")
    return CHIP_CSS + f"""
<div id="sgw">
<input type="hidden" name="{field}" id="sg-val" value="{esc(json.dumps(f, ensure_ascii=False))}">
<a href="/admin/segments" style="display:flex;justify-content:space-between;align-items:center;min-height:44px;padding:0 14px;border-radius:10px;background:#eaf0fd;color:#1f54e0;font-weight:600;font-size:13px;text-decoration:none;margin-bottom:16px">Tayyor segmentdan tanlash <span>›</span></a>
<div class="sg-g"><h4>To'lov holati</h4>{_chips("pay", [("never","Hech to'lamagan"),("paid","To'lagan"),("promo","Promokod bilan"),("gift","Sovg'a olgan")], f.get("pay") or [])}</div>
<div class="sg-g"><h4>Hozirgi holati</h4>{_chips("status", [("premium","Premium faol"),("noaccess","Dostupi yo'q"),("trial","Sinovda")], f.get("status") or [])}
<div style="margin-top:10px;max-width:320px"><label class="muted">Premium tugashi</label>{_sel("prem_end", [("","Farqi yo'q"),("3","3 kun ichida tugaydi"),("7","7 kun ichida tugaydi"),("14","14 kun ichida tugaydi"),("ended30","Oxirgi 30 kunda tugagan")], f.get("prem_end"))}</div></div>
<div class="sg-g"><h4>Oxirgi faollik</h4>{_chips("active", [("today","Bugun yozgan"),("idle3","3+ kun yo'q"),("idle7","7+ kun yo'q"),("idle14","14+ kun yo'q"),("recent30","Oxirgi 30 kunda kirgan")], f.get("active") or [])}</div>
<div class="sg-g"><h4>Faollik darajasi</h4><div class="sg-row">
<div><label class="muted">Yozgan xabari, kamida</label><input data-k="min_msgs" type="number" min="0" placeholder="masalan 10" value="{esc(f.get('min_msgs') or '')}"></div>
<div><label class="muted">Streak, kamida</label><input data-k="min_streak" type="number" min="0" placeholder="masalan 5" value="{esc(f.get('min_streak') or '')}"></div>
</div></div>
<div class="sg-g"><h4>Botda nima qilgan</h4>{_chips("did", [("daily","Ilovadan dars"),("topic","Mavzu tanlagan"),("free","Erkin suhbat"),("exam","Imtihon")], f.get("did") or [])}
<div style="margin-top:8px">{_chips("level", [("A1","A1"),("B1","B1")], f.get("level") or [])}</div></div>
<div class="sg-g"><h4>Manba va sana</h4><div class="sg-row">
<div><label class="muted">Promokod</label>{_sel("promo", promos, f.get("promo"))}</div>
<div><label class="muted">Botga qo'shilgan</label>{_sel("joined", [("","Istalgan vaqt"),("7","Oxirgi 7 kunda"),("30","Oxirgi 30 kunda"),("90","Oxirgi 90 kunda")], f.get("joined"))}</div>
<div><label class="muted">Dostupsiz yozishga urinish</label>{_sel("denied", [("","Farqi yo'q"),("7","Oxirgi 7 kunda"),("30","Oxirgi 30 kunda")], f.get("denied"))}</div>
</div></div>
<div class="sg-g"><h4>So'rovnoma javobi</h4><div id="sg-ans"></div>
<div class="sg-row" id="sg-ans-add" style="align-items:end">
<div><label class="muted">So'rovnoma</label><select id="sg-s"></select></div>
<div><label class="muted">Savol</label><select id="sg-q"></select></div>
<div><label class="muted">Javob</label><select id="sg-o"></select></div>
<div><button type="button" class="btn bo" id="sg-add" style="min-height:36px;width:100%">+ Shart qo'shish</button></div>
</div></div>
<div class="sg-note">Bir guruh ichidagi variantlar «yoki», guruhlar o'zaro «va» bilan birlashadi. Bloklanganlar hech qachon kirmaydi.</div>
<div class="sg-bar"><div><b id="sg-n">…</b> <span class="muted">kishi tanlandi</span></div><span style="flex:1"></span>
<a href="#" id="sg-list" target="_blank">Ro'yxat</a><a href="#" id="sg-csv">CSV</a><a href="#" id="sg-clear" style="color:#7a8398">Tozalash</a></div>
</div>
<script>
(function(){{
var SURV={data};
var box=document.getElementById('sgw'), val=document.getElementById('sg-val');
var F={{}}; try{{F=JSON.parse(val.value||'{{}}')}}catch(e){{F={{}}}}
F.answers=F.answers||[];
function enc(){{return encodeURIComponent(JSON.stringify(F));}}
var tmr=null;
function sync(){{
  box.querySelectorAll('[data-k]').forEach(function(el){{ if(el.value) F[el.dataset.k]=el.value; else delete F[el.dataset.k]; }});
  val.value=JSON.stringify(F);
  document.getElementById('sg-list').href='/admin/segment/list?f='+enc();
  document.getElementById('sg-csv').href='/admin/segment/csv?f='+enc();
  clearTimeout(tmr); tmr=setTimeout(function(){{
    fetch('/admin/segment/count',{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify(F)}})
      .then(function(r){{return r.json()}}).then(function(j){{
        document.getElementById('sg-n').textContent=j.count;
        document.dispatchEvent(new CustomEvent('sg-count',{{detail:j.count}}));
      }});
  }},250);
}}
box.querySelectorAll('.sg-chip').forEach(function(b){{
  b.addEventListener('click',function(){{
    var g=b.dataset.g, v=b.dataset.v; F[g]=F[g]||[];
    var i=F[g].indexOf(v); if(i<0)F[g].push(v); else F[g].splice(i,1);
    if(!F[g].length) delete F[g];
    b.classList.toggle('on'); sync();
  }});
}});
box.querySelectorAll('[data-k]').forEach(function(el){{ el.addEventListener('change',sync); el.addEventListener('input',sync); }});
var sS=document.getElementById('sg-s'), sQ=document.getElementById('sg-q'), sO=document.getElementById('sg-o');
function fillS(){{ sS.innerHTML=SURV.map(function(s){{return '<option value="'+s.id+'">'+esc(s.title)+'</option>'}}).join(''); fillQ(); }}
function curS(){{ return SURV.filter(function(s){{return String(s.id)===sS.value}})[0]; }}
function fillQ(){{ var s=curS(); sQ.innerHTML=s?s.qs.map(function(q,i){{return '<option value="'+q.id+'">'+(i+1)+'. '+esc(q.t)+'</option>'}}).join(''):''; fillO(); }}
function curQ(){{ var s=curS(); return s?s.qs.filter(function(q){{return String(q.id)===sQ.value}})[0]:null; }}
function fillO(){{ var q=curQ(); sO.innerHTML=q?q.o.map(function(o,i){{return '<option value="'+i+'">'+esc(o)+'</option>'}}).join(''):''; }}
function esc(t){{return String(t).replace(/[&<>"]/g,function(c){{return {{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}}[c]}})}}
function label(a){{
  for(var i=0;i<SURV.length;i++){{ if(SURV[i].id==a.s){{ var qs=SURV[i].qs; for(var j=0;j<qs.length;j++){{ if(qs[j].id==a.q) return esc(SURV[i].title)+' · '+(j+1)+'-savol: <b>'+esc(qs[j].o[a.o]||'?')+'</b>'; }} }} }}
  return 'So\\'rovnoma #'+a.s;
}}
function drawAns(){{
  document.getElementById('sg-ans').innerHTML=F.answers.map(function(a,i){{return '<div class="sg-ans"><span>'+label(a)+'</span><button type="button" aria-label="Olib tashlash" data-i="'+i+'">✕</button></div>'}}).join('');
  document.querySelectorAll('#sg-ans button').forEach(function(b){{ b.onclick=function(){{ F.answers.splice(+b.dataset.i,1); drawAns(); sync(); }}; }});
}}
sS.onchange=fillQ; sQ.onchange=fillO;
document.getElementById('sg-add').onclick=function(){{ if(!sO.value&&sO.value!=='0')return; F.answers.push({{s:+sS.value,q:+sQ.value,o:+sO.value}}); drawAns(); sync(); }};
document.getElementById('sg-clear').onclick=function(e){{ e.preventDefault(); location.href=location.pathname; }};
if(!SURV.length) document.getElementById('sg-ans-add').innerHTML='<div class="muted">Hali yuborilgan so\\'rovnoma yo\\'q.</div>';
else fillS();
drawAns(); sync();
}})();
</script>"""


@app.route("/admin/segment/count", methods=["POST"])
@lr
def segment_count():
    f = request.get_json(force=True, silent=True) or {}
    return jsonify({"count": len(PS.segment_ids(f))})


@app.route("/admin/segment/list")
@lr
def segment_list():
    f = PS.parse_filters(request.args.get("f"))
    rows = PS.segment_rows(f, limit=1000)
    st = {"premium": "Premium", "expired": "Dostupsiz", "trial": "Sinov", "blocked": "Bloklangan"}
    src = PS.SOURCES
    tr = "".join(
        f"<tr><td>{esc(r['name'] or '—')}<div class='muted'>@{esc(r['username'] or '')}</div></td><td>{r['telegram_id']}</td>"
        f"<td>{st.get(r['status'], r['status'])}{(' · ' + esc(r['premium_until'])) if r['premium_until'] else ''}</td>"
        f"<td>{', '.join(src.get(x, x) for x in (r['sources'] or '').split(',') if x) or '—'}</td>"
        f"<td>{r['msgs']}</td><td>{r['streak'] or 0}</td><td>{esc(r['last_active'] or '—')}</td>"
        f"<td><a class='btn bo bs' href='/admin/chats?u={r['telegram_id']}'>Suhbat</a></td></tr>" for r in rows)
    content = f"""<div class="tt">Segment ro'yxati · {len(rows)} kishi</div>
    <div class="card"><div class="ch"><span>Tanlanganlar</span><a class="btn bo bs" href="/admin/segment/csv?f={quote(json.dumps(f, ensure_ascii=False))}">CSV yuklab olish</a></div>
    <div class="cb" style="padding:0;overflow-x:auto"><table><thead><tr><th>Ism</th><th>ID</th><th>Holat</th><th>Manba</th><th>Xabarlar</th><th>Streak</th><th>Oxirgi</th><th></th></tr></thead>
    <tbody>{tr or '<tr><td colspan=8 class="muted">Hech kim topilmadi</td></tr>'}</tbody></table></div></div>"""
    return pg(content, "seg")


def _csv(name, head, rows):
    buf = io.StringIO()
    buf.write("\ufeff")  # Excel kirill/o'zbek harflarini to'g'ri ochishi uchun
    w = csv.writer(buf, delimiter=";")
    w.writerow(head)
    w.writerows(rows)
    return Response(buf.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": f"attachment; filename={name}"})


@app.route("/admin/segment/csv")
@lr
def segment_csv():
    f = PS.parse_filters(request.args.get("f"))
    rows = PS.segment_rows(f)
    return _csv("segment.csv", ["Telegram ID", "Ism", "Username", "Holat", "Premium gacha", "Manba", "Xabarlar", "Streak", "Oxirgi faollik", "Qo'shilgan"],
                [[r["telegram_id"], r["name"] or "", r["username"] or "", r["status"], r["premium_until"] or "",
                  r["sources"] or "", r["msgs"], r["streak"] or 0, r["last_active"] or "", r["created_at"] or ""] for r in rows])


@app.route("/admin/segments")
@lr
def segments_page():
    cards = ""
    for key, title, desc, offer, f in PS.PRESETS:
        n = len(PS.segment_ids(f))
        cards += f"""<a href="/admin/broadcast?preset={key}" style="display:flex;gap:14px;align-items:center;background:#fff;border:1px solid #e3e8f2;border-radius:12px;padding:14px 16px;margin-bottom:10px;color:#141a2b;text-decoration:none">
        <div style="flex:1;min-width:0"><div style="font-size:15px;font-weight:700">{esc(title)}</div>
        <div class="muted" style="font-size:13px;margin-top:3px">{esc(desc)}</div>
        <div style="font-size:12px;font-weight:600;color:#8a4b00;margin-top:6px">{esc(offer)}</div></div>
        <div style="text-align:right"><div style="font-size:22px;font-weight:700">{n}</div><div class="muted">kishi</div></div></a>"""
    # So'rovnoma javoblari bo'yicha tayyor segmentlar
    extra = ""
    for s in SV.list_surveys():
        if s["status"] == "draft" or not s["n_joined"]:
            continue
        st = SV.survey_stats(s["id"])
        q0 = st["questions"][0] if st["questions"] else None
        if not q0:
            continue
        for i, cnt in enumerate(q0["counts"]):
            if cnt:
                f = {"answers": [{"s": s["id"], "q": q0["q"]["id"], "o": i}]}
                extra += f"""<a href="/admin/broadcast?f={quote(json.dumps(f))}" style="display:flex;gap:14px;align-items:center;background:#fff;border:1px solid #e3e8f2;border-radius:12px;padding:12px 16px;margin-bottom:8px;color:#141a2b;text-decoration:none">
                <div style="flex:1"><div style="font-size:14px;font-weight:600">{esc(s['title'])} → «{esc(q0['q']['options'][i])}»</div></div>
                <div style="font-weight:700">{cnt}</div></a>"""
    extra_block = ('<div class="tt" style="font-size:16px;margin-top:24px">So\'rovnoma javoblari bo\'yicha</div>' + extra) if extra else ''
    content = f"""<div class="tt">Tayyor segmentlar</div>
    <p class="muted" style="font-size:13px;margin:-8px 0 16px">Bittasini bosing — «Xabar yuborish» sahifasida filtrlar o'zi qo'yiladi, xohlasangiz o'zgartirasiz.</p>
    <div style="max-width:720px">{cards}
    {extra_block}</div>"""
    return pg(content, "seg")


# ======================================================================
#  SO'ROVNOMALAR
# ======================================================================
STATUS_UZ = {"draft": ("Qoralama", "#4a5368", "#eef0f5"), "scheduled": ("Rejalashtirilgan", "#1f54e0", "#eaf0fd"),
             "sending": ("Yuborilmoqda", "#8a4b00", "#fff1e0"),
             "active": ("Ketyapti", "#0d6b47", "#e2f5ec"), "stopped": ("To'xtatilgan", "#4a5368", "#eef0f5")}


def _pill(status):
    t, c, b = STATUS_UZ.get(status, (status, "#4a5368", "#eef0f5"))
    return f'<span style="font-size:12px;font-weight:600;color:{c};background:{b};padding:4px 10px;border-radius:999px">{t}</span>'


def _fmt_dt(v):
    try:
        from datetime import datetime as _dt
        return _dt.strptime(v[:16], "%Y-%m-%d %H:%M").strftime("%d.%m.%Y %H:%M")
    except (TypeError, ValueError):
        return esc(v or "")


EMPTY_SURVEYS = '<div class="card" style="max-width:720px"><div class="cb muted">Hali so\'rovnoma yo\'q.</div></div>'


@app.route("/admin/surveys")
@lr
def surveys_page():
    items = ""
    for s in SV.list_surveys():
        sent = s["n_sent"] or 0
        pj = round(100 * (s["n_joined"] or 0) / sent) if sent else 0
        pd = round(100 * (s["n_done"] or 0) / sent) if sent else 0
        main_btn = (f'<a class="btn bp" href="/admin/surveys/{s["id"]}/results">Natijalar</a>' if s['status'] not in ('draft', 'scheduled')
                    else f'<a class="btn bp" href="/admin/surveys/{s["id"]}">Tahrirlash</a>')
        if s['status'] == 'scheduled' and s.get('scheduled_at'):
            when = '⏰ ' + _fmt_dt(s['scheduled_at']) + ' da yuboriladi (Toshkent vaqti)'
        else:
            when = esc((s['sent_at'] or s['created_at'] or '')[:10])
        stop_btn = ('<form method="POST" action="/admin/surveys/%d/stop" style="margin:0" '
                    'onsubmit="return confirm(\'So\\\'rovnoma to\\\'xtatilsinmi? Yangi qatnashuvchi qabul qilinmaydi.\')">'
                    '<button class="btn bo">To\'xtatish</button></form>' % s["id"]) if s['status'] in ('active', 'sending') else ''
        items += f"""<div class="card" style="max-width:720px"><div class="cb">
        <div style="display:flex;justify-content:space-between;gap:10px;align-items:flex-start"><div style="font-size:16px;font-weight:700">{esc(s['title'])}</div>{_pill(s['status'])}</div>
        <div class="muted" style="font-size:13px;margin:6px 0 12px">{s['n_q']} ta savol · {when}</div>
        <div style="display:grid;grid-template-columns:repeat(3,1fr);gap:8px">
        <div><div style="font-size:20px;font-weight:700">{sent}</div><div class="muted">taklif yuborildi</div></div>
        <div><div style="font-size:20px;font-weight:700">{s['n_joined'] or 0}</div><div class="muted">qatnashdi · {pj}%</div></div>
        <div><div style="font-size:20px;font-weight:700">{s['n_done'] or 0}</div><div class="muted">oxirigacha · {pd}%</div></div></div>
        <div style="height:6px;background:#e8edf7;border-radius:3px;margin:12px 0"><div style="width:{pd}%;height:6px;background:#1f54e0;border-radius:3px"></div></div>
        <div style="display:flex;gap:8px;flex-wrap:wrap">
        {main_btn}
        <form method="POST" action="/admin/surveys/{s['id']}/copy" style="margin:0"><button class="btn bo">Nusxa</button></form>
        {stop_btn}
        </div></div></div>"""
    content = f"""<div class="tt">So'rovnomalar</div>
    <a class="btn bp" href="/admin/surveys/new" style="margin-bottom:16px">+ Yangi so'rovnoma</a>
    {items or EMPTY_SURVEYS}"""
    return pg(content, "surv")


EDITOR_CSS = """<style>
.qcard{border:1px solid #e3e8f2;border-radius:12px;padding:14px;margin-bottom:12px;background:#fff}
.qcard .qh{display:flex;align-items:center;gap:8px;margin-bottom:10px}
.qcard .qn{font-size:12px;font-weight:700;color:#1f54e0;background:#eaf0fd;padding:4px 10px;border-radius:999px}
.opt{display:flex;gap:8px;align-items:center;margin-bottom:8px}.opt input{flex:1}
.ibtn{border:0;background:none;cursor:pointer;min-width:36px;min-height:36px;font-size:16px;color:#7a8398}
.cnt{font-size:11px;color:#7a8398;text-align:right}.cnt.bad{color:#c42b3a;font-weight:600}
.info{display:flex;gap:10px;background:#eaf0fd;border-radius:10px;padding:12px;font-size:13px;color:#1d3a7a;line-height:1.45;margin-bottom:14px}
</style>"""


def _parse_questions(form):
    raw = form.get("questions_json") or "[]"
    try:
        data = json.loads(raw)
    except ValueError:
        data = []
    out = []
    for q in data:
        t = str(q.get("t") or "").strip()
        opts = [str(o).strip() for o in (q.get("o") or []) if str(o).strip()]
        out.append((t, opts, bool(q.get("m"))))
    return out


@app.route("/admin/surveys/new", methods=["GET", "POST"])
@app.route("/admin/surveys/<int:sid>", methods=["GET", "POST"])
@lr
def survey_edit(sid=None):
    s = SV.get_survey(sid) if sid else None
    if sid and not s:
        return redirect("/admin/surveys")
    locked = bool(s and s["status"] not in ("draft", "scheduled"))
    msg = ""
    if request.method == "POST" and not locked:
        title = (request.form.get("title") or "").strip() or "So'rovnoma"
        intro = (request.form.get("intro") or "").strip()
        button = (request.form.get("button") or "").strip()[:60] or "Qatnashaman"
        thanks = (request.form.get("thanks") or "").strip()
        reward = request.form.get("reward") or "0"
        f = PS.parse_filters(request.form.get("filters"))
        qs = _parse_questions(request.form)
        errs = SV.validate_questions(qs)
        if not intro:
            errs.insert(0, "Taklif xabari bo'sh.")
        sid = SV.save_survey(sid, title, intro, button, thanks, reward, f, qs)
        up = request.files.get("photo")
        if up and up.filename:
            okp, perr = SV.set_photo(sid, up.read())
            if not okp:
                errs.insert(0, perr)
        elif request.form.get("photo_rm") == "1":
            SV.clear_photo(sid)
        s = SV.get_survey(sid)
        lim = SV.text_limit(s)
        if len(intro) > lim:
            errs.insert(0, f"Taklif xabari {len(intro)} belgi — " +
                        (f"rasm bilan {lim} belgidan oshmasligi kerak (Telegram cheklovi). Matnni qisqartiring yoki rasmni olib tashlang."
                         if lim == SV.CAPTION_MAX else f"{lim} belgidan oshmasligi kerak."))
        act = request.form.get("act")
        if errs:
            msg = '<div class="al" style="background:#fde8ea;color:#b3261e">Saqlandi, lekin yuborishdan oldin tuzating:<br>• ' + "<br>• ".join(esc(e) for e in errs) + "</div>"
        elif act == "test":
            tid = (request.form.get("test_tid") or "").strip()
            from database import ss
            if tid.isdigit():
                ss("survey_test_tid", tid)
                ok = _send_invite(s, int(tid), test=True)
                msg = '<div class="al">✅ Sinov taklifi yuborildi: ' + esc(tid) + '. Telegramda «' + esc(button) + '» ni bosib ko\'ring.</div>' if ok else \
                      '<div class="al" style="background:#fde8ea;color:#b3261e">❌ Yuborilmadi — shu ID botga /start bosganmi?' + \
                      (' <span class="muted">(Telegram: ' + esc(SV.last_error) + ')</span>' if SV.last_error else '') + '</div>'
            else:
                msg = '<div class="al" style="background:#fde8ea;color:#b3261e">Sinov uchun Telegram ID kiriting.</div>'
        elif act == "send":
            n = len(PS.segment_ids(f))
            if not n:
                msg = '<div class="al" style="background:#fde8ea;color:#b3261e">Segmentda hech kim yo\'q.</div>'
            else:
                SV.start_sending(sid)
                return redirect("/admin/surveys")
        elif act == "schedule":
            if not len(PS.segment_ids(f)):
                msg = '<div class="al" style="background:#fde8ea;color:#b3261e">Segmentda hech kim yo\'q.</div>'
            else:
                okk, info = SV.schedule(sid, request.form.get("when"))
                if okk:
                    return redirect("/admin/surveys")
                msg = '<div class="al" style="background:#fde8ea;color:#b3261e">' + esc(info) + '</div>'
        elif act == "unschedule":
            SV.unschedule(sid)
            msg = '<div class="al">Rejalashtirish bekor qilindi — so\'rovnoma qoralamaga qaytdi.</div>'
        elif s["status"] == "scheduled":
            msg = '<div class="al">✅ Saqlandi. Rejalashtirilgan vaqt o\'zgarmadi.</div>' 
        else:
            msg = '<div class="al">✅ Saqlandi</div>'
    from database import gs
    s = s or {"title": "", "intro_text": "", "button_text": "Qatnashaman", "thanks_text": "Rahmat! Javoblaringiz qabul qilindi.",
              "reward_days": 3, "filters": {}, "questions": [], "status": "draft"}
    qjson = json.dumps([{"t": q["text"], "o": q["options"], "m": bool(q["multi"])} for q in s["questions"]] or
                       [{"t": "", "o": ["", ""], "m": False}], ensure_ascii=False)
    dis = " disabled" if locked else ""
    lock_note = ('<div class="al" style="background:#fff1e0;color:#8a4b00">Bu so\'rovnoma yuborilgan — savollarni o\'zgartirib bo\'lmaydi '
                 '(javoblar aralashib ketmasligi uchun). O\'zgartirish kerak bo\'lsa — «Nusxa» qiling.</div>') if locked else ""
    head_title = "So'rovnoma" if sid else "Yangi so'rovnoma"
    addq_btn = '' if locked else '<button type="button" class="btn bo" id="addq" style="width:100%;min-height:44px;margin-bottom:16px">+ Savol qo\'shish</button>'
    reward_opts = ''.join('<option value="%d"%s>%s</option>' % (d, " selected" if int(s["reward_days"] or 0) == d else "", l)
                          for d, l in [(0, "Sovg'asiz"), (1, "1 kun Premium"), (3, "3 kun Premium"), (7, "7 kun Premium")])
    test_tid = esc(gs('survey_test_tid') or '')
    sched_now = (s.get("scheduled_at") or "").replace(" ", "T") if s.get("status") == "scheduled" else ""
    default_when = (SV.now_tashkent() + __import__("datetime").timedelta(days=1)).strftime("%Y-%m-%dT09:00")
    sched_note = (f'''<div class="info" style="background:#eaf0fd">⏰ {_fmt_dt(s["scheduled_at"])} da avtomatik yuboriladi (Toshkent vaqti).
    <button class="btn bo bs" name="act" value="unschedule" style="margin-left:auto">Bekor qilish</button></div>''' if sched_now else "")
    bottom = '' if locked else f'''<div class="card"><div class="ch">Qachon yuboriladi</div><div class="cb">
    {sched_note}
    <div class="fg"><label>Rejalashtirish — sana va vaqt (Toshkent vaqti)</label>
    <input type="datetime-local" name="when" value="{sched_now or default_when}" style="max-width:260px"></div>
    <button class="btn bo" name="act" value="schedule" onclick="return confirm('Taklif xabari tanlangan vaqtda yuborilsinmi?')">⏰ Rejalashtirish</button>
    <div class="muted" style="margin-top:8px">Yoki pastdagi «Yuborish» bilan hoziroq yuboring.</div>
    </div></div>
    <div class="card"><div class="cb">
    <div class="fg"><label>Avval o'zimga sinab ko'rish — Telegram ID'ingiz</label><input name="test_tid" value="{test_tid}" placeholder="masalan 123456789"></div>
    <div style="display:flex;gap:8px;flex-wrap:wrap">
    <button class="btn bo" name="act" value="save">Saqlash</button>
    <button class="btn bo" name="act" value="test">Avval o'zimga sinab ko'rish</button>
    <button class="btn bp" name="act" value="send" id="sendb" onclick="return confirm('Taklif xabari segmentdagi hammaga HOZIR yuborilsinmi?')">Hoziroq yuborish</button>
    </div></div></div>'''
    has_ph = bool(sid) and SV.has_photo(s)
    ph_img = (f'<img id="phprev" src="/admin/surveys/{sid}/photo?v={esc(str(s.get("photo_path") or s.get("photo_file_id") or ""))[-12:]}" '
              'style="display:block;max-width:100%;max-height:260px;border-radius:10px;border:1px solid #e3e7ef;margin-bottom:8px">') if has_ph else \
             '<img id="phprev" style="display:none;max-width:100%;max-height:260px;border-radius:10px;border:1px solid #e3e7ef;margin-bottom:8px">'
    if locked:
        photo_block = ph_img if has_ph else '<div class="muted">Rasmsiz</div>'
    else:
        photo_block = ph_img + ('<input type="file" name="photo" id="phin" accept="image/jpeg,image/png,image/webp">'
                                '<div class="muted" style="font-size:12px;margin-top:4px">JPG, PNG yoki WEBP, 10 MB gacha. Rasm bilan matn 1024 belgigacha bo\'ladi.</div>'
                                + ('<label style="display:flex;gap:6px;align-items:center;margin-top:6px;font-weight:400"><input type="checkbox" name="photo_rm" value="1" id="phrm" style="width:auto"> Rasmni olib tashlash</label>' if has_ph else ''))
    photo_js = f"""<script>(function(){{
var HAS={'true' if has_ph else 'false'},t=document.getElementById('intro'),l=document.getElementById('ilim'),
 inp=document.getElementById('phin'),rm=document.getElementById('phrm'),pv=document.getElementById('phprev');
function lim(){{return ((HAS&&!(rm&&rm.checked))||(inp&&inp.files&&inp.files.length))?1024:4096;}}
function upd(){{if(!t||!l)return;var n=t.value.length,m=lim();l.textContent=n+' / '+m+(m==1024?' (rasm bilan)':'');l.style.color=n>m?'#b3261e':'';}}
if(t)t.addEventListener('input',upd);
if(rm)rm.addEventListener('change',function(){{if(pv)pv.style.opacity=rm.checked?.3:1;upd();}});
if(inp)inp.addEventListener('change',function(){{var f=inp.files[0];
 if(f&&f.size>10*1024*1024){{alert('Rasm 10 MB dan katta');inp.value='';}}
 else if(f&&pv){{pv.src=URL.createObjectURL(f);pv.style.display='block';pv.style.opacity=1;if(rm)rm.checked=false;}}upd();}});
upd();}})();</script>"""
    qjson_safe = qjson.replace("</", "<\\/")
    widget = seg_widget(s['filters'])
    content = EDITOR_CSS + f"""<div class="tt"><a href="/admin/surveys" style="color:inherit;text-decoration:none">‹</a> {head_title}</div>
    {msg}{lock_note}
    <form method="POST" id="sf" enctype="multipart/form-data" style="max-width:720px">
    <div class="card"><div class="cb">
    <div class="fg"><label>Nomi (faqat sizga ko'rinadi)</label><input name="title" value="{esc(s['title'])}" placeholder="Nega Premium olmadingiz?"{dis}></div>
    <div class="fg"><label>Rasm (ixtiyoriy) — taklif xabari ustida chiqadi</label>
    {photo_block}</div>
    <div class="fg"><label>Taklif xabari — avval faqat shu boradi</label><textarea name="intro" id="intro" rows="4"{dis}>{esc(s['intro_text'])}</textarea>
    <div class="muted" id="ilim" style="text-align:right;font-size:12px;margin-top:4px"></div></div>
    <div class="fg"><label>Tugma matni</label><input name="button" maxlength="60" value="{esc(s['button_text'])}"{dis}></div>
    <div class="info">ℹ Savollar faqat tugmani bosganlarga boradi. Har bir keyingi savol oldingisiga javob berilgandan keyingina keladi.</div>
    </div></div>
    <div class="ch" style="border:0;padding:0 2px 10px"><span>Savollar</span><span class="muted">savol 300, variant 100 belgigacha · 2–10 variant</span></div>
    <div id="qs"></div>
    {addq_btn}
    <input type="hidden" name="questions_json" id="qj">
    <div class="card"><div class="ch">Tugatganda</div><div class="cb">
    <div class="fg"><label>Rahmat xabari</label><textarea name="thanks" rows="2"{dis}>{esc(s['thanks_text'])}</textarea></div>
    <div class="fg"><label>Sovg'a</label><select name="reward"{dis}>{reward_opts}</select>
    <div class="muted" style="margin-top:4px">Oxirgi savolga javob berganda avtomatik ochiladi (sinovda berilmaydi).</div></div>
    </div></div>
    <div class="card"><div class="ch">Kimga</div><div class="cb">{widget}</div></div>
    {bottom}
    </form>
    {photo_js}
    <script>
    var LOCK={str(locked).lower()};
    var Q={qjson_safe};
    function e(t){{return String(t||'').replace(/[&<>"]/g,function(c){{return {{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}}[c]}})}}
    function draw(){{
      var h='';
      Q.forEach(function(q,i){{
        h+='<div class="qcard"><div class="qh"><span class="qn">'+(i+1)+'-savol</span><span style="flex:1"></span>'+
          (LOCK?'':(i>0?'<button type="button" class="ibtn" title="Yuqoriga" data-up="'+i+'">↑</button>':'')+'<button type="button" class="ibtn" title="O\\'chirish" data-del="'+i+'">🗑</button>')+'</div>'+
          '<textarea rows="2" data-qt="'+i+'" '+(LOCK?'disabled':'')+' placeholder="Savol matni">'+e(q.t)+'</textarea>'+
          '<div class="cnt'+(q.t.length>300?' bad':'')+'">'+q.t.length+' / 300</div>'+
          '<div class="muted" style="margin:6px 0">Variantlar · '+q.o.length+' / 10</div>';
        q.o.forEach(function(o,j){{
          h+='<div class="opt"><span aria-hidden="true" style="width:14px;height:14px;border-radius:7px;border:2px solid #a9b3c8"></span>'+
            '<input data-o="'+i+'_'+j+'" maxlength="100" value="'+e(o)+'" '+(LOCK?'disabled':'')+' placeholder="Variant '+(j+1)+'">'+
            (LOCK||q.o.length<=2?'':'<button type="button" class="ibtn" data-od="'+i+'_'+j+'" aria-label="Variantni o\\'chirish">✕</button>')+'</div>';
        }});
        if(!LOCK && q.o.length<10) h+='<button type="button" class="btn bo" data-oa="'+i+'" style="width:100%">+ Variant qo\\'shish</button>';
        h+='<label style="display:flex;gap:8px;align-items:center;margin-top:10px;font-size:13px"><input type="checkbox" style="width:auto" data-m="'+i+'" '+(q.m?'checked':'')+' '+(LOCK?'disabled':'')+'> Bir nechta javob tanlash mumkin</label></div>';
      }});
      document.getElementById('qs').innerHTML=h; save();
    }}
    function save(){{ document.getElementById('qj').value=JSON.stringify(Q); }}
    document.getElementById('qs').addEventListener('input',function(ev){{
      var t=ev.target;
      if(t.dataset.qt!==undefined){{ Q[+t.dataset.qt].t=t.value; var c=t.nextElementSibling; c.textContent=t.value.length+' / 300'; c.className='cnt'+(t.value.length>300?' bad':''); }}
      if(t.dataset.o!==undefined){{ var p=t.dataset.o.split('_'); Q[+p[0]].o[+p[1]]=t.value; }}
      save();
    }});
    document.getElementById('qs').addEventListener('change',function(ev){{ var t=ev.target; if(t.dataset.m!==undefined){{ Q[+t.dataset.m].m=t.checked; save(); }} }});
    document.getElementById('qs').addEventListener('click',function(ev){{
      var t=ev.target.closest('button'); if(!t) return;
      if(t.dataset.del!==undefined){{ if(Q.length>1&&confirm('Savol o\\'chirilsinmi?')){{Q.splice(+t.dataset.del,1);draw();}} }}
      if(t.dataset.up!==undefined){{ var i=+t.dataset.up; var x=Q[i]; Q[i]=Q[i-1]; Q[i-1]=x; draw(); }}
      if(t.dataset.oa!==undefined){{ Q[+t.dataset.oa].o.push(''); draw(); }}
      if(t.dataset.od!==undefined){{ var p=t.dataset.od.split('_'); Q[+p[0]].o.splice(+p[1],1); draw(); }}
    }});
    var ab=document.getElementById('addq'); if(ab) ab.onclick=function(){{ Q.push({{t:'',o:['',''],m:false}}); draw(); }};
    document.addEventListener('sg-count',function(ev){{ var b=document.getElementById('sendb'); if(b) b.textContent='Hoziroq yuborish · '+ev.detail+' kishi'; }});
    draw();
    </script>"""
    return pg(content, "surv")


@app.route("/admin/surveys/<int:sid>/photo")
@lr
def survey_photo(sid):
    s = SV.get_survey(sid)
    p = s and s.get("photo_path")
    if not p or not os.path.exists(p):
        return "", 404
    from flask import send_file
    return send_file(p, max_age=0)


def _send_invite(s, tid, test=False):
    return SV.send_invite(s, tid, test=test)


@app.route("/admin/surveys/<int:sid>/stop", methods=["POST"])
@lr
def survey_stop(sid):
    SV.set_status(sid, "stopped")
    return redirect("/admin/surveys")


@app.route("/admin/surveys/<int:sid>/copy", methods=["POST"])
@lr
def survey_copy(sid):
    s = SV.get_survey(sid)
    if s:
        nid = SV.save_survey(None, s["title"] + " (nusxa)", s["intro_text"], s["button_text"], s["thanks_text"],
                             s["reward_days"], s["filters"], [(q["text"], q["options"], q["multi"]) for q in s["questions"]])
        SV.copy_photo(sid, nid)
        return redirect(f"/admin/surveys/{nid}")
    return redirect("/admin/surveys")


@app.route("/admin/surveys/<int:sid>/results")
@lr
def survey_results(sid):
    st = SV.survey_stats(sid)
    if not st:
        return redirect("/admin/surveys")
    s = st["survey"]
    sent = st["sent"] or 0
    pct = lambda n: (round(100 * n / sent) if sent else 0)
    qh = ""
    for i, q in enumerate(st["questions"], 1):
        tot = q["total"] or 0
        rows = ""
        for j, (opt, n) in enumerate(zip(q["q"]["options"], q["counts"])):
            p = round(100 * n / tot) if tot else 0
            f = {"answers": [{"s": sid, "q": q["q"]["id"], "o": j}]}
            fq = quote(json.dumps(f))
            rows += f"""<details style="border:1px solid #eef1f7;border-radius:10px;padding:8px 12px;margin-bottom:6px">
            <summary style="list-style:none;cursor:pointer"><div style="display:flex;justify-content:space-between;font-size:14px"><span>{esc(opt)}</span><span><b>{n}</b> · {p}%</span></div>
            <div style="height:8px;background:#e8edf7;border-radius:4px;margin-top:6px"><div style="width:{p}%;height:8px;background:#1f54e0;border-radius:4px"></div></div></summary>
            <div style="display:flex;gap:8px;margin-top:10px;flex-wrap:wrap"><a class="btn bo" href="/admin/segment/list?f={fq}" target="_blank">{n} kishini ko'rish</a>
            <a class="btn bp" href="/admin/broadcast?f={fq}">Shularga xabar</a></div></details>"""
        qh += f"""<div class="card" style="max-width:720px"><div class="cb">
        <div class="muted">{i}-savol · {tot} javob{' · bir nechta tanlash mumkin' if q['q']['multi'] else ''}</div>
        <div style="font-size:16px;font-weight:700;margin:6px 0 12px">{esc(q['q']['text'])}</div>{rows}
        <div class="muted">Variantni bosing — ro'yxat va «Shularga xabar» chiqadi.</div></div></div>"""
    content = f"""<div class="tt"><a href="/admin/surveys" style="color:inherit;text-decoration:none">‹</a> {esc(s['title'])} {_pill(s['status'])}</div>
    <div class="kpis" style="max-width:720px">
    <div class="kpi"><div class="n">{sent}</div><div class="l">taklif yuborildi</div></div>
    <div class="kpi"><div class="n">{st['joined']}</div><div class="l">qatnashdi · {pct(st['joined'])}%</div></div>
    <div class="kpi"><div class="n">{st['done']}</div><div class="l">oxirigacha · {pct(st['done'])}%</div></div>
    <div class="kpi"><div class="n">{st['paid_after']}</div><div class="l">keyin to'lov qildi</div></div></div>
    {qh}
    <a class="btn bo" href="/admin/surveys/{sid}/csv">Barcha javoblar — Excel (CSV)</a>"""
    return pg(content, "surv")


@app.route("/admin/surveys/<int:sid>/csv")
@lr
def survey_csv(sid):
    head, rows = SV.answer_rows(sid)
    return _csv(f"sorovnoma_{sid}.csv", head, rows)


# ======================================================================
#  TO'LOV MANBASI (Premium berish oynasi uchun)
# ======================================================================
@app.route("/admin/users/<int:tid>/payments")
@lr
def user_payments_json(tid):
    return jsonify([dict(p, source_uz=PS.SOURCES.get(p["source"], p["source"])) for p in PS.user_payments(tid)])


@app.route("/admin/payments/<int:pid>/source", methods=["POST"])
@lr
def payment_set_source(pid):
    d = request.get_json(force=True, silent=True) or {}
    src = d.get("source")
    if src not in ("tolov", "sovga", "nomalum"):
        return jsonify({"ok": False}), 400
    amount = d.get("amount")
    PS.set_payment_source(pid, src, int(amount) if str(amount or "").isdigit() else None, d.get("method") or None)
    return jsonify({"ok": True})


# ======================================================================
#  MINI ILOVA: Telegram initData tekshiruvi + Lug'atlarim API
# ======================================================================
def verify_init_data(init_data, max_age=7 * 24 * 3600):
    """Telegram WebApp initData imzosini tekshiradi. To'g'ri bo'lsa — user id, aks holda None."""
    if not init_data or not TOKEN:
        return None
    try:
        pairs = dict(parse_qsl(init_data, keep_blank_values=True))
        got = pairs.pop("hash", "")
        check = "\n".join(f"{k}={pairs[k]}" for k in sorted(pairs))
        secret = hmac.new(b"WebAppData", TOKEN.encode(), hashlib.sha256).digest()
        calc = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(calc, got):
            return None
        if max_age and time.time() - int(pairs.get("auth_date", "0")) > max_age:
            return None
        return int(json.loads(pairs.get("user", "{}")).get("id"))
    except Exception:
        return None


def me():
    return verify_init_data(request.headers.get("X-Init-Data") or request.args.get("init") or "")


def _need_me():
    tid = me()
    if not tid:
        return None, (jsonify({"error": "auth"}), 401)
    return tid, None


@app.route("/api/me")
def api_me():
    tid, err = _need_me()
    if err: return err
    u = get_user(tid)
    if not u:
        return jsonify({"error": "not found"}), 404
    s = W.summary(tid)
    return jsonify({"name": u["name"], "streak": u["streak"], "status": u["status"], "last_active": u["last_active"],
                    "premium_until": u["premium_until"], "words": s["words"], "phrases": s["phrases"],
                    "topics": len(s["topics"]), "due": s["due"]})


@app.route("/api/me/words")
def api_me_words():
    tid, err = _need_me()
    if err: return err
    q = request.args.get("q")
    if q:
        return jsonify({"results": W.search(tid, q)})
    return jsonify(W.summary(tid))


@app.route("/api/me/words/topic")
def api_me_topic():
    tid, err = _need_me()
    if err: return err
    return jsonify(W.topic_items(tid, request.args.get("t") or ""))


@app.route("/api/me/quiz")
def api_me_quiz():
    tid, err = _need_me()
    if err: return err
    mode = request.args.get("mode") if request.args.get("mode") in ("ru_uz", "uz_ru", "listen") else "ru_uz"
    return jsonify({"questions": W.build_quiz(tid, request.args.get("scope") or "due", request.args.get("t"),
                                              request.args.get("n") or 10, mode)})


@app.route("/api/me/review", methods=["POST"])
def api_me_review():
    tid, err = _need_me()
    if err: return err
    d = request.get_json(force=True, silent=True) or {}
    try:
        due = W.record_review(tid, int(d.get("id")), bool(d.get("correct")))
    except (TypeError, ValueError):
        return jsonify({"ok": False}), 400
    return jsonify({"ok": due is not None, "due": due})


TTS_DIR = os.path.join(os.path.dirname(os.path.abspath(os.environ.get("DB_PATH", "zamira.db"))), "tts_cache")


@app.route("/api/me/tts")
def api_me_tts():
    """So'z/iborani o'qib beradi (MP3). Bir xil matn bir marta yaratiladi va diskda saqlanadi — Yandex xarajati minimal."""
    tid, err = _need_me()
    if err: return err
    text = (request.args.get("t") or "").strip().replace("\u0301", "")[:120]
    if not text:
        return "", 400
    os.makedirs(TTS_DIR, exist_ok=True)
    path = os.path.join(TTS_DIR, hashlib.sha1(text.encode()).hexdigest() + ".mp3")
    if not os.path.exists(path):
        audio = _tts_mp3(text)
        if not audio:
            return "", 503
        with open(path, "wb") as fh:
            fh.write(audio)
    with open(path, "rb") as fh:
        data = fh.read()
    return Response(data, mimetype="audio/mpeg", headers={"Cache-Control": "private, max-age=2592000"})


def _tts_mp3(text):
    import requests
    key, folder = os.environ.get("YANDEX_API_KEY", ""), os.environ.get("YANDEX_FOLDER_ID", "")
    if key and folder:
        try:
            r = requests.post("https://tts.api.cloud.yandex.net/speech/v1/tts:synthesize",
                              headers={"Authorization": f"Api-Key {key}"}, timeout=10,
                              data={"text": text, "lang": "ru-RU", "voice": os.environ.get("YANDEX_VOICE", "jane"),
                                    "folderId": folder, "format": "mp3", "speed": "0.9"})
            if r.status_code == 200 and r.content:
                return r.content
        except Exception:
            pass
    try:  # zaxira: edge-tts (bepul)
        import asyncio
        import edge_tts

        async def _go():
            buf = bytearray()
            async for ch in edge_tts.Communicate(text, os.environ.get("EDGE_VOICE", "ru-RU-SvetlanaNeural")).stream():
                if ch["type"] == "audio":
                    buf.extend(ch["data"])
            return bytes(buf)
        return asyncio.run(asyncio.wait_for(_go(), timeout=20)) or None
    except Exception:
        return None
