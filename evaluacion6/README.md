# Monitoreo de Sensores en Jaulas de Acuicultura — Evaluación 6

Aplicación distribuida orientada a objetos en Python sobre la red `sd_net`,
integrando Pyro5 (NameServer, objetos remotos y objeto por referencia con ciclo
de vida explícito), RabbitMQ (cola durable con múltiples workers) y exclusión
mutua centralizada con arriendo (*lease*) y *fencing token*.

## Levantar y probar en tres comandos

```bash
docker compose up -d --build --scale worker=2
docker compose exec cliente python cliente.py encolar jaula-01 temperatura 11.8 --n 6
docker compose exec cliente python cliente.py lote jaula-01 oxigeno:9.1 salinidad:32.4