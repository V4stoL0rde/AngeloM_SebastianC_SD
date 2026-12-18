# Comandos para la Demo en Vivo — Evaluación 6

## Secuencia Principal (en orden)

### 1. Levantar stack y verificar nodos en `sd_net`
```powershell
docker compose up -d --build --scale worker=2
docker compose ps
```

### 2. Estado inicial y coordinador remoto
```powershell
docker compose exec cliente python cliente.py listar
docker compose exec cliente python cliente.py coordinador
```

### 3. Cola durable + workers escalados (reparto y deduplicación)
> **Predicción:** Se reparten las 6 lecturas entre los workers y se aplican con `ack` manual sin duplicados.

```powershell
docker compose exec cliente python cliente.py encolar jaula-01 temperatura 11.8 --n 6
docker compose logs --tail=25 worker
```

### 4. Objeto por referencia (`LoteLecturasJaula`) y cierre explícito
> **Predicción:** Al confirmar el lote se desregistra el objeto remoto; la siguiente consulta responde `ciclo cerrado`.

```powershell
docker compose exec cliente python cliente.py lote jaula-01 oxigeno:9.1 salinidad:32.4
```

### 5. Falla provocada: rechazo por `fencing token` obsoleto
> **Predicción:** Vencido el arriendo de 3 s, el nuevo token gana y la escritura vieja queda rechazada.

```powershell
docker compose exec cliente python cliente.py falla-token --esperar-arriendo 3.2
```

---

## Caída en vivo (worker + reentrega)
```powershell
docker compose exec cliente python cliente.py encolar jaula-01 salinidad 33.0 --n 4
docker compose stop worker
docker compose up -d --scale worker=2
docker compose logs --tail=25 worker
```