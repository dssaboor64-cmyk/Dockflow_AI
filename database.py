import sqlite3
import os
import hashlib
import hmac

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "data", "docuflow.db")


def get_connection():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    return sqlite3.connect(DB_PATH)


def hash_password(password, salt=None):
    if salt is None:
        salt = os.urandom(16)

    password_hash = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        200000,
    )
    return salt.hex() + ":" + password_hash.hex()


def verify_password(password, stored_hash):
    try:
        salt_hex, hash_hex = stored_hash.split(":")
        salt = bytes.fromhex(salt_hex)
        new_hash = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            salt,
            200000,
        )
        return hmac.compare_digest(new_hash.hex(), hash_hex)
    except (ValueError, TypeError):
        return False


def _ensure_document_columns(cursor):
    cursor.execute("PRAGMA table_info(documents)")
    existing_cols = {row[1] for row in cursor.fetchall()}

    if "warehouse" not in existing_cols:
        cursor.execute("ALTER TABLE documents ADD COLUMN warehouse TEXT DEFAULT ''")
    if "subwarehouse" not in existing_cols:
        cursor.execute("ALTER TABLE documents ADD COLUMN subwarehouse TEXT DEFAULT ''")


def _extract_warehouse_from_path(filepath):
    if not filepath:
        return "", ""
    parts = [p for p in os.path.normpath(filepath).split(os.sep) if p]
    lower_parts = [p.lower() for p in parts]
    if "uploads" not in lower_parts:
        return "", ""
    idx = lower_parts.index("uploads")
    tail = parts[idx + 1 :]
    # Expected layout: uploads/<Status>/<Warehouse>/[<SubWarehouse>/]<filename>
    warehouse = tail[1] if len(tail) >= 3 else ""
    subwarehouse = tail[2] if len(tail) >= 4 else ""
    return warehouse, subwarehouse


def init_db():
    conn = get_connection()
    try:
        cursor = conn.cursor()

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'user'
            )
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS documents (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                filename TEXT NOT NULL,
                filepath TEXT NOT NULL,
                warehouse TEXT DEFAULT '',
                subwarehouse TEXT DEFAULT '',
                status TEXT NOT NULL DEFAULT 'Pending',
                admin_note TEXT DEFAULT '',
                uploaded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(id)
            )
        """)

        _ensure_document_columns(cursor)

        cursor.execute("SELECT id FROM users WHERE username = ?", ("admin",))
        if cursor.fetchone() is None:
            cursor.execute(
                "INSERT INTO users (username, password_hash, role) VALUES (?, ?, ?)",
                ("admin", hash_password("Admin@123"), "admin"),
            )

        conn.commit()
    finally:
        conn.close()


def create_user(username, password, role="user"):
    clean_role = role if role in ("user", "admin") else "user"
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            "INSERT INTO users (username, password_hash, role) VALUES (?, ?, ?)",
            (username, hash_password(password), clean_role),
        )
        conn.commit()
        return True, "Account created successfully."
    except sqlite3.IntegrityError:
        return False, "This username is already taken."
    finally:
        conn.close()


def register_user(username, password):
    return create_user(username, password, role="user")


def authenticate(username, password):
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT id, username, password_hash, role FROM users WHERE username = ?",
            (username,),
        )
        user = cursor.fetchone()
    finally:
        conn.close()

    if user and verify_password(password, user[2]):
        return {"id": user[0], "username": user[1], "role": user[3]}
    return None


def authenticate_user(username, password):
    return authenticate(username, password)


def add_document(user_id, filename, filepath):
    normalized_path = os.path.normpath(filepath)
    warehouse, subwarehouse = _extract_warehouse_from_path(normalized_path)

    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            """INSERT INTO documents (user_id, filename, filepath, warehouse, subwarehouse)
               VALUES (?, ?, ?, ?, ?)""",
            (user_id, filename, normalized_path, warehouse, subwarehouse),
        )
        conn.commit()
    finally:
        conn.close()


def get_documents(user_id):
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            """SELECT id, filename, status, admin_note, uploaded_at, filepath, warehouse, subwarehouse
               FROM documents WHERE user_id = ? ORDER BY uploaded_at DESC""",
            (user_id,),
        )
        return cursor.fetchall()
    finally:
        conn.close()


def get_user_documents(user_id):
    return get_documents(user_id)


def get_all_documents():
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            """SELECT documents.id, users.username, documents.filename,
                      documents.filepath, documents.status,
                      documents.admin_note, documents.uploaded_at
               FROM documents JOIN users ON documents.user_id = users.id
               ORDER BY documents.uploaded_at DESC"""
        )
        return cursor.fetchall()
    finally:
        conn.close()


def update_status(document_id, status, admin_note="", filepath=None):
    """Update review status/note and, when supplied, the moved file path."""
    conn = get_connection()
    try:
        cursor = conn.cursor()
        if filepath is None:
            cursor.execute(
                "UPDATE documents SET status = ?, admin_note = ? WHERE id = ?",
                (status, admin_note, document_id),
            )
        else:
            normalized_path = os.path.normpath(filepath)
            warehouse, subwarehouse = _extract_warehouse_from_path(normalized_path)
            cursor.execute(
                """UPDATE documents
                   SET status = ?, admin_note = ?, filepath = ?, warehouse = ?, subwarehouse = ?
                   WHERE id = ?""",
                (status, admin_note, normalized_path, warehouse, subwarehouse, document_id),
            )
        conn.commit()
    finally:
        conn.close()