# ==============================================================================
# ARCHIVO: apps/core/models.py
# PROPÓSITO: Modelos transversales del sistema:
# - AuditoriaLog: Pista de auditoría inmutable (RN-02).
# - CorreoSimulado: Buzón visual de los eventos de notificación y correos EMSE.
# - ConfiguracionOperativa: Parámetros globales ajustables (corte, 30 días, 15%).
# ==============================================================================
from django.conf import settings
from django.db import models
from django.core.exceptions import ValidationError


class AuditoriaLog(models.Model):
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='logs_auditoria'
    )
    nombre_usuario = models.CharField(max_length=150)
    ip_origen = models.GenericIPAddressField(default='127.0.0.1')
    timestamp_utc = models.DateTimeField(auto_now_add=True, db_index=True)
    entidad = models.CharField(max_length=80)
    entidad_id = models.CharField(max_length=50)
    accion = models.CharField(max_length=80)
    valor_previo = models.TextField(blank=True, default='-')
    valor_nuevo = models.TextField(blank=True, default='-')

    class Meta:
        ordering = ['-timestamp_utc']
        verbose_name = 'Registro de Auditoría'
        verbose_name_plural = 'Registros de Auditoría'

    def save(self, *args, **kwargs):
        # RN-02: Si el registro ya existe en BD (self.pk no es None), bloquea cualquier intento de edición
        if self.pk is not None:
            raise ValidationError("La pista de auditoría es inmutable y no puede modificarse.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        # RN-02: Impide borrar registros de auditoría incluso desde el panel administrativo
        raise ValidationError("La pista de auditoría es inmutable y no puede eliminarse.")

    def __str__(self):
        return f"[{self.timestamp_utc:%Y-%m-%d %H:%M}] {self.nombre_usuario} - {self.accion} ({self.entidad} #{self.entidad_id})"


class CorreoSimulado(models.Model):
    # Catálogo oficial de eventos de notificación y mensajería interna de EMSE S.A.
    EVENTOS = [
        ('EV0_CORREO_MANUAL', '0. Correo institucional manual'),
        ('EV1_UMBRAL_PREVENTIVO', '1. Equipo llega al umbral de aviso preventivo'),
        ('EV2_REPORTE_FALLA', '2. Reporte de entrega con falla (OT correctiva)'),
        ('EV3_SIN_REPORTE', '3. Jornada sin reporte de entrega'),
        ('EV4_ASIGNACION', '4. Asignación nueva o suspendida'),
        ('EV5_SOBRECOSTO_OT', '5. Costo de OT >15% sobre lo estimado'),
        ('EV6_OT_CERRADA', '6. OT cerrada'),
        ('EV7_DOCUMENTO_HSEQ', '7. Documento observado, rechazado, por vencer o vencido'),
        ('EV8_SEGURIDAD_CUENTA', '8. Recuperación/cambio de contraseña o correo'),
    ]
    evento = models.CharField(max_length=40, choices=EVENTOS)
    destinatarios = models.TextField()
    rol_destinatario = models.CharField(max_length=50, blank=True)
    asunto = models.CharField(max_length=255)
    cuerpo_texto = models.TextField()
    cuerpo_html = models.TextField()
    enlace_accion = models.CharField(max_length=255, blank=True)
    contiene_costos = models.BooleanField(default=False)  # Marca si lleva cifras financieras (RN-05)
    enviado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-enviado_en']
        verbose_name = 'Correo de Prueba'
        verbose_name_plural = 'Buzón de Correos de Prueba'

    def __str__(self):
        return f"{self.get_evento_display()} -> {self.destinatarios}"


class ConfiguracionOperativa(models.Model):
    # Guarda los parámetros operativos globales (Singleton en fila pk=1)
    hora_corte_reporte = models.TimeField(default='20:00')
    dias_alerta_documentos = models.PositiveIntegerField(default=30)
    porcentaje_sobrecosto_aprobacion = models.DecimalField(max_digits=5, decimal_places=2, default=15.00)
    porcentaje_t5_gastos_generales = models.DecimalField(max_digits=5, decimal_places=2, default=12.00)

    class Meta:
        verbose_name = 'Configuración Operativa'
        verbose_name_plural = 'Configuración Operativa'

    @classmethod
    def obtener(cls):
        # Obtiene o crea automáticamente la fila única de configuración
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj