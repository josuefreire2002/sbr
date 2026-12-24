from unittest.mock import Mock, patch

import requests
from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from .constantes import (
    STATUS_ERROR_NO_DISPONIBLE,
    STATUS_ERROR_TIMEOUT,
    STATUS_OK_CON_DATOS,
    STATUS_OK_SIN_DATOS,
)
from .models import RegistroConsulta
from .scraper_ant import consultar_detalle_multa_ant
from .scraper_fiscalia import consultar_fiscalia_requests
from .scraper_judicatura import consultar_judicatura_requests
from .scraper_sri import consultar_sri_requests

CEDULA_PRUEBA = "0100000009"


def respuesta_http(estado=200, *, datos=None, html=""):
    return Mock(status_code=estado, json=Mock(return_value=datos), text=html)


class ScraperSRITests(SimpleTestCase):
    @patch("Aplicaciones.sicorid_app.scraper_sri.requests.get")
    def test_distingue_lista_vacia_de_json_inesperado_o_de_otro_contribuyente(self, get):
        for datos, estado in (
            ([], STATUS_OK_SIN_DATOS),
            ({"mensaje": "Error del servicio"}, STATUS_ERROR_NO_DISPONIBLE),
            (["Error del servicio"], STATUS_ERROR_NO_DISPONIBLE),
            ([{"numeroRuc": "0200000008001"}], STATUS_ERROR_NO_DISPONIBLE),
            ([{"numeroRuc": CEDULA_PRUEBA + "001", "razonSocial": "Persona de prueba"}], STATUS_OK_CON_DATOS),
        ):
            with self.subTest(datos=datos):
                get.return_value = respuesta_http(datos=datos)
                self.assertEqual(consultar_sri_requests(CEDULA_PRUEBA)["status"], estado)


class ScraperFiscaliaTests(SimpleTestCase):
    @patch("Aplicaciones.sicorid_app.scraper_fiscalia.requests.get")
    def test_distingue_la_ausencia_confirmada_del_html_inesperado(self, get):
        for html, estado in (
            ("", STATUS_ERROR_NO_DISPONIBLE),
            ("<h1>En mantenimiento</h1>", STATUS_ERROR_NO_DISPONIBLE),
            ("<table><tr><td>En mantenimiento</td></tr></table>", STATUS_ERROR_NO_DISPONIBLE),
            ("<table><tr><th>NOTICIA DEL DELITO</th></tr></table>", STATUS_ERROR_NO_DISPONIBLE),
            ("<p>No se encontraron registros para la identificación consultada.</p>", STATUS_OK_SIN_DATOS),
        ):
            with self.subTest(html=html):
                get.return_value = respuesta_http(html=html)
                self.assertEqual(consultar_fiscalia_requests(CEDULA_PRUEBA)["status"], estado)

    @patch("Aplicaciones.sicorid_app.scraper_fiscalia.requests.get")
    def test_lee_filas_por_cedula_aunque_los_encabezados_esten_en_th(self, get):
        get.return_value = respuesta_http(html=f"""
            <table><tr><th>NOTICIA DEL DELITO NRO. PRUEBA-1</th></tr>
            <tr><td>DELITO</td><td>Descripción de prueba</td></tr></table>
            <table><tr><th colspan="3">SUJETOS</th></tr>
            <tr><th>Identificación</th><th>Nombre</th><th>Rol</th></tr>
            <tr><td>{CEDULA_PRUEBA}</td><td>Persona de prueba</td><td>Denunciante</td></tr>
            <tr><td>0200000008</td><td>Otra persona</td><td>Testigo</td></tr></table>
        """)
        resultado = consultar_fiscalia_requests(CEDULA_PRUEBA)
        self.assertEqual(resultado["status"], STATUS_OK_CON_DATOS)
        self.assertEqual(resultado["total"], 1)
        self.assertEqual(resultado["data"][0]["rol_estado"], "Denunciante")


