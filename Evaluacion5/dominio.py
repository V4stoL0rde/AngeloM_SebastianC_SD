"""
Dominio del servicio de Sensores IoT.

Persiste:
- estado_sensores.json: valores actuales de cada sensor individual.
- entornos_sensores.json: entornos (ej. jaulas) y los sensores asociados a cada uno.
- operaciones_sensores.json: estado/resultado de tareas asíncronas e id_solicitud
  ya aplicados para garantizar idempotencia ante reentregas o caídas del worker.
"""
from contextlib import contextmanager
import fcntl
import json
import os
import time

_BASE_DIR = os.path.dirname(os.path.abspath(__file__))
_RUTA_ESTADO = os.environ.get(
    "ESTADO_ARCHIVO",
    os.path.join(_BASE_DIR, "estado_sensores.json"),
)
_RUTA_ENTORNOS = os.environ.get(
    "ENTORNOS_ARCHIVO",
    os.path.join(_BASE_DIR, "entornos_sensores.json"),
)
_RUTA_OPERACIONES = os.environ.get(
    "OPERACIONES_ARCHIVO",
    os.path.join(_BASE_DIR, "operaciones_sensores.json"),
)

_VARIABLES_BASE = ("temperatura", "humedad", "presion", "co2")
_VALORES_POR_DEFECTO = {
    "temperatura": "24.5",
    "humedad": "65",
    "presion": "1015",
    "co2": "410",
}


class ErrorDominio(Exception):
    """Regla del negocio que no se cumple, por ejemplo sensor o entorno no encontrado."""


class ErrorParametros(Exception):
    """Parámetros con valor inválido."""


@contextmanager
def _bloqueo_archivo(ruta_objetivo):
    """Lock exclusivo entre procesos para evitar corrupción concurrente."""
    carpeta = os.path.dirname(ruta_objetivo)
    if carpeta:
        os.makedirs(carpeta, exist_ok=True)
    ruta_lock = f"{ruta_objetivo}.lock"
    with open(ruta_lock, "a+", encoding="utf-8") as lock_file:
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)


