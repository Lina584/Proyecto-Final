#!/usr/bin/env python3
"""
Reconocimiento de monedas con OpenCV - Sistema logístico de monedas inteligentes (UMNG)

Para cada objeto que ve la cámara decide:
  1) ¿es una moneda o no?  (tamaño, forma circular, agujeros, color/brillo metálico)
  2) ¿qué denominación podría ser? (por diámetro; ver advertencia de monedas antiguas)

Fuentes de imagen:
  --imagen foto.jpg                  una foto
  --camara 0                         cámara USB / webcam / celular como webcam
  --url http://IP_DE_LA_CAM/capture  ESP32-CAM (ejemplo CameraWebServer)

Primero hay que CALIBRAR la escala (píxeles por milímetro):
  python reconocimiento_monedas.py --camara 0 --calibrar 22.4
  (con UNA sola moneda de $200 nueva, de 22,4 mm, sola en la zona de inspección)

Teclas en modo cámara/URL:  q = salir   s = guardar muestra   espacio = imprimir decisión
"""
import argparse, collections, json, os, sys, threading, time, urllib.request
import cv2
import numpy as np

CONFIG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config_vision.json")

# Parámetros ajustables (se guardan en config_vision.json)
CONFIG = {
    "px_por_mm": None,          # se obtiene al calibrar
    "hough_param2": 25,         # sensibilidad de la deteccion de discos (menor = detecta mas)
    "umbral_sat": 25,           # diferencia minima de saturacion (color) frente al fondo
    "umbral_fondo": 15,         # diferencia mínima de brillo (0-255) entre objeto y fondo
    "agujero_tol_fondo": 20,    # un agujero muestra el fondo: su brillo debe ser similar al del fondo
    "diam_min_mm": 16.0,        # menor que $50 (17,0 mm)
    "diam_max_mm": 28.0,        # mayor que $1000 (26,7 mm)
    "circularidad_min": 0.85,   # 1.0 = círculo perfecto
    "area_min_px": 500,
    "area_max_frac": 0.25,      # objetos más grandes que esto (fracción de la zona) se ignoran: son el fondo
    "roi": None,                # zona de inspección [x, y, ancho, alto]; se guarda con --elegir-roi
    "agujero_frac_min": 0.01,   # un agujero ocupa entre 1 % y 25 % del área del objeto
    "agujero_frac_max": 0.25,
    "tolerancia_mm": 0.6,       # margen para sugerir denominación
    "metal_sat_min_dorado": 35, # saturación mínima para dorado/cobrizo
    "metal_hue_min": 5, "metal_hue_max": 42,   # matiz OpenCV (0-179) del dorado/cobrizo
    "metal_sat_max_plateado": 50,
    "metal_std_min": 6.0,       # variación de brillo (relieve) mínima para el plateado
}

# Diámetros oficiales en mm (Banco de la República). Verificar con pie de rey en tus monedas.
MONEDAS = [
    ("$50 nueva",   17.0), ("$100 nueva",  20.3), ("$200 nueva",  22.4),
    ("$500 nueva",  23.7), ("$1000 nueva", 26.7),
    ("$100 antigua", 23.0), ("$200 antigua", 24.4),
]


CLAVES_GUARDADAS = ("px_por_mm", "roi", "resolucion")   # lo único que viene del archivo json


def cargar_config():
    """Lee sólo la calibración y la zona; los umbrales siempre salen de este archivo .py."""
    if os.path.exists(CONFIG_PATH):
        with open(CONFIG_PATH) as f:
            guardado = json.load(f)
        for k in CLAVES_GUARDADAS:
            if k in guardado:
                CONFIG[k] = guardado[k]


def guardar_config():
    with open(CONFIG_PATH, "w") as f:
        json.dump({k: CONFIG.get(k) for k in CLAVES_GUARDADAS}, f, indent=2)


