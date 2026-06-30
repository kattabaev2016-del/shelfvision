import base64
import json
import os
import random
import sqlite3
import uuid
from datetime import date, datetime, timedelta
from pathlib import Path

import requests
from flask import Flask, jsonify, render_template, request, send_from_directory
from werkzeug.utils import secure_filename

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
UPLOAD_DIR = BASE_DIR / "static" / "uploads"
DB_PATH = DATA_DIR / "shelfvision.db"
ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "webp", "heic", "heif"}

DATA_DIR.mkdir(parents=True, exist_ok=True)
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

app = Flask(__name__)
app.config["SECRET_KEY"] = os.getenv("SECRET_KEY", "change-me")
app.config["MAX_CONTENT_LENGTH"] = int(os.getenv("MAX_UPLOAD_MB", "20")) * 1024 * 1024

MERCHANDISERS = [
    "Ернар", "Максат", "Наурызбай", "Жанболат", "Гаухар", "Тилеш Арнат",
    "Кайратов Шынгысхан", "Тамилла", "Сеилхан", "Нурлыбек", "Асем", "Медет"
]


def db():
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def current_week_start():
    today = date.today()
    return today - timedelta(days=today.weekday())


def init_db():
    with db() as con:
        con.executescript(
            """
            CREATE TABLE IF NOT EXISTS merchandisers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                city TEXT NOT NULL DEFAULT 'Астана',
                active INTEGER NOT NULL DEFAULT 1
            );
            CREATE TABLE IF NOT EXISTS branches (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                number INTEGER NOT NULL UNIQUE,
                city TEXT NOT NULL DEFAULT 'Астана',
                network TEXT NOT NULL DEFAULT 'Magnum',
                name TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS weeks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                start_date TEXT NOT NULL UNIQUE,
                end_date TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'active',
                archived_at TEXT
            );
            CREATE TABLE IF NOT EXISTS checks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                week_id INTEGER NOT NULL,
                branch_id INTEGER NOT NULL,
                merchandiser_id INTEGER NOT NULL,
                score INTEGER NOT NULL,
                assortment_score INTEGER NOT NULL,
                top_sku_score INTEGER NOT NULL,
                facings_score INTEGER NOT NULL,
                layout_score INTEGER NOT NULL,
                yellow_price_score INTEGER NOT NULL,
                notes TEXT NOT NULL,
                created_at TEXT NOT NULL,
                UNIQUE(week_id, branch_id),
                FOREIGN KEY(week_id) REFERENCES weeks(id),
                FOREIGN KEY(branch_id) REFERENCES branches(id),
                FOREIGN KEY(merchandiser_id) REFERENCES merchandisers(id)
            );
            CREATE TABLE IF NOT EXISTS check_photos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                check_id INTEGER NOT NULL,
                filename TEXT NOT NULL,
                original_name TEXT,
                FOREIGN KEY(check_id) REFERENCES checks(id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS products (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                brand TEXT NOT NULL,
                name TEXT NOT NULL,
                sku_code TEXT NOT NULL UNIQUE,
                weight TEXT,
                is_top INTEGER NOT NULL DEFAULT 0,
                priority INTEGER NOT NULL DEFAULT 1,
                image_filename TEXT,
                training_images INTEGER NOT NULL DEFAULT 0,
                active INTEGER NOT NULL DEFAULT 1
            );
            """
        )
        for name in MERCHANDISERS:
            con.execute("INSERT OR IGNORE INTO merchandisers(name) VALUES (?)", (name,))
        for number in range(1, 85):
            con.execute(
                "INSERT OR IGNORE INTO branches(number, name) VALUES (?, ?)",
                (number, f"Филиал №{number}")
            )
        start = current_week_start()
        con.execute(
            "INSERT OR IGNORE INTO weeks(start_date, end_date, status) VALUES (?, ?, 'active')",
            (start.isoformat(), (start + timedelta(days=6)).isoformat())
        )
        products = [
            ("От Мартина", "Мега Папа классические", "OM001", "200 г", 1, 3, 326),
            ("От Мартина", "Полосатые с солью", "OM002", "200 г", 1, 3, 284),
            ("От Мартина", "Классические", "OM003", "100 г", 1, 3, 241),
            ("От Мартина", "Тыквенные семечки", "OM004", "100 г", 0, 2, 197),
        ]
        for p in products:
            con.execute(
                """INSERT OR IGNORE INTO products
                (brand,name,sku_code,weight,is_top,priority,training_images)
                VALUES (?,?,?,?,?,?,?)""", p
            )


def active_week(con):
    row = con.execute("SELECT * FROM weeks WHERE status='active' ORDER BY id DESC LIMIT 1").fetchone()
    if row:
        return row
    start = current_week_start()
    con.execute(
        "INSERT INTO weeks(start_date,end_date,status) VALUES (?,?, 'active')",
        (start.isoformat(), (start + timedelta(days=6)).isoformat())
    )
    return con.execute("SELECT * FROM weeks WHERE status='active' ORDER BY id DESC LIMIT 1").fetchone()


def serialize_rows(rows):
    return [dict(r) for r in rows]


def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS


