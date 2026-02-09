from __future__ import annotations

import os
import sqlite3
from datetime import datetime
from typing import Any, List, Optional

from flask import Flask, g, redirect, render_template, request, url_for, flash

APP_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(APP_DIR, "rengashotelli.db")

app = Flask(__name__)
# For production, set SECRET_KEY via environment variable
app.secret_key = os.environ.get("SECRET_KEY", "vaihda_tama_tuotannossa")


def get_db() -> sqlite3.Connection:
    if "db" not in g:
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        g.db = conn
    return g.db


@app.teardown_appcontext
def close_db(_exc: Optional[BaseException]) -> None:
    db = g.pop("db", None)
    if db is not None:
        db.close()


def now_iso() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def init_db() -> None:
    db = get_db()
    db.executescript(
        """
        PRAGMA foreign_keys = ON;

        CREATE TABLE IF NOT EXISTS customers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            last_name TEXT NOT NULL,
            first_name TEXT,
            phone TEXT,
            email TEXT,
            company TEXT,
            notes TEXT,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS vehicles (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            customer_id INTEGER NOT NULL,
            plate TEXT NOT NULL,
            make TEXT,
            model TEXT,
            notes TEXT,
            created_at TEXT NOT NULL,
            UNIQUE(plate),
            FOREIGN KEY(customer_id) REFERENCES customers(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS tire_sets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            vehicle_id INTEGER NOT NULL,
            season TEXT NOT NULL,            -- winter / summer / allseason
            size TEXT,                       -- esim 205/55R16
            brand TEXT,
            qty INTEGER DEFAULT 4,
            tread_mm REAL,
            notes TEXT,
            created_at TEXT NOT NULL,
            FOREIGN KEY(vehicle_id) REFERENCES vehicles(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS storage_locations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            shelf TEXT NOT NULL,             -- A..J
            row TEXT NOT NULL,               -- 1..n
            spot TEXT NOT NULL,              -- 01..n
            code TEXT NOT NULL,              -- esim A-3-07
            is_active INTEGER DEFAULT 1,
            UNIQUE(code)
        );

        CREATE TABLE IF NOT EXISTS storage_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            tire_set_id INTEGER NOT NULL,
            location_id INTEGER,
            status TEXT NOT NULL,            -- IN / OUT / RESERVED / SCRAP
            wash TEXT,                       -- K / E
            checkin_at TEXT,
            checkout_at TEXT,
            last_check_at TEXT,
            notes TEXT,
            created_at TEXT NOT NULL,
            FOREIGN KEY(tire_set_id) REFERENCES tire_sets(id) ON DELETE CASCADE,
            FOREIGN KEY(location_id) REFERENCES storage_locations(id) ON DELETE SET NULL
        );

        CREATE TABLE IF NOT EXISTS moves (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            storage_item_id INTEGER NOT NULL,
            from_location_id INTEGER,
            to_location_id INTEGER,
            moved_at TEXT NOT NULL,
            moved_by TEXT,
            FOREIGN KEY(storage_item_id) REFERENCES storage_items(id) ON DELETE CASCADE
        );

        CREATE INDEX IF NOT EXISTS idx_customer_name ON customers(last_name, first_name);
        CREATE INDEX IF NOT EXISTS idx_vehicle_plate ON vehicles(plate);
        CREATE INDEX IF NOT EXISTS idx_item_status ON storage_items(status);
        """
    )
    db.commit()


def get_or_create_location(shelf: str, row: str, spot: str) -> int:
    code = f"{shelf}-{row}-{spot}"
    db = get_db()
    cur = db.execute("SELECT id FROM storage_locations WHERE code = ?", (code,))
    r = cur.fetchone()
    if r:
        return int(r["id"])
    cur = db.execute(
        "INSERT INTO storage_locations(shelf,row,spot,code,is_active) VALUES(?,?,?,?,1)",
        (shelf, row, spot, code),
    )
    db.commit()
    return int(cur.lastrowid)


@app.before_request
def _ensure_db() -> None:
    init_db()


