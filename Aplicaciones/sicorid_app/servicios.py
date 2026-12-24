import json
import logging
from .constantes import (
    FUENTES_PERMITIDAS,
    STATUS_OK_CON_DATOS,
    STATUS_ERROR_VALIDACION,
    VERSION_FORMATO_CONSULTA,
)
from .validadores import validar_identificacion
from .scraper_sri import consultar_sri_requests
from .scraper_fiscalia import consultar_fiscalia_requests
from .scraper_judicatura import consultar_judicatura_requests
from .models import RegistroConsulta

logger = logging.getLogger("sicorid_app")

def enmascarar_identificacion(identificacion: str) -> str:
    """Enmascara la cédula o RUC para auditoría (ej: 05******68)."""
    if not identificacion or len(identificacion) < 4:
        return "****"
    return f"{identificacion[:2]}******{identificacion[-2:]}"

def registrar_auditoria_consulta(usuario, fuente: str, estado: str, identificacion: str, cliente_id=None, ip_address=None):
    """
    Registra en los logs y en LogActividad (si está disponible en sbr_app)
    de forma mínima: quién consulta, cuándo, fuente, estado e ID del cliente si existe.
    Nunca registra la cédula completa ni respuestas completas.
    """
    id_enmascarada = enmascarar_identificacion(identificacion)
    username = getattr(usuario, "username", "anonimo")
    
    # 1. Log en el logger de la aplicación
    logger.info(
        "Consulta externa realizada. Usuario: %s | Fuente: %s | Estado: %s | ClienteID: %s | ID: %s",
        username, fuente, estado, cliente_id or "N/A", id_enmascarada
    )
    
    # 2. Registro en LogActividad de sbr_app para trazabilidad interna
    try:
        from Aplicaciones.sbr_app.models import LogActividad
        detalle_dict = {
            "fuente": fuente,
            "estado": estado,
            "cliente_id": cliente_id,
            "identificacion_enmascarada": id_enmascarada
        }
        LogActividad.objects.create(
            usuario=usuario if getattr(usuario, "is_authenticated", False) else None,
            accion="Consulta Externa (SICORID)",
            detalle=json.dumps(detalle_dict, ensure_ascii=False),
            ip_address=ip_address
        )
    except Exception as e:
        logger.debug("No se pudo registrar en LogActividad: %s", e)

def buscar_cliente_relacionado(cedula_base: str):
    """Busca si la cédula pertenece a un cliente registrado en el CRM."""
    if not cedula_base:
        return None
    try:
        from Aplicaciones.sbr_app.models import Cliente
        return Cliente.objects.filter(cedula=cedula_base).first()
    except Exception:
        return None