def save_upload(file, prefix):
    if not file or not file.filename or not allowed_file(file.filename):
        raise ValueError("Разрешены PNG, JPG, JPEG, WEBP, HEIC и HEIF")
    ext = secure_filename(file.filename).rsplit(".", 1)[1].lower()
    filename = f"{prefix}_{uuid.uuid4().hex}.{ext}"
    file.save(UPLOAD_DIR / filename)
    return filename


def mock_analysis(photo_count):
    top = random.randint(72, 98)
    assortment = random.randint(70, 96)
    facings = random.randint(65, 94)
    layout = random.randint(76, 98)
    yellow = random.randint(55, 95)
    score = round(assortment * .25 + top * .30 + facings * .15 + layout * .20 + yellow * .10)
    notes = [
        f"Загружено фотографий: {photo_count}.",
        "TOP SKU имеют повышенный вес в итоговой оценке.",
    ]
    if top < 85:
        notes.append("Проверьте наличие и место TOP-позиций.")
    if yellow < 75:
        notes.append("На части товаров не обнаружен жёлтый ценник.")
    return {
        "score": score,
        "assortment_score": assortment,
        "top_sku_score": top,
        "facings_score": facings,
        "layout_score": layout,
        "yellow_price_score": yellow,
        "notes": notes,
        "mode": "demo"
    }


def openai_analysis(files, products):
    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    if not api_key:
        return None
    model = os.getenv("OPENAI_MODEL", "gpt-4.1-mini")
    product_text = ", ".join(
        f"{p['name']} ({'TOP' if p['is_top'] else 'обычный'})" for p in products
    )
    content = [{
        "type": "input_text",
        "text": (
            "Проанализируй фотографии полки с семечками. Оцени ассортимент, TOP SKU, "
            "фейсинги, качество выкладки и наличие жёлтых ценников. "
            f"Наш ассортимент: {product_text}. Верни только JSON с полями score, "
            "assortment_score, top_sku_score, facings_score, layout_score, "
            "yellow_price_score и notes (массив коротких замечаний). Все оценки 0-100."
        )
    }]
    for f in files:
        raw = f.read()
        f.seek(0)
        mime = f.mimetype or "image/jpeg"
        content.append({
            "type": "input_image",
            "image_url": f"data:{mime};base64,{base64.b64encode(raw).decode('ascii')}"
        })
    payload = {
        "model": model,
        "input": [{"role": "user", "content": content}],
        "text": {"format": {"type": "json_object"}}
    }
    response = requests.post(
        "https://api.openai.com/v1/responses",
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        json=payload,
        timeout=90
    )
    response.raise_for_status()
    data = response.json()
    text = data.get("output_text")
    if not text:
        for item in data.get("output", []):
            for part in item.get("content", []):
                if part.get("type") == "output_text":
                    text = part.get("text")
                    break
    result = json.loads(text)
    result["mode"] = "openai"
    return result


@app.get("/")
def index():
    return render_template("index.html")


@app.get("/health")
def health():
    return jsonify({"status": "ok"})


@app.get("/api/bootstrap")
def bootstrap():
    with db() as con:
        week = active_week(con)
        branches = serialize_rows(con.execute("SELECT * FROM branches ORDER BY number").fetchall())
        merch = serialize_rows(con.execute("SELECT * FROM merchandisers WHERE active=1 ORDER BY id").fetchall())
        products = serialize_rows(con.execute("SELECT * FROM products WHERE active=1 ORDER BY priority DESC, name").fetchall())
        checks = serialize_rows(con.execute(
            """SELECT c.*, b.number branch_number, b.name branch_name, m.name merchandiser_name,
            (SELECT COUNT(*) FROM check_photos cp WHERE cp.check_id=c.id) photo_count
            FROM checks c JOIN branches b ON b.id=c.branch_id
            JOIN merchandisers m ON m.id=c.merchandiser_id
            WHERE c.week_id=? ORDER BY b.number""", (week["id"],)
        ).fetchall())
        archives = serialize_rows(con.execute(
            """SELECT w.*, COUNT(c.id) completed
            FROM weeks w LEFT JOIN checks c ON c.week_id=w.id
            WHERE w.status='archived' GROUP BY w.id ORDER BY w.id DESC"""
        ).fetchall())
    return jsonify({"week": dict(week), "branches": branches, "merchandisers": merch,
                    "products": products, "checks": checks, "archives": archives,
                    "ai_enabled": bool(os.getenv("OPENAI_API_KEY", "").strip())})


