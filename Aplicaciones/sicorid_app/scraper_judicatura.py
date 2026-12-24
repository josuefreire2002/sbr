import logging
from itertools import count

import requests
from django.utils import timezone
from .constantes import (
    STATUS_OK_CON_DATOS,
    STATUS_OK_SIN_DATOS,
    STATUS_ERROR_NO_DISPONIBLE,
    STATUS_ERROR_TIMEOUT,
    STATUS_ERROR_VALIDACION,
)
from .validadores import validar_identificacion

logger = logging.getLogger(__name__)

URL_JUDICATURA_BUSCAR = "https://api.funcionjudicial.gob.ec/EXPEL-CONSULTA-CAUSAS-SERVICE/api/consulta-causas/informacion/buscarCausas"
URL_JUDICATURA_INCIDENTE = "https://api.funcionjudicial.gob.ec/EXPEL-CONSULTA-CAUSAS-CLEX-SERVICE/api/consulta-causas-clex/informacion/getIncidenteJudicatura/"
TAMANO_PAGINA = 10

def consultar_judicatura_requests(identificacion: str) -> dict:
    """Consulta causas en e-SATJE por cédula del demandado o procesado."""
    ahora_str = timezone.now().strftime("%Y-%m-%d %H:%M:%S")
    val = validar_identificacion(identificacion)
    
    if not val["es_valido"]:
        return {
            "status": STATUS_ERROR_VALIDACION,
            "fuente": "Consejo de la Judicatura (Función Judicial)",
            "fecha_consulta": ahora_str,
            "total": 0,
            "mensaje": val["error"] or "Identificación no válida.",
            "data": []
        }
    
    cedula = val["cedula_base"]
    if not cedula or len(cedula) != 10:
        return {
            "status": STATUS_ERROR_VALIDACION,
            "fuente": "Consejo de la Judicatura (Función Judicial)",
            "fecha_consulta": ahora_str,
            "total": 0,
            "mensaje": "La consulta judicial requiere una cédula válida de 10 dígitos.",
            "data": []
        }

    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/plain, */*",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/121.0.0.0 Safari/537.36",
        "Origin": "https://procesosjudiciales.funcionjudicial.gob.ec",
        "Referer": "https://procesosjudiciales.funcionjudicial.gob.ec/"
    }

    payload_cedula = {
        "numeroCausa": "",
        "actor": {"cedulaActor": "", "nombreActor": ""},
        "demandado": {"cedulaDemandado": cedula, "nombreDemandado": ""},
        "numeroFiscalia": "",
        "pageSize": TAMANO_PAGINA,
        "provincia": "",
        "recaptcha": "verdad"
    }

    causas = {}
    error_busqueda = None
    estado_error = STATUS_ERROR_NO_DISPONIBLE
    try:
        for pagina in count(1):
            respuesta = requests.post(
                URL_JUDICATURA_BUSCAR,
                params={"page": pagina, "size": TAMANO_PAGINA},
                json={**payload_cedula, "first": pagina},
                headers=headers,
                timeout=(5.0, 10.0),
            )
            if respuesta.status_code == 204:
                break
            if respuesta.status_code != 200:
                error_busqueda = f"El servicio judicial respondió con código HTTP {respuesta.status_code}."
                break

            datos = respuesta.json()
            if not isinstance(datos, list):
                raise ValueError("La página de causas no contiene una lista.")
            causas_pagina = {}
            for item in datos:
                if not isinstance(item, dict):
                    raise ValueError("La página contiene una causa con formato no válido.")
                id_juicio = str(item.get("idJuicio") or item.get("numeroCausa") or "").strip()
                if not id_juicio:
                    raise ValueError("La página contiene una causa sin número de juicio.")
                causas_pagina.setdefault(id_juicio, item)

            if causas_pagina and causas_pagina.keys() <= causas.keys():
                error_busqueda = "El servicio judicial repitió una página de resultados."
                break
            for id_juicio, item in causas_pagina.items():
                causas.setdefault(id_juicio, item)
            if len(datos) < TAMANO_PAGINA:
                break
    except requests.exceptions.Timeout:
        estado_error = STATUS_ERROR_TIMEOUT
        error_busqueda = "Tiempo de espera agotado al conectar con el Consejo de la Judicatura."
    except requests.exceptions.JSONDecodeError:
        error_busqueda = "La respuesta de la Función Judicial no es un JSON válido."
    except requests.exceptions.RequestException as e:
        logger.warning("Fallo de red con Judicatura: %s", type(e).__name__)
        error_busqueda = "No fue posible conectar con el sistema de la Función Judicial."
    except ValueError:
        error_busqueda = "La respuesta de la Función Judicial no tuvo el formato esperado."

    if error_busqueda and not causas:
        return {
            "status": estado_error,
            "fuente": "Consejo de la Judicatura (Función Judicial)",
            "fecha_consulta": ahora_str,
            "total": 0,
            "mensaje": error_busqueda,
            "data": []
        }

    headers_detalle = {**headers, "Accept": "application/vnd.api.v1+json, application/json, */*"}
    lista_procesos = []
    detalles_incompletos = False
    for id_juicio, item in causas.items():
        fecha_limpia = str(item.get("fechaIngreso") or "").split("T", 1)[0]

        proceso = {
            "no_proceso": id_juicio,
            "fecha_ingreso": fecha_limpia or "No registra",
            "accion_infraccion": item.get("nombreDelito") or item.get("materia") or "No especifica",
            "detalles_incidencias": [],
        }

        # Consulta de incidentes con timeout seguro
        url_detalle = f"{URL_JUDICATURA_INCIDENTE}{id_juicio}"
        try:
            res_detalle = requests.get(url_detalle, headers=headers_detalle, timeout=(3.0, 5.0))
            if res_detalle.status_code == 200:
                proceso["detalles_incidencias"] = _extraer_incidencias(res_detalle.json())
            elif res_detalle.status_code != 204:
                raise ValueError(f"HTTP {res_detalle.status_code}")
        except (requests.exceptions.RequestException, ValueError) as e:
            logger.debug("No se pudieron cargar los incidentes: %s", type(e).__name__)
            proceso["incidencias_no_disponibles"] = True
            detalles_incompletos = True

        lista_procesos.append(proceso)

    advertencias = []
    if error_busqueda:
        advertencias.append(f"No se pudieron consultar todas las páginas de causas. {error_busqueda}")
    if detalles_incompletos:
        advertencias.append("No se pudieron consultar los incidentes de algunas causas.")

    if lista_procesos:
        return {
            "status": STATUS_OK_CON_DATOS,
            "fuente": "Consejo de la Judicatura (Función Judicial)",
            "fecha_consulta": ahora_str,
            "total": len(lista_procesos),
            "mensaje": f"Se encontraron {len(lista_procesos)} causa(s) judicial(es).",
            "advertencia": " ".join(advertencias),
            "data": lista_procesos
        }

    return {
        "status": STATUS_OK_SIN_DATOS,
        "fuente": "Consejo de la Judicatura (Función Judicial)",
        "fecha_consulta": ahora_str,
        "total": 0,
        "mensaje": "No se encontraron causas judiciales registradas para la identificación consultada.",
        "data": []
    }


