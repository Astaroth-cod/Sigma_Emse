# ==============================================================================
# ARCHIVO: apps/flota/models.py
# PROPÓSITO: Modelos de dominio de flota:
# - Contrato: Contratos operativos de EMSE S.A. con empresas mandantes.
# - TipoDocumento y TipoEquipo: Matriz de exigencia documental HSEQ por tipo.
# - Equipo: Ficha maestra de maquinaria con validación de patente chilena y
#   verificación/desbloqueo automático de cumplimiento documental.
# - PautaPreventiva: Control de intervalos de horómetro/odómetro y porcentaje.
# - DocumentoEquipo: Carpeta documental con validación estricta de fechas y flujo HSEQ.
# - AsignacionEquipo: Historial de asignación de maquinaria a contratos.
# ==============================================================================
from datetime import timedelta
from decimal import Decimal
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone
from apps.core.validators import validar_patente_chilena


class Contrato(models.Model):
    codigo = models.CharField(max_length=30, unique=True, verbose_name='Código contrato')
    nombre = models.CharField(max_length=150, verbose_name='Nombre del servicio')
    cliente = models.CharField(max_length=120, verbose_name='Empresa mandante')
    ubicacion = models.CharField(max_length=120, blank=True, verbose_name='Faena / Comuna')
    fecha_inicio = models.DateField(null=True, blank=True)
    fecha_fin = models.DateField(null=True, blank=True)
    activo = models.BooleanField(default=True)

    class Meta:
        ordering = ['codigo']
        verbose_name = 'Contrato Operativo'
        verbose_name_plural = 'Contratos Operativos'

    def __str__(self):
        return f"{self.codigo} - {self.nombre}"


class TipoDocumento(models.Model):
    # Catálogo maestro de documentos legales/HSEQ (Revisión Técnica, SOAP, Permiso Circulación, etc.)
    nombre = models.CharField(max_length=120, unique=True)
    descripcion = models.TextField(blank=True)
    obligatorio = models.BooleanField(default=True)

    class Meta:
        ordering = ['nombre']
        verbose_name = 'Tipo de Documento HSEQ'
        verbose_name_plural = 'Tipos de Documentos HSEQ'

    def __str__(self):
        return self.nombre


class TipoEquipo(models.Model):
    # Define la categoría de equipo y qué documentos HSEQ son obligatorios para ella
    nombre = models.CharField(max_length=100, unique=True)
    familia = models.CharField(max_length=80, default='Maquinaria')
    documentos_exigidos = models.ManyToManyField(TipoDocumento, blank=True, related_name='tipos_equipo')

    class Meta:
        ordering = ['nombre']
        verbose_name = 'Tipo de Equipo'
        verbose_name_plural = 'Tipos de Equipo'

    def __str__(self):
        return f"{self.nombre} ({self.familia})"


