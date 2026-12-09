# ==============================================================================
# ARCHIVO: apps/operaciones/services.py
# PROPÓSITO: Servicios transaccionales de operaciones y mantenimiento:
# - RegistrarReporteEntregaTemplate (Template Method): valida documentación HSEQ
#   vigente, lectura no decreciente (RN-03), actualiza horómetro, dispara alerta
#   preventiva (EV1) y si hay falla abre OT Correctiva (EV2).
# - CerrarOrdenTrabajoTemplate (Template Method): valida aprobación de sobrecosto
#   >15% (RN-06), cierra OT, reinicia pauta preventiva y libera el equipo.
# - verificar_jornadas_sin_reporte_corte: detecta equipos sin reporte (EV3).
# - generar_excel_ots_costos: exporta libro Excel (.xlsx) con costos T1-T5.
# ==============================================================================
from io import BytesIO
import openpyxl
from openpyxl.styles import Font, PatternFill
from django.core.exceptions import ValidationError, PermissionDenied
from django.utils import timezone

from apps.core.patterns import (
    OperacionAuditadaTemplate,
    EstadoEquipoState,
    EstadoOrdenTrabajoState,
    EventoSistemaSubject,
)
from apps.flota.models import Equipo, AsignacionEquipo
from apps.flota.services import FlotaService
from apps.notificaciones.services import NotificacionService
from apps.operaciones.models import LecturaUso, ReporteEntrega, OrdenTrabajo, AlertaOperativa


class RegistrarReporteEntregaTemplate(OperacionAuditadaTemplate):
    accion_nombre = "REGISTRAR_REPORTE_ENTREGA"
    entidad_nombre = "ReporteEntrega"

    def validar_reglas_negocio(self, usuario, **kwargs) -> dict:
        equipo: Equipo = kwargs['equipo']
        lectura_final = kwargs['lectura_final']
        estado_reportado = kwargs['estado_reportado']
        observaciones = (kwargs.get('observaciones') or '').strip()

        # RN-01: El operador solo puede reportar equipos de sus contratos asignados
        if usuario.rol == 'operador':
            if not equipo.contrato_actual or not usuario.contratos.filter(id=equipo.contrato_actual.id).exists():
                raise PermissionDenied("No tiene permisos para reportar equipos fuera de sus contratos asignados.")

        if not equipo.contrato_actual:
            raise ValidationError("El equipo no tiene un contrato activo asignado para imputar el reporte.")

        # Verifica vigencia documental HSEQ en tiempo real (ej. Permiso de Circulación vencido hoy)
        doc_ok, problemas = equipo.documentacion_al_dia()
        if not doc_ok or equipo.estado == 'BLOQUEADO_DOC':
            FlotaService.evaluar_bloqueo_documental(equipo)
            detalle = "; ".join(problemas) if problemas else "Documentación HSEQ pendiente o vencida."
            raise ValidationError(
                f"Operación bloqueada: el equipo {equipo.codigo_interno} tiene documentación HSEQ vencida o sin aprobar ({detalle})."
            )

        # RN-03: Impide retroceder el horómetro u odómetro respecto a la lectura actual
        if lectura_final < equipo.lectura_actual:
            raise ValidationError(
                f"Lectura inválida: la lectura ingresada ({lectura_final}) no puede ser menor "
                f"a la última lectura registrada del equipo ({equipo.lectura_actual} {equipo.unidad_uso}) (RN-03)."
            )

        if estado_reportado == 'CON_FALLA' and not observaciones:
            raise ValidationError("Debe describir la falla detectada en el campo observaciones.")

        return {
            'equipo': equipo,
            'lectura_inicial': equipo.lectura_actual,
            'lectura_final': lectura_final,
            'horas_trabajadas': kwargs.get('horas_trabajadas') or 8,
            'estado_reportado': estado_reportado,
            'observaciones': observaciones,
            'foto': kwargs.get('foto'),
        }

    def ejecutar_transaccion(self, usuario, datos_validados: dict, **kwargs):
        equipo = datos_validados['equipo']
        lectura_ant = equipo.lectura_actual
        lectura_nueva = datos_validados['lectura_final']

        reporte = ReporteEntrega.objects.create(
            equipo=equipo,
            contrato=equipo.contrato_actual,
            operador=usuario,
            lectura_inicial=lectura_ant,
            lectura_final=lectura_nueva,
            horas_trabajadas=datos_validados['horas_trabajadas'],
            estado_reportado=datos_validados['estado_reportado'],
            observaciones=datos_validados['observaciones'],
            foto=datos_validados['foto'],
        )

        # Actualiza la lectura acumulada del equipo y guarda historial
        if lectura_nueva > lectura_ant:
            LecturaUso.objects.create(
                equipo=equipo,
                lectura_anterior=lectura_ant,
                lectura_nueva=lectura_nueva,
                origen=f"Reporte diario #{reporte.id}",
                registrado_por=usuario,
            )
            equipo.lectura_actual = lectura_nueva
            equipo.save(update_fields=['lectura_actual'])

        self._eventos_pendientes = []

        # Verifica si el equipo alcanzó su umbral preventivo (Evento 1)
        pauta = getattr(equipo, 'pauta_preventiva', None)
        if pauta and equipo.lectura_actual >= pauta.umbral_aviso:
            if not AlertaOperativa.objects.filter(equipo=equipo, tipo='PREVENTIVO', resuelta=False).exists():
                AlertaOperativa.objects.create(
                    equipo=equipo,
                    tipo='PREVENTIVO',
                    titulo=f"Umbral preventivo alcanzado ({equipo.lectura_actual}/{pauta.proxima_lectura_objetivo} {equipo.unidad_uso})",
                    detalle=f"El equipo {equipo.codigo_interno} superó el umbral de {pauta.umbral_aviso} {equipo.unidad_uso}.",
                )
            self._eventos_pendientes.append(('UMBRAL_PREVENTIVO', {'equipo': equipo, 'pauta': pauta}))

        # RQ-17 / Evento 2: Si el operador reporta falla -> abre OT Correctiva y bloquea equipo en mantención
        if datos_validados['estado_reportado'] == 'CON_FALLA':
            ot = OrdenTrabajo.objects.create(
                equipo=equipo,
                con_contrato=bool(equipo.contrato_actual_id),
                contrato_imputado=equipo.contrato_actual,
                reporte_origen=reporte,
                tipo='CORRECTIVA',
                estado='ABIERTA',
                descripcion_problema=datos_validados['observaciones'],
                abierta_por=usuario,
            )
            EstadoEquipoState.transicionar(equipo, 'EN_MANTENCION')
            AlertaOperativa.objects.create(
                equipo=equipo,
                tipo='FALLA',
                titulo=f"Falla en terreno ({ot.numero}): {equipo.codigo_interno}",
                detalle=datos_validados['observaciones'],
            )
            self._eventos_pendientes.append(('REPORTE_FALLA', {'reporte': reporte, 'ot': ot}))
        elif equipo.estado == 'ASIGNADO':
            EstadoEquipoState.transicionar(equipo, 'EN_OPERACION')

        valor_previo = f"Lectura: {lectura_ant} {equipo.unidad_uso}"
        valor_nuevo = f"Lectura: {lectura_nueva} | Estado: {reporte.get_estado_reportado_display()}"
        return reporte, valor_previo, valor_nuevo, reporte.id

    def post_ejecucion(self, resultado, **kwargs):
        # Notifica los eventos acumulados una vez confirmada la transacción en BD
        for ev, payload in getattr(self, '_eventos_pendientes', []):
            EventoSistemaSubject.notificar(ev, payload)


