import os
import html as _h
import requests as req
from functools import wraps
from datetime import date, timedelta
from flask import Flask, request, redirect, session, render_template_string, jsonify, send_from_directory
from database import (
    db, gs, ss, get_users_for_broadcast, get_user, set_daily_limit,
    effective_daily_limit, grant_access, set_exam_limit, effective_exam_limit,
    delete_user, get_monthly_stats, get_available_months,
    dash_stats, chat_overview, get_chat, user_card, attention_stats, retention_stats,
    create_promo, list_promos, toggle_promo, delete_promo, promo_participants, norm_code, NO_ACCESS_TEXT,
)

app = Flask(__name__)
app.secret_key = os.environ.get("FLASK_SECRET", "zamira2024")
TOKEN = os.environ.get("TELEGRAM_TOKEN", "")


def lr(f):
    @wraps(f)
    def d(*a, **kw):
        if not session.get("ok"): return redirect("/admin/login")
        return f(*a, **kw)
    return d


S = """<!DOCTYPE html><html><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Zamira Admin</title>
<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/@tabler/icons-webfont@2.44.0/tabler-icons.min.css">
<style>
*{box-sizing:border-box;margin:0;padding:0}body{font-family:system-ui,sans-serif;background:#f5f7fb;font-size:14px}
.lay{display:flex;min-height:100vh}.sb{width:220px;background:#fff;border-right:1px solid #e8ecf6;padding:20px 0;position:fixed;top:0;left:0;bottom:0}
.lg{padding:0 20px 16px;border-bottom:1px solid #e8ecf6;margin-bottom:12px;font-weight:700;font-size:15px;color:#1f54e0}
a.n{display:flex;align-items:center;gap:10px;padding:9px 20px;font-size:13px;color:#5a6070;text-decoration:none}
a.n:hover{background:#f0f4ff;color:#1f54e0}a.n.on{background:#e8f0ff;color:#1f54e0;font-weight:500}a.n i{font-size:17px}
.mn{margin-left:220px;padding:24px;flex:1;min-width:0}.tt{font-size:20px;font-weight:700;margin-bottom:20px}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:14px;margin-bottom:24px}
.kpi{background:#fff;border-radius:10px;padding:16px;border:1px solid #e8ecf6}
.kpi .n{font-size:26px;font-weight:700}.kpi .l{font-size:12px;color:#7a8398}
.card{background:#fff;border-radius:10px;border:1px solid #e8ecf6;margin-bottom:20px}
.ch{padding:14px 18px;border-bottom:1px solid #e8ecf6;font-weight:600;font-size:14px;display:flex;justify-content:space-between;align-items:center}
.cb{padding:18px}table{width:100%;border-collapse:collapse}
th{text-align:left;font-size:12px;color:#7a8398;font-weight:500;padding:0 12px 10px;border-bottom:1px solid #e8ecf6}
td{padding:10px 12px;border-bottom:1px solid #f0f2f8;font-size:13px;vertical-align:middle}
input,select,textarea{width:100%;padding:8px 10px;border:1px solid #e0e4ef;border-radius:7px;font-size:13px;font-family:inherit;background:#fff}
.btn{padding:8px 16px;border-radius:7px;font-size:13px;font-weight:500;cursor:pointer;border:none;font-family:inherit;text-decoration:none;display:inline-block}
.bp{background:#1f54e0;color:#fff}.bo{background:#fff;border:1px solid #e0e4ef;color:#5a6070}.bs{padding:4px 10px;font-size:12px}
.fg{margin-bottom:14px}.fg label{display:block;font-size:12px;font-weight:500;color:#5a6070;margin-bottom:5px}
.two{display:grid;grid-template-columns:1fr 1fr;gap:16px}
.al{padding:10px 14px;border-radius:7px;font-size:13px;margin-bottom:14px;background:#e4f5e0;color:#1a6020}
.sbp{background:#deeaff;color:#1f54e0;border-radius:5px;padding:3px 8px;font-size:11px;font-weight:500}
.sbt{background:#fff8ec;color:#7a4a00;border-radius:5px;padding:3px 8px;font-size:11px}
.sbe{background:#f0f2f8;color:#7a8398;border-radius:5px;padding:3px 8px;font-size:11px}
.sbb{background:#fde8ea;color:#c42b3a;border-radius:5px;padding:3px 8px;font-size:11px}
.modal-bg{display:none;position:fixed;inset:0;background:rgba(20,24,40,.5);z-index:100;align-items:center;justify-content:center;padding:16px}
.modal-bg.on{display:flex}
.modal{background:#fff;border-radius:14px;max-width:420px;width:100%;max-height:calc(100vh - 32px);overflow-y:auto;box-shadow:0 20px 50px rgba(0,0,0,.2)}
.modal-h{padding:18px 20px 14px;border-bottom:1px solid #e8ecf6}
.modal-h .nm{font-weight:700;font-size:16px}.modal-h .id{font-size:12px;color:#7a8398;margin-top:2px}
.modal-b{padding:16px 20px}
.modal-sub{font-size:11px;font-weight:700;color:#7a8398;letter-spacing:.04em;text-transform:uppercase;margin:10px 0 8px}
.modal-sub:first-child{margin-top:0}
.opt-row{display:flex;align-items:center;gap:10px;padding:10px 0;border-bottom:1px solid #f0f2f8;font-size:13px;cursor:pointer}
.opt-row:last-child{border-bottom:none}
.opt-row input{width:auto;accent-color:#1f54e0}
.modal-f{display:flex;gap:8px;padding:14px 20px;border-top:1px solid #e8ecf6}
.dlbl{font-size:11px;color:#7a8398;margin-top:2px}
.danger-zone{padding:0 20px 16px}
.btn-danger{width:100%;background:#fde8ea;color:#c42b3a;font-weight:600}
.btn-danger:hover{background:#fbd4d8}
.muted{color:#7a8398;font-size:12px}
.mtop,.ovl{display:none}
/* ===== Telefon (860px dan tor) ===== */
@media (max-width:860px){
  body{font-size:15px}
  .mtop{display:flex;position:sticky;top:0;z-index:150;height:52px;align-items:center;gap:6px;padding:0 10px 0 4px;background:#fff;border-bottom:1px solid #e8ecf6}
  .mtop .hb{width:44px;height:44px;border:0;background:none;display:flex;align-items:center;justify-content:center;cursor:pointer}
  .mtop .ml{font-weight:700;font-size:16px;color:#1f54e0}
  .sb{z-index:210;width:264px;overflow-y:auto;transform:translateX(-100%);transition:transform .2s ease;box-shadow:0 0 40px rgba(20,24,40,.25)}
  body.nav-open .sb{transform:none}
  body.nav-open .ovl{display:block;position:fixed;inset:0;background:rgba(20,24,40,.45);z-index:200}
  a.n{padding:13px 20px;font-size:15px}a.n i{font-size:19px}
  .mn{margin-left:0;padding:14px 12px 28px}
  .tt{font-size:18px;margin-bottom:14px}
  .two{grid-template-columns:1fr}
  .kpis{grid-template-columns:repeat(2,minmax(0,1fr));gap:10px}.kpi{padding:12px}.kpi .n{font-size:22px}
  .ch{flex-wrap:wrap;gap:8px;padding:12px 14px}.ch form{flex-wrap:wrap}
  .cb{padding:14px}
  .cb table,.card>table{display:block;overflow-x:auto;-webkit-overflow-scrolling:touch}
  th,td{white-space:nowrap}
  input,select,textarea{font-size:16px;padding:10px 12px}
  .btn{min-height:40px;display:inline-flex;align-items:center;justify-content:center;padding:8px 14px}
  .btn.bs{min-height:34px;padding:4px 10px}
  .mn form[style*="display:flex"]{flex-wrap:wrap}
  .mn .fg[style*="width:"]{width:100%!important;flex:1 1 100%}
  .modal-bg{align-items:flex-end;padding:0}
  .modal{max-width:none;border-radius:16px 16px 0 0;max-height:92vh}
  .opt-row{padding:12px 0;font-size:15px}
  .inb-m{height:calc(100vh - 52px)!important}
}
</style></head><body>
<div class="mtop"><button class="hb" type="button" aria-label="Menyu" onclick="document.body.classList.add('nav-open')"><svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="#141a2b" stroke-width="2" stroke-linecap="round"><path d="M4 7h16M4 12h16M4 17h16"/></svg></button><span class="ml">Zamira Admin</span></div>
<div class="ovl" onclick="document.body.classList.remove('nav-open')"></div>
<div class="lay">
<div class="sb"><div class="lg">🤖 Zamira Admin</div>
<a href="/admin" class="n {%dash%}"><i class="ti ti-chart-bar"></i> Dashboard</a>
<a href="/admin/chats" class="n {%chats%}"><i class="ti ti-messages"></i> Suhbatlar</a>
<a href="/admin/users" class="n {%users%}"><i class="ti ti-users"></i> Foydalanuvchilar</a>
<a href="/admin/bulk" class="n {%bulk%}"><i class="ti ti-gift"></i> Ommaviy Premium</a>
<a href="/admin/lesson-check" class="n"><i class="ti ti-search"></i> Dars tekshiruvi</a>
<a href="/admin/stats" class="n {%stats%}"><i class="ti ti-message-2"></i> AI Statistika</a>
<a href="/admin/streak" class="n {%streak%}"><i class="ti ti-flame"></i> Streak xabarlari</a>
<a href="/admin/topics" class="n {%topics%}"><i class="ti ti-books"></i> Mavzular</a>
<a href="/admin/promo" class="n {%promo%}"><i class="ti ti-ticket"></i> Promokodlar</a>
<a href="/admin/broadcast" class="n {%bc%}"><i class="ti ti-speakerphone"></i> Xabar yuborish</a>
<a href="/admin/segments" class="n {%seg%}"><i class="ti ti-filter"></i> Segmentlar</a>
<a href="/admin/surveys" class="n {%surv%}"><i class="ti ti-list-check"></i> So'rovnomalar</a>
<a href="/admin/settings" class="n {%sett%}"><i class="ti ti-settings"></i> Sozlamalar</a>
<a href="/admin/logout" class="n" style="color:#e42a3b;margin-top:20px"><i class="ti ti-logout"></i> Chiqish</a>
</div><div class="mn">{{CONTENT}}</div></div></body></html>"""


def pg(content, active=""):
    h = S.replace("{{CONTENT}}", content)
    for k in ["dash","users","stats","streak","topics","bc","sett","promo","chats","bulk","seg","surv"]:
        h = h.replace("{%"+k+"%}", "on" if k==active else "")
    return h


def tg(path, **kw):
    try: req.post(f"https://api.telegram.org/bot{TOKEN}/{path}", json=kw, timeout=10)
    except: pass


@app.route("/status")
def status():
    return jsonify({"ok": True})


@app.route("/miniapp.html")
def miniapp():
    return send_from_directory(os.path.dirname(os.path.abspath(__file__)), "miniapp.html")


