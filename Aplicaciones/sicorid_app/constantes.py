"""
Constantes estándar para el módulo de consultas externas (SICORID).
"""

STATUS_OK_CON_DATOS = "OK_CON_DATOS"
STATUS_OK_SIN_DATOS = "OK_SIN_DATOS"
STATUS_ERROR_NO_DISPONIBLE = "ERROR_NO_DISPONIBLE"
STATUS_ERROR_TIMEOUT = "ERROR_TIMEOUT"
STATUS_ERROR_VALIDACION = "ERROR_VALIDACION"

FUENTES_PERMITIDAS = ("sri", "fiscalia", "judicatura")
VERSION_FORMATO_CONSULTA = 2

ETIQUETAS_ESTADO = {
    STATUS_OK_CON_DATOS: "Registros encontrados",
    STATUS_OK_SIN_DATOS: "Sin registros encontrados",
    STATUS_ERROR_NO_DISPONIBLE: "Fuente no disponible",
    STATUS_ERROR_TIMEOUT: "Tiempo de espera agotado",
    STATUS_ERROR_VALIDACION: "Identificación inválida",
}
