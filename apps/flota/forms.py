# ==============================================================================
# ARCHIVO: apps/flota/forms.py
# PROPÓSITO: Formularios validados para contratos, equipos (con patente chilena
# y pauta preventiva), carga/revisión de documentos HSEQ y asignaciones.
# ==============================================================================
from datetime import timedelta
from django import forms
from django.utils import timezone
from apps.core.validators import validar_patente_chilena, validar_fecha_chilena, validar_texto_seguro
from apps.flota.models import Contrato, Equipo, DocumentoEquipo, AsignacionEquipo


class ContratoForm(forms.ModelForm):
    equipo = forms.ModelChoiceField(
        queryset=Equipo.objects.filter(activo=True),
        required=False,
        empty_label='---------',
        label='Vehículo / Patente asociada (opcional)',
        widget=forms.Select(attrs={'class': 'form-select'}),
    )

    class Meta:
        model = Contrato
        fields = ['codigo', 'nombre', 'cliente', 'ubicacion', 'fecha_inicio', 'fecha_fin', 'activo']
        widgets = {
            'codigo': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Ej. KAN-2026'}),
            'nombre': forms.TextInput(attrs={'class': 'form-control'}),
            'cliente': forms.TextInput(attrs={'class': 'form-control'}),
            'ubicacion': forms.TextInput(attrs={'class': 'form-control'}),
            'fecha_inicio': forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
            'fecha_fin': forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
            'activo': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }

    def clean(self):
        cleaned_data = super().clean()
        inicio = cleaned_data.get('fecha_inicio')
        fin = cleaned_data.get('fecha_fin')
        if inicio and fin and fin < inicio:
            self.add_error('fecha_fin', "La fecha de término del contrato no puede ser anterior a la fecha de inicio.")
        return cleaned_data

class EquipoForm(forms.ModelForm):
    # Campos adicionales para configurar simultáneamente la pauta preventiva del equipo
    intervalo_preventivo = forms.DecimalField(
        label='Intervalo mantención preventiva (horas/km)',
        initial=250,
        min_value=1,
        widget=forms.NumberInput(attrs={'class': 'form-control', 'step': '1'}),
    )
    umbral_preventivo = forms.DecimalField(
        label='Umbral aviso preventivo (horas/km)',
        initial=200,
        min_value=1,
        widget=forms.NumberInput(attrs={'class': 'form-control', 'step': '1'}),
    )

    class Meta:
        model = Equipo
        fields = [
            'codigo_interno', 'patente', 'tipo', 'marca', 'modelo', 'anio',
            'numero_motor', 'numero_chasis', 'unidad_uso', 'lectura_actual',
            'criticidad', 'contrato_actual', 'ubicacion', 'responsable', 'foto', 'activo',
        ]
        widgets = {
            'codigo_interno': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Ej. GR-003'}),
            'patente': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Ej. KCRW-12'}),
            'tipo': forms.Select(attrs={'class': 'form-select'}),
            'marca': forms.TextInput(attrs={'class': 'form-control'}),
            'modelo': forms.TextInput(attrs={'class': 'form-control'}),
            'anio': forms.NumberInput(attrs={'class': 'form-control', 'min': 1990, 'max': 2030}),
            'numero_motor': forms.TextInput(attrs={'class': 'form-control'}),
            'numero_chasis': forms.TextInput(attrs={'class': 'form-control'}),
            'unidad_uso': forms.Select(attrs={'class': 'form-select'}),
            'lectura_actual': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.1', 'min': 0}),
            'criticidad': forms.Select(attrs={'class': 'form-select'}),
            'contrato_actual': forms.Select(attrs={'class': 'form-select'}),
            'ubicacion': forms.TextInput(attrs={'class': 'form-control'}),
            'responsable': forms.TextInput(attrs={'class': 'form-control'}),
            'foto': forms.ClearableFileInput(attrs={'class': 'form-control', 'accept': 'image/*'}),
            'activo': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }

    def clean_patente(self):
        return validar_patente_chilena(self.cleaned_data.get('patente', ''), permitir_codigo_interno=True)

    def clean_ubicacion(self):
        return validar_texto_seguro(self.cleaned_data.get('ubicacion', ''), 'ubicación')


