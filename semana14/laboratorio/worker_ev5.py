"""worker_ev5.py, worker asíncrono para operaciones de actualización de sensores."""
import os
import signal
import sys
import time

import dominio
from cola import conectar, declarar_cola, leer, log, nombre_cola

COLA = nombre_cola(os.environ.get("COLA", "operaciones_sensores"))
PREFETCH = int(os.environ.get("PREFETCH", "1"))

# Set de deduplicación en memoria para garantizar idempotencia / at-least-once
PROCESADOS = set()


def main():
    conexion = conectar()
    canal = conexion.channel()
    declarar_cola(canal, COLA)
    canal.basic_qos(prefetch_count=PREFETCH)

    def al_recibir(ch, metodo, propiedades, cuerpo):
        mensaje = leer(cuerpo)
        id_solicitud = mensaje.get("id_solicitud")
        op = str(mensaje.get("op", "")).upper()
        args = mensaje.get("args", [])
        marca = " (REENTREGADO)" if metodo.redelivered else ""

        log(f"<- mensaje recibido id_solicitud={id_solicitud} op={op}{marca}")

        # Deduplicación por id_solicitud (At-least-once safe)
        if id_solicitud in PROCESADOS:
            log(f"id_solicitud={id_solicitud} ya fue procesado anteriormente (duplicado). Se confirma y descarta.")
            ch.basic_ack(delivery_tag=metodo.delivery_tag)
            return

        if op == "ACTUALIZAR":
            sensor = args[0] if len(args) > 0 else None
            valor = args[1] if len(args) > 1 else None
            try:
                res = dominio.actualizar(sensor, valor)
                log(f"Éxito: sensor '{res['sensor']}' actualizado a '{res['valor']}'")
                PROCESADOS.add(id_solicitud)
            except Exception as e:
                log(f"Error procesando actualización: {e}")

        # Confirmación manual (ACK)
        ch.basic_ack(delivery_tag=metodo.delivery_tag)

    def detener(*_):
        log("SIGTERM recibido, cerrando worker...")
        try:
            canal.stop_consuming()
        except Exception:
            pass

    signal.signal(signal.SIGTERM, detener)
    canal.basic_consume(queue=COLA, on_message_callback=al_recibir, auto_ack=False)
    log(f"Worker listo esperando en cola '{COLA}' (ack manual activo)...")
    try:
        canal.start_consuming()
    finally:
        try:
            conexion.close()
        except Exception:
            pass
        sys.exit(0)


if __name__ == "__main__":
    main()