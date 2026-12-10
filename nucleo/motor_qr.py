"""
MOTOR CRIPTOGRÁFICO DE TICKET, HASH Y QR — SlQ_QR
===================================================
¿Qué hace este archivo?
Toma a un usuario ya validado por el lector de ofimática y construye su credencial
digital: un identificador único, un hash criptográfico (firma digital) y una imagen
QR lista para enviarse al portador final. También sabe verificar si un QR escaneado
en puerta es auténtico o fue manipulado.

¿Por qué usamos un hash firmado (HMAC-SHA256)?
- Si alguien intenta inventar un código o cambiar el tipo de entrada de "General"
  a "VIP" editando el contenido, la firma no coincidirá y el sistema lo rechazará.
- El QR contiene lo indispensable para validar; los datos sensibles del usuario
  permanecen protegidos en nuestro sistema y no quedan expuestos en el código.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Any

import qrcode


@dataclass
class CredencialTicket:
    codigo_ticket: str
    evento: str
    tipo_entrada: str
    huella_usuario: str
    hash_firma: str
    payload_qr: str
    ruta_imagen_qr: str


def _obtener_clave_maestra() -> bytes:
    """
    Lee la clave secreta desde el entorno o el archivo .env.
    Si aún no existe en el entorno actual, carga .env de forma sencilla.
    """
    clave = os.environ.get("SLQ_CLAVE_MAESTRA", "").strip()
    if not clave:
        ruta_env = Path(".env")
        if ruta_env.exists():
            for linea in ruta_env.read_text(encoding="utf-8").splitlines():
                linea = linea.strip()
                if linea.startswith("SLQ_CLAVE_MAESTRA="):
                    clave = linea.split("=", 1)[1].strip().strip('"').strip("'")
                    break

    if not clave:
        raise RuntimeError(
            "No se encontró SLQ_CLAVE_MAESTRA. Verifique su archivo .env antes de emitir tickets."
        )

    return clave.encode("utf-8")


def calcular_hash_ticket(
    codigo_ticket: str,
    evento: str,
    tipo_entrada: str,
    huella_usuario: str,
) -> str:
    """
    Calcula una firma HMAC-SHA256 uniendo los campos críticos del ticket.
    Solo quien conoce la clave secreta del servidor puede producir este hash exacto.
    """
    mensaje_canonico = "|".join([
        codigo_ticket.strip(),
        evento.strip(),
        tipo_entrada.strip(),
        huella_usuario.strip(),
    ]).encode("utf-8")

    clave = _obtener_clave_maestra()
    return hmac.new(clave, mensaje_canonico, hashlib.sha256).hexdigest()


def generar_credencial_qr(
    huella_usuario: str,
    tipo_entrada: str = "General",
    evento: str = "Evento_Principal",
    carpeta_salida: str | Path = "tickets_generados",
) -> CredencialTicket:
    """
    Genera un ticket único con su hash y guarda su imagen QR en disco.
    """
    codigo_ticket = f"SLQ-{secrets.token_hex(6).upper()}"
    hash_firma = calcular_hash_ticket(
        codigo_ticket=codigo_ticket,
        evento=evento,
        tipo_entrada=tipo_entrada,
        huella_usuario=huella_usuario,
    )

    # Contenido compacto que viajará dentro del código QR
    datos_qr = {
        "v": 1,
        "id": codigo_ticket,
        "ev": evento,
        "tp": tipo_entrada,
        "h": hash_firma,
    }
    payload_qr = json.dumps(datos_qr, separators=(",", ":"), ensure_ascii=False)

    # Generamos la imagen QR con nivel de corrección 'M' (buen balance entre densidad y lectura)
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=10,
        border=4,
    )
    qr.add_data(payload_qr)
    qr.make(fit=True)
    imagen = qr.make_image(fill_color="black", back_color="white")

    carpeta = Path(carpeta_salida) / evento
    carpeta.mkdir(parents=True, exist_ok=True)
    ruta_imagen = carpeta / f"{codigo_ticket}.png"
    imagen.save(ruta_imagen)

    return CredencialTicket(
        codigo_ticket=codigo_ticket,
        evento=evento,
        tipo_entrada=tipo_entrada,
        huella_usuario=huella_usuario,
        hash_firma=hash_firma,
        payload_qr=payload_qr,
        ruta_imagen_qr=str(ruta_imagen),
    )


def verificar_payload_qr(payload_qr: str, huella_usuario_esperada: str) -> dict[str, Any]:
    """
    Verifica si el texto leído desde un QR es válido, no fue alterado y corresponde
    a la huella de usuario registrada en el sistema.
    """
    try:
        datos = json.loads(payload_qr)
    except json.JSONDecodeError:
        return {"valido": False, "motivo": "Formato de QR corrupto o no JSON"}

    requeridos = ("id", "ev", "tp", "h")
    if not all(campo in datos for campo in requeridos):
        return {"valido": False, "motivo": "Faltan campos obligatorios en el QR"}

    codigo_ticket = str(datos["id"])
    evento = str(datos["ev"])
    tipo_entrada = str(datos["tp"])
    hash_recibido = str(datos["h"])

    hash_esperado = calcular_hash_ticket(
        codigo_ticket=codigo_ticket,
        evento=evento,
        tipo_entrada=tipo_entrada,
        huella_usuario=huella_usuario_esperada,
    )

    # Usamos compare_digest para evitar ataques de temporización (timing attacks)
    if not hmac.compare_digest(hash_recibido, hash_esperado):
        return {
            "valido": False,
            "motivo": "Firma/hash inválida o alterada",
            "codigo_ticket": codigo_ticket,
        }

    return {
        "valido": True,
        "motivo": "Firma criptográfica auténtica",
        "codigo_ticket": codigo_ticket,
        "evento": evento,
        "tipo_entrada": tipo_entrada,
    }


# ------------------------------------------------------------------------------
# PRUEBA RÁPIDA DESDE TERMINAL
# ------------------------------------------------------------------------------
if __name__ == "__main__":
    huella_prueba = hashlib.sha256(b"ana maria soto|ana.soto@correo.cl|general").hexdigest()
    cred = generar_credencial_qr(
        huella_usuario=huella_prueba,
        tipo_entrada="General",
        evento="Produccion_Demo",
    )
    print("✔ Ticket generado:", json.dumps(asdict(cred), ensure_ascii=False, indent=2))

    verif_ok = verificar_payload_qr(cred.payload_qr, huella_prueba)
    print("✔ Verificación legítima:", verif_ok)

    # Simulamos alteración del tipo de entrada en el payload
    payload_alterado = cred.payload_qr.replace('"General"', '"VIP"')
    verif_trucha = verificar_payload_qr(payload_alterado, huella_prueba)
    print("✖ Verificación alterada:", verif_trucha)
