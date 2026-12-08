#pragma once

// sin banderas de compilacion se usan los dos sensores
#if !defined(SENSOR_BME280) && !defined(SENSOR_DHT22)
#define SENSOR_BME280
#define SENSOR_DHT22
#endif

#ifndef NODO_ID
#define NODO_ID "bme280_esp32c3_01"
#endif

#define CPU_FRECUENCIA_MHZ 80  // a 160 MHz la placa calienta mas al sensor

// pines
#define PIN_I2C_SDA        8
#define PIN_I2C_SCL        9
#define I2C_FRECUENCIA_HZ  100000UL
#define PIN_DHT22          4
#define PIN_LED_ALERTA     10

// LED de alerta
#define LED_SIN_NOTICIAS_MS (5UL * 60UL * 1000UL)
#define LED_PARPADEO_MS     1000UL

// WiFi
#define WIFI_PAUSA_MS       1000UL  // espera entre disconnect() y begin()
#define WIFI_TIMEOUT_MS     20000UL
#define WIFI_REINTENTO_MS   30000UL
#define WIFI_REINICIO_MS    (2UL * 3600000UL)
#define NTP_SERVIDOR_1      "pool.ntp.org"
#define NTP_SERVIDOR_2      "time.google.com"

// BME280
#define LECTURA_INTERVALO_MS        30000UL
#define REINTENTO_BME_MS            10000UL
#define ERRORES_PARA_REINICIAR_BME  5
#define BME_TEMP_MIN     -40.0f
#define BME_TEMP_MAX      85.0f
#define BME_PRESION_MIN  300.0f
#define BME_PRESION_MAX 1100.0f

// DHT22
#define DHT22_INTERVALO_MS  30000UL
#define DHT22_REINTENTO_MS  3000UL  // tras una lectura fallida; el sensor pide al menos 2 s
#define DHT_TEMP_MIN       -40.0f
#define DHT_TEMP_MAX        80.0f

// salud del nodo
#define HEAP_MINIMO_BYTES      20000UL
#define AVISO_IP_INTERVALO_MS  30000UL  // cada cuanto se repiten por serie la IP y la memoria libre

// buffer local
#define BUFFER_DIR           "/buffer"
#define BUFFER_DUENO         "/nodo.txt"
#define BUFFER_INTERVALO_MS  (60UL * 1000UL)
#define BUFFER_DIAS          14
#define BUFFER_USO_MAXIMO    0.85f
