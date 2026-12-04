"""api.py, REST API Gateway (FastAPI) para el dominio de Sensores IoT."""
import os
import time
import uuid
from fastapi import FastAPI, HTTPException, status
from pydantic import BaseModel

import grpc
import sensores_pb2
import sensores_pb2_grpc
from cola import conectar, declarar_cola, nombre_cola, publicar

GRPC_HOST = os.environ.get("GRPC_HOST", "grpc_server")
GRPC_PUERTO = os.environ.get("GRPC_PUERTO", "50051")
COLA_NOMBRE = nombre_cola(os.environ.get("COLA", "operaciones_sensores"))
DEADLINE_SEG = 5.0

app = FastAPI(title="API Gateway Sensores IoT - Ev5")


class ActualizarRequest(BaseModel):
    valor: str


def obtener_canal_grpc():
    return grpc.insecure_channel(f"{GRPC_HOST}:{GRPC_PUERTO}")


@app.get("/sensores")
def listar_sensores():
    """Ruta síncrona: REST -> gRPC (Listar) con Deadline."""
    try:
        with obtener_canal_grpc() as canal:
            stub = sensores_pb2_grpc.ControlSensoresStub(canal)
            respuesta = stub.Listar(sensores_pb2.ListarRequest(), timeout=DEADLINE_SEG)
            return {"sensores": dict(respuesta.sensores)}
    except grpc.RpcError as e:
        if e.code() == grpc.StatusCode.DEADLINE_EXCEEDED:
            raise HTTPException(status_code=status.HTTP_504_GATEWAY_TIMEOUT, detail="gRPC Deadline Exceeded")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Servicio gRPC no disponible: {e.details()}",
        )


@app.get("/sensores/{sensor_id}")
def leer_sensor(sensor_id: str):
    """Ruta síncrona: REST -> gRPC (Leer) con Deadline."""
    try:
        with obtener_canal_grpc() as canal:
            stub = sensores_pb2_grpc.ControlSensoresStub(canal)
            respuesta = stub.Leer(sensores_pb2.LeerRequest(sensor=sensor_id), timeout=DEADLINE_SEG)
            return {"sensor": respuesta.sensor, "valor": respuesta.valor}
    except grpc.RpcError as e:
        if e.code() == grpc.StatusCode.NOT_FOUND:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=e.details())
        if e.code() == grpc.StatusCode.DEADLINE_EXCEEDED:
            raise HTTPException(status_code=status.HTTP_504_GATEWAY_TIMEOUT, detail="gRPC Deadline Exceeded")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Servicio gRPC inaccesible: {e.details()}",
        )


@app.post("/sensores/{sensor_id}/actualizar", status_code=status.HTTP_202_ACCEPTED)
def encolar_actualizacion(sensor_id: str, req: ActualizarRequest):
    """Ruta asíncrona: REST -> RabbitMQ (Cola durable, mensaje persistente)."""
    id_solicitud = str(uuid.uuid4())
    mensaje = {
        "id_solicitud": id_solicitud,
        "op": "ACTUALIZAR",
        "args": [sensor_id, req.valor],
        "timestamp": time.time(),
    }
    try:
        conexion = conectar()
        canal = conexion.channel()
        declarar_cola(canal, COLA_NOMBRE)
        publicar(canal, COLA_NOMBRE, mensaje, persistente=True)
        conexion.close()
        return {
            "mensaje": "Operación encolada exitosamente",
            "id_solicitud": id_solicitud,
            "sensor": sensor_id,
            "valor": req.valor,
        }
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error encolando en RabbitMQ: {e}",
        )