@app.route("/admin/login", methods=["GET","POST"])
def login():
    err = ""
    if request.method == "POST":
        if request.form.get("login")==(gs("admin_login") or "admin") and \
           request.form.get("password")==(gs("admin_password") or "zamira2024"):
            session["ok"] = True; return redirect("/admin")
        err = "<p style='color:red;margin-bottom:10px'>Noto'g'ri</p>"
    return f"""<!DOCTYPE html><html><head><meta name="viewport" content="width=device-width, initial-scale=1"><meta charset="UTF-8"><title>Login</title>
    <style>*{{box-sizing:border-box}}body{{font-family:system-ui;background:#f0f4ff;display:flex;align-items:center;justify-content:center;min-height:100vh}}
    .c{{background:#fff;border-radius:14px;padding:36px 32px;width:340px;max-width:calc(100vw - 32px);border:1px solid #e8ecf6}}
    h2{{font-size:18px;font-weight:700;margin-bottom:20px;text-align:center;color:#1a1a2e}}
    label{{font-size:12px;color:#5a6070;display:block;margin-bottom:4px}}
    input{{width:100%;padding:9px 12px;border:1px solid #e0e4ef;border-radius:8px;font-size:13px;margin-bottom:14px}}
    button{{width:100%;padding:10px;background:#1f54e0;color:#fff;border:none;border-radius:8px;font-size:14px;font-weight:600;cursor:pointer}}
    </style></head><body><div class="c"><h2>🤖 Zamira Admin</h2>{err}
    <form method="POST"><label>Login</label><input name="login"><label>Parol</label>
    <input type="password" name="password"><button>Kirish</button></form></div></body></html>"""


@app.route("/admin/logout")
def logout():
    session.clear(); return redirect("/admin/login")


def _bars(vals, labels, color="#1f54e0", h=120, fmt=None):
    mx = max(vals) if vals and max(vals) > 0 else 1
    out = f'<div style="display:flex;align-items:flex-end;gap:4px;height:{h}px">'
    for v, l in zip(vals, labels):
        hh = max(2, int(v / mx * (h - 18))) if v else 2
        tip = _h.escape(f"{l}: {v}")
        out += (f'<div title="{tip}" style="flex:1;min-width:0;display:flex;flex-direction:column;justify-content:flex-end;align-items:center;height:100%">'
                f'<span style="font-size:10px;color:#7a8398;line-height:14px">{v if v else ""}</span>'
                f'<div style="width:100%;height:{hh}px;background:{color};border-radius:4px 4px 0 0;opacity:{1 if v else .25}"></div></div>')
    return out + "</div>"


def _xlabels(labels):
    n = len(labels)
    step = 1 if n <= 10 else (2 if n <= 16 else 5)
    cells = "".join(f'<div style="flex:1;min-width:0;text-align:center">{l[5:] if i % step == 0 else ""}</div>' for i, l in enumerate(labels))
    return f'<div style="display:flex;gap:4px;font-size:10px;color:#9aa3b8;margin-top:4px">{cells}</div>'


def _funnel_row(label, n, base, color):
    pct = int(n / base * 100) if base else 0
    return (f'<div style="margin-bottom:12px"><div style="display:flex;justify-content:space-between;font-size:13px;margin-bottom:5px">'
            f'<span>{label}</span><b>{n} <span class="muted">({pct}%)</span></b></div>'
            f'<div style="height:10px;background:#eef1f8;border-radius:6px;overflow:hidden"><div style="width:{pct}%;height:100%;background:{color};border-radius:6px"></div></div></div>')


@app.route("/admin")
@lr
def dashboard():
    try:
        days = int(request.args.get("d", 14))
    except ValueError:
        days = 14
    days = days if days in (7, 14, 30) else 14
    s = dash_stats(days)
    st = s["status"]
    total = s["total"] or 1
    tabs = "".join(f'<a href="/admin?d={n}" class="btn {"bp" if n == days else "bo"} bs">{n} kun</a> ' for n in (7, 14, 30))

    # holat doirasi (conic-gradient)
    parts = [("premium", "#1baf7a", "Premium"), ("trial", "#e8a21c", "Sinov"), ("expired", "#b6bdd0", "Tugagan"), ("blocked", "#e42a3b", "Bloklangan")]
    acc, grad, legend = 0, [], ""
    for k, col, lab in parts:
        n = st.get(k, 0); pc = n / total * 100
        if n:
            grad.append(f"{col} {acc:.1f}% {acc + pc:.1f}%")
        acc += pc
        legend += f'<div style="display:flex;align-items:center;gap:8px;font-size:13px;margin-bottom:6px"><i style="width:10px;height:10px;border-radius:3px;background:{col}"></i>{lab}<b style="margin-left:auto">{n}</b></div>'
    donut = f'<div style="width:120px;height:120px;border-radius:50%;background:conic-gradient({", ".join(grad) or "#eef1f8 0 100%"});flex:none;display:flex;align-items:center;justify-content:center"><div style="width:76px;height:76px;border-radius:50%;background:#fff;display:flex;flex-direction:column;align-items:center;justify-content:center"><b style="font-size:20px">{s["total"]}</b><span class="muted" style="font-size:10px">jami</span></div></div>'

    avg = round(sum(s["messages"]) / max(1, sum(1 for x in s["active"] if x)) , 1) if sum(s["messages"]) else 0
    hours_peak = max(range(24), key=lambda h: s["hours"][h]) if any(s["hours"]) else None
    peak_txt = f"{hours_peak:02d}:00–{(hours_peak + 1) % 24:02d}:00" if hours_peak is not None else "—"

    conv = round(s["premium"] / total * 100) if s["total"] else 0
    kpi = lambda n, l, col="#1a1a2e": f'<div class="kpi"><div class="n" style="color:{col}">{n}</div><div class="l">{l}</div></div>'
    kpis = (kpi(s["total"], "Jami foydalanuvchi") + kpi(s["today_active"], "Bugun faol", "#1f54e0") + kpi(s["today_msgs"], "Bugun xabarlar")
            + kpi(s["premium"], "Premium", "#1baf7a") + kpi(f"{conv}%", "Premiumga o'tish", "#1baf7a") + kpi(st.get("trial", 0), "Sinovda", "#7a4a00")
            + kpi(s["promo_users"], "Promokod bilan", "#8b6bff") + kpi(s["sessions"], "Tugatilgan mashqlar", "#0e8a73"))

    funnel = (_funnel_row("Botga kirgan", s["total"], s["total"], "#c7d3f3")
              + _funnel_row("Kamida 1 marta yozgan", s["talked"], s["total"], "#8aa5ee")
              + _funnel_row("3+ xabar yozgan", s["f3"], s["total"], "#4f7dff")
              + _funnel_row("10+ xabar yozgan", s["f10"], s["total"], "#1f54e0")
              + _funnel_row("Premium", s["premium"], s["total"], "#1baf7a"))

    bmax = max([n for _, n in s["buckets"]] + [1])
    buckets = "".join(f'<div style="display:flex;align-items:center;gap:10px;font-size:13px;margin-bottom:8px"><span style="width:60px;color:#5a6070">{l}</span>'
                      f'<div style="flex:1;height:14px;background:#eef1f8;border-radius:5px;overflow:hidden"><div style="width:{n / bmax * 100:.0f}%;height:100%;background:#8b6bff"></div></div><b style="width:36px;text-align:right">{n}</b></div>'
                      for l, n in s["buckets"])

    topics = "".join(f'<tr><td>{_h.escape(t)}</td><td style="text-align:right"><b>{n}</b></td><td style="text-align:right" class="muted">{u} kishi</td></tr>' for t, n, u in s["topics"]) \
        or '<tr><td colspan="3" class="muted">Mavzu bo\'yicha ma\'lumot yangi suhbatlardan to\'planadi</td></tr>'

    recent = ""
    for r in s["recent"]:
        nm = _h.escape(r["name"] or "—")
        txt = _h.escape((r["content"] or "")[:90])
        recent += (f'<a href="/admin/chat/{r["tid"]}" style="display:block;padding:10px 18px;border-bottom:1px solid #f0f2f8;text-decoration:none;color:inherit">'
                   f'<div style="display:flex;justify-content:space-between;font-size:12px"><b>{nm}</b><span class="muted">{_h.escape(r["t"][5:16])}</span></div>'
                   f'<div style="font-size:13px;color:#5a6070;margin-top:2px">{txt}</div></a>')
    recent = recent or '<div class="cb muted">Hali xabar yo\'q</div>'

    at = attention_stats()
    def _att(color, title, sub, href):
        return (f'<a href="{href}" style="display:flex;align-items:center;gap:12px;padding:12px 18px;border-bottom:1px solid #f0f2f8;text-decoration:none;color:inherit">'
                f'<i style="width:6px;height:34px;border-radius:3px;background:{color};flex:none"></i>'
                f'<div style="flex:1"><div style="font-weight:600;font-size:13px">{title}</div><div class="muted">{sub}</div></div>'
                f'<span style="color:#1f54e0;font-size:12px;font-weight:600">Ko\'rish →</span></a>')
    att = ""
    if at["trial_tomorrow"]: att += _att("#e8a21c", "Sinovi tugayapti", f'{at["trial_tomorrow"]} foydalanuvchi, bugun yoki ertaga', "/admin/users")
    for p in at["promos"]: att += _att("#8b6bff", f'Promokod {_h.escape(p["code"])} to\'layapti', f'{p["used"]}/{p["max_uses"]} ishlatilgan', f'/admin/promo/{_h.escape(p["code"])}')
    if at["premium_soon"]: att += _att("#1baf7a", "Premium muddati tugayapti", f'{at["premium_soon"]} foydalanuvchi, 3 kun ichida', "/admin/users")
    if at["premium_idle"]: att += _att("#e42a3b", "Premium, lekin 3 kundan beri kirmagan", f'{at["premium_idle"]} foydalanuvchi', "/admin/users")
    att = att or '<div class="cb muted">Hozircha diqqat talab qiladigan narsa yo\'q ✅</div>'
    def _rc(v):
        if v is None: return '<td><div style="height:30px;border:1px dashed #dfe5f3;border-radius:7px"></div></td>'
        a = .12 + .88 * v / 100
        return f'<td><div style="height:30px;border-radius:7px;background:rgba(31,84,224,{a:.2f});color:{"#fff" if v > 40 else "#15347e"};font-weight:700;font-size:12px;display:flex;align-items:center;justify-content:center">{v}%</div></td>'
    ret = "".join(f'<tr><td class="muted" style="white-space:nowrap">{r["label"]}<br>({r["n"]} kishi)</td>' + "".join(_rc(v) for v in r["vals"]) + '</tr>'
                  for r in retention_stats(4))
    retention = (f'<table style="table-layout:fixed"><thead><tr><th></th><th>1-kun</th><th>3-kun</th><th>7-kun</th><th>14-kun</th></tr></thead><tbody>{ret}</tbody></table>'
                 f'<div class="hint" style="margin:10px 0 0">Haftada kirganlarning necha foizi keyinroq qaytib yozgan</div>')

    content = f"""<style>.g2{{display:grid;grid-template-columns:2fr 1fr;gap:16px;align-items:start}}.g3{{display:grid;grid-template-columns:1fr 1fr;gap:16px;align-items:start}}
    @media(max-width:1000px){{.g2,.g3{{grid-template-columns:1fr}}}}.hint{{font-size:12px;color:#7a8398;margin:-4px 0 12px}}</style>
    <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:16px"><div class="tt" style="margin:0">Dashboard</div><div>{tabs}</div></div>
    <div class="kpis">{kpis}</div>

    <div class="g3">
      <div class="card"><div class="ch">Diqqat talab qiladi</div><div style="padding:0">{att}</div></div>
      <div class="card"><div class="ch">Qaytib kelish (retention)</div><div class="cb">{retention}</div></div>
    </div>

    <div class="g2">
      <div class="card"><div class="ch">Faol foydalanuvchilar (kunlik)</div><div class="cb">
        <div class="hint">Har kuni kamida bitta xabar yozgan odamlar soni</div>{_bars(s["active"], s["labels"], "#1f54e0")}{_xlabels(s["labels"])}</div></div>
      <div class="card"><div class="ch">Foydalanuvchilar holati</div><div class="cb" style="display:flex;gap:18px;align-items:center">{donut}<div style="flex:1">{legend}</div></div></div>
    </div>

    <div class="g3">
      <div class="card"><div class="ch">Xabarlar soni (kunlik)</div><div class="cb">
        <div class="hint">Kuniga o'rtacha {avg} xabar</div>{_bars(s["messages"], s["labels"], "#8b6bff")}{_xlabels(s["labels"])}</div></div>
      <div class="card"><div class="ch">Yangi foydalanuvchilar (kunlik)</div><div class="cb">
        <div class="hint">Botga birinchi marta kirganlar</div>{_bars(s["new_users"], s["labels"], "#1baf7a")}{_xlabels(s["labels"])}</div></div>
    </div>

    <div class="g3">
      <div class="card"><div class="ch">Foydalanuvchi yo'li</div><div class="cb">{funnel}
        <div class="hint" style="margin:0">Qaysi bosqichda odamlar to'xtab qolayotganini ko'rsatadi</div></div></div>
      <div class="card"><div class="ch">Kim qancha yozadi</div><div class="cb">
        <div class="hint">Yozgan xabarlar soni bo'yicha foydalanuvchilar</div>{buckets}</div></div>
    </div>

    <div class="g2">
      <div class="card"><div class="ch">Qaysi soatda faol (oxirgi 30 kun)</div><div class="cb">
        <div class="hint">Eng faol vaqt: <b>{peak_txt}</b> (Toshkent). Xabar yuborish uchun shu vaqt qulay.</div>
        {_bars(s["hours"], [f"{h:02d}:00" for h in range(24)], "#e8a21c", 100)}
        <div style="display:flex;gap:4px;font-size:10px;color:#9aa3b8;margin-top:4px">{"".join(f'<div style="flex:1;text-align:center">{h if h % 3 == 0 else ""}</div>' for h in range(24))}</div></div></div>
      <div class="card"><div class="ch"><span>So'nggi xabarlar</span><a href="/admin/chats" class="muted" style="text-decoration:none">Hammasi →</a></div>{recent}</div>
    </div>

    <div class="card"><div class="ch">Eng ko'p tanlangan mavzular</div><div class="cb" style="padding:0"><table><tbody>{topics}</tbody></table></div></div>"""
    return pg(content, "dash")


