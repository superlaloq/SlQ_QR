"""
MÓDULO DE DEFENSA TEMPRANA, DETECCIÓN DE ABUSOS Y HONEYTOKENS — SlQ_QR
=========================================================================
¿Qué hace este archivo?
Vigila los intentos de validación o consulta de tickets para detectar a tiempo
comportamientos sospechosos: ráfagas de escaneo anormales, firmas alteradas
repetidas o el uso de "honeytokens" (códigos trampa colocados como señuelo).

¿Por qué lo diseñamos así?
Siguiendo nuestra filosofía de Software Libre y respeto al usuario:
1. Protegemos los datos y la disponibilidad del servicio sin perjudicar a
   asistentes legítimos.
2. Si alguien intenta adivinar códigos, reutilizar entradas o tocar un
   señuelo, el sistema reacciona de inmediato con contención y registro claro.
3. Todo queda asentado en un historial de auditoría para análisis transparente.
"""

from __future__ import annotations

import datetime as dt
import json
import secrets
from collections import defaultdict, deque
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass
class DecisionDefensa:
    permitido: bool
    nivel_alerta: str  # "NORMAL", "SOSPECHOSO", "BLOQUEADO"
    motivo: str
    accion_tomada: str


class GuardiaDefensiva:
    """
    Motor de defensa activa interna para proteger la validación de tickets.
    """

    def __init__(
        self,
        ventana_segundos: int = 10,
        max_consultas_ventana: int = 15,
        max_fallos_para_bloqueo: int = 4,
        duracion_bloqueo_segundos: int = 120,
        ruta_alertas: str | Path = "registros_auditoria/alertas_seguridad.jsonl",
    ) -> None:
        self.ventana_segundos = ventana_segundos
        self.max_consultas_ventana = max_consultas_ventana
        self.max_fallos_para_bloqueo = max_fallos_para_bloqueo
        self.duracion_bloqueo_segundos = duracion_bloqueo_segundos
        self.ruta_alertas = Path(ruta_alertas)
        self.ruta_alertas.parent.mkdir(parents=True, exist_ok=True)

        # Historial reciente de marcas de tiempo por origen (ej: "puerta_1" o "192.168.1.50")
        self._historial_origen: dict[str, deque[float]] = defaultdict(deque)
        # Contador de intentos inválidos o fraudulentos por origen
        self._fallos_origen: dict[str, int] = defaultdict(int)
        # Orígenes bloqueados temporalmente hasta una fecha/hora específica
        self._bloqueados_hasta: dict[str, float] = {}
        # Conjunto de códigos honeytoken activos (señuelos que nunca deben validarse)
        self._honeytokens: set[str] = set()

    def _ahora_ts(self) -> float:
        return dt.datetime.now(dt.timezone.utc).timestamp()

    def registrar_honeytoken(self, prefijo: str = "SLQ-HONEY") -> str:
        """
        Crea y registra un ticket señuelo (honeytoken).
        Ningún usuario legítimo posee este código; si aparece en puerta,
        es señal inequívoca de sondaje, clonación o intento de intrusión.
        """
        codigo_senuelo = f"{prefijo}-{secrets.token_hex(5).upper()}"
        self._honeytokens.add(codigo_senuelo)
        self._registrar_evento(
            nivel="INFO",
            origen="sistema",
            codigo_ticket=codigo_senuelo,
            detalle="Honeytoken registrado como señuelo defensivo.",
            accion="VIGILANCIA_ACTIVA",
        )
        return codigo_senuelo

    def es_honeytoken(self, codigo_ticket: str) -> bool:
        """Indica si el código consultado corresponde a un señuelo registrado."""
        return codigo_ticket.strip() in self._honeytokens

    def _registrar_evento(
        self,
        nivel: str,
        origen: str,
        codigo_ticket: str,
        detalle: str,
        accion: str,
    ) -> None:
        """Guarda un registro de seguridad fácil de auditar en formato JSONL."""
        evento = {
            "timestamp_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
            "nivel": nivel,
            "origen": origen,
            "codigo_ticket": codigo_ticket,
            "detalle": detalle,
            "accion": accion,
        }
        with open(self.ruta_alertas, "a", encoding="utf-8") as archivo:
            archivo.write(json.dumps(evento, ensure_ascii=False) + "\n")

    def evaluar_acceso(self, origen: str, codigo_ticket: str) -> DecisionDefensa:
        """
        Evalúa si un origen puede realizar una consulta/validación en este instante.
        """
        ahora = self._ahora_ts()
        origen_limpio = origen.strip() or "origen_desconocido"
        codigo_limpio = codigo_ticket.strip()

        # 1. Revisamos si el origen ya está en cuarentena/bloqueo temporal
        fin_bloqueo = self._bloqueados_hasta.get(origen_limpio, 0.0)
        if ahora < fin_bloqueo:
            restante = int(fin_bloqueo - ahora) + 1
            return DecisionDefensa(
                permitido=False,
                nivel_alerta="BLOQUEADO",
                motivo=f"Origen en contención preventiva por actividad anómala ({restante}s restantes).",
                accion_tomada="BLOQUEO_TEMPORAL_ACTIVO",
            )

        # 2. Revisamos si el código consultado es un honeytoken (señuelo)
        if self.es_honeytoken(codigo_limpio):
            self._fallos_origen[origen_limpio] += self.max_fallos_para_bloqueo
            self._bloqueados_hasta[origen_limpio] = ahora + self.duracion_bloqueo_segundos
            self._registrar_evento(
                nivel="CRITICO",
                origen=origen_limpio,
                codigo_ticket=codigo_limpio,
                detalle="Intento de uso o escaneo de un honeytoken señuelo.",
                accion="CUARENTENA_INMEDIATA_Y_ALERTA",
            )
            return DecisionDefensa(
                permitido=False,
                nivel_alerta="BLOQUEADO",
                motivo="Código señuelo activado: intento sospechoso detectado.",
                accion_tomada="CUARENTENA_INMEDIATA_Y_ALERTA",
            )

        # 3. Control de ráfaga (anti-fuerza bruta / saturación)
        cola = self._historial_origen[origen_limpio]
        while cola and (ahora - cola[0]) > self.ventana_segundos:
            cola.popleft()
        cola.append(ahora)

        if len(cola) > self.max_consultas_ventana:
            self._bloqueados_hasta[origen_limpio] = ahora + self.duracion_bloqueo_segundos
            self._registrar_evento(
                nivel="ALTO",
                origen=origen_limpio,
                codigo_ticket=codigo_limpio,
                detalle=(
                    f"Ráfaga anormal: {len(cola)} consultas en {self.ventana_segundos}s "
                    f"(límite: {self.max_consultas_ventana})."
                ),
                accion="BLOQUEO_POR_RAFAGA",
            )
            return DecisionDefensa(
                permitido=False,
                nivel_alerta="BLOQUEADO",
                motivo="Exceso de consultas en muy poco tiempo (posible escaneo automatizado).",
                accion_tomada="BLOQUEO_POR_RAFAGA",
            )

        return DecisionDefensa(
            permitido=True,
            nivel_alerta="NORMAL",
            motivo="Origen dentro de parámetros normales.",
            accion_tomada="PERMITIR_VALIDACION",
        )

    def registrar_resultado_validacion(
        self,
        origen: str,
        codigo_ticket: str,
        firma_valida: bool,
        motivo_resultado: str,
    ) -> DecisionDefensa:
        """
        Actualiza el estado defensivo luego de verificar el hash/estado del ticket.
        Si se acumulan fallos (firmas falsas o códigos inexistentes), activa contención.
        """
        ahora = self._ahora_ts()
        origen_limpio = origen.strip() or "origen_desconocido"
        codigo_limpio = codigo_ticket.strip()

        if firma_valida:
            return DecisionDefensa(
                permitido=True,
                nivel_alerta="NORMAL",
                motivo=motivo_resultado,
                accion_tomada="REGISTRAR_INGRESO",
            )

        # Incrementamos contador de fallos para este origen
        self._fallos_origen[origen_limpio] += 1
        fallos = self._fallos_origen[origen_limpio]

        if fallos >= self.max_fallos_para_bloqueo:
            self._bloqueados_hasta[origen_limpio] = ahora + self.duracion_bloqueo_segundos
            self._registrar_evento(
                nivel="ALTO",
                origen=origen_limpio,
                codigo_ticket=codigo_limpio,
                detalle=f"Se alcanzaron {fallos} fallos de validación ({motivo_resultado}).",
                accion="BLOQUEO_POR_FALLOS_REPETIDOS",
            )
            return DecisionDefensa(
                permitido=False,
                nivel_alerta="BLOQUEADO",
                motivo="Demasiados intentos inválidos consecutivos; origen bloqueado temporalmente.",
                accion_tomada="BLOQUEO_POR_FALLOS_REPETIDOS",
            )

        self._registrar_evento(
            nivel="MEDIO",
            origen=origen_limpio,
            codigo_ticket=codigo_limpio,
            detalle=f"Intento inválido #{fallos} ({motivo_resultado}).",
            accion="ADVERTENCIA_Y_REGISTRO",
        )
        return DecisionDefensa(
            permitido=False,
            nivel_alerta="SOSPECHOSO",
            motivo=motivo_resultado,
            accion_tomada="ADVERTENCIA_Y_REGISTRO",
        )

    def resumen_estado(self) -> dict[str, Any]:
        """Devuelve un resumen rápido del estado defensivo actual."""
        ahora = self._ahora_ts()
        activos = [k for k, v in self._bloqueados_hasta.items() if v > ahora]
        return {
            "honeytokens_activos": len(self._honeytokens),
            "origenes_bloqueados_ahora": activos,
            "total_fallos_acumulados_por_origen": dict(self._fallos_origen),
            "archivo_alertas": str(self.ruta_alertas),
        }


