import requests
import time
from bs4 import BeautifulSoup

def consultar_ant_requests(cedula):
    url_base = "https://consultaweb.ant.gob.ec/PortalWEB/paginas/clientes/"
    
    headers_base = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/145.0.0.0 Safari/537.36",
        "Accept": "application/json, text/javascript, */*; q=0.01",
        "Accept-Language": "es-ES,es;q=0.5",
        "Connection": "keep-alive",
        "X-Requested-With": "XMLHttpRequest",
        "sec-ch-ua": "\"Not:A-Brand\";v=\"99\", \"Brave\";v=\"145\", \"Chromium\";v=\"145\"",
        "sec-ch-ua-mobile": "?0",
        "sec-ch-ua-platform": "\"Windows\""
    }

    session = requests.Session()

    resultado = {
        "status": "ERROR",
        "mensaje": "Error desconocido",
        "id_persona": None,
        "puntos": [],
        "multas": []
    }

    try:
        # --- PASO 0: Robar Cookie ---
        print("[*] ANT: Paso 0 - Obteniendo ticket de sesión...")
        session.get(f"{url_base}clp_criterio_consulta.jsp", headers={"User-Agent": headers_base["User-Agent"]}, timeout=15)

        # --- PASO 1: Obtener ID ---
        print(f"[*] ANT: Paso 1 - Consultando cédula {cedula}...")
        headers_post = headers_base.copy()
        headers_post["Content-Type"] = "application/x-www-form-urlencoded; charset=UTF-8"
        headers_post["Referer"] = f"{url_base}clp_criterio_consulta.jsp"
        
        payload_persona = f"ps_tipo_identificacion=CED&ps_identificacion={cedula}"
        res_1 = session.post(f"{url_base}clp_json_consulta_persona.jsp", data=payload_persona, headers=headers_post, timeout=15)
        
        if res_1.status_code != 200:
            return {"status": "ERROR", "mensaje": f"Fallo en Paso 1: HTTP {res_1.status_code}"}
            
        id_persona = res_1.json().get("id_persona")
        if not id_persona:
            return {"status": "OK", "mensaje": "No registra licencia en la ANT.", "puntos": [], "multas": []}
            
        resultado["id_persona"] = id_persona
        print(f"[+] ANT: ID capturado ({id_persona}).")

        time.sleep(1)

        # --- PASO 2: Extraer PUNTOS ---
        print("[*] ANT: Paso 2 - Extrayendo puntos de licencia...")
        headers_puntos = headers_base.copy()
        headers_puntos["Referer"] = f"{url_base}clp_grid_puntos.jsp?ps_id_persona={id_persona}"
        
        params_puntos = {
            "ps_opcion": "P",
            "ps_id_persona": id_persona,
            "ps_id_empresa": "01",
            "_search": "false",
            "nd": str(int(time.time() * 1000)),
            "rows": "50",
            "page": "1",
            "sidx": "fecha_transaccion",
            "sord": "desc"
        }
        
        res_puntos = session.get(f"{url_base}clp_json_puntos.jsp", params=params_puntos, headers=headers_puntos, timeout=15)
        
        if res_puntos.status_code == 200 and res_puntos.text.strip().startswith('{'):
            datos_puntos = res_puntos.json()
            resultado["puntos"] = datos_puntos.get("rows", [])
            print(f"[+] ÉXITO: {len(resultado['puntos'])} registros de puntos.")

        time.sleep(1)

        # --- PASO 3: Extraer MULTAS (Con las variables fantasma) ---
        print("[*] ANT: Paso 3 - Extrayendo multas...")
        
        # Actualizamos el referer exactamente como lo pedía la ANT
        referer_multas = f"{url_base}clp_grid_citaciones.jsp?ps_tipo_identificacion=CED&ps_identificacion={cedula}&ps_placa="
        headers_multas = headers_base.copy()
        headers_multas["Referer"] = referer_multas
        
        # Agregamos TODAS las variables que descubriste en el cURL
        params_multas = {
            "ps_opcion": "P",
            "ps_id_contrato": "",          # Variable fantasma 1
            "ps_id_persona": id_persona,
            "ps_placa": "",                # Variable fantasma 2
            "ps_identificacion": cedula,   # Exigen la cédula de nuevo
            "ps_tipo_identificacion": "CED",
            "_search": "false",
            "nd": str(int(time.time() * 1000)),
            "rows": "50",
            "page": "1",
            "sidx": "fecha_emision",       # Corregido el campo de ordenamiento
            "sord": "desc"
        }
        
        res_multas = session.get(f"{url_base}clp_json_citaciones.jsp", params=params_multas, headers=headers_multas, timeout=15)

        if res_multas.status_code == 200 and res_multas.text.strip().startswith('{'):
            datos_multas = res_multas.json()
            resultado["multas"] = datos_multas.get("rows", [])
            print(f"[+] ÉXITO: {len(resultado['multas'])} multas encontradas.")
        else:
            print(f"[-] No se extrajeron multas. Código: {res_multas.status_code}")

        resultado["status"] = "OK"
        resultado["mensaje"] = "Consulta completada con éxito."
        return resultado

    except Exception as e:
        return {"status": "ERROR", "mensaje": f"Excepción interna: {str(e)}"}


def consultar_detalle_multa_ant(id_factura, cedula):
    url_base = "https://consultaweb.ant.gob.ec/PortalWEB/paginas/clientes/"
    
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Connection": "keep-alive"
    }
    
    try:
        session = requests.Session()
        
        # --- CALENTAMIENTO DEL SERVIDOR ---
        # Paso 0: Robar el ticket inicial (JSESSIONID)
        session.get(f"{url_base}clp_criterio_consulta.jsp", headers=headers, timeout=10)
        
        # Paso 1: Inyectar la cédula en la sesión del Tomcat para que no colapse
        headers_post = headers.copy()
        headers_post["Content-Type"] = "application/x-www-form-urlencoded; charset=UTF-8"
        payload = f"ps_tipo_identificacion=CED&ps_identificacion={cedula}"
        session.post(f"{url_base}clp_json_consulta_persona.jsp", data=payload, headers=headers_post, timeout=10)
        
        # --- GOLPE FINAL ---
        # Paso 2: Ahora sí pedimos el detalle (Tomcat ya sabe quiénes somos)
        res = session.get(f"{url_base}clp_detalles_citaciones.jsp", params={"ps_id_factura": id_factura}, headers=headers, timeout=15)
        
        if res.status_code == 200:
            soup = BeautifulSoup(res.text, 'html.parser')
            detalles = []
            
            for tr in soup.find_all('tr'):
                tds = tr.find_all('td')
                if len(tds) >= 2:
                    for i in range(0, len(tds)-1, 2):
                        clave = tds[i].get_text(strip=True).replace(':', '')
                        valor = tds[i+1].get_text(strip=True)
                        
                        if clave and "Imágenes" not in clave and "Detalle del" not in clave:
                            detalles.append({"clave": clave, "valor": valor or "-"})
            
            if not detalles:
                return {"status": "ERROR", "mensaje": "El servidor no devolvió detalles legibles."}
            
            return {"status": "OK", "data": detalles}
        else:
            return {"status": "ERROR", "mensaje": f"Rechazado por ANT (HTTP {res.status_code})."}
            
    except Exception as e:
        return {"status": "ERROR", "mensaje": f"Error interno: {str(e)}"}