@app.route("/admin/stats")
@lr
def stats():
    month = request.args.get("m") or date.today().strftime("%Y-%m")
    data = get_monthly_stats(month)
    months = get_available_months()
    if month not in months:
        months = [month] + months  # joriy oyda hali xabar bo'lmasa ham ro'yxatda ko'rinsin

    mopts = "".join(
        f'<option value="{m}" {"selected" if m==month else ""}>{m}</option>' for m in months
    )

    def fmt_min(n):
        h, m = divmod(int(n), 60)
        return f"{h} soat {m} daq" if h else f"{m} daq"

    rows = ""
    for u in data["users"]:
        un = f" · @{u['username']}" if u["username"] else ""
        rows += f"""<tr>
        <td><a href="/admin/chat/{u['tid']}" style="color:inherit;text-decoration:none">{u['name']}{un}</a></td>
        <td style="color:#7a8398">{u['tid']}</td>
        <td>{u['messages']}</td>
        <td>{u['active_days']}</td>
        <td>{fmt_min(u['est_minutes'])}</td>
        </tr>"""
    if not rows:
        rows = '<tr><td colspan="5" class="muted" style="padding:16px">Bu oyda AI bilan suhbat bo\'lmagan</td></tr>'

    content = f"""<div class="tt">AI Suhbat statistikasi</div>
    <div class="card"><div class="ch">
    <span>Oy tanlang</span>
    <form method="GET" style="display:flex;gap:8px;align-items:center">
    <select name="m" onchange="this.form.submit()" style="width:auto">{mopts}</select>
    </form></div></div>

    <div class="kpis">
    <div class="kpi"><div class="n" style="color:#1f54e0">{data['total_users']}</div><div class="l">Shu oy gaplashgan userlar</div></div>
    <div class="kpi"><div class="n">{data['total_messages']}</div><div class="l">Jami savol-javob</div></div>
    <div class="kpi"><div class="n" style="color:#1baf7a">{fmt_min(data['total_est_minutes'])}</div><div class="l">Taxminiy jami vaqt</div></div>
    </div>

    <div class="card"><div class="ch">Har bir userning shu oydagi faolligi</div>
    <div class="cb" style="padding:0"><table>
    <thead><tr><th>Ism</th><th>ID</th><th>Xabarlar</th><th>Faol kunlar</th><th>Taxminiy vaqt</th></tr></thead>
    <tbody>{rows}</tbody></table></div></div>

    <p class="muted" style="margin-top:-8px">
    💡 "Taxminiy vaqt" — har kunda foydalanuvchining birinchi va oxirgi xabari orasidagi farq asosida
    hisoblanadi (aniq sekund darajasida kuzatilmagani uchun 100% aniq emas, faqat taxminiy ko'rsatkich).
    </p>"""
    return pg(content, "stats")


