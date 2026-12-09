# ==============================================================================
# ARCHIVO: apps/cuentas/models.py
# PROPÓSITO: Modelo de usuario personalizado de SIGMA EMSE con RUT chileno
# validado, los 5 roles operativos (RBAC), asignación de contratos (RN-01)
# y control de permisos para generación de correos institucionales.
# ==============================================================================
from django.contrib.auth.models import AbstractUser
from django.db import models
from apps.core.validators import validar_rut_chileno


class Usuario(AbstractUser):
    # Los 5 perfiles organizacionales definidos en la matriz RBAC de EMSE S.A.
    ROLES = [
        ('administracion', 'Administración / Gerencia'),
        ('operador', 'Operador / Conductor'),
        ('mantenimiento', 'Mantenimiento / Taller'),
        ('bodega', 'Bodega / Abastecimiento'),
        ('hseq', 'Prevención de Riesgos / HSEQ'),
    ]

    rut = models.CharField(
        max_length=15,
        unique=True,
        validators=[validar_rut_chileno],
        verbose_name='RUT chileno',
        help_text='Formato: 12.345.678-9',
    )
    rol = models.CharField(
        max_length=20,
        choices=ROLES,
        default='operador',
        verbose_name='Rol operativo',
    )
    telefono = models.CharField(max_length=25, blank=True, verbose_name='Teléfono de contacto')
    correo_institucional_activo = models.BooleanField(
        default=True,
        verbose_name='Correo institucional habilitado',
    )
    # RN-01: Delimita a qué contratos tiene acceso un operador
    contratos = models.ManyToManyField(
        'flota.Contrato',
        blank=True,
        related_name='usuarios_asignados',
        verbose_name='Contratos autorizados',
        help_text='Obligatorio para operadores: define qué equipos pueden visualizar y reportar.',
    )

    class Meta:
        ordering = ['first_name', 'last_name', 'username']
        verbose_name = 'Usuario SIGMA EMSE'
        verbose_name_plural = 'Usuarios SIGMA EMSE'

    def clean(self):
        super().clean()
        if self.rut:
            self.rut = validar_rut_chileno(self.rut)

    def save(self, *args, **kwargs):
        # Garantiza que el RUT quede siempre validado y formateado antes de guardar en BD
        if self.rut:
            self.rut = validar_rut_chileno(self.rut)
        if self.email:
            self.email = self.email.strip().lower()
        super().save(*args, **kwargs)

    @property
    def nombre_completo(self) -> str:
        nombre = self.get_full_name().strip()
        return nombre if nombre else self.username

    @property
    def puede_ver_costos(self) -> bool:
        # RN-05: Confidencialidad financiera; excluye a operadores y HSEQ de ver costos CLP
        return self.rol in ('administracion', 'mantenimiento', 'bodega')

    @property
    def es_administracion(self) -> bool:
        return self.rol == 'administracion'

    @property
    def puede_gestionar_correos(self) -> bool:
        # Solo Administración o Superusuario puede crear/asignar correos institucionales @emse.cl
        return self.rol == 'administracion' or self.is_superuser

    def __str__(self):
        return f"{self.nombre_completo} ({self.get_rol_display()})"