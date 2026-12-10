"""
ALMACÉN DE TICKETS Y AUDITORÍA EN SQLITE — SlQ_QR
===================================================
¿Qué hace este archivo?
Guarda cada ticket generado (su código, evento, tipo de entrada, huella del
usuario, hash criptográfico y estado) y registra cada intento de ingreso en
puerta para que nunca haya dudas ni doble ingreso accidental.

¿Por qué SQLite?
- No requiere servidores complejos ni configuraciones pesadas.
- Guarda todo en un archivo local seguro (datos/slq_qr.db) con transacciones
  atómicas: si dos puertas escanean el mismo QR al mismo segundo, solo uno
  puede pasar a estado INGRESADO.
"""

from __future__ import annotations

import datetime as dt
import sqlite3
from pathlib import Path
from typing import Any


def _ahora_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat()


class AlmacenTickets:
    def __init__(self, ruta_bd: str | Path = "datos/slq_qr.db") -> None:
        self.ruta_bd = Path(ruta_bd)
        self.ruta_bd.parent.mkdir(parents=True, exist_ok=True)
        self._inicializar_tablas()

    def _conectar(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.ruta_bd, timeout=10.0)
        conn.row_factory = sqlite3.Row
        return conn

    def _inicializar_tablas(self) -> None:
        """Crea las tablas principales si todavía no existen."""
        with self._conectar() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS tickets (
                    codigo_ticket TEXT PRIMARY KEY,
                    evento TEXT NOT NULL,
                    tipo_entrada TEXT NOT NULL,
                    huella_usuario TEXT NOT NULL,
                    hash_firma TEXT NOT NULL,
                    origen_venta TEXT NOT NULL DEFAULT 'PREVENTA',
                    monto_entrada REAL NOT NULL DEFAULT 0.0,
                    estado TEXT NOT NULL DEFAULT 'EMITIDO',
                    creado_en TEXT NOT NULL,
                    ingresado_en TEXT,
                    puerta_ingreso TEXT
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS logs_validacion (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    codigo_ticket TEXT NOT NULL,
                    origen_puerta TEXT NOT NULL,
                    resultado TEXT NOT NULL,
                    detalle TEXT NOT NULL,
                    registrado_en TEXT NOT NULL
                )
            """)
            conn.commit()

    def guardar_ticket(
        self,
        codigo_ticket: str,
        evento: str,
        tipo_entrada: str,
        huella_usuario: str,
        hash_firma: str,
        origen_venta: str = "PREVENTA",
        monto_entrada: float = 0.0,
    ) -> bool:
        """
        Registra un ticket nuevo. Devuelve True si se guardó o False si ya existía.
        """
        with self._conectar() as conn:
            cur = conn.execute(
                """
                INSERT OR IGNORE INTO tickets (
                    codigo_ticket, evento, tipo_entrada, huella_usuario,
                    hash_firma, origen_venta, monto_entrada, estado, creado_en
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 'EMITIDO', ?)
                """,
                (
                    codigo_ticket.strip(),
                    evento.strip(),
                    tipo_entrada.strip(),
                    huella_usuario.strip(),
                    hash_firma.strip(),
                    origen_venta.strip().upper(),
                    float(monto_entrada),
                    _ahora_iso(),
                ),
            )
            conn.commit()
            return cur.rowcount > 0

    def obtener_ticket(self, codigo_ticket: str) -> dict[str, Any] | None:
        """Busca un ticket por su código único."""
        with self._conectar() as conn:
            fila = conn.execute(
                "SELECT * FROM tickets WHERE codigo_ticket = ?",
                (codigo_ticket.strip(),),
            ).fetchone()
            return dict(fila) if fila else None

    def marcar_ingresado_atomico(self, codigo_ticket: str, puerta: str) -> tuple[bool, str]:
        """
        Intenta cambiar el estado de EMITIDO a INGRESADO de forma atómica.
        Si el ticket ya fue ingresado o no existe, rechaza el cambio.
        """
        with self._conectar() as conn:
            fila = conn.execute(
                "SELECT estado FROM tickets WHERE codigo_ticket = ?",
                (codigo_ticket.strip(),),
            ).fetchone()

            if not fila:
                return False, "Ticket no registrado en la base de datos"

            estado_actual = fila["estado"]
            if estado_actual == "INGRESADO":
                return False, "Ticket ya utilizado anteriormente (intento de duplicado)"
            if estado_actual != "EMITIDO":
                return False, f"Ticket no habilitado para ingreso (estado: {estado_actual})"

            cur = conn.execute(
                """
                UPDATE tickets
                SET estado = 'INGRESADO', ingresado_en = ?, puerta_ingreso = ?
                WHERE codigo_ticket = ? AND estado = 'EMITIDO'
                """,
                (_ahora_iso(), puerta.strip(), codigo_ticket.strip()),
            )
            conn.commit()
            if cur.rowcount == 1:
                return True, "Ingreso autorizado y registrado"
            return False, "No se pudo confirmar el ingreso (concurrencia)"

    def registrar_log(
        self,
        codigo_ticket: str,
        origen_puerta: str,
        resultado: str,
        detalle: str,
    ) -> None:
        """Guarda un registro cronológico de cada validación o rechazo."""
        with self._conectar() as conn:
            conn.execute(
                """
                INSERT INTO logs_validacion (
                    codigo_ticket, origen_puerta, resultado, detalle, registrado_en
                ) VALUES (?, ?, ?, ?, ?)
                """,
                (
                    codigo_ticket.strip(),
                    origen_puerta.strip(),
                    resultado.strip(),
                    detalle.strip(),
                    _ahora_iso(),
                ),
            )
            conn.commit()

    def listar_tickets_evento(self, evento: str | None = None) -> list[dict[str, Any]]:
        """Devuelve los tickets guardados (filtrados por evento si se indica)."""
        with self._conectar() as conn:
            if evento:
                filas = conn.execute(
                    "SELECT * FROM tickets WHERE evento = ? ORDER BY creado_en ASC",
                    (evento.strip(),),
                ).fetchall()
            else:
                filas = conn.execute("SELECT * FROM tickets ORDER BY creado_en ASC").fetchall()
            return [dict(f) for f in filas]