@app.route("/admin/users", methods=["GET","POST"])
@lr
def users():
    c = db()
    msg = ""
    if request.method == "POST":
        tid = int(request.form.get("tid",0))
        action = request.form.get("action","")
        today = str(date.today())
        if action == "extend":
            u = c.execute("SELECT trial_days FROM users WHERE telegram_id=?", (tid,)).fetchone()
            days = (u["trial_days"] or 3) + 3
            c.execute("UPDATE users SET status='trial', trial_start=?, trial_days=? WHERE telegram_id=?", (today, days, tid))
            c.commit()
        msg = '<div class="al">✅ Bajarildi</div>'
    c.close()

    q = request.args.get("q","")
    sf = request.args.get("s","all")
    c = db()
    sql = "SELECT * FROM users WHERE 1=1"
    params = []
    if q:
        sql += " AND (name LIKE ? OR CAST(telegram_id AS TEXT) LIKE ?)"
        params += [f"%{q}%", f"%{q}%"]
    if sf != "all":
        sql += " AND status=?"
        params.append(sf)
    sql += " ORDER BY created_at DESC LIMIT 100"
    rows = c.execute(sql, params).fetchall()
    c.close()

    today = str(date.today())
    rh = ""
    for r in rows:
        bm = {"premium":"sbp","trial":"sbt","expired":"sbe","blocked":"sbb"}
        bc = bm.get(r["status"],"sbe")
        pu = r["premium_until"] if "premium_until" in r.keys() else None
        if r["status"] == "premium":
            sl = f"Premium · {pu} gacha" if pu else "Premium · doimiy"
        else:
            sl = {"trial":"Sinov","expired":"Tugagan","blocked":"Bloklangan"}.get(r["status"], r["status"])
        m = r["msg_today"] if r["msg_date"]==today else 0
        eff_lim = effective_daily_limit(r)
        lim_disp = "∞" if eff_lim is None else str(eff_lim)
        eff_exam = effective_exam_limit(r)
        mode = r["mode"] if "mode" in r.keys() else ""
        cur_level = (r["cur_level"] if "cur_level" in r.keys() else "") or ""
        if mode == "daily" and cur_level:
            daraja = f"{cur_level.upper()} · {r['cur_day']}-kun"
        elif mode == "exam" and cur_level:
            daraja = f"{cur_level.upper()} · {r['cur_week']}-hafta imtihon"
        else:
            daraja = "—"
        dl = r["daily_limit"] if "daily_limit" in r.keys() else None
        el = r["exam_limit"] if "exam_limit" in r.keys() else None
        rh += f"""<tr data-tid="{r['telegram_id']}" data-name="{(r['name'] or '—').replace('"','&quot;')}"
        data-status="{r['status']}" data-dl="{dl if dl is not None else ''}" data-el="{el if el is not None else ''}">
        <td>{r["name"] or "—"}</td><td style="color:#7a8398">{r["telegram_id"]}</td>
        <td>{"🔥"+str(r["streak"]) if r["streak"] else "—"}</td>
        <td>{m}/{lim_disp}</td>
        <td style="font-size:12px;color:#5a6070">{daraja}</td>
        <td>{r["last_active"] or "—"}</td>
        <td><span class="{bc}">{sl}</span></td>
        <td style="white-space:nowrap"><a class="btn bo bs" href="/admin/chat/{r['telegram_id']}">💬 Suhbat</a> <button type="button" class="btn bo bs" onclick="openAcc(this)">⚙️ Dostup</button></td></tr>"""

    filt = "".join(f'<option value="{v}" {"selected" if sf==v else ""}>{l}</option>'
                   for v,l in [("all","Hammasi"),("premium","Premium"),("trial","Sinov"),("expired","Tugagan"),("blocked","Bloklangan")])
    content = f"""<div class="tt">Foydalanuvchilar</div>{msg}
    <div class="card"><div class="ch">
    <form method="GET" style="display:flex;gap:8px;align-items:center">
    <input name="q" value="{q}" placeholder="Ism yoki ID..." style="max-width:180px">
    <select name="s" style="width:auto">{filt}</select>
    <button class="btn bo bs" type="submit">Qidirish</button></form></div>
    <div class="cb" style="padding:0"><table>
    <thead><tr><th>Ism</th><th>ID</th><th>Streak</th><th>Bugun/Limit</th><th>Daraja (bot)</th><th>Oxirgi</th><th>Status</th><th>Amal</th></tr></thead>
    <tbody>{rh}</tbody></table></div></div>

    <div id="accBg" class="modal-bg">
      <div class="modal">
        <div class="modal-h"><div class="nm" id="acc-nm"></div><div class="id" id="acc-id"></div></div>
        <div class="modal-b">
          <div class="modal-sub">Dostup muddati</div>
          <label class="opt-row"><input type="radio" name="accmode" value="trial_3"> 🆓 Sinov — 3 kun</label>
          <label class="opt-row"><input type="radio" name="accmode" value="premium_3"> 💳 Premium — 3 kun</label>
          <label class="opt-row"><input type="radio" name="accmode" value="premium_30"> 💳 Premium — 1 oy</label>
          <label class="opt-row"><input type="radio" name="accmode" value="premium_60"> 💳 Premium — 2 oy</label>
          <label class="opt-row"><input type="radio" name="accmode" value="premium_perm"> ♾️ Premium — doimiy</label>
          <label class="opt-row"><input type="radio" name="accmode" value="blocked"> 🚫 Bloklash</label>
          <div id="acc-src" style="display:none">
          <div class="modal-sub">Qanday berildi?</div>
          <div style="display:flex;gap:8px;margin-bottom:10px">
            <label class="opt-row" style="flex:1;border:1px solid #e0e4ef;border-radius:8px;padding:8px 10px"><input type="radio" name="accsrc" value="tolov" checked> 💳 To'lov</label>
            <label class="opt-row" style="flex:1;border:1px solid #e0e4ef;border-radius:8px;padding:8px 10px"><input type="radio" name="accsrc" value="sovga"> 🎁 Sovg'a</label>
          </div>
          <div id="acc-pay" class="two" style="gap:8px">
            <div class="fg"><label>Summa, so'm</label><input id="acc-amount" inputmode="numeric" placeholder="99000"></div>
            <div class="fg"><label>To'lov usuli</label><select id="acc-method"><option>Click</option><option>Payme</option><option>Karta</option><option>Naqd</option></select></div>
          </div>
          <div class="fg"><label>Izoh (ixtiyoriy)</label><input id="acc-note" placeholder="masalan: so'rovnomadan keyin"></div>
          </div>
          <div class="modal-sub">To'lovlar tarixi</div>
          <div id="acc-hist" class="muted">…</div>
          <div class="modal-sub">Limitlar (shu userga xos)</div>
          <div class="fg"><label>Kunlik suhbat limiti</label><input id="acc-dl" placeholder="bo'sh=standart, 0=cheksiz, son=maxsus"></div>
          <div class="fg"><label>Imtihon savollari soni</label><input id="acc-el" placeholder="bo'sh=standart, son=maxsus"></div>
        </div>
        <div class="modal-f">
          <button type="button" class="btn bp" style="flex:1" onclick="saveAcc()">💾 Saqlash</button>
          <button type="button" class="btn bo" onclick="closeAcc()">Yopish</button>
        </div>
        <div class="danger-zone">
          <div class="modal-sub" style="color:#c42b3a">Xavfli hudud</div>
          <button type="button" class="btn bs btn-danger" onclick="delUser()">🗑 Foydalanuvchini butunlay o'chirish</button>
        </div>
      </div>
    </div>

    <script>
    var ACC_TID=null;
    function openAcc(btn){{
      var tr=btn.closest('tr');
      ACC_TID=tr.dataset.tid;
      document.getElementById('acc-nm').textContent=tr.dataset.name;
      document.getElementById('acc-id').textContent='ID: '+tr.dataset.tid;
      document.querySelectorAll('input[name=accmode]').forEach(function(x){{x.checked=false;}});
      document.getElementById('acc-dl').value=tr.dataset.dl||'';
      document.getElementById('acc-el').value=tr.dataset.el||'';
      document.getElementById('acc-src').style.display='none';
      document.getElementById('acc-amount').value=''; document.getElementById('acc-note').value='';
      loadHist();
      document.getElementById('accBg').classList.add('on');
    }}
    var PRICE={{premium_30:99000}};
    document.addEventListener('change',function(e){{
      if(e.target.name==='accmode'){{
        var prem=e.target.value.indexOf('premium')===0;
        document.getElementById('acc-src').style.display=prem?'block':'none';
        document.getElementById('acc-amount').value=PRICE[e.target.value]||'';
      }}
      if(e.target.name==='accsrc') document.getElementById('acc-pay').style.display=e.target.value==='tolov'?'grid':'none';
    }});
    var SRCNM={{tolov:"To'lov",sovga:"Sovg'a",promo:'Promokod',nomalum:"Noma'lum"}};
    async function loadHist(){{
      var box=document.getElementById('acc-hist'); box.textContent='…';
      var r=await fetch('/admin/users/'+ACC_TID+'/payments'); var list=await r.json();
      if(!list.length){{box.textContent='Hali yozuv yo\\'q';return;}}
      box.innerHTML=list.map(function(p){{
        var t=(p.amount?p.amount.toLocaleString('ru-RU')+' so\\'m · ':'')+(p.days?p.days+' kun':'')+(p.note?' · '+p.note.replace(/</g,'&lt;'):'');
        var fix=p.source==='nomalum'?' <button type="button" class="btn bo bs" onclick="fixSrc('+p.id+',\\'tolov\\')">To\\'lov edi</button> <button type="button" class="btn bo bs" onclick="fixSrc('+p.id+',\\'sovga\\')">Sovg\\'a edi</button>':'';
        return '<div style="padding:6px 0;border-bottom:1px solid #f0f2f8;font-size:12px"><b>'+SRCNM[p.source]+'</b> · '+(p.created_at||'').slice(0,10)+(t?' · '+t:'')+fix+'</div>';
      }}).join('');
    }}
    async function fixSrc(id,src){{
      await fetch('/admin/payments/'+id+'/source',{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify({{source:src}})}});
      loadHist();
    }}
    function closeAcc(){{document.getElementById('accBg').classList.remove('on');}}
    async function saveAcc(){{
      var m=document.querySelector('input[name=accmode]:checked');
      var src=document.querySelector('input[name=accsrc]:checked');
      var body={{tid:ACC_TID, mode: m?m.value:'', limit_val:document.getElementById('acc-dl').value, exam_val:document.getElementById('acc-el').value,
                source: src?src.value:'tolov', amount: document.getElementById('acc-amount').value.replace(/\D/g,''),
                method: document.getElementById('acc-method').value, note: document.getElementById('acc-note').value}};
      var r=await fetch('/admin/users/update',{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify(body)}});
      if(r.ok){{location.reload();}}else{{alert('Xato yuz berdi');}}
    }}
    async function delUser(){{
      var nm=document.getElementById('acc-nm').textContent;
      if(!confirm('Rostdan ham "'+nm+'" (ID '+ACC_TID+') butunlay o\\'chirilsinmi?\\n\\nBarcha suhbat tarixi, streak, dostup va sozlamalar QAYTARIB BO\\'LMAS holda o\\'chib ketadi!'))return;
      if(!confirm('Ishonchingiz komilmi? Bu amalni ORQAGA QAYTARIB BO\\'LMAYDI.'))return;
      var r=await fetch('/admin/users/delete',{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify({{tid:ACC_TID}})}});
      if(r.ok){{location.reload();}}else{{alert('Xato yuz berdi');}}
    }}
    </script>

    <div class="card"><div class="ch">Tez dostup berish</div><div class="cb">
    <form method="POST" style="display:flex;gap:8px;align-items:flex-end" onsubmit="return quickGrant(event)">
    <div class="fg" style="flex:1;margin:0"><label>Telegram ID</label><input id="qg-tid" placeholder="12345678"></div>
    <div class="fg" style="width:220px;margin:0"><label>Tur</label>
    <select id="qg-mode">
    <option value="premium_perm">Premium — cheksiz</option>
    <option value="premium_3">Premium — 3 kun</option>
    <option value="premium_30">Premium — 1 oy</option>
    <option value="premium_60">Premium — 2 oy</option>
    <option value="trial_3">Sinov — 3 kun</option>
    </select></div>
    <div class="fg" style="width:150px;margin:0"><label>Manba</label><select id="qg-src"><option value="tolov">💳 To'lov</option><option value="sovga">🎁 Sovg'a</option></select></div>
    <button type="submit" class="btn bp">Berish</button></form></div></div>
    <script>
    async function quickGrant(e){{
      e.preventDefault();
      var tid=document.getElementById('qg-tid').value.trim();
      if(!tid)return false;
      var mode=document.getElementById('qg-mode').value;
      var r=await fetch('/admin/users/update',{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify({{tid:tid,mode:mode,source:document.getElementById('qg-src').value}})}});
      if(r.ok){{location.reload();}}else{{alert('Xato — ID topilmadi bo\\'lishi mumkin (avval botga /start bergan bo\\'lishi kerak)');}}
      return false;
    }}
    </script>"""
    return pg(content, "users")


@app.route("/admin/users/update", methods=["POST"])
@lr
def users_update():
    d = request.get_json(force=True, silent=True) or {}
    try:
        tid = int(d.get("tid", 0))
    except (TypeError, ValueError):
        return jsonify({"ok": False, "error": "tid"}), 400
    if not tid:
        return jsonify({"ok": False, "error": "tid"}), 400
    if not get_user(tid):
        from database import create_user
        create_user(tid, "", "")

    mode = (d.get("mode") or "").strip()
    mode_map = {
        "trial_3": ("trial", 3),
        "premium_3": ("premium_dated", 3),
        "premium_30": ("premium_dated", 30),
        "premium_60": ("premium_dated", 60),
        "premium_perm": ("premium_permanent", None),
        "blocked": ("blocked", None),
    }
    if mode in mode_map:
        m, days = mode_map[mode]
        grant_access(tid, m, days)
        if m.startswith("premium"):
            from payments_segments import add_payment
            src = d.get("source") if d.get("source") in ("tolov", "sovga") else "tolov"
            amt = str(d.get("amount") or "").strip()
            add_payment(tid, src, days=days, amount=int(amt) if amt.isdigit() else 0,
                        method=(d.get("method") or "") if src == "tolov" else "", note=(d.get("note") or "").strip())

    if "limit_val" in d:
        raw = (d.get("limit_val") or "").strip().lower()
        if raw in ("", "standart", "default", "-"):
            set_daily_limit(tid, None)
        elif raw in ("cheksiz", "unlimited", "0", "inf", "∞"):
            set_daily_limit(tid, 0)
        else:
            try:
                set_daily_limit(tid, max(1, int(raw)))
            except ValueError:
                pass

    if "exam_val" in d:
        raw = (d.get("exam_val") or "").strip().lower()
        if raw in ("", "standart", "default", "-"):
            set_exam_limit(tid, None)
        else:
            try:
                set_exam_limit(tid, max(1, int(raw)))
            except ValueError:
                pass

    return jsonify({"ok": True})


@app.route("/admin/users/delete", methods=["POST"])
@lr
def users_delete():
    """Userni bazadan BUTUNLAY o'chiradi (suhbat tarixi bilan birga). Qaytarib bo'lmaydi."""
    d = request.get_json(force=True, silent=True) or {}
    try:
        tid = int(d.get("tid", 0))
    except (TypeError, ValueError):
        return jsonify({"ok": False, "error": "tid"}), 400
    if not tid:
        return jsonify({"ok": False, "error": "tid"}), 400
    delete_user(tid)
    return jsonify({"ok": True})


