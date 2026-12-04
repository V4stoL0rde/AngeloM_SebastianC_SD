"""topico.py, publicar y suscribirse a traves de un topic exchange de RabbitMQ."""
import json

import pika

from cola import log  # noqa: F401


def declarar_exchange(canal, nombre):
    """Declara un exchange de tipo topic y durable."""
    canal.exchange_declare(exchange=nombre, exchange_type="topic", durable=True)


def publicar_topico(canal, exchange, clave, cuerpo, persistente=True, obligatorio=False):
    """Publica un diccionario como JSON en el exchange con la clave de ruteo indicada."""
    propiedades = pika.BasicProperties(
        content_type="application/json",
        delivery_mode=2 if persistente else 1,
    )
    canal.basic_publish(
        exchange=exchange,
        routing_key=clave,
        body=json.dumps(cuerpo).encode("utf-8"),
        properties=propiedades,
        mandatory=obligatorio,
    )


def suscribir(canal, exchange, claves, cola="", frescura_ms=0):
    """Crea la cola del suscriptor, la enlaza a cada clave y devuelve su nombre."""
    argumentos = {"x-message-ttl": int(frescura_ms)} if frescura_ms and int(frescura_ms) > 0 else None
    if cola:
        r = canal.queue_declare(queue=cola, durable=True, arguments=argumentos)
    else:
        r = canal.queue_declare(queue="", exclusive=True, arguments=argumentos)
    nombre = r.method.queue
    for clave in claves:
        canal.queue_bind(queue=nombre, exchange=exchange, routing_key=clave)
    return nombre


def separar_claves(texto):
    """'a.*.c, x.#' -> ['a.*.c', 'x.#']"""
    return [c.strip() for c in texto.split(",") if c.strip()]