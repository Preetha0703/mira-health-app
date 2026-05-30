from flask import Flask, request, jsonify, render_template
import sqlite3
import os
import requests
import json
from datetime import datetime, date

app = Flask(__name__)
DB_PATH = "patients.db"

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    with get_db() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS patients (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                full_name   TEXT    NOT NULL,
                dob         TEXT    NOT NULL,
                email       TEXT    NOT NULL,
                glucose     REAL    NOT NULL,
                haemoglobin REAL    NOT NULL,
                cholesterol REAL    NOT NULL,
                remarks     TEXT    DEFAULT '',
                created_at  TEXT    DEFAULT (datetime('now'))
            )
        """)
        conn.commit()

def predict_health(name, dob, glucose, haemoglobin, cholesterol):
    api_key = os.environ.get("ANTHROPIC_API_KEY", "")
    try:
        birth = datetime.strptime(dob, "%Y-%m-%d").date()
        age = (date.today() - birth).days // 365
    except Exception:
        age = "unknown"

    prompt = f"""You are a clinical AI assistant. Analyse the following patient blood test results and provide a brief, professional health risk assessment in 2-3 sentences. Be factual and helpful.

Patient Details:
- Name: {name}
- Age: {age} years
- Fasting Glucose: {glucose} mg/dL  (Normal: 70–99 mg/dL)
- Haemoglobin: {haemoglobin} g/dL  (Normal: Men 13.5–17.5, Women 12–15.5)
- Total Cholesterol: {cholesterol} mg/dL  (Desirable: <200 mg/dL)

Respond ONLY with the health assessment paragraph. Do not include any preamble, headings, or bullet points."""

    try:
        resp = requests.post(
            "https://api.anthropic.com/v1/messages",
            headers={
                "x-api-key": api_key,
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            },
            json={
                "model": "claude-sonnet-4-20250514",
                "max_tokens": 256,
                "messages": [{"role": "user", "content": prompt}],
            },
            timeout=20,
        )
        data = resp.json()
        return data["content"][0]["text"].strip()
    except Exception as e:
        return f"Prediction unavailable: {str(e)}"

def validate_patient(data):
    errors = []
    if not data.get("full_name", "").strip():
        errors.append("Full name is required.")
    dob = data.get("dob", "")
    try:
        dob_date = datetime.strptime(dob, "%Y-%m-%d").date()
        if dob_date >= date.today():
            errors.append("Date of birth cannot be today or a future date.")
    except ValueError:
        errors.append("Date of birth must be in YYYY-MM-DD format.")
    email = data.get("email", "")
    if "@" not in email or "." not in email.split("@")[-1]:
        errors.append("Enter a valid email address.")
    for field in ("glucose", "haemoglobin", "cholesterol"):
        val = data.get(field)
        try:
            fval = float(val)
            if fval <= 0:
                errors.append(f"{field.capitalize()} must be a positive number.")
        except (TypeError, ValueError):
            errors.append(f"{field.capitalize()} must be a numeric value.")
    return errors

@app.route("/")
def index():
    return render_template("index.html")

@app.route("/api/patients", methods=["POST"])
def create_patient():
    data = request.get_json()
    errors = validate_patient(data)
    if errors:
        return jsonify({"success": False, "errors": errors}), 400
    remarks = predict_health(
        data["full_name"], data["dob"],
        float(data["glucose"]), float(data["haemoglobin"]), float(data["cholesterol"])
    )
    with get_db() as conn:
        cur = conn.execute(
            "INSERT INTO patients (full_name, dob, email, glucose, haemoglobin, cholesterol, remarks) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (data["full_name"].strip(), data["dob"], data["email"].strip(),
             float(data["glucose"]), float(data["haemoglobin"]), float(data["cholesterol"]), remarks)
        )
        conn.commit()
        patient_id = cur.lastrowid
    return jsonify({"success": True, "id": patient_id, "remarks": remarks}), 201

@app.route("/api/patients", methods=["GET"])
def get_patients():
    with get_db() as conn:
        rows = conn.execute("SELECT * FROM patients ORDER BY created_at DESC").fetchall()
    return jsonify([dict(r) for r in rows])

@app.route("/api/patients/<int:pid>", methods=["GET"])
def get_patient(pid):
    with get_db() as conn:
        row = conn.execute("SELECT * FROM patients WHERE id=?", (pid,)).fetchone()
    if not row:
        return jsonify({"success": False, "error": "Patient not found"}), 404
    return jsonify(dict(row))

@app.route("/api/patients/<int:pid>", methods=["PUT"])
def update_patient(pid):
    data = request.get_json()
    errors = validate_patient(data)
    if errors:
        return jsonify({"success": False, "errors": errors}), 400
    remarks = predict_health(
        data["full_name"], data["dob"],
        float(data["glucose"]), float(data["haemoglobin"]), float(data["cholesterol"])
    )
    with get_db() as conn:
        affected = conn.execute(
            "UPDATE patients SET full_name=?, dob=?, email=?, glucose=?, haemoglobin=?, "
            "cholesterol=?, remarks=? WHERE id=?",
            (data["full_name"].strip(), data["dob"], data["email"].strip(),
             float(data["glucose"]), float(data["haemoglobin"]), float(data["cholesterol"]),
             remarks, pid)
        ).rowcount
        conn.commit()
    if affected == 0:
        return jsonify({"success": False, "error": "Patient not found"}), 404
    return jsonify({"success": True, "remarks": remarks})

@app.route("/api/patients/<int:pid>", methods=["DELETE"])
def delete_patient(pid):
    with get_db() as conn:
        affected = conn.execute("DELETE FROM patients WHERE id=?", (pid,)).rowcount
        conn.commit()
    if affected == 0:
        return jsonify({"success": False, "error": "Patient not found"}), 404
    return jsonify({"success": True})

if __name__ == "__main__":
    init_db()
    print("MIRA Health App running → http://127.0.0.1:5000")
    app.run(debug=True)