class ScraperJudicaturaTests(SimpleTestCase):
    primera_pagina = [{"idJuicio": f"PRUEBA-{indice}"} for indice in range(10)]

    @patch("Aplicaciones.sicorid_app.scraper_judicatura.requests.get")
    @patch("Aplicaciones.sicorid_app.scraper_judicatura.requests.post")
    def test_pagina_por_cedula_y_deduplica_antes_de_pedir_detalles(self, post, get):
        post.side_effect = [
            respuesta_http(datos=self.primera_pagina),
            respuesta_http(datos=[self.primera_pagina[-1], {"idJuicio": "PRUEBA-10"}]),
        ]
        get.return_value = respuesta_http(datos=[])

        resultado = consultar_judicatura_requests(CEDULA_PRUEBA)

        self.assertEqual(resultado["total"], 11)
        self.assertEqual(resultado["advertencia"], "")
        self.assertEqual(get.call_count, 11)
        for pagina, llamada in enumerate(post.call_args_list, start=1):
            self.assertEqual(llamada.kwargs["params"], {"page": pagina, "size": 10})
            self.assertEqual(llamada.kwargs["json"]["first"], pagina)
            self.assertEqual(llamada.kwargs["json"]["demandado"], {
                "cedulaDemandado": CEDULA_PRUEBA,
                "nombreDemandado": "",
            })

    @patch("Aplicaciones.sicorid_app.scraper_judicatura.requests.get")
    @patch("Aplicaciones.sicorid_app.scraper_judicatura.requests.post")
    def test_marca_resultados_parciales_al_fallar_paginas_o_incidentes(self, post, get):
        post.side_effect = [
            respuesta_http(datos=self.primera_pagina),
            requests.exceptions.Timeout,
        ]
        get.side_effect = [respuesta_http(503)] + [respuesta_http(datos=[])] * 9

        resultado = consultar_judicatura_requests(CEDULA_PRUEBA)

        self.assertEqual(resultado["status"], STATUS_OK_CON_DATOS)
        self.assertIn("páginas", resultado["advertencia"])
        self.assertIn("incidentes", resultado["advertencia"])
        self.assertTrue(resultado["data"][0]["incidencias_no_disponibles"])
        self.assertNotIn("incidencias_no_disponibles", resultado["data"][1])

    @patch("Aplicaciones.sicorid_app.scraper_judicatura.requests.get")
    @patch("Aplicaciones.sicorid_app.scraper_judicatura.requests.post")
    def test_una_pagina_repetida_detiene_la_busqueda_y_marca_resultados_parciales(self, post, get):
        post.return_value = respuesta_http(datos=self.primera_pagina)
        get.return_value = respuesta_http(datos=[])

        resultado = consultar_judicatura_requests(CEDULA_PRUEBA)

        self.assertEqual(post.call_count, 2)
        self.assertEqual(resultado["total"], 10)
        self.assertIn("repitió", resultado["advertencia"])


class ScraperANTTests(SimpleTestCase):
    @patch("Aplicaciones.sicorid_app.scraper_ant.requests.Session")
    def test_lee_el_detalle_html_de_una_multa(self, session):
        session.return_value.get.return_value = respuesta_http(
            html="<table><tr><td>Estado:</td><td>Pendiente</td></tr></table>"
        )

        resultado = consultar_detalle_multa_ant("PRUEBA", CEDULA_PRUEBA)

        self.assertEqual(resultado, {"status": "OK", "data": [{"clave": "Estado", "valor": "Pendiente"}]})


