from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from interfaz import crear_app
from puerta_control.almacen_tickets import AlmacenTickets
from seguridad_defensiva.guardia_fraude import GuardiaDefensiva


def _cliente(tmp_path: Path) -> TestClient:
    almacen = AlmacenTickets(tmp_path / "tickets.db")
    guardia = GuardiaDefensiva(ruta_alertas=tmp_path / "alertas.jsonl")
    return TestClient(
        crear_app(
            almacen=almacen,
            guardia=guardia,
            carpeta_tickets=tmp_path / "qr",
            carpeta_auditoria=tmp_path / "auditoria",
        )
    )


def test_panel_emite_valida_lista_y_cuadra(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("SLQ_CLAVE_MAESTRA", "clave-prueba-no-produccion")
    cliente = _cliente(tmp_path)

    assert cliente.get("/").status_code == 200
    emitido = cliente.post(
        "/api/tickets",
        data={
            "nombre": "Ana Soto",
            "contacto": "ana@example.cl",
            "evento": "Evento Test",
            "tipo_entrada": "General",
            "monto_entrada": "10000",
        },
    )
    assert emitido.status_code == 200
    ticket = emitido.json()
    assert cliente.get(ticket["qr_url"]).headers["content-type"] == "image/png"

    validacion = cliente.post(
        "/api/puerta/validar",
        data={"payload_qr": ticket["payload_qr"], "puerta": "puerta_test"},
    )
    assert validacion.status_code == 200
    assert validacion.json()["autorizado"] is True
    duplicado = cliente.post(
        "/api/puerta/validar",
        data={"payload_qr": ticket["payload_qr"], "puerta": "puerta_test"},
    )
    assert duplicado.status_code == 200
    assert duplicado.json()["autorizado"] is False

    cierre = cliente.post(
        "/api/cuadratura",
        data={"evento": "Evento Test", "tarifa_slq_por_ticket": "800"},
    )
    assert cierre.status_code == 200
    assert cierre.json()["recaudacion_total_cliente"] == 10000
    assert cierre.json()["caja_cuadrada"] is True


def test_interfaz_importa_lista_emite_tickets_y_rechaza_evento_inseguro(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setenv("SLQ_CLAVE_MAESTRA", "clave-prueba-no-produccion")
    cliente = _cliente(tmp_path)
    csv = b"Nombre,Correo,Tipo Entrada\nAna Soto,ana@example.cl,General\n"

    respuesta = cliente.post(
        "/api/ingesta",
        data={"evento": "Festival Test", "monto_entrada": "5000"},
        files={"archivo": ("asistentes.csv", csv, "text/csv")},
    )
    assert respuesta.status_code == 200
    assert respuesta.json()["total_validos"] == 1
    assert len(respuesta.json()["tickets_generados"]) == 1

    inseguro = cliente.post(
        "/api/tickets",
        data={
            "nombre": "Ana Soto",
            "contacto": "ana@example.cl",
            "evento": "../fuera",
            "tipo_entrada": "General",
            "monto_entrada": "1000",
        },
    )
    assert inseguro.status_code == 422


def test_venta_en_puerta_y_control_antifraude(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("SLQ_CLAVE_MAESTRA", "clave-prueba-no-produccion")
    cliente = _cliente(tmp_path)

    venta = cliente.post(
        "/api/puerta/venta",
        data={
            "nombre_asistente": "José Pérez",
            "contacto_asistente": "+56912345678",
            "evento": "Feria Cultural",
            "tipo_entrada": "General",
            "monto_entrada": "12000",
            "medio_pago_puerta": "PUERTA_EFECTIVO",
        },
    )
    assert venta.status_code == 200
    assert venta.json()["autorizado"] is True
    assert cliente.get(venta.json()["qr_url"]).headers["content-type"] == "image/png"

    tickets = cliente.get("/api/tickets", params={"evento": "Feria Cultural"})
    assert len(tickets.json()["tickets"]) == 1
    assert tickets.json()["tickets"][0]["estado"] == "INGRESADO"

    honeytoken = cliente.post("/api/seguridad/honeytoken")
    assert honeytoken.status_code == 200
    assert honeytoken.json()["codigo_ticket"].startswith("SLQ-HONEY-")
    estado = cliente.get("/api/seguridad")
    assert estado.json()["honeytokens_activos"] == 1