def _extraer_incidencias(datos_detalle):
    if not isinstance(datos_detalle, list):
        raise ValueError("El detalle judicial no contiene una lista.")

    detalles = []
    for judicatura in datos_detalle:
        if not isinstance(judicatura, dict):
            raise ValueError("El detalle contiene una judicatura con formato no válido.")
        incidentes = judicatura.get("lstIncidenteJudicatura")
        if not isinstance(incidentes, list):
            raise ValueError("La judicatura no devolvió una lista de incidentes.")
        for incidente in incidentes:
            if not isinstance(incidente, dict):
                raise ValueError("El detalle contiene un incidente con formato no válido.")
            fecha = str(
                incidente.get("fechaIngreso") or incidente.get("fechaSorteo")
                or incidente.get("fecha") or incidente.get("fechaCreacion")
                or incidente.get("fechaCrea") or "No registra"
            )
            detalles.append({
                "no_incidente": str(incidente.get("idIncidenteJudicatura") or incidente.get("numeroIncidente") or "1"),
                "judicatura": judicatura.get("nombreJudicatura", "No especifica"),
                "ciudad": judicatura.get("ciudad", "No especifica"),
                "fecha": fecha.replace("T", " ")[:16] if "T" in fecha else fecha,
                "actores": _extraer_personas(incidente, ("lstLitiganteActor", "litiganteActor", "actores", "actor")),
                "demandados": _extraer_personas(incidente, ("lstLitiganteDemandado", "litiganteDemandado", "demandados", "demandado")),
            })
    return detalles


def _extraer_personas(incidente, claves):
    for clave in claves:
        valor = incidente.get(clave)
        if isinstance(valor, str) and valor.strip():
            return valor.strip()
        if isinstance(valor, list):
            nombres = []
            for persona in valor:
                if isinstance(persona, dict):
                    persona = (
                        persona.get("nombresLitigante") or persona.get("nombreLitigante")
                        or persona.get("nombre") or persona.get("nombres") or ""
                    )
                if isinstance(persona, str) and persona.strip():
                    nombres.append(persona.strip())
            if nombres:
                return ", ".join(nombres)
    return "No registra"