# ------------------------------------------------------------------------------
# PRUEBA RÁPIDA DESDE TERMINAL
# ------------------------------------------------------------------------------
if __name__ == "__main__":
    guardia = GuardiaDefensiva(
        ventana_segundos=10,
        max_consultas_ventana=5,
        max_fallos_para_bloqueo=3,
        duracion_bloqueo_segundos=60,
    )

    trampa = guardia.registrar_honeytoken()
    print("✔ Honeytoken creado:", trampa)

    # 1. Consulta normal
    d1 = guardia.evaluar_acceso("puerta_norte", "SLQ-A1B2C3D4E5F6")
    print("✔ Acceso normal:", d1)

    # 2. Fallos repetidos de firma
    for i in range(3):
        d_fallo = guardia.registrar_resultado_validacion(
            origen="lector_sospechoso_1",
            codigo_ticket=f"SLQ-FALSO-{i}",
            firma_valida=False,
            motivo_resultado="Firma/hash inválida",
        )
        print(f"  Intento inválido #{i + 1}:", d_fallo)

    # 3. Intento sobre honeytoken desde otro origen
    d_honey_prev = guardia.evaluar_acceso("lector_externo_2", trampa)
    print("✖ Uso de honeytoken:", d_honey_prev)

    print("📋 Resumen defensivo:", guardia.resumen_estado())
