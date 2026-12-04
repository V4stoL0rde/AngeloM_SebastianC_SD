"""
Dominio del servicio de Sensores IoT.

Persiste el estado en estado_sensores.json dentro de /app para que
worker_ev5.py y servidor_grpc.py compartan el estado real entre
contenedores usando un lock y escritura atómica.
"""
import json
import os
import threading

_lock = threading.Lock()
_RUTA_ESTADO = os.environ.get(
    "ESTADO_ARCHIVO",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "estado_sensores.json"),
)


class ErrorDominio(Exception):
    """Regla del negocio que no se cumple, por ejemplo sensor no encontrado."""


class ErrorParametros(Exception):
    """Parámetros con valor inválido."""


def _validar(sensor, valor):
    if not sensor:
        raise ErrorParametros("el sensor no puede estar vacío")
    if valor is None or str(valor) == "":
        raise ErrorParametros("el valor no puede estar vacío")


def _cargar_estado():
    if not os.path.exists(_RUTA_ESTADO):
        return {}
    try:
        with open(_RUTA_ESTADO, "r", encoding="utf-8") as f:
            contenido = f.read().strip()
            if not contenido:
                return {}
            datos = json.loads(contenido)
            return datos if isinstance(datos, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _guardar_estado(estado):
    carpeta = os.path.dirname(_RUTA_ESTADO)
    if carpeta:
        os.makedirs(carpeta, exist_ok=True)
    tmp = f"{_RUTA_ESTADO}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(estado, f, ensure_ascii=False, indent=2)
    os.replace(tmp, _RUTA_ESTADO)


def listar():
    """Devuelve todos los sensores registrados y sus valores."""
    with _lock:
        return dict(_cargar_estado())


def actualizar(sensor, valor):
    """Crea o actualiza el valor de un sensor y lo persiste."""
    _validar(sensor, valor)
    with _lock:
        estado = _cargar_estado()
        estado[str(sensor)] = str(valor)
        _guardar_estado(estado)
        return {"sensor": str(sensor), "valor": str(valor)}


def leer(sensor):
    """Consulta el valor actual de un sensor específico."""
    if not sensor:
        raise ErrorParametros("el sensor no puede estar vacío")
    with _lock:
        estado = _cargar_estado()
        if sensor not in estado:
            raise ErrorDominio(f"sensor {sensor} no encontrado")
        return {"sensor": sensor, "valor": estado[sensor]}


def eliminar(sensor):
    """Elimina un sensor existente del registro y persiste el cambio."""
    if not sensor:
        raise ErrorParametros("el sensor no puede estar vacío")
    with _lock:
        estado = _cargar_estado()
        if sensor not in estado:
            raise ErrorDominio(f"sensor {sensor} no encontrado")
        valor = estado.pop(sensor)
        _guardar_estado(estado)
        return {"sensor": sensor, "valor": valor}