@app.route("/", methods=["GET"])
def index():
    q = (request.args.get("q") or "").strip()
    status = (request.args.get("status") or "").strip()
    wash = (request.args.get("wash") or "").strip()

    db = get_db()

    sql = """
    SELECT
      si.id AS item_id,
      si.status,
      si.wash,
      si.checkin_at,
      si.checkout_at,
      si.notes AS item_notes,
      sl.code AS location_code,
      c.last_name, c.first_name, c.phone,
      v.plate, v.make, v.model,
      ts.season, ts.size, ts.brand, ts.qty
    FROM storage_items si
    JOIN tire_sets ts ON ts.id = si.tire_set_id
    JOIN vehicles v ON v.id = ts.vehicle_id
    JOIN customers c ON c.id = v.customer_id
    LEFT JOIN storage_locations sl ON sl.id = si.location_id
    WHERE 1=1
    """
    params: List[Any] = []

    if q:
        sql += """
        AND (
            LOWER(v.plate) LIKE ?
         OR LOWER(c.last_name) LIKE ?
         OR LOWER(c.first_name) LIKE ?
         OR LOWER(c.phone) LIKE ?
        )
        """
        qq = f"%{q.lower()}%"
        params += [qq, qq, qq, qq]

    if status:
        sql += " AND si.status = ?"
        params.append(status)

    if wash:
        sql += " AND si.wash = ?"
        params.append(wash)

    sql += " ORDER BY si.created_at DESC LIMIT 300"

    rows = db.execute(sql, params).fetchall()
    return render_template("index.html", q=q, rows=rows, status=status, wash=wash)


@app.route("/checkin", methods=["GET", "POST"])
def checkin():
    if request.method == "GET":
        return render_template("checkin.html")

    last_name = (request.form.get("last_name") or "").strip()
    first_name = (request.form.get("first_name") or "").strip()
    phone = (request.form.get("phone") or "").strip()
    email = (request.form.get("email") or "").strip()

    plate = (request.form.get("plate") or "").strip().upper()
    make = (request.form.get("make") or "").strip()
    model = (request.form.get("model") or "").strip()

    season = (request.form.get("season") or "winter").strip()
    size = (request.form.get("size") or "").strip()
    brand = (request.form.get("brand") or "").strip()
    qty = int(request.form.get("qty") or 4)
    tread_mm = request.form.get("tread_mm") or ""
    tread_val = float(tread_mm) if tread_mm.strip() else None

    shelf = (request.form.get("shelf") or "").strip().upper()
    row = (request.form.get("row") or "").strip()
    spot = (request.form.get("spot") or "").strip()
    wash = (request.form.get("wash") or "").strip().upper()
    notes = (request.form.get("notes") or "").strip()

    if not last_name or not plate:
        flash("Sukunimi ja rekisterinumero ovat pakollisia.", "error")
        return redirect(url_for("checkin"))

    db = get_db()
    created = now_iso()

    cur = db.execute(
        "INSERT INTO customers(last_name,first_name,phone,email,created_at) VALUES(?,?,?,?,?)",
        (last_name, first_name, phone, email, created),
    )
    customer_id = int(cur.lastrowid)

    cur = db.execute("SELECT id FROM vehicles WHERE plate = ?", (plate,))
    vrow = cur.fetchone()
    if vrow:
        vehicle_id = int(vrow["id"])
    else:
        cur = db.execute(
            "INSERT INTO vehicles(customer_id,plate,make,model,created_at) VALUES(?,?,?,?,?)",
            (customer_id, plate, make, model, created),
        )
        vehicle_id = int(cur.lastrowid)

    cur = db.execute(
        "INSERT INTO tire_sets(vehicle_id,season,size,brand,qty,tread_mm,created_at) VALUES(?,?,?,?,?,?,?)",
        (vehicle_id, season, size, brand, qty, tread_val, created),
    )
    tire_set_id = int(cur.lastrowid)

    location_id: Optional[int] = None
    if shelf and row and spot:
        location_id = get_or_create_location(shelf, row, spot)

    cur = db.execute(
        """
        INSERT INTO storage_items(tire_set_id,location_id,status,wash,checkin_at,last_check_at,notes,created_at)
        VALUES(?,?,?,?,?,?,?,?)
        """,
        (tire_set_id, location_id, "IN", wash or None, created, created, notes, created),
    )
    item_id = int(cur.lastrowid)

    db.commit()
    flash(f"Sisäänkirjaus tehty (ID {item_id}).", "ok")
    return redirect(url_for("item", item_id=item_id))


