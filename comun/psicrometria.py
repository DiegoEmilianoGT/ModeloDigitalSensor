"""Propiedades del aire húmedo con la fórmula de Magnus (constantes de Sonntag, 1990)."""
import math

MAGNUS_B = 17.62
MAGNUS_C_C = 243.12      # °C
ES0_HPA = 6.112          # presión de saturación a 0 °C
EPSILON = 0.622          # masa molar del agua / masa molar del aire seco
CONSTANTE_VAPOR = 216.7  # g·K/(m³·hPa), de R_v = 461.5 J/(kg·K)
CERO_KELVIN_C = 273.15


def _validar_humedad(hr_pct: float) -> None:
    if not 0 < hr_pct <= 100:
        raise ValueError(f"Humedad relativa fuera de rango: {hr_pct!r} %")


def presion_saturacion_hpa(temp_c: float) -> float:
    """Presión de vapor de saturación sobre agua, en hPa."""
    return ES0_HPA * math.exp(MAGNUS_B * temp_c / (MAGNUS_C_C + temp_c))


def presion_vapor_hpa(temp_c: float, hr_pct: float) -> float:
    """Presión parcial del vapor, en hPa."""
    _validar_humedad(hr_pct)
    return hr_pct / 100 * presion_saturacion_hpa(temp_c)


def punto_rocio_c(temp_c: float, hr_pct: float) -> float:
    """Temperatura a la que el aire se satura sin cambiar su humedad, en °C."""
    _validar_humedad(hr_pct)
    gamma = math.log(hr_pct / 100) + MAGNUS_B * temp_c / (MAGNUS_C_C + temp_c)
    return MAGNUS_C_C * gamma / (MAGNUS_B - gamma)


def humedad_relativa_pct(temp_c: float, rocio_c: float) -> float:
    """Humedad relativa, en %, de un aire a temp_c con ese punto de rocío."""
    if rocio_c > temp_c:
        raise ValueError(f"Punto de rocío {rocio_c!r} °C mayor que la temperatura {temp_c!r} °C")
    return 100 * presion_saturacion_hpa(rocio_c) / presion_saturacion_hpa(temp_c)


def humedad_absoluta_gm3(temp_c: float, hr_pct: float) -> float:
    """Gramos de vapor por metro cúbico de aire."""
    return CONSTANTE_VAPOR * presion_vapor_hpa(temp_c, hr_pct) / (CERO_KELVIN_C + temp_c)


def razon_humedad_gkg(temp_c: float, hr_pct: float, presion_hpa: float) -> float:
    """Gramos de vapor por kilogramo de aire seco.

    Usa la presión medida: en Ciudad Universitaria (~777 hPa) la de nivel del mar
    (1013 hPa) da un valor cerca de 25 % menor.
    """
    vapor_hpa = presion_vapor_hpa(temp_c, hr_pct)
    if presion_hpa <= vapor_hpa:
        raise ValueError(f"Presión {presion_hpa!r} hPa menor que la del vapor {vapor_hpa:.1f} hPa")
    return 1000 * EPSILON * vapor_hpa / (presion_hpa - vapor_hpa)
