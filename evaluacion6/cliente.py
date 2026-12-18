"""
Cliente CLI para la aplicacion de monitoreo de jaulas (Evaluacion 6).

Subcomandos principales:
  listar                  muestra estado actual de jaulas y metricas de tokens
  coordinador             muestra estado del coordinador (dueno, token, arriendo)
  encolar                 publica N tareas de actualizacion en RabbitMQ para los workers
  lote                    abre un objeto LoteLecturasJaula por referencia, agrega
                          lecturas, confirma (o cancela) y verifica referencia colgante
  falla-token             prueba escritura con token antiguo (fencing token)
"""
import argparse
import os
import sys
import time
import uuid

from Pyro5.api import Proxy, locate_ns, register_dict_to_class
from Pyro5.errors import CommunicationError, DaemonError, NamingError, SerializeError

import dominio_jaulas
from cola import conectar, declarar_cola, log, nombre_cola, publicar

NS_HOST = os.environ.get("NOMBRES_HOST", "nombres")
NS_PUERTO = int(os.environ.get("NOMBRES_PUERTO", "9090"))
EQUIPO = os.environ.get("EQUIPO", "AngeloM_SebastianC")
NOMBRE_JAULAS = f"sd.{EQUIPO}.jaulas"
NOMBRE_COORD = f"sd.{EQUIPO}.coordinador"
COLA = nombre_cola(os.environ.get("COLA", "operaciones_sensores"))


def _reconstruir_exc(nombre_clase, datos):
    clase = getattr(dominio_jaulas, nombre_clase.split(".")[-1])
    return clase(*datos.get("args", ()))


for _e in ("ErrorDominio", "ErrorParametros", "ErrorTokenObsoleto"):
    register_dict_to_class(f"dominio_jaulas.{_e}", _reconstruir_exc)


def proxy_jaulas():
    p = Proxy(f"PYRONAME:{NOMBRE_JAULAS}@{NS_HOST}:{NS_PUERTO}")
    p._pyroTimeout = 5
    return p


def proxy_coord():
    p = Proxy(f"PYRONAME:{NOMBRE_COORD}@{NS_HOST}:{NS_PUERTO}")
    p._pyroTimeout = 5
    return p


def cmd_listar(_):
    with proxy_jaulas() as srv:
        log(f"jaulas -> {srv.listar()}")
        log(f"metricas -> {srv.metricas()}")
        log(f"lotes vivos -> {srv.lotes_vivos()}")


def cmd_coordinador(_):
    with proxy_jaulas() as srv:
        log(f"coordinador (via ControlJaulas) -> {srv.estado_coordinador()}")


def cmd_encolar(a):
    conexion = conectar()
    canal = conexion.channel()
    declarar_cola(canal, COLA)
    for i in range(1, a.n + 1):
        valor = a.valor if a.n == 1 else f"{float(a.valor) + i * 0.1:.2f}"
        msg = {
            "id_solicitud": str(uuid.uuid4()),
            "op": "ACTUALIZAR",
            "jaula": a.jaula,
            "sensor": a.sensor,
            "valor": valor,
            "t": time.time(),
        }
        publicar(canal, COLA, msg, persistente=True)
        log(f"encolado {i}/{a.n} id={msg['id_solicitud'][:8]} jaula={a.jaula} {a.sensor}={valor}")
    conexion.close()