def _cargar_json_dict(ruta):
    if not os.path.exists(ruta):
        return {}
    try:
        with open(ruta, "r", encoding="utf-8") as f:
            contenido = f.read().strip()
            if not contenido:
                return {}
            datos = json.loads(contenido)
            return datos if isinstance(datos, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _guardar_json_atomico(ruta, datos):
    carpeta = os.path.dirname(ruta)
    if carpeta:
        os.makedirs(carpeta, exist_ok=True)
    tmp = f"{ruta}.tmp.{os.getpid()}"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(datos, f, ensure_ascii=False, indent=2)
    os.replace(tmp, ruta)


def _validar(sensor, valor):
    if not sensor:
        raise ErrorParametros("el sensor no puede estar vacío")
    if valor is None or str(valor) == "":
        raise ErrorParametros("el valor no puede estar vacío")


def listar():
    """Devuelve todos los sensores registrados y sus valores (no modifica estado)."""
    with _bloqueo_archivo(_RUTA_ESTADO):
        return dict(_cargar_json_dict(_RUTA_ESTADO))


def leer(sensor):
    """Consulta el valor actual de un sensor específico (no modifica estado)."""
    if not sensor:
        raise ErrorParametros("el sensor no puede estar vacío")
    with _bloqueo_archivo(_RUTA_ESTADO):
        estado = _cargar_json_dict(_RUTA_ESTADO)
        if sensor not in estado:
            raise ErrorDominio(f"sensor {sensor} no encontrado")
        return {"sensor": sensor, "valor": estado[sensor]}


def actualizar(sensor, valor):
    """Crea o actualiza el valor de un sensor y lo persiste (modifica estado)."""
    _validar(sensor, valor)
    with _bloqueo_archivo(_RUTA_ESTADO):
        estado = _cargar_json_dict(_RUTA_ESTADO)
        estado[str(sensor)] = str(valor)
        _guardar_json_atomico(_RUTA_ESTADO, estado)
        return {"sensor": str(sensor), "valor": str(valor)}


def eliminar(sensor):
    """Elimina un sensor existente del registro y persiste el cambio (modifica estado)."""
    if not sensor:
        raise ErrorParametros("el sensor no puede estar vacío")
    with _bloqueo_archivo(_RUTA_ESTADO):
        estado = _cargar_json_dict(_RUTA_ESTADO)
        if sensor not in estado:
            raise ErrorDominio(f"sensor {sensor} no encontrado")
        valor = estado.pop(sensor)
        _guardar_json_atomico(_RUTA_ESTADO, estado)
        return {"sensor": sensor, "valor": valor}


def _resolver_entorno(entorno_id, entorno_data, estado_sensores):
    sensores_map = entorno_data.get("sensores", {})
    lecturas = {}
    valores_resumidos = {}
    for variable, sensor_ref in sensores_map.items():
        disponible = sensor_ref in estado_sensores
        valor_actual = estado_sensores.get(sensor_ref)
        lecturas[variable] = {
            "sensor": sensor_ref,
            "valor": valor_actual,
            "disponible": disponible,
        }
        valores_resumidos[variable] = valor_actual
    return {
        "entorno": entorno_id,
        "tipo": entorno_data.get("tipo", "entorno"),
        "sensores": sensores_map,
        "valores": valores_resumidos,
        "lecturas": lecturas,
    }


def _offset_entorno(entorno_key):
    """Genera un desplazamiento numérico suave para diferenciar entornos nuevos."""
    suma = sum(ord(ch) for ch in entorno_key)
    return (suma % 9) + 1


def crear_o_actualizar_entorno(
    entorno_id,
    tipo="jaula",
    sensores=None,
    valores_iniciales=None,
):
    """Crea o actualiza un entorno (ej. jaula) con sensores propios e independientes."""
    if not entorno_id or not str(entorno_id).strip():
        raise ErrorParametros("el identificador del entorno no puede estar vacío")

    entorno_key = str(entorno_id).strip()
    tipo_limpio = str(tipo).strip() if tipo else "entorno"

    if sensores:
        sensores_asociados = dict(sensores)
    else:
        sensores_asociados = {
            var: f"{entorno_key}_{var}" for var in _VARIABLES_BASE
        }

    with _bloqueo_archivo(_RUTA_ESTADO):
        estado = _cargar_json_dict(_RUTA_ESTADO)
        offset = _offset_entorno(entorno_key)
        for var, sensor_ref in sensores_asociados.items():
            if valores_iniciales and var in valores_iniciales and str(valores_iniciales[var]).strip() != "":
                estado[str(sensor_ref)] = str(valores_iniciales[var])
            elif str(sensor_ref) not in estado:
                base = float(_VALORES_POR_DEFECTO.get(var, "0"))
                if var == "temperatura":
                    estado[str(sensor_ref)] = f"{base + offset * 0.5:.1f}"
                elif var == "humedad":
                    estado[str(sensor_ref)] = str(int(base + offset))
                elif var == "presion":
                    estado[str(sensor_ref)] = str(int(base + offset * 2))
                elif var == "co2":
                    estado[str(sensor_ref)] = str(int(base + offset * 15))
                else:
                    estado[str(sensor_ref)] = str(offset)
        _guardar_json_atomico(_RUTA_ESTADO, estado)

    with _bloqueo_archivo(_RUTA_ENTORNOS):
        entornos = _cargar_json_dict(_RUTA_ENTORNOS)
        entornos[entorno_key] = {
            "tipo": tipo_limpio,
            "sensores": sensores_asociados,
        }
        _guardar_json_atomico(_RUTA_ENTORNOS, entornos)
        datos_entorno = dict(entornos[entorno_key])

    return _resolver_entorno(entorno_key, datos_entorno, estado)


def obtener_entorno(entorno_id):
    """Devuelve un entorno y los valores actuales de sus sensores asociados."""
    with _bloqueo_archivo(_RUTA_ENTORNOS):
        entornos = _cargar_json_dict(_RUTA_ENTORNOS)
        if entorno_id not in entornos:
            raise ErrorDominio(f"entorno {entorno_id} no encontrado")
        datos_entorno = dict(entornos[entorno_id])

    with _bloqueo_archivo(_RUTA_ESTADO):
        estado = _cargar_json_dict(_RUTA_ESTADO)

    return _resolver_entorno(entorno_id, datos_entorno, estado)


def listar_entornos():
    """Lista todos los entornos con sus lecturas actuales."""
    with _bloqueo_archivo(_RUTA_ENTORNOS):
        entornos = _cargar_json_dict(_RUTA_ENTORNOS)

    with _bloqueo_archivo(_RUTA_ESTADO):
        estado = _cargar_json_dict(_RUTA_ESTADO)

    return {
        eid: _resolver_entorno(eid, edata, estado)
        for eid, edata in entornos.items()
    }


def registrar_operacion_pendiente(id_solicitud, op, args):
    """Registra una operación asíncrona encolada como PENDIENTE."""
    with _bloqueo_archivo(_RUTA_OPERACIONES):
        ops = _cargar_json_dict(_RUTA_OPERACIONES)
        if id_solicitud not in ops:
            ops[id_solicitud] = {
                "id_solicitud": id_solicitud,
                "op": str(op).upper(),
                "args": list(args),
                "estado": "PENDIENTE",
                "creado_en": time.time(),
                "actualizado_en": time.time(),
                "resultado": None,
                "error": None,
                "duplicados_ignorados": 0,
            }
            _guardar_json_atomico(_RUTA_OPERACIONES, ops)
        return dict(ops[id_solicitud])


def ya_completada(id_solicitud):
    """Indica si id_solicitud ya fue completada exitosamente y registra duplicado."""
    with _bloqueo_archivo(_RUTA_OPERACIONES):
        ops = _cargar_json_dict(_RUTA_OPERACIONES)
        actual = ops.get(id_solicitud)
        if actual and actual.get("estado") == "COMPLETADA":
            actual["duplicados_ignorados"] = int(actual.get("duplicados_ignorados", 0)) + 1
            actual["actualizado_en"] = time.time()
            _guardar_json_atomico(_RUTA_OPERACIONES, ops)
            return True, dict(actual)
        return False, dict(actual) if actual else None


def completar_operacion(id_solicitud, op, args, resultado=None, error=None):
    """Marca una operación asíncrona como COMPLETADA o FALLIDA."""
    with _bloqueo_archivo(_RUTA_OPERACIONES):
        ops = _cargar_json_dict(_RUTA_OPERACIONES)
        actual = ops.get(id_solicitud, {
            "id_solicitud": id_solicitud,
            "op": str(op).upper(),
            "args": list(args),
            "creado_en": time.time(),
            "duplicados_ignorados": 0,
        })
        actual["estado"] = "FALLIDA" if error else "COMPLETADA"
        actual["resultado"] = resultado
        actual["error"] = error
        actual["actualizado_en"] = time.time()
        ops[id_solicitud] = actual
        _guardar_json_atomico(_RUTA_OPERACIONES, ops)
        return dict(actual)


def obtener_operacion(id_solicitud):
    """Consulta el estado y resultado de una operación asíncrona por id_solicitud."""
    with _bloqueo_archivo(_RUTA_OPERACIONES):
        ops = _cargar_json_dict(_RUTA_OPERACIONES)
        if id_solicitud not in ops:
            raise ErrorDominio(f"operacion {id_solicitud} no encontrada")
        return dict(ops[id_solicitud])


def listar_operaciones():
    """Devuelve todas las operaciones asíncronas registradas."""
    with _bloqueo_archivo(_RUTA_OPERACIONES):
        return _cargar_json_dict(_RUTA_OPERACIONES)