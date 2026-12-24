from django.urls import path
from . import views

# Namespace de la app: usar {% url 'sicorid:<nombre>' %} / redirect('sicorid:<nombre>')
app_name = "sicorid"

urlpatterns = [
    # Búsqueda unificada principal
    path("", views.inicio_view, name="inicio"),
    path("perfil/<str:cedula>/", views.perfil_riesgo_view, name="perfil_riesgo"),

    # Consultas individuales permitidas
    path("sri/", views.consulta_sri_view, name="consultar_sri"),
    path("fiscalia/", views.consulta_fiscalia_view, name="consultar_fiscalia"),
    path("judicatura/", views.consulta_judicatura_view, name="consultar_judicatura"),
]