@app.route("/admin/streak", methods=["GET","POST"])
@lr
def streak():
    c = db()
    msg = ""
    if request.method == "POST":
        for k,v in request.form.items():
            if k.startswith("m_"):
                c.execute("UPDATE streak_msgs SET message=? WHERE id=?", (v, k[2:]))
        c.commit(); msg = '<div class="al">✅ Saqlandi!</div>'
    rows = c.execute("SELECT * FROM streak_msgs ORDER BY range_start").fetchall()
    c.close()
    rh = ""
    for r in rows:
        rl = f"–{r['range_end']}" if r["range_end"] else "+"
        rh += f"""<div style="display:flex;align-items:center;gap:10px;padding:10px 0;border-bottom:1px solid #f0f2f8">
        <span style="background:#fff8ec;color:#7a4a00;border-radius:5px;padding:3px 9px;font-size:11px;min-width:80px;text-align:center">{r["range_start"]}{rl} kun</span>
        <input name="m_{r['id']}" value="{r['message']}" style="flex:1;font-size:12px"></div>"""
    content = f"""<div class="tt">Streak xabarlari</div>{msg}
    <div class="card"><div class="ch">Xabarlarni tahrirlash</div><div class="cb">
    <p style="font-size:12px;color:#7a8398;margin-bottom:12px">💡 <code>{{streak}}</code> — kun soni avtomatik qo'yiladi</p>
    <form method="POST">{rh}<button type="submit" class="btn bp" style="margin-top:16px">Saqlash</button></form>
    </div></div>"""
    return pg(content, "streak")


@app.route("/admin/topics", methods=["GET","POST"])
@lr
def topics():
    from lesson_api import scan_lesson_titles, match_topic_day, topic_level
    c = db()
    msg = ""
    report = ""
    if request.method == "POST":
        act = request.form.get("action", "")
        if act == "update":
            for i, (tid, t, d, ld) in enumerate(zip(request.form.getlist("id[]"), request.form.getlist("t[]"),
                                                    request.form.getlist("d[]"), request.form.getlist("ld[]"))):
                ld = int(ld) if ld.strip().isdigit() and int(ld) > 0 else None
                c.execute("UPDATE topics SET title=?,description=?,ord=?,lesson_day=? WHERE id=?", (t, d, i + 1, ld, tid))
            c.commit(); msg = '<div class="al">✅ Saqlandi!</div>'
        elif act == "add":
            t = request.form.get("nt","")
            d = request.form.get("nd","")
            if t:
                mo = c.execute("SELECT MAX(ord) as m FROM topics").fetchone()["m"] or 0
                c.execute("INSERT INTO topics (title,description,ord) VALUES (?,?,?)", (t,d,mo+1))
                c.commit()
        elif act.startswith("del:"):
            c.execute("DELETE FROM topics WHERE id=?", (act[4:],)); c.commit()
        elif act == "autolink":
            # Ilovadan dars nomlarini olib, kun yozilmagan mavzularni eng mos dars kuniga bog'laydi
            titles = {lv: scan_lesson_titles(lv) for lv in ("A1", "B1")}
            if not titles["A1"] and not titles["B1"]:
                msg = '<div class="al" style="background:#fde8e8;color:#b91c1c">❌ Ilovadan darslar olinmadi (ILOVA_URL / BOT_API_SECRET ni tekshiring)</div>'
            else:
                lines = []
                for r in c.execute("SELECT * FROM topics WHERE lesson_day IS NULL ORDER BY ord").fetchall():
                    lv = topic_level(r["title"])
                    day = match_topic_day(f"{r['description'] or ''} {r['title']}", titles.get(lv, {}))
                    if day:
                        c.execute("UPDATE topics SET lesson_day=? WHERE id=?", (day, r["id"]))
                        lines.append(f"<tr><td>{_h.escape(r['title'])}</td><td>{lv} · {day}-kun</td>"
                                     f"<td>{_h.escape(titles[lv][day])}</td></tr>")
                    else:
                        lines.append(f"<tr><td>{_h.escape(r['title'])}</td><td style='color:#b45f06'>topilmadi</td><td></td></tr>")
                c.commit()
                allt = "".join(f"<tr><td>{lv} · {d}-kun</td><td>{_h.escape(t)}</td></tr>"
                               for lv in ("A1", "B1") for d, t in sorted(titles[lv].items()))
                msg = (f'<div class="al">✅ Ilovadan {len(titles["A1"])} ta A1 va {len(titles["B1"])} ta B1 darsi topildi. '
                       'Natijani tekshiring, noto\'g\'ri bo\'lsa kunni qo\'lda o\'zgartirib «Saqlash» ni bosing.</div>')
                report = (f'<div class="card"><div class="ch">Avto-bog\'lash natijasi</div><div class="cb">'
                          f'<table><thead><tr><th>Mavzu</th><th>Bog\'landi</th><th>Ilovadagi dars nomi</th></tr></thead>'
                          f'<tbody>{"".join(lines) or "<tr><td>Hamma mavzuda kun allaqachon yozilgan</td></tr>"}</tbody></table>'
                          f'<details style="margin-top:12px"><summary>Ilovadagi barcha dars kunlari</summary>'
                          f'<table>{allt}</table></details></div></div>')
    rows = c.execute("SELECT * FROM topics ORDER BY ord").fetchall()
    c.close()
    rh = ""
    for r in rows:
        ld = r["lesson_day"] or ""
        rh += f"""<tr><input type="hidden" name="id[]" value="{r['id']}">
        <td style="color:#7a8398;width:30px">{r['ord']}</td>
        <td><input name="t[]" value="{_h.escape(r['title'] or '')}" style="font-size:12px"></td>
        <td><input name="d[]" value="{_h.escape(r['description'] or '')}" style="font-size:12px"></td>
        <td style="width:90px"><input name="ld[]" value="{ld}" placeholder="AI" style="font-size:12px;width:70px"></td>
        <td><button type="submit" name="action" value="del:{r['id']}" class="btn bs" style="background:#e42a3b;color:#fff"
             onclick="return confirm('Mavzu o\\'chirilsinmi?')">O'ch</button></td></tr>"""
    content = f"""<div class="tt">Mavzular</div>{msg}{report}
    <div class="card"><div class="ch">Mavzular</div><div class="cb">
    <p style="font-size:12.5px;color:#7a8398;margin-bottom:12px">📗 <b>Ilova kuni</b> — mavzu shu kunning darsiga bog'lanadi:
    suhbatdagi 5 so'z va 5 ibora ilovadagi o'sha darsning haqiqiy lug'atidan olinadi (A1/B1 — sarlavhadagi prefiksdan).
    Bo'sh qolsa — so'zlarni AI o'zi tanlaydi. Dars kunlari: 1, 4, 8, 11, 15, 18, ...</p>
    <form method="POST" style="margin-bottom:14px"><button type="submit" name="action" value="autolink" class="btn bs"
      onclick="this.textContent='Ilovadan olinyapti... (1 daqiqagacha)'">🔗 Ilovadan avtomatik bog'lash (kun yozilmaganlarni)</button></form>
    <form method="POST">
    <table><thead><tr><th>#</th><th>Sarlavha</th><th>Tavsif</th><th>Ilova kuni</th><th></th></tr></thead><tbody>{rh}</tbody></table>
    <button type="submit" name="action" value="update" class="btn bp" style="margin-top:14px">Saqlash</button></form>
    <hr style="margin:16px 0;border:none;border-top:1px solid #e8ecf6">
    <form method="POST"><input type="hidden" name="action" value="add">
    <div style="display:flex;gap:8px"><input name="nt" placeholder="Mavzu nomi" style="flex:1">
    <input name="nd" placeholder="Tavsif" style="flex:1">
    <button type="submit" class="btn bp">Qo'shish</button></div></form>
    </div></div>"""
    return pg(content, "topics")


@app.route("/admin/broadcast", methods=["GET","POST"])
@lr
def broadcast():
    msg = ""
    if request.method == "POST":
        text = request.form.get("text","")
        mt = request.form.get("media_type","")
        mid = request.form.get("media_file_id","").strip()
        f = request.files.get("media_file")
        import payments_segments as PS
        raw_f = request.form.get("filters")
        if raw_f is not None:
            tids = PS.segment_ids(PS.parse_filters(raw_f))
        else:
            tids = get_users_for_broadcast(request.form.get("target", "all"))
        base = f"https://api.telegram.org/bot{TOKEN}"
        sent = 0

        file_bytes = None
        file_name = None
        if mt and f and f.filename:
            file_bytes = f.read()
            file_name = f.filename

        for tid in tids:
            try:
                if mt and file_bytes and not mid:
                    # Birinchi yuborishda haqiqiy faylni ko'taramiz, javobdan file_id ni olib qolamiz
                    r = req.post(f"{base}/send{mt.capitalize()}", timeout=30,
                                 data={"chat_id": tid, "caption": text},
                                 files={mt: (file_name, file_bytes)})
                    try:
                        res = r.json()
                        node = res.get("result", {})
                        fid_obj = node.get(mt)
                        if isinstance(fid_obj, list):  # photo -> massiv, eng kattasi oxirida
                            fid_obj = fid_obj[-1]
                        if fid_obj and fid_obj.get("file_id"):
                            mid = fid_obj["file_id"]  # qolgan userlar uchun tezkor qayta ishlatamiz
                    except Exception:
                        pass
                elif mt=="photo" and mid: req.post(f"{base}/sendPhoto", json={"chat_id":tid,"photo":mid,"caption":text}, timeout=10)
                elif mt=="video" and mid: req.post(f"{base}/sendVideo", json={"chat_id":tid,"video":mid,"caption":text}, timeout=10)
                elif mt=="audio" and mid: req.post(f"{base}/sendAudio", json={"chat_id":tid,"audio":mid,"caption":text}, timeout=10)
                elif mt=="voice" and mid: req.post(f"{base}/sendVoice", json={"chat_id":tid,"voice":mid,"caption":text}, timeout=10)
                elif mt=="document" and mid: req.post(f"{base}/sendDocument", json={"chat_id":tid,"document":mid,"caption":text}, timeout=10)
                elif text:
                    r = req.post(f"{base}/sendMessage", json={"chat_id":tid,"text":text,"parse_mode":"HTML"}, timeout=10)
                    if not r.json().get("ok"):
                        continue
                sent += 1
            except Exception:
                pass
        msg = f'<div class="al">✅ {sent} ta foydalanuvchiga yuborildi (tanlangan: {len(tids)}).</div>'

    topts = "".join(f'<option value="{v}">{l}</option>' for v,l in [
        ("all","Hammaga"),("premium","Premiumga"),("trial","Sinov userlarga"),
        ("expired","Muddati tugaganlarga"),("inactive_3","3+ kun kelmayotganlarga"),
        ("inactive_5","5+ kun kelmayotganlarga"),("inactive_10","10+ kun kelmayotganlarga"),
        ("streak_5","Streak 5🔥"),("streak_10","Streak 10🔥"),("streak_20","Streak 20"),
        ("streak_30","Streak 30"),("streak_50","Streak 50"),("streak_60","Streak 60"),
        ("promo_all","🎟 Promokod bilan kirganlar (hammasi)")] +
        [(f"promo:{p['code']}", f"🎟 Promokod: {p['code']}") for p in list_promos()])
    mopts = "".join(f'<option value="{v}">{l}</option>' for v,l in [
        ("","Faqat matn"),("photo","🖼 Rasm"),("video","🎬 Video"),
        ("audio","🎵 Audio"),("voice","🎤 Ovozli"),("document","📄 PDF")])
    import payments_segments as PS
    from admin_growth import seg_widget
    pre = PS.preset(request.args.get("preset", ""))
    prefill = pre[4] if pre else PS.parse_filters(request.args.get("f"))
    widget = seg_widget(prefill)
    content = f"""<div class="tt">Xabar yuborish</div>{msg}
    <form method="POST" enctype="multipart/form-data">
    <div class="card"><div class="ch">1 · Kimga</div><div class="cb">{widget}</div></div>
    <div class="card"><div class="ch">2 · Xabar</div><div class="cb">
    <div class="fg"><label>Matn</label><textarea name="text" rows="4" placeholder="Xabar matni..."></textarea></div>
    <div class="fg"><label>Media turi (ixtiyoriy)</label><select name="media_type">{mopts}</select></div>
    <div class="two">
    <div class="fg"><label>📎 Kompyuterdan fayl yuklash</label><input type="file" name="media_file"></div>
    <div class="fg"><label>yoki tayyor File ID (ixtiyoriy)</label><input name="media_file_id" placeholder="AgACBg..."></div>
    </div>
    <p style="font-size:12px;color:#7a8398;margin:-6px 0 14px">💡 Fayl yuklasangiz, File ID kerak emas — avtomatik yuboriladi. Media turini ham tanlashni unutmang.</p>
    <button type="submit" class="btn bp" onclick="return confirm('Xabar tanlangan foydalanuvchilarga yuborilsinmi?')">Yuborish</button></div></div></form>
    <p class="muted">So'rovnoma yubormoqchi bo'lsangiz — <a href="/admin/surveys">So'rovnomalar</a> bo'limiga o'ting.</p>"""
    return pg(content, "bc")


