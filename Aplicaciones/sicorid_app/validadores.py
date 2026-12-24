import re

def validar_identificacion(identificacion: str) -> dict:
    """
    Valida y clasifica una identificación ecuatoriana (Cédula o RUC).
    Conserva siempre el valor como texto para no perder ceros iniciales.
    
    Retorna un diccionario con:
      - es_valido: bool
      - tipo: 'CEDULA' | 'RUC' | 'INVALIDO'
      - valor: str (limpio)
      - error: str o None
      - cedula_base: str (10 dígitos base para cruce con Fiscalía/Judicatura)
    """
    if not identificacion or not isinstance(identificacion, str):
        return {
            "es_valido": False,
            "tipo": "INVALIDO",
            "valor": "",
            "error": "Debe proporcionar una cédula o RUC.",
            "cedula_base": ""
        }
    
    # Limpieza: eliminar espacios en blanco
    valor_limpio = identificacion.strip()
    
    # Solo caracteres numéricos
    if not valor_limpio.isdigit():
        return {
            "es_valido": False,
            "tipo": "INVALIDO",
            "valor": valor_limpio,
            "error": "La identificación debe contener únicamente dígitos numéricos (0-9).",
            "cedula_base": ""
        }
    
    longitud = len(valor_limpio)
    
    if longitud == 10:
        valida, msg = _validar_cedula_algoritmo(valor_limpio)
        if valida:
            return {
                "es_valido": True,
                "tipo": "CEDULA",
                "valor": valor_limpio,
                "error": None,
                "cedula_base": valor_limpio
            }
        else:
            return {
                "es_valido": False,
                "tipo": "CEDULA",
                "valor": valor_limpio,
                "error": msg,
                "cedula_base": valor_limpio
            }
            
    elif longitud == 13:
        valida, msg = _validar_ruc_algoritmo(valor_limpio)
        cedula_base = valor_limpio[:10] if valida else ""
        return {
            "es_valido": valida,
            "tipo": "RUC",
            "valor": valor_limpio,
            "error": msg if not valida else None,
            "cedula_base": cedula_base
        }
    else:
        return {
            "es_valido": False,
            "tipo": "INVALIDO",
            "valor": valor_limpio,
            "error": f"Longitud incorrecta ({longitud} dígitos). La cédula debe tener 10 dígitos y el RUC 13 dígitos.",
            "cedula_base": ""
        }


def _validar_cedula_algoritmo(cedula: str) -> tuple[bool, str | None]:
    """
    Algoritmo oficial de validación de cédula ecuatoriana (Módulo 10).
    """
    if len(cedula) != 10:
        return False, "La cédula debe tener exactamente 10 dígitos."
    
    provincia = int(cedula[:2])
    # Provincias 01 a 24 o 30 (ecuatorianos en el exterior)
    if not (1 <= provincia <= 24 or provincia == 30):
        return False, f"Código de provincia inválido ({cedula[:2]})."
    
    tercer_digito = int(cedula[2])
    if tercer_digito >= 6:
        return False, f"Tercer dígito inválido ({tercer_digito}) para persona natural."
    
    coeficientes = [2, 1, 2, 1, 2, 1, 2, 1, 2]
    suma = 0
    for i in range(9):
        mult = int(cedula[i]) * coeficientes[i]
        if mult >= 10:
            mult -= 9
        suma += mult
    
    digito_verificador = (10 - (suma % 10)) % 10
    if digito_verificador != int(cedula[9]):
        return False, "El dígito verificador de la cédula no coincide."
    
    return True, None


def _validar_ruc_algoritmo(ruc: str) -> tuple[bool, str | None]:
    """
    Validación de RUC ecuatoriano:
    - Persona natural (10 dígitos de cédula válida + establecimiento '001' o superior)
    - Sociedad privada / extranjera (tercer dígito = 9, módulo 11)
    - Sociedad pública (tercer dígito = 6, módulo 11)
    """
    if len(ruc) != 13:
        return False, "El RUC debe tener exactamente 13 dígitos."
    
    provincia = int(ruc[:2])
    if not (1 <= provincia <= 24 or provincia == 30):
        return False, f"Código de provincia de RUC inválido ({ruc[:2]})."
    
    tercer_digito = int(ruc[2])
    
    # 1. Persona natural (tercer dígito < 6)
    if tercer_digito < 6:
        es_ced_valida, msg = _validar_cedula_algoritmo(ruc[:10])
        if not es_ced_valida:
            return False, f"Los primeros 10 dígitos del RUC no corresponden a una cédula válida: {msg}"
        establecimiento = int(ruc[10:])
        if establecimiento < 1:
            return False, "El código de establecimiento del RUC debe ser al menos 001."
        return True, None
    
    # 2. Sociedad privada o extranjera (tercer dígito = 9)
    elif tercer_digito == 9:
        coeficientes = [4, 3, 2, 7, 6, 5, 4, 3, 2]
        suma = sum(int(ruc[i]) * coeficientes[i] for i in range(9))
        residuo = suma % 11
        digito_verificador = 0 if residuo == 0 else 11 - residuo
        if digito_verificador != int(ruc[9]):
            return False, "Dígito verificador de RUC de sociedad privada inválido."
        if int(ruc[10:]) < 1:
            return False, "El código de establecimiento del RUC debe ser al menos 001."
        return True, None
    
    # 3. Sociedad pública (tercer dígito = 6)
    elif tercer_digito == 6:
        coeficientes = [3, 2, 7, 6, 5, 4, 3, 2]
        suma = sum(int(ruc[i]) * coeficientes[i] for i in range(8))
        residuo = suma % 11
        digito_verificador = 0 if residuo == 0 else 11 - residuo
        if digito_verificador != int(ruc[8]):
            return False, "Dígito verificador de RUC de institución pública inválido."
        if int(ruc[9:]) < 1:
            return False, "El código de establecimiento del RUC debe ser al menos 001."
        return True, None
        
    return False, f"Tercer dígito de RUC no reconocido ({tercer_digito})."