def cmd_lote(a):
    pares = []
    for item in a.items:
        sensor, sep, val = item.partition(":")
        if not sep or not sensor or not val:
            log(f"formato invalido '{item}', use sensor:valor")
            sys.exit(1)
        pares.append((sensor, val))

    with proxy_jaulas() as srv:
        lote = srv.abrir_lote(a.jaula, solicitante=os.environ.get("HOSTNAME", "cliente"))
        lote._pyroTimeout = 5
        log(f"objeto por referencia recibido: {type(lote).__name__} uri={lote._pyroUri}")
        for sensor, val in pares:
            n = lote.agregar(sensor, val)
            log(f"agregado {sensor}={val} (pendientes={n})")
        log(f"estado lote antes de cerrar -> {lote.ver()}")

        if a.esperar > 0:
            log(f"esperando {a.esperar} s antes de confirmar...")
            time.sleep(a.esperar)

        if a.cancelar:
            log(f"cancelar -> {lote.cancelar()}")
        else:
            with proxy_coord() as coord:
                perm = coord.adquirir_permiso("cliente-lote")
                token = int(perm["token"])
                try:
                    res = lote.confirmar(token=token)
                    log(f"confirmar(token={token}) -> {res}")
                finally:
                    coord.liberar_permiso("cliente-lote", token)

        log("probando referencia despues de cerrar (debe fallar por objeto inexistente)...")
        try:
            lote.ver()
            log("ADVERTENCIA: la referencia seguia activa")
        except (CommunicationError, DaemonError):
            log("ciclo cerrado")


def cmd_falla_token(a):
    with proxy_coord() as c1:
        p1 = c1.adquirir_permiso("nodo-A")
        tok1 = int(p1["token"])
        log(f"nodo-A obtuvo token={tok1}")

    if a.esperar_arriendo > 0:
        log(f"esperando {a.esperar_arriendo} s a que venza el arriendo...")
        time.sleep(a.esperar_arriendo)

    with proxy_coord() as c2:
        p2 = c2.adquirir_permiso("nodo-B")
        tok2 = int(p2["token"])
        log(f"nodo-B obtuvo token={tok2}")

    with proxy_jaulas() as srv:
        ok_b = srv.actualizar_coordinado(a.jaula, a.sensor, a.valor_b, solicitante="nodo-B", token=tok2)
        log(f"escritura vigente nodo-B (token={tok2}) -> {ok_b}")
        try:
            srv.actualizar_coordinado(a.jaula, a.sensor, a.valor_a, solicitante="nodo-A", token=tok1)
            log("ADVERTENCIA: escritura vieja fue aceptada")
        except dominio_jaulas.ErrorTokenObsoleto as e:
            log(f"exito: escritura obsoleta de nodo-A (token={tok1}) rechazada -> {e}")
        finally:
            with proxy_coord() as c2:
                c2.liberar_permiso("nodo-B", tok2)


def main():
    p = argparse.ArgumentParser(description="Cliente Evaluacion 6 - Jaulas")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("listar").set_defaults(f=cmd_listar)
    sub.add_parser("coordinador").set_defaults(f=cmd_coordinador)

    s_enc = sub.add_parser("encolar")
    s_enc.add_argument("jaula")
    s_enc.add_argument("sensor")
    s_enc.add_argument("valor")
    s_enc.add_argument("--n", type=int, default=1)
    s_enc.set_defaults(f=cmd_encolar)

    s_lot = sub.add_parser("lote")
    s_lot.add_argument("jaula")
    s_lot.add_argument("items", nargs="+")
    s_lot.add_argument("--esperar", type=int, default=0)
    s_lot.add_argument("--cancelar", action="store_true")
    s_lot.set_defaults(f=cmd_lote)

    s_tok = sub.add_parser("falla-token")
    s_tok.add_argument("--jaula", default="jaula-01")
    s_tok.add_argument("--sensor", default="oxigeno")
    s_tok.add_argument("--valor-a", default="6.1")
    s_tok.add_argument("--valor-b", default="8.8")
    s_tok.add_argument("--esperar-arriendo", type=float, default=3.2)
    s_tok.set_defaults(f=cmd_falla_token)

    args = p.parse_args()
    try:
        args.f(args)
    except KeyboardInterrupt:
        pass
    except NamingError as e:
        log(f"ERROR NameServer: {e}")
        sys.exit(2)
    except (DaemonError, SerializeError, CommunicationError, dominio_jaulas.ErrorDominio) as e:
        log(f"ERROR ({type(e).__name__}): {e}")
        sys.exit(3)


if __name__ == "__main__":
    main()