@app.route("/admin/settings", methods=["GET","POST"])
@lr
def settings():
    msg = ""
    if request.method == "POST":
        sec = request.form.get("sec")
        if sec == "bot":
            for k in ["free_limit","exam_questions","daily_start_text","welcome_text","welcome_media_type","welcome_media_file_id",
                      "daily_text","daily_media_type","daily_media_file_id","daily_time",
                      "daily_target","trial_expired_text","no_access_text"]:
                ss(k, request.form.get(k,""))
            ss("daily_enabled", "1" if request.form.get("daily_enabled") else "0")
            td = request.form.get("trial_days", "0").strip()
            ss("trial_days", str(int(td)) if td.isdigit() else "0")
            msg = '<div class="al">✅ Saqlandi!</div>'
        elif sec == "admin":
            if request.form.get("pw"): ss("admin_password", request.form.get("pw"))
            ss("admin_login", request.form.get("login","admin"))
            msg = '<div class="al">✅ Admin ma\'lumotlari yangilandi!</div>'

    def g(k): return gs(k) or ""
    mo = lambda cur: "".join(f'<option value="{v}" {"selected" if v==cur else ""}>{l}</option>'
                             for v,l in [("","Faqat matn"),("photo","🖼 Rasm"),("video","🎬 Video"),
                                        ("video_note","⭕ Dumaloq"),("audio","🎵 Audio"),("voice","🎤 Ovozli")])
    to = lambda cur: "".join(f'<option value="{v}" {"selected" if v==cur else ""}>{l}</option>'
                             for v,l in [("all","Hammaga"),("trial","Sinov userlarga"),("premium","Premiumga")])
    content = f"""<div class="tt">Sozlamalar</div>{msg}
    <div class="two">
    <div class="card"><div class="ch">Bot sozlamalari</div><div class="cb"><form method="POST">
    <input type="hidden" name="sec" value="bot">
    <div class="fg"><label>Bepul kunlik limit</label><input type="number" name="free_limit" value="{g('free_limit') or '3'}"></div>
    <div class="fg"><label>🎓 Imtihon — hafta oxirida nechta savol beriladi</label><input type="number" min="1" name="exam_questions" value="{g('exam_questions') or '5'}"></div>
    <div class="fg"><label>📚 Kunlik dars — boshlash xabari (ilovadan kirganda). <code>{{topic}}</code> — kun mavzusi avtomatik qo'yiladi</label>
    <textarea name="daily_start_text" rows="2">{g('daily_start_text') or "Salom! Bugun «{topic}» mavzusida gaplashamiz. Tayyormisiz?"}</textarea></div>
    <div class="fg"><label>Salomlashuv matni</label><textarea name="welcome_text" rows="3">{g('welcome_text')}</textarea></div>
    <div class="two"><div class="fg"><label>Media turi</label><select name="welcome_media_type">{mo(g('welcome_media_type'))}</select></div>
    <div class="fg"><label>File ID</label><input name="welcome_media_file_id" value="{g('welcome_media_file_id')}"></div></div>
    <div class="fg"><label>Kundalik xabar</label><textarea name="daily_text" rows="2">{g('daily_text')}</textarea></div>
    <div class="two"><div class="fg"><label>Media turi</label><select name="daily_media_type">{mo(g('daily_media_type'))}</select></div>
    <div class="fg"><label>File ID</label><input name="daily_media_file_id" value="{g('daily_media_file_id')}"></div></div>
    <div class="two">
    <div class="fg"><label>Vaqt</label><input type="time" name="daily_time" value="{g('daily_time') or '09:00'}"></div>
    <div class="fg"><label>Kimga</label><select name="daily_target">{to(g('daily_target'))}</select></div></div>
    <div class="fg"><label style="display:flex;align-items:center;gap:8px">
    <input type="checkbox" name="daily_enabled" value="1" {'checked' if g('daily_enabled')=='1' else ''} style="width:auto">
    Kundalik xabar yoqilgan</label></div>
    <div class="fg"><label>🆓 Yangi userlarga bepul sinov (kun). <b>0 = o'chiq</b> — Premium yoki promokodsiz kirish yo'q</label>
    <input type="number" min="0" name="trial_days" value="{g('trial_days') or '0'}"></div>
    <div class="fg"><label>Dostupi yo'q yangi userga xabar (sinov o'chiq paytda)</label>
    <textarea name="no_access_text" rows="4">{_h.escape(g('no_access_text') or NO_ACCESS_TEXT)}</textarea></div>
    <div class="fg"><label>Sinov tugaganda xabar</label><input name="trial_expired_text" value="{g('trial_expired_text')}"></div>
    <button type="submit" class="btn bp">Saqlash</button></form></div></div>
    <div class="card"><div class="ch">Admin kirish</div><div class="cb"><form method="POST">
    <input type="hidden" name="sec" value="admin">
    <div class="fg"><label>Login</label><input name="login" value="{g('admin_login') or 'admin'}"></div>
    <div class="fg"><label>Yangi parol</label><input type="password" name="pw" placeholder="••••••••"></div>
    <button type="submit" class="btn bp">Saqlash</button></form></div></div></div>"""
    return pg(content, "sett")



BOT_USERNAME = os.environ.get("BOT_USERNAME", "zamira_suhbatdosh_bot")


def _pstat(r):
    s = r["status"] or "—"
    return {"premium": "⭐ Premium", "trial": "Sinov", "expired": "Tugagan", "blocked": "Bloklangan"}.get(s, s)


@app.route("/admin/promo", methods=["GET", "POST"])
@lr
def promo():
    msg = ""
    if request.method == "POST":
        act = request.form.get("action", "")
        if act == "create":
            try:
                days = int(request.form.get("days") or 7)
                mx = int(request.form.get("max_uses") or 0)
            except ValueError:
                days, mx = 7, 0
            ok, res = create_promo(request.form.get("code", ""), days, mx,
                                   request.form.get("expires_on") or None, request.form.get("note", ""))
            msg = f'<div class="al">✅ Promokod yaratildi: <b>{_h.escape(res)}</b></div>' if ok else \
                  f'<div class="al" style="background:#fde8ea;color:#c42b3a">❌ {_h.escape(res)}</div>'
        elif act == "toggle":
            toggle_promo(request.form.get("code", "")); msg = '<div class="al">✅ Holat o\'zgardi</div>'
        elif act == "delete":
            delete_promo(request.form.get("code", "")); msg = '<div class="al">✅ O\'chirildi (ishtirokchilar tarixi saqlanadi)</div>'
    rows = ""
    for p in list_promos():
        code = _h.escape(p["code"])
        lim = p["max_uses"] or "∞"
        exp = _h.escape(p["expires_on"] or "—")
        st = '<span class="sbp">Faol</span>' if p["active"] else '<span class="sbe">O\'chirilgan</span>'
        tog = "O'chirish" if p["active"] else "Yoqish"
        link = f"https://t.me/{BOT_USERNAME}?start=p_{code}"
        rows += f"""<tr><td><a href="/admin/promo/{code}"><b>{code}</b></a><div class="muted">{_h.escape(p['note'] or '')}</div></td>
        <td>{p['days']} kun</td><td>{p['used']} / {lim}</td><td>{exp}</td><td>{st}</td>
        <td><input readonly value="{link}" onclick="this.select()" style="font-size:11px"></td>
        <td style="white-space:nowrap"><a class="btn bo bs" href="/admin/promo/{code}">Ishtirokchilar ({p['cnt']})</a>
        <form method="POST" style="display:inline"><input type="hidden" name="code" value="{code}"><input type="hidden" name="action" value="toggle">
        <button class="btn bo bs">{tog}</button></form></td></tr>"""
    empty1 = '<tr><td colspan="7" class="muted">Hali promokod yoq</td></tr>'
    content = f"""<div class="tt">Promokodlar</div>{msg}
    <div class="card"><div class="ch">Yangi promokod</div><div class="cb"><form method="POST">
    <input type="hidden" name="action" value="create">
    <div class="two"><div class="fg"><label>Kod (masalan: 5, ZAMIRA7, INSTA)</label><input name="code" required></div>
    <div class="fg"><label>Necha kun Premium</label><input type="number" name="days" value="7" min="1"></div></div>
    <div class="two"><div class="fg"><label>Maksimal foydalanish (0 = cheksiz)</label><input type="number" name="max_uses" value="0" min="0"></div>
    <div class="fg"><label>Kod muddati (ixtiyoriy)</label><input type="date" name="expires_on"></div></div>
    <div class="fg"><label>Izoh (qayerga berilgani, ixtiyoriy)</label><input name="note" placeholder="Masalan: Instagram reklama, dekabr"></div>
    <button class="btn bp">Yaratish</button></form></div></div>
    <div class="card"><div class="ch">Barcha promokodlar</div><div class="cb" style="overflow-x:auto"><table>
    <tr><th>Kod</th><th>Muddat</th><th>Ishlatilgan</th><th>Kod tugashi</th><th>Holat</th><th>Havola (avto-kirish)</th><th></th></tr>
    {rows or empty1}</table></div></div>"""
    return pg(content, "promo")


