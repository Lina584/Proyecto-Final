"""
Asistente del proyecto "Sistema logístico de monedas inteligentes"
===================================================================
Responde preguntas sobre el proyecto (diseño, conexiones, problemas, uso) buscando en
base_conocimiento.json. Funciona SIN internet y sin claves: es una búsqueda por palabras
clave, así que sus respuestas son siempre las que están escritas en la base.

Dos formas de usarlo:
  python asistente.py                      -> chat en la terminal
  from asistente import Asistente          -> en Streamlit (ver dashboard_streamlit.py)

Si se le pasan datos en vivo (el JSON que publica la ESP32 por MQTT), también contesta
"cuántas monedas van", "cuánto valor", etc.
"""
import json
import math
import os
import re
import unicodedata

RUTA_BASE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "base_conocimiento.json")
PALABRAS_VACIAS = set("""el la los las un una unos unas de del al y o u en a por para con sin que es son
se lo le les su sus mi tu como cual cuales cuando donde porque pq si no ni mas muy ya me te hay esta este
esto estos estas ese esa eso eran fue ser estan tiene tienen puede pueden hace hacen sobre entre
quien quienes cual funciona funcionan hago hacer""".split())


def normalizar(texto):
    """minúsculas, sin tildes ni signos"""
    texto = unicodedata.normalize("NFD", texto.lower())
    texto = "".join(c for c in texto if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9.\-/ ]+", " ", texto)


def palabras(texto):
    return [w for w in normalizar(texto).split() if w not in PALABRAS_VACIAS and len(w) > 1]


def raiz(w):
    """acorta la palabra para que 'calibro', 'calibrar' y 'calibracion' coincidan"""
    if len(w) > 6:
        return w[:6]
    for suf in ("es", "s"):
        if len(w) > 4 and w.endswith(suf):
            return w[: -len(suf)]
    return w


class Asistente:
    def __init__(self, ruta=RUTA_BASE):
        with open(ruta, encoding="utf-8") as f:
            self.base = json.load(f)
        for e in self.base:
            e["_claves"] = [normalizar(c).strip() for c in e["claves"]]
            e["_pal_claves"] = {raiz(w) for c in e["_claves"] for w in c.split() if w not in PALABRAS_VACIAS}
            e["_pal_texto"] = {raiz(w) for w in palabras(e["titulo"] + " " + e["respuesta"])}
        # palabras raras valen más que las que están en muchas entradas
        n = len(self.base)
        df = {}
        for e in self.base:
            for w in e["_pal_claves"]:
                df[w] = df.get(w, 0) + 1
        self.idf = {w: math.log((n + 1) / (c + 0.5)) for w, c in df.items()}

    # --------------------------------------------------------------- búsqueda
    def puntuar(self, pregunta):
        q_norm = " " + normalizar(pregunta) + " "
        q_pal = {raiz(w) for w in palabras(pregunta)}
        res = []
        for e in self.base:
            p = 0.0
            for c in e["_claves"]:
                if c and (" " + c + " ") in q_norm:
                    p += 4.0 + len(c.split())          # frase de la clave completa dentro de la pregunta
            p += sum(0.9 * self.idf.get(w, 1.0) for w in q_pal & e["_pal_claves"])   # palabras sueltas
            p += 0.4 * len(q_pal & e["_pal_texto"])     # palabras que aparecen en el texto
            if p > 0:
                res.append((p, e))
        res.sort(key=lambda x: -x[0])
        return res

    # --------------------------------------------------------------- datos en vivo
    def _en_vivo(self, pregunta, datos):
        q = normalizar(pregunta)
        if not datos or "totales" not in datos:
            return None
        if not any(k in q for k in ("cuant", "total", "van", "valor", "peso", "llevamos", "contador", "ahora", "ultim")):
            return None
        t = datos["totales"]
        n = sum(x["n"] for x in t.values())
        peso = sum(x["peso"] for x in t.values())
        valor = sum(x["valor"] for x in t.values())
        detalle = ", ".join(f"{k}: {v['n']}" for k, v in t.items())
        ult = datos.get("denominacion")
        txt = f"En vivo: {n} monedas procesadas, {peso:.1f} g y ${valor:,} en total. Por denominación -> {detalle}."
        if ult:
            txt += f" Último evento: {ult}."
        return txt

    # --------------------------------------------------------------- respuesta
    def responder(self, pregunta, datos_en_vivo=None):
        """Devuelve (texto, [títulos relacionados])."""
        pregunta = (pregunta or "").strip()
        if not pregunta:
            return "Escríbeme una pregunta sobre el proyecto.", []
        vivo = self._en_vivo(pregunta, datos_en_vivo)
        if vivo:
            return vivo, []
        res = self.puntuar(pregunta)
        if not res or res[0][0] < 1.5:
            return ("No encontré eso en la documentación del proyecto. Prueba con otras palabras o pregunta por: "
                    "cómo funciona, pines, cámara, calibración, servo, banda, dron, problemas o cómo ejecutarlo."), []
        mejor = res[0][1]
        relacionados = [e["titulo"] for p, e in res[1:4] if p >= max(1.5, res[0][0] * 0.5)]
        return mejor["respuesta"], relacionados

    def sugerencias(self):
        return ["¿Cómo funciona el sistema?", "¿Cómo decide si es moneda?", "¿Qué pines usa la ESP32?",
                "¿Por qué no se usa la ESP32-CAM?", "¿Cómo se calibra?", "¿Por qué la banda es manual?",
                "¿Cómo lo ejecuto?", "¿Qué hago si no detecta la moneda?"]


if __name__ == "__main__":
    a = Asistente()
    print("Asistente del proyecto de monedas inteligentes. Escribe 'salir' para terminar.\n")
    while True:
        try:
            q = input("Tú: ")
        except (EOFError, KeyboardInterrupt):
            break
        if q.strip().lower() in ("salir", "exit", "q"):
            break
        r, rel = a.responder(q)
        print("\nAsistente:", r)
        if rel:
            print("  (relacionado:", "; ".join(rel) + ")")
        print()
