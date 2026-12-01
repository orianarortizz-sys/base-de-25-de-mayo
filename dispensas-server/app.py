"""Dispensas — lista compartida de dispensas de droguería.

Corre en la red local (por ejemplo en una Raspberry Pi) y lee remitos con la API de Anthropic.
Configuración en el archivo .env (ver .env.ejemplo).
"""
import base64
import csv
import io
import json
import os
import re
import sqlite3
import threading
import time
import urllib.request
import uuid
from datetime import datetime
from functools import wraps

import anthropic
from flask import Flask, Response, g, jsonify, redirect, request, send_from_directory, session
from PIL import Image, ImageOps

BASE = os.path.dirname(os.path.abspath(__file__))


def load_env():
    path = os.path.join(BASE, ".env")
    if os.path.exists(path):
        for line in open(path, encoding="utf-8"):
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"'))


load_env()
PASSWORD = os.environ.get("APP_PASSWORD", "")
API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
MODEL = os.environ.get("MODEL", "claude-sonnet-5-5")
PORT = int(os.environ.get("PORT", "8090"))
DB_PATH = os.environ.get("DB_PATH", os.path.join(BASE, "dispensas.db"))
# Portal web de pacientes (opcional): adonde se manda la lista para que la consulten por nombre
PORTAL_SYNC_URL = os.environ.get("PORTAL_SYNC_URL", "")
PORTAL_SYNC_TOKEN = os.environ.get("PORTAL_SYNC_TOKEN", "")

app = Flask(__name__, static_folder=None)
app.secret_key = os.environ.get("SECRET_KEY") or "cambiar-esta-clave"
app.config["MAX_CONTENT_LENGTH"] = 60 * 1024 * 1024
app.config["PERMANENT_SESSION_LIFETIME"] = 60 * 60 * 24 * 90

DEF_CONFIG = {
    "loc": ["Droguería (varias) Estantería", "Droguería (varias) Heladera", "ABC Estantería", "ABC Heladera",
            "Peggia Estantería Cajón 1", "Peggia Estantería Cajón 2", "Peggia Estantería Cajón 3",
            "Peggia Heladera", "Retrovirales"],
    "drog": {"Monumento": ["Droguería (varias) Estantería", "Droguería (varias) Heladera"],
             "Helios": ["Droguería (varias) Estantería", "Droguería (varias) Heladera"],
             "ABC": ["ABC Estantería", "ABC Heladera"],
             "Peggia": ["Peggia Estantería Cajón 1", "Peggia Heladera"]},
}
FIELDS = ["paciente", "dni", "beneficiario", "receta", "obraSocial", "drogueria", "producto", "cantidad", "remito",
          "fecha", "ubicacion", "notas", "estado", "entregadoEn", "creadoEn", "hc", "periodo", "comprobante"]


# ---------------- base de datos ----------------
def db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
    return g.db


@app.teardown_appcontext
def close_db(_):
    d = g.pop("db", None)
    if d:
        d.close()


def init_db():
    c = sqlite3.connect(DB_PATH)
    c.execute("CREATE TABLE IF NOT EXISTS items (id TEXT PRIMARY KEY, data TEXT NOT NULL, updated TEXT)")
    c.execute("CREATE TABLE IF NOT EXISTS config (k TEXT PRIMARY KEY, v TEXT NOT NULL)")
    c.commit()
    c.close()


def clean(d):
    out = {}
    for k in FIELDS:
        if k in d:
            v = d[k]
            if k == "cantidad":
                try:
                    v = int(float(v))
                except (TypeError, ValueError):
                    v = 1
            elif v is not None:
                v = str(v).strip()[:300]
            out[k] = v
    return out


def now():
    return datetime.now().isoformat(timespec="seconds")


# ---------------- login ----------------
def login_required(f):
    @wraps(f)
    def w(*a, **k):
        if PASSWORD and not session.get("ok"):
            if request.path.startswith("/api/"):
                return jsonify(error="login"), 401
            return redirect("/login")
        return f(*a, **k)
    return w


LOGIN_HTML = """<!DOCTYPE html><html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Dispensas</title>
<style>body{font:17px system-ui,sans-serif;background:#f5f6f8;color:#15171c;display:grid;place-items:center;min-height:100vh;margin:0}
form{background:#fff;border:1px solid #dde1e7;border-radius:14px;padding:28px;display:grid;gap:12px;width:min(340px,90vw)}
h1{margin:0 0 4px;font-size:30px}input,button{font:inherit;min-height:46px;border-radius:10px;border:1px solid #dde1e7;padding:0 12px}
button{background:#1f5fbf;color:#fff;border-color:#1f5fbf;font-weight:600}.e{color:#c8302a;font-size:15px}</style></head>
<body><form method="post"><h1>Dispensas</h1>{err}<input type="password" name="p" placeholder="Contraseña" autofocus><button>Entrar</button></form></body></html>"""


