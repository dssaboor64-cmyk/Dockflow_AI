
import sqlite3
import os
import hashlib
import hmac

DB_PATH = os.path.join("data", "docuflow.db")


def get_connection():
    os.makedirs("data", exist_ok=True)
    return sqlite3.connect(DB_PATH)


def hash_password(password, salt=None):
    if salt is None:
        salt = os.urandom(16)

    password_hash = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        200000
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
            200000
        )

        return hmac.compare_digest(new_hash.hex(), hash_hex)
    except (ValueError, TypeError):
        return False


def init_db():
    conn = get_connection()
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
            status TEXT NOT NULL DEFAULT 'Pending',
            admin_note TEXT DEFAULT '',
            uploaded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id)
        )
    """)

    cursor.execute(
        "SELECT id FROM users WHERE username = ?",
        ("admin",)
    )

    if cursor.fetchone() is None:
        cursor.execute(
            "INSERT INTO users (username, password_hash, role) VALUES (?, ?, ?)",
            ("admin", hash_password("Admin@123"), "admin")
        )

    conn.commit()
    conn.close()


def register_user(username, password):
    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute(
            "INSERT INTO users (username, password_hash, role) VALUES (?, ?, ?)",
            (username, hash_password(password), "user")
        )
        conn.commit()
        return True, "Account created successfully."
    except sqlite3.IntegrityError:
        return False, "This username is already taken."
    finally:
        conn.close()


def authenticate(username, password):
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute(
        "SELECT id, username, password_hash, role FROM users WHERE username = ?",
        (username,)
    )
    user = cursor.fetchone()
    conn.close()

    if user and verify_password(password, user[2]):
        return {
            "id": user[0],
            "username": user[1],
            "role": user[3]
        }

    return None


def add_document(user_id, filename, filepath):
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute(
        """INSERT INTO documents (user_id, filename, filepath)
           VALUES (?, ?, ?)""",
        (user_id, filename, filepath)
    )

    conn.commit()
    conn.close()


def get_documents(user_id):
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute(
        """SELECT id, filename, status, admin_note, uploaded_at
           FROM documents
           WHERE user_id = ?
           ORDER BY uploaded_at DESC""",
        (user_id,)
    )

    documents = cursor.fetchall()
    conn.close()
    return documents


def get_all_documents():
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute(
        """SELECT documents.id, users.username, documents.filename,
                  documents.filepath, documents.status,
                  documents.admin_note, documents.uploaded_at
           FROM documents
           JOIN users ON documents.user_id = users.id
           ORDER BY documents.uploaded_at DESC"""
    )

    documents = cursor.fetchall()
    conn.close()
    return documents


def update_status(document_id, status, admin_note=""):
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute(
        """UPDATE documents
           SET status = ?, admin_note = ?
           WHERE id = ?""",
        (status, admin_note, document_id)
    )

    conn.commit()
    conn.close()
