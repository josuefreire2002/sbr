import requests
from bs4 import BeautifulSoup
import time
import traceback

def consultar_supa_requests(cedula):
    """ Función principal: Busca las tarjetas y extrae los movimientos iniciales """
    session = requests.Session()
    url_consulta = "https://supa.funcionjudicial.gob.ec/pensiones/publico/consulta.jsf"
    
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/121.0.0.0 Safari/537.36',
        'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8',
        'Accept-Language': 'es-ES,es;q=0.9',
        'Connection': 'keep-alive',
    }

    try:
        print(f"[*] SUPA: Iniciando consulta para cédula {cedula}")
        
        # --- PASO 1: Obtener ViewState ---
        res_get = session.get(url_consulta, headers=headers, timeout=15)
        res_get.raise_for_status()
        
        soup = BeautifulSoup(res_get.text, 'html.parser')
        view_state_input = soup.find('input', {'name': 'javax.faces.ViewState'})
        
        if not view_state_input:
            return {"status": "ERROR", "mensaje": "El portal del SUPA no respondió correctamente."}
            
        view_state = view_state_input['value']

        # --- PASO 2: Disparo Inicial (Buscar Tarjetas) ---
        payload_busqueda = {
            'javax.faces.partial.ajax': 'true',
            'javax.faces.source': 'form:b_buscar_cedula',
            'javax.faces.partial.execute': '@all',
            'javax.faces.partial.render': 'form:pResultado panelMensajes form:pFiltro',
            'form:b_buscar_cedula': 'form:b_buscar_cedula',
            'form': 'form',
            'form:t_texto_cedula': cedula,
            'form:s_criterio_busqueda': 'Seleccione...',
            'form:t_texto': '',
            'javax.faces.ViewState': view_state
        }

        headers.update({
            'Accept': 'application/xml, text/xml, */*; q=0.01',
            'Content-Type': 'application/x-www-form-urlencoded; charset=UTF-8',
            'Faces-Request': 'partial/ajax',
            'X-Requested-With': 'XMLHttpRequest',
            'Origin': 'https://supa.funcionjudicial.gob.ec',
            'Referer': url_consulta
        })

        res_post = session.post(url_consulta, data=payload_busqueda, headers=headers, timeout=15)
        
        # --- PASO 3: Parseo de la Tabla Principal ---
        soup_xml = BeautifulSoup(res_post.text, 'xml')
        update_node = soup_xml.find('update', {'id': 'form:pResultado'})
        
        datos_supa = []
        
        if update_node and update_node.text:
            soup_html = BeautifulSoup(update_node.text, 'html.parser')
            tbody = soup_html.find('tbody', class_='ui-datatable-data')
            
            if tbody and not tbody.find('td', class_='ui-datatable-empty-message'):
                filas = tbody.find_all('tr', {'data-ri': True})
                
                # Iteramos sobre cada tarjeta encontrada
                for fila in filas:
                    columnas = fila.find_all('td', recursive=False)
                    if len(columnas) >= 5:
                        tarjeta = {
                            'codigo_tarjeta': columnas[0].get_text(strip=True),
                            'nro_proceso': columnas[1].get_text(strip=True),
                            'dependencia': columnas[2].get_text(strip=True),
                            'tipo_pension': columnas[3].get_text(strip=True),
                            'representante': "No especificado",
                            'obligado': "No especificado",
                            'pension_actual': "No disponible",
                            'movimientos': [],
                            'btn_id': '' # Inicializamos vacío por si acaso
                        }
                        
                        # Extraer roles básicos
                        tabla_intervinientes = columnas[4].find('table')
                        if tabla_intervinientes:
                            for f_int in tabla_intervinientes.find_all('tr'):
                                cols_int = f_int.find_all('td')
                                if len(cols_int) == 2:
                                    rol = cols_int[0].get_text(strip=True).replace(':', '')
                                    nombre = cols_int[1].get_text(strip=True)
                                    if "Representante" in rol:
                                        tarjeta['representante'] = nombre
                                    elif "Obligado" in rol:
                                        tarjeta['obligado'] = nombre

                        # --- PASO 4.1: Simular el CLIC en el botón "Ver" de esta fila ---
                        boton_ver = fila.find('button')
                        if not boton_ver:
                            datos_supa.append(tarjeta)
                            continue # Si no hay botón, pasamos a la siguiente tarjeta
                            
                        # Extraemos el nombre exacto del botón y lo guardamos
                        btn_name = boton_ver.get('name') 
                        tarjeta['btn_id'] = btn_name 
                        
                        payload_click = {
                            'javax.faces.partial.ajax': 'true',
                            'javax.faces.source': btn_name,
                            'javax.faces.partial.execute': '@all',
                            'javax.faces.partial.render': 'form:dDetalle',
                            btn_name: btn_name, 
                            'form': 'form',
                            'form:t_texto_cedula': cedula,
                            'form:s_criterio_busqueda': 'Seleccione...',
                            'form:t_texto': '',
                            'javax.faces.ViewState': view_state
                        }

                        res_click = session.post(url_consulta, data=payload_click, headers=headers, timeout=15)
                        
                        soup_click = BeautifulSoup(res_click.text, 'xml')
                        vs_update = soup_click.find('update', {'id': 'javax.faces.ViewState'})
                        if vs_update and vs_update.text:
                            view_state = vs_update.text
                            
                        time.sleep(0.5)

                        # --- PASO 4.2: Descargar el contenido del Modal (Lazy Load) ---
                        payload_detalle = {
                            'javax.faces.partial.ajax': 'true',
                            'javax.faces.source': 'form:dDetalle',
                            'javax.faces.partial.execute': 'form:dDetalle',
                            'javax.faces.partial.render': 'form:dDetalle',
                            'form:dDetalle': 'form:dDetalle',
                            'form:dDetalle_contentLoad': 'true',
                            'form': 'form',
                            'form:t_texto_cedula': cedula,
                            'form:s_criterio_busqueda': 'Seleccione...',
                            'form:t_texto': '',
                            'javax.faces.ViewState': view_state 
                        }

                        res_detalle = session.post(url_consulta, data=payload_detalle, headers=headers, timeout=15)
                        soup_xml_detalle = BeautifulSoup(res_detalle.text, 'xml')
                        update_detalle = soup_xml_detalle.find('update', {'id': 'form:dDetalle'})
                        
                        # --- PASO 5: Parsear los datos jugosos ---
                        if update_detalle and update_detalle.text:
                            html_detalle = BeautifulSoup(update_detalle.text, 'html.parser')
                            
                            # Extraer Pensión Actual
                            for lbl in html_detalle.find_all('label'):
                                if "Pensión actual" in lbl.text:
                                    td_monto = lbl.find_parent('td').find_next_sibling('td')
                                    if td_monto:
                                        tarjeta['pension_actual'] = td_monto.get_text(strip=True)
                                    break
                                        
                            # Extraer Movimientos
                            filas_mov = html_detalle.find_all('tr', class_='fila-sin-marcado')
                            if filas_mov:
                                for f_mov in reversed(filas_mov):
                                    cols_mov = f_mov.find_all('td')
                                    if len(cols_mov) >= 8:
                                        transaccion_btn = cols_mov[8].find('button') if len(cols_mov) > 8 else None
                                        btn_name_trans = transaccion_btn.get('name') if transaccion_btn else ""
                                        texto_transaccion = transaccion_btn.get_text(strip=True) if transaccion_btn else "ACREDITADO"

                                        movimiento = {
                                            'fecha': cols_mov[1].get_text(strip=True),
                                            'anio': cols_mov[2].get_text(strip=True),
                                            'mes': cols_mov[3].get_text(strip=True),
                                            'concepto': cols_mov[4].get_text(strip=True),
                                            'estado': cols_mov[5].get_text(strip=True),
                                            'valor_deuda': cols_mov[6].get_text(strip=True),
                                            'valor_pagado': cols_mov[7].get_text(strip=True),
                                            'transaccion': texto_transaccion,
                                            'btn_id': btn_name_trans # Guardamos el ID del botón verde
                                        }
                                        tarjeta['movimientos'].append(movimiento)
                                        
                        datos_supa.append(tarjeta)

        return {"status": "OK", "data": datos_supa}

    except Exception as e:
        # Aquí capturamos e imprimimos el error exacto en consola para saber qué falló
        print(f"[-] SUPA Excepción Crítica: {str(e)}")
        traceback.print_exc() 
        return {"status": "ERROR", "mensaje": f"Error de conexión con SUPA: Verifica la terminal para más detalles."}


