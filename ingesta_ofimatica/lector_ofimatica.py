"""
MÓDULO DE INGESTA OFIMÁTICA — SlQ_QR
=====================================
¿Qué hace este archivo?
Recibe los archivos que envía el cliente o la productora (Excel, CSV, LibreOffice Calc
o Word) con los datos de los primeros usuarios y los convierte en una lista limpia,
verificada y segura para emitir tickets con Hash y QR.

¿Por qué está escrito así?
Siguiendo nuestra filosofía de Software Libre y respeto al usuario:
1. Cada bloque explica en español sencillo qué ocurre y por qué.
2. Protegemos los datos desde el primer segundo: limpiamos basura, evitamos duplicados
   y apartamos los registros dudosos sin detener el trabajo del resto.
3. Dejamos rastro de auditoría para que siempre haya trazabilidad.
"""

from __future__ import annotations

import csv
import datetime as dt
import hashlib
import json
import re
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Any

import docx
import pandas as pd


# ------------------------------------------------------------------------------
# 1. ESTRUCTURA DE UN USUARIO NORMALIZADO
# ------------------------------------------------------------------------------
# Aquí definimos qué datos mínimos y limpios necesitamos de cada persona que
# recibirá un ticket. Evitamos guardar información innecesaria.
@dataclass
class RegistroUsuarioLimpio:
    fila_origen: int
    nombre: str
    contacto: str
    tipo_entrada: str
    huella_registro: str


@dataclass
class ResultadoIngesta:
    archivo_origen: str
    total_leidos: int
    validos: list[RegistroUsuarioLimpio]
    rechazados: list[dict[str, Any]]
    duplicados_omitidos: int


# ------------------------------------------------------------------------------
# 2. SINÓNIMOS DE COLUMNAS PARA ENTENDER CUALQUIER PLANILLA
# ------------------------------------------------------------------------------
# Los clientes suelen nombrar igual a cosas distintas o distinto a cosas iguales.
# Este diccionario traduce variantes comunes a un estándar único del sistema.
MAPA_COLUMNAS: dict[str, list[str]] = {
    "nombre": [
        "nombre", "nombres", "nombre_completo", "full_name", "cliente",
        "asistente", "portador", "usuario", "persona"
    ],
    "contacto": [
        "contacto", "correo", "email", "e-mail", "mail", "telefono",
        "teléfono", "celular", "whatsapp", "fono", "movil", "móvil"
    ],
    "tipo_entrada": [
        "tipo_entrada", "tipo", "entrada", "ticket", "categoria", "categoría",
        "sector", "acceso", "pase", "modalidad"
    ],
}


def _normalizar_texto_cabecera(texto: str) -> str:
    """Limpia el nombre de una columna (minúsculas, sin tildes ni símbolos raros)."""
    texto = str(texto).strip().lower()
    reemplazos = {
        "á": "a", "é": "e", "í": "i", "ó": "o", "ú": "u", "ñ": "n"
    }
    for origen, destino in reemplazos.items():
        texto = texto.replace(origen, destino)
    texto = re.sub(r"[^a-z0-9]+", "_", texto).strip("_")
    return texto


def _detectar_columna(columnas_disponibles: list[str], campo_objetivo: str) -> str | None:
    """Busca en la planilla la columna que corresponde al campo que necesitamos."""
    candidatos = MAPA_COLUMNAS.get(campo_objetivo, [])
    for col in columnas_disponibles:
        if col in candidatos:
            return col
    return None


def _limpiar_contacto(valor: Any) -> str:
    """
    Limpia un correo o teléfono:
    - Quita espacios accidentales.
    - Pasa correos a minúsculas.
    - Deja teléfonos con dígitos y '+' si aplica.
    """
    if valor is None:
        return ""
    texto = str(valor).strip()
    if texto.lower() in ("nan", "none", "null", ""):
        return ""
    if "@" in texto:
        return texto.lower()
    # Si parece teléfono, conservamos '+' inicial y dígitos
    solo_digitos = re.sub(r"[^\d+]", "", texto)
    return solo_digitos if len(re.sub(r"\D", "", solo_digitos)) >= 7 else ""


def _es_contacto_valido(contacto: str) -> bool:
    """Verifica de forma clara si el contacto es un correo básico o un teléfono válido."""
    if not contacto:
        return False
    es_email = bool(re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]{2,}$", contacto))
    digitos = re.sub(r"\D", "", contacto)
    es_telefono = len(digitos) >= 7 and len(digitos) <= 15
    return es_email or es_telefono


