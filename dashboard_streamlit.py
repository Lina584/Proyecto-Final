"""
Dashboard Streamlit - Sistema logístico de monedas inteligentes
==================================================================
Primer avance del Objetivo 4: la aplicación web se comunica de forma
inalámbrica (Wi-Fi + MQTT) con el ESP32 y muestra en vivo el conteo,
peso y valor de las monedas procesadas, por denominación.

Mientras no hay ESP32 físico, corre junto con simulador_esp32.py, que
publica al mismo tema MQTT haciendo de "ESP32" de prueba. El día que
el ESP32 real publique al mismo tema, este dashboard no necesita
cambiar nada.

Incluye una pestaña "Asistente": chat que responde preguntas sobre el proyecto
(usa ../chatbot/asistente.py y, si hay datos en vivo, también contesta cuántas monedas van).

Requisitos: pip install streamlit paho-mqtt pandas   (streamlit 1.37 o más nuevo)
Ejecutar:   streamlit run dashboard_streamlit.py
(en otra terminal, al tiempo: python simulador_esp32.py)
"""
import json
import os
import sys

import pandas as pd
import streamlit as st
import paho.mqtt.client as mqtt

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "chatbot"))
from asistente import Asistente  # noqa: E402

BROKER = "broker.hivemq.com"
PUERTO = 1883
TEMA = "unimilitar/linamoreno/sistemamonedas/metricas"

st.set_page_config(page_title="Sistema de monedas inteligentes", layout="wide")

# Estado compartido entre el hilo de MQTT (en segundo plano) y la interfaz
estado_compartido = {"ultimo": None}


def al_recibir(client, userdata, msg):
    try:
        estado_compartido["ultimo"] = json.loads(msg.payload.decode("utf-8"))
    except Exception:
        pass


@st.cache_resource
def iniciar_mqtt():
    cliente = mqtt.Client()
    cliente.on_message = al_recibir
    cliente.connect(BROKER, PUERTO, keepalive=60)
    cliente.subscribe(TEMA)
    cliente.loop_start()
    return cliente


@st.cache_resource
def cargar_asistente():
    return Asistente()


iniciar_mqtt()
asistente = cargar_asistente()

st.title("Sistema logístico de monedas inteligentes")
st.caption(f"Conectado por Wi-Fi/MQTT al tema `{TEMA}` en `{BROKER}`")

tab_panel, tab_chat = st.tabs(["Panel en vivo", "Asistente del proyecto"])


@st.fragment(run_every=1)
def panel():
    datos = estado_compartido["ultimo"]
    if datos is None:
        st.info("Esperando datos del ESP32 (o del simulador)... "
                "corre `python simulador_esp32.py` en otra terminal.")
        return
    totales = datos["totales"]
    total_n = sum(t["n"] for t in totales.values())
    total_peso = sum(t["peso"] for t in totales.values())
    total_valor = sum(t["valor"] for t in totales.values())

    col1, col2, col3 = st.columns(3)
    col1.metric("Monedas procesadas", total_n)
    col2.metric("Peso total", f"{total_peso:.1f} g")
    col3.metric("Valor total", f"${total_valor:,}")

    st.subheader("Desglose por denominación")
    cols = st.columns(len(totales))
    for col, (nombre, datos_tipo) in zip(cols, totales.items()):
        with col:
            st.metric(nombre, f"{datos_tipo['n']} monedas")
            st.caption(f"{datos_tipo['peso']:.1f} g · ${datos_tipo['valor']:,}")

    df = pd.DataFrame(
        {"denominación": list(totales.keys()),
         "cantidad": [t["n"] for t in totales.values()]}
    ).set_index("denominación")
    st.bar_chart(df)
    st.caption(f"Último evento: {datos['denominacion']} clasificada")


with tab_panel:
    panel()

with tab_chat:
    st.subheader("Pregúntame sobre el proyecto")
    st.caption("Responde con la documentación del proyecto (sin internet). "
               "Si llegan datos de la ESP32, también dice cuántas monedas van.")
    if "mensajes" not in st.session_state:
        st.session_state.mensajes = [
            ("assistant", "Hola, soy el asistente del sistema de monedas inteligentes. "
                          "Pregúntame cómo funciona, los pines, la cámara, los problemas que hubo o cómo ejecutarlo.")]
    for rol, texto in st.session_state.mensajes:
        with st.chat_message(rol):
            st.write(texto)
    st.write("Ejemplos: " + " · ".join(f"*{s}*" for s in asistente.sugerencias()[:4]))
    pregunta = st.chat_input("Escribe tu pregunta...")
    if pregunta:
        respuesta, relacionados = asistente.responder(pregunta, estado_compartido["ultimo"])
        if relacionados:
            respuesta += "\n\nTambién te puede servir: " + "; ".join(relacionados) + "."
        st.session_state.mensajes += [("user", pregunta), ("assistant", respuesta)]
        st.rerun()
