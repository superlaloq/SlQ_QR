# SlQ_QR

## Panel web local

El panel reúne las operaciones existentes del sistema: emisión de tickets,
importación de asistentes, validación en puerta, ventas presenciales,
cuadratura, listado de tickets y controles antifraude.

1. Instala las dependencias del proyecto en el entorno virtual:

   ```bash
   .venv/bin/pip install -r requirements.txt
   ```

2. Comprueba que `.env` tenga configurada `SLQ_CLAVE_MAESTRA`. No compartas ese
   archivo ni publiques su contenido.

3. Desde la carpeta del proyecto, inicia la interfaz:

   ```bash
   .venv/bin/python interfaz.py
   ```

4. Abre <http://127.0.0.1:8000> en el navegador.

El servidor escucha solo en `127.0.0.1`. No lo cambies a `0.0.0.0` ni lo
expongas a Internet o a una red compartida: el panel puede emitir y validar
entradas y consultar información operativa.

La importación admite CSV, XLSX, XLS, ODS y DOCX, con un tamaño máximo de 10 MB.
El archivo subido se elimina al terminar el procesamiento; se conserva el
reporte de auditoría y los tickets emitidos.
