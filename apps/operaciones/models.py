# ==============================================================================
# ARCHIVO: apps/operaciones/models.py
# PROPÓSITO: Modelos operativos y financieros de mantenimiento:
# - LecturaUso: Historial auditable de lecturas de horómetro/odómetro.
# - ReporteEntrega: Registro diario del operador al cierre de jornada.
# - OrdenTrabajo: OT preventiva o correctiva con cálculo de costos T1-T5 y
#   detección automática de sobrecosto >15% (RN-06).
# - ItemCostoOT: Detalle de gastos clasificados en T1, T2, T3, T4 y T5.
# - AlertaOperativa: Bandeja centralizada de alertas preventivas, HSEQ y fallas.
# ==============================================================================
from decimal import Decimal
from django.conf import settings
from django.db import models
from django.utils import timezone
from apps.core.models import ConfiguracionOperativa
from apps.flota.models import Equipo, Contrato


class LecturaUso(models.Model):
    # Guarda el historial cronológico de cada incremento de horómetro/odómetro
    equipo = models.ForeignKey(Equipo, on_delete=models.CASCADE, related_name='lecturas')
    lectura_anterior = models.DecimalField(max_digits=12, decimal_places=1)
    lectura_nueva = models.DecimalField(max_digits=12, decimal_places=1)
    origen = models.CharField(max_length=120)
    registrado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True
    )
    fecha_registro = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-fecha_registro']
        verbose_name = 'Lectura de Horómetro/Odómetro'
        verbose_name_plural = 'Lecturas de Horómetro/Odómetro'

    def __str__(self):
        return f"{self.equipo.codigo_interno}: {self.lectura_anterior} -> {self.lectura_nueva}"


class ReporteEntrega(models.Model):
    # Registro diario ingresado por el operador en faena
    ESTADOS_EQUIPO = [
        ('OPERATIVO', 'Operativo sin novedades'),
        ('OPERATIVO_OBS', 'Operativo con observaciones menores'),
        ('CON_FALLA', 'Con falla (Requiere detención / OT)'),
    ]

    equipo = models.ForeignKey(Equipo, on_delete=models.CASCADE, related_name='reportes_entrega')
    contrato = models.ForeignKey(Contrato, on_delete=models.PROTECT, related_name='reportes_entrega')
    operador = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='reportes_realizados'
    )
    fecha_jornada = models.DateField(default=timezone.localdate)
    lectura_inicial = models.DecimalField(max_digits=12, decimal_places=1)
    lectura_final = models.DecimalField(max_digits=12, decimal_places=1)
    horas_trabajadas = models.DecimalField(max_digits=6, decimal_places=1, default=Decimal('8.0'))
    estado_reportado = models.CharField(max_length=20, choices=ESTADOS_EQUIPO, default='OPERATIVO')
    observaciones = models.TextField(blank=True)
    foto = models.FileField(upload_to='reportes/', null=True, blank=True)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-fecha_jornada', '-creado_en']
        verbose_name = 'Reporte de Entrega Diaria'
        verbose_name_plural = 'Reportes de Entrega Diaria'

    def __str__(self):
        return f"Reporte {self.equipo.codigo_interno} ({self.fecha_jornada:%d-%m-%Y}) - {self.get_estado_reportado_display()}"