@app.route("/admin/promo/<code>", methods=["GET", "POST"])
@lr
def promo_detail(code):
    code = norm_code(code)
    msg = ""
    parts = promo_participants(code)
    if request.method == "POST":
        text = (request.form.get("text") or "").strip()
        who = request.form.get("who", "all")
        today = date.today()
        sent = 0
        for r in parts:
            if not r["telegram_id"]: continue
            if who == "inactive_3":
                la = r["last_active"]
                if la and la >= str(today - timedelta(days=3)): continue
            elif who == "expired" and r["status"] != "expired": continue
            elif who == "active_premium" and r["status"] != "premium": continue
            if text:
                tg("sendMessage", chat_id=r["telegram_id"], text=text, parse_mode="HTML")
                sent += 1
        msg = f'<div class="al">✅ {sent} ta ishtirokchiga yuborildi</div>'
    n = len(parts)
    active = sum(1 for r in parts if r["status"] == "premium")
    expired = sum(1 for r in parts if r["status"] == "expired")
    today_s = str(date.today())
    inact = sum(1 for r in parts if not r["last_active"] or r["last_active"] < str(date.today() - timedelta(days=3)))
    rows = ""
    for r in parts:
        un = f"@{_h.escape(r['username'])}" if r["username"] else ""
        rows += f"""<tr><td><a href="/admin/chat/{r['telegram_id']}" style="color:inherit;text-decoration:none"><b>{_h.escape(r['name'] or '—')}</b></a><div class="muted">{un} · {r['telegram_id']} · <a href="/admin/chat/{r['telegram_id']}">💬 suhbat</a></div></td>
        <td>{_h.escape((r['redeemed_at'] or '')[:10])}</td><td>{_h.escape(r['promo_until'] or '—')}</td>
        <td>{_pstat(r)}</td><td>{r['streak'] or 0}🔥</td><td>{_h.escape(r['last_active'] or '—')}</td></tr>"""
    empty2 = '<tr><td colspan="6" class="muted">Hali hech kim kiritmagan</td></tr>'
    content = f"""<div class="tt"><a href="/admin/promo" style="color:#7a8398;text-decoration:none">← Promokodlar</a> · {_h.escape(code)}</div>{msg}
    <div class="kpis">
    <div class="kpi"><div class="n">{n}</div><div class="l">Ishtirokchilar</div></div>
    <div class="kpi"><div class="n" style="color:#1baf7a">{active}</div><div class="l">Hozir Premium</div></div>
    <div class="kpi"><div class="n" style="color:#e42a3b">{expired}</div><div class="l">Muddati tugagan</div></div>
    <div class="kpi"><div class="n" style="color:#7a4a00">{inact}</div><div class="l">3+ kun kelmagan</div></div></div>
    <div class="card"><div class="ch">Ishtirokchilarga xabar</div><div class="cb"><form method="POST">
    <div class="fg"><label>Kimga?</label><select name="who"><option value="all">Hammasiga</option>
    <option value="inactive_3">3+ kun kelmaganlarga</option><option value="active_premium">Premium faollarga</option>
    <option value="expired">Muddati tugaganlarga</option></select></div>
    <div class="fg"><label>Matn</label><textarea name="text" rows="3" placeholder="Xabar matni..."></textarea></div>
    <button class="btn bp">Yuborish</button></form></div></div>
    <div class="card"><div class="ch">Ishtirokchilar</div><div class="cb" style="overflow-x:auto"><table>
    <tr><th>Foydalanuvchi</th><th>Kiritgan sana</th><th>Premium gacha</th><th>Holat</th><th>Streak</th><th>Oxirgi faollik</th></tr>
    {rows or empty2}</table></div></div>"""
    return pg(content, "promo")

_ST = {"premium": ("Premium", "#12915a"), "trial": ("Sinov", "#b45f06"), "expired": ("Tugagan", "#7a8398"), "blocked": ("Bloklangan", "#c42b3a")}


def _initials(name):
    p = [x for x in (name or "").replace("@", " ").split() if x]
    return ((p[0][0] + (p[1][0] if len(p) > 1 else "")) if p else "?").upper()


@app.route("/admin/lesson-check")
@lr
def lesson_check():
    """Dars tekshiruvi: ilovadan kun uchun nima kelayotgani va bot qaysi lug'atni olishi."""
    from lesson_api import lesson_debug
    level = (request.args.get("level") or "a1").lower()
    day = request.args.get("day") or ""
    res = ""
    if day:
        d = lesson_debug(level, day)
        rows = "".join(
            f'<tr><td>{k}-kun</td><td>{v["http"]}</td><td>{"✅" if v["ok"] else "❌"}</td><td>{_h.escape(v["topic"])}</td>'
            f'<td>{v["vocab"]}</td><td>{v["formulas"]}</td><td>{_h.escape(v["err"])}</td></tr>' for k, v in d["raw"].items())
        f = d["filled"]
        fl = (f'<b>Bot tanlaydi:</b> {f["vocab"]} so\'z, {f["formulas"]} ibora (lug\'at manbasi: {f["source_day"]}-kun, qism {f["slice"]}/3)<br>'
              f'Namuna: {_h.escape(", ".join(x or "" for x in f["sample"]))}') if f else '<b style="color:#b91c1c">Bot dars topa olmadi</b> (ilova javob bermadi yoki dars yo\'q)'
        res = (f'<div class="card" style="margin-top:16px"><div class="cb"><div class="muted">ILOVA_URL: {_h.escape(d["ilova_url"])}</div>'
               f'<table style="margin:10px 0"><thead><tr><th>Kun</th><th>HTTP</th><th>OK</th><th>Mavzu</th><th>So\'z</th><th>Ibora</th><th>Xato</th></tr></thead><tbody>{rows}</tbody></table>'
               f'{fl}{"<br>" + _h.escape(d["error"]) if d["error"] else ""}</div></div>')
    content = f"""<h2 style="margin:0 0 12px">🔎 Dars tekshiruvi</h2>
    <form method="GET" style="display:flex;gap:8px;align-items:center">
      <select name="level"><option value="a1" {"selected" if level == "a1" else ""}>A1</option><option value="b1" {"selected" if level == "b1" else ""}>B1</option></select>
      <input name="day" type="number" min="1" value="{_h.escape(day)}" placeholder="Kun (masalan 5)" style="width:160px"><button class="btn bp">Tekshirish</button>
    </form>{res}"""
    return pg(content, "bulk")


@app.route("/admin/bulk", methods=["GET", "POST"])
@lr
def bulk_premium():
    """Ko'p foydalanuvchiga bir yo'la Premium berish: Telegram ID larni qo'yasiz, kunni tanlaysiz."""
    import re
    report = ""
    ids_txt = ""
    days = 60
    if request.method == "POST":
        ids_txt = request.form.get("ids", "")
        try:
            days = max(1, min(3650, int(request.form.get("days") or 60)))
        except ValueError:
            days = 60
        notify = request.form.get("notify") == "1"
        bsrc = request.form.get("source") if request.form.get("source") in ("tolov", "sovga") else "sovga"
        from payments_segments import add_payment
        ids = []
        for x in re.findall(r"\d{5,}", ids_txt):
            v = int(x)
            if v not in ids:
                ids.append(v)
        done, created, failed, sent = 0, 0, [], 0
        for tid in ids:
            try:
                if not get_user(tid):
                    from database import create_user
                    create_user(tid, "", "")
                    created += 1
                grant_access(tid, "premium_dated", days)
                add_payment(tid, bsrc, days=days, note="Ommaviy Premium")
                done += 1
                if notify:
                    tg("sendMessage", chat_id=tid, text=f"🎁 Sizga {days} kunlik Premium ochildi! Suhbatdosh bilan istagancha gaplashing.")
                    sent += 1
            except Exception as e:
                failed.append(f"{tid}: {e}")
        report = (f'<div class="al" style="background:#e6f7ee;color:#12693f">✅ {done} ta foydalanuvchiga {days} kunlik Premium berildi '
                  f'(shundan {created} tasi hali botga kirmagan, ular uchun yozuv yaratildi).'
                  + (f' Xabar yuborishga urinildi: {sent}.' if notify else '') + '</div>')
        if failed:
            report += '<div class="al">❌ Xato: ' + _h.escape("; ".join(failed)) + '</div>'
    content = f"""<h2 style="margin:0 0 6px">🎁 Ommaviy Premium</h2>
    <p class="muted" style="margin:0 0 16px">Telegram ID larni ro'yxat qilib qo'ying (har qatorda bittadan yoki aralash matn ham bo'ladi, raqamlarning o'zi olinadi).</p>
    {report}
    <form method="POST" class="card" style="max-width:640px"><div class="cb">
      <label class="muted">Telegram ID lar</label>
      <textarea name="ids" rows="14" placeholder="8552412181&#10;7351306579&#10;..." style="width:100%;box-sizing:border-box">{_h.escape(ids_txt)}</textarea>
      <div style="display:flex;gap:14px;align-items:center;margin-top:12px;flex-wrap:wrap">
        <label class="muted">Necha kun:</label><input name="days" type="number" value="{days}" min="1" style="width:90px">
        <label style="font-size:13px"><input type="checkbox" name="notify" value="1"> Foydalanuvchiga xabar yuborish</label>
        <label class="muted">Manba:</label><select name="source" style="width:auto"><option value="sovga">🎁 Sovg'a</option><option value="tolov">💳 To'lov</option></select>
      </div>
      <button class="btn bp" style="margin-top:14px" onclick="return confirm('Premium berilsinmi?')">Premium berish</button>
    </div></form>"""
    return pg(content, "bulk")