# ---------------------------------------------------------------- imagen
class LectorUltimoFrame:
    """Lee el video en un hilo aparte y guarda sólo el cuadro más reciente.
    Así el análisis nunca trabaja con imágenes viejas y no se acumula retraso."""
    def __init__(self, fuente):
        self.fuente = fuente
        self.cap = cv2.VideoCapture(fuente)
        try:
            self.cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        except Exception:
            pass
        self.frame = None
        self.activo = True
        self.marcas = collections.deque(maxlen=30)   # instantes de llegada de los cuadros
        self.lock = threading.Lock()
        threading.Thread(target=self._bucle, daemon=True).start()

    def _bucle(self):
        fallos = 0
        while self.activo:
            try:
                ok, f = self.cap.read()
            except Exception:          # el stream se cortó a medias (Wi-Fi débil)
                ok, f = False, None
            if ok:
                fallos = 0
                with self.lock:
                    self.frame = f
                    self.marcas.append(time.time())
            else:
                fallos += 1
                time.sleep(0.05)
                if fallos >= 40:       # ~2 s sin cuadros: reconectar
                    try:
                        self.cap.release()
                    except Exception:
                        pass
                    time.sleep(0.5)
                    self.cap = cv2.VideoCapture(self.fuente)
                    fallos = 0

    def leer(self):
        with self.lock:
            return None if self.frame is None else self.frame.copy()

    def fps(self):
        """Cuadros por segundo que realmente llegan de la cámara."""
        with self.lock:
            m = list(self.marcas)
        if len(m) < 2 or m[-1] - m[0] <= 0:
            return 0.0
        return (len(m) - 1) / (m[-1] - m[0])

    def cerrar(self):
        self.activo = False
        time.sleep(0.1)
        self.cap.release()


def obtener_frame(args, cap=None):
    if args.imagen:
        img = cv2.imread(args.imagen)
        if img is None:
            sys.exit(f"No se pudo leer la imagen: {args.imagen}")
        return img
    if args.url:
        ultimo = None
        for intento in range(3):               # el celular a veces tarda: reintenta
            try:
                with urllib.request.urlopen(args.url, timeout=8) as r:
                    datos = np.frombuffer(r.read(), dtype=np.uint8)
                img = cv2.imdecode(datos, cv2.IMREAD_COLOR)
                if img is not None:
                    return img
                ultimo = "la foto llego incompleta"
            except Exception as e:
                ultimo = str(e)
            print(f"  (intento {intento + 1}/3 fallo: {ultimo})")
            time.sleep(0.5)
        raise RuntimeError(f"No se pudo tomar la foto: {ultimo}")
    img = cap.leer()                      # cap es un LectorUltimoFrame
    if img is None:
        raise RuntimeError("Esperando el primer cuadro de video...")
    return img


def segmentar(gray, hsv=None):
    """Separa objetos del fondo. Un pixel es "objeto" si es MAS CLARO que el fondo (mediana) o MAS
    COLORIDO que el fondo (monedas doradas sobre banda oscura). Lo mas oscuro que el fondo se ignora:
    son sombras. Despues se cierran huecos para que la moneda quede en una sola pieza."""
    gray = cv2.GaussianBlur(gray, (7, 7), 0)
    fondo_gris = float(np.median(gray))
    g = gray.astype(np.float32)
    mask = (g - fondo_gris) > CONFIG["umbral_fondo"]
    if hsv is not None:
        sat = cv2.GaussianBlur(hsv[..., 1], (7, 7), 0).astype(np.float32)
        mask = mask | ((sat - float(np.median(sat))) > CONFIG["umbral_sat"])
    mask = mask.astype(np.uint8) * 255
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, k)
    k2 = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (11, 11))
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, k2)
    return mask, fondo_gris


# ------------------------------------------------------------ análisis
def clasificar_color(hsv, mask_disco):
    h = hsv[..., 0][mask_disco > 0]
    s = hsv[..., 1][mask_disco > 0]
    v = hsv[..., 2][mask_disco > 0]
    if h.size == 0:
        return "desconocido", False, {}
    hm, sm, vstd = float(np.median(h)), float(np.median(s)), float(np.std(v))
    c = CONFIG
    if c["metal_hue_min"] <= hm <= c["metal_hue_max"] and sm >= c["metal_sat_min_dorado"]:
        nombre, metalico = "dorado/cobrizo", True
    elif sm < c["metal_sat_max_plateado"] and vstd >= c["metal_std_min"]:
        nombre, metalico = "plateado", True
    else:
        nombre, metalico = "no metalico", False
    return nombre, metalico, {"matiz": round(hm, 1), "saturacion": round(sm, 1), "brillo_std": round(vstd, 1)}