@app.route("/customers", methods=["GET"])
def customers():
    db = get_db()
    rows = db.execute(
        "SELECT id,last_name,first_name,phone,email,created_at FROM customers ORDER BY created_at DESC LIMIT 300"
    ).fetchall()
    return render_template("customers.html", rows=rows)


@app.route("/item/<int:item_id>", methods=["GET"])
def item(item_id: int):
    db = get_db()
    row = db.execute(
        """
        SELECT
          si.*,
          sl.code AS location_code,
          c.last_name, c.first_name, c.phone, c.email,
          v.plate, v.make, v.model,
          ts.season, ts.size, ts.brand, ts.qty, ts.tread_mm
        FROM storage_items si
        JOIN tire_sets ts ON ts.id = si.tire_set_id
        JOIN vehicles v ON v.id = ts.vehicle_id
        JOIN customers c ON c.id = v.customer_id
        LEFT JOIN storage_locations sl ON sl.id = si.location_id
        WHERE si.id = ?
        """,
        (item_id,),
    ).fetchone()

    if not row:
        flash("Riviä ei löytynyt.", "error")
        return redirect(url_for("index"))

    moves = db.execute(
        """
        SELECT m.moved_at, m.moved_by,
               sl1.code AS from_code, sl2.code AS to_code
        FROM moves m
        LEFT JOIN storage_locations sl1 ON sl1.id = m.from_location_id
        LEFT JOIN storage_locations sl2 ON sl2.id = m.to_location_id
        WHERE m.storage_item_id = ?
        ORDER BY m.moved_at DESC
        """,
        (item_id,),
    ).fetchall()

    return render_template("item.html", row=row, moves=moves)


@app.route("/item/<int:item_id>/checkout", methods=["POST"])
def checkout(item_id: int):
    db = get_db()
    ts = now_iso()
    db.execute(
        "UPDATE storage_items SET status='OUT', checkout_at=?, last_check_at=? WHERE id=?",
        (ts, ts, item_id),
    )
    db.commit()
    flash("Uloskirjaus tehty.", "ok")
    return redirect(url_for("item", item_id=item_id))


@app.route("/item/<int:item_id>/move", methods=["POST"])
def move(item_id: int):
    shelf = (request.form.get("shelf") or "").strip().upper()
    row = (request.form.get("row") or "").strip()
    spot = (request.form.get("spot") or "").strip()
    moved_by = (request.form.get("moved_by") or "").strip()

    if not (shelf and row and spot):
        flash("Anna uusi sijainti (hylly, rivi, paikka).", "error")
        return redirect(url_for("item", item_id=item_id))

    db = get_db()

    old_loc = db.execute("SELECT location_id FROM storage_items WHERE id=?", (item_id,)).fetchone()
    old_location_id = int(old_loc["location_id"]) if old_loc and old_loc["location_id"] is not None else None

    new_location_id = get_or_create_location(shelf, row, spot)

    db.execute(
        "UPDATE storage_items SET location_id=?, last_check_at=? WHERE id=?",
        (new_location_id, now_iso(), item_id),
    )
    db.execute(
        "INSERT INTO moves(storage_item_id,from_location_id,to_location_id,moved_at,moved_by) VALUES(?,?,?,?,?)",
        (item_id, old_location_id, new_location_id, now_iso(), moved_by or None),
    )
    db.commit()

    flash("Paikka päivitetty.", "ok")
    return redirect(url_for("item", item_id=item_id))


if __name__ == "__main__":
    # Render/Gunicorn uses: gunicorn app:app
    # Local run: python app.py
    app.run()