@app.route("/login", methods=["GET", "POST"])
def login():
    err = ""
    if request.method == "POST":
        if request.form.get("p") == PASSWORD:
            session.permanent = True
            session["ok"] = True
            return redirect("/")
        err = '<div class="e">Contraseña incorrecta</div>'
    return LOGIN_HTML.replace("{err}", err)


@app.route("/logout")
def logout():
    session.clear()
    return redirect("/login")


# ---------------- páginas ----------------
@app.route("/")
@login_required
def index():
    return send_from_directory(os.path.join(BASE, "static"), "index.html")


# ---------------- API: lista ----------------
@app.get("/api/items")
@login_required
def list_items():
    rows = db().execute("SELECT id, data FROM items").fetchall()
    return jsonify([{"id": r["id"], **json.loads(r["data"])} for r in rows])


@app.post("/api/items")
@login_required
def add_items():
    body = request.get_json(force=True)
    body = body if isinstance(body, list) else [body]
    ids = []
    for d in body[:200]:
        item = clean(d)
        item.setdefault("estado", "pendiente")
        item.setdefault("creadoEn", now())
        iid = uuid.uuid4().hex[:12]
        db().execute("INSERT INTO items (id, data, updated) VALUES (?,?,?)", (iid, json.dumps(item, ensure_ascii=False), now()))
        ids.append(iid)
    db().commit()
    pedir_sync()
    return jsonify(ids=ids)


@app.patch("/api/items/<iid>")
@login_required
def update_item(iid):
    r = db().execute("SELECT data FROM items WHERE id=?", (iid,)).fetchone()
    if not r:
        return jsonify(error="no existe"), 404
    item = json.loads(r["data"])
    item.update(clean(request.get_json(force=True)))
    db().execute("UPDATE items SET data=?, updated=? WHERE id=?", (json.dumps(item, ensure_ascii=False), now(), iid))
    db().commit()
    pedir_sync()
    return jsonify(ok=True)


@app.delete("/api/items/<iid>")
@login_required
def delete_item(iid):
    db().execute("DELETE FROM items WHERE id=?", (iid,))
    db().commit()
    pedir_sync()
    return jsonify(ok=True)


# ---------------- API: configuración ----------------
@app.get("/api/config")
@login_required
def get_config():
    r = db().execute("SELECT v FROM config WHERE k='general'").fetchone()
    return jsonify(json.loads(r["v"]) if r else DEF_CONFIG)


@app.put("/api/config")
@login_required
def put_config():
    d = request.get_json(force=True)
    cfg = {"loc": [str(x)[:80] for x in d.get("loc", [])][:60],
           "drog": {str(k)[:40]: [str(x)[:80] for x in v][:2] for k, v in dict(d.get("drog", {})).items()}}
    db().execute("INSERT OR REPLACE INTO config (k, v) VALUES ('general', ?)", (json.dumps(cfg, ensure_ascii=False),))
    db().commit()
    return jsonify(ok=True)


