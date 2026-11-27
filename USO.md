# Reconocimiento de monedas — cómo usarlo

> **Versión actual del sistema:** la cámara es un celular con la app IP Webcam (`--url http://IP:8080/shot.jpg`),
> con `--config config_celular.json`, `--disparo` (c = foto y análisis) y `--serie COM4` (modo automático con la ESP32).
> La ESP32-CAM de las secciones de abajo ya no se usa. Ver el README principal, secciones 5 y 7.


## Instalar
```
pip install opencv-python numpy
pip install paho-mqtt        # sólo si va a publicar por MQTT
```

## 1. Montaje de la cámara (lo que más influye en el resultado)
- Cámara **fija, mirando hacia abajo**, siempre a la misma altura.
- Fondo **liso, mate y de color distinto al de las monedas** (cartulina blanca o negra; evitar superficies brillantes).
- Luz **difusa y constante** (sin sombras ni reflejos fuertes sobre las monedas).
- Una sola moneda o botón por zona de inspección.

## 2. ESP32-CAM como fuente de imagen
1. Arduino IDE → Archivo → Ejemplos → ESP32 → Camera → **CameraWebServer**.
2. Dejar activo sólo `#define CAMERA_MODEL_AI_THINKER`, escribir el SSID y la clave del Wi-Fi y cargar.
3. En el Monitor Serial aparece la IP, por ejemplo `192.168.1.50`. La foto actual está en `http://192.168.1.50/capture`.

## 3. Calibrar (una vez, y cada vez que se mueva la cámara)
Poner **una sola moneda de $200 nueva** (22,4 mm) en la zona de inspección:
```
python reconocimiento_monedas.py --url http://192.168.1.50/capture --calibrar 22.4
```
(con webcam: `--camara 0`; con una foto: `--imagen foto.jpg`). Guarda los píxeles por milímetro en `config_vision.json`.

## 4. Reconocer
```
python reconocimiento_monedas.py --stream http://192.168.1.50:81/stream   # ESP32-CAM, video continuo (recomendado)
python reconocimiento_monedas.py --url http://192.168.1.50/capture        # ESP32-CAM, foto por foto (más lento)
python reconocimiento_monedas.py --camara 0
python reconocimiento_monedas.py --imagen foto.jpg
```
- Verde = moneda (con diámetro y denominación posible). Rojo = no es moneda (con el motivo).
- Teclas: `q` salir · `s` guardar muestra · `espacio` imprimir la decisión en JSON.
- `--elegir-roi` te deja dibujar con el mouse la zona de inspección (queda guardada). `--roi x,y,ancho,alto` hace lo mismo escribiendo los números.
- `--mqtt broker.hivemq.com` publica cada decisión en `unimilitar/linamoreno/sistemamonedas/vision`.

## 5. Cómo decide
Un objeto es **moneda** sólo si cumple todo:
1. Forma circular (circularidad ≥ 0,85).
2. Diámetro entre 16 y 28 mm.
3. Sin agujeros (un agujero deja ver el fondo a través del objeto).
4. Color metálico (dorado/cobrizo o plateado con relieve).

Si falla cualquiera, es "no moneda" y se indica el motivo. **Por defecto todo lo que no se reconoce como moneda se expulsa**: la ESP32 sólo deja pasar lo que la visión confirma.

La denominación se sugiere por diámetro (valores del Banco de la República). Como una moneda antigua puede medir casi lo mismo que una nueva (la $100 antigua mide 23,0 mm y la $200 nueva 22,4 mm), el script puede devolver **dos candidatas**. Distinguir antigua de nueva requiere fotos de tus monedas reales (ver abajo).

## 6. Ajustar con tus monedas reales
Los umbrales están en `config_vision.json` (se crea al calibrar). Si no reconoce bien:
- Una moneda buena sale como "no metálico": bajar `metal_sat_min_dorado` o `metal_std_min`.
- Un botón pasa como moneda: subir `circularidad_min` o revisar el color con la salida `color_info` del JSON.
- Se pierden objetos claros sobre fondo claro: bajar `umbral_fondo`.
- Una moneda se rechaza por "agujero": subir `agujero_tol_fondo` o bajar el brillo de la luz.

## 7. Muestras para antiguas vs nuevas
Para entrenar o ajustar el criterio, guardar fotos de cada tipo con la tecla `s`:
```
python reconocimiento_monedas.py --url http://192.168.1.50/capture --etiqueta 200_nueva
python reconocimiento_monedas.py --url http://192.168.1.50/capture --etiqueta 100_antigua
```
Los recortes quedan en `muestras/<etiqueta>/`. Con 30 a 50 fotos por tipo se puede decidir si basta una regla (diámetro y color) o hace falta entrenar una red pequeña.

## Probado y no probado
- Probado: con imágenes sintéticas (`generar_imagenes_prueba.py`) el script acierta 4 monedas y 2 botones.
- **No probado** con monedas, botones, cámara ni ESP32-CAM reales: los umbrales hay que ajustarlos con tus fotos.

## Novedades (diagnóstico de "reconoce mal" y "va lento")

- En pantalla aparece **camara: X fps**. Si es menor a ~8, el cuello de botella es la cámara/Wi‑Fi, no el script.
- Tecla **m**: mide la moneda que esté en la zona (promedio de varios cuadros) e imprime diámetro en px y mm.
- Si cambias la resolución de la cámara (QVGA ↔ VGA), el script avisa: hay que **volver a calibrar** y **volver a elegir la zona** (`--elegir-roi`).
