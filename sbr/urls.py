from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static
import os
from django.contrib.auth.views import LoginView

urlpatterns = [
    # Panel de Administración (Donde configuras las moras y usuarios)
    # Panel de Administración (Ruta Ofuscada)
    path(os.getenv('ADMIN_URL', 'panel_gestion_seguro/'), admin.site.urls),

    # Inicio de la aplicación: Login para acceder al portal de gestión
    path('', LoginView.as_view(redirect_authenticated_user=True), name='inicio_login'),

    # Sistema de Autenticación (Login/Logout estándar de Django)
    path('accounts/', include('django.contrib.auth.urls')),

    # Página Web Pública (Landing Page)
    path('web/', include('Aplicaciones.pag_web.urls')),
    
    # Sistema de Gestión Interna (sbr_app) - Requiere autenticación
    path('portal/', include('Aplicaciones.sbr_app.urls')), 
    path('gestor/', include('Aplicaciones.sbr_gestor.urls')), 
    path('sicorid/', include('Aplicaciones.sicorid_app.urls')), 
]

# Configuración para servir archivos subidos (Fotos recibos y PDFs) en modo DEBUG
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
    urlpatterns += static(settings.STATIC_URL, document_root=settings.STATIC_ROOT)