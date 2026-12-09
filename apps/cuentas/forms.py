# ==============================================================================
# ARCHIVO: apps/cuentas/forms.py
# PROPÓSITO: Formularios validados para autenticación, creación/edición de
# usuarios RBAC, creador de correos institucionales (@emse.cl) y contraseñas.
# ==============================================================================
import unicodedata
from django import forms
from django.contrib.auth.forms import AuthenticationForm, PasswordChangeForm
from apps.core.validators import validar_rut_chileno, validar_texto_seguro
from apps.cuentas.models import Usuario
from apps.flota.models import Contrato


def normalizar_alias_correo(texto: str) -> str:
    texto = unicodedata.normalize('NFKD', texto.strip().lower()).encode('ascii', 'ignore').decode('ascii')
    return ''.join(c for c in texto if c.isalnum() or c in '._-')


class LoginForm(AuthenticationForm):
    # Formulario de inicio de sesión con estilos Bootstrap
    username = forms.CharField(
        label='Usuario',
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'Ej. admin o operador.bio',
            'autofocus': True,
        }),
    )
    password = forms.CharField(
        label='Contraseña',
        widget=forms.PasswordInput(attrs={
            'class': 'form-control',
            'placeholder': '••••••••••••',
        }),
    )


class UsuarioCrearForm(forms.ModelForm):
    # Formulario de alta de usuarios: valida contraseñas coincidentes, RUT y contrato para operadores
    password = forms.CharField(
        label='Contraseña inicial',
        min_length=8,
        widget=forms.PasswordInput(attrs={'class': 'form-control', 'placeholder': 'Mínimo 8 caracteres'}),
    )
    confirmar_password = forms.CharField(
        label='Confirmar contraseña',
        widget=forms.PasswordInput(attrs={'class': 'form-control', 'placeholder': 'Repita la contraseña'}),
    )
    contratos = forms.ModelMultipleChoiceField(
        queryset=Contrato.objects.filter(activo=True),
        required=False,
        label='Contratos asignados',
        widget=forms.CheckboxSelectMultiple(),
    )

    class Meta:
        model = Usuario
        fields = [
            'username', 'first_name', 'last_name', 'rut', 'email',
            'correo_institucional_activo', 'telefono', 'rol', 'contratos', 'is_active',
        ]
        widgets = {
            'username': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'ej. j.perez'}),
            'first_name': forms.TextInput(attrs={'class': 'form-control'}),
            'last_name': forms.TextInput(attrs={'class': 'form-control'}),
            'rut': forms.TextInput(attrs={'class': 'form-control', 'placeholder': '18.456.789-K'}),
            'email': forms.EmailInput(attrs={'class': 'form-control', 'placeholder': 'usuario@emse.cl'}),
            'correo_institucional_activo': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'telefono': forms.TextInput(attrs={'class': 'form-control', 'placeholder': '+56 9 1234 5678'}),
            'rol': forms.Select(attrs={'class': 'form-select'}),
            'is_active': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }

    def clean_rut(self):
        return validar_rut_chileno(self.cleaned_data.get('rut', ''))

    def clean_first_name(self):
        return validar_texto_seguro(self.cleaned_data.get('first_name', ''), 'nombre')

    def clean_last_name(self):
        return validar_texto_seguro(self.cleaned_data.get('last_name', ''), 'apellido')

    def clean_email(self):
        email = (self.cleaned_data.get('email') or '').strip().lower()
        if email:
            if not email.endswith('@emse.cl'):
                raise forms.ValidationError('El correo institucional debe pertenecer al dominio @emse.cl.')
            if Usuario.objects.filter(email__iexact=email).exists():
                raise forms.ValidationError('Este correo institucional ya se encuentra asignado a otro usuario.')
        return email

    def clean(self):
        cleaned_data = super().clean()
        p1 = cleaned_data.get('password')
        p2 = cleaned_data.get('confirmar_password')
        if p1 and p2 and p1 != p2:
            self.add_error('confirmar_password', 'Las contraseñas ingresadas no coinciden.')
        rol = cleaned_data.get('rol')
        contratos = cleaned_data.get('contratos')
        # RN-01: Exige asignar al menos un contrato si el rol seleccionado es Operador
        if rol == 'operador' and not contratos:
            self.add_error('contratos', 'Un operador debe tener al menos un contrato asignado (RN-01).')
        return cleaned_data


