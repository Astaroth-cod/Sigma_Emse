# ==============================================================================
# ARCHIVO: apps/cuentas/views.py
# PROPÓSITO: Controladores de acceso (login/logout auditados), recuperación y
# cambio de contraseña (Evento 8) y administración de usuarios (solo Admin).
# ==============================================================================
from django.contrib import messages
from django.contrib.auth import login, logout, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.shortcuts import render, redirect, get_object_or_404

from apps.core.middleware import get_current_ip
from apps.core.models import AuditoriaLog
from apps.cuentas.decorators import rol_requerido
from apps.cuentas.forms import (
    LoginForm,
    UsuarioCrearForm,
    UsuarioEditarForm,
    CambiarPasswordForm,
    RecuperarPasswordForm,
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
        # Registra el inicio de sesión en la pista de auditoría inmutable (RN-02)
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
    # Registra el cierre de sesión antes de invalidar la sesión (RN-02)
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
            # Dispara el Evento 8 de seguridad de cuenta y registra auditoría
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
        # Mensaje neutro para no revelar si un correo existe o no (buena práctica de seguridad)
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
        # Mantiene la sesión activa tras cambiar la contraseña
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
        # Dispara el Evento 8 confirmando el cambio de clave al correo del usuario
        NotificacionService.evento_8_seguridad_cuenta(
            usuario=user,
            tipo_evento='Confirmación de cambio de contraseña',
            detalle='Su contraseña de acceso a SIGMA EMSE fue modificada exitosamente.',
        )
        messages.success(request, "Contraseña actualizada y notificación de seguridad enviada.")
        return redirect('cuentas:perfil')

    return render(request, 'cuentas/perfil.html', {'form': form})


def _queryset_usuarios_visibles(user_actual):
    # Oculta cuentas master / superusuario cuando consulta un usuario con rol administración normal
    qs = Usuario.objects.prefetch_related('contratos').all()
    if not user_actual.is_superuser:
        qs = qs.exclude(
            Q(is_superuser=True) | Q(username__iexact='master') | Q(rol__iexact='master')
        )
    return qs


@login_required
@rol_requerido('administracion')
def lista_usuarios_view(request):
    # Exclusivo para Administración (RN-01)
    usuarios = _queryset_usuarios_visibles(request.user)
    return render(request, 'cuentas/usuarios_lista.html', {'usuarios': usuarios})


@login_required
@rol_requerido('administracion')
def crear_usuario_view(request):
    form = UsuarioCrearForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        usuario = form.save(commit=False)
        usuario.set_password(form.cleaned_data['password'])  # Hashea la contraseña antes de guardar
        usuario.is_staff = (usuario.rol == 'administracion')
        usuario.save()
        form.save_m2m()  # Guarda la relación ManyToMany con los contratos asignados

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
        usuario.is_staff = (usuario.rol == 'administracion')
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