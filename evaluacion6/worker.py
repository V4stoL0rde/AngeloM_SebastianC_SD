"""
Worker asincrono de jaulas. Consume lecturas/actualizaciones desde RabbitMQ,
deduplica por id_solicitud e invoca remotamente a ControlJaulas via NameServer.
"""
import os
import signal
import sys
import time

from Pyro5.api import Proxy
from Pyro5.errors import CommunicationError, NamingError

from cola import conectar, declarar_cola, env_bool, leer, log, nombre_cola

NS_HOST = os.environ.get("NOMBRES_HOST", "nombres")
NS_PUERTO = int(os.environ.get("NOMBRES_PUERTO", "9090"))
EQUIPO = os.environ.get("EQUIPO", "AngeloM_SebastianC")
NOMBRE_JAULAS = f"sd.{EQUIPO}.jaulas"

COLA = nombre_cola(os.environ.get("COLA", "operaciones_sensores"))
PREFETCH = int(os.environ.get("PREFETCH", "1"))
AUTO_ACK = env_bool("AUTO_ACK", "0")
TRABAJO_SEG = float(os.environ.get("TRABAJO_SEG", "0.2"))

PROCESADOS = set()


def proxy_jaulas():
    p = Proxy(f"PYRONAME:{NOMBRE_JAULAS}@{NS_HOST}:{NS_PUERTO}")
    p._pyroTimeout = 5
    return p


def actualizar_remoto(jaula, sensor, valor, solicitante):
    for intento in range(1, 6):
        try:
            with proxy_jaulas() as srv:
                return srv.actualizar_coordinado(jaula, sensor, valor, solicitante=solicitante)
        except (CommunicationError, NamingError) as e:
            log(f"reintento {intento}/5 contra {NOMBRE_JAULAS} por {type(e).__name__}: {e}")
            time.sleep(1)
    raise RuntimeError(f"no fue posible contactar {NOMBRE_JAULAS}")


def main():
    conexion = conectar()
    canal = conexion.channel()
    declarar_cola(canal, COLA)
    canal.basic_qos(prefetch_count=PREFETCH)

    procesados_ok = 0

    def al_recibir(ch, metodo, propiedades, cuerpo):
        nonlocal procesados_ok
        msg = leer(cuerpo)
        id_sol = msg.get("id_solicitud") or msg.get("id")
        op = str(msg.get("op", "ACTUALIZAR")).upper()
        jaula = msg.get("jaula") or "jaula-01"
        sensor = msg.get("sensor")
        valor = msg.get("valor")
        marca = " (REENTREGADO)" if metodo.redelivered else ""

        log(f"<- recibido id={id_sol} op={op} jaula={jaula} sensor={sensor} valor={valor}{marca}")

        if id_sol and id_sol in PROCESADOS:
            log(f"id={id_sol} ya procesado; ack y descarte por idempotencia")
            if not AUTO_ACK:
                ch.basic_ack(delivery_tag=metodo.delivery_tag)
            return

        if TRABAJO_SEG > 0:
            time.sleep(TRABAJO_SEG)

        try:
            if op == "ACTUALIZAR":
                res = actualizar_remoto(jaula, sensor, valor, solicitante=f"worker-{os.getpid()}")
                if id_sol:
                    PROCESADOS.add(id_sol)
                procesados_ok += 1
                if not AUTO_ACK:
                    ch.basic_ack(delivery_tag=metodo.delivery_tag)
                log(
                    f"ok id={id_sol} jaula={res['jaula']} {res['sensor']}={res['valor']} "
                    f"token={res['token']} (total={procesados_ok})"
                )
            else:
                log(f"operacion no soportada {op!r}; se descarta")
                if not AUTO_ACK:
                    ch.basic_nack(delivery_tag=metodo.delivery_tag, requeue=False)
        except Exception as e:
            log(f"error procesando id={id_sol}: {e}")
            if not AUTO_ACK:
                ch.basic_nack(delivery_tag=metodo.delivery_tag, requeue=True)

    def detener(*_):
        log("SIGTERM recibido; cerrando worker")
        try:
            canal.stop_consuming()
        except Exception:
            pass

    signal.signal(signal.SIGTERM, detener)
    canal.basic_consume(queue=COLA, on_message_callback=al_recibir, auto_ack=AUTO_ACK)
    log(f"worker escuchando cola='{COLA}' prefetch={PREFETCH} auto_ack={AUTO_ACK}")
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