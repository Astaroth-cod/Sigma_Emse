# ==============================================================================
# ARCHIVO: apps/flota/services.py
# PROPÓSITO: Lógica de negocio de Flota y HSEQ:
# - Bloqueo y desbloqueo automático por documentación vencida o rechazada.
# - Revisión de documentos por HSEQ/Administración con auditoría y notificación.
# - Asignación de equipos a contratos verificando estado, papeles vigentes
#   durante todo el rango de fechas y ausencia de solapes.
# - Revisión masiva de vencimientos a 30 días.
# ==============================================================================
from datetime import timedelta
from django.core.exceptions import ValidationError, PermissionDenied
from django.db import transaction
from django.utils import timezone

from apps.core.models import AuditoriaLog, ConfiguracionOperativa
from apps.core.patterns import EstadoEquipoState, EventoSistemaSubject
from apps.flota.models import AsignacionEquipo, DocumentoEquipo


class FlotaService:
    @staticmethod
    def evaluar_bloqueo_documental(equipo):
        # Comprueba si el equipo tiene toda su documentación HSEQ al día.
        # Si falta algo o venció -> pasa el equipo a BLOQUEADO_DOC y crea alerta.
        # Si ya se regularizó -> lo desbloquea a ASIGNADO o DISPONIBLE.
        from apps.operaciones.models import AlertaOperativa

        if equipo.estado == 'BAJA':
            return

        doc_ok, problemas = equipo.documentacion_al_dia()
        if not doc_ok:
            if equipo.estado not in ('BLOQUEADO_DOC', 'EN_MANTENCION'):
                EstadoEquipoState.transicionar(equipo, 'BLOQUEADO_DOC')
            if not AlertaOperativa.objects.filter(equipo=equipo, tipo='DOCUMENTAL', resuelta=False).exists():
                AlertaOperativa.objects.create(
                    equipo=equipo,
                    tipo='DOCUMENTAL',
                    titulo=f"Bloqueo documental HSEQ en {equipo.codigo_interno}",
                    detalle="; ".join(problemas),
                )
        else:
            if equipo.estado == 'BLOQUEADO_DOC':
                tiene_asig = AsignacionEquipo.objects.filter(equipo=equipo, estado='ACTIVA').exists()
                nuevo_estado = 'ASIGNADO' if tiene_asig else 'DISPONIBLE'
                EstadoEquipoState.transicionar(equipo, nuevo_estado)
            AlertaOperativa.objects.filter(equipo=equipo, tipo='DOCUMENTAL', resuelta=False).update(
                resuelta=True, resuelta_en=timezone.now()
            )

    @classmethod
    def revisar_documento_hseq(cls, usuario, documento: DocumentoEquipo, nuevo_estado: str, motivo: str, ip_origen: str = '127.0.0.1'):
        # Permite a HSEQ o Administración aprobar, observar o rechazar un documento
        if usuario.rol not in ('hseq', 'administracion') and not usuario.is_superuser:
            raise PermissionDenied("Solo HSEQ o Administración puede aprobar, observar o rechazar documentos.")

        if nuevo_estado == 'APROBADO' and documento.esta_vencido:
            raise ValidationError("No se puede aprobar un documento cuya fecha de vencimiento ya expiró.")

        estado_previo = documento.get_estado_revision_display()
        with transaction.atomic():
            documento.estado_revision = nuevo_estado
            documento.motivo_revision = motivo
            documento.revisado_por = usuario
            documento.save()

            # Reevalúa inmediatamente si el equipo debe bloquearse o habilitarse
            cls.evaluar_bloqueo_documental(documento.equipo)

            # Registra trazabilidad inmutable en AuditoriaLog (RN-02)
            AuditoriaLog.objects.create(
                usuario=usuario,
                nombre_usuario=usuario.username,
                ip_origen=ip_origen,
                entidad='DocumentoEquipo',
                entidad_id=str(documento.id),
                accion=f'REVISION_DOC_{nuevo_estado}',
                valor_previo=estado_previo,
                valor_nuevo=f"{documento.get_estado_revision_display()} | Motivo: {motivo or 'Sin observaciones'}",
            )

        # Dispara el Evento 7 via Observer si el documento fue observado, rechazado o está vencido
        if nuevo_estado in ('OBSERVADO', 'RECHAZADO') or documento.esta_vencido:
            EventoSistemaSubject.notificar('DOCUMENTO_HSEQ', {
                'documento': documento,
                'motivo': documento.get_estado_revision_display(),
            })

    @classmethod
    def asignar_equipo(
        cls,
        usuario,
        equipo,
        contrato,
        fecha_inicio,
        fecha_fin,
        observaciones: str = '',
        ip_origen: str = '127.0.0.1',
    ) -> AsignacionEquipo:
        # Asigna un equipo a un contrato verificando permisos, estado operativo,
        # vigencia documental HSEQ durante todo el período y ausencia de traslape.
        if usuario.rol not in ('administracion', 'mantenimiento') and not usuario.is_superuser:
            raise PermissionDenied("No tiene permisos para asignar equipos a contratos.")

        cls.evaluar_bloqueo_documental(equipo)
        equipo.refresh_from_db()

        puede, mensaje = EstadoEquipoState.puede_asignarse(equipo)
        if not puede:
            raise ValidationError(mensaje)

        doc_ok, problemas = equipo.documentacion_al_dia()
        if not doc_ok:
            raise ValidationError(f"Bloqueo HSEQ activo: {'; '.join(problemas)}")

        if fecha_fin < fecha_inicio:
            raise ValidationError("La fecha de término no puede ser anterior a la fecha de inicio.")

        # Verifica que los documentos obligatorios (ej. Permiso de Circulación) cubran hasta fecha_fin
        docs_que_vencen_antes = []
        for td in equipo.tipo.documentos_exigidos.filter(obligatorio=True):
            doc_vigente = equipo.documentos.filter(
                tipo_documento=td,
                estado_revision='APROBADO',
                fecha_vencimiento__gte=fecha_fin,
            ).exists()
            if not doc_vigente:
                ultimo_doc = equipo.documentos.filter(tipo_documento=td, estado_revision='APROBADO').first()
                vence_str = ultimo_doc.fecha_vencimiento.strftime('%d-%m-%Y') if ultimo_doc else 'sin vigencia'
                docs_que_vencen_antes.append(f"{td.nombre} (vence {vence_str})")

        if docs_que_vencen_antes:
            raise ValidationError(
                f"La asignación termina el {fecha_fin.strftime('%d-%m-%Y')}, pero los siguientes documentos vencen antes: "
                f"{', '.join(docs_que_vencen_antes)}. Acorte la fecha de término o renueve los documentos."
            )

        # Verifica que no exista otra asignación activa en el mismo rango de fechas
        solape = AsignacionEquipo.objects.filter(
            equipo=equipo,
            estado='ACTIVA',
            fecha_inicio__lte=fecha_fin,
            fecha_fin__gte=fecha_inicio,
        ).exists()
        if solape:
            raise ValidationError("El equipo ya tiene una asignación activa que se solapa con las fechas indicadas.")

        estado_previo = f"Estado: {equipo.get_estado_display()} | Contrato: {equipo.contrato_actual or 'Ninguno'}"
        with transaction.atomic():
            asignacion = AsignacionEquipo.objects.create(
                equipo=equipo,
                contrato=contrato,
                fecha_inicio=fecha_inicio,
                fecha_fin=fecha_fin,
                estado='ACTIVA',
                observaciones=observaciones,
                creado_por=usuario,
            )
            equipo.contrato_actual = contrato
            equipo.save(update_fields=['contrato_actual'])
            EstadoEquipoState.transicionar(equipo, 'ASIGNADO')

            AuditoriaLog.objects.create(
                usuario=usuario,
                nombre_usuario=usuario.username,
                ip_origen=ip_origen,
                entidad='AsignacionEquipo',
                entidad_id=str(asignacion.id),
                accion='ASIGNAR_EQUIPO_CONTRATO',
                valor_previo=estado_previo,
                valor_nuevo=f"Contrato {contrato.codigo} ({fecha_inicio} a {fecha_fin})",
            )

        # Dispara el Evento 4 (Nueva asignación)
        EventoSistemaSubject.notificar('ASIGNACION_MOVIMIENTO', {
            'asignacion': asignacion,
            'tipo': 'Nueva asignación de equipo',
        })
        return asignacion

    @classmethod
    def suspender_asignacion(cls, usuario, asignacion: AsignacionEquipo, ip_origen: str = '127.0.0.1'):
        # Suspende una asignación vigente y devuelve el equipo a estado DISPONIBLE
        if usuario.rol not in ('administracion', 'mantenimiento') and not usuario.is_superuser:
            raise PermissionDenied("No tiene permisos para suspender asignaciones.")

        with transaction.atomic():
            asignacion.estado = 'SUSPENDIDA'
            asignacion.save(update_fields=['estado'])
            equipo = asignacion.equipo
            if equipo.estado in ('ASIGNADO', 'EN_OPERACION'):
                EstadoEquipoState.transicionar(equipo, 'DISPONIBLE')

            AuditoriaLog.objects.create(
                usuario=usuario,
                nombre_usuario=usuario.username,
                ip_origen=ip_origen,
                entidad='AsignacionEquipo',
                entidad_id=str(asignacion.id),
                accion='SUSPENDER_ASIGNACION',
                valor_previo='Activa',
                valor_nuevo='Suspendida',
            )

        # Dispara el Evento 4 (Asignación suspendida)
        EventoSistemaSubject.notificar('ASIGNACION_MOVIMIENTO', {
            'asignacion': asignacion,
            'tipo': 'Asignación suspendida',
        })

    @classmethod
    def revisar_vencimientos_30_dias(cls) -> int:
        # Escanea documentos aprobados que vencen en <= 30 días o ya vencieron (RQ-12)
        from apps.operaciones.models import AlertaOperativa

        cfg = ConfiguracionOperativa.obtener()
        hoy = timezone.localdate()
        limite = hoy + timedelta(days=cfg.dias_alerta_documentos)
        avisos = 0

        docs = DocumentoEquipo.objects.filter(
            estado_revision='APROBADO',
            fecha_vencimiento__lte=limite,
            equipo__activo=True,
        ).select_related('equipo', 'tipo_documento')

        for doc in docs:
            if doc.fecha_vencimiento < hoy:
                cls.evaluar_bloqueo_documental(doc.equipo)
                EventoSistemaSubject.notificar('DOCUMENTO_HSEQ', {
                    'documento': doc,
                    'motivo': 'Documento vencido (Equipo bloqueado automáticamente)',
                })
                avisos += 1
            else:
                dias = (doc.fecha_vencimiento - hoy).days
                if not AlertaOperativa.objects.filter(
                    equipo=doc.equipo, tipo='DOCUMENTAL', resuelta=False, titulo__icontains=doc.tipo_documento.nombre
                ).exists():
                    AlertaOperativa.objects.create(
                        equipo=doc.equipo,
                        tipo='DOCUMENTAL',
                        titulo=f"Documento próximo a vencer ({dias} días): {doc.tipo_documento.nombre}",
                        detalle=f"Folio {doc.numero_folio} vence el {doc.fecha_vencimiento:%d-%m-%Y}.",
                    )
                    EventoSistemaSubject.notificar('DOCUMENTO_HSEQ', {
                        'documento': doc,
                        'motivo': f'Por vencer en {dias} días',
                    })
                    avisos += 1
        return avisos