def candidatas_por_diametro(d_mm):
    tol = CONFIG["tolerancia_mm"]
    cand = [(n, abs(d_mm - ref)) for n, ref in MONEDAS if abs(d_mm - ref) <= tol]
    return [n for n, _ in sorted(cand, key=lambda x: x[1])]


def circulos_hough(img, gray, hsv, fondo_gris, x, y):
    """Busca discos por su borde circular (funciona aunque la moneda tenga casi el mismo brillo
    que la banda). Devuelve objetos con el mismo formato que el analisis por contorno."""
    px_mm = CONFIG["px_por_mm"]
    if px_mm:
        rmin = int(CONFIG["diam_min_mm"] * 0.8 * px_mm / 2)
        rmax = int(CONFIG["diam_max_mm"] * 1.2 * px_mm / 2)
    else:
        rmin, rmax = 20, 200
    rmin = max(rmin, 12)
    g = cv2.GaussianBlur(gray, (9, 9), 2)
    c = cv2.HoughCircles(g, cv2.HOUGH_GRADIENT, dp=1.2, minDist=max(rmin, 30),
                         param1=80, param2=CONFIG["hough_param2"], minRadius=rmin, maxRadius=rmax)
    objs = []
    if c is None:
        return objs
    lab = cv2.cvtColor(img, cv2.COLOR_BGR2LAB).astype(np.float32)
    ab_fondo = np.median(lab[..., 1:].reshape(-1, 2), axis=0)
    for cx, cy, r in c[0][:5]:
        cx, cy, r = float(cx), float(cy), float(r)
        if cx - r < 1 or cy - r < 1 or cx + r > img.shape[1] - 1 or cy + r > img.shape[0] - 1:
            continue                                   # toca el borde de la zona: incompleto
        disco = np.zeros(gray.shape, np.uint8)
        cv2.circle(disco, (int(cx), int(cy)), int(r * 0.7), 255, -1)
        color, metalico, color_info = clasificar_color(hsv, disco)
        # agujero: el centro muestra la banda (mismo color, liso, mismo brillo)
        centro = np.zeros(gray.shape, np.uint8)
        cv2.circle(centro, (int(cx), int(cy)), max(3, int(r * 0.3)), 255, -1)
        gc = gray[centro > 0]
        dab = float(np.hypot(*(lab[centro > 0][:, 1:].mean(axis=0) - ab_fondo)))
        agujeros = 1 if (abs(float(gc.mean()) - fondo_gris) <= CONFIG["agujero_tol_fondo"]
                         and float(gc.std()) < 4.0 and dab < 3.0) else 0
        diam_px = 2 * r
        diam_mm = diam_px / px_mm if px_mm else None
        motivos = []
        if diam_mm is not None and not (CONFIG["diam_min_mm"] <= diam_mm <= CONFIG["diam_max_mm"]):
            motivos.append(f"tamaño fuera de rango ({diam_mm:.1f} mm)")
        if agujeros:
            motivos.append("tiene 1 agujero(s)")
        if not metalico:
            motivos.append(f"no parece metálico ({color})")
        es_moneda = len(motivos) == 0
        poli = cv2.ellipse2Poly((int(cx) + x, int(cy) + y), (int(r), int(r)), 0, 0, 360, 10)
        objs.append({
            "centro": (int(cx) + x, int(cy) + y), "radio_px": int(r),
            "es_moneda": es_moneda, "motivos_rechazo": motivos,
            "diametro_mm": round(diam_mm, 2) if diam_mm else None,
            "diametro_px": round(diam_px, 1), "circularidad": 1.0,
            "agujeros": agujeros, "color": color, "color_info": color_info,
            "candidatas": candidatas_por_diametro(diam_mm) if (es_moneda and diam_mm) else [],
            "contorno": poli.reshape(-1, 1, 2).astype(np.int32), "hough": True,
        })
    return objs


