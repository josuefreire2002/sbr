import logging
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

URL_SRI = "https://srienlinea.sri.gob.ec/sri-catastro-sujeto-servicio-internet/rest/ConsolidadoContribuyente/obtenerPorNumerosRuc"

def consultar_sri_requests(identificacion: str) -> dict:
    """
    Consulta el catastro del Servicio de Rentas Internas (SRI).
    Acepta Cédula (10 dígitos) o RUC (13 dígitos).
    """
    ahora_str = timezone.now().strftime("%Y-%m-%d %H:%M:%S")
    val = validar_identificacion(identificacion)
    
    if not val["es_valido"]:
        return {
            "status": STATUS_ERROR_VALIDACION,
            "fuente": "Servicio de Rentas Internas (SRI)",
            "fecha_consulta": ahora_str,
            "nombre_oficial": "",
            "mensaje": val["error"] or "Identificación no válida.",
            "data_completa": {}
        }
    
    # Si es cédula de 10 dígitos, agregamos 001 para la consulta en catastro RUC
    valor = val["valor"]
    ruc = valor if val["tipo"] == "RUC" else f"{valor}001"
    
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/121.0.0.0 Safari/537.36",
        "Accept": "application/json, text/plain, */*",
        "Origin": "https://srienlinea.sri.gob.ec",
        "Referer": "https://srienlinea.sri.gob.ec/sri-en-linea/SriRucWeb/ConsultaRuc/Consultas/consultaRuc"
    }
    
    try:
        response = requests.get(
            URL_SRI,
            params={"ruc": ruc},
            headers=headers,
            timeout=(5.0, 10.0)
        )
        
        if response.status_code == 200:
            try:
                data = response.json()
                if not isinstance(data, list):
                    raise ValueError("El catastro no devolvió una lista.")
                if data and (
                    not isinstance(data[0], dict) or str(data[0].get("numeroRuc") or "") != ruc
                ):
                    raise ValueError("El catastro no devolvió el contribuyente solicitado.")
            except ValueError:
                return {
                    "status": STATUS_ERROR_NO_DISPONIBLE,
                    "fuente": "Servicio de Rentas Internas (SRI)",
                    "fecha_consulta": ahora_str,
                    "nombre_oficial": "",
                    "mensaje": "La respuesta del SRI no tuvo el formato esperado.",
                    "data_completa": {}
                }
                
            if data:
                contribuyente = data[0]
                return {
                    "status": STATUS_OK_CON_DATOS,
                    "fuente": "Servicio de Rentas Internas (SRI)",
                    "fecha_consulta": ahora_str,
                    "nombre_oficial": contribuyente.get("razonSocial", "") or "",
                    "mensaje": "Registro encontrado en el catastro del SRI.",
                    "data_completa": contribuyente
                }
            else:
                return {
                    "status": STATUS_OK_SIN_DATOS,
                    "fuente": "Servicio de Rentas Internas (SRI)",
                    "fecha_consulta": ahora_str,
                    "nombre_oficial": "",
                    "mensaje": "No se encontraron registros de RUC activo en el SRI para esta identificación.",
                    "data_completa": {}
                }
                
        elif response.status_code in [204, 404]:
            return {
                "status": STATUS_OK_SIN_DATOS,
                "fuente": "Servicio de Rentas Internas (SRI)",
                "fecha_consulta": ahora_str,
                "nombre_oficial": "",
                "mensaje": "No se encontraron registros de RUC en el catastro del SRI.",
                "data_completa": {}
            }
            
        elif response.status_code in [500, 502, 503, 504]:
            return {
                "status": STATUS_ERROR_NO_DISPONIBLE,
                "fuente": "Servicio de Rentas Internas (SRI)",
                "fecha_consulta": ahora_str,
                "nombre_oficial": "",
                "mensaje": "El portal del SRI se encuentra temporalmente fuera de servicio.",
                "data_completa": {}
            }
        else:
            return {
                "status": STATUS_ERROR_NO_DISPONIBLE,
                "fuente": "Servicio de Rentas Internas (SRI)",
                "fecha_consulta": ahora_str,
                "nombre_oficial": "",
                "mensaje": f"El servicio del SRI respondió con código HTTP {response.status_code}.",
                "data_completa": {}
            }
            
    except requests.exceptions.Timeout:
        logger.warning("Timeout al conectar con SRI para consulta externa.")
        return {
            "status": STATUS_ERROR_TIMEOUT,
            "fuente": "Servicio de Rentas Internas (SRI)",
            "fecha_consulta": ahora_str,
            "nombre_oficial": "",
            "mensaje": "Tiempo de espera agotado al conectar con el servidor del SRI.",
            "data_completa": {}
        }
    except requests.exceptions.RequestException as e:
        logger.warning("Fallo de conexión con SRI: %s", type(e).__name__)
        return {
            "status": STATUS_ERROR_NO_DISPONIBLE,
            "fuente": "Servicio de Rentas Internas (SRI)",
            "fecha_consulta": ahora_str,
            "nombre_oficial": "",
            "mensaje": "No fue posible conectar con el servidor del SRI. Verifique la conexión a internet.",
            "data_completa": {}
        }
    except Exception as e:
        logger.error("Error inesperado en consulta SRI: %s", e)
        return {
            "status": STATUS_ERROR_NO_DISPONIBLE,
            "fuente": "Servicio de Rentas Internas (SRI)",
            "fecha_consulta": ahora_str,
            "nombre_oficial": "",
            "mensaje": "Ocurrió un error inesperado al procesar la respuesta del SRI.",
            "data_completa": {}
        }
