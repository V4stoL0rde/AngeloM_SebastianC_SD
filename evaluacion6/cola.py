"""Utilidades minimas para RabbitMQ usando pika en la red sd_net."""
import json
import os
import socket
import sys
import time

import pika

RABBIT_HOST = os.environ.get("RABBIT_HOST", "rabbitmq")
RABBIT_PUERTO = int(os.environ.get("RABBIT_PUERTO", "5672"))
RABBIT_USUARIO = os.environ.get("RABBIT_USUARIO", "guest")
RABBIT_CLAVE = os.environ.get("RABBIT_CLAVE", "guest")
PREFIJO = os.environ.get("PREFIJO", "")


def nombre_nodo():
    return os.environ.get("NOMBRE_NODO") or socket.gethostname()[:6]


def nombre_cola(base):
    base_limpio = str(base).strip()
    return f"{PREFIJO}{base_limpio}" if PREFIJO else base_limpio


def log(*partes):
    hora = time.strftime("%H:%M:%S")
    print(f"[{hora}] [{nombre_nodo()}]", *partes, flush=True)


def conectar(intentos=30, espera=2.0):
    parametros = pika.ConnectionParameters(
        host=RABBIT_HOST,
        port=RABBIT_PUERTO,
        credentials=pika.PlainCredentials(RABBIT_USUARIO, RABBIT_CLAVE),
        heartbeat=30,
        blocked_connection_timeout=30,
    )
    for i in range(1, intentos + 1):
        try:
            return pika.BlockingConnection(parametros)
        except pika.exceptions.AMQPConnectionError:
            log(f"broker no disponible en {RABBIT_HOST}:{RABBIT_PUERTO}, intento {i}/{intentos}")
            time.sleep(espera)
    log("no pude conectarme al broker")
    sys.exit(1)


def declarar_cola(canal, nombre):
    return canal.queue_declare(queue=nombre, durable=True)


def publicar(canal, cola, cuerpo, persistente=True):
    propiedades = pika.BasicProperties(
        content_type="application/json",
        delivery_mode=2 if persistente else 1,
    )
    canal.basic_publish(
        exchange="",
        routing_key=cola,
        body=json.dumps(cuerpo).encode("utf-8"),
        properties=propiedades,
    )


def leer(cuerpo):
    return json.loads(cuerpo.decode("utf-8"))


def env_bool(nombre, defecto="0"):
    return os.environ.get(nombre, defecto).strip().lower() in ("1", "true", "si", "sí", "yes")