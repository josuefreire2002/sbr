import logging
import re

import requests
from bs4 import BeautifulSoup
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

URL_FISCALIA = "https://www.gestiondefiscalias.gob.ec/siaf/comunes/noticiasdelito/info_mod.php"
MENSAJE_SIN_REGISTROS = re.compile(
    r"¡?(?:sin (?:registros|resultados)|"
    r"no (?:se encontr(?:aron|[oó])|se registran|hay|existen?) "
    r"(?:registros?|resultados?|noticias del delito|denuncias?|informaci[oó]n)"
    r"(?: (?:para|con) (?:esta|la|el|los) [^.?!]+)?)[.!]?",
    re.IGNORECASE,
)

def consultar_fiscalia_requests(identificacion: str) -> dict:
    """
    Consulta el portal de noticias del delito de la Fiscalía General del Estado.
    Requiere cédula (10 dígitos). Si recibe RUC de persona natural, utiliza los 10 primeros dígitos.
    """
    ahora_str = timezone.now().strftime("%Y-%m-%d %H:%M:%S")
    val = validar_identificacion(identificacion)
    
    if not val["es_valido"]:
        return {
            "status": STATUS_ERROR_VALIDACION,
            "fuente": "Fiscalía General del Estado",
            "fecha_consulta": ahora_str,
            "mensaje": val["error"] or "Identificación no válida.",
            "data": []
        }
    
    cedula = val["cedula_base"]
    if not cedula or len(cedula) != 10:
        return {
            "status": STATUS_ERROR_VALIDACION,
            "fuente": "Fiscalía General del Estado",
            "fecha_consulta": ahora_str,
            "mensaje": "La consulta en Fiscalía requiere una cédula de 10 dígitos.",
            "data": []
        }

    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/121.0.0.0 Safari/537.36",
        "Accept": "*/*",
        "Referer": "https://www.gestiondefiscalias.gob.ec/siaf/informacion/web/noticiasdelito/index.php",
        "X-Requested-With": "XMLHttpRequest"
    }

    parametro_php = f'a:1:{{i:0;s:10:"{cedula}";}}'
    params = {"businfo": parametro_php}

    try:
        response = requests.get(
            URL_FISCALIA,
            params=params,
            headers=headers,
            timeout=(5.0, 10.0)
        )
        
        if response.status_code == 200:
            soup = BeautifulSoup(response.text, "html.parser")
            tablas = soup.find_all("table")
            
            lista_final = []
            denuncia_actual = None

            for tabla in tablas:
                th = tabla.find("th")
                titulo = th.get_text(" ", strip=True).upper() if th else ""
                tds = [td.text.strip() for td in tabla.find_all("td") if td.text.strip()]

                if "NOTICIA DEL DELITO" in titulo:
                    # Extraer el número de noticia del título si viene allí
                    num_limpio = titulo.replace("NOTICIA DEL DELITO", "").replace("NRO.", "").replace("NRO", "").replace(":", "").strip()
                    denuncia_actual = {
                        "numero_denuncia": num_limpio or "No especificado",
                        "delito": "No especifica",
                        "lugar": "No especifica",
                        "fecha_hora": "No especifica"
                    }
                    
                    texto_celdas = [t.upper() for t in tds]
                    for i, texto in enumerate(texto_celdas):
                        if "LUGAR" in texto and i + 1 < len(tds):
                            denuncia_actual["lugar"] = tds[i+1]
                        if "DELITO" in texto and i + 1 < len(tds):
                            denuncia_actual["delito"] = tds[i+1]
                        if "FECHA" in texto and i + 1 < len(tds):
                            fecha = tds[i+1]
                            hora = ""
                            if "HORA" in texto_celdas and texto_celdas.index("HORA") + 1 < len(tds):
                                hora = tds[texto_celdas.index("HORA") + 1]
                            denuncia_actual["fecha_hora"] = f"{fecha} {hora}".strip()

                elif "SUJETOS" in titulo and denuncia_actual:
                    for fila in tabla.find_all("tr"):
                        if fila.find_parent("table") is not tabla:
                            continue
                        celdas = fila.find_all("td", recursive=False)
                        if len(celdas) != 3:
                            continue
                        id_sujeto, nombre_sujeto, rol_sujeto = (
                            celda.get_text(" ", strip=True) for celda in celdas
                        )
                        if id_sujeto == cedula and nombre_sujeto:
                            lista_final.append({
                                "numero_denuncia": denuncia_actual["numero_denuncia"],
                                "nombres": nombre_sujeto,
                                "rol_estado": rol_sujeto,
                                "delito": denuncia_actual["delito"],
                                "lugar": denuncia_actual["lugar"],
                                "fecha_hora": denuncia_actual["fecha_hora"]
                            })
            
            if lista_final:
                return {
                    "status": STATUS_OK_CON_DATOS,
                    "fuente": "Fiscalía General del Estado",
                    "fecha_consulta": ahora_str,
                    "total": len(lista_final),
                    "mensaje": "Se encontraron registros en la Fiscalía General del Estado.",
                    "data": lista_final
                }

            textos = [soup.get_text(" ", strip=True), *soup.stripped_strings]
            sin_registros = any(
                MENSAJE_SIN_REGISTROS.fullmatch(" ".join(texto.split())) for texto in textos
            )
            return {
                "status": STATUS_OK_SIN_DATOS if sin_registros else STATUS_ERROR_NO_DISPONIBLE,
                "fuente": "Fiscalía General del Estado",
                "fecha_consulta": ahora_str,
                "total": 0,
                "mensaje": (
                    "No se registran noticias del delito para la identificación consultada."
                    if sin_registros
                    else "La respuesta de Fiscalía no permitió verificar si hay registros."
                ),
                "data": []
            }
        else:
            return {
                "status": STATUS_ERROR_NO_DISPONIBLE,
                "fuente": "Fiscalía General del Estado",
                "fecha_consulta": ahora_str,
                "mensaje": f"El servicio de la Fiscalía respondió con código HTTP {response.status_code}.",
                "data": []
            }

    except requests.exceptions.Timeout:
        logger.warning("Timeout al conectar con Fiscalía.")
        return {
            "status": STATUS_ERROR_TIMEOUT,
            "fuente": "Fiscalía General del Estado",
            "fecha_consulta": ahora_str,
            "mensaje": "Tiempo de espera agotado al conectar con el servidor de la Fiscalía.",
            "data": []
        }
    except requests.exceptions.RequestException as e:
        logger.warning("Fallo de red con Fiscalía: %s", type(e).__name__)
        return {
            "status": STATUS_ERROR_NO_DISPONIBLE,
            "fuente": "Fiscalía General del Estado",
            "fecha_consulta": ahora_str,
            "mensaje": "No fue posible conectar con el servidor de la Fiscalía.",
            "data": []
        }
    except Exception as e:
        logger.error("Error inesperado en consulta de Fiscalía: %s", e)
        return {
            "status": STATUS_ERROR_NO_DISPONIBLE,
            "fuente": "Fiscalía General del Estado",
            "fecha_consulta": ahora_str,
            "mensaje": "Ocurrió un error inesperado al procesar la información de la Fiscalía.",
            "data": []
        }
