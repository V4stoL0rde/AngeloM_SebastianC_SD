# Laboratorio N°7 · Observaciones (semana 16)

Equipo: AngeloM_SebastianC
Integrantes:Angelo Muñoz, Sebastian Carcamo

## Paso 1 y 2 · Con coordinador y sin exclusión mutua

| Corrida | SIN_LOCK | CERCA | CONGELAR_EN | Valor final | Esperado | Rechazadas | Arriendos vencidos |
|---|---|---|---|---|---|---|---|
| 1 · con coordinador | 0 | 0 | 0 | 60 | 60 | 0 | 0 |
| 2 · sin exclusión mutua | 1 | 0 | 0 | 20 | 60 | 0 | 0 |

Por qué en la corrida 2 se pierden actualizaciones, en sus palabras y con una línea del log de `recurso` que lo muestre.
> Con `SIN_LOCK=1`, los workers leen el contador, esperan `PAUSA` y escriben `valor + 1` sin pedir permiso al coordinador. Cuando dos workers leen el mismo valor (por ejemplo `20`), ambos intentan escribir `21` y se pisan entre sí, perdiéndose incrementos. Línea del log de `recurso`:
> `sd_recurso | 15:19:02 [recurso] OJO worker_2 escribió 20 sobre 20, se perdió 1 actualización`

En qué se parece y en qué se diferencia de la carrera entre hilos de la semana 6.

>Se parece en que ocurre una condición de carrera sobre una sección crítica no protegida (leer, sumar y escribir un recurso compartido). Se diferencia en que en la semana 6 los hilos compartían memoria dentro de un mismo proceso (un `Lock` local bastaba), mientras que aquí los procesos/contenedores están separados en red y un `Lock` local de Python no coordina distintos nodos.

## Paso 3 · Fallas en la exclusión mutua

| Corrida | SIN_LOCK | CERCA | CONGELAR_EN | Valor final | Esperado | Rechazadas | Arriendos vencidos |
|---|---|---|---|---|---|---|---|
| 3 · congelado sin cerca | 0 | 0 | 5 | 20 | 60 | 0 |1  |
| 4 · congelado con cerca | 0 | 1 | 5 | 60 | 60 | 1 | 1 |

Predicción antes de la corrida 3 (qué creían que iba a pasar).

>Al congelarse `worker_1` durante 8 s con el permiso en la mano (arriendo de 3 s), el arriendo vencerá antes de que despierte, el coordinador entregará el permiso a otros workers y, al despertar sin token de cerca, `worker_1` escribirá un valor atrasado pisando avances posteriores.

Qué pasó realmente. Peguen las líneas de `worker_1` y de `recurso` que lo muestran.

```
Corrida 3a (sin cerca):
sd_worker_1 | 15:20:31 [worker_1] me CONGELO 8 s con el permiso en la mano (token 5), después de leer 4
sd_coordinador | 15:20:34 [coordinador] ARRIENDO VENCIDO de worker_1 (token 5), el permiso queda libre
sd_worker_1 | 15:20:39 [worker_1] despierto y escribo 5, sin saber que mi arriendo pudo vencer
sd_recurso | 15:20:39 [recurso] OJO worker_1 escribió 5 sobre 44, se perdieron 40 actualizaciones

Corrida 3b (con CERCA=1):
sd_worker_1 | 15:21:21 [worker_1] me CONGELO 8 s con el permiso en la mano (token 27), después de leer 26
sd_coordinador | 15:21:24 [coordinador] ARRIENDO VENCIDO de worker_1 (token 27), el permiso queda libre
sd_worker_1 | 15:21:29 [worker_1] despierto y escribo 27, sin saber que mi arriendo pudo vencer
sd_recurso | 15:21:29 [recurso] RECHAZADA escritura de worker_1 con token 27, ya vi el 45
```

Caída del coordinador. Predicción, segundos que el sistema estuvo detenido y qué vieron los workers.

>Predicción: mientras el coordinador está caído, los workers no pueden obtener permisos nuevos y esperan/reintentan; al levantarlo de nuevo, continúa desde el último token guardado en disco y completa los 300 incrementos (3 workers x 100). Los workers registran que el coordinador no responde y reintentan hasta que vuelve, alcanzando el valor final de 300.

¿Por qué el token siguió creciendo después de reiniciar el coordinador? ¿Qué pasaría si partiera de nuevo en 1?

