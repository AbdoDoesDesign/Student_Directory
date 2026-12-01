"""Student Directory - a small Flask + SQLite application (CS353 Lab 10)."""
import os
import re
import sqlite3

from flask import Flask, g, redirect, render_template_string, request, url_for

APP_TITLE = os.environ.get("APP_TITLE", "Student Directory")
# Locally the DB lives next to the code; in Docker/Kubernetes DB_PATH=/data/students.db
DB_PATH = os.environ.get("DB_PATH", os.path.join(os.path.dirname(__file__), "students.db"))

app = Flask(__name__)
# Sensitive value injected from a Kubernetes Secret (never hard-code a real one).
app.secret_key = os.environ.get("APP_SECRET_KEY", "dev-only-not-secret")

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

PAGE = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{{ title }}</title>
  <style>
    body { font-family: system-ui, sans-serif; max-width: 720px; margin: 2rem auto; padding: 0 1rem; color: #222; }
    h1 { color: #1f4e79; }
    table { width: 100%; border-collapse: collapse; margin: 1rem 0; }
    th, td { text-align: left; padding: .5rem; border-bottom: 1px solid #ddd; }
    th { background: #eef3f8; }
    form { display: flex; gap: .5rem; flex-wrap: wrap; }
    input { flex: 1; min-width: 180px; padding: .5rem; }
    button { padding: .5rem 1rem; background: #1f4e79; color: #fff; border: 0; cursor: pointer; }
    .error { color: #b00020; }
    footer { margin-top: 2rem; font-size: .8rem; color: #777; }
  </style>
</head>
<body>
  <h1>{{ title }}</h1>
  <h2>Add a student</h2>
  {% if error %}<p class="error">{{ error }}</p>{% endif %}
  <form method="post" action="{{ url_for('add_student') }}">
    <input name="name" placeholder="Full name" required>
    <input name="email" type="email" placeholder="Email" required>
    <button type="submit">Add</button>
  </form>
  <h2>Students ({{ students|length }})</h2>
  {% if students %}
  <table>
    <tr><th>#</th><th>Name</th><th>Email</th></tr>
    {% for s in students %}<tr><td>{{ s['id'] }}</td><td>{{ s['name'] }}</td><td>{{ s['email'] }}</td></tr>{% endfor %}
  </table>
  {% else %}<p>No students yet.</p>{% endif %}
  <footer>Pod: {{ hostname }} &middot; DB: {{ db_path }}</footer>
</body>
</html>"""


def get_db():
    if "db" not in g:
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        # Recreate the table if the DB file is missing (e.g. after the Part H data-loss test).
        conn.execute(
            "CREATE TABLE IF NOT EXISTS students ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, email TEXT NOT NULL)"
        )
        g.db = conn
    return g.db


@app.teardown_appcontext
def close_db(_exc):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def render(error=None, status=200):
    students = get_db().execute("SELECT id, name, email FROM students ORDER BY id").fetchall()
    html = render_template_string(
        PAGE, title=APP_TITLE, students=students, error=error,
        hostname=os.environ.get("HOSTNAME", "local"), db_path=DB_PATH,
    )
    return html, status


@app.get("/")
def index():
    return render()


@app.post("/add")
def add_student():
    name = request.form.get("name", "").strip()
    email = request.form.get("email", "").strip()
    if not name or not EMAIL_RE.match(email):
        return render(error="Please enter a name and a valid email address.", status=400)
    db = get_db()
    db.execute("INSERT INTO students (name, email) VALUES (?, ?)", (name, email))
    db.commit()
    return redirect(url_for("index"))


@app.get("/healthz")
def healthz():
    get_db().execute("SELECT 1")
    return {"status": "ok"}


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "5000")), debug=False)