class DocumentoEquipoForm(forms.ModelForm):
    class Meta:
        model = DocumentoEquipo
        fields = ['tipo_documento', 'numero_folio', 'fecha_emision', 'fecha_vencimiento', 'archivo']
        widgets = {
            'tipo_documento': forms.Select(attrs={'class': 'form-select'}),
            'numero_folio': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Ej. PRT-2026-8841'}),
            'fecha_emision': forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
            'fecha_vencimiento': forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
            'archivo': forms.ClearableFileInput(attrs={'class': 'form-control', 'accept': '.pdf,.jpg,.jpeg,.png'}),
        }

    def clean_fecha_emision(self):
        fecha = validar_fecha_chilena(self.cleaned_data.get('fecha_emision'), etiqueta='fecha de emisión')
        hoy = timezone.localdate()
        if fecha and fecha > hoy + timedelta(days=7):
            raise forms.ValidationError("La fecha de emisión no puede ser futura (máximo 7 días de holgura).")
        return fecha

    def clean_fecha_vencimiento(self):
        return validar_fecha_chilena(self.cleaned_data.get('fecha_vencimiento'), etiqueta='fecha de vencimiento')

    def clean(self):
        cleaned_data = super().clean()
        tipo_doc = cleaned_data.get('tipo_documento')
        emision = cleaned_data.get('fecha_emision')
        vencimiento = cleaned_data.get('fecha_vencimiento')
        hoy = timezone.localdate()

        if vencimiento and vencimiento < hoy:
            self.add_error(
                'fecha_vencimiento',
                f"No se puede registrar un documento ya vencido (venció el {vencimiento.strftime('%d-%m-%Y')}). Ingrese una renovación vigente."
            )

        if emision and vencimiento:
            if vencimiento <= emision:
                self.add_error(
                    'fecha_vencimiento',
                    "La fecha de vencimiento debe ser posterior a la fecha de emisión."
                )
            elif tipo_doc:
                nombre_doc = tipo_doc.nombre.lower()
                dias_vigencia = (vencimiento - emision).days
                # Control estricto de vigencia anual (Permiso de Circulación, Revisión Técnica, SOAP)
                if any(k in nombre_doc for k in ('permiso de circulaci', 'revisi', 'soap', 'seguro obligatorio')):
                    if dias_vigencia > 460:  # Máximo ~15 meses
                        self.add_error(
                            'fecha_vencimiento',
                            f"El '{tipo_doc.nombre}' tiene vigencia anual (máximo 15 meses desde su emisión). Verifique el año de vencimiento."
                        )

        return cleaned_data


class RevisionDocumentoForm(forms.Form):
    ESTADOS = [
        ('APROBADO', 'Aprobar documento'),
        ('OBSERVADO', 'Observar documento (requiere corrección)'),
        ('RECHAZADO', 'Rechazar documento (bloquea equipo)'),
    ]
    estado_revision = forms.ChoiceField(choices=ESTADOS, widget=forms.Select(attrs={'class': 'form-select form-select-sm'}))
    motivo_revision = forms.CharField(
        required=False,
        widget=forms.TextInput(attrs={'class': 'form-control form-control-sm', 'placeholder': 'Motivo / observación HSEQ'}),
    )

    def clean(self):
        cleaned_data = super().clean()
        estado = cleaned_data.get('estado_revision')
        motivo = (cleaned_data.get('motivo_revision') or '').strip()
        if estado in ('OBSERVADO', 'RECHAZADO') and not motivo:
            self.add_error('motivo_revision', "Debe indicar el motivo cuando observa o rechaza un documento.")
        return cleaned_data


class AsignacionEquipoForm(forms.ModelForm):
    class Meta:
        model = AsignacionEquipo
        fields = ['contrato', 'fecha_inicio', 'fecha_fin', 'observaciones']
        widgets = {
            'contrato': forms.Select(attrs={'class': 'form-select'}),
            'fecha_inicio': forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
            'fecha_fin': forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
            'observaciones': forms.Textarea(attrs={'class': 'form-control', 'rows': 2}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['contrato'].queryset = Contrato.objects.filter(activo=True)

    def clean(self):
        cleaned_data = super().clean()
        contrato = cleaned_data.get('contrato')
        inicio = cleaned_data.get('fecha_inicio')
        fin = cleaned_data.get('fecha_fin')

        if inicio and fin and fin < inicio:
            self.add_error('fecha_fin', "La fecha de término de la asignación no puede ser anterior a la fecha de inicio.")

        if contrato and contrato.fecha_fin and fin and fin > contrato.fecha_fin:
            self.add_error(
                'fecha_fin',
                f"La asignación excede la fecha de término del contrato ({contrato.fecha_fin.strftime('%d-%m-%Y')})."
            )

        return cleaned_data