>Porque el coordinador guarda el último token en disco (token_coordinador.txt con flush y os.fsync) antes de entregarlo y lo lee al arrancar. Si volviera a partir en 1 tras un reinicio, podría entregar tokens que el recurso ya superó o que ya habían sido usados, perdiendo la monotonicidad del token de cerca y exponiendo el recurso a escrituras desactualizadas o ambiguas.

## Paso 4 · Elección de líder (Bully)

Predicción. Quién es líder al partir, quién después de matar `nodo3` y qué pasa cuando `nodo3` vuelve.

>Al partir asume nodo3 por tener el ID más alto (3). Al matar nodo3, los nodos vivos detectan la caída, el nodo con mayor ID entre los restantes (nodo2) asume como líder y, al volver nodo3, inicia elección por regresar y recupera el liderazgo al ser el mayor.

Segundos sin líder que midió `cliente_lider.py`
9.7 s sin líder (en la prueba al caer y volver a levantar nodo3).

Líneas del log que muestran la elección (de `nodo1` o `nodo2`)

```
sd_nodo1 | 15:27:09 [nodo1] el líder nodo3 NO RESPONDE
sd_nodo1 | 15:27:09 [nodo1] ELECCION, pregunto a los mayores [2, 3]
sd_nodo1 | 15:27:09 [nodo1] nodo2 contestó OK, espero su anuncio
sd_nodo1 | 15:27:17 [nodo1] nodo3 no responde
sd_nodo1 | 15:27:17 [nodo1] acepto a nodo2 como LÍDER
sd_nodo2 | 15:27:09 [nodo2] recibo ELECCION de nodo1, contesto OK y me hago cargo
sd_nodo2 | 15:27:09 [nodo2] ELECCION, pregunto a los mayores [3]
sd_nodo2 | 15:27:09 [nodo2] el líder nodo3 NO RESPONDE
sd_nodo2 | 15:27:17 [nodo2] nodo3 no responde
sd_nodo2 | 15:27:17 [nodo2] *** SOY EL LÍDER *** registrado como sd.equipo.lider
sd_nodo2 | 15:27:18 [nodo2] acepto a nodo3 como LÍDER
sd_nodo1 | 15:27:18 [nodo1] acepto a nodo3 como LÍDER
```

¿Qué pasa si además matan `nodo2` y queda solo `nodo1`? ¿Y si matan `nombres`?

>Si queda solo nodo1, pregunta a IDs mayores (no hay ninguno activo) y se proclama líder él mismo. Si cae nombres (Pyro5 NameServer), los nodos ya conectados conservan las direcciones conocidas en memoria (_conocidos) para seguir operando, pero los clientes nuevos que resuelvan por nombre no podrán ubicar al líder hasta que nombres vuelva y se re-registren los objetos.

## Paso 5 · Integración en el proyecto

Mecanismo elegido (exclusión mutua centraliza   a o elección de líder) y por qué.

> Escogimos **exclusión mutua centralizada con arriendo (*lease*) y token de cerca (*fencing token*)**. Este sistema provee la mejor protección para escrituras concurrentes sobre un estado compartido entre nodos. Además tiene ventajas evidentes al momento de hacer tests: controla el acceso a la operación crítica, evita que un nodo congelado o lento pueda sobreescribir información usando un viejo token y además mantiene el último token grabado en disco para continuar creciendo luego de un restart del coordinador.

Qué recurso u operación de su dominio protege, o qué hace el líder que no puede hacer más de un nodo a la vez.

> Garantizar la correcta actualización y mantenimiento del estado compartido entre los sensores de las jaulas, evitando que por tener múltiples workers o procesos puedan pisar alguna lectura o realizar una actualización fuera de tiempo (después de haber caducado el arrendamiento).

Falla que mostrarán en la Evaluación 6, qué esperan ver y cómo se recupera el sistema.

> **Falla a mostrar:** Congelamiento o pausa prolongada de un *worker* mientras tiene el permiso, superando el tiempo de arriendo (`ARRIENDO`).
> **Qué esperamos ver:** El coordinador da por vencido el arriendo, entrega el permiso con un token mayor al siguiente *worker* y, cuando el *worker* congelado despierta e intenta escribir con su token viejo, el recurso rechaza esa escritura manteniendo el estado consistente.
> **Cómo se recupera:** El *worker* cuya escritura fue rechazada vuelve a pedir un permiso vigente al coordinador, relee el estado actual y reintenta la operación sin perder consistencia.