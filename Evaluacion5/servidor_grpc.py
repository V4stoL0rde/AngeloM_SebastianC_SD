"""servidor_grpc.py, servidor síncrono interno del servicio de Sensores IoT."""
import concurrent.futures
import os
import time

import grpc

import dominio
import sensores_pb2
import sensores_pb2_grpc

PUERTO = os.environ.get("GRPC_PUERTO", "50051")
SIMULAR_DEMORA_SEG = float(os.environ.get("SIMULAR_DEMORA_SEG", "0"))


def log(msg):
    hora = time.strftime("%H:%M:%S")
    print(f"[{hora}] [grpc_server] {msg}", flush=True)


class ControlSensoresServicer(sensores_pb2_grpc.ControlSensoresServicer):

    def Leer(self, request, context):
        log(f"RPC Leer solicitada para sensor '{request.sensor}'")
        if SIMULAR_DEMORA_SEG > 0:
            time.sleep(SIMULAR_DEMORA_SEG)
        try:
            res = dominio.leer(request.sensor)
            return sensores_pb2.SensorResponse(sensor=res["sensor"], valor=str(res["valor"]))
        except dominio.ErrorDominio as e:
            context.abort(grpc.StatusCode.NOT_FOUND, str(e))
        except dominio.ErrorParametros as e:
            context.abort(grpc.StatusCode.INVALID_ARGUMENT, str(e))

    def Listar(self, request, context):
        log("RPC Listar solicitada")
        if SIMULAR_DEMORA_SEG > 0:
            time.sleep(SIMULAR_DEMORA_SEG)
        data = dominio.listar()
        return sensores_pb2.ListarResponse(sensores={k: str(v) for k, v in data.items()})


def servir():
    servidor = grpc.server(concurrent.futures.ThreadPoolExecutor(max_workers=10))
    sensores_pb2_grpc.add_ControlSensoresServicer_to_server(ControlSensoresServicer(), servidor)
    servidor.add_insecure_port(f"0.0.0.0:{PUERTO}")
    servidor.start()
    log(f"Servidor gRPC listo en puerto {PUERTO}")
    servidor.wait_for_termination()


if __name__ == "__main__":
    servir()