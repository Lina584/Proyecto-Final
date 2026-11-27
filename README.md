# Sistema logístico de monedas inteligentes

Universidad Militar Nueva Granada (UMNG)

Autores: Lina María Moreno Ospina y Bryan Andrey Martinez Montaño.

Una moneda nueva avanza por una banda, se detiene frente a una compuerta, una cámara le toma una foto y un
programa de visión computacional decide si es **moneda** o **no moneda**. Una ESP32 abre un servo-compuerta
solo si es moneda; el resultado se ve en la terminal del computador.

> **Chat del proyecto:** pestaña "Asistente" del dashboard (`dashboard/dashboard_streamlit.py`) o la página
> `chatbot/chat_proyecto.html`. Responde preguntas sobre todo lo que dice este README. Ver la [sección 10](#10-chat-asistente-del-proyecto).

## Videos

- [Video del funcionamiento](https://youtu.be/xipJipqpfAg)
- [Video del chatbot](https://youtu.be/xjrG62ixGA0)
- [Video de la interfaz funcionando con el reconocimiento](https://youtu.be/Q52fmZiJ-X0)

---

## 1. Qué hace el sistema

1. La banda (se enciende con un interruptor) lleva las monedas hacia la compuerta.
2. Un sensor infrarrojo detecta que llegó un objeto y la ESP32 espera 0,8 s a que quede quieto.
3. La ESP32 avisa por USB (`LISTO`). El computador pide una foto al celular, la analiza y responde `M` o `N`.
4. **Moneda (`M`):** el servo abre la compuerta, la moneda pasa y la compuerta se cierra.
5. **No moneda (`N`) o sin respuesta en 15 s:** la compuerta queda cerrada y el objeto
   se retira a mano. Nunca se deja pasar por duda.

Alcance actual: **solo monedas nuevas colombianas** ($50, $100, $200, $500 y $1000).

## 2. Arquitectura

```mermaid
flowchart LR
  B[Banda manual<br/>interruptor] --> IR[Sensor IR FC-51<br/>GPIO32]
  IR --> E[ESP32 compuerta]
  E -- "LISTO (USB 115200)" --> PC[Computador<br/>Python + OpenCV]
  CEL[Celular Android<br/>IP Webcam] -- "foto /shot.jpg (Wi-Fi)" --> PC
  PC -- "M o N" --> E
  E --> S[Servo compuerta<br/>GPIO18]
```

| Parte | Qué es | Qué hace |
|---|---|---|
| Banda | motor DC + interruptor | lleva las monedas; se apaga o enciende a mano |
| Sensor IR FC-51 | GPIO32 (LOW = objeto) | avisa que llegó algo a la compuerta |
| ESP32 (Dev Module, COM4) | `firmware/estacion_manual/` | máquina de estados, servo y diálogo con el computador |
| Servo | GPIO18 | compuerta: 0° cerrada, 90° abierta |
| Celular Android | app IP Webcam | cámara fija mirando hacia abajo |
| Computador | `vision/reconocimiento_monedas.py` | toma la foto, decide y responde por serial |

## 3. Cómo decide si es moneda

Un objeto es **MONEDA** solo si cumple todo lo siguiente:

1. **Es un disco:** se detecta por su borde circular (transformada de Hough de OpenCV) dentro de la zona de inspección.
2. **Tamaño:** su diámetro está entre 16 y 28 mm (se mide con la escala px/mm de la calibración).
3. **Color metálico:** dorado/cobrizo (matiz y saturación) o plateado con relieve.
4. **Sin agujero:** el centro no deja ver la banda.

Si falla algo, el programa dice el motivo (`motivos_rechazo`). En modo automático solo se envía `M` si hay
**exactamente una** moneda válida en la zona; los demás objetos pequeños rechazados no cuentan.

Diámetros de referencia (Banco de la República; conviene verificarlos con pie de rey):

| Moneda nueva | $50 | $100 | $200 | $500 | $1000 |
|---|---|---|---|---|---|
| Diámetro | 17,0 mm | 20,3 mm | 22,4 mm | 23,7 mm | 26,7 mm |

## 4. Conexiones de la ESP32 de la compuerta

| Función | GPIO | Nota |
|---|---|---|
| Servo (señal) | 18 | 5 V externos; GND común con la ESP32 |
| Sensor IR FC-51 (salida) | 32 | `INPUT_PULLUP`; LOW = hay objeto |

La banda no usa pines: la controla un interruptor (ver [problemas](#7-problemas-que-hubo-y-cómo-se-resolvieron)).

## 5. Instalación y uso

### 5.1 Una sola vez
```
pip install opencv-python numpy pyserial
```
Arduino IDE: placa **ESP32 Dev Module**; librería **ESP32Servo**.
Sube `firmware/estacion_manual/estacion_manual.ino` a la ESP32 (puerto COM4 en el equipo de Lina).
Prueba en el Monitor Serie (115200): `a` abre la compuerta, `c` la cierra, `i` lee el sensor IR.

### 5.2 Cámara (celular)
1. Instalar **IP Webcam** (Android). Resolución 640x480 a 1280x720, calidad 50–60.
2. Pulsar **Start server** y anotar la dirección (`http://192.168.1.XX:8080`). Celular y computador en la misma red.
3. Fijar el celular **arriba, mirando hacia abajo**, sobre el punto donde se detiene la moneda. Luz uniforme y sin reflejos.
4. Probar en el navegador: `http://IP:8080/shot.jpg` debe mostrar la foto completa.

### 5.3 Calibrar (primera vez, y cada vez que se mueva el celular o cambie la resolución)
```
python reconocimiento_monedas.py --url http://IP:8080/shot.jpg --config config_celular.json --elegir-roi
python reconocimiento_monedas.py --url http://IP:8080/shot.jpg --config config_celular.json --calibrar 22.4
```
El primero dibuja con el mouse la zona de inspección (recuadro azul). El segundo usa **una sola moneda de $200 nueva**
(22,4 mm) quieta en la zona para obtener los píxeles por milímetro.

### 5.4 Probar el reconocimiento sin la ESP32
```
python reconocimiento_monedas.py --url http://IP:8080/shot.jpg --config config_celular.json --disparo
```
Tecla `c` = tomar foto y analizar, `s` = guardar la última foto en `muestras/`, `q` = salir.

### 5.5 Sistema completo
Cerrar el Monitor Serie de Arduino (ocupa el puerto) y correr:
```
python reconocimiento_monedas.py --url http://IP:8080/shot.jpg --config config_celular.json --serie COM4
```
Encender la banda y poner monedas. Más detalle en [`vision/USO.md`](vision/USO.md).

## 6. Cómo cambió el diseño

| Etapa | Decisión | Motivo |
|---|---|---|
| 1 | Clasificar por **separador mecánico** de diámetros con sensores IR, en lugar de celda de carga | la celda de carga era muy complicada |
| 2 | Banda en dos tramos (clasificar y transportar vasos) y **dron** recolector | corrección del profesor |
| 3 | ESP32-CAM sobre la banda + servo que expulsa lo que no es moneda | detectar moneda vs. objeto |
| 4 | El servo pasa a ser una **compuerta** en la estación de la cámara | la banda es muy alta para expulsar objetos |
| 5 | **Solo monedas nuevas** | no se lograba separar antiguas de nuevas (en particular $500) |
| 6 | **Banda manual** con interruptor | el puente H L298N no funcionó |
| 7 | **Celular** como cámara | la ESP32-CAM dejó de arrancar |
| 8 | Detección por **borde circular** en vez de por brillo | la moneda tenía casi el brillo de la banda oscura |

## 7. Problemas que hubo y cómo se resolvieron

| Problema | Causa | Solución |
|---|---|---|
| Video de la ESP32-CAM a 0,4–2 fps, "Stream ends prematurely" | Wi-Fi débil y poca alimentación | pasar a fotos sueltas (`/capture`), acercarse al router |
| `Brownout detector was triggered` | la cámara pedía más corriente de la que daba el USB | alimentación externa de 5 V |
| Error HTTP 500 / tiempos agotados al tomar fotos | resolución XGA con calidad alta | VGA y calidad 12 |
| Monedas poco brillantes salían "no parece metálico" | umbrales de color muy exigentes | umbrales relajados |
| El cambio de umbrales no hacía efecto | el `.json` los guardaba y pisaba al `.py` | el json guarda solo calibración, zona y resolución |
| Modo automático siempre respondía `N` | exigía exactamente 1 objeto y cualquier mancha contaba | se exige exactamente 1 **moneda**; lo demás se ignora |
| La ESP32 marcaba NO MONEDA aunque fuera moneda | la foto por Wi-Fi tardaba más de los 8 s de espera | espera de 15 s, foto con 8 s de espera y 3 reintentos |
| `PermissionError(13)` en el puerto serial | Monitor Serie abierto o puerto cambiado | cerrar el Monitor Serie; revisar el COM en el Administrador de dispositivos |
| Motor de la banda sin girar con el L298N (solo pitido) | no se encontró la causa; el motor sí giraba conectado directo a la fuente | se descartó el L298N; banda manual con interruptor |
| ESP32-CAM: `frame buffer malloc failed` al arrancar (PSRAM "OK") | no se logró resolver | se usó el celular como cámara |
| Foto del celular llegaba cortada | el Wi-Fi no alcanzaba a entregar la imagen | menor resolución y calidad, mejor conexión |
| Moneda detectada a medias, diámetro de 40 mm | separación por brillo: la moneda y la banda oscura tienen brillo parecido, y la sombra contaba como objeto | detección por borde circular (Hough) y verificación de color, tamaño y agujero |
| El IR marcaba `LISTO` sin objeto | sensibilidad del FC-51 muy alta | regular el tornillo del módulo y la dirección del sensor |

## 8. Estado actual

**Funciona** (probado en el montaje físico): el celular entrega la foto, el programa reconoce como moneda las monedas
nuevas probadas, la ESP32 abre la compuerta con una moneda y la deja cerrada con un objeto que no es moneda.

**Pendiente:**
- Pruebas repetidas con tabla de aciertos por denominación (usar [`pruebas/protocolo_pruebas.md`](pruebas/protocolo_pruebas.md)).
- Fijar la IP del celular en el router, porque cambia entre conexiones.
- Ajustar los ángulos del servo y la posición exacta del sensor IR.
- Integrar la compuerta con el conteo por denominación (`firmware/contador_monedas/`) y con el dashboard por MQTT.

**Limitaciones:** solo monedas nuevas; cámara y luz deben quedar fijas; la banda no se controla desde el computador;
una moneda a la vez; no se mide peso, así que una pieza falsa del mismo tamaño y color podría pasar.

## 9. Demostración con el dron (aparte del sistema de monedas)

Se hizo ingeniería inversa de la app **KY UFO** del dron (998 Brushless) para comprobar que puede controlarse desde
el computador. Con capturas de red (PCAPdroid en Android) se vio que el dron crea su propia red Wi-Fi
(`192.168.1.1`) y recibe por **UDP, puerto 7099**, paquetes de 21 bytes con checksum XOR, más un paquete *keepalive*.
`dron/dron_ky_ufo.py` envía las acciones despegar, aterrizar, derecha, izquierda y stop:

```
python dron_ky_ufo.py --accion despegar
```

Despegar, aterrizar y stop se validaron en el dron. El uso real del dron es con su control remoto físico, por seguridad.
Con el control remoto el sistema no ve los comandos; solo se podría ver el video (RTSP `rtsp://192.168.1.1:7070/webcam`
en VLC), que **no está verificado**. La ESP32 que se probó para conectarse al dron no logró unirse a su red y quedó en pausa.

## 10. Chat (asistente del proyecto)

El asistente responde preguntas sobre el proyecto usando solo la documentación escrita en
`chatbot/base_conocimiento.json` (38 temas: funcionamiento, pines, cámara, calibración, problemas, dron, etc.).
No necesita internet ni claves, y si no sabe algo lo dice.

- **Dentro del dashboard:** `streamlit run dashboard/dashboard_streamlit.py` → pestaña *Asistente del proyecto*.
  Si la ESP32 (o `simulador_esp32.py`) publica por MQTT, también contesta "¿cuántas monedas van?" con los datos en vivo.
- **En la terminal:** `python chatbot/asistente.py`
- **En el navegador, sin instalar nada:** abrir `chatbot/chat_proyecto.html`.

Ejemplos: *¿Cómo decide si es moneda? · ¿Por qué no se usa la ESP32-CAM? · ¿Qué pines usa la ESP32? · ¿Qué hago si no detecta la moneda?*

Para agregar conocimiento, añade una entrada (`id`, `titulo`, `claves`, `respuesta`) a `base_conocimiento.json`
y vuelve a generar `chat_proyecto.html` (la página lleva la base copiada dentro).


## 11. Fuentes
Banco de la República: fichas de las monedas de [$100](https://banrep.gov.co/es/billetes-monedas/moneda-100-pesos),
[$200](https://www.banrep.gov.co/en/banknotes-coins/200-peso-coin) y [$500](https://banrep.gov.co/es/billetes-monedas/moneda-500-pesos),
y [resolución BJD 22 de 2012](https://www.banrep.gov.co/sites/default/files/reglamentacion/archivos/bjd_22_2012.pdf).
Herramientas: OpenCV (transformada de Hough para círculos), Arduino-ESP32, ESP32Servo, LiquidCrystal I2C, IP Webcam, Streamlit.