def analizar_contornos(frame, roi=None):
    """Devuelve la lista de objetos detectados con su decisión."""
    if roi:
        x, y, w, h = roi
        img = frame[y:y + h, x:x + w]
    else:
        x = y = 0
        img = frame
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    mask, fondo_gris = segmentar(gray, hsv)
    contornos, jerarquia = cv2.findContours(mask, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
    resultados = []
    if jerarquia is None:
        return resultados
    jerarquia = jerarquia[0]
    px_mm = CONFIG["px_por_mm"]

    for i, cnt in enumerate(contornos):
        if jerarquia[i][3] != -1:            # sólo contornos exteriores
            continue
        area = cv2.contourArea(cnt)
        if area < CONFIG["area_min_px"]:
            continue
        if area > CONFIG["area_max_frac"] * img.shape[0] * img.shape[1]:
            continue                           # demasiado grande: es el fondo, no un objeto
        bx, by, bw, bh = cv2.boundingRect(cnt)
        if bx <= 1 or by <= 1 or bx + bw >= img.shape[1] - 1 or by + bh >= img.shape[0] - 1:
            continue                           # toca el borde de la zona: está incompleto
        per = cv2.arcLength(cnt, True)
        circ = 4 * np.pi * area / (per * per) if per > 0 else 0
        (cx, cy), r = cv2.minEnclosingCircle(cnt)
        diam_px = np.sqrt(4 * area / np.pi)
        diam_mm = diam_px / px_mm if px_mm else None

        # agujeros: contornos hijos de tamaño razonable
        agujeros, hijo = 0, jerarquia[i][2]
        while hijo != -1:
            a_h = cv2.contourArea(contornos[hijo])
            frac = a_h / area
            if CONFIG["agujero_frac_min"] <= frac <= CONFIG["agujero_frac_max"]:
                interior = np.zeros(gray.shape, np.uint8)
                cv2.drawContours(interior, [contornos[hijo]], -1, 255, -1)
                gris_int = float(gray[interior > 0].mean())
                if abs(gris_int - fondo_gris) <= CONFIG["agujero_tol_fondo"]:
                    agujeros += 1      # se ve el fondo a través del objeto: es un agujero
            hijo = jerarquia[hijo][0]

        # color/brillo dentro del 70 % central del objeto
        disco = np.zeros(gray.shape, np.uint8)
        cv2.circle(disco, (int(cx), int(cy)), int(r * 0.7), 255, -1)
        disco = cv2.bitwise_and(disco, cv2.drawContours(np.zeros_like(disco), [cnt], -1, 255, -1))
        color, metalico, color_info = clasificar_color(hsv, disco)

        motivos = []
        if circ < CONFIG["circularidad_min"]:
            motivos.append(f"poco circular ({circ:.2f})")
        if diam_mm is not None and not (CONFIG["diam_min_mm"] <= diam_mm <= CONFIG["diam_max_mm"]):
            motivos.append(f"tamaño fuera de rango ({diam_mm:.1f} mm)")
        if agujeros > 0:
            motivos.append(f"tiene {agujeros} agujero(s)")
        if not metalico:
            motivos.append(f"no parece metálico ({color})")

        es_moneda = len(motivos) == 0
        resultados.append({
            "centro": (int(cx) + x, int(cy) + y),
            "radio_px": int(r),
            "es_moneda": es_moneda,
            "motivos_rechazo": motivos,
            "diametro_mm": round(diam_mm, 2) if diam_mm else None,
            "diametro_px": round(float(diam_px), 1),
            "circularidad": round(float(circ), 3),
            "agujeros": agujeros,
            "color": color,
            "color_info": color_info,
            "candidatas": candidatas_por_diametro(diam_mm) if (es_moneda and diam_mm) else [],
            "contorno": cnt + np.array([[[x, y]]]),
        })
    return resultados


def analizar(frame, roi=None):
    """Discos encontrados por su borde (prioridad) + otros objetos que no son discos."""
    if roi:
        x, y, w, h = roi
        img = frame[y:y + h, x:x + w]
    else:
        x = y = 0
        img = frame
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    fondo_gris = float(np.median(cv2.GaussianBlur(gray, (7, 7), 0)))
    discos = circulos_hough(img, gray, hsv, fondo_gris, x, y)
    otros = []
    for o in analizar_contornos(frame, roi):
        dentro = any(np.hypot(o["centro"][0] - d["centro"][0], o["centro"][1] - d["centro"][1]) < d["radio_px"]
                     for d in discos)
        if not dentro:
            otros.append(o)
    return discos + otros


def dibujar(frame, objetos, fps=None):
    out = frame.copy()
    for k, o in enumerate(objetos, 1):
        color = (0, 170, 0) if o["es_moneda"] else (0, 0, 220)
        cv2.drawContours(out, [o["contorno"]], -1, color, 3)
        if o["es_moneda"]:
            et = f"#{k} MONEDA"
            if o["diametro_mm"]:
                et += f" {o['diametro_mm']:.1f}mm"
            linea2 = " / ".join(o["candidatas"]) if o["candidatas"] else "denominacion?"
        else:
            et = f"#{k} NO MONEDA"
            linea2 = o["motivos_rechazo"][0] if o["motivos_rechazo"] else ""
        px, py = o["centro"]
        y_txt = max(22, py - o["radio_px"] - 30)
        x_txt = max(5, px - o["radio_px"])
        extra = f"{o['diametro_px']:.0f}px  circ {o['circularidad']:.2f}"
        for j, t in enumerate([et, linea2, extra]):
            (tw, th), _ = cv2.getTextSize(t, cv2.FONT_HERSHEY_SIMPLEX, 0.55, 1)
            y0 = y_txt + 22 * j
            cv2.rectangle(out, (x_txt - 3, y0 - th - 4), (x_txt + tw + 3, y0 + 5), (255, 255, 255), -1)
            cv2.putText(out, t, (x_txt, y0), cv2.FONT_HERSHEY_SIMPLEX, 0.55, color, 1, cv2.LINE_AA)
    if fps is not None:
        cv2.putText(out, f"camara: {fps:.1f} fps", (8, out.shape[0] - 10),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 0), 3, cv2.LINE_AA)
        cv2.putText(out, f"camara: {fps:.1f} fps", (8, out.shape[0] - 10),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 1, cv2.LINE_AA)
    return out