def _calcular_huella_registro(nombre: str, contacto: str, tipo_entrada: str) -> str:
    """
    Genera una huella SHA-256 del registro normalizado para detectar duplicados
    sin exponer datos en claro en comparaciones rápidas.
    """
    base = f"{nombre.strip().lower()}|{contacto.strip().lower()}|{tipo_entrada.strip().lower()}"
    return hashlib.sha256(base.encode("utf-8")).hexdigest()


# ------------------------------------------------------------------------------
# 3. LECTORES POR TIPO DE ARCHIVO DE OFIMÁTICA
# ------------------------------------------------------------------------------
def _leer_tabla_dataframe(ruta: Path) -> pd.DataFrame:
    """Lee archivos tabulares: CSV, Excel (.xlsx/.xls) u OpenDocument (.ods)."""
    extension = ruta.suffix.lower()
    if extension == ".csv":
        # Probamos utf-8 y caemos a latin-1 por si viene desde Excel antiguo en español
        try:
            return pd.read_csv(ruta, encoding="utf-8")
        except UnicodeDecodeError:
            return pd.read_csv(ruta, encoding="latin-1")
    if extension in (".xlsx", ".xls"):
        return pd.read_excel(ruta)
    if extension == ".ods":
        return pd.read_excel(ruta, engine="odf")
    raise ValueError(f"Formato tabular no soportado: {extension}")


def _leer_docx_como_dataframe(ruta: Path) -> pd.DataFrame:
    """
    Lee un documento de Word (.docx):
    - Si tiene tablas, toma la primera tabla como filas y columnas.
    - Si tiene párrafos separados por ';', '|' o ',', intenta interpretarlos.
    """
    doc = docx.Document(str(ruta))

    # Caso 1: Documento con tabla
    if doc.tables:
        tabla = doc.tables[0]
        filas = [[celda.text.strip() for celda in fila.cells] for fila in tabla.rows]
        if len(filas) >= 2:
            cabecera = filas[0]
            cuerpo = filas[1:]
            return pd.DataFrame(cuerpo, columns=cabecera)

    # Caso 2: Párrafos de texto estructurado (ej: "Juan Perez; juan@correo.cl; General")
    registros: list[dict[str, str]] = []
    for idx, parrafo in enumerate(doc.paragraphs, start=1):
        linea = parrafo.text.strip()
        if not linea:
            continue
        separador = ";" if ";" in linea else ("|" if "|" in linea else ",")
        partes = [p.strip() for p in linea.split(separador)]
        if len(partes) >= 2:
            registros.append({
                "nombre": partes[0],
                "contacto": partes[1],
                "tipo_entrada": partes[2] if len(partes) >= 3 else "General",
                "fila_texto": idx,
            })

    if registros:
        return pd.DataFrame(registros)

    raise ValueError("El archivo .docx no contiene tablas ni líneas estructuradas legibles.")


