"""
Coordinador centralizado con arriendo (lease) y fencing token para escrituras
sobre el estado de jaulas y sensores. Se registra en el NameServer de Pyro5.
"""
import json
import os
import threading
import time

from Pyro5.api import Daemon, expose, locate_ns
from Pyro5.errors import NamingError

HOST = os.environ.get("COORDINADOR_HOST", "coordinador")
PUERTO = int(os.environ.get("COORDINADOR_PUERTO", "9101"))
NS_HOST = os.environ.get("NOMBRES_HOST", "nombres")
NS_PUERTO = int(os.environ.get("NOMBRES_PUERTO", "9090"))
EQUIPO = os.environ.get("EQUIPO", "AngeloM_SebastianC")
ARRIENDO_SEG = float(os.environ.get("ARRIENDO", "3.0"))
RUTA_TOKEN = os.environ.get(
    "TOKEN_ARCHIVO",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "fencing_token.json"),
)
NOMBRE_SERVICIO = f"sd.{EQUIPO}.coordinador"


def log(msg):
    print(f"{time.strftime('%H:%M:%S')} [coordinador] {msg}", flush=True)


def _cargar_token_inicial():
    if os.path.exists(RUTA_TOKEN):
        try:
            with open(RUTA_TOKEN, "r", encoding="utf-8") as f:
                data = json.load(f)
                return int(data.get("ultimo_token", 0))
        except (OSError, ValueError, json.JSONDecodeError):
            return 0
    return 0


def _guardar_token(valor):
    carpeta = os.path.dirname(RUTA_TOKEN)
    if carpeta:
        os.makedirs(carpeta, exist_ok=True)
    tmp = f"{RUTA_TOKEN}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"ultimo_token": int(valor)}, f)
    os.replace(tmp, RUTA_TOKEN)


@expose
class CoordinadorJaulas:
    """Gestiona permisos de escritura mediante arriendo temporal y fencing tokens."""

    def __init__(self, duracion_arriendo=ARRIENDO_SEG):
        self._lock = threading.Lock()
        self.duracion_arriendo = float(duracion_arriendo)
        self.ultimo_token = _cargar_token_inicial()
        self.dueno = None
        self.vence_en = 0.0
        self.permisos_concedidos = 0
        self.arriendos_vencidos = 0

    def _expirar_si_corresponde_locked(self):
        if self.dueno is not None and time.monotonic() >= self.vence_en:
            expirado = self.dueno
            self.dueno = None
            self.vence_en = 0.0
            self.arriendos_vencidos += 1
            log(f"arriendo vencido para solicitante={expirado} (total vencidos={self.arriendos_vencidos})")

    def adquirir_permiso(self, solicitante, espera_max=10.0):
        """Solicita exclusion mutua con arriendo y devuelve {permitido, token, vence_en}. Cambia estado."""
        limite = time.monotonic() + float(espera_max)
        while True:
            with self._lock:
                self._expirar_si_corresponde_locked()
                if self.dueno is None:
                    self.ultimo_token += 1
                    _guardar_token(self.ultimo_token)
                    self.dueno = str(solicitante)
                    self.vence_en = time.monotonic() + self.duracion_arriendo
                    self.permisos_concedidos += 1
                    token = self.ultimo_token
                    log(f"permiso concedido a={self.dueno} token={token} arriendo={self.duracion_arriendo}s")
                    return {
                        "permitido": True,
                        "token": token,
                        "dueno": self.dueno,
                        "arriendo_seg": self.duracion_arriendo,
                    }
            if time.monotonic() >= limite:
                return {
                    "permitido": False,
                    "token": self.ultimo_token,
                    "motivo": "tiempo de espera agotado esperando arriendo",
                }
            time.sleep(0.05)

    def liberar_permiso(self, solicitante, token):
        """Libera el arriendo si el solicitante sigue siendo el dueno con el token activo. Cambia estado."""
        with self._lock:
            self._expirar_si_corresponde_locked()
            if self.dueno == str(solicitante) and int(token) == self.ultimo_token:
                self.dueno = None
                self.vence_en = 0.0
                log(f"permiso liberado por={solicitante} token={token}")
                return True
            return False

    def estado(self):
        """Consulta el estado actual del coordinador y su ultimo fencing token. No cambia estado."""
        with self._lock:
            self._expirar_si_corresponde_locked()
            restante = max(0.0, self.vence_en - time.monotonic()) if self.dueno else 0.0
            return {
                "dueno": self.dueno,
                "ultimo_token": self.ultimo_token,
                "arriendo_restante_seg": round(restante, 2),
                "arriendo_seg": self.duracion_arriendo,
                "permisos_concedidos": self.permisos_concedidos,
                "arriendos_vencidos": self.arriendos_vencidos,
            }


def registrar_en_ns(uri, intentos=30):
    for i in range(intentos):
        try:
            with locate_ns(host=NS_HOST, port=NS_PUERTO) as ns:
                ns.register(NOMBRE_SERVICIO, uri)
            return True
        except NamingError as e:
            log(f"esperando NameServer ({e}), reintento {i + 1}/{intentos}")
            time.sleep(1)
    return False


def main():
    daemon = Daemon(host=HOST, port=PUERTO)
    uri = daemon.register(CoordinadorJaulas, objectId="coordinador_jaulas")
    log(f"URI {uri}")
    if not registrar_en_ns(uri):
        log("no fue posible registrar coordinador en NameServer")
        raise SystemExit(1)
    log(f"registrado en NameServer como {NOMBRE_SERVICIO}")
    daemon.requestLoop()


if __name__ == "__main__":
    main()