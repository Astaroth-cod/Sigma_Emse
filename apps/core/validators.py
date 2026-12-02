# ==============================================================================
# ARCHIVO: apps/core/validators.py
# PROPÓSITO: Validadores de dominio chileno y sanitización de entradas:
# - validar_rut_chileno: Algoritmo oficial Módulo 11 y formato XX.XXX.XXX-X.
# - validar_patente_chilena: Formato PPU Chile (4 consonantes + 2 dígitos o
#   formato antiguo 2 letras + 4 dígitos).
# - validar_fecha_chilena: Control de rango lógico de fechas documentales.
# - validar_texto_seguro: Bloqueo preventivo contra inyección HTML/XSS.
# ==============================================================================
import re
from datetime import date
from django.core.exceptions import ValidationError


def validar_rut_chileno(valor: str) -> str:
    if not valor:
        raise ValidationError("El RUT es obligatorio.")
    limpio = str(valor).strip().replace('.', '').replace('-', '').upper()
    if len(limpio) < 8 or len(limpio) > 9:
        raise ValidationError("RUT inválido: debe contener entre 7 y 8 dígitos más dígito verificador.")

    cuerpo, dv = limpio[:-1], limpio[-1]
    if not cuerpo.isdigit() or dv not in '0123456789K':
        raise ValidationError("RUT inválido: formato numérico incorrecto.")

    suma = 0
    multiplicador = 2
    for digito in reversed(cuerpo):
        suma += int(digito) * multiplicador
        multiplicador = 2 if multiplicador == 7 else multiplicador + 1

    resto = 11 - (suma % 11)
    dv_esperado = '0' if resto == 11 else ('K' if resto == 10 else str(resto))
    if dv != dv_esperado:
        raise ValidationError(f"RUT inválido: el dígito verificador '{dv}' no corresponde al número ingresado.")

    cuerpo_formateado = f"{int(cuerpo):,}".replace(',', '.')
    return f"{cuerpo_formateado}-{dv}"


def validar_patente_chilena(valor: str, permitir_codigo_interno: bool = False) -> str:
    if not valor:
        raise ValidationError("La patente o identificador del equipo es obligatorio.")
    limpio = re.sub(r'[\s\-]+', '', str(valor).strip().upper())

    # Formato PPU chileno actual (4 consonantes permitidas + 2 dígitos, ej. KCRW12 -> KCRW-12)
    if re.match(r'^[BCDFGHJKLPRSTVWXYZ]{4}\d{2}$', limpio):
        return f"{limpio[:4]}-{limpio[4:]}"

    # Formato PPU chileno histórico (2 letras + 4 dígitos, ej. AB1234 -> AB-1234)
    if re.match(r'^[A-Z]{2}\d{4}$', limpio):
        return f"{limpio[:2]}-{limpio[2:]}"

    # Códigos internos opcionales para maquinaria estacionaria sin placa vial (ej. INT-001, MAQ-12)
    if permitir_codigo_interno and re.match(r'^(INT|MAQ|SP|EQ)\d{2,4}$', limpio):
        letras = re.match(r'^[A-Z]+', limpio).group(0)
        numeros = limpio[len(letras):]
        return f"{letras}-{numeros}"

    raise ValidationError(
        f"Patente chilena inválida ('{valor}'): debe cumplir formato PPU (ej. KCRW-12 o AB-1234)."
    )


def validar_fecha_chilena(valor, etiqueta: str = 'fecha'):
    if valor is None:
        return valor
    if not isinstance(valor, date) or valor.year < 1990 or valor.year > 2050:
        raise ValidationError(f"La {etiqueta} ingresada está fuera de un rango válido (1990–2050).")
    return valor


def validar_texto_seguro(valor: str, etiqueta: str = 'campo') -> str:
    if not valor:
        return ''
    texto = str(valor).strip()
    patrones_peligrosos = [r'<\s*script', r'javascript\s*:', r'on\w+\s*=', r'<\s*iframe']
    for patron in patrones_peligrosos:
        if re.search(patron, texto, flags=re.IGNORECASE):
            raise ValidationError(f"El campo {etiqueta} contiene caracteres o etiquetas no permitidas.")
    return texto


def validar_telefono_chileno(valor: str) -> str:
    if not valor:
        return ''
    limpio = re.sub(r'[\s\-\(\)]+', '', str(valor).strip())
    if not re.match(r'^(\+?56)?9\d{8}$', limpio):
        raise ValidationError("Teléfono inválido: debe tener formato móvil chileno (+569XXXXXXXX).")
    return limpio