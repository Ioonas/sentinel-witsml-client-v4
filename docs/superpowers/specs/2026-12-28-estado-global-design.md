# Estado global visible · diseño (lote 3)

**Estado:** Aprobado el 2026-12-28.

## Intención

Hoy la ventana dice «Sin conexión al servidor» y muestra el uso de la cola. Un operador que mira otra sección no sabe si la fuente WITS0 sigue llegando, si el servidor WMLS responde, ni si los datos se están acumulando. El lote muestra ese estado en todo momento, sin cambiar de sección.

## Objetivos

- Ver de un vistazo, desde cualquier sección, si la fuente y el servidor están bien.
- Saber si llegan datos y hace cuánto llegó el último.
- Saber si los datos se acumulan o se pausaron por un error.

## No objetivos

- No agregar paneles nuevos ni cambiar el contenido de las secciones.
- No mostrar métricas históricas. Solo el estado actual.

## Propuesta

**Ubicación:** la barra de estado inferior, que ya existe. No se agrega una barra superior nueva.

De izquierda a derecha, en la barra inferior:

1. **Semáforo WITS0:** un punto y una palabra: «Recibiendo», «Sin datos» (más de 10 s sin trama), «Detenida», «Error».
2. **Semáforo WMLS:** «Conectado», «Sin conexión», «Error».
3. **Tramas/s y último dato:** «12 tramas/s · último hace 0,4 s». Se calcula con una ventana de 5 s.
4. **Cola:** el uso actual de la cola en disco, como hoy.
5. **Backpressure:** «Normal», «Acumulando» o «Pausado por error».
6. **Fijos a la derecha:** tema, IP local, versión del XSD, hora local UTC-06:00.

Los semáforos usan el color de estado y siempre llevan palabra, así que no dependen solo del color.

**Backpressure:**
- *Acumulando:* la cola crece durante 10 s seguidos.
- *Pausado por error:* un destino entró en espera por error (backoff exponencial, ya existente).
- *Normal:* ninguno de los dos.

## Decisiones tomadas

- **D1 (técnica):** los indicadores se alimentan de las señales que ya emiten los controladores; no se agrega un hilo nuevo. *Justificación:* el estado ya existe; solo falta mostrarlo.
- **D2 (técnica):** tramas/s se calcula en la ventana de 5 s, en el hilo de la interfaz. *Justificación:* con una trama por segundo el valor es estable y no cuesta nada.

## Decisiones aprobadas

- **Q1:** Los indicadores van en la barra inferior. No hay barra superior nueva.
- **Q2:** Los 10 s de «Sin datos» y de «Acumulando» son fijos, sin opción en Configuración.
- **Q3:** Tema e IP local se quedan en la barra inferior.

## Pruebas previstas

- Cada estado del semáforo WITS0 y WMLS con una señal simulada.
- Tramas/s con 5 tramas en 5 s devuelve 1.
- Backpressure pasa a «Acumulando» a los 10 s de crecimiento y vuelve a «Normal» al vaciarse.
- Render en 1280×720 claro y oscuro: la barra no se corta ni se empalma.