class Suavizador:
    """Promedia (mediana) el diámetro de cada objeto en los últimos cuadros.
    Una sola foto puede errar 1 o 2 píxeles en el borde; la mediana de varias es estable."""
    def __init__(self, n=10, dist_max=40):
        self.n, self.dist_max, self.pistas = n, dist_max, []

    def aplicar(self, objetos):
        nuevas = []
        for o in objetos:
            c = o["centro"]
            pista = None
            for p in self.pistas:
                if (p["c"][0] - c[0]) ** 2 + (p["c"][1] - c[1]) ** 2 < self.dist_max ** 2:
                    pista = p
                    break
            if pista is None:
                pista = {"c": c, "d": collections.deque(maxlen=self.n)}
            pista["c"] = c
            if o["diametro_mm"] is not None:
                pista["d"].append(o["diametro_mm"])
                d = float(np.median(pista["d"]))
                o["diametro_mm"] = round(d, 2)
                if o["es_moneda"]:
                    o["candidatas"] = candidatas_por_diametro(d)
            nuevas.append(pista)
        self.pistas = nuevas
        return objetos


def medir_estable(args, cap, roi, n=30):
    """Tecla m: con UN objeto en la zona, toma n cuadros y muestra su diámetro típico."""
    mm, px, circ = [], [], []
    t0 = time.time()
    while len(px) < n and time.time() - t0 < 20:
        objs = analizar(obtener_frame(args, cap), roi)
        if len(objs) == 1:
            px.append(objs[0]["diametro_px"]); circ.append(objs[0]["circularidad"])
            if objs[0]["diametro_mm"]:
                mm.append(objs[0]["diametro_mm"])
        time.sleep(0.05)
    if len(px) < 5:
        print("Medición: no hubo un único objeto visible. Deja UNA sola moneda en la zona.")
        return
    print("--- MEDICIÓN ---")
    print(f"cuadros usados: {len(px)}")
    print(f"diámetro: {np.median(px):.1f} px (variación ±{np.std(px):.1f})")
    if mm:
        print(f"diámetro: {np.median(mm):.2f} mm (variación ±{np.std(mm):.2f})   escala usada: {CONFIG['px_por_mm']} px/mm")
        print("podría ser:", ", ".join(candidatas_por_diametro(float(np.median(mm)))) or "ninguna denominación cercana")
    print(f"circularidad: {np.median(circ):.3f}")
    print("----------------")


