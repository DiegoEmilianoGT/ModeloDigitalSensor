#include "DHT22Sensor.h"
#include "config.h"

// los pulsos del sensor duran a lo mas ~85 us
static constexpr unsigned long LIMITE_PULSO_US = 150;
static portMUX_TYPE candado = portMUX_INITIALIZER_UNLOCKED;

DHT22Sensor::DHT22Sensor(uint8_t pin) : pin_(pin) {}

void DHT22Sensor::begin() {
  pinMode(pin_, OUTPUT_OPEN_DRAIN | PULLUP);  // en alto la linea queda libre para el sensor
  digitalWrite(pin_, HIGH);
  esperaMs_ = DHT22_INTERVALO_MS;
  lastReadMs_ = millis() - esperaMs_;  // fuerza la primera lectura
}

// microsegundos que la linea se queda en `nivel`, o -1 si pasa el limite
static long duracion(uint8_t pin, int nivel) {
  const unsigned long inicio = micros();
  while (digitalRead(pin) == nivel) {
    if (micros() - inicio > LIMITE_PULSO_US) return -1;
  }
  return (long)(micros() - inicio);
}

// la primera espera que pasa el limite aborta la lectura: a lo mas ~12 ms sin interrupciones,
// muy por debajo de los 300 ms del watchdog
bool DHT22Sensor::leer(float& temperatura, float& humedad) {
  uint8_t datos[5] = {0};

  digitalWrite(pin_, LOW);  // inicio: al menos 1 ms en bajo
  delayMicroseconds(1100);

  portENTER_CRITICAL(&candado);
  digitalWrite(pin_, HIGH);
  // respuesta: 20-40 us libre, ~80 us en bajo y ~80 us en alto
  bool completa = duracion(pin_, HIGH) >= 0 && duracion(pin_, LOW) >= 0 && duracion(pin_, HIGH) >= 0;
  for (int i = 0; completa && i < 40; i++) {
    const long bajo = duracion(pin_, LOW);   // ~50 us
    const long alto = duracion(pin_, HIGH);  // ~27 us es 0, ~70 us es 1
    if (bajo < 0 || alto < 0) completa = false;
    else if (alto > bajo) datos[i / 8] |= 0x80 >> (i % 8);
  }
  portEXIT_CRITICAL(&candado);

  if (!completa || (uint8_t)(datos[0] + datos[1] + datos[2] + datos[3]) != datos[4]) return false;

  humedad = ((datos[0] << 8) | datos[1]) * 0.1f;
  temperatura = (((datos[2] & 0x7F) << 8) | datos[3]) * 0.1f;
  if (datos[2] & 0x80) temperatura = -temperatura;
  return true;
}

void DHT22Sensor::update() {
  const unsigned long ahora = millis();
  if (ahora - lastReadMs_ < esperaMs_) return;
  lastReadMs_ = ahora;

  float temperatura = NAN, humedad = NAN;
  const bool datosCoherentes =
    leer(temperatura, humedad) &&
    temperatura >= DHT_TEMP_MIN && temperatura <= DHT_TEMP_MAX &&
    humedad     >  0.0f         && humedad     <= 100.0f;

  if (!datosCoherentes) {
    valid_ = false;
    errorCount_++;
    esperaMs_ = DHT22_REINTENTO_MS;
    Serial.println("[DHT22] Lectura invalida");
    return;
  }
  esperaMs_ = DHT22_INTERVALO_MS;

  temperature_ = temperatura;
  humidity_    = humedad;
  valid_       = true;

  Serial.printf("[DHT22] T=%.2f C  H=%.2f %%\n", temperature_, humidity_);
}
