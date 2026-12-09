# ==============================================================================
# ARCHIVO: apps/cuentas/views.py
# PROPÓSITO: Controladores de acceso (login/logout auditados), recuperación y
# cambio de contraseña (Evento 8), administración de usuarios (solo Admin) y
# creador/gestor de correos institucionales @emse.cl con control de permisos.
# ==============================================================================
import json
from django.contrib import messages
from django.contrib.auth import login, logout, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.shortcuts import render, redirect, get_object_or_404

from apps.core.middleware import get_current_ip
from apps.core.models import AuditoriaLog
from apps.cuentas.decorators import rol_requerido
from apps.cuentas.forms import (
    LoginForm,
    UsuarioCrearForm,
    UsuarioEditarForm,
    CorreoInstitucionalForm,
    CambiarPasswordForm,
    RecuperarPasswordForm,
    normalizar_alias_correo,
)
from apps.cuentas.models import Usuario
from apps.notificaciones.services import NotificacionService


def login_view(request):
    if request.user.is_authenticated:
        return redirect('core:inicio')

    form = LoginForm(request, data=request.POST or None)
    if request.method == 'POST' and form.is_valid():
        user = form.get_user()
        login(request, user)
        AuditoriaLog.objects.create(
            usuario=user,
            nombre_usuario=user.username,
            ip_origen=get_current_ip(),
            entidad='Usuario',
            entidad_id=str(user.id),
            accion='INICIO_SESION',
            valor_previo='-',
            valor_nuevo=f"Rol: {user.get_rol_display()}",
        )
        messages.success(request, f"Bienvenido/a a SIGMA EMSE, {user.nombre_completo}.")
        next_url = request.GET.get('next')
        if next_url and next_url.startswith('/'):
            return redirect(next_url)
        return redirect('core:inicio')

    return render(request, 'cuentas/login.html', {'form': form})


@login_required
def logout_view(request):
    user = request.user
    AuditoriaLog.objects.create(
        usuario=user,
        nombre_usuario=user.username,
        ip_origen=get_current_ip(),
        entidad='Usuario',
        entidad_id=str(user.id),
        accion='CIERRE_SESION',
        valor_previo='Sesión activa',
        valor_nuevo='Sesión finalizada',
    )
    logout(request)
    messages.info(request, "Su sesión se ha cerrado correctamente.")
    return redirect('cuentas:login')


def recuperar_password_view(request):
    form = RecuperarPasswordForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        identificador = form.cleaned_data['identificador'].strip()
        usuario = Usuario.objects.filter(
            Q(username__iexact=identificador) | Q(email__iexact=identificador),
            is_active=True,
        ).first()
        if usuario:
            NotificacionService.evento_8_seguridad_cuenta(
                usuario=usuario,
                tipo_evento='Solicitud de recuperación de contraseña',
                detalle='Se generó un enlace temporal de restablecimiento (válido por 30 minutos).',
            )
            AuditoriaLog.objects.create(
                usuario=usuario,
                nombre_usuario=usuario.username,
                ip_origen=get_current_ip(),
                entidad='Usuario',
                entidad_id=str(usuario.id),
                accion='SOLICITUD_RECUPERACION_CLAVE',
                valor_previo='-',
                valor_nuevo=f"Correo enviado a {usuario.email}",
            )
        messages.success(
            request,
            "Si el usuario o correo existe en SIGMA EMSE, se ha enviado un aviso de recuperación al Buzón de Correos."
        )
        return redirect('cuentas:login')

    return render(request, 'cuentas/recuperar_password.html', {'form': form})


@login_required
def perfil_view(request):
    form = CambiarPasswordForm(user=request.user, data=request.POST or None)
    if request.method == 'POST' and form.is_valid():
        user = form.save()
        update_session_auth_hash(request, user)
        AuditoriaLog.objects.create(
            usuario=user,
            nombre_usuario=user.username,
            ip_origen=get_current_ip(),
            entidad='Usuario',
            entidad_id=str(user.id),
            accion='CAMBIO_CONTRASENA',
            valor_previo='********',
            valor_nuevo='Contraseña actualizada por el titular',
        )
        NotificacionService.evento_8_seguridad_cuenta(
            usuario=user,
            tipo_evento='Confirmación de cambio de contraseña',
            detalle='Su contraseña de acceso a SIGMA EMSE fue modificada exitosamente.',
        )
        messages.success(request, "Contraseña actualizada y notificación de seguridad enviada.")
        return redirect('cuentas:perfil')

    return render(request, 'cuentas/perfil.html', {'form': form})


def _queryset_usuarios_visibles(user_actual):
    # Oculta el superusuario master ante cualquier usuario que no sea superusuario
    qs = Usuario.objects.prefetch_related('contratos').all()
    if not user_actual.is_superuser:
        qs = qs.exclude(
            Q(is_superuser=True) | Q(username__iexact='master') | Q(first_name__iexact='master')
        )
    return qs


@login_required
@rol_requerido('administracion')
def lista_usuarios_view(request):
    usuarios = _queryset_usuarios_visibles(request.user)
    return render(request, 'cuentas/usuarios_lista.html', {'usuarios': usuarios})