@app.post("/api/checks")
def create_check():
    try:
        branch_id = int(request.form["branch_id"])
        merchandiser_id = int(request.form["merchandiser_id"])
    except (KeyError, ValueError):
        return jsonify({"error": "Укажите филиал и мерчандайзера"}), 400
    photos = request.files.getlist("photos")
    if not photos or not any(p.filename for p in photos):
        return jsonify({"error": "Добавьте хотя бы одну фотографию"}), 400
    if len(photos) > 10:
        return jsonify({"error": "За одну проверку можно загрузить до 10 фотографий"}), 400

    with db() as con:
        week = active_week(con)
        products = serialize_rows(con.execute("SELECT * FROM products WHERE active=1 ORDER BY priority DESC").fetchall())
        try:
            analysis = openai_analysis(photos, products)
        except Exception as exc:
            app.logger.exception("AI analysis failed")
            analysis = mock_analysis(len(photos))
            analysis["notes"].append("ИИ-сервис был недоступен, применена демонстрационная оценка.")
            analysis["ai_error"] = str(exc)[:200]
        if analysis is None:
            analysis = mock_analysis(len(photos))

        now = datetime.now().isoformat(timespec="seconds")
        con.execute(
            """INSERT INTO checks
            (week_id,branch_id,merchandiser_id,score,assortment_score,top_sku_score,
             facings_score,layout_score,yellow_price_score,notes,created_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(week_id,branch_id) DO UPDATE SET
             merchandiser_id=excluded.merchandiser_id, score=excluded.score,
             assortment_score=excluded.assortment_score, top_sku_score=excluded.top_sku_score,
             facings_score=excluded.facings_score, layout_score=excluded.layout_score,
             yellow_price_score=excluded.yellow_price_score, notes=excluded.notes,
             created_at=excluded.created_at""",
            (week["id"], branch_id, merchandiser_id, int(analysis["score"]),
             int(analysis["assortment_score"]), int(analysis["top_sku_score"]),
             int(analysis["facings_score"]), int(analysis["layout_score"]),
             int(analysis["yellow_price_score"]), json.dumps(analysis.get("notes", []), ensure_ascii=False), now)
        )
        check = con.execute("SELECT id FROM checks WHERE week_id=? AND branch_id=?", (week["id"], branch_id)).fetchone()
        check_id = check["id"]
        con.execute("DELETE FROM check_photos WHERE check_id=?", (check_id,))
        for photo in photos:
            filename = save_upload(photo, f"check{check_id}")
            con.execute("INSERT INTO check_photos(check_id,filename,original_name) VALUES (?,?,?)",
                        (check_id, filename, photo.filename))
    return jsonify({"ok": True, "analysis": analysis, "check_id": check_id})


@app.get("/api/checks/<int:check_id>")
def get_check(check_id):
    with db() as con:
        row = con.execute(
            """SELECT c.*, b.name branch_name, b.number branch_number, m.name merchandiser_name
            FROM checks c JOIN branches b ON b.id=c.branch_id
            JOIN merchandisers m ON m.id=c.merchandiser_id WHERE c.id=?""", (check_id,)
        ).fetchone()
        if not row:
            return jsonify({"error": "Проверка не найдена"}), 404
        photos = serialize_rows(con.execute("SELECT * FROM check_photos WHERE check_id=?", (check_id,)).fetchall())
    result = dict(row)
    result["notes"] = json.loads(result["notes"])
    result["photos"] = [{**p, "url": f"/uploads/{p['filename']}"} for p in photos]
    return jsonify(result)


@app.post("/api/products")
def create_product():
    required = ["brand", "name", "sku_code"]
    if any(not request.form.get(field, "").strip() for field in required):
        return jsonify({"error": "Заполните бренд, название и код SKU"}), 400
    image_filename = None
    image = request.files.get("image")
    if image and image.filename:
        try:
            image_filename = save_upload(image, "product")
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
    is_top = 1 if request.form.get("is_top") in {"1", "true", "on"} else 0
    priority = max(1, min(3, int(request.form.get("priority", "1"))))
    if is_top:
        priority = 3
    try:
        with db() as con:
            cur = con.execute(
                """INSERT INTO products(brand,name,sku_code,weight,is_top,priority,image_filename,training_images)
                VALUES (?,?,?,?,?,?,?,?)""",
                (request.form["brand"].strip(), request.form["name"].strip(),
                 request.form["sku_code"].strip(), request.form.get("weight", "").strip(),
                 is_top, priority, image_filename, 1 if image_filename else 0)
            )
            product_id = cur.lastrowid
    except sqlite3.IntegrityError:
        return jsonify({"error": "Такой код SKU уже существует"}), 409
    return jsonify({"ok": True, "id": product_id})


@app.post("/api/weeks/rollover")
def rollover_week():
    data = request.get_json(silent=True) or {}
    if str(data.get("password", "")) != os.getenv("RESET_PASSWORD", "201100"):
        return jsonify({"error": "Неверный пароль"}), 403
    with db() as con:
        week = active_week(con)
        con.execute("UPDATE weeks SET status='archived', archived_at=? WHERE id=?",
                    (datetime.now().isoformat(timespec="seconds"), week["id"]))
        new_start = date.fromisoformat(week["end_date"]) + timedelta(days=1)
        con.execute(
            "INSERT INTO weeks(start_date,end_date,status) VALUES (?,?, 'active')",
            (new_start.isoformat(), (new_start + timedelta(days=6)).isoformat())
        )
    return jsonify({"ok": True})


@app.get("/uploads/<path:filename>")
def uploaded_file(filename):
    return send_from_directory(UPLOAD_DIR, filename)


@app.errorhandler(413)
def too_large(_):
    return jsonify({"error": "Файлы слишком большие"}), 413


init_db()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8000, debug=True)