# ---------------- API: exportar ----------------
@app.get("/api/export.csv")
@login_required
def export_csv():
    cols = [("paciente", "Paciente"), ("dni", "DNI"), ("beneficiario", "Nro beneficiario"), ("receta", "Nro receta"),
            ("obraSocial", "Obra social"),
            ("drogueria", "Droguería"), ("producto", "Producto"), ("cantidad", "Cant."), ("remito", "Remito"),
            ("fecha", "Llegó"), ("ubicacion", "Ubicación"), ("estado", "Estado"), ("entregadoEn", "Entregado"), ("notas", "Notas")]
    rows = [json.loads(r["data"]) for r in db().execute("SELECT data FROM items").fetchall()]
    rows.sort(key=lambda x: str(x.get("paciente", "")).lower())
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow([c[1] for c in cols])
    for r in rows:
        w.writerow([str(r.get(k) or "")[:10] if k == "entregadoEn" else r.get(k, "") for k, _ in cols])
    name = f"dispensas-{datetime.now():%Y-%m-%d}.csv"
    return Response("﻿" + buf.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": f"attachment; filename={name}"})


# ---------------- API: leer remitos ----------------
PROMPT = """Sos asistente de una farmacia argentina. Te paso documentos de dispensas de obras sociales que llegan por droguería (remitos, "Anexo 1", listados exportados de la web de una droguería, capturas de pantalla). Extraé UNA entrada por cada paciente/beneficiario y producto.
Ignorá los datos de la farmacia receptora (ej. "FCIA 25 DE MAYO", "MARIA DEL CARMEN ROIG") y los de la droguería emisora: no son pacientes. Si el remito y el Anexo del mismo paciente aparecen juntos, devolvé una sola entrada.
Respondé SOLO un array JSON, sin texto antes ni después. Cada objeto:
{"paciente":"APELLIDO, Nombre tal como figura","dni":"solo si figura, si no \\"\\"","beneficiario":"nro de beneficiario/afiliado o \\"\\"","receta":"nro de receta, prescripción o receta electrónica del paciente si figura (IOMA MEPPES y PAMI suelen traerlo), si no \\"\\"","obraSocial":"nombre corto, ej. UNION PERSONAL, IOSFA, PAMI","drogueria":"nombre corto de la droguería emisora, ej. Monumento, Helios, ABC, Peggia","producto":"nombre comercial y presentación","cantidad":número,"remito":"nro de remito o \\"\\"","fecha":"YYYY-MM-DD de emisión o \\"\\"","heladera":true si el producto requiere cadena de frío (insulinas, biológicos, vacunas, etc.), si no false}
Si no encontrás ningún paciente, respondé []."""


def image_block(raw):
    img = Image.open(io.BytesIO(raw))
    img = ImageOps.exif_transpose(img).convert("RGB")
    img.thumbnail((1800, 1800))
    out = io.BytesIO()
    img.save(out, "JPEG", quality=85)
    return {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                        "data": base64.b64encode(out.getvalue()).decode()}}


def sheet_text(name, raw):
    if name.endswith((".csv", ".txt")):
        for enc in ("utf-8-sig", "latin-1"):
            try:
                return raw.decode(enc)[:120000]
            except UnicodeDecodeError:
                pass
    import openpyxl
    wb = openpyxl.load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
    parts = []
    for ws in wb.worksheets:
        parts.append("### " + ws.title)
        for row in ws.iter_rows(values_only=True):
            if any(c is not None for c in row):
                parts.append(";".join("" if c is None else str(c) for c in row))
    return "\n".join(parts)[:120000]


# ---------------- Helios: listado PDF exportado de su web ----------------
# Cada renglón: Fecha Recepción | HC | Paciente (código) | Periodo | Remito | Comprobante
HELIOS_LINE = re.compile(
    r"(\d{4}-\d{2}-\d{2})\s+\d{2}:\d{2}(?::\d{2})?\s+(\d+)\s+([MF][A-ZÑ]{4}\d{8})\s+(\d{6})\s+(\d+)\s+(\d+)")


def pdf_text(raw):
    try:
        from pypdf import PdfReader
    except ImportError:
        return ""
    try:
        r = PdfReader(io.BytesIO(raw))
        return "\n".join((p.extract_text() or "") for p in r.pages[:30])
    except Exception:
        return ""


def parse_helios(text):
    t = re.sub(r"\s+", " ", text.upper())
    if "COMPROBANTE" not in t or "RECEPCI" not in t:
        return []
    out, seen = [], set()
    for fecha, hc, codigo, periodo, remito, comp in HELIOS_LINE.findall(t):
        if comp in seen:
            continue
        seen.add(comp)
        out.append({"paciente": codigo, "hc": hc, "periodo": f"{periodo[4:]}/{periodo[:4]}",
                    "remito": remito, "comprobante": comp, "fecha": fecha, "drogueria": "Helios",
                    "dni": "", "beneficiario": "", "receta": "", "obraSocial": "", "producto": "", "cantidad": 1,
                    "heladera": False})
    return out


def parse_json(text):
    text = text.strip()
    m = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if m:
        text = m.group(1)
    s, e = text.find("["), text.rfind("]")
    if s == -1 or e == -1:
        raise ValueError("sin JSON")
    data = json.loads(text[s:e + 1])
    return [x for x in data if isinstance(x, dict)]


