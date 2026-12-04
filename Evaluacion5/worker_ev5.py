"""worker_ev5.py, worker asíncrono para operaciones de actualización de sensores."""
import os
import signal
import sys
import time

from cola import conectar, declarar_cola, leer, log, nombre_cola
import dominio
from topico import declarar_exchange, publicar_topico

COLA = nombre_cola(os.environ.get("COLA", "operaciones_sensores"))
EXCHANGE_EVENTOS = os.environ.get("EXCHANGE_EVENTOS", "eventos")
PREFETCH = int(os.environ.get("PREFETCH", "1"))
SIMULAR_PROCESO_SEG = float(os.environ.get("SIMULAR_PROCESO_SEG", "0"))


def publicar_evento_dominio(canal, sensor, valor, id_solicitud):
    try:
        declarar_exchange(canal, EXCHANGE_EVENTOS)
        clave = f"sensores.actualizar.{sensor}"
        publicar_topico(
            canal,
            EXCHANGE_EVENTOS,
            clave,
            {
                "id": id_solicitud,
                "evento": clave,
                "datos": {"sensor": sensor, "valor": valor},
                "timestamp": time.time(),
            },
            persistente=True,
            obligatorio=False,
        )
    except Exception as e:
        log(f"Aviso: no se pudo publicar evento en topic exchange '{EXCHANGE_EVENTOS}': {e}")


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

        ya_hecho, registro_previo = dominio.ya_completada(id_solicitud)
        if ya_hecho:
            log(
                f"id_solicitud={id_solicitud} ya COMPLETADA (duplicados_ignorados="
                f"{registro_previo.get('duplicados_ignorados')}). Se confirma y descarta sin reaplicar."
            )
            ch.basic_ack(delivery_tag=metodo.delivery_tag)
            return

        if op == "ACTUALIZAR":
            sensor = args[0] if len(args) > 0 else None
            valor = args[1] if len(args) > 1 else None
            try:
                if SIMULAR_PROCESO_SEG > 0:
                    time.sleep(SIMULAR_PROCESO_SEG)
                res = dominio.actualizar(sensor, valor)
                dominio.completar_operacion(
                    id_solicitud,
                    op,
                    args,
                    resultado={"sensor": res["sensor"], "valor": res["valor"]},
                )
                publicar_evento_dominio(canal, res["sensor"], res["valor"], id_solicitud)
                log(f"Éxito: sensor '{res['sensor']}' actualizado a '{res['valor']}'")
            except Exception as e:
                dominio.completar_operacion(id_solicitud, op, args, error=str(e))
                log(f"Error procesando actualización: {e}")

        ch.basic_ack(delivery_tag=metodo.delivery_tag)

    def detener(*_):
        log("SIGTERM recibido, cerrando worker...")
        try:
            canal.stop_consuming()
        except Exception:
            pass

    signal.signal(signal.SIGTERM, detener)
    canal.basic_consume(queue=COLA, on_message_callback=al_recibir, auto_ack=False)
    log(f"Worker listo esperando en cola '{COLA}' (prefetch={PREFETCH}, ack manual activo)...")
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