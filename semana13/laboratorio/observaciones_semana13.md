# Observaciones Semana 13, equipo ____________

Fecha 20-11-2026. Integrantes __________Angelo Muñoz, Sebastián Cárcamo____________

## Entorno

- CPU asignadas a Docker en el notebook donde se midió __12__
- Sistema operativo __Windows 11__

## Paso 2. Persistencia

- Mensajes publicados con el procesador apagado __20__
- Mensajes que llegaron después de reiniciar el broker __20__
- ¿Por qué no se perdieron? Nombren las dos condiciones que tuvieron que cumplirse.
    1. Que la cola esté declarada como durable (`durable=True`), de modo que sobreviva al reinicio del broker RabbitMQ.
    2. Que los mensajes se publiquen con modo de entrega persistente (`delivery_mode=2`), para que RabbitMQ los respalde en disco y no queden solo en memoria volátil.

## Paso 3. Reentrega

- Réplica que mataron __laboratorio-procesador-1__ e id del mensaje que tenía a medio procesar __9__
- ¿En qué réplica reapareció y con qué marca? 
    laboratorio-procesador-3  | [c56f90] recibido id=9 op=ACTUALIZAR (REENTREGADO) 
- Con AUTO_ACK=1, de 12 mensajes ¿cuántos terminaron? __4__ ¿Dónde quedaron los otros? 
    Los mensajes que ya habían sido recibidos por la réplica antes de matarla quedaron confirmados automáticamente (`auto_ack=True`) y descartados de la cola en RabbitMQ, por lo que no se reentregaron al caer el contenedor.
- ¿Qué semántica de la semana 11 (maybe, at-least-once, at-most-once) vieron en cada caso?
    Con `AUTO_ACK=0` (ack manual y reentrega al caer un consumidor): **at-least-once**, ya que un mensaje sin confirmar puede entregarse nuevamente a otra réplica.
    Con `AUTO_ACK=1` (confirmación inmediata al llegar al consumidor): **at-most-once**, porque si el proceso muere tras recibir/confirmar, el mensaje no se vuelve a entregar y puede perderse (y ante fallos sin certeza de entrega/reintento se asocia a **maybe**).

## Paso 4 y 5. Speedup

Peguen la tabla que imprime `graficar.py`.

```
  p  corridas    T(p) s    S(p)    E(p)  Karp-Flatt
  1         1     20.01    1.00    1.00           -
  2         1     11.57    1.73    0.86       0.156
  3         1      7.96    2.51    0.84       0.096
  4         1      6.48    3.09    0.77       0.098
```

- ¿Con cuántos workers deja de mejorar el tiempo?
    Hasta 4 workers el tiempo sigue bajando (de 20.01 s a 6.48 s), pero el margen de mejora se reduce notablemente al pasar de 3 a 4 workers (ahorra 1.48 s y el speedup pasa de 2.51 a 3.09, con eficiencia de 0.77), mostrando rendimientos decrecientes.
- ¿Coincide con la cantidad de CPU de Docker?
    En este caso, si Docker está asignada a 4 CPU (o menos) su comportamiento es coherente con dicho límite de recursos computacionales y con el factor no paralelo/sobrecarga de coordinación y cola (Karp-Flatt ~0.10 - 0.15), que hace que la eficiencia disminuya hasta 0.77 (p=4).