class Equipo(models.Model):
    UNIDADES = [
        ('horas', 'Horómetro (horas)'),
        ('km', 'Odómetro (km)'),
    ]
    CRITICIDADES = [
        ('Alta', 'Alta'),
        ('Media', 'Media'),
        ('Baja', 'Baja'),
    ]
    # Estados posibles gobernados por la máquina de estados EstadoEquipoState
    ESTADOS = [
        ('DISPONIBLE', 'Disponible'),
        ('ASIGNADO', 'Asignado'),
        ('EN_OPERACION', 'En operación'),
        ('EN_MANTENCION', 'En mantención'),
        ('BLOQUEADO_DOC', 'Bloqueado por documentación'),
        ('BAJA', 'De baja'),
    ]

    codigo_interno = models.CharField(max_length=30, unique=True, verbose_name='Código interno')
    patente = models.CharField(max_length=20, unique=True, verbose_name='Patente (PPU Chile)')
    tipo = models.ForeignKey(TipoEquipo, on_delete=models.PROTECT, related_name='equipos')
    marca = models.CharField(max_length=80)
    modelo = models.CharField(max_length=80)
    anio = models.PositiveIntegerField(verbose_name='Año fabricación')
    numero_motor = models.CharField(max_length=80, blank=True)
    numero_chasis = models.CharField(max_length=80, blank=True)
    unidad_uso = models.CharField(max_length=10, choices=UNIDADES, default='horas')
    lectura_actual = models.DecimalField(max_digits=12, decimal_places=1, default=Decimal('0.0'))
    criticidad = models.CharField(max_length=10, choices=CRITICIDADES, default='Media')
    estado = models.CharField(max_length=20, choices=ESTADOS, default='DISPONIBLE')
    contrato_actual = models.ForeignKey(
        Contrato, on_delete=models.SET_NULL, null=True, blank=True, related_name='equipos'
    )
    ubicacion = models.CharField(max_length=150, blank=True)
    responsable = models.CharField(max_length=120, blank=True)
    foto = models.FileField(upload_to='equipos/', null=True, blank=True)
    activo = models.BooleanField(default=True)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['codigo_interno']
        verbose_name = 'Equipo / Maquinaria'
        verbose_name_plural = 'Equipos / Maquinaria'

    def clean(self):
        # Normaliza código interno y valida formato oficial de patente chilena
        super().clean()
        if self.codigo_interno:
            self.codigo_interno = self.codigo_interno.strip().upper()
        if self.patente:
            self.patente = validar_patente_chilena(self.patente, permitir_codigo_interno=True)

    def save(self, *args, **kwargs):
        if self.codigo_interno:
            self.codigo_interno = self.codigo_interno.strip().upper()
        if self.patente:
            self.patente = validar_patente_chilena(self.patente, permitir_codigo_interno=True)
        super().save(*args, **kwargs)

    def documentacion_al_dia(self) -> tuple[bool, list[str]]:
        # Cruza todos los documentos exigidos por el TipoEquipo contra los documentos
        # aprobados por HSEQ cuya fecha de vencimiento sea igual o posterior a hoy.
        hoy = timezone.localdate()
        problemas = []
        exigidos = self.tipo.documentos_exigidos.filter(obligatorio=True)
        for td in exigidos:
            doc_vigente = self.documentos.filter(
                tipo_documento=td,
                estado_revision='APROBADO',
                fecha_vencimiento__gte=hoy,
            ).exists()
            if not doc_vigente:
                problemas.append(f"Falta, está vencido o sin aprobar: {td.nombre}")
        return (len(problemas) == 0), problemas

    def sincronizar_estado_documental(self) -> None:
        # Recalcula automáticamente el bloqueo o desbloqueo del equipo al modificar documentos
        if self.estado in ('BAJA', 'EN_MANTENCION'):
            return

        al_dia, _ = self.documentacion_al_dia()
        if not al_dia and self.estado != 'BLOQUEADO_DOC':
            self.estado = 'BLOQUEADO_DOC'
            self.save(update_fields=['estado'])
        elif al_dia and self.estado == 'BLOQUEADO_DOC':
            # Si tenía asignación activa vuelve a ASIGNADO; si no, queda DISPONIBLE
            tiene_asignacion = self.asignaciones.filter(estado='ACTIVA').exists() or bool(self.contrato_actual_id)
            self.estado = 'ASIGNADO' if tiene_asignacion else 'DISPONIBLE'
            self.save(update_fields=['estado'])

    @property
    def badge_estado_css(self) -> str:
        # Devuelve la clase Bootstrap correspondiente al estado para renderizar badges de color
        mapa = {
            'DISPONIBLE': 'bg-success',
            'ASIGNADO': 'bg-info text-dark',
            'EN_OPERACION': 'bg-primary',
            'EN_MANTENCION': 'bg-warning text-dark',
            'BLOQUEADO_DOC': 'bg-danger',
            'BAJA': 'bg-secondary',
        }
        return mapa.get(self.estado, 'bg-secondary')

    def __str__(self):
        return f"{self.codigo_interno} ({self.patente}) - {self.marca} {self.modelo}"


class PautaPreventiva(models.Model):
    # Controla el ciclo de mantención preventiva (cada N horas o km) de un equipo
    equipo = models.OneToOneField(Equipo, on_delete=models.CASCADE, related_name='pauta_preventiva')
    descripcion = models.CharField(max_length=150, default='Pauta Preventiva Estándar')
    intervalo = models.DecimalField(max_digits=10, decimal_places=1, default=Decimal('250.0'))
    umbral_aviso = models.DecimalField(max_digits=10, decimal_places=1, default=Decimal('200.0'))
    lectura_ultima_mantencion = models.DecimalField(max_digits=12, decimal_places=1, default=Decimal('0.0'))

    class Meta:
        verbose_name = 'Pauta Preventiva'
        verbose_name_plural = 'Pautas Preventivas'

    @property
    def proxima_lectura_objetivo(self) -> Decimal:
        # Calcula el horómetro/odómetro exacto en que toca la próxima mantención
        return self.lectura_ultima_mantencion + self.intervalo

    @property
    def porcentaje_avance(self) -> int:
        # Calcula el porcentaje (0-100%) consumido del intervalo actual para la barra visual
        if self.intervalo <= 0:
            return 0
        recorrido = max(Decimal('0'), self.equipo.lectura_actual - self.lectura_ultima_mantencion)
        pct = int((recorrido / self.intervalo) * 100)
        return min(100, pct)

    def __str__(self):
        return f"Pauta {self.equipo.codigo_interno} (cada {self.intervalo} {self.equipo.unidad_uso})"


