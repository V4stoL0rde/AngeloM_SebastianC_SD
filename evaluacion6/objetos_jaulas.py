"""
Objetos remotos Pyro5 para el dominio de jaulas de acuicultura.

  ControlJaulas      objeto de entrada registrado en NameServer. Coordina
                     escrituras contra CoordinadorJaulas y fabrica LoteLecturasJaula.
  LoteLecturasJaula  objeto con estado propio que viaja POR REFERENCIA. Tiene
                     ciclo de vida explicito y se desregistra al confirmar o cancelar.
"""
import os
import time

from Pyro5.api import Proxy, behavior, expose, register_dict_to_class
from Pyro5.errors import CommunicationError

import dominio_jaulas

NS_HOST = os.environ.get("NOMBRES_HOST", "nombres")
NS_PUERTO = int(os.environ.get("NOMBRES_PUERTO", "9090"))
EQUIPO = os.environ.get("EQUIPO", "AngeloM_SebastianC")
MODO = os.environ.get("MODO", "single")
POR_VALOR = os.environ.get("POR_VALOR", "0") == "1"
NOMBRE_COORD = f"sd.{EQUIPO}.coordinador"


def _reconstruir_excepcion(nombre_clase, datos):
    clase = getattr(dominio_jaulas, nombre_clase.split(".")[-1])
    return clase(*datos.get("args", ()))


for _exc in ("ErrorDominio", "ErrorParametros", "ErrorTokenObsoleto"):
    register_dict_to_class(f"dominio_jaulas.{_exc}", _reconstruir_excepcion)


def _proxy_coordinador():
    proxy = Proxy(f"PYRONAME:{NOMBRE_COORD}@{NS_HOST}:{NS_PUERTO}")
    proxy._pyroTimeout = 5
    return proxy


@expose
class LoteLecturasJaula:
    """Lote de lecturas de sensores de una jaula con ciclo de vida explicito."""

    def __init__(self, jaula, solicitante):
        if not jaula or not str(jaula).strip():
            raise dominio_jaulas.ErrorParametros("jaula requerida para abrir lote")
        self.jaula = str(jaula).strip()
        self.solicitante = str(solicitante)
        self.creado = time.strftime("%H:%M:%S")
        self.lecturas = []
        self.cerrado = False

    def agregar(self, sensor, valor):
        """Agrega una lectura (sensor, valor) al lote pendiente. Cambia estado del lote."""
        if self.cerrado:
            raise dominio_jaulas.ErrorDominio("el lote ya fue cerrado")
        if not sensor or not str(sensor).strip():
            raise dominio_jaulas.ErrorParametros("sensor requerido")
        if valor is None or str(valor).strip() == "":
            raise dominio_jaulas.ErrorParametros("valor requerido")
        self.lecturas.append((str(sensor).strip(), str(valor)))
        return len(self.lecturas)

    def ver(self):
        """Consulta las lecturas acumuladas en el lote. No cambia estado."""
        return {
            "jaula": self.jaula,
            "solicitante": self.solicitante,
            "creado": self.creado,
            "cerrado": self.cerrado,
            "lecturas": [list(item) for item in self.lecturas],
        }

    def confirmar(self, token=0):
        """Aplica las lecturas del lote al dominio con el token dado y cierra el lote. Cambia estado."""
        if self.cerrado:
            raise dominio_jaulas.ErrorDominio("el lote ya fue confirmado o cancelado")
        aplicados = []
        for sensor, valor in self.lecturas:
            res = dominio_jaulas.actualizar_sensor(
                self.jaula,
                sensor,
                valor,
                token=token,
                validar_token=int(token or 0) > 0,
            )
            aplicados.append(res)
        self._terminar()
        return {"jaula": self.jaula, "aplicados": aplicados}

    def cancelar(self):
        """Descarta las lecturas pendientes y cierra el lote sin tocar el dominio. Cambia estado."""
        if self.cerrado:
            raise dominio_jaulas.ErrorDominio("el lote ya fue cerrado")
        self._terminar()
        return {"jaula": self.jaula, "estado": "cancelado"}

    def _terminar(self):
        self.cerrado = True
        if getattr(self, "_pyroDaemon", None) is not None:
            self._pyroDaemon.unregister(self)


@expose
@behavior(instance_mode=MODO)
class ControlJaulas:
    """Objeto remoto principal de jaulas. Invoca al coordinador y fabrica lotes."""

    def listar(self):
        """Lista todas las jaulas y sus sensores. No cambia estado."""
        return dominio_jaulas.listar_jaulas()

    def leer(self, jaula, sensor):
        """Lee un sensor especifico de una jaula. No cambia estado."""
        return dominio_jaulas.leer_sensor(jaula, sensor)

    def metricas(self):
        """Consulta metricas de consistencia y tokens. No cambia estado."""
        return dominio_jaulas.estado_metricas()

    def estado_coordinador(self):
        """Consulta el coordinador remoto en otro nodo via NameServer. No cambia estado."""
        try:
            with _proxy_coordinador() as coord:
                return coord.estado()
        except CommunicationError as e:
            raise dominio_jaulas.ErrorDominio(f"coordinador no disponible: {e}")

    def actualizar_coordinado(self, jaula, sensor, valor, solicitante="worker", token=None):
        """Solicita permiso al coordinador remoto (si no se entrega token) y actualiza. Cambia estado."""
        token_usado = token
        liberar_aqui = False
        if token_usado is None:
            try:
                with _proxy_coordinador() as coord:
                    permiso = coord.adquirir_permiso(solicitante)
                    if not permiso.get("permitido"):
                        raise dominio_jaulas.ErrorDominio(
                            permiso.get("motivo", "no se obtuvo permiso de escritura")
                        )
                    token_usado = int(permiso["token"])
                    liberar_aqui = True
            except CommunicationError as e:
                raise dominio_jaulas.ErrorDominio(f"error comunicando con coordinador: {e}")

        try:
            return dominio_jaulas.actualizar_sensor(
                jaula,
                sensor,
                valor,
                token=int(token_usado),
                validar_token=True,
            )
        finally:
            if liberar_aqui:
                try:
                    with _proxy_coordinador() as coord:
                        coord.liberar_permiso(solicitante, int(token_usado))
                except CommunicationError:
                    pass

    def abrir_lote(self, jaula, solicitante="cliente"):
        """Fabrica un LoteLecturasJaula y devuelve su referencia remota (salvo POR_VALOR=1)."""
        lote = LoteLecturasJaula(jaula, solicitante)
        if POR_VALOR:
            return lote
        self._pyroDaemon.register(lote)
        return lote

    def lotes_vivos(self):
        """Cuenta cuantos objetos LoteLecturasJaula siguen activos en el daemon. No cambia estado."""
        if getattr(self, "_pyroDaemon", None) is None:
            return 0
        return sum(
            1
            for obj in self._pyroDaemon.objectsById.values()
            if isinstance(obj, LoteLecturasJaula)
        )