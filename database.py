"""
Reconecta – Modelo de datos y base de datos.
Esquema PFIF simplificado para reconciliación de desaparecidos.
"""
import sqlite3
import os
import uuid
from datetime import datetime, timedelta
from contextlib import contextmanager

DB_PATH = os.environ.get("DB_PATH", "reconecta.db")


def get_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


@contextmanager
def get_db():
    conn = get_connection()
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db():
    with get_db() as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS personas (
            id TEXT PRIMARY KEY,
            -- Datos de la persona buscada/encontrada
            nombre_completo TEXT NOT NULL,
            nombre_normalizado TEXT NOT NULL,
            cedula TEXT,
            edad INTEGER,
            sexo TEXT,
            descripcion TEXT,
            -- Ubicación
            ultima_ubicacion TEXT,
            barrio_sector TEXT,
            -- Estatus
            estatus TEXT NOT NULL DEFAULT 'buscado',
            -- buscado | visto_con_vida | en_refugio | en_hospital | fallecido | encontrado
            ubicacion_actual TEXT,
            -- Fuente / contacto
            reportado_por_telefono TEXT,
            reportado_por_nombre TEXT,
            fuente TEXT,
            -- Metadatos
            created_at TEXT NOT NULL DEFAULT (datetime('now')),
            updated_at TEXT NOT NULL DEFAULT (datetime('now')),
            expiry_date TEXT NOT NULL,
            verificado INTEGER NOT NULL DEFAULT 0,
            -- Consentimiento
            consentimiento INTEGER NOT NULL DEFAULT 1
        );

        CREATE TABLE IF NOT EXISTS matches (
            id TEXT PRIMARY KEY,
            persona_busca_id TEXT NOT NULL,
            persona_encontrada_id TEXT NOT NULL,
            score REAL NOT NULL,
            estatus TEXT NOT NULL DEFAULT 'pendiente',
            -- pendiente | confirmado | descartado
            revisado_por TEXT,
            created_at TEXT NOT NULL DEFAULT (datetime('now')),
            notificado INTEGER NOT NULL DEFAULT 0,
            FOREIGN KEY (persona_busca_id) REFERENCES personas(id),
            FOREIGN KEY (persona_encontrada_id) REFERENCES personas(id)
        );

        CREATE TABLE IF NOT EXISTS mensajes_log (
            id TEXT PRIMARY KEY,
            wa_message_id TEXT,
            telefono TEXT NOT NULL,
            direccion TEXT NOT NULL,
            -- entrante | saliente
            contenido TEXT,
            created_at TEXT NOT NULL DEFAULT (datetime('now'))
        );

        CREATE INDEX IF NOT EXISTS idx_personas_nombre ON personas(nombre_normalizado);
        CREATE INDEX IF NOT EXISTS idx_personas_cedula ON personas(cedula);
        CREATE INDEX IF NOT EXISTS idx_personas_estatus ON personas(estatus);
        CREATE INDEX IF NOT EXISTS idx_matches_estatus ON matches(estatus);
        """)


def normalizar_nombre(nombre: str) -> str:
    """Normaliza un nombre para búsqueda: minúsculas, sin acentos, sin espacios extra."""
    import unicodedata
    nombre = nombre.lower().strip()
    nombre = " ".join(nombre.split())
    # Quitar acentos
    nfkd = unicodedata.normalize("NFKD", nombre)
    nombre = "".join(c for c in nfkd if not unicodedata.combining(c))
    return nombre


def crear_persona(conn, datos: dict) -> str:
    """Inserta una persona y devuelve su ID."""
    persona_id = uuid.uuid4().hex[:12]
    expiry = (datetime.utcnow() + timedelta(days=90)).isoformat()
    nombre_norm = normalizar_nombre(datos["nombre_completo"])

    conn.execute(
        """INSERT INTO personas
           (id, nombre_completo, nombre_normalizado, cedula, edad, sexo, descripcion,
            ultima_ubicacion, barrio_sector, estatus, ubicacion_actual,
            reportado_por_telefono, reportado_por_nombre, fuente, expiry_date)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            persona_id,
            datos["nombre_completo"],
            nombre_norm,
            datos.get("cedula"),
            datos.get("edad"),
            datos.get("sexo"),
            datos.get("descripcion"),
            datos.get("ultima_ubicacion"),
            datos.get("barrio_sector"),
            datos.get("estatus", "buscado"),
            datos.get("ubicacion_actual"),
            datos.get("reportado_por_telefono"),
            datos.get("reportado_por_nombre"),
            datos.get("fuente", "whatsapp"),
            expiry,
        ),
    )
    return persona_id