def consultar_recibo_supa(cedula, btn_tarjeta, btn_recibo):
    """ 
    Función de carga perezosa: Entra silenciosamente, da clic a la tarjeta, 
    da clic al movimiento, extrae el recibo y sale. 
    """
    session = requests.Session()
    url = "https://supa.funcionjudicial.gob.ec/pensiones/publico/consulta.jsf"
    
    # 1. Cabeceras NORMALES (Como un humano abriendo Chrome por primera vez)
    headers_get = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/121.0.0.0 Safari/537.36',
        'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8',
        'Accept-Language': 'es-ES,es;q=0.9',
        'Connection': 'keep-alive',
    }

    try:
        # 1. GET Inicial para la Sesión (Con cabeceras normales)
        res_get = session.get(url, headers=headers_get, timeout=15)
        soup = BeautifulSoup(res_get.text, 'html.parser')
        view_state_input = soup.find('input', {'name': 'javax.faces.ViewState'})
        
        if not view_state_input:
            print("[-] SUPA Error: No se pudo obtener el ViewState inicial en recibo.")
            return {'status': 'ERROR', 'mensaje': 'El servidor del SUPA no asignó sesión.'}
            
        view_state = view_state_input['value']

        # 2. Cabeceras AJAX (Para hacer los clics silenciosos a partir de ahora)
        headers_post = headers_get.copy()
        headers_post.update({
            'Accept': 'application/xml, text/xml, */*; q=0.01',
            'Content-Type': 'application/x-www-form-urlencoded; charset=UTF-8',
            'Faces-Request': 'partial/ajax',
            'X-Requested-With': 'XMLHttpRequest',
            'Origin': 'https://supa.funcionjudicial.gob.ec',
            'Referer': url
        })

        def hacer_post(payload):
            """ Función auxiliar para hacer los POST y robar el ViewState """
            nonlocal view_state
            payload['javax.faces.ViewState'] = view_state
            res = session.post(url, data=payload, headers=headers_post, timeout=15)
            # Usamos lxml/xml explícitamente para quitar el warning de tu consola
            soup_xml = BeautifulSoup(res.text, 'xml')
            vs = soup_xml.find('update', {'id': 'javax.faces.ViewState'})
            if vs and vs.text: 
                view_state = vs.text
            return soup_xml

        # Formulario base que el SUPA exige en TODO momento
        base_form = {
            'form': 'form',
            'form:t_texto_cedula': cedula,
            'form:s_criterio_busqueda': 'Seleccione...',
            'form:t_texto': ''
        }

        # 2. Buscar Cédula
        p2 = {'javax.faces.partial.ajax': 'true', 'javax.faces.source': 'form:b_buscar_cedula', 'javax.faces.partial.execute': '@all', 'javax.faces.partial.render': 'form:pResultado panelMensajes form:pFiltro', 'form:b_buscar_cedula': 'form:b_buscar_cedula'}
        p2.update(base_form)
        hacer_post(p2)

        # 3. Clic en la Tarjeta
        p3 = {'javax.faces.partial.ajax': 'true', 'javax.faces.source': btn_tarjeta, 'javax.faces.partial.execute': '@all', 'javax.faces.partial.render': 'form:dDetalle', btn_tarjeta: btn_tarjeta}
        p3.update(base_form)
        hacer_post(p3)

        # 4. Cargar contenido de la tarjeta
        p4 = {'javax.faces.partial.ajax': 'true', 'javax.faces.source': 'form:dDetalle', 'javax.faces.partial.execute': 'form:dDetalle', 'javax.faces.partial.render': 'form:dDetalle', 'form:dDetalle': 'form:dDetalle', 'form:dDetalle_contentLoad': 'true'}
        p4.update(base_form)
        hacer_post(p4)

        # 5. Clic en el botón Verde del Movimiento
        p5 = {'javax.faces.partial.ajax': 'true', 'javax.faces.source': btn_recibo, 'javax.faces.partial.execute': btn_recibo, 'javax.faces.partial.render': 'form:dialogo_transaccion', btn_recibo: btn_recibo}
        p5.update(base_form)
        hacer_post(p5)

        # 6. Extraer el Modal del Recibo Final
        p6 = {'javax.faces.partial.ajax': 'true', 'javax.faces.source': 'form:dialogo_transaccion', 'javax.faces.partial.execute': 'form:dialogo_transaccion', 'javax.faces.partial.render': 'form:dialogo_transaccion', 'form:dialogo_transaccion': 'form:dialogo_transaccion', 'form:dialogo_transaccion_contentLoad': 'true'}
        p6.update(base_form)
        xml_recibo = hacer_post(p6)

        # 7. Parsear la tablita
        update_recibo = xml_recibo.find('update', {'id': 'form:dialogo_transaccion'})
        detalles = []
        
        if update_recibo and update_recibo.text:
            html_t = BeautifulSoup(update_recibo.text, 'html.parser')
            for f_t in html_t.find_all('tr'):
                cols_t = f_t.find_all('td')
                if len(cols_t) >= 2:
                    lbl = cols_t[0].get_text(strip=True).replace(':', '')
                    val = cols_t[1].get_text(strip=True)
                    if lbl and val and val != "N/A": 
                        detalles.append({'clave': lbl, 'valor': val})
                if len(cols_t) >= 4:
                    lbl = cols_t[2].get_text(strip=True).replace(':', '')
                    val = cols_t[3].get_text(strip=True)
                    if lbl and val and val != "N/A": 
                        detalles.append({'clave': lbl, 'valor': val})

        if not detalles:
            print("[-] SUPA Alerta: El servidor devolvió vacío el recibo. Imprimiendo XML:")
            print(xml_recibo.prettify()[:500])

        return {'status': 'OK', 'data': detalles}

    except Exception as e:
        print(f"[-] Error en recibo SUPA: {str(e)}")
        import traceback
        traceback.print_exc()
        return {'status': 'ERROR', 'mensaje': str(e)}