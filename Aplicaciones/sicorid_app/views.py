import time
from django.shortcuts import render, redirect, get_object_or_404
from django.urls import reverse
from django.core.exceptions import PermissionDenied
from django.contrib.auth.decorators import login_required
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_http_methods
from django.contrib import messages
from .servicios import consultar_unificada, consultar_fuente_individual
from .models import RegistroConsulta
from .validadores import validar_identificacion

def usuario_tiene_permiso_consulta(user) -> bool:
    """
    Verifica si el usuario tiene permiso explícito para realizar consultas externas.
    Superusuarios tienen acceso automático.
    Usuarios estándar requieren 'sicorid_app.puede_consultar_externo' o 'view_registroconsulta'.
    """
    if not user.is_authenticated:
        return False
    return (
        user.is_superuser
        or user.has_perm("sicorid_app.puede_consultar_externo")
        or user.has_perm("sicorid_app.view_registroconsulta")
        or user.has_perm("sicorid_app.add_registroconsulta")
    )

def obtener_ip_cliente(request) -> str:
    x_forwarded_for = request.META.get("HTTP_X_FORWARDED_FOR")
    if x_forwarded_for:
        return x_forwarded_for.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR", "")

@login_required
@csrf_protect
def inicio_view(request):
    """
    Vista principal de consultas externas (SRI, Judicatura, Fiscalía).
    GET: Únicamente muestra el formulario vacío o información estática. NO ejecuta consultas.
    POST: Procesa la cédula/RUC con protección CSRF, validación y control de envíos repetidos.
    """
    if not usuario_tiene_permiso_consulta(request.user):
        raise PermissionDenied("No cuenta con permisos para acceder al módulo de consultas externas.")

    contexto = {
        "resultado": None,
        "cedula": request.GET.get("cedula", "").strip(),
        "nombre_oficial": "",
        "desde_bd": False,
        "fecha_bd": None,
        "cliente_relacionado": None,
        "error_validacion": None,
    }

    if request.method == "POST":
        # 1. Protección contra envíos repetidos / doble clic (Debounce en servidor)
        ahora = time.time()
        ultimo_tiempo = request.session.get("sicorid_ultimo_envio", 0)
        if (ahora - ultimo_tiempo) < 3.0:
            messages.warning(request, "Por favor espere unos segundos entre consultas.")
            return render(request, "inicio.html", {
                **contexto,
                "error_validacion": "Consulta en proceso o enviada muy rápidamente. Espere unos segundos."
            })
        request.session["sicorid_ultimo_envio"] = ahora

        identificacion = request.POST.get("cedula", "").strip()
        forzar_refresco = bool(request.POST.get("forzar_refresco"))
        ip_cliente = obtener_ip_cliente(request)

        # 2. Ejecutar la consulta unificada mediante la capa de servicios
        res = consultar_unificada(
            usuario=request.user,
            identificacion=identificacion,
            forzar_refresco=forzar_refresco,
            ip_address=ip_cliente
        )

        contexto.update({
            "cedula": identificacion,
            "tipo_identificacion": res.get("tipo_identificacion", ""),
            "es_valido": res.get("es_valido", False),
            "error_validacion": res.get("error_validacion"),
            "nombre_oficial": res.get("nombre_oficial", ""),
            "res_sri": res.get("res_sri"),
            "res_judicatura": res.get("res_judicatura"),
            "res_fiscalia": res.get("res_fiscalia"),
            "desde_bd": res.get("desde_bd", False),
            "fecha_bd": res.get("fecha_bd"),
            "cliente_relacionado": res.get("cliente_relacionado"),
            "consulta_ejecutada": True,
        })

    return render(request, "inicio.html", contexto)

@login_required
def perfil_riesgo_view(request, cedula):
    """
    Muestra los resultados almacenados en la base de datos para una cédula.
    IMPORTANTE: Nunca ejecuta scraping externo en solicitudes GET.
    Si la cédula no está en la base de datos, redirige al formulario de búsqueda.
    """
    if not usuario_tiene_permiso_consulta(request.user):
        raise PermissionDenied("No cuenta con permisos para ver este perfil de consulta.")

    val = validar_identificacion(cedula)
    if not val["es_valido"]:
        messages.error(request, f"La identificación '{cedula}' no es válida.")
        return redirect("sicorid:inicio")

    valor_limpio = val["valor"]
    registro = RegistroConsulta.objects.filter(cedula=valor_limpio).first()

    if not registro:
        messages.info(request, f"No existen registros previos para '{valor_limpio}'. Inicie una consulta desde el formulario.")
        return redirect(f"{reverse('sicorid:inicio')}?cedula={valor_limpio}")

    if not registro.tiene_formato_actual():
        messages.info(request, "Actualice la consulta para ver los resultados con el formato vigente.")
        return redirect(f"{reverse('sicorid:inicio')}?cedula={valor_limpio}")

    from .servicios import buscar_cliente_relacionado
    cliente = buscar_cliente_relacionado(val["cedula_base"])

    contexto = {
        "cedula": valor_limpio,
        "tipo_identificacion": val["tipo"],
        "nombre_oficial": registro.nombre_oficial,
        "res_sri": registro.datos_sri,
        "res_judicatura": registro.datos_judicatura,
        "res_fiscalia": registro.datos_fiscalia,
        "desde_bd": True,
        "fecha_bd": registro.ultima_actualizacion,
        "cliente_relacionado": cliente,
        "consulta_ejecutada": True,
    }
    return render(request, "inicio.html", contexto)

@login_required
@csrf_protect
def consulta_sri_view(request):
    """Consulta individual exclusiva de SRI."""
    if not usuario_tiene_permiso_consulta(request.user):
        raise PermissionDenied("No cuenta con permisos para consultar SRI.")

    resultado = None
    cedula_ruc = ""

    if request.method == "POST":
        cedula_ruc = request.POST.get("cedula_ruc", "").strip()
        ip_cliente = obtener_ip_cliente(request)
        resultado = consultar_fuente_individual(request.user, "sri", cedula_ruc, ip_cliente)

    return render(request, "consultar_sri.html", {"resultado": resultado, "cedula_ruc": cedula_ruc})

@login_required
@csrf_protect
def consulta_fiscalia_view(request):
    """Consulta individual exclusiva de Fiscalía General del Estado."""
    if not usuario_tiene_permiso_consulta(request.user):
        raise PermissionDenied("No cuenta con permisos para consultar Fiscalía.")

    resultado = None
    cedula = ""

    if request.method == "POST":
        cedula = request.POST.get("cedula", "").strip()
        ip_cliente = obtener_ip_cliente(request)
        resultado = consultar_fuente_individual(request.user, "fiscalia", cedula, ip_cliente)

    return render(request, "consultar_fiscalia.html", {"resultado": resultado, "cedula": cedula})

@login_required
@csrf_protect
def consulta_judicatura_view(request):
    """Consulta individual exclusiva del Consejo de la Judicatura."""
    if not usuario_tiene_permiso_consulta(request.user):
        raise PermissionDenied("No cuenta con permisos para consultar Judicatura.")

    resultado = None
    cedula = ""

    if request.method == "POST":
        cedula = request.POST.get("cedula", "").strip()
        ip_cliente = obtener_ip_cliente(request)
        resultado = consultar_fuente_individual(request.user, "judicatura", cedula, ip_cliente)

    return render(request, "consultar_judicatura.html", {"resultado": resultado, "cedula": cedula})