class UsuarioEditarForm(forms.ModelForm):
    # Formulario de edición de perfil, rol y contratos asignados
    contratos = forms.ModelMultipleChoiceField(
        queryset=Contrato.objects.filter(activo=True),
        required=False,
        label='Contratos asignados',
        widget=forms.CheckboxSelectMultiple(),
    )

    class Meta:
        model = Usuario
        fields = [
            'first_name', 'last_name', 'rut', 'email',
            'correo_institucional_activo', 'telefono', 'rol', 'contratos', 'is_active',
        ]
        widgets = {
            'first_name': forms.TextInput(attrs={'class': 'form-control'}),
            'last_name': forms.TextInput(attrs={'class': 'form-control'}),
            'rut': forms.TextInput(attrs={'class': 'form-control'}),
            'email': forms.EmailInput(attrs={'class': 'form-control'}),
            'correo_institucional_activo': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'telefono': forms.TextInput(attrs={'class': 'form-control'}),
            'rol': forms.Select(attrs={'class': 'form-select'}),
            'is_active': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }

    def clean_rut(self):
        return validar_rut_chileno(self.cleaned_data.get('rut', ''))

    def clean_email(self):
        email = (self.cleaned_data.get('email') or '').strip().lower()
        if email:
            if not email.endswith('@emse.cl'):
                raise forms.ValidationError('El correo institucional debe pertenecer al dominio @emse.cl.')
            if Usuario.objects.filter(email__iexact=email).exclude(pk=self.instance.pk).exists():
                raise forms.ValidationError('Este correo institucional ya está en uso por otro usuario.')
        return email

    def clean(self):
        cleaned_data = super().clean()
        if cleaned_data.get('rol') == 'operador' and not cleaned_data.get('contratos'):
            self.add_error('contratos', 'Un operador debe mantener al menos un contrato asignado (RN-01).')
        return cleaned_data


class CorreoInstitucionalForm(forms.Form):
    # Creador y administrador de casillas institucionales @emse.cl (solo Administración)
    usuario = forms.ModelChoiceField(
        queryset=Usuario.objects.filter(is_active=True),
        label='Colaborador / Usuario del sistema',
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    alias_correo = forms.CharField(
        label='Alias de correo institucional (sin @emse.cl)',
        max_length=60,
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'ej. j.carrasco'}),
    )
    correo_institucional_activo = forms.BooleanField(
        label='Habilitar recepción de notificaciones y alertas en esta casilla',
        initial=True,
        required=False,
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input'}),
    )
    enviar_bienvenida = forms.BooleanField(
        label='Enviar correo de confirmación y credenciales de acceso',
        initial=True,
        required=False,
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input'}),
    )

    def clean_alias_correo(self):
        raw = self.cleaned_data.get('alias_correo', '')
        if '@' in raw:
            raw = raw.split('@', 1)[0]
        alias = normalizar_alias_correo(raw)
        if len(alias) < 3:
            raise forms.ValidationError('El alias institucional debe tener al menos 3 caracteres válidos.')
        return alias

    def clean(self):
        cleaned_data = super().clean()
        usuario = cleaned_data.get('usuario')
        alias = cleaned_data.get('alias_correo')
        if usuario and alias:
            correo_final = f"{alias}@emse.cl"
            if Usuario.objects.filter(email__iexact=correo_final).exclude(pk=usuario.pk).exists():
                self.add_error('alias_correo', f"La casilla '{correo_final}' ya pertenece a otro colaborador.")
            cleaned_data['correo_generado'] = correo_final
        return cleaned_data


class CambiarPasswordForm(PasswordChangeForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs['class'] = 'form-control'


class RecuperarPasswordForm(forms.Form):
    identificador = forms.CharField(
        label='Correo institucional o nombre de usuario',
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'Ej. r.sepulveda@emse.cl o operador.bio',
        }),
    )