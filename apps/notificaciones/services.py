# ==============================================================================
# ARCHIVO: apps/notificaciones/services.py
# PROPÓSITO: Servicio centralizado que construye, guarda en el Buzón Visual y
# envía los 8 eventos de notificación + correos manuales entre áreas de EMSE S.A.,
# respetando aislamiento por contrato (RN-01) y confidencialidad de costos (RN-05).
# ==============================================================================
from django.conf import settings
from django.core.mail import send_mail
from apps.core.models import CorreoSimulado
from apps.core.patterns import SistemaObserver
from apps.cuentas.models import Usuario


class NotificacionService:
    @staticmethod
    def _correos_por_roles(roles: list[str], contrato=None) -> list[str]:
        # Obtiene correos activos de usuarios según los roles destinatarios;
        # si incluye 'operador', filtra únicamente operadores asignados a ese contrato.
        qs = Usuario.objects.filter(
            is_active=True,
            correo_institucional_activo=True,
            rol__in=roles,
        ).exclude(email='')
        if contrato is not None and 'operador' in roles:
            ops = qs.filter(rol='operador', contratos=contrato)
            otros = qs.exclude(rol='operador')
            qs = (ops | otros).distinct()
        return list(qs.values_list('email', flat=True).distinct())

    @classmethod
    def _registrar_y_enviar(
        cls,
        evento: str,
        destinatarios: list[str],
        rol_destinatario: str,
        asunto: str,
        cuerpo_texto: str,
        enlace_accion: str = '',
        contiene_costos: bool = False,
    ):
        if not destinatarios:
            return

        # Construye la plantilla HTML corporativa, guarda copia verificable en CorreoSimulado
        # y despacha el correo mediante el backend SMTP/console configurado en settings.py.
        destinatarios_str = ', '.join(destinatarios)
        url_completa = f"{settings.SITE_URL.rstrip('/')}{enlace_accion}" if enlace_accion else settings.SITE_URL
        cuerpo_html = (
            f"<div style='font-family:Segoe UI,Arial,sans-serif;border-left:4px solid #D97706;padding:12px 16px;'>"
            f"<h3 style='margin:0 0 8px 0;color:#0F172A;'>{asunto}</h3>"
            f"<p style='white-space:pre-line;color:#334155;'>{cuerpo_texto}</p>"
            f"<p style='margin-top:12px;'><a href='{url_completa}' "
            f"style='background:#0F172A;color:#fff;padding:8px 14px;text-decoration:none;border-radius:4px;'>"
            f"Abrir en SIGMA EMSE</a></p>"
            f"<small style='color:#64748B;'>Sistema Integrado de Gestión de Maquinaria y Activos - EMSE S.A.</small>"
            f"</div>"
        )

        CorreoSimulado.objects.create(
            evento=evento,
            destinatarios=destinatarios_str,
            rol_destinatario=rol_destinatario,
            asunto=asunto,
            cuerpo_texto=cuerpo_texto,
            cuerpo_html=cuerpo_html,
            enlace_accion=enlace_accion,
            contiene_costos=contiene_costos,
        )

        try:
            send_mail(
                subject=asunto,
                message=f"{cuerpo_texto}\n\nEnlace directo: {url_completa}",
                from_email=settings.DEFAULT_FROM_EMAIL,
                recipient_list=destinatarios,
                html_message=cuerpo_html,
                fail_silently=True,
            )
        except Exception:
            pass

    @classmethod
    def enviar_correo_manual(
        cls,
        remitente,
        destinatarios_usuarios,
        asunto: str,
        mensaje: str,
        contiene_costos: bool = False,
    ) -> list[str]:
        destinatarios = sorted({
            u.email.strip().lower()
            for u in destinatarios_usuarios
            if u.email and u.correo_institucional_activo and u.is_active
        })
        if not destinatarios:
            return []

        roles_dest = sorted({u.get_rol_display() for u in destinatarios_usuarios})
        remitente_correo = remitente.email or f"{remitente.username}@emse.cl"
        asunto_completo = f"[SIGMA EMSE] {asunto.strip()}"
        cuerpo_completo = (
            f"De: {remitente.nombre_completo} ({remitente.get_rol_display()} · {remitente_correo})\n"
            f"{'─' * 45}\n"
            f"{mensaje.strip()}"
        )

        cls._registrar_y_enviar(
            evento='EV0_CORREO_MANUAL',
            destinatarios=destinatarios,
            rol_destinatario=' / '.join(roles_dest),
            asunto=asunto_completo,
            cuerpo_texto=cuerpo_completo,
            enlace_accion='',
            contiene_costos=contiene_costos,
        )
        return destinatarios

    @classmethod
    def evento_1_umbral_preventivo(cls, equipo, pauta):
        # EVENTO 1: Avisa a Mantenimiento y Administración cuando un equipo alcanza su umbral preventivo
        destinatarios = cls._correos_por_roles(['mantenimiento', 'administracion'])
        asunto = f"[SIGMA EMSE] Alerta Preventiva: Equipo {equipo.codigo_interno} ({equipo.patente})"
        cuerpo = (
            f"El equipo {equipo.codigo_interno} - {equipo.marca} {equipo.modelo} (Patente {equipo.patente}) "
            f"ha alcanzado su umbral de aviso preventivo.\n"
            f"• Lectura actual: {equipo.lectura_actual} {equipo.unidad_uso}\n"
            f"• Umbral configurado: {pauta.umbral_aviso} {equipo.unidad_uso}\n"
            f"• Próxima mantención objetivo: {pauta.proxima_lectura_objetivo} {equipo.unidad_uso}\n"
            f"• Contrato actual: {equipo.contrato_actual or 'Sin asignar'}\n"
            f"Por favor programe la Orden de Trabajo Preventiva correspondiente."
        )
        cls._registrar_y_enviar(
            evento='EV1_UMBRAL_PREVENTIVO',
            destinatarios=destinatarios,
            rol_destinatario='Mantenimiento / Administración',
            asunto=asunto,
            cuerpo_texto=cuerpo,
            enlace_accion=f"/flota/equipos/{equipo.id}/",
            contiene_costos=False,
        )

    @classmethod
    def evento_2_reporte_falla(cls, reporte, ot):
        # EVENTO 2: Avisa a Mantenimiento, HSEQ y Administración al reportarse falla en terreno
        destinatarios = cls._correos_por_roles(['mantenimiento', 'hseq', 'administracion'])
        asunto = f"[SIGMA EMSE] Falla Reportada en Terreno - {ot.numero} ({reporte.equipo.codigo_interno})"
        cuerpo = (
            f"El operador {reporte.operador.nombre_completo} reportó una anomalía operativa al cierre de jornada.\n"
            f"• Equipo: {reporte.equipo.codigo_interno} ({reporte.equipo.patente})\n"
            f"• Contrato: {reporte.contrato}\n"
            f"• Orden de Trabajo generada: {ot.numero} (Estado equipo: En mantención)\n"
            f"• Descripción de falla: {reporte.observaciones}"
        )
        cls._registrar_y_enviar(
            evento='EV2_REPORTE_FALLA',
            destinatarios=destinatarios,
            rol_destinatario='Mantenimiento / HSEQ / Administración',
            asunto=asunto,
            cuerpo_texto=cuerpo,
            enlace_accion=f"/operaciones/ot/{ot.id}/",
            contiene_costos=False,
        )

    @classmethod
    def evento_3_sin_reporte(cls, equipo, fecha_jornada):
        # EVENTO 3: Avisa a Operador, Mantenimiento y Administración si no hubo reporte al cierre de jornada
        destinatarios = cls._correos_por_roles(['operador', 'mantenimiento', 'administracion'], contrato=equipo.contrato_actual)
        asunto = f"[SIGMA EMSE] Jornada sin Reporte de Entrega - {equipo.codigo_interno} ({fecha_jornada:%d-%m-%Y})"
        cuerpo = (
            f"Se ha cumplido la hora de corte operativa sin registrar el reporte diario de entrega.\n"
            f"• Equipo asignado: {equipo.codigo_interno} ({equipo.patente})\n"
            f"• Contrato: {equipo.contrato_actual or 'No definido'}\n"
            f"• Fecha de jornada: {fecha_jornada:%d-%m-%Y}\n"
            f"Regularice el ingreso de lectura y estado del equipo a la brevedad."
        )
        cls._registrar_y_enviar(
            evento='EV3_SIN_REPORTE',
            destinatarios=destinatarios,
            rol_destinatario='Operador / Mantenimiento / Administración',
            asunto=asunto,
            cuerpo_texto=cuerpo,
            enlace_accion="/operaciones/reporte/nuevo/",
            contiene_costos=False,
        )

    @classmethod
    def evento_4_asignacion(cls, asignacion, tipo_movimiento: str = 'Nueva asignación'):
        # EVENTO 4: Notifica nuevas asignaciones o suspensiones de equipos a contratos
        destinatarios = cls._correos_por_roles(['operador', 'mantenimiento', 'administracion'], contrato=asignacion.contrato)
        asunto = f"[SIGMA EMSE] {tipo_movimiento}: {asignacion.equipo.codigo_interno} -> {asignacion.contrato.codigo}"
        cuerpo = (
            f"Se ha registrado un movimiento de asignación operativa en flota:\n"
            f"• Movimiento: {tipo_movimiento}\n"
            f"• Equipo: {asignacion.equipo.codigo_interno} ({asignacion.equipo.patente})\n"
            f"• Contrato destino: {asignacion.contrato.codigo} - {asignacion.contrato.nombre}\n"
            f"• Vigencia: {asignacion.fecha_inicio:%d-%m-%Y} al {asignacion.fecha_fin:%d-%m-%Y}\n"
            f"• Estado asignación: {asignacion.get_estado_display()}"
        )
        cls._registrar_y_enviar(
            evento='EV4_ASIGNACION',
            destinatarios=destinatarios,
            rol_destinatario='Operador / Mantenimiento / Administración',
            asunto=asunto,
            cuerpo_texto=cuerpo,
            enlace_accion=f"/flota/equipos/{asignacion.equipo.id}/",
            contiene_costos=False,
        )

    @classmethod
    def evento_5_sobrecosto_ot(cls, ot, costo_real, porcentaje_exceso):
        # EVENTO 5: Alerta sobrecosto >15% (RN-05: restringido estrictamente a Administración y Mantenimiento)
        destinatarios = cls._correos_por_roles(['administracion', 'mantenimiento'])
        asunto = f"[SIGMA EMSE] Alerta Sobrecosto (+{porcentaje_exceso:.1f}%) en {ot.numero}"
        cuerpo = (
            f"La Orden de Trabajo {ot.numero} del equipo {ot.equipo.codigo_interno} superó el umbral del 15% sobre lo estimado.\n"
            f"• Costo estimado: ${ot.costo_estimado:,.0f} CLP\n"
            f"• Costo real acumulado: ${costo_real:,.0f} CLP\n"
            f"• Desviación: +{porcentaje_exceso:.1f}%\n"
            f"Requiere aprobación expresa de Administración antes de proceder al cierre."
        )
        cls._registrar_y_enviar(
            evento='EV5_SOBRECOSTO_OT',
            destinatarios=destinatarios,
            rol_destinatario='Administración / Mantenimiento (Confidencial)',
            asunto=asunto,
            cuerpo_texto=cuerpo,
            enlace_accion=f"/operaciones/ot/{ot.id}/",
            contiene_costos=True,
        )

    @classmethod
    def evento_6_ot_cerrada(cls, ot):
        # EVENTO 6A: Notifica cierre de OT con costo final imputado solo a Mantenimiento y Administración (RN-05)
        dest_financieros = cls._correos_por_roles(['mantenimiento', 'administracion'])
        costo = ot.costo_total_real() or 0
        asunto = f"[SIGMA EMSE] OT Cerrada: {ot.numero} - Equipo {ot.equipo.codigo_interno} ({ot.equipo.get_estado_display()})"
        cuerpo_financiero = (
            f"La Orden de Trabajo {ot.numero} ha sido cerrada satisfactoriamente.\n"
            f"• Equipo: {ot.equipo.codigo_interno} ({ot.equipo.patente})\n"
            f"• Contrato imputado: {ot.contrato_imputado or 'Sin contrato (Bodega)'}\n"
            f"• Estado actual del equipo: {ot.equipo.get_estado_display()}\n"
            f"• Costo total imputado: ${costo:,.0f} CLP"
        )
        cls._registrar_y_enviar(
            evento='EV6_OT_CERRADA',
            destinatarios=dest_financieros,
            rol_destinatario='Mantenimiento / Administración',
            asunto=asunto,
            cuerpo_texto=cuerpo_financiero,
            enlace_accion=f"/operaciones/ot/{ot.id}/",
            contiene_costos=True,
        )

        # EVENTO 6B: Notifica a Bodega el cierre operativo de la OT para regularización de inventario,
        # omitiendo estrictamente montos financieros y costos imputados (RN-05).
        dest_bodega = cls._correos_por_roles(['bodega'])
        cuerpo_bodega = (
            f"La Orden de Trabajo {ot.numero} ha sido cerrada en taller.\n"
            f"• Equipo: {ot.equipo.codigo_interno} ({ot.equipo.patente})\n"
            f"• Contrato asociado: {ot.contrato_imputado or 'Sin contrato (Bodega)'}\n"
            f"• Estado operativo del equipo: {ot.equipo.get_estado_display()}\n"
            f"• Acción requerida: Cerrar despachos y regularizar stock de repuestos/insumos asociados a la OT."
        )
        cls._registrar_y_enviar(
            evento='EV6_OT_CERRADA',
            destinatarios=dest_bodega,
            rol_destinatario='Bodega (Control de Inventario)',
            asunto=f"[SIGMA EMSE] Cierre Operativo de OT para Inventario: {ot.numero}",
            cuerpo_texto=cuerpo_bodega,
            enlace_accion=f"/operaciones/ot/{ot.id}/",
            contiene_costos=False,
        )

    @classmethod
    def evento_7_documento_hseq(cls, documento, motivo_estado: str):
        # EVENTO 7: Avisa ante documentos observados, rechazados, por vencer (30 días) o vencidos
        destinatarios = cls._correos_por_roles(
            ['hseq', 'administracion', 'mantenimiento', 'operador'],
            contrato=documento.equipo.contrato_actual,
        )
        asunto = f"[SIGMA EMSE] Alerta Documental HSEQ ({motivo_estado}): {documento.equipo.codigo_interno}"
        cuerpo = (
            f"Novedad crítica en carpeta documental HSEQ del equipo {documento.equipo.codigo_interno} ({documento.equipo.patente}):\n"
            f"• Documento: {documento.tipo_documento.nombre} (Folio: {documento.numero_folio})\n"
            f"• Situación: {motivo_estado}\n"
            f"• Fecha vencimiento: {documento.fecha_vencimiento:%d-%m-%Y}\n"
            f"• Estado operativo del equipo: {documento.equipo.get_estado_display()}\n"
            f"• Observación HSEQ: {documento.motivo_revision or 'Revisar en carpeta digital.'}"
        )
        cls._registrar_y_enviar(
            evento='EV7_DOCUMENTO_HSEQ',
            destinatarios=destinatarios,
            rol_destinatario='HSEQ / Administración / Mantenimiento / Operador',
            asunto=asunto,
            cuerpo_texto=cuerpo,
            enlace_accion=f"/flota/equipos/{documento.equipo.id}/",
            contiene_costos=False,
        )

    @classmethod
    def evento_8_seguridad_cuenta(cls, usuario, tipo_evento: str, detalle: str = ''):
        # EVENTO 8: Notifica al titular de la cuenta ante recuperación o cambio de contraseña
        destinatarios = [usuario.email] if usuario.email else ['admin@emse.cl']
        asunto = f"[SIGMA EMSE] Seguridad de Cuenta: {tipo_evento}"
        cuerpo = (
            f"Hola {usuario.nombre_completo},\n"
            f"Se registró el siguiente evento de seguridad asociado a tu cuenta ({usuario.username}):\n"
            f"• Evento: {tipo_evento}\n"
            f"• Detalle: {detalle}\n"
            f"Si no reconoces esta actividad, contacta de inmediato a Administración EMSE."
        )
        cls._registrar_y_enviar(
            evento='EV8_SEGURIDAD_CUENTA',
            destinatarios=destinatarios,
            rol_destinatario=f"Titular ({usuario.username})",
            asunto=asunto,
            cuerpo_texto=cuerpo,
            enlace_accion="/cuentas/perfil/",
            contiene_costos=False,
        )


class NotificacionObserver(SistemaObserver):
    # Implementación concreta del Patrón Observer: traduce cada evento publicado a su correo respectivo
    def actualizar(self, evento: str, payload: dict):
        if evento == 'UMBRAL_PREVENTIVO':
            NotificacionService.evento_1_umbral_preventivo(payload['equipo'], payload['pauta'])
        elif evento == 'REPORTE_FALLA':
            NotificacionService.evento_2_reporte_falla(payload['reporte'], payload['ot'])
        elif evento == 'ASIGNACION_MOVIMIENTO':
            NotificacionService.evento_4_asignacion(payload['asignacion'], payload.get('tipo', 'Actualización'))
        elif evento == 'SOBRECOSTO_OT':
            NotificacionService.evento_5_sobrecosto_ot(payload['ot'], payload['costo_real'], payload['porcentaje'])
        elif evento == 'OT_CERRADA':
            NotificacionService.evento_6_ot_cerrada(payload['ot'])
        elif evento == 'DOCUMENTO_HSEQ':
            NotificacionService.evento_7_documento_hseq(payload['documento'], payload['motivo'])