class CerrarOrdenTrabajoTemplate(OperacionAuditadaTemplate):
    accion_nombre = "CERRAR_ORDEN_TRABAJO"
    entidad_nombre = "OrdenTrabajo"

    def verificar_autorizacion(self, usuario, **kwargs):
        super().verificar_autorizacion(usuario, **kwargs)
        if usuario.rol not in ('administracion', 'mantenimiento') and not usuario.is_superuser:
            raise PermissionDenied("Solo Mantenimiento o Administración puede cerrar Órdenes de Trabajo.")

    def validar_reglas_negocio(self, usuario, **kwargs) -> dict:
        ot: OrdenTrabajo = kwargs['ot']
        if ot.estado == 'CERRADA':
            raise ValidationError("Esta Orden de Trabajo ya se encuentra cerrada.")
        # RN-06: Bloquea el cierre si el costo real supera en >15% al estimado sin aprobación de Administración
        if ot.requiere_aprobacion_sobrecosto():
            raise ValidationError(
                f"Bloqueo RN-06: el costo real (${ot.costo_total_real():,.0f}) supera en {ot.porcentaje_desviacion()}% "
                f"el estimado (${ot.costo_estimado:,.0f}). Requiere aprobación expresa de Administración antes del cierre."
            )
        return {
            'ot': ot,
            'trabajo_realizado': (kwargs.get('trabajo_realizado') or ot.trabajo_realizado or 'Trabajo ejecutado y verificado').strip(),
        }

    def ejecutar_transaccion(self, usuario, datos_validados: dict, **kwargs):
        ot: OrdenTrabajo = datos_validados['ot']
        estado_previo = ot.get_estado_display()
        EstadoOrdenTrabajoState.transicionar(ot, 'CERRADA')
        ot.trabajo_realizado = datos_validados['trabajo_realizado']
        ot.cerrada_por = usuario
        ot.fecha_cierre = timezone.now()
        ot.save()

        equipo = ot.equipo
        # Si fue mantención preventiva, reinicia el contador de la pauta desde la lectura actual
        if ot.tipo == 'PREVENTIVA' and hasattr(equipo, 'pauta_preventiva'):
            pauta = equipo.pauta_preventiva
            pauta.lectura_ultima_mantencion = equipo.lectura_actual
            pauta.save(update_fields=['lectura_ultima_mantencion'])
            AlertaOperativa.objects.filter(equipo=equipo, tipo='PREVENTIVO', resuelta=False).update(
                resuelta=True, resuelta_en=timezone.now()
            )

        AlertaOperativa.objects.filter(equipo=equipo, tipo='FALLA', resuelta=False).update(
            resuelta=True, resuelta_en=timezone.now()
        )

        # Verifica documentación HSEQ antes de devolver el equipo a operación o disponibilidad
        doc_ok, _ = equipo.documentacion_al_dia()
        if not doc_ok:
            EstadoEquipoState.transicionar(equipo, 'BLOQUEADO_DOC')
            FlotaService.evaluar_bloqueo_documental(equipo)
        else:
            tiene_asig = AsignacionEquipo.objects.filter(equipo=equipo, estado='ACTIVA').exists()
            EstadoEquipoState.transicionar(equipo, 'EN_OPERACION' if tiene_asig else 'DISPONIBLE')

        valor_nuevo = f"Cerrada | Costo total: ${ot.costo_total_real():,.0f} | Equipo: {equipo.get_estado_display()}"
        return ot, estado_previo, valor_nuevo, ot.id

    def post_ejecucion(self, resultado, **kwargs):
        # Dispara Evento 6 (OT cerrada)
        EventoSistemaSubject.notificar('OT_CERRADA', {'ot': resultado})


