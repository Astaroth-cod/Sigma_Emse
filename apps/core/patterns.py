# ==============================================================================
# ARCHIVO: apps/core/patterns.py
# PROPÓSITO: Implementación de 3 Patrones de Diseño GoF:
# 1. Observer (EventoSistemaSubject): desacopla eventos operativos de los correos.
# 2. Template Method (OperacionAuditadaTemplate): estandariza validación, transacción
#    atómica y auditoría obligatoria en operaciones críticas.
# 3. State (EstadoEquipoState / EstadoOrdenTrabajoState): controla las transiciones
#    válidas de estado de equipos y Órdenes de Trabajo.
# ==============================================================================
from abc import ABC, abstractmethod
from django.core.exceptions import ValidationError, PermissionDenied
from django.db import transaction


# --- PATRÓN OBSERVER ---
class SistemaObserver(ABC):
    # Interfaz abstracta que debe implementar cualquier suscriptor de eventos
    @abstractmethod
    def actualizar(self, evento: str, payload: dict):
        pass


class EventoSistemaSubject:
    # Sujeto publicador que mantiene la lista de observadores y les notifica eventos
    _observers = []

    @classmethod
    def suscribir(cls, observer: SistemaObserver):
        if observer not in cls._observers:
            cls._observers.append(observer)

    @classmethod
    def limpiar(cls):
        cls._observers = []

    @classmethod
    def notificar(cls, evento: str, payload: dict):
        for obs in list(cls._observers):
            obs.actualizar(evento, payload)


# --- PATRÓN TEMPLATE METHOD ---
class OperacionAuditadaTemplate(ABC):
    # Define el esqueleto fijo de ejecución para operaciones críticas del sistema
    accion_nombre = "OPERACION_GENERICA"
    entidad_nombre = "Entidad"

    def ejecutar(self, usuario, ip_origen: str = "127.0.0.1", **kwargs):
        # Paso 1: Verificar permisos y sesión activa
        self.verificar_autorizacion(usuario, **kwargs)
        # Paso 2: Validar reglas de negocio específicas
        datos_validados = self.validar_reglas_negocio(usuario, **kwargs)
        # Paso 3 y 4: Ejecutar cambios en base de datos y guardar auditoría dentro de una transacción atómica
        with transaction.atomic():
            resultado, valor_previo, valor_nuevo, entidad_id = self.ejecutar_transaccion(
                usuario, datos_validados, **kwargs
            )
            self.registrar_auditoria(
                usuario=usuario,
                ip_origen=ip_origen,
                entidad_id=str(entidad_id),
                valor_previo=valor_previo,
                valor_nuevo=valor_nuevo,
            )
        # Paso 5: Acciones posteriores al commit (como disparar correos via Observer)
        self.post_ejecucion(resultado, **kwargs)
        return resultado

    def verificar_autorizacion(self, usuario, **kwargs):
        if not usuario or not usuario.is_authenticated or not usuario.is_active:
            raise PermissionDenied("Debe iniciar sesión con una cuenta activa para realizar esta operación.")

    @abstractmethod
    def validar_reglas_negocio(self, usuario, **kwargs) -> dict:
        pass

    @abstractmethod
    def ejecutar_transaccion(self, usuario, datos_validados: dict, **kwargs):
        pass

    def registrar_auditoria(self, usuario, ip_origen: str, entidad_id: str, valor_previo: str, valor_nuevo: str):
        # Inserta automáticamente el registro inmutable en AuditoriaLog (RN-02)
        from apps.core.models import AuditoriaLog
        AuditoriaLog.objects.create(
            usuario=usuario,
            nombre_usuario=usuario.username,
            ip_origen=ip_origen or "127.0.0.1",
            entidad=self.entidad_nombre,
            entidad_id=entidad_id,
            accion=self.accion_nombre,
            valor_previo=valor_previo or "-",
            valor_nuevo=valor_nuevo or "-",
        )

    def post_ejecucion(self, resultado, **kwargs):
        pass


# --- PATRÓN STATE ---
class EstadoEquipoState:
    # Máquina de estados finitos: define desde qué estado puede pasar un equipo a otro
    TRANSICIONES_VALIDAS = {
        'DISPONIBLE': {'ASIGNADO', 'EN_OPERACION', 'EN_MANTENCION', 'BLOQUEADO_DOC', 'BAJA'},
        'ASIGNADO': {'DISPONIBLE', 'EN_OPERACION', 'EN_MANTENCION', 'BLOQUEADO_DOC', 'BAJA'},
        'EN_OPERACION': {'DISPONIBLE', 'ASIGNADO', 'EN_MANTENCION', 'BLOQUEADO_DOC', 'BAJA'},
        'EN_MANTENCION': {'DISPONIBLE', 'BLOQUEADO_DOC', 'BAJA'},
        'BLOQUEADO_DOC': {'DISPONIBLE', 'EN_MANTENCION', 'BAJA'},
        'BAJA': set(),  # Estado terminal: un equipo dado de baja no vuelve a operar
    }

    @classmethod
    def puede_asignarse(cls, equipo) -> tuple[bool, str]:
        # Verifica si el equipo está habilitado operativamente para asignarse a un contrato
        if equipo.estado == 'BAJA':
            return False, "El equipo se encuentra dado de baja."
        if equipo.estado == 'BLOQUEADO_DOC':
            return False, "Equipo bloqueado por documentación HSEQ vencida, rechazada o pendiente."
        if equipo.estado == 'EN_MANTENCION':
            return False, "Equipo no disponible porque mantiene una Orden de Trabajo abierta (En mantención)."
        return True, "Equipo habilitado para asignación."

    @classmethod
    def transicionar(cls, equipo, nuevo_estado: str):
        # Ejecuta el cambio de estado solo si la transición es válida según la tabla
        actual = equipo.estado
        if actual == nuevo_estado:
            return
        permitidos = cls.TRANSICIONES_VALIDAS.get(actual, set())
        if nuevo_estado not in permitidos:
            raise ValidationError(
                f"Transición de estado no permitida para el equipo {equipo.codigo_interno}: "
                f"de '{equipo.get_estado_display()}' a '{nuevo_estado}'."
            )
        equipo.estado = nuevo_estado
        equipo.save(update_fields=['estado'])


class EstadoOrdenTrabajoState:
    # Máquina de estados para Órdenes de Trabajo (impide reabrir o alterar una OT ya CERRADA)
    TRANSICIONES_VALIDAS = {
        'ABIERTA': {'EN_PROCESO', 'EN_ESPERA_REPUESTO', 'CERRADA'},
        'EN_PROCESO': {'EN_ESPERA_REPUESTO', 'CERRADA'},
        'EN_ESPERA_REPUESTO': {'EN_PROCESO', 'CERRADA'},
        'CERRADA': set(),
    }

    @classmethod
    def transicionar(cls, ot, nuevo_estado: str):
        actual = ot.estado
        if actual == nuevo_estado:
            return
        permitidos = cls.TRANSICIONES_VALIDAS.get(actual, set())
        if nuevo_estado not in permitidos:
            raise ValidationError(
                f"No se puede cambiar la OT {ot.numero} desde '{ot.get_estado_display()}' a '{nuevo_estado}'."
            )
        ot.estado = nuevo_estado