def buscar_por_nombre(conn, nombre: str, limit: int = 20) -> list[dict]:
    nombre_norm = normalizar_nombre(nombre)
    rows = conn.execute(
        "SELECT * FROM personas WHERE nombre_normalizado LIKE ? ORDER BY created_at DESC LIMIT ?",
        (f"%{nombre_norm}%", limit),
    ).fetchall()
    return [dict(r) for r in rows]


def buscar_por_cedula(conn, cedula: str) -> list[dict]:
    cedula_limpia = "".join(c for c in cedula if c.isdigit())
    rows = conn.execute(
        "SELECT * FROM personas WHERE cedula = ? ORDER BY created_at DESC",
        (cedula_limpia,),
    ).fetchall()
    return [dict(r) for r in rows]


def obtener_todos(conn, estatus: str | None = None, limit: int = 100) -> list[dict]:
    if estatus:
        rows = conn.execute(
            "SELECT * FROM personas WHERE estatus = ? ORDER BY created_at DESC LIMIT ?",
            (estatus, limit),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM personas ORDER BY created_at DESC LIMIT ?", (limit,)
        ).fetchall()
    return [dict(r) for r in rows]


def obtener_persona(conn, persona_id: str) -> dict | None:
    row = conn.execute("SELECT * FROM personas WHERE id = ?", (persona_id,)).fetchone()
    return dict(row) if row else None


def guardar_match(conn, busca_id: str, encontrada_id: str, score: float) -> str:
    match_id = uuid.uuid4().hex[:12]
    conn.execute(
        """INSERT INTO matches (id, persona_busca_id, persona_encontrada_id, score)
           VALUES (?, ?, ?, ?)""",
        (match_id, busca_id, encontrada_id, score),
    )
    return match_id


def obtener_matches_pendientes(conn, persona_id: str) -> list[dict]:
    rows = conn.execute(
        """SELECT m.*, p.nombre_completo, p.estatus as estatus_encontrado,
                  p.ubicacion_actual, p.barrio_sector
           FROM matches m
           JOIN personas p ON p.id = m.persona_encontrada_id
           WHERE m.persona_busca_id = ? AND m.estatus = 'pendiente'
           ORDER BY m.score DESC""",
        (persona_id,),
    ).fetchall()
    return [dict(r) for r in rows]


def contar_registros(conn) -> dict:
    row = conn.execute(
        """SELECT
            COUNT(*) as total,
            SUM(CASE WHEN estatus = 'buscado' THEN 1 ELSE 0 END) as buscados,
            SUM(CASE WHEN estatus IN ('encontrado','visto_con_vida','en_refugio','en_hospital') THEN 1 ELSE 0 END) as encontrados,
            SUM(CASE WHEN estatus = 'fallecido' THEN 1 ELSE 0 END) as fallecidos
           FROM personas"""
    ).fetchone()
    matches_row = conn.execute(
        "SELECT COUNT(*) as total FROM matches WHERE estatus = 'confirmado'"
    ).fetchone()
    return {
        "total": row["total"],
        "buscados": row["buscados"],
        "encontrados": row["encontrados"],
        "fallecidos": row["fallecidos"],
        "reunificados": matches_row["total"],
    }
