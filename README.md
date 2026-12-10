# SlQ_QR

Aplicación local para emitir y validar entradas QR, importar listas de asistentes,
registrar ventas en puerta y cuadrar los ingresos de un evento.

## Funciones

- **Emisión individual:** registra los datos básicos del asistente, genera un
  código de ticket único y muestra su imagen QR.
- **Importación de asistentes:** procesa archivos CSV, XLSX, XLS, ODS y DOCX
  (máximo 10 MB). Reconoce nombres habituales de columnas en español e inglés,
  omite duplicados y rechaza filas incompletas o con contactos inválidos. Emite
  tickets para los registros válidos.
- **Control de puerta:** acepta el contenido del QR pegado o leído por un escáner
  que funcione como teclado. Verifica la firma y el estado del ticket, y registra
  el primer ingreso. Un ticket ya utilizado se rechaza.
- **Venta presencial:** permite registrar una entrada vendida en puerta y
  marcarla como ingresada inmediatamente, distinguiendo pago digital y efectivo.
  Es un registro operativo; no procesa pagos ni confirma transferencias.
- **Tickets y resumen:** muestra actividad por evento y permite consultar o abrir
  los QR registrados.
- **Cuadratura:** resume los ingresos registrados, separando preventa, pago
  digital y efectivo, y calcula los importes según la tarifa configurada.
- **Controles antifraude:** aplica límites de consultas, bloqueos temporales por
  fallos y detección de códigos honeytoken. Registra alertas para revisión.

## Requisitos

- Python 3.12 (versión usada para probar el proyecto).
- Navegador web moderno.
- Para lectura física, un lector QR que escriba el contenido leído como teclado.

## Instalación

Abre una terminal en la carpeta del proyecto y crea un entorno virtual:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

En Windows, los comandos equivalentes son:

