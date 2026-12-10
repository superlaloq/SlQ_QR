"""
PRUEBAS DE FATIGA, DUPLICADOS, FIRMAS FALSAS Y DEFENSA — SlQ_QR
==================================================================
¿Qué hace este archivo?
Comprueba con pruebas automáticas que el sistema:
- Rechaza códigos QR repetidos (evita doble ingreso).
- Rechaza firmas alteradas y activa contención defensiva.
- Detecta honeytokens (señuelos) y ráfagas de escaneo anormales.
- Soporta lotes de prueba manteniendo la cuadratura de caja exacta.

¿Cómo se ejecuta?
    pytest -v
"""

from __future__ import annotations

import hashlib
import time
from pathlib import Path

from cuadratura_caja.cuadrador import calcular_cuadratura_evento
from nucleo.motor_qr import generar_credencial_qr
from puerta_control.almacen_tickets import AlmacenTickets
from puerta_control.validador_puerta import ValidadorPuerta
from seguridad_defensiva.guardia_fraude import GuardiaDefensiva


def _entorno_aislado(
    tmp_path: Path,
    ventana_segundos: int = 5,
    max_consultas_ventana: int = 8,
) -> tuple[AlmacenTickets, GuardiaDefensiva, ValidadorPuerta]:
    almacen = AlmacenTickets(ruta_bd=tmp_path / "prueba_slq.db")
    guardia = GuardiaDefensiva(
        ventana_segundos=ventana_segundos,
        max_consultas_ventana=max_consultas_ventana,
        max_fallos_para_bloqueo=3,
        duracion_bloqueo_segundos=30,
        ruta_alertas=tmp_path / "alertas_prueba.jsonl",
    )
    validador = ValidadorPuerta(almacen=almacen, guardia=guardia)
    return almacen, guardia, validador


def test_qr_duplicado_rechazado(tmp_path: Path) -> None:
    """El primer escaneo ingresa; el segundo intento con el mismo QR es rechazado."""
    almacen, _, validador = _entorno_aislado(tmp_path)
    evento = "Evento_Duplicado"
    huella = hashlib.sha256(b"ana|ana@correo.cl|general").hexdigest()

    cred = generar_credencial_qr(
        huella_usuario=huella,
        tipo_entrada="General",
        evento=evento,
        carpeta_salida=tmp_path / "qr_out",
    )
    almacen.guardar_ticket(
        codigo_ticket=cred.codigo_ticket,
        evento=evento,
        tipo_entrada="General",
        huella_usuario=huella,
        hash_firma=cred.hash_firma,
        origen_venta="PREVENTA",
        monto_entrada=10000.0,
    )

    r1 = validador.validar_qr_en_puerta(cred.payload_qr, "puerta_1")
    r2 = validador.validar_qr_en_puerta(cred.payload_qr, "puerta_2")

    assert r1.autorizado is True
    assert r2.autorizado is False


def test_firma_alterada_y_bloqueo(tmp_path: Path) -> None:
    """Alterar un dato del QR invalida la firma y activa contención tras 3 fallos."""
    almacen, guardia, validador = _entorno_aislado(tmp_path)
    evento = "Evento_Firma"
    huella = hashlib.sha256(b"luis|luis@correo.cl|general").hexdigest()

    cred = generar_credencial_qr(
        huella_usuario=huella,
        tipo_entrada="General",
        evento=evento,
        carpeta_salida=tmp_path / "qr_out",
    )
    almacen.guardar_ticket(
        codigo_ticket=cred.codigo_ticket,
        evento=evento,
        tipo_entrada="General",
        huella_usuario=huella,
        hash_firma=cred.hash_firma,
    )

    payload_alterado = cred.payload_qr.replace('"General"', '"VIP"')
    for _ in range(3):
        res = validador.validar_qr_en_puerta(payload_alterado, "lector_sospechoso")
        assert res.autorizado is False

    assert "lector_sospechoso" in guardia.resumen_estado()["origenes_bloqueados_ahora"]


def test_honeytoken_y_rafaga(tmp_path: Path) -> None:
    """Un honeytoken o una ráfaga rápida de consultas activa el bloqueo preventivo."""
    _, guardia, validador = _entorno_aislado(tmp_path)

    senuelo = guardia.registrar_honeytoken()
    r_honey = validador.validar_qr_en_puerta(
        f'{{"v":1,"id":"{senuelo}","ev":"Test","tp":"VIP","h":"0000"}}',
        "puerta_sur",
    )
    assert r_honey.autorizado is False
    assert r_honey.estado_final == "BLOQUEADO"

    estados = []
    for i in range(10):
        r = validador.validar_qr_en_puerta(
            f'{{"v":1,"id":"SLQ-FALTA-{i}","ev":"Test","tp":"General","h":"9999"}}',
            "lector_rafaga",
        )
        estados.append(r.estado_final)

    assert "BLOQUEADO" in estados


def test_fatiga_y_cuadratura_caja(tmp_path: Path) -> None:
    """Emite y valida 200 tickets + ingresos en puerta y verifica cuadratura exacta."""
    # Usamos un límite de ráfaga amplio (500 en 5s) para probar carga/fatiga de 200 tickets
    almacen, _, validador = _entorno_aislado(
        tmp_path,
        ventana_segundos=5,
        max_consultas_ventana=500,
    )
    evento = "Festival_Fatiga"
    precio = 10000.0
    tarifa = 800.0
    n_prev = 200

    t0 = time.perf_counter()
    for i in range(n_prev):
        huella = hashlib.sha256(f"user_{i}@correo.cl|{i}".encode("utf-8")).hexdigest()
        cred = generar_credencial_qr(
            huella_usuario=huella,
            tipo_entrada="General",
            evento=evento,
            carpeta_salida=tmp_path / "qr_lote",
        )
        almacen.guardar_ticket(
            codigo_ticket=cred.codigo_ticket,
            evento=evento,
            tipo_entrada="General",
            huella_usuario=huella,
            hash_firma=cred.hash_firma,
            origen_venta="PREVENTA",
            monto_entrada=precio,
        )
        assert validador.validar_qr_en_puerta(cred.payload_qr, "puerta_1").autorizado is True

    for j in range(10):
        validador.registrar_ingreso_sin_qr_en_puerta(
            nombre_asistente=f"Dig {j}",
            contacto_asistente=f"d{j}@correo.cl",
            evento=evento,
            tipo_entrada="General",
            monto_entrada=precio,
            medio_pago_puerta="PUERTA_DIGITAL",
        )

    for k in range(5):
        validador.registrar_ingreso_sin_qr_en_puerta(
            nombre_asistente=f"Efe {k}",
            contacto_asistente=f"+569000000{k}",
            evento=evento,
            tipo_entrada="General",
            monto_entrada=precio,
            medio_pago_puerta="PUERTA_EFECTIVO",
        )

    duracion = time.perf_counter() - t0
    total_ing = n_prev + 10 + 5  # 215

    rep = calcular_cuadratura_evento(almacen=almacen, evento=evento, tarifa_slq_por_ticket=tarifa)
    assert rep.tickets_ingresados_facturables == total_ing
    assert rep.recaudacion_total_cliente == total_ing * precio
    assert rep.efectivo_a_transferir_cliente == 5 * precio
    assert rep.facturacion_slq_qr == total_ing * tarifa
    assert rep.caja_cuadrada is True
    assert duracion < 180.0
