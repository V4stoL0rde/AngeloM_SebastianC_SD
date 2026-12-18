"""
Servidor Pyro5 para el servicio de jaulas de acuicultura.

Registra ControlJaulas en el NameServer como sd.<EQUIPO>.jaulas y permite
crear/operar objetos remotos LoteLecturasJaula por referencia.
"""
import os
import sys
import threading
import time

from Pyro5.api import Daemon, locate_ns
from Pyro5.errors import NamingError

from objetos_jaulas import MODO, ControlJaulas

HOST = os.environ.get("SERVIDOR_HOST", "servidor")
PUERTO = int(os.environ.get("SERVIDOR_PUERTO", "9100"))
NS_HOST = os.environ.get("NOMBRES_HOST", "nombres")
NS_PUERTO = int(os.environ.get("NOMBRES_PUERTO", "9090"))
EQUIPO = os.environ.get("EQUIPO", "AngeloM_SebastianC")
REREGISTRO = int(os.environ.get("REREGISTRO", "0"))
NOMBRE_SERVICIO = f"sd.{EQUIPO}.jaulas"


def log(msg):
    print(f"{time.strftime('%H:%M:%S')} [servidor_jaulas] {msg}", flush=True)


def registrar(uri, intentos=30):
    for i in range(intentos):
        try:
            with locate_ns(host=NS_HOST, port=NS_PUERTO) as ns:
                ns.register(NOMBRE_SERVICIO, uri)
            return True
        except NamingError as e:
            log(f"NameServer no disponible ({e}), reintento {i + 1}/{intentos}")
            time.sleep(1)
    return False


def reregistrar_periodico(uri, segundos):
    while True:
        time.sleep(segundos)
        try:
            with locate_ns(host=NS_HOST, port=NS_PUERTO) as ns:
                ns.register(NOMBRE_SERVICIO, uri)
        except NamingError:
            log("re-registro fallido; NameServer no responde")


def main():
    daemon = Daemon(host=HOST, port=PUERTO)
    uri = daemon.register(ControlJaulas, objectId="jaulas")
    log(f"daemon escuchando en {HOST}:{PUERTO} (modo={MODO})")
    log(f"URI {uri}")
    if not registrar(uri):
        log("no fue posible registrar ControlJaulas en NameServer")
        sys.exit(1)
    log(f"registrado en NameServer como {NOMBRE_SERVICIO}")
    if REREGISTRO > 0:
        threading.Thread(
            target=reregistrar_periodico,
            args=(uri, REREGISTRO),
            daemon=True,
        ).start()
        log(f"re-registro cada {REREGISTRO} s activado")
    daemon.requestLoop()


if __name__ == "__main__":
    main()