class DocumentoEquipo(models.Model):
    # Representa un certificado cargado en el repositorio privado y revisado por HSEQ
    ESTADOS_REVISION = [
        ('PENDIENTE', 'Pendiente revisión HSEQ'),
        ('APROBADO', 'Aprobado'),
        ('OBSERVADO', 'Observado'),
        ('RECHAZADO', 'Rechazado'),
    ]

    equipo = models.ForeignKey(Equipo, on_delete=models.CASCADE, related_name='documentos')
    tipo_documento = models.ForeignKey(TipoDocumento, on_delete=models.PROTECT)
    numero_folio = models.CharField(max_length=60)
    fecha_emision = models.DateField()
    fecha_vencimiento = models.DateField()
    archivo = models.FileField(upload_to='documentos_hseq/', null=True, blank=True)
    estado_revision = models.CharField(max_length=20, choices=ESTADOS_REVISION, default='PENDIENTE')
    motivo_revision = models.TextField(blank=True)
    revisado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='documentos_revisados'
    )
    subido_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='documentos_subidos'
    )
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-fecha_vencimiento', '-creado_en']
        verbose_name = 'Documento HSEQ de Equipo'
        verbose_name_plural = 'Documentos HSEQ de Equipos'

    def clean(self):
        super().clean()
        hoy = timezone.localdate()

        if self.fecha_emision and self.fecha_emision > hoy + timedelta(days=7):
            raise ValidationError({'fecha_emision': "La fecha de emisión no puede ser futura (máximo 7 días de holgura)."})

        if self.fecha_emision and self.fecha_vencimiento:
            if self.fecha_vencimiento <= self.fecha_emision:
                raise ValidationError({
                    'fecha_vencimiento': "La fecha de vencimiento debe ser estrictamente posterior a la fecha de emisión."
                })

            # Validación específica para documentos anuales (Permiso de Circulación, Revisión Técnica, SOAP)
            if self.tipo_documento_id:
                nombre_doc = self.tipo_documento.nombre.lower()
                es_anual = any(k in nombre_doc for k in ('permiso de circulaci', 'revisi', 'soap', 'seguro obligatorio'))
                dias_vigencia = (self.fecha_vencimiento - self.fecha_emision).days
                if es_anual and dias_vigencia > 460:  # ~15 meses máximo permitido
                    raise ValidationError({
                        'fecha_vencimiento': (
                            f"El documento '{self.tipo_documento.nombre}' es de vigencia anual "
                            f"(máximo 15 meses desde la emisión). Verifique el año ingresado."
                        )
                    })

        # No permitir aprobar un documento cuya fecha de vencimiento ya expiró
        if self.estado_revision == 'APROBADO' and self.fecha_vencimiento and self.fecha_vencimiento < hoy:
            raise ValidationError({
                'estado_revision': "No se puede aprobar un documento que ya se encuentra vencido."
            })

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        # Sincroniza inmediatamente el estado del equipo (bloquea o desbloquea según corresponda)
        if self.equipo_id:
            self.equipo.sincronizar_estado_documental()

    @property
    def esta_vencido(self) -> bool:
        return self.fecha_vencimiento < timezone.localdate()

    @property
    def por_vencer(self) -> bool:
        dias = self.dias_para_vencer
        return 0 <= dias <= 30

    @property
    def dias_para_vencer(self) -> int:
        return (self.fecha_vencimiento - timezone.localdate()).days

    def __str__(self):
        return f"{self.tipo_documento.nombre} - {self.equipo.codigo_interno} ({self.get_estado_revision_display()})"


class AsignacionEquipo(models.Model):
    # Vincula temporalmente un equipo a un contrato operativo
    ESTADOS = [
        ('ACTIVA', 'Activa'),
        ('SUSPENDIDA', 'Suspendida'),
        ('FINALIZADA', 'Finalizada'),
    ]

    equipo = models.ForeignKey(Equipo, on_delete=models.CASCADE, related_name='asignaciones')
    contrato = models.ForeignKey(Contrato, on_delete=models.PROTECT, related_name='asignaciones')
    fecha_inicio = models.DateField()
    fecha_fin = models.DateField()
    estado = models.CharField(max_length=20, choices=ESTADOS, default='ACTIVA')
    observaciones = models.TextField(blank=True)
    creado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True
    )
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-fecha_inicio', '-creado_en']
        verbose_name = 'Asignación de Equipo'
        verbose_name_plural = 'Asignaciones de Equipos'

    def clean(self):
        super().clean()
        if self.fecha_inicio and self.fecha_fin and self.fecha_fin < self.fecha_inicio:
            raise ValidationError("La fecha de término no puede ser anterior a la fecha de inicio.")

    def __str__(self):
        return f"{self.equipo.codigo_interno} -> {self.contrato.codigo} ({self.get_estado_display()})"