@app.route("/admin/chats")
@lr
def chats():
    q = request.args.get("q", "").strip()
    flt = request.args.get("f", "")
    sel = request.args.get("u", type=int)
    sent = request.args.get("sent")
    items = chat_overview(q, 150, flt)
    if sel is None and items:
        sel = None  # mobil: ro'yxat; desktopda ham tanlanmaguncha bo'sh holat ko'rsatiladi

    def href(**kw):
        d = {"q": q, "f": flt, "u": sel}
        d.update(kw)
        return "/admin/chats?" + "&".join(f"{k}={_h.escape(str(v))}" for k, v in d.items() if v not in (None, ""))

    chips = "".join(
        f'<a href="{href(f=k, u=None)}" style="padding:6px 12px;border-radius:999px;font-size:12px;font-weight:600;text-decoration:none;'
        f'{"background:#1f54e0;color:#fff" if flt == k else "background:#fff;border:1px solid #e0e4ef;color:#5a6070"}">{l}</a>'
        for k, l in (("", "Hammasi"), ("premium", "Premium"), ("trial", "Sinov"), ("promo", "Promokod"), ("expired", "Tugagan")))

    rows = ""
    for r in items:
        lab, col = _ST.get(r["status"], ("—", "#7a8398"))
        on = r["tid"] == sel
        who = "" if r["role"] == "user" else "🤖 "
        rows += (f'<a href="{href(u=r["tid"])}" style="display:flex;gap:11px;padding:12px 14px;border-bottom:1px solid #eef1f8;text-decoration:none;color:inherit;background:{"#e8f0ff" if on else "#fff"}">'
                 f'<div style="width:38px;height:38px;border-radius:50%;background:#dbe5ff;color:#1f54e0;font-weight:700;font-size:13px;display:flex;align-items:center;justify-content:center;flex:none">{_h.escape(_initials(r["name"]))}</div>'
                 f'<div style="flex:1;min-width:0"><div style="display:flex;justify-content:space-between;gap:6px"><b style="font-size:13px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">{_h.escape(r["name"])}</b>'
                 f'<span class="muted" style="font-size:11px;white-space:nowrap">{_h.escape((r["t"] or "")[5:16])}</span></div>'
                 f'<div style="font-size:12px;color:#5a6070;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;margin-top:2px">{who}{_h.escape((r["last"] or "")[:80])}</div>'
                 f'<span style="display:inline-block;margin-top:5px;font-size:10px;font-weight:700;color:{col};border:1px solid {col}55;border-radius:999px;padding:1px 8px">{lab}</span></div></a>')
    rows = rows or '<div class="muted" style="padding:20px">Suhbat topilmadi. Suhbatlar yangi versiyadan boshlab to\'liq saqlanadi.</div>'

    listcol = (f'<div class="inb-l"><div style="padding:16px 14px 10px"><div style="font-size:18px;font-weight:700;margin-bottom:10px">Suhbatlar</div>'
               f'<form method="GET" style="display:flex;gap:6px"><input type="hidden" name="f" value="{_h.escape(flt)}">'
               f'<input name="q" value="{_h.escape(q)}" placeholder="Ism, ID yoki xabar matni..."><button class="btn bo bs">Qidir</button></form>'
               f'<div style="display:flex;gap:6px;margin-top:10px;flex-wrap:wrap">{chips}</div></div>'
               f'<div style="flex:1;overflow-y:auto">{rows}</div></div>')

    if not sel:
        mid = '<div class="inb-m"><div class="muted" style="margin:auto;text-align:center;padding:30px">👈 Suhbatni ko\'rish uchun foydalanuvchini tanlang</div></div>'
        right = ""
    else:
        u = get_user(sel)
        mrows, total = get_chat(sel, 1000 if request.args.get("all") else 300)
        cq = (request.args.get("cq") or "").strip().lower()
        nm = _h.escape((u["name"] if u else "") or "—")
        un = f"@{_h.escape(u['username'])} · " if u and u["username"] else ""
        lab, col = _ST.get(u["status"] if u else "", ("—", "#7a8398"))
        pu = f" · {u['premium_until']} gacha" if u and u["status"] == "premium" and u["premium_until"] else ""
        body, last_day, last_topic = "", "", None
        for r in mrows:
            day, hm = (r["t"] or "")[:10], (r["t"] or "")[11:16]
            if day != last_day:
                body += f'<div style="text-align:center;margin:12px 0 6px"><span class="sbe">{_h.escape(day)}</span></div>'; last_day = day
            tp = r["topic"] or ""
            if tp and tp != last_topic:
                body += f'<div style="text-align:center;margin:6px 0;font-size:12px;color:#7a8398">📚 {_h.escape(tp)}</div>'
            last_topic = tp
            t = _h.escape(r["content"] or "")
            if cq and cq in (r["content"] or "").lower():
                i = t.lower().find(cq)
                if i >= 0: t = t[:i] + '<mark style="background:#fff2a8">' + t[i:i + len(cq)] + "</mark>" + t[i + len(cq):]
            is_u = r["role"] == "user"
            al, bg, fg = ("flex-start", "#fff", "#1a1a2e") if is_u else ("flex-end", "#1f54e0", "#fff")
            bd = "border:1px solid #e8ecf6;" if is_u else ""
            body += (f'<div style="display:flex;justify-content:{al};margin:4px 0"><div style="max-width:76%;background:{bg};color:{fg};{bd}border-radius:14px;padding:8px 12px;font-size:14px;line-height:1.45;white-space:pre-wrap;word-break:break-word">'
                     f'{t}<div style="font-size:10px;opacity:.6;margin-top:3px;text-align:right">{"👤" if is_u else "🤖"} {hm}</div></div></div>')
        body = body or '<div class="muted" style="padding:20px;text-align:center">Bu foydalanuvchining suhbati hali saqlanmagan.</div>'
        more = "" if total <= len(mrows) else f'<a class="btn bo bs" href="{href(all=1)}">Oldingisini ko\'rsatish ({len(mrows)}/{total})</a>'
        ok = '<div class="al" style="margin:0 0 8px">✅ Xabar yuborildi</div>' if sent else ""
        mid = (f'<div class="inb-m"><div style="display:flex;align-items:center;gap:10px;padding:12px 18px;background:#fff;border-bottom:1px solid #e8ecf6">'
               f'<a href="{href(u=None)}" class="inb-back" style="text-decoration:none;color:#7a8398">←</a>'
               f'<div style="flex:1;min-width:0"><b>{nm}</b><div class="muted">{un}ID {sel}</div></div>'
               f'<span style="font-size:12px;font-weight:700;color:{col}">{lab}{pu}</span></div>'
               f'<div style="padding:8px 18px;background:#fff;border-bottom:1px solid #e8ecf6;display:flex;gap:8px;align-items:center"><form method="GET" style="display:flex;gap:6px;flex:1">'
               f'<input type="hidden" name="u" value="{sel}"><input type="hidden" name="q" value="{_h.escape(q)}"><input type="hidden" name="f" value="{_h.escape(flt)}">'
               f'<input name="cq" value="{_h.escape(cq)}" placeholder="Suhbat ichidan qidirish..." style="max-width:240px"><button class="btn bo bs">Qidir</button></form>{more}</div>'
               f'<div id="chatbox" style="flex:1;overflow-y:auto;padding:14px 18px;background:#f5f7fb">{body}</div>'
               f'<form method="POST" action="/admin/chat/{sel}" style="padding:12px 18px;background:#fff;border-top:1px solid #e8ecf6">{ok}'
               f'<div style="display:flex;gap:8px"><textarea name="text" rows="2" placeholder="Shu foydalanuvchiga bot nomidan yozish..." style="resize:none"></textarea>'
               f'<button class="btn bp">Yuborish</button></div></form></div>')
        c = user_card(sel)
        res = c["result"]
        res_txt = f'{res["used_words"]}/{res["total_words"]} so\'z · {res["used_phrases"]}/{res["total_phrases"]} ibora' if res else "—"
        stat = lambda n, l: f'<div style="background:#eef3fd;border-radius:12px;padding:10px 12px"><div style="font-size:20px;font-weight:700">{n}</div><div class="muted">{l}</div></div>'
        kv = lambda k, v: f'<div style="display:flex;justify-content:space-between;gap:8px;padding:5px 0;font-size:13px"><span class="muted">{k}</span><b style="text-align:right">{v}</b></div>'
        pr = _h.escape(c["promo"]["code"]) if c["promo"] else "—"
        LRN = "o'rganilgan so'z/ibora"
        BTN = "Premium / holatni o'zgartirish"
        right = (f'<div class="inb-r"><div style="font-size:11px;font-weight:700;letter-spacing:.06em;color:#9aa3b8;margin-bottom:10px">FOYDALANUVCHI</div>'
                 f'<div style="display:grid;grid-template-columns:1fr 1fr;gap:8px;margin-bottom:12px">{stat(c["msgs"], "xabar yozgan")}{stat(str((u["streak"] if u else 0) or 0) + "🔥", "streak")}'
                 f'{stat(c["learned"], LRN)}{stat(total, "jami yozuv")}</div>'
                 f'{kv("Oxirgi natija", res_txt)}{kv("Oxirgi mavzu", _h.escape(c["topic"] or "—"))}{kv("Promokod", pr)}'
                 f'{kv("Birinchi yozgan", _h.escape(c["first"][:10] or "—"))}{kv("Oxirgi faollik", _h.escape((u["last_active"] if u else "") or "—"))}'
                 f'<a href="/admin/users" class="btn bp" style="display:block;text-align:center;margin-top:14px">{BTN}</a>'
                 f'<div class="muted" style="margin-top:8px;font-size:11px">«Foydalanuvchilar» sahifasida shu odamni toping va holatini o\'zgartiring.</div></div>')

    content = f"""<style>.mn{{padding:0!important}}.inb{{display:flex;height:100vh}}
    .inb-l{{width:320px;flex:none;background:#fff;border-right:1px solid #e8ecf6;display:flex;flex-direction:column;min-height:0}}
    .inb-m{{flex:1;min-width:0;display:flex;flex-direction:column;min-height:0}}
    .inb-r{{width:280px;flex:none;background:#fff;border-left:1px solid #e8ecf6;padding:18px 16px;overflow-y:auto}}
    .inb-back{{display:none}}
    @media(max-width:1100px){{.inb-r{{display:none}}}}
    @media(max-width:760px){{.inb{{height:auto;min-height:100vh}}.inb-l{{width:100%;{"display:none;" if sel else ""}}}.inb-m{{{"" if sel else "display:none;"}height:100vh}}.inb-back{{display:inline}}}}</style>
    <div class="inb">{listcol}{mid}{right}</div>
    <script>var b=document.getElementById('chatbox');if(b)b.scrollTop=b.scrollHeight;</script>"""
    return pg(content, "chats")


@app.route("/admin/chat/<int:tid>", methods=["GET", "POST"])
@lr
def chat_view(tid):
    if request.method == "POST":
        text = (request.form.get("text") or "").strip()
        if text:
            tg("sendMessage", chat_id=tid, text=text, parse_mode="HTML")
            return redirect(f"/admin/chats?u={tid}&sent=1")
    return redirect(f"/admin/chats?u={tid}")


# API for miniapp
@app.route("/api/profile")
def api_profile():
    from admin_growth import me
    tid = me()
    if not tid: return jsonify({"error":"auth"}), 401
    from database import get_user
    u = get_user(int(tid))
    if not u: return jsonify({"error":"not found"}), 404
    return jsonify({"name":u["name"],"streak":u["streak"],"status":u["status"],"last_active":u["last_active"]})


@app.route("/api/learned")
def api_learned():
    from admin_growth import me
    tid = me()
    if not tid: return jsonify({"error":"auth"}), 401
    from database import get_learned_summary
    try:
        return jsonify(get_learned_summary(int(tid)))
    except ValueError:
        return jsonify({"error":"bad id"}), 400


@app.route("/api/topics")
def api_topics():
    from database import get_topics
    return jsonify(get_topics())


# Yangi bo'limlar: So'rovnomalar, Segmentlar, to'lov manbasi, mini ilova Lug'atlarim API
import admin_growth  # noqa: E402,F401