class OrdenTrabajo(models.Model):
    # Orden de Trabajo (Preventiva o Correctiva) vinculada al equipo y opcionalmente a contrato
    TIPOS = [
        ('PREVENTIVA', 'Mantención Preventiva'),
        ('CORRECTIVA', 'Mantención Correctiva / Falla'),
    ]
    ESTADOS = [
        ('ABIERTA', 'Abierta'),
        ('EN_PROCESO', 'En proceso'),
        ('EN_ESPERA_REPUESTO', 'En espera de repuesto'),
        ('CERRADA', 'Cerrada'),
    ]

    numero = models.CharField(max_length=25, unique=True, blank=True)
    equipo = models.ForeignKey(Equipo, on_delete=models.CASCADE, related_name='ordenes_trabajo')
    con_contrato = models.BooleanField(default=True, verbose_name='¿Equipo con contrato?')
    contrato_imputado = models.ForeignKey(
        Contrato, on_delete=models.PROTECT, null=True, blank=True, related_name='ordenes_trabajo'
    )
    reporte_origen = models.ForeignKey(ReporteEntrega, on_delete=models.SET_NULL, null=True, blank=True)
    tipo = models.CharField(max_length=20, choices=TIPOS, default='CORRECTIVA')
    estado = models.CharField(max_length=25, choices=ESTADOS, default='ABIERTA')
    descripcion_problema = models.TextField()
    diagnostico_tecnico = models.TextField(blank=True)
    trabajo_realizado = models.TextField(blank=True)
    costo_estimado = models.DecimalField(max_digits=12, decimal_places=0, default=Decimal('0'))
    sobrecosto_aprobado = models.BooleanField(default=False)
    aprobado_sobrecosto_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='ots_sobrecosto_aprobadas'
    )
    abierta_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='ots_abiertas'
    )
    cerrada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='ots_cerradas'
    )
    fecha_apertura = models.DateTimeField(auto_now_add=True)
    fecha_cierre = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-fecha_apertura']
        verbose_name = 'Orden de Trabajo (OT)'
        verbose_name_plural = 'Órdenes de Trabajo (OT)'

    def save(self, *args, **kwargs):
        # Genera automáticamente el correlativo oficial (ej. OT-0001) al crearse
        creating = self.pk is None
        super().save(*args, **kwargs)
        if creating and not self.numero:
            self.numero = f"OT-{self.pk:04d}"
            OrdenTrabajo.objects.filter(pk=self.pk).update(numero=self.numero)

    def costo_directo_t1_t4(self) -> Decimal:
        # Suma los ítems directos de repuestos, componentes, terceros y mano de obra (T1 a T4)
        total = Decimal('0')
        for it in self.items_costo.exclude(categoria='T5'):
            total += it.subtotal
        return total

    def costo_t5_gastos_generales(self) -> Decimal:
        # Si hay ítems T5 manuales los usa; si no, aplica el 12% configurado sobre T1-T4
        t5_manual = sum((it.subtotal for it in self.items_costo.filter(categoria='T5')), Decimal('0'))
        if t5_manual > 0:
            return t5_manual
        cfg = ConfiguracionOperativa.obtener()
        directo = self.costo_directo_t1_t4()
        return (directo * (cfg.porcentaje_t5_gastos_generales / Decimal('100'))).quantize(Decimal('1'))

    def costo_total_real(self) -> Decimal:
        # Costo total consolidado de la OT (T1 + T2 + T3 + T4 + T5)
        return self.costo_directo_t1_t4() + self.costo_t5_gastos_generales()

    def porcentaje_desviacion(self) -> Decimal:
        # Calcula el porcentaje de variación entre el costo real y el costo estimado
        if not self.costo_estimado or self.costo_estimado <= 0:
            return Decimal('0.0')
        real = self.costo_total_real()
        return (((real - self.costo_estimado) / self.costo_estimado) * Decimal('100')).quantize(Decimal('0.1'))

    def requiere_aprobacion_sobrecosto(self) -> bool:
        # RN-06: Devuelve True si el costo real excede el 15% sobre el estimado y aún no fue aprobado
        if self.sobrecosto_aprobado or not self.costo_estimado or self.costo_estimado <= 0:
            return False
        cfg = ConfiguracionOperativa.obtener()
        return self.porcentaje_desviacion() > cfg.porcentaje_sobrecosto_aprobacion

    def __str__(self):
        return f"{self.numero} - {self.equipo.codigo_interno} ({self.get_estado_display()})"


class ItemCostoOT(models.Model):
    # Taxonomía financiera T1-T5 de EMSE S.A. para imputación de gastos en taller
    CATEGORIAS = [
        ('T1', 'T1 - Repuestos e insumos'),
        ('T2', 'T2 - Componentes críticos'),
        ('T3', 'T3 - Servicios externos / terceros'),
        ('T4', 'T4 - Mano de obra interna (HH)'),
        ('T5', 'T5 - Gastos generales / traslado'),
    ]
    ESTADOS_COSTO = [
        ('ESTIMADO', 'Estimado'),
        ('CONFIRMADO', 'Confirmado con respaldo'),
    ]

    orden_trabajo = models.ForeignKey(OrdenTrabajo, on_delete=models.CASCADE, related_name='items_costo')
    categoria = models.CharField(max_length=5, choices=CATEGORIAS, default='T1')
    descripcion = models.CharField(max_length=200)
    cantidad = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('1'))
    costo_unitario = models.DecimalField(max_digits=12, decimal_places=0, default=Decimal('0'))
    documento_respaldo = models.CharField(max_length=80, blank=True)
    estado_costo = models.CharField(max_length=15, choices=ESTADOS_COSTO, default='CONFIRMADO')
    registrado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True
    )
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['categoria', 'creado_en']
        verbose_name = 'Ítem de Costo OT'
        verbose_name_plural = 'Ítems de Costo OT'

    @property
    def subtotal(self) -> Decimal:
        return (self.cantidad * self.costo_unitario).quantize(Decimal('1'))

    def __str__(self):
        return f"{self.categoria} - {self.descripcion} (${self.subtotal:,.0f})"


class AlertaOperativa(models.Model):
    # Alertas visibles en el dashboard y centro de alertas hasta ser gestionadas
    TIPOS = [
        ('PREVENTIVO', 'Umbral Preventivo'),
        ('DOCUMENTAL', 'Documentación HSEQ'),
        ('FALLA', 'Falla en Terreno'),
        ('SIN_REPORTE', 'Jornada sin Reporte'),
        ('SOBRECOSTO', 'Sobrecosto OT >15%'),
    ]

    equipo = models.ForeignKey(Equipo, on_delete=models.CASCADE, related_name='alertas')
    tipo = models.CharField(max_length=20, choices=TIPOS)
    titulo = models.CharField(max_length=180)
    detalle = models.TextField()
    resuelta = models.BooleanField(default=False)
    creada_en = models.DateTimeField(auto_now_add=True)
    resuelta_en = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['resuelta', '-creada_en']
        verbose_name = 'Alerta Operativa'
        verbose_name_plural = 'Alertas Operativas'

    def __str__(self):
        return f"[{self.get_tipo_display()}] {self.titulo}"