def verificar_jornadas_sin_reporte_corte() -> int:
    # Detecta equipos activos en terreno que no registraron reporte diario en la fecha actual (RQ-18 / EV3)
    hoy = timezone.localdate()
    equipos_operando = Equipo.objects.filter(
        activo=True,
        estado__in=['ASIGNADO', 'EN_OPERACION'],
        contrato_actual__isnull=False,
    )
    detectados = 0
    for eq in equipos_operando:
        tiene_reporte = ReporteEntrega.objects.filter(equipo=eq, fecha_jornada=hoy).exists()
        if not tiene_reporte:
            if not AlertaOperativa.objects.filter(
                equipo=eq, tipo='SIN_REPORTE', resuelta=False, creada_en__date=hoy
            ).exists():
                AlertaOperativa.objects.create(
                    equipo=eq,
                    tipo='SIN_REPORTE',
                    titulo=f"Jornada sin reporte diario: {eq.codigo_interno} ({hoy:%d-%m-%Y})",
                    detalle=f"No se recibió reporte de entrega antes de la hora de corte en contrato {eq.contrato_actual.codigo}.",
                )
                NotificacionService.evento_3_sin_reporte(eq, hoy)
                detectados += 1
    return detectados


def generar_excel_ots_costos() -> bytes:
    # Construye un archivo Excel (.xlsx) en memoria con el desglose financiero T1-T5 de todas las OTs
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "OTs y Costos EMSE"

    headers = [
        "N° OT", "Equipo", "Patente", "Contrato", "Tipo", "Estado",
        "Costo Estimado (CLP)", "Costo Directo T1-T4", "Gastos Generales T5",
        "Costo Total Real (CLP)", "Desviación %", "Sobrecosto Aprobado", "Fecha Apertura"
    ]
    ws.append(headers)
    header_fill = PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True)
    for cell in ws[1]:
        cell.fill = header_fill
        cell.font = header_font

    for ot in OrdenTrabajo.objects.select_related('equipo', 'contrato_imputado').all():
        ws.append([
            ot.numero,
            ot.equipo.codigo_interno,
            ot.equipo.patente,
            ot.contrato_imputado.codigo if ot.contrato_imputado else "Sin contrato (En bodega)",
            ot.get_tipo_display(),
            ot.get_estado_display(),
            float(ot.costo_estimado),
            float(ot.costo_directo_t1_t4()),
            float(ot.costo_t5_gastos_generales()),
            float(ot.costo_total_real()),
            float(ot.porcentaje_desviacion()),
            "Sí" if ot.sobrecosto_aprobado else "No",
            ot.fecha_apertura.strftime("%d-%m-%Y %H:%M"),
        ])

    buffer = BytesIO()
    wb.save(buffer)
    return buffer.getvalue()