from django.db import models
from django.utils import timezone
from datetime import timedelta
from .constantes import (
    STATUS_ERROR_VALIDACION,
    STATUS_OK_CON_DATOS,
    STATUS_OK_SIN_DATOS,
    VERSION_FORMATO_CONSULTA,
)

class RegistroConsulta(models.Model):
    cedula = models.CharField(max_length=13, unique=True, verbose_name="Cédula o RUC")
    nombre_oficial = models.CharField(max_length=255, blank=True, null=True)
    
    # Datos estructurados obtenidos de fuentes oficiales
    datos_sri = models.JSONField(null=True, blank=True)
    datos_judicatura = models.JSONField(null=True, blank=True)
    datos_fiscalia = models.JSONField(null=True, blank=True)
    
    # Campos históricos conservados para integridad de datos previos
    datos_supa = models.JSONField(null=True, blank=True) 
    datos_ant = models.JSONField(null=True, blank=True)
    
    # Control temporal de última consulta
    ultima_actualizacion = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Registro de Consulta Externa"
        verbose_name_plural = "Registros de Consultas Externas"
        permissions = [
            ("puede_consultar_externo", "Puede realizar consultas externas (SRI, Fiscalía, Judicatura)"),
        ]

    def tiene_formato_actual(self):
        return all(
            isinstance(datos, dict) and datos.get("version_formato") == VERSION_FORMATO_CONSULTA
            for datos in (self.datos_judicatura, self.datos_fiscalia)
        )

    def es_valido(self, dias_vigencia=7):
        """Una respuesta completa y vigente se puede reutilizar."""
        limite = timezone.now() - timedelta(days=dias_vigencia)
        if not self.ultima_actualizacion or self.ultima_actualizacion < limite or not self.tiene_formato_actual():
            return False

        estados_reutilizables = (STATUS_OK_CON_DATOS, STATUS_OK_SIN_DATOS, STATUS_ERROR_VALIDACION)
        # La validación por fuente es estable, por ejemplo para RUC de sociedades.
        return all(
            isinstance(datos, dict)
            and datos.get("status") in estados_reutilizables
            and not datos.get("advertencia")
            for datos in (self.datos_sri, self.datos_judicatura, self.datos_fiscalia)
        )

    def __str__(self):
        return f"{self.cedula} - {self.nombre_oficial or 'Sin nombre'}"