def consultar_unificada(usuario, identificacion: str, forzar_refresco: bool = False, ip_address: str = None) -> dict:
    """
    Orquesta la consulta integral en SRI, Judicatura y Fiscalía.
    Reutiliza la caché de RegistroConsulta si está vigente y no se fuerza el refresco.
    """
    val = validar_identificacion(identificacion)
    if not val["es_valido"]:
        return {
            "es_valido": False,
            "error_validacion": val["error"],
            "identificacion": identificacion,
            "cliente_relacionado": None,
            "res_sri": None,
            "res_judicatura": None,
            "res_fiscalia": None,
            "desde_bd": False,
            "fecha_bd": None
        }

    valor_limpio = val["valor"]
    cedula_base = val["cedula_base"]
    cliente = buscar_cliente_relacionado(cedula_base)
    cliente_id = cliente.id if cliente else None

    # Intentar obtener de la caché interna (RegistroConsulta)
    registro = RegistroConsulta.objects.filter(cedula=valor_limpio).first()
    
    if registro and not forzar_refresco and registro.es_valido(dias_vigencia=7):
        logger.info("Hit en caché para identificación %s", enmascarar_identificacion(valor_limpio))
        registrar_auditoria_consulta(usuario, "UNIFICADA_CACHE", "OK_CACHE", valor_limpio, cliente_id, ip_address)
        return {
            "es_valido": True,
            "error_validacion": None,
            "identificacion": valor_limpio,
            "tipo_identificacion": val["tipo"],
            "cliente_relacionado": cliente,
            "nombre_oficial": registro.nombre_oficial or "",
            "res_sri": registro.datos_sri,
            "res_judicatura": registro.datos_judicatura,
            "res_fiscalia": registro.datos_fiscalia,
            "desde_bd": True,
            "fecha_bd": registro.ultima_actualizacion
        }

    # Ejecución de consultas externas
    # 1. SRI
    res_sri = consultar_sri_requests(valor_limpio)
    nombre_oficial = res_sri.get("nombre_oficial", "") if res_sri.get("status") == STATUS_OK_CON_DATOS else ""
    registrar_auditoria_consulta(usuario, "SRI", res_sri.get("status", "DESCONOCIDO"), valor_limpio, cliente_id, ip_address)

    # 2. Judicatura (búsqueda por cédula)
    res_judicatura = consultar_judicatura_requests(cedula_base)
    registrar_auditoria_consulta(usuario, "JUDICATURA", res_judicatura.get("status", "DESCONOCIDO"), valor_limpio, cliente_id, ip_address)

    # 3. Fiscalía
    res_fiscalia = consultar_fiscalia_requests(cedula_base)
    registrar_auditoria_consulta(usuario, "FISCALIA", res_fiscalia.get("status", "DESCONOCIDO"), valor_limpio, cliente_id, ip_address)

    # Actualizar caché en la base de datos
    datos = {
        "datos_sri": res_sri,
        "datos_judicatura": {**res_judicatura, "version_formato": VERSION_FORMATO_CONSULTA},
        "datos_fiscalia": {**res_fiscalia, "version_formato": VERSION_FORMATO_CONSULTA},
    }
    if nombre_oficial:
        datos["nombre_oficial"] = nombre_oficial
    registro, _ = RegistroConsulta.objects.update_or_create(cedula=valor_limpio, defaults=datos)

    return {
        "es_valido": True,
        "error_validacion": None,
        "identificacion": valor_limpio,
        "tipo_identificacion": val["tipo"],
        "cliente_relacionado": cliente,
        "nombre_oficial": nombre_oficial or registro.nombre_oficial or "",
        "res_sri": res_sri,
        "res_judicatura": res_judicatura,
        "res_fiscalia": res_fiscalia,
        "desde_bd": False,
        "fecha_bd": registro.ultima_actualizacion
    }

def consultar_fuente_individual(usuario, fuente: str, identificacion: str, ip_address: str = None) -> dict:
    """
    Ejecuta la consulta en una única fuente permitida ('sri', 'fiscalia' o 'judicatura').
    """
    if fuente not in FUENTES_PERMITIDAS:
        raise ValueError(f"Fuente no permitida: {fuente}. Fuentes válidas: {FUENTES_PERMITIDAS}")

    val = validar_identificacion(identificacion)
    if not val["es_valido"]:
        return {
            "status": STATUS_ERROR_VALIDACION,
            "fuente": fuente,
            "mensaje": val["error"],
            "data": None
        }

    valor_limpio = val["valor"]
    cedula_base = val["cedula_base"]
    cliente = buscar_cliente_relacionado(cedula_base)
    cliente_id = cliente.id if cliente else None

    if fuente == "sri":
        resultado = consultar_sri_requests(valor_limpio)
    elif fuente == "fiscalia":
        resultado = consultar_fiscalia_requests(cedula_base)
    elif fuente == "judicatura":
        resultado = consultar_judicatura_requests(cedula_base)

    registrar_auditoria_consulta(usuario, fuente.upper(), resultado.get("status", "DESCONOCIDO"), valor_limpio, cliente_id, ip_address)
    resultado["cliente_relacionado"] = cliente
    return resultado
