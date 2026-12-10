"""
VALIDACIÓN EN PUERTA Y COBRO EN EL DÍA — SlQ_QR
================================================
¿Qué hace este archivo?
Coordina lo que ocurre en la puerta de acceso:
1. Consulta primero a GuardiaDefensiva (antifraude, ráfagas y honeytokens).
2. Verifica el hash criptográfico del QR y su estado en la base de datos.
3. Si llega alguien sin QR el día del evento, permite emitir su ticket en el
   acto diferenciando:
   - PUERTA_DIGITAL: el asistente paga directo a la cuenta del cliente.
   - PUERTA_EFECTIVO: se recibe efectivo y se deja registrado para transferir
     íntegramente a la cuenta del cliente y cuadrar la caja.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from nucleo.motor_qr import generar_credencial_qr, verificar_payload_qr
from puerta_control.almacen_tickets import AlmacenTickets
from seguridad_defensiva.guardia_fraude import GuardiaDefensiva


@dataclass
class RespuestaPuerta:
    autorizado: bool
    estado_final: str
    mensaje: str
    codigo_ticket: str
    origen_venta: str = "PREVENTA"


class ValidadorPuerta:
    def __init__(
        self,
        almacen: AlmacenTickets,
        guardia: GuardiaDefensiva,
    ) -> None:
        self.almacen = almacen
        self.guardia = guardia

    def validar_qr_en_puerta(
        self,
        payload_qr: str,
        puerta: str = "puerta_principal",
    ) -> RespuestaPuerta:
        """Valida un código QR presentado por un asistente en la puerta."""
        import json

        codigo_estimado = "DESCONOCIDO"
        try:
            datos = json.loads(payload_qr)
            if isinstance(datos, dict) and "id" in datos:
                codigo_estimado = str(datos["id"])
        except Exception:
            pass

        # 1. Filtro defensivo temprano
        decision_previa = self.guardia.evaluar_acceso(origen=puerta, codigo_ticket=codigo_estimado)
        if not decision_previa.permitido:
            self.almacen.registrar_log(
                codigo_ticket=codigo_estimado,
                origen_puerta=puerta,
                resultado="BLOQUEADO",
                detalle=decision_previa.motivo,
            )
            return RespuestaPuerta(
                autorizado=False,
                estado_final=decision_previa.nivel_alerta,
                mensaje=decision_previa.motivo,
                codigo_ticket=codigo_estimado,
            )

        # 2. Buscamos el ticket en la base de datos
        ticket = self.almacen.obtener_ticket(codigo_estimado)
        if not ticket:
            decision_fallo = self.guardia.registrar_resultado_validacion(
                origen=puerta,
                codigo_ticket=codigo_estimado,
                firma_valida=False,
                motivo_resultado="Ticket inexistente en base de datos",
            )
            self.almacen.registrar_log(
                codigo_ticket=codigo_estimado,
                origen_puerta=puerta,
                resultado="RECHAZADO",
                detalle=decision_fallo.motivo,
            )
            return RespuestaPuerta(
                autorizado=False,
                estado_final="RECHAZADO",
                mensaje=decision_fallo.motivo,
                codigo_ticket=codigo_estimado,
            )

        # 3. Verificamos la firma criptográfica HMAC-SHA256 contra la huella guardada
        verificacion = verificar_payload_qr(
            payload_qr=payload_qr,
            huella_usuario_esperada=ticket["huella_usuario"],
        )
        if not verificacion.get("valido"):
            motivo_firma = str(verificacion.get("motivo", "Firma inválida"))
            decision_firma = self.guardia.registrar_resultado_validacion(
                origen=puerta,
                codigo_ticket=codigo_estimado,
                firma_valida=False,
                motivo_resultado=motivo_firma,
            )
            self.almacen.registrar_log(
                codigo_ticket=codigo_estimado,
                origen_puerta=puerta,
                resultado="FRAUDE_FIRMA",
                detalle=decision_firma.motivo,
            )
            return RespuestaPuerta(
                autorizado=False,
                estado_final="RECHAZADO",
                mensaje=decision_firma.motivo,
                codigo_ticket=codigo_estimado,
            )

        # 4. Marcamos el ingreso de forma atómica (evita doble uso)
        ok_ingreso, msg_ingreso = self.almacen.marcar_ingresado_atomico(
            codigo_ticket=codigo_estimado,
            puerta=puerta,
        )
        if not ok_ingreso:
            self.guardia.registrar_resultado_validacion(
                origen=puerta,
                codigo_ticket=codigo_estimado,
                firma_valida=False,
                motivo_resultado=msg_ingreso,
            )
            self.almacen.registrar_log(
                codigo_ticket=codigo_estimado,
                origen_puerta=puerta,
                resultado="DUPLICADO_O_NO_DISPONIBLE",
                detalle=msg_ingreso,
            )
            return RespuestaPuerta(
                autorizado=False,
                estado_final="RECHAZADO",
                mensaje=msg_ingreso,
                codigo_ticket=codigo_estimado,
                origen_venta=ticket["origen_venta"],
            )

        self.guardia.registrar_resultado_validacion(
            origen=puerta,
            codigo_ticket=codigo_estimado,
            firma_valida=True,
            motivo_resultado=msg_ingreso,
        )
        self.almacen.registrar_log(
            codigo_ticket=codigo_estimado,
            origen_puerta=puerta,
            resultado="INGRESADO",
            detalle=msg_ingreso,
        )
        return RespuestaPuerta(
            autorizado=True,
            estado_final="INGRESADO",
            mensaje=msg_ingreso,
            codigo_ticket=codigo_estimado,
            origen_venta=ticket["origen_venta"],
        )

    def registrar_ingreso_sin_qr_en_puerta(
        self,
        nombre_asistente: str,
        contacto_asistente: str,
        evento: str,
        tipo_entrada: str,
        monto_entrada: float,
        medio_pago_puerta: str,
        puerta: str = "puerta_cobro",
        carpeta_salida: str | Path = "tickets_generados",
    ) -> dict[str, Any]:
        """
        Atiende a quien llega sin QR el día de la presentación:
        - medio_pago_puerta = "PUERTA_DIGITAL": paga directo a la cuenta del cliente.
        - medio_pago_puerta = "PUERTA_EFECTIVO": paga en efectivo; se emite su QR
          y queda registrado el monto exacto a transferir al cliente.
        """
        medio = medio_pago_puerta.strip().upper()
        if medio not in ("PUERTA_DIGITAL", "PUERTA_EFECTIVO"):
            raise ValueError("medio_pago_puerta debe ser 'PUERTA_DIGITAL' o 'PUERTA_EFECTIVO'")

        base = f"{nombre_asistente.strip().lower()}|{contacto_asistente.strip().lower()}|{tipo_entrada.strip().lower()}"
        huella = hashlib.sha256(base.encode("utf-8")).hexdigest()

        cred = generar_credencial_qr(
            huella_usuario=huella,
            tipo_entrada=tipo_entrada,
            evento=evento,
            carpeta_salida=carpeta_salida,
        )

        self.almacen.guardar_ticket(
            codigo_ticket=cred.codigo_ticket,
            evento=evento,
            tipo_entrada=tipo_entrada,
            huella_usuario=huella,
            hash_firma=cred.hash_firma,
            origen_venta=medio,
            monto_entrada=monto_entrada,
        )

        ok, msg = self.almacen.marcar_ingresado_atomico(
            codigo_ticket=cred.codigo_ticket,
            puerta=puerta,
        )
        self.almacen.registrar_log(
            codigo_ticket=cred.codigo_ticket,
            origen_puerta=puerta,
            resultado="INGRESADO_PUERTA" if ok else "ERROR_PUERTA",
            detalle=f"{medio} por ${monto_entrada:.2f} - {msg}",
        )

        nota_caja = (
            "Pago depositado directo a la cuenta del cliente (sin alterar sistema)."
            if medio == "PUERTA_DIGITAL"
            else f"Efectivo recibido (${monto_entrada:.2f}): transferir íntegro al cliente para cuadrar caja."
        )

        return {
            "autorizado": ok,
            "codigo_ticket": cred.codigo_ticket,
            "origen_venta": medio,
            "monto_entrada": float(monto_entrada),
            "ruta_imagen_qr": cred.ruta_imagen_qr,
            "nota_caja": nota_caja,
        }
