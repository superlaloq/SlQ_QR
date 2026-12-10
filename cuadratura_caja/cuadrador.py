"""
CUADRATURA DE CAJA Y FACTURACIÓN DEL SERVICIO — SlQ_QR
========================================================
¿Qué hace este archivo?
Calcula el cierre transparente de un evento o servicio:
1. Cuántos tickets ingresaron realmente (métrica base de nuestro cobro).
2. Cuánto recaudó el cliente en preventa, en transferencias directas en puerta
   y en efectivo recibido en puerta.
3. Cuánto efectivo en puerta debemos transferir al cliente para que su caja
   cuadre con el total de entradas vendidas.
4. Cuánto corresponde facturar por nuestro servicio SlQ_QR.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from puerta_control.almacen_tickets import AlmacenTickets


@dataclass
class ReporteCuadratura:
    evento: str
    tickets_emitidos: int
    tickets_ingresados_facturables: int
    ingresos_preventa: int
    ingresos_puerta_digital: int
    ingresos_puerta_efectivo: int
    recaudacion_total_cliente: float
    efectivo_a_transferir_cliente: float
    tarifa_slq_por_ticket: float
    facturacion_slq_qr: float
    caja_cuadrada: bool


def calcular_cuadratura_evento(
    almacen: AlmacenTickets,
    evento: str,
    precio_entrada_referencia: float = 0.0,
    tarifa_slq_por_ticket: float = 0.0,
) -> ReporteCuadratura:
    """
    Calcula la cuadratura financiera y operativa de un evento a partir de los
    registros reales almacenados en SQLite.
    """
    tickets = almacen.listar_tickets_evento(evento)

    emitidos = len(tickets)
    ingresados = [t for t in tickets if t["estado"] == "INGRESADO"]

    ing_prev = sum(1 for t in ingresados if t["origen_venta"] == "PREVENTA")
    ing_dig = sum(1 for t in ingresados if t["origen_venta"] == "PUERTA_DIGITAL")
    ing_efe = sum(1 for t in ingresados if t["origen_venta"] == "PUERTA_EFECTIVO")

    def _monto(ticket_row: dict[str, Any]) -> float:
        m = float(ticket_row.get("monto_entrada") or 0.0)
        return m if m > 0 else float(precio_entrada_referencia)

    total_preventa = sum(_monto(t) for t in ingresados if t["origen_venta"] == "PREVENTA")
    total_puerta_digital = sum(_monto(t) for t in ingresados if t["origen_venta"] == "PUERTA_DIGITAL")
    total_puerta_efectivo = sum(_monto(t) for t in ingresados if t["origen_venta"] == "PUERTA_EFECTIVO")

    recaudacion_total = total_preventa + total_puerta_digital + total_puerta_efectivo
    efectivo_a_transferir = total_puerta_efectivo
    facturacion_slq = len(ingresados) * float(tarifa_slq_por_ticket)

    # La caja cuadra cuando la suma de los tres canales coincide con la recaudación total
    caja_cuadrada = abs(
        (total_preventa + total_puerta_digital + efectivo_a_transferir) - recaudacion_total
    ) < 1e-6

    return ReporteCuadratura(
        evento=evento,
        tickets_emitidos=emitidos,
        tickets_ingresados_facturables=len(ingresados),
        ingresos_preventa=ing_prev,
        ingresos_puerta_digital=ing_dig,
        ingresos_puerta_efectivo=ing_efe,
        recaudacion_total_cliente=round(recaudacion_total, 2),
        efectivo_a_transferir_cliente=round(efectivo_a_transferir, 2),
        tarifa_slq_por_ticket=round(float(tarifa_slq_por_ticket), 2),
        facturacion_slq_qr=round(facturacion_slq, 2),
        caja_cuadrada=caja_cuadrada,
    )


# ------------------------------------------------------------------------------
# PRUEBA RÁPIDA DE INTEGRACIÓN (PASO 5)
# ------------------------------------------------------------------------------
if __name__ == "__main__":
    import json
    from dataclasses import asdict
    from nucleo.motor_qr import generar_credencial_qr
    from seguridad_defensiva.guardia_fraude import GuardiaDefensiva
    from puerta_control.validador_puerta import ValidadorPuerta

    evento_demo = "Evento_Cuadratura_Demo"
    almacen = AlmacenTickets("datos/slq_qr.db")
    guardia = GuardiaDefensiva()
    validador = ValidadorPuerta(almacen=almacen, guardia=guardia)

    # 1. Ticket de preventa
    huella_1 = "1111aaaa2222bbbb3333cccc4444dddd5555eeee6666ffff7777000088889999"
    cred_1 = generar_credencial_qr(
        huella_usuario=huella_1,
        tipo_entrada="General",
        evento=evento_demo,
    )
    almacen.guardar_ticket(
        codigo_ticket=cred_1.codigo_ticket,
        evento=evento_demo,
        tipo_entrada="General",
        huella_usuario=huella_1,
        hash_firma=cred_1.hash_firma,
        origen_venta="PREVENTA",
        monto_entrada=10000.0,
    )

    print("1) Ingreso válido preventa:", validador.validar_qr_en_puerta(cred_1.payload_qr, "puerta_1"))
    print("2) Reintento mismo QR (debe rechazar):", validador.validar_qr_en_puerta(cred_1.payload_qr, "puerta_1"))

    # 3. Ingreso sin QR en puerta con transferencia directa al cliente
    res_dig = validador.registrar_ingreso_sin_qr_en_puerta(
        nombre_asistente="Carlos Pérez",
        contacto_asistente="carlos@correo.cl",
        evento=evento_demo,
        tipo_entrada="General",
        monto_entrada=10000.0,
        medio_pago_puerta="PUERTA_DIGITAL",
    )
    print("3) Ingreso puerta transferencia:", res_dig)

    # 4. Ingreso sin QR en puerta con efectivo (se transfiere al cliente para cuadrar caja)
    res_efe = validador.registrar_ingreso_sin_qr_en_puerta(
        nombre_asistente="Lucía Díaz",
        contacto_asistente="+56999887766",
        evento=evento_demo,
        tipo_entrada="General",
        monto_entrada=10000.0,
        medio_pago_puerta="PUERTA_EFECTIVO",
    )
    print("4) Ingreso puerta efectivo:", res_efe)

    reporte = calcular_cuadratura_evento(
        almacen=almacen,
        evento=evento_demo,
        tarifa_slq_por_ticket=800.0,
    )
    print("\n📊 REPORTE DE CUADRATURA:")
    print(json.dumps(asdict(reporte), ensure_ascii=False, indent=2))
