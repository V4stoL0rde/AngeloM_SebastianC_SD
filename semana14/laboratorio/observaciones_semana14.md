# Semana 14, observaciones del laboratorio (Guía N°6)

Equipo ________AngeloM_SebastianC____________  Dominio _________Sensores IoT___________  Fecha 27-11-2026

Integrantes _______________Angelo Muñoz, Sebastián Cárcamo_______________________________________________

## Paso 2. Filtrado por tópico con el dominio propio

Claves de ruteo de nuestro dominio, con la forma `<dominio>.<operacion>.<objeto>`

| Suscriptor | Claves de enlace (CLAVES) | Cola (temporal o durable) |
|---|---|---|
| auditoria | `#` | durable, `auditoria` |
| actualizaciones | `sensores.actualizar.*` | temporal |
| temperatura | `sensores.*.temperatura` | temporal |

Antes de publicar, anoten qué suscriptor creen que recibe cada evento (sí o no). Después anoten lo que vieron.

| Clave publicada | auditoria (predicción / visto) | actualizaciones (predicción / visto) | temperatura (predicción / visto) |
|---|---|---|---|
| `sensores.actualizar.temperatura` | si / si | si / si | si / si |
| `sensores.leer.humedad` | si / si | no / no | no / no |
| `sensores.actualizar.presion` | si / si | si / si | no / no |
| `sensores.leer.temperatura` | si / si | no / no | si / si |

Evento publicado cuando nadie estaba suscrito. ¿Qué mostró `evento.py` y por qué?

>el exchange lo descarta porque no hay colas enlazadas a ese tópico.

## Paso 3. Falla provocada, suscriptores apagados

Publicamos __3__ eventos con los dos suscriptores detenidos.

| Suscriptor | Tipo de cola | Eventos recibidos al volver |
|---|---|---|
| auditoria | durable | 3 |
| actualizaciones | temporal | 0 |

Expliquen la diferencia usando las palabras transiente y persistente (Tanenbaum, cap. 4).

>La comunicación persistente retiene el mensaje en el intermediario (cola durable) hasta que pueda entregarse al receptor. Por eso cuando volvemos auditoria recuperamos los 3 eventos. En el comportamiento transiente no se garantiza que el mensaje se guarde si el receptor no está disponible/activo en ese momento para su consumo. Las entregas que se producen mientras estaba caído se pierden.

## Paso 4. Flujo continuo, línea base

| Escenario | Recibidas | Perdidas | Latencia media (ms) | Latencia p95 (ms) | Jitter final (ms) |
|---|---|---|---|---|---|
| base | 600 | 0 | 1.1 | 2.1 | 0.4 |

## Paso 5. Falla provocada en el flujo, monitor pausado 5 segundos

| Escenario | FRESCURA_MS | Recibidas | Perdidas | Latencia media (ms) | Latencia p95 (ms) | Latencia máx (ms) | Jitter máx (ms) |
|---|---|---|---|---|---|---|---|
| pausa | 0 | 600 | 0 | 462.5 | 3778.8 | 5221.7 | 326.6 |
| pausa_frescura | 500 | 506 | 94 | 16.7 | 1.7 | 5240.2 | 604.1 |

¿Por qué la latencia máxima casi no cambia entre los dos escenarios, aunque la media y el p95 bajan mucho?

>Esto ocurre porque al desbloquear (unpause) el monitor después de la pausa de 5 segundos, el primer mensaje que se puede procesar tiene todo el tiempo de pausa acumulado (~5000ms) en ambos casos. Con FRESCURA_MS=500 podemos evitar esto y los mensajes que vengan después serán frescos. De esta manera conseguimos reducir de forma drástica la media y el p95.

## Preguntas de cierre

1. En nuestro dominio, ¿qué datos se comportan como mensajes (cada uno importa) y cuáles como flujo (solo importa el más reciente)? Den un ejemplo de cada uno.

>Estos pueden comportarse como mensajes o como flujo. Los eventos de auditoria, de calibracion o de alerta/cambio de estado discreto (ej. sensores.actualizar.umbral_alerta) se modelan como mensajes (cada evento que sucede es importante). Las telemetrias en tiempo continuo (con periodo fijo) (ej. temperatura medida cada 50 ms) se modelan como flujo (para monitoreo en tiempo real interesa el ultimo valor actual).

2. Si mañana se agrega un nuevo consumidor de nuestros eventos, ¿qué hay que cambiar en el publicador? Justifiquen con el desacoplamiento de pub/sub.

>En el publicador (evento.py) no tenemos que hacer ningún cambio. Por el hecho de que pub/sub sobre topic exchange tiene desacoplamiento espacial, temporal y de sincronización, sólo tenemos que publicar en el exchange (con la clave de tópicos correspondiente). El nuevo consumidor declara su propia cola y bindings de manera autónoma.

3. ¿Qué parte de este laboratorio van a usar en la presentación del 4 de diciembre?

>Usamos topología (topic exchange) para eventos del dominio. Además diferenciamos entre suscripciones duraderas y temporales de cara a caídas de nodos. Medimos latencia, jitter y frescura de cara a pausas.
