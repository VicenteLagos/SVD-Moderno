"""
Módulo de base de datos para autenticación local.
Usa SQLite embutido (no requiere instalación extra).
Futuro: adaptar libsql_client cuando la BD remota esté disponible.
"""
import sqlite3
import hashlib
import os
from datetime import datetime

import sys

_MODULE_DIR = os.path.dirname(os.path.abspath(__file__))
if getattr(sys, 'frozen', False):
    BASE_DIR = os.path.dirname(os.path.abspath(sys.executable))
else:
    BASE_DIR = _MODULE_DIR
DB_PATH = os.path.join(BASE_DIR, '.data', 'svd_auth.db')

def _get_conn():
    """Obtiene una conexión a la BD SQLite, creando las tablas si son necesarias."""
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.execute(
        "CREATE TABLE IF NOT EXISTS users ("        "id INTEGER PRIMARY KEY AUTOINCREMENT, "        "email TEXT UNIQUE NOT NULL, "        "password_hash TEXT NOT NULL, "        "status TEXT DEFAULT 'pending', "        "created_at TEXT DEFAULT CURRENT_TIMESTAMP)"
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS audit_logs ("        "id INTEGER PRIMARY KEY AUTOINCREMENT, "        "user_id INTEGER, "        "action TEXT NOT NULL, "        "timestamp TEXT DEFAULT CURRENT_TIMESTAMP, "        "details TEXT)"
    )
    conn.commit()
    return conn

def create_user(email, password_hash, status='pending'):
    """Inserta un nuevo usuario. Retorna el user_id o lanza error si email duplicado."""
    conn = _get_conn()
    try:
        cur = conn.execute(
            "INSERT INTO users (email, password_hash, status, created_at) VALUES (?, ?, ?, ?)",
            (email, password_hash, status, datetime.utcnow().isoformat())
        )
        conn.commit()
        return cur.lastrowid
    except sqlite3.IntegrityError:
        raise ValueError("Ya existe un usuario con ese email.")
    finally:
        conn.close()

def get_user_by_email(email):
    """Obtiene un usuario por email. Retorna dict o None."""
    conn = _get_conn()
    cur = conn.execute("SELECT id, email, password_hash, status, created_at FROM users WHERE email = ?", (email,))
    row = cur.fetchone()
    conn.close()
    if row:
        return {"id": row[0], "email": row[1], "password_hash": row[2], "status": row[3], "created_at": row[4]}
    return None

def get_user_by_id(uid):
    """Obtiene un usuario por ID. Retorna dict o None."""
    conn = _get_conn()
    cur = conn.execute("SELECT id, email, password_hash, status, created_at FROM users WHERE id = ?", (uid,))
    row = cur.fetchone()
    conn.close()
    if row:
        return {"id": row[0], "email": row[1], "password_hash": row[2], "status": row[3], "created_at": row[4]}
    return None

def update_user_status(uid, status):
    """Actualiza el status de un usuario (usado por admin para aprobar)."""
    conn = _get_conn()
    conn.execute("UPDATE users SET status = ? WHERE id = ?", (status, uid))
    conn.commit()
    conn.close()

def get_pending_users():
    """Lista todos los usuarios pending (para que admin los revise)."""
    conn = _get_conn()
    cur = conn.execute("SELECT id, email, created_at FROM users WHERE status = 'pending' ORDER BY created_at DESC")
    rows = cur.fetchall()
    conn.close()
    return [{"id": r[0], "email": r[1], "created_at": r[2]} for r in rows]

def get_approved_users():
    """Lista usuarios approved/active."""
    conn = _get_conn()
    cur = conn.execute("SELECT id, email, created_at FROM users WHERE status != 'pending' ORDER BY created_at DESC")
    rows = cur.fetchall()
    conn.close()
    return [{"id": r[0], "email": r[1], "created_at": r[2]} for r in rows]

def hash_password(plain_text):
    """Hashea una contraseña usando bcrypt cuando esté disponible, SHA-256 como fallback."""
    try:
        import bcrypt
        hashed = bcrypt.hashpw(plain_text.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')
        return hashed
    except ImportError:
        # Fallback SHA-256 con salt (usar bcrypt cuando sea posible)
        salt = os.urandom(16).hex()
        return hashlib.sha256((plain_text + salt).encode('utf-8')).hexdigest() + "|" + salt

def log_action(user_id, action, details=None):
    """Registra una acci\u00f3n del usuario en el log de auditoria."""
    conn = _get_conn()
    conn.execute(
        "INSERT INTO audit_logs (user_id, action, details) VALUES (?, ?, ?)",
        (user_id, action, details)
    )
    conn.commit()
    conn.close()