def comprobar_resolucion(frame, roi, usuario_dio_roi):
    """Si la resolución cambió desde que se calibró, la escala y la zona guardadas ya no sirven."""
    guardada = CONFIG.get("resolucion")
    actual = [int(frame.shape[1]), int(frame.shape[0])]
    if guardada and guardada != actual:
        print(f"\n*** AVISO: calibraste con una imagen de {guardada[0]}x{guardada[1]} y ahora llega de {actual[0]}x{actual[1]}.")
        print("*** La escala (px/mm) y la zona guardadas NO sirven. Vuelve a calibrar y a elegir la zona (--elegir-roi).\n")
        if not usuario_dio_roi:
            roi = None
    return roi


def resumen_json(objetos):
    limpio = [{k: v for k, v in o.items() if k not in ("contorno", "centro", "radio_px")} for o in objetos]
    return json.dumps({"timestamp": time.time(), "objetos": limpio}, ensure_ascii=False)


def calibrar(frame, diametro_real_mm, roi=None):
    objs = analizar(frame, roi)
    discos = [o for o in objs if o.get("hough")]
    if len(discos) == 1:
        objs = discos
    if len(objs) != 1:
        sys.exit(f"Para calibrar debe haber UNA sola moneda en la imagen (se vieron {len(objs)}).")
    diam_px = objs[0]["diametro_px"]
    CONFIG["px_por_mm"] = round(float(diam_px / diametro_real_mm), 4)
    CONFIG["resolucion"] = [int(frame.shape[1]), int(frame.shape[0])]
    guardar_config()
    print(f"La moneda midió {diam_px:.1f} px en una imagen de {CONFIG['resolucion'][0]}x{CONFIG['resolucion'][1]}.")
    print(f"Calibrado: {CONFIG['px_por_mm']} px/mm  (guardado en {CONFIG_PATH})")