@login_required
@rol_requerido('administracion')
def crear_usuario_view(request):
    form = UsuarioCrearForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        usuario = form.save(commit=False)
        usuario.set_password(form.cleaned_data['password'])
        usuario.is_staff = usuario.is_superuser
        usuario.save()
        form.save_m2m()

        AuditoriaLog.objects.create(
            usuario=request.user,
            nombre_usuario=request.user.username,
            ip_origen=get_current_ip(),
            entidad='Usuario',
            entidad_id=str(usuario.id),
            accion='CREAR_USUARIO',
            valor_previo='-',
            valor_nuevo=f"{usuario.username} | RUT: {usuario.rut} | Rol: {usuario.get_rol_display()}",
        )
        messages.success(request, f"Usuario '{usuario.nombre_completo}' creado correctamente.")
        return redirect('cuentas:lista_usuarios')

    return render(request, 'cuentas/usuario_form.html', {
        'form': form,
        'titulo': 'Registrar Nuevo Usuario SIGMA EMSE',
        'es_edicion': False,
    })


@login_required
@rol_requerido('administracion')
def editar_usuario_view(request, pk):
    usuario = get_object_or_404(_queryset_usuarios_visibles(request.user), pk=pk)
    estado_previo = f"Rol: {usuario.get_rol_display()} | Activo: {usuario.is_active}"
    form = UsuarioEditarForm(request.POST or None, instance=usuario)
    if request.method == 'POST' and form.is_valid():
        usuario = form.save(commit=False)
        usuario.is_staff = usuario.is_superuser
        usuario.save()
        form.save_m2m()

        estado_nuevo = f"Rol: {usuario.get_rol_display()} | Activo: {usuario.is_active}"
        AuditoriaLog.objects.create(
            usuario=request.user,
            nombre_usuario=request.user.username,
            ip_origen=get_current_ip(),
            entidad='Usuario',
            entidad_id=str(usuario.id),
            accion='EDITAR_USUARIO',
            valor_previo=estado_previo,
            valor_nuevo=estado_nuevo,
        )
        messages.success(request, f"Datos de '{usuario.nombre_completo}' actualizados.")
        return redirect('cuentas:lista_usuarios')

    return render(request, 'cuentas/usuario_form.html', {
        'form': form,
        'titulo': f"Editar Usuario: {usuario.nombre_completo}",
        'es_edicion': True,
        'usuario_obj': usuario,
    })


@login_required
@rol_requerido('administracion')
def crear_correo_institucional_view(request):
    # Control estricto de permisos: solo Administración o Superusuario puede gestionar casillas @emse.cl
    if not request.user.puede_gestionar_correos:
        raise PermissionDenied("No tiene permisos para crear o administrar correos institucionales.")

    usuarios_visibles = _queryset_usuarios_visibles(request.user).filter(is_active=True)
    initial = {}
    usuario_id = request.GET.get('usuario')
    if usuario_id:
        u_pre = usuarios_visibles.filter(pk=usuario_id).first()
        if u_pre:
            initial['usuario'] = u_pre
            initial['correo_institucional_activo'] = u_pre.correo_institucional_activo
            if u_pre.email and '@' in u_pre.email:
                initial['alias_correo'] = u_pre.email.split('@', 1)[0]
            else:
                base_alias = f"{u_pre.first_name[:1]}.{u_pre.last_name}" if u_pre.first_name and u_pre.last_name else u_pre.username
                initial['alias_correo'] = normalizar_alias_correo(base_alias)

    form = CorreoInstitucionalForm(request.POST or None, initial=initial)
    form.fields['usuario'].queryset = usuarios_visibles

    if request.method == 'POST' and form.is_valid():
        usuario_dest = form.cleaned_data['usuario']
        correo_nuevo = form.cleaned_data['correo_generado']
        activo = form.cleaned_data['correo_institucional_activo']
        correo_previo = usuario_dest.email or 'Sin correo institucional'

        usuario_dest.email = correo_nuevo
        usuario_dest.correo_institucional_activo = activo
        usuario_dest.save(update_fields=['email', 'correo_institucional_activo'])

        AuditoriaLog.objects.create(
            usuario=request.user,
            nombre_usuario=request.user.username,
            ip_origen=get_current_ip(),
            entidad='Usuario',
            entidad_id=str(usuario_dest.id),
            accion='GESTIONAR_CORREO_INSTITUCIONAL',
            valor_previo=correo_previo,
            valor_nuevo=f"{correo_nuevo} (Habilitado: {'Sí' if activo else 'No'})",
        )

        if form.cleaned_data.get('enviar_bienvenida') and activo:
            NotificacionService.evento_8_seguridad_cuenta(
                usuario=usuario_dest,
                tipo_evento='Habilitación de Correo Institucional @emse.cl',
                detalle=f"Su casilla corporativa {correo_nuevo} ha sido configurada y habilitada por Administración.",
            )

        messages.success(
            request,
            f"Correo institucional '{correo_nuevo}' asignado a {usuario_dest.nombre_completo}."
        )
        return redirect('cuentas:lista_usuarios')

    sugerencias_map = {}
    for u in usuarios_visibles:
        if u.email and '@' in u.email:
            alias_sug = u.email.split('@', 1)[0]
        else:
            base = f"{u.first_name[:1]}.{u.last_name}" if u.first_name and u.last_name else u.username
            alias_sug = normalizar_alias_correo(base)
        sugerencias_map[str(u.id)] = {
            'alias': alias_sug,
            'activo': u.correo_institucional_activo,
        }

    return render(request, 'cuentas/correo_institucional_form.html', {
        'form': form,
        'usuarios': usuarios_visibles,
        'sugerencias_json': json.dumps(sugerencias_map),
    })