@app.post("/api/extract")
@login_required
def extract():
    f = request.files.get("file")
    if not f:
        return jsonify(error="No llegó ningún archivo"), 400
    name, raw = (f.filename or "").lower(), f.read()
    if name.endswith(".pdf") or f.mimetype == "application/pdf":
        helios = parse_helios(pdf_text(raw))
        if helios:  # listado de Helios: se lee directo, sin usar la API
            return jsonify(items=helios, origen="helios")
    if not API_KEY:
        return jsonify(error="Falta la clave de la API de Anthropic en el archivo .env"), 500
    content = []
    try:
        if name.endswith(".pdf") or f.mimetype == "application/pdf":
            content.append({"type": "document", "source": {"type": "base64", "media_type": "application/pdf",
                                                           "data": base64.b64encode(raw).decode()}})
            content.append({"type": "text", "text": PROMPT})
        elif name.endswith((".csv", ".txt", ".xlsx")):
            content.append({"type": "text", "text": PROMPT + "\n\nListado:\n" + sheet_text(name, raw)})
        elif name.endswith(".xls"):
            return jsonify(error="Los .xls viejos no se pueden leer: guardalo como .xlsx o .csv"), 400
        else:
            content.append(image_block(raw))
            content.append({"type": "text", "text": PROMPT + "\n\nLa imagen es una foto del documento."})
    except Exception:
        return jsonify(error="No se pudo abrir el archivo. Probá con otra foto."), 400
    try:
        client = anthropic.Anthropic(api_key=API_KEY)
        msg = client.messages.create(model=MODEL, max_tokens=4000, messages=[{"role": "user", "content": content}])
        text = "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")
        return jsonify(items=parse_json(text))
    except anthropic.APIStatusError as e:
        return jsonify(error=f"Error de la API de Anthropic ({e.status_code}). Revisá la clave y el saldo."), 502
    except anthropic.APIConnectionError:
        return jsonify(error="No hay conexión a internet para leer el documento."), 502
    except (ValueError, json.JSONDecodeError):
        return jsonify(error="No pude interpretar el documento. Probá con una foto más nítida."), 422



# ---------------- portal web de pacientes ----------------
# Manda al portal la lista de lo pendiente cada vez que cambia algo (y cada 5 minutos por las dudas).
_sync_evento = threading.Event()
_sync_estado = {"ultimo_ok": None, "error": None, "publicados": None}


def pedir_sync():
    _sync_evento.set()


def enviar_al_portal():
    c = sqlite3.connect(DB_PATH)
    rows = c.execute("SELECT id, data FROM items").fetchall()
    c.close()
    items = []
    for iid, data in rows:
        d = json.loads(data)
        if d.get("estado") == "entregado":
            continue
        llego = str(d.get("creadoEn") or d.get("fecha") or "")[:10]
        items.append({"id": iid, "paciente": d.get("paciente", ""), "producto": d.get("producto", ""),
                      "cantidad": d.get("cantidad"), "fecha": llego, "estado": d.get("estado", "")})
    req = urllib.request.Request(
        PORTAL_SYNC_URL, data=json.dumps({"items": items}).encode(), method="POST",
        headers={"Content-Type": "application/json", "Authorization": "Bearer " + PORTAL_SYNC_TOKEN,
                 "User-Agent": "dispensas-farmacia/1.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read() or b"{}")


def _sync_loop():
    while True:
        _sync_evento.wait(timeout=300)
        time.sleep(3)  # junta varios cambios seguidos en un solo envío
        _sync_evento.clear()
        try:
            r = enviar_al_portal()
            _sync_estado.update(ultimo_ok=now(), error=None, publicados=r.get("publicados"))
        except Exception as e:  # sin internet, token mal, etc.: se reintenta en el próximo ciclo
            _sync_estado["error"] = f"{now()} {e}"
            print("Portal: no se pudo sincronizar:", e, flush=True)


@app.get("/api/portal")
@login_required
def portal_estado():
    return jsonify(activo=bool(PORTAL_SYNC_URL and PORTAL_SYNC_TOKEN), **_sync_estado)


@app.post("/api/portal/sync")
@login_required
def portal_sync_ya():
    pedir_sync()
    return jsonify(ok=True)


if __name__ == "__main__":
    init_db()
    if not PASSWORD:
        print("AVISO: no hay APP_PASSWORD en .env, la app queda abierta para toda la red.")
    if PORTAL_SYNC_URL and PORTAL_SYNC_TOKEN:
        threading.Thread(target=_sync_loop, daemon=True).start()
        pedir_sync()
        print(f"Portal: sincronizando con {PORTAL_SYNC_URL}")
    from waitress import serve
    print(f"Dispensas corriendo en http://0.0.0.0:{PORT}")
    serve(app, host="0.0.0.0", port=PORT, threads=8)