class ConsultaUnificadaTests(TestCase):
    def setUp(self):
        usuario = get_user_model().objects.create_superuser("sicorid-test", password=None)
        self.client.force_login(usuario)

    @patch("Aplicaciones.sicorid_app.servicios.consultar_fiscalia_requests")
    @patch("Aplicaciones.sicorid_app.servicios.consultar_judicatura_requests")
    @patch("Aplicaciones.sicorid_app.servicios.consultar_sri_requests")
    def test_reintenta_fallos_y_consultas_parciales_y_reutiliza_una_consulta_completa(self, sri, judicatura, fiscalia):
        sin_datos = {"status": STATUS_OK_SIN_DATOS}
        sri.return_value = sin_datos
        fiscalia.return_value = sin_datos
        judicatura.side_effect = [
            {"status": STATUS_ERROR_TIMEOUT},
            {
                "status": STATUS_OK_CON_DATOS,
                "advertencia": "No se pudieron consultar todos los incidentes.",
                "data": [{"no_proceso": "PRUEBA-1", "incidencias_no_disponibles": True}],
            },
            sin_datos,
        ]
        url = reverse("sicorid:inicio")

        for es_valido in (False, False, True):
            respuesta = self.client.post(url, {"cedula": CEDULA_PRUEBA})
            self.assertEqual(respuesta.status_code, 200)
            self.assertFalse(respuesta.context["desde_bd"])
            self.assertEqual(RegistroConsulta.objects.get(cedula=CEDULA_PRUEBA).es_valido(), es_valido)
            if judicatura.call_count == 2:
                self.assertContains(respuesta, "No se pudieron consultar los incidentes de esta causa.")

            # Simula el intervalo del formulario antes de volver a enviarlo.
            sesion = self.client.session
            sesion.pop("sicorid_ultimo_envio")
            sesion.save()

        respuesta = self.client.post(url, {"cedula": CEDULA_PRUEBA})
        self.assertTrue(respuesta.context["desde_bd"])
        self.assertEqual(judicatura.call_count, 3)

    def test_el_perfil_solicita_actualizacion_para_datos_previos(self):
        sin_datos = {"status": STATUS_OK_SIN_DATOS}
        registro = RegistroConsulta.objects.create(
            cedula=CEDULA_PRUEBA, datos_sri=sin_datos, datos_fiscalia=sin_datos, datos_judicatura=sin_datos,
        )

        self.assertFalse(registro.es_valido())
        respuesta = self.client.get(reverse("sicorid:perfil_riesgo", args=[CEDULA_PRUEBA]))
        self.assertRedirects(respuesta, f"{reverse('sicorid:inicio')}?cedula={CEDULA_PRUEBA}")

    @patch("requests.get")
    @patch("requests.post")
    def test_guarda_json_anidado_y_renderiza_resultados_guardados(self, post, get):
        contribuyente = {
            "numeroRuc": CEDULA_PRUEBA + "001",
            "razonSocial": "Persona Álvarez",
            "informacionFechasContribuyente": {"fechaInicioActividades": "2020-01-01"},
        }
        incidente = {
            "idIncidenteJudicatura": 1,
            "fechaCrea": "2023-01-05T08:35:00",
            "litiganteDemandado": "Persona Álvarez",
        }
        fiscalia = respuesta_http(html=f"""
            <table><tr><th>NOTICIA DEL DELITO NRO. PRUEBA-FGE</th></tr></table>
            <table><tr><th>SUJETOS</th></tr>
            <tr><td>{CEDULA_PRUEBA}</td><td>Persona Álvarez</td><td>Denunciante</td></tr></table>
        """)
        get.side_effect = [
            respuesta_http(datos=[contribuyente]),
            respuesta_http(datos=[{"lstIncidenteJudicatura": [incidente]}]),
            fiscalia,
            fiscalia,
        ]
        post.return_value = respuesta_http(datos=[{"idJuicio": "PRUEBA-1"}])

        respuesta = self.client.post(reverse("sicorid:inicio"), {"cedula": CEDULA_PRUEBA})
        self.assertEqual(respuesta.status_code, 200)
        registro = RegistroConsulta.objects.get(cedula=CEDULA_PRUEBA)
        self.assertEqual(registro.datos_sri["data_completa"], contribuyente)
        self.assertEqual(registro.datos_judicatura["data"][0]["detalles_incidencias"][0]["fecha"], "2023-01-05 08:35")
        self.assertEqual(registro.datos_fiscalia["data"][0]["nombres"], "Persona Álvarez")

        perfil = self.client.get(reverse("sicorid:perfil_riesgo", args=[CEDULA_PRUEBA]))
        self.assertTrue(perfil.context["desde_bd"])
        self.assertContains(perfil, "Persona Álvarez")
        self.assertContains(perfil, "2023-01-05 08:35")
        self.assertContains(perfil, '<span class="badge bg-primary ms-1">1</span>', html=True)
        self.assertContains(perfil, '<span class="badge bg-danger ms-1">1</span>', html=True)
        self.assertEqual(get.call_count, 3)

        respuesta_fiscalia = self.client.post(reverse("sicorid:consultar_fiscalia"), {"cedula": CEDULA_PRUEBA})
        self.assertContains(respuesta_fiscalia, "Noticias del Delito Registradas (1)")
