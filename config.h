#pragma once
// ============================================================
//  config.h  -  Parámetros del contador de monedas (ESP32)
//  Todo lo que se ajusta en físico está aquí, no en el .ino
// ============================================================

// ---- Pines (ver electrico/pines.md) ----
#define PIN_SENSOR_100   32   // canal 1: moneda de $100 (la más pequeña)
#define PIN_SENSOR_200   33   // canal 2: moneda de $200
#define PIN_SENSOR_500   25   // canal 3: moneda de $500 (la más grande)
#define PIN_LED_ESTADO    2   // LED azul de la placa
#define PIN_BTN_RESET     4   // pulsador a GND (reinicia conteos)
#define PIN_BUZZER       27   // opcional: buzzer activo (0 = no usado)

// ---- Lógica del sensor (break-beam) ----
// Con el montaje de electrico/conexiones.md el pin está en BAJO con el haz
// libre (fototransistor conduce) y en ALTO cuando la moneda lo interrumpe.
#define NIVEL_BLOQUEADO  HIGH

// Filtro: una moneda real interrumpe el haz entre MIN y MAX milisegundos.
// Más corto = ruido / luz parásita.  Más largo = algo atascado en el canal.
// Una moneda que cae plana por el haz lo bloquea ~3-20 ms (se espera poco).
// AJUSTAR con la prueba P-03 del protocolo (pruebas/protocolo_pruebas.md).
#define PULSO_MIN_MS      1
#define PULSO_MAX_MS    400
#define REARME_MS        40   // tiempo muerto tras contar, evita doble conteo

// ---- Denominaciones (valores oficiales Banco de la República, res. 2012) ----
// peso en gramos (nominal), valor en pesos.
struct Denominacion { const char* nombre; int valor; float peso_g; };
static const Denominacion DENOM[3] = {
  { "$100", 100, 3.34f },
  { "$200", 200, 4.61f },
  { "$500", 500, 7.14f },
};

// ---- Opcionales ----
#define USE_OLED   0          // 1 = pantalla SSD1306 128x64 I2C (SDA21, SCL22)
#define USE_WIFI   1          // 0 = sólo serial (útil para depurar el sensor)

// ---- MQTT (mismo tema y JSON que simulador_esp32.py / dashboard_streamlit.py) ----
#define MQTT_BROKER  "broker.hivemq.com"
#define MQTT_PORT    1883
#define MQTT_TEMA    "unimilitar/linamoreno/sistemamonedas/metricas"
#define MQTT_RECONEXION_MS 5000
