from django.contrib import admin
from .models import RegistroConsulta

@admin.register(RegistroConsulta)
class RegistroConsultaAdmin(admin.ModelAdmin):
    list_display = ('cedula', 'nombre_oficial', 'ultima_actualizacion')
    search_fields = ('cedula', 'nombre_oficial')
    readonly_fields = ('cedula', 'nombre_oficial', 'datos_sri', 'datos_judicatura', 'datos_fiscalia', 'datos_supa', 'datos_ant', 'ultima_actualizacion')
    ordering = ('-ultima_actualizacion',)