def guardar_muestra(frame, objeto, etiqueta, carpeta):
    cx, cy = objeto["centro"]; r = objeto["radio_px"] + 10
    recorte = frame[max(0, cy - r):cy + r, max(0, cx - r):cx + r]
    destino = os.path.join(carpeta, etiqueta)
    os.makedirs(destino, exist_ok=True)
    ruta = os.path.join(destino, f"{int(time.time()*1000)}.png")
    cv2.imwrite(ruta, recorte)
    print("Muestra guardada:", ruta)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    fuente = ap.add_mutually_exclusive_group(required=True)
    fuente.add_argument("--imagen")
    fuente.add_argument("--camara", type=int)
    fuente.add_argument("--url", help="foto suelta: http://IP/capture (ESP32-CAM). Más lento; mejor --stream")
    fuente.add_argument("--stream", help="video continuo de la ESP32-CAM: http://IP:81/stream (recomendado)")
    ap.add_argument("--calibrar", type=float, metavar="MM", help="diámetro real (mm) de la moneda sola en la imagen")
    ap.add_argument("--roi", help="zona de inspección x,y,ancho,alto en píxeles")
    ap.add_argument("--elegir-roi", action="store_true", help="dibujar con el mouse la zona de inspección y guardarla")
    ap.add_argument("--salida", default="salida_vision.png", help="imagen anotada (modo --imagen)")
    ap.add_argument("--sin-ventana", action="store_true")
    ap.add_argument("--disparo", action="store_true",
                    help="con --url: toma UNA foto cada vez que pulsas c (no usa video; sirve con Wi-Fi inestable)")
    ap.add_argument("--serie", metavar="PUERTO",
                    help="MODO AUTOMATICO: espera 'LISTO' de la ESP32 por este puerto (ej. COM5), toma la foto y responde M o N")
    ap.add_argument("--config", help="archivo json de calibración propio (útil para la segunda cámara)")
    ap.add_argument("--mqtt", metavar="BROKER", help="publicar la decisión por MQTT (requiere paho-mqtt)")
    ap.add_argument("--etiqueta", default="sin_etiqueta", help="carpeta de las muestras que se guardan con la tecla s")
    ap.add_argument("--muestras", default="muestras")
    args = ap.parse_args()

    global CONFIG_PATH
    if args.config:
        CONFIG_PATH = os.path.abspath(args.config)
    cargar_config()
    if args.roi:
        roi = tuple(int(v) for v in args.roi.split(","))
    else:
        roi = tuple(CONFIG["roi"]) if CONFIG.get("roi") else None

    cliente = None
    if args.mqtt:
        import paho.mqtt.client as mqtt
        cliente = mqtt.Client()
        cliente.connect(args.mqtt, 1883, 60)
        cliente.loop_start()
    TEMA = "unimilitar/linamoreno/sistemamonedas/vision"

    if CONFIG["px_por_mm"] is None and not args.calibrar:
        print("AVISO: sin calibrar; no se puede medir en mm. Use --calibrar MM con una moneda sola.")

    # -------- una sola imagen
    if args.imagen:
        frame = obtener_frame(args)
        if args.calibrar:
            return calibrar(frame, args.calibrar, roi)
        roi = comprobar_resolucion(frame, roi, bool(args.roi))
        objs = analizar(frame, roi)
        cv2.imwrite(args.salida, dibujar(frame, objs))
        print(resumen_json(objs))
        print("Imagen anotada:", args.salida)
        return

    # -------- modo automático con la ESP32 (banda + compuerta)
    if args.serie:
        import serial
        ser = serial.Serial(args.serie, 115200, timeout=0.1)
        ser.reset_input_buffer()
        vista = np.zeros((240, 320, 3), np.uint8)
        cv2.putText(vista, "esperando la banda...", (20, 120), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 1)
        n_ok = n_no = 0
        print(f"MODO AUTOMATICO en {args.serie}. Espera 'LISTO' de la ESP32. q (en la ventana) = salir")
        while True:
            linea = ser.readline().decode(errors="ignore").strip()
            if linea:
                print("ESP32:", linea)
            if linea == "LISTO":
                frame = None
                for _ in range(3):
                    try:
                        frame = obtener_frame(args, None); break
                    except Exception as e:
                        print("Reintentando foto:", e); time.sleep(0.2)
                es_moneda = False
                if frame is not None:
                    objs = analizar(frame, roi)
                    monedas = [o for o in objs if o["es_moneda"]]
                    # moneda si hay UNA moneda en la zona; los objetos chicos o raros que sobran
                    # (sombras, bordes de la banda) ya vienen rechazados y no deciden nada
                    es_moneda = len(monedas) == 1
                    for o in objs:
                        if not o["es_moneda"]:
                            print("   rechazado:", ", ".join(o["motivos_rechazo"]) or "?",
                                  f"({o['diametro_px']:.0f}px, circ {o['circularidad']:.2f})")
                    if not objs:
                        print("   no se vio ningun objeto en la zona")
                    vista = dibujar(frame, objs)
                    if roi:
                        x, y, w, h = roi
                        cv2.rectangle(vista, (x, y), (x + w, y + h), (255, 160, 0), 2)
                    if cliente:
                        cliente.publish(TEMA, resumen_json(objs))
                else:
                    print("No se pudo tomar la foto: se trata como NO MONEDA")
                ser.write(b"M\n" if es_moneda else b"N\n")
                if es_moneda: n_ok += 1
                else: n_no += 1
                print(f"-> {'MONEDA' if es_moneda else 'NO MONEDA'}   (monedas {n_ok} | rechazados {n_no})")
            cv2.imshow("Reconocimiento de monedas", vista)
            if cv2.waitKey(1) & 0xFF == ord("q"):
                break
        ser.close(); cv2.destroyAllWindows()
        return

    # -------- cámara o URL en vivo
    cap = None
    if args.stream:
        cap = LectorUltimoFrame(args.stream)
    elif args.camara is not None:
        cap = LectorUltimoFrame(args.camara)
    if cap is not None:
        t0 = time.time()
        while cap.leer() is None and time.time() - t0 < 10:
            time.sleep(0.1)
    if args.elegir_roi:
        base = obtener_frame(args, cap)
        r = cv2.selectROI("Dibuja la zona de inspeccion y pulsa ENTER", base, False)
        cv2.destroyAllWindows()
        if r[2] > 0 and r[3] > 0:
            roi = tuple(int(v) for v in r)
            CONFIG["roi"] = list(roi)
            CONFIG["resolucion"] = [int(base.shape[1]), int(base.shape[0])]
            guardar_config()
            print("Zona guardada:", roi)
    try:
        roi = comprobar_resolucion(obtener_frame(args, cap), roi, bool(args.roi) or args.elegir_roi)
    except Exception:
        pass
    print("q = salir | s = guardar muestra | m = medir moneda | espacio = imprimir decisión")
    ultimo_json = ""
    suave = Suavizador()
    if args.disparo:
        print("MODO DISPARO: c = tomar foto y analizarla | s = guardar la última foto | q = salir")
        ultima_foto = None
        vista = np.zeros((240, 320, 3), np.uint8)
        cv2.putText(vista, "pulsa c para tomar foto", (20, 120), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 1)
        while True:
            cv2.imshow("Reconocimiento de monedas", vista)
            t = cv2.waitKey(50) & 0xFF
            if t == ord("q"):
                break
            if t == ord("s") and ultima_foto is not None:
                carpeta = os.path.join(args.muestras, args.etiqueta)
                os.makedirs(carpeta, exist_ok=True)
                ruta = os.path.join(carpeta, f"{int(time.time()*1000)}.jpg")
                cv2.imwrite(ruta, ultima_foto)
                print("Foto guardada:", ruta)
            if t == ord("c"):
                frame = None
                for _ in range(5):
                    try:
                        frame = obtener_frame(args, cap); break
                    except Exception as e:
                        print("Reintentando foto:", e); time.sleep(0.3)
                if frame is None:
                    print("No se pudo tomar la foto"); continue
                ultima_foto = frame.copy()
                objs = analizar(frame, roi)
                vista = dibujar(frame, objs)
                if roi:
                    x, y, w, h = roi
                    cv2.rectangle(vista, (x, y), (x + w, y + h), (255, 160, 0), 2)
                js = resumen_json(objs)
                print(js)
                if cliente and objs:
                    cliente.publish(TEMA, js)
        cv2.destroyAllWindows()
        return
    while True:
        try:
            frame = obtener_frame(args, cap)
        except Exception as e:
            print("Error de captura:", e); time.sleep(0.5); continue
        if args.calibrar:
            return calibrar(frame, args.calibrar, roi)
        objs = suave.aplicar(analizar(frame, roi))
        vista = dibujar(frame, objs, cap.fps() if cap is not None else None)
        if roi:
            x, y, w, h = roi
            cv2.rectangle(vista, (x, y), (x + w, y + h), (255, 160, 0), 2)
        if not args.sin_ventana:
            cv2.imshow("Reconocimiento de monedas", vista)
            tecla = cv2.waitKey(1) & 0xFF
        else:
            tecla = 255; time.sleep(0.1)
        js = resumen_json(objs)
        if cliente and objs and js != ultimo_json:
            cliente.publish(TEMA, js); ultimo_json = js
        if tecla == ord("q"):
            break
        if tecla == ord(" "):
            print(js)
        if tecla == ord("m"):
            medir_estable(args, cap, roi)
        if tecla == ord("s") and len(objs) == 1:
            guardar_muestra(frame, objs[0], args.etiqueta, args.muestras)
    if cap is not None:
        cap.cerrar()
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