```powershell
py -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

### Configurar la clave de firma

Los tickets se firman con HMAC-SHA256 usando `SLQ_CLAVE_MAESTRA`. En Linux o
macOS, genera una clave aleatoria localmente con este comando **solo si todavía
no tienes un archivo `.env`**:

```bash
umask 077
.venv/bin/python -c 'from pathlib import Path; import secrets; p=Path(".env"); p.exists() or (p.write_text("SLQ_CLAVE_MAESTRA="+secrets.token_urlsafe(48)+"\n", encoding="utf-8"), p.chmod(0o600))'
```

En Windows, crea `.env` en la carpeta del proyecto y agrega una línea como:

```dotenv
SLQ_CLAVE_MAESTRA=pega-aqui-una-clave-aleatoria-larga
```

Usa una clave aleatoria larga y exclusiva para esta instalación. No la publiques,
no la envíes junto con los tickets y no la guardes en el repositorio. Perderla
impide verificar los tickets firmados con ella; reemplazarla invalida la
verificación de los tickets previos. Conserva una copia de respaldo segura.

## Iniciar y detener

Desde la carpeta del proyecto:

```bash
.venv/bin/python interfaz.py
```

En Windows:

```powershell
.venv\Scripts\python.exe interfaz.py
```

Abre <http://127.0.0.1:8000>. El indicador superior confirma si la clave está
configurada. Para detener el servidor, vuelve a la terminal y presiona `Ctrl+C`.

La aplicación escucha únicamente en `127.0.0.1`. **No cambies la dirección a
`0.0.0.0`, no la publiques en Internet y no la expongas a una red compartida.**
El panel no tiene inicio de sesión ni roles: cualquier persona que pueda usar el
navegador de esa máquina puede operar sus funciones.

## Guía de operación

### 1. Emitir una entrada individual

1. Abre la pestaña **Emitir ticket**.
2. Completa nombre, correo o teléfono, evento, tipo de entrada y precio.
3. Presiona **Generar ticket y QR**.
4. Guarda la imagen QR que aparece en el resultado y entrégala al asistente por
   un canal adecuado.

Usa siempre el mismo nombre de evento para las entradas de una misma actividad;
la cuadratura y los filtros se calculan por ese nombre.

### 2. Importar una lista

1. Prepara un archivo de hasta 10 MB en CSV, XLSX, XLS, ODS o DOCX.
2. Incluye columnas para nombre y contacto. Se reconocen variantes como
   `nombre`, `asistente`, `full_name`, `correo`, `email`, `telefono` o `celular`.
   Puede incluirse una columna de tipo de entrada.
3. En **Importar lista**, selecciona el archivo, define evento y precio, y pulsa
   **Procesar lista y emitir**.
4. Revisa el resumen de filas leídas, tickets emitidos, duplicados omitidos y
   filas rechazadas. Abre los enlaces de cada QR para guardar o distribuirlos.

El archivo original se procesa temporalmente y se elimina al terminar. Sin
embargo, el reporte de auditoría que queda en `registros_auditoria/` contiene
datos de las filas válidas y rechazadas, incluidos nombre y contacto. Trátalo
como información personal: limita el acceso, define cuánto tiempo conservarlo y
elimínalo de forma segura cuando ya no sea necesario.

### 3. Validar entradas en puerta

1. Conecta un lector QR configurado para escribir el contenido como teclado, o
   pega manualmente el contenido del QR en **Control de puerta**.
2. Escribe un identificador de puerta en el campo correspondiente. Mantén un
   identificador consistente por lector para que los límites de consultas se
   apliquen de forma coherente.
3. Pulsa **Validar e intentar ingreso** y comprueba el resultado antes de dejar
   pasar a la persona.

El primer escaneo válido cambia el estado del ticket a ingresado. Un segundo
escaneo se rechaza como reutilización. El identificador de puerta es una etiqueta
operativa, no una identidad autenticada; no lo consideres una prueba de quién
hizo la consulta.

### 4. Registrar una venta en puerta

En **Control de puerta**, completa los datos de la persona, el evento, el tipo de
entrada, el monto y el medio de pago. **Registrar venta e ingreso** crea un
ticket y registra su ingreso en el momento. Si se selecciona efectivo, el sistema
lo separa para la cuadratura; si se selecciona pago digital, lo registra como
pago directo al cliente. El equipo debe comprobar el pago por sus propios medios.

### 5. Consultar tickets y cuadrar caja

- En **Tickets**, filtra por evento y pulsa **Cargar tickets** para consultar
  código, estado, canal de venta, monto y QR.
- En **Cuadratura**, ingresa el evento, la tarifa del servicio por ingreso y el
  precio de referencia para tickets sin monto. Revisa los totales y confirma que
  correspondan con los comprobantes externos. La cuadratura usa los tickets
  registrados como `INGRESADO`; no sustituye una conciliación contable.

### 6. Revisar controles de seguridad

La pestaña **Seguridad** muestra el estado de la guardia durante la ejecución,
permite actualizarlo, crear un honeytoken y consultar las alertas recientes.
Los valores predeterminados son un máximo de 15 consultas por origen en 10
segundos, bloqueo tras 4 fallos y 120 segundos de bloqueo. Son límites básicos,
no una garantía contra ataques ni una configuración adaptable desde el panel.

Un honeytoken es un código señuelo para detectar consultas sospechosas: no lo
uses como entrada real ni lo compartas con asistentes. Revisa las alertas como
parte de la operación; la aplicación no ofrece un sistema externo de monitoreo.

## Seguridad, datos y límites conocidos

- El QR contiene datos legibles. **HMAC-SHA256 firma; no cifra.** La firma ayuda
  a detectar modificaciones, pero no oculta el contenido del QR. Una IA puede
  decodificarlo o automatizar intentos, pero no puede producir una firma válida
  sin la clave maestra, salvo que la clave o el sistema hayan sido comprometidos.
- Protege `.env`, `datos/slq_qr.db`, `tickets_generados/` y
  `registros_auditoria/`. La base guarda los datos operativos de tickets y las
  huellas necesarias para verificarlos. No incluyas estas carpetas ni copias de
  seguridad con datos reales en repositorios públicos o canales no confiables.
- Los bloqueos y honeytokens activos se mantienen en memoria y se pierden al
  reiniciar el proceso. Las alertas sí se escriben en disco. Si se ejecutan
  varias instancias, no comparten el estado defensivo.
- El panel no autentica operadores ni lectores. El uso previsto es una
  instalación local, en un equipo confiable y bajo supervisión del organizador.
- Para eventos grandes, varias puertas, acceso por red o datos de mayor riesgo,
  añade antes de desplegar controles como autenticación de operadores y
  dispositivos, persistencia compartida de bloqueos, gestión y rotación de
  claves, permisos y retención de datos, copias de seguridad protegidas y
  monitoreo centralizado.

La defensa actual ofrece una base práctica para operaciones normales y
controladas. Su diseño modular permite fortalecer esos controles conforme
crezcan el evento y sus requisitos, sin interpretar la protección actual como
una garantía absoluta.

## Datos locales y pruebas

Por defecto, la base SQLite se crea en `datos/slq_qr.db`; las imágenes se guardan
en `tickets_generados/` y los reportes y alertas en `registros_auditoria/`.
Estas carpetas y `.env` están excluidas de Git por `.gitignore`. Haz respaldos
periódicos en almacenamiento privado y prueba que puedas restaurarlos.

Para ejecutar las pruebas:

```bash
.venv/bin/python -m pytest -q
```
