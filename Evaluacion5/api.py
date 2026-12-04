"""api.py, REST API Gateway (FastAPI) para el dominio de Sensores IoT."""
import os
import time
import uuid

from fastapi import FastAPI, HTTPException, status
from pydantic import BaseModel
import grpc

from cola import conectar, declarar_cola, nombre_cola, publicar
import dominio
import sensores_pb2
import sensores_pb2_grpc

GRPC_HOST = os.environ.get("GRPC_HOST", "grpc_server")
GRPC_PUERTO = os.environ.get("GRPC_PUERTO", "50051")
GRPC_DEADLINE_SEG = float(os.environ.get("GRPC_DEADLINE_SEG", "3.0"))
COLA_NOMBRE = nombre_cola(os.environ.get("COLA", "operaciones_sensores"))

app = FastAPI(title="API Gateway Sensores IoT - Ev5")


class ActualizarRequest(BaseModel):
    valor: str


class CrearEntornoRequest(BaseModel):
    entorno_id: str
    tipo: str = "jaula"
    sensores: dict[str, str] | None = None
    valores_iniciales: dict[str, str] | None = None


def obtener_canal_grpc():
    return grpc.insecure_channel(f"{GRPC_HOST}:{GRPC_PUERTO}")


@app.get("/sensores")
def listar_sensores():
    """Ruta síncrona: REST -> gRPC (Listar) con deadline."""
    try:
        with obtener_canal_grpc() as canal:
            stub = sensores_pb2_grpc.ControlSensoresStub(canal)
            respuesta = stub.Listar(
                sensores_pb2.ListarRequest(),
                timeout=GRPC_DEADLINE_SEG,
            )
            return {
                "sensores": dict(respuesta.sensores),
                "deadline_seg": GRPC_DEADLINE_SEG,
            }
    except grpc.RpcError as e:
        if e.code() == grpc.StatusCode.DEADLINE_EXCEEDED:
            raise HTTPException(
                status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                detail="gRPC Deadline Exceeded",
            )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Servicio gRPC no disponible: {e.details()}",
        )


@app.get("/sensores/{sensor_id}")
def leer_sensor(sensor_id: str):
    """Ruta síncrona: REST -> gRPC (Leer) con deadline."""
    try:
        with obtener_canal_grpc() as canal:
            stub = sensores_pb2_grpc.ControlSensoresStub(canal)
            respuesta = stub.Leer(
                sensores_pb2.LeerRequest(sensor=sensor_id),
                timeout=GRPC_DEADLINE_SEG,
            )
            return {
                "sensor": respuesta.sensor,
                "valor": respuesta.valor,
                "deadline_seg": GRPC_DEADLINE_SEG,
            }
    except grpc.RpcError as e:
        if e.code() == grpc.StatusCode.NOT_FOUND:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=e.details())
        if e.code() == grpc.StatusCode.INVALID_ARGUMENT:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=e.details())
        if e.code() == grpc.StatusCode.DEADLINE_EXCEEDED:
            raise HTTPException(
                status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                detail="gRPC Deadline Exceeded",
            )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Servicio gRPC inaccesible: {e.details()}",
        )


@app.post("/entornos", status_code=status.HTTP_201_CREATED)
def crear_entorno(req: CrearEntornoRequest):
    """Crea o actualiza un entorno (por ejemplo una jaula) con sus sensores."""
    try:
        return dominio.crear_o_actualizar_entorno(
            entorno_id=req.entorno_id,
            tipo=req.tipo,
            sensores=req.sensores,
            valores_iniciales=req.valores_iniciales,
        )
    except dominio.ErrorParametros as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@app.get("/entornos")
def listar_entornos():
    """Lista todos los entornos y los valores actuales de sus sensores."""
    return {"entornos": dominio.listar_entornos()}


@app.get("/entornos/{entorno_id}")
def consultar_entorno(entorno_id: str):
    """Consulta un entorno específico con su temperatura, humedad, presión y CO2."""
    try:
        return dominio.obtener_entorno(entorno_id)
    except dominio.ErrorDominio as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))


@app.post("/sensores/{sensor_id}/actualizar", status_code=status.HTTP_202_ACCEPTED)
def encolar_actualizacion(sensor_id: str, req: ActualizarRequest):
    """Ruta asíncrona: REST -> RabbitMQ (cola durable, mensaje persistente)."""
    if not sensor_id.strip() or str(req.valor).strip() == "":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="sensor_id y valor son obligatorios",
        )

    id_solicitud = str(uuid.uuid4())
    args = [sensor_id, str(req.valor)]
    mensaje = {
        "id_solicitud": id_solicitud,
        "op": "ACTUALIZAR",
        "args": args,
        "timestamp": time.time(),
    }

    try:
        dominio.registrar_operacion_pendiente(id_solicitud, "ACTUALIZAR", args)
        conexion = conectar(intentos=5, espera=1.0)
        canal = conexion.channel()
        declarar_cola(canal, COLA_NOMBRE)
        publicar(canal, COLA_NOMBRE, mensaje, persistente=True)
        conexion.close()
        return {
            "mensaje": "Operacion encolada exitosamente",
            "id_solicitud": id_solicitud,
            "estado": "PENDIENTE",
            "sensor": sensor_id,
            "valor": str(req.valor),
            "consultar_en": f"/operaciones/{id_solicitud}",
        }
    except Exception as e:
        dominio.completar_operacion(id_solicitud, "ACTUALIZAR", args, error=str(e))
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Broker RabbitMQ no disponible para encolar: {e}",
        )


@app.get("/operaciones/{id_solicitud}")
def consultar_operacion(id_solicitud: str):
    """Consulta el estado y resultado posterior de una operación asíncrona."""
    try:
        return dominio.obtener_operacion(id_solicitud)
    except dominio.ErrorDominio as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))


@app.get("/operaciones")
def listar_todas_operaciones():
    """Lista las operaciones asíncronas registradas."""
    return {"operaciones": dominio.listar_operaciones()}