# ------------------------------------------------------------------------------
# 4. FUNCIÓN PRINCIPAL DE INGESTA Y DEFENSA DE DATOS
# ------------------------------------------------------------------------------
def procesar_archivo_ofimatica(
    ruta_archivo: str | Path,
    carpeta_auditoria: str | Path = "registros_auditoria",
) -> ResultadoIngesta:
    """
    Procesa un archivo de ofimática de punta a punta:
    1. Detecta el formato y carga los datos.
    2. Normaliza cabeceras y limpia cada fila.
    3. Rechaza filas incompletas o con contacto inválido (sin detener el lote).
    4. Evita emitir dos tickets idénticos para la misma persona/registro.
    5. Guarda un reporte de auditoría en JSON.
    """
    ruta = Path(ruta_archivo)
    if not ruta.exists():
        raise FileNotFoundError(f"No se encontró el archivo de entrada: {ruta}")

    extension = ruta.suffix.lower()
    if extension == ".docx":
        df = _leer_docx_como_dataframe(ruta)
    elif extension in (".csv", ".xlsx", ".xls", ".ods"):
        df = _leer_tabla_dataframe(ruta)
    else:
        raise ValueError(
            f"Extensión '{extension}' no permitida. Use .csv, .xlsx, .xls, .ods o .docx"
        )

    # Normalizamos los nombres de las columnas
    df.columns = [_normalizar_texto_cabecera(c) for c in df.columns]
    columnas = list(df.columns)

    col_nombre = _detectar_columna(columnas, "nombre")
    col_contacto = _detectar_columna(columnas, "contacto")
    col_tipo = _detectar_columna(columnas, "tipo_entrada")

    if not col_nombre or not col_contacto:
        raise ValueError(
            f"Faltan columnas obligatorias. Se detectaron: {columnas}. "
            "Se requiere al menos una columna de nombre y otra de contacto (correo o teléfono)."
        )

    validos: list[RegistroUsuarioLimpio] = []
    rechazados: list[dict[str, Any]] = []
    huellas_vistas: set[str] = set()
    duplicados_omitidos = 0

    for indice, fila in df.iterrows():
        numero_fila = int(indice) + 2  # +2 considerando fila de encabezado (base 1)

        nombre_raw = "" if pd.isna(fila.get(col_nombre)) else str(fila.get(col_nombre)).strip()
        nombre = re.sub(r"\s+", " ", nombre_raw)

        contacto = _limpiar_contacto(fila.get(col_contacto))

        tipo_raw = "General"
        if col_tipo and not pd.isna(fila.get(col_tipo)):
            tipo_limpio = re.sub(r"\s+", " ", str(fila.get(col_tipo)).strip())
            if tipo_limpio:
                tipo_raw = tipo_limpio

        # Regla 1: Nombre mínimo de 2 caracteres
        if len(nombre) < 2:
            rechazados.append({
                "fila": numero_fila,
                "motivo": "Nombre faltante o demasiado corto",
                "datos_recibidos": {"nombre": nombre_raw, "contacto": contacto},
            })
            continue

        # Regla 2: Contacto válido (correo o teléfono)
        if not _es_contacto_valido(contacto):
            rechazados.append({
                "fila": numero_fila,
                "motivo": "Contacto inválido (se requiere correo o teléfono válido)",
                "datos_recibidos": {"nombre": nombre, "contacto": str(fila.get(col_contacto))},
            })
            continue

        huella = _calcular_huella_registro(nombre, contacto, tipo_raw)

        # Regla 3: Prevención de duplicados dentro del mismo lote
        if huella in huellas_vistas:
            duplicados_omitidos += 1
            continue

        huellas_vistas.add(huella)
        validos.append(
            RegistroUsuarioLimpio(
                fila_origen=numero_fila,
                nombre=nombre,
                contacto=contacto,
                tipo_entrada=tipo_raw,
                huella_registro=huella,
            )
        )

    resultado = ResultadoIngesta(
        archivo_origen=str(ruta),
        total_leidos=len(df),
        validos=validos,
        rechazados=rechazados,
        duplicados_omitidos=duplicados_omitidos,
    )

    # Guardamos registro de auditoría transparente
    carpeta_aud = Path(carpeta_auditoria)
    carpeta_aud.mkdir(parents=True, exist_ok=True)
    marca_tiempo = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    archivo_auditoria = carpeta_aud / f"ingesta_{ruta.stem}_{marca_tiempo}.json"

    resumen_json = {
        "timestamp": dt.datetime.now().isoformat(),
        "archivo_origen": resultado.archivo_origen,
        "total_leidos": resultado.total_leidos,
        "total_validos": len(resultado.validos),
        "total_rechazados": len(resultado.rechazados),
        "duplicados_omitidos": resultado.duplicados_omitidos,
        "rechazados": resultado.rechazados,
        "validos": [asdict(v) for v in resultado.validos],
    }
    archivo_auditoria.write_text(
        json.dumps(resumen_json, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    return resultado


# ------------------------------------------------------------------------------
# 5. PRUEBA RÁPIDA DESDE TERMINAL
# ------------------------------------------------------------------------------
if __name__ == "__main__":
    ejemplo_csv = Path("datos/entrada_cliente/ejemplo_usuarios.csv")
    ejemplo_csv.parent.mkdir(parents=True, exist_ok=True)

    with open(ejemplo_csv, "w", newline="", encoding="utf-8") as f:
        escritor = csv.writer(f)
        escritor.writerow(["Nombre Completo", "Correo", "Tipo Entrada"])
        escritor.writerow(["Ana María Soto", "ANA.SOTO@correo.cl", "General"])
        escritor.writerow(["Ana María Soto", "ana.soto@correo.cl", "General"])  # Duplicado
        escritor.writerow(["Pedro Rojas", "+56 9 8123 4567", "VIP"])
        escritor.writerow(["Sin Datos", "correo_malo", "General"])  # Inválido

    res = procesar_archivo_ofimatica(ejemplo_csv)
    print(f"Archivo: {res.archivo_origen}")
    print(f"Leídos: {res.total_leidos} | Válidos: {len(res.validos)} | Duplicados: {res.duplicados_omitidos} | Rechazados: {len(res.rechazados)}")
    for u in res.validos:
        print("  ✔ Válido:", u)
    for r in res.rechazados:
        print("  ✖ Rechazado:", r)
