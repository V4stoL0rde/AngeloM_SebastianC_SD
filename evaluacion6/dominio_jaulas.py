"""
Dominio del servicio de monitoreo de sensores en jaulas de acuicultura.

Persiste el estado en JSON con escritura atomica y valida el fencing token
para rechazar escrituras de un poseedor cuyo arriendo ya vencio.
"""
import json
import os
import threading
import time

_lock = threading.Lock()
_RUTA_ESTADO = os.environ.get(
    "ESTADO_JAULAS_ARCHIVO",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "estado_jaulas.json"),
)


class ErrorDominio(Exception):
    """Regla del negocio que no se cumple (ej. jaula/sensor inexistente o token obsoleto)."""


class ErrorParametros(Exception):
    """Parametros invalidos o faltantes."""


class ErrorTokenObsoleto(ErrorDominio):
    """Se intento escribir con un fencing token menor al ultimo token aplicado."""


def _validar_lectura(jaula, sensor, valor):
    if not jaula or not str(jaula).strip():
        raise ErrorParametros("el identificador de jaula no puede estar vacio")
    if not sensor or not str(sensor).strip():
        raise ErrorParametros("el nombre del sensor no puede estar vacio")
    if valor is None or str(valor).strip() == "":
        raise ErrorParametros("el valor del sensor no puede estar vacio")


def _estado_inicial():
    return {
        "ultimo_token": 0,
        "rechazadas_por_token": 0,
        "aceptadas": 0,
        "jaulas": {
            "jaula-01": {
                "temperatura": "11.4",
                "oxigeno": "8.9",
                "salinidad": "32.1",
                "actualizado_en": time.strftime("%H:%M:%S"),
            }
        },
    }


def _cargar():
    if not os.path.exists(_RUTA_ESTADO):
        return _estado_inicial()
    try:
        with open(_RUTA_ESTADO, "r", encoding="utf-8") as f:
            raw = f.read().strip()
            if not raw:
                return _estado_inicial()
            data = json.loads(raw)
            if not isinstance(data, dict):
                return _estado_inicial()
            data.setdefault("ultimo_token", 0)
            data.setdefault("rechazadas_por_token", 0)
            data.setdefault("aceptadas", 0)
            data.setdefault("jaulas", {})
            return data
    except (OSError, json.JSONDecodeError):
        return _estado_inicial()


def _guardar(data):
    carpeta = os.path.dirname(_RUTA_ESTADO)
    if carpeta:
        os.makedirs(carpeta, exist_ok=True)
    tmp = f"{_RUTA_ESTADO}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, _RUTA_ESTADO)


def listar_jaulas():
    """Devuelve el diccionario completo de jaulas y sus sensores. No cambia estado."""
    with _lock:
        data = _cargar()
        return {k: dict(v) for k, v in data["jaulas"].items()}


def leer_sensor(jaula, sensor):
    """Consulta la lectura actual de un sensor en una jaula. No cambia estado."""
    if not jaula or not str(jaula).strip():
        raise ErrorParametros("el identificador de jaula no puede estar vacio")
    if not sensor or not str(sensor).strip():
        raise ErrorParametros("el nombre del sensor no puede estar vacio")
    with _lock:
        data = _cargar()
        j = str(jaula).strip()
        s = str(sensor).strip()
        if j not in data["jaulas"]:
            raise ErrorDominio(f"jaula '{j}' no encontrada")
        if s not in data["jaulas"][j]:
            raise ErrorDominio(f"sensor '{s}' no encontrado en jaula '{j}'")
        return {
            "jaula": j,
            "sensor": s,
            "valor": data["jaulas"][j][s],
            "actualizado_en": data["jaulas"][j].get("actualizado_en"),
        }


def actualizar_sensor(jaula, sensor, valor, token=0, validar_token=True):
    """Actualiza el valor de un sensor en una jaula si el fencing token es valido. Cambia estado."""
    _validar_lectura(jaula, sensor, valor)
    token_num = int(token or 0)
    with _lock:
        data = _cargar()
        if validar_token and token_num > 0 and token_num < int(data["ultimo_token"]):
            data["rechazadas_por_token"] += 1
            _guardar(data)
            raise ErrorTokenObsoleto(
                f"token={token_num} rechazado; ultimo_token={data['ultimo_token']}"
            )

        j = str(jaula).strip()
        s = str(sensor).strip()
        if j not in data["jaulas"]:
            data["jaulas"][j] = {}
        data["jaulas"][j][s] = str(valor)
        data["jaulas"][j]["actualizado_en"] = time.strftime("%H:%M:%S")
        if token_num > int(data["ultimo_token"]):
            data["ultimo_token"] = token_num
        data["aceptadas"] += 1
        _guardar(data)
        return {
            "jaula": j,
            "sensor": s,
            "valor": str(valor),
            "token": token_num,
            "ultimo_token": data["ultimo_token"],
        }


def estado_metricas():
    """Devuelve metricas de escrituras aceptadas, rechazadas y ultimo token. No cambia estado."""
    with _lock:
        data = _cargar()
        return {
            "ultimo_token": data["ultimo_token"],
            "aceptadas": data["aceptadas"],
            "rechazadas_por_token": data["rechazadas_por_token"],
            "total_jaulas": len(data["jaulas"]),
        }