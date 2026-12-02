# ==============================================================================
# ARCHIVO: apps/operaciones/forms.py
# PROPÓSITO: Formularios validados para reportes diarios de entrega (filtrando
# equipos por contrato del operador), apertura/avance de OTs e ítems T1-T5.
# ==============================================================================
from django import forms
from apps.core.validators import validar_texto_seguro
from apps.flota.models import Equipo, Contrato
from apps.operaciones.models import ReporteEntrega, OrdenTrabajo, ItemCostoOT


class ReporteEntregaForm(forms.Form):
    equipo = forms.ModelChoiceField(
        queryset=Equipo.objects.none(),
        label='Equipo / Maquinaria asignada',
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    lectura_final = forms.DecimalField(
        label='Lectura final horómetro / odómetro',
        min_value=0,
        decimal_places=1,
        widget=forms.NumberInput(attrs={'class': 'form-control', 'step': '0.1'}),
    )
    horas_trabajadas = forms.DecimalField(
        label='Horas efectivas trabajadas en jornada',
        initial=8.0,
        min_value=0,
        max_value=24,
        decimal_places=1,
        widget=forms.NumberInput(attrs={'class': 'form-control', 'step': '0.5'}),
    )
    estado_reportado = forms.ChoiceField(
        label='Estado operativo al cierre de turno',
        choices=ReporteEntrega.ESTADOS_EQUIPO,
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    observaciones = forms.CharField(
        label='Observaciones / Descripción de falla (obligatorio si hay falla)',
        required=False,
        widget=forms.Textarea(attrs={'class': 'form-control', 'rows': 3, 'placeholder': 'Detalle novedades o anomalías...'}),
    )
    foto = forms.FileField(
        label='Evidencia fotográfica (opcional)',
        required=False,
        widget=forms.ClearableFileInput(attrs={'class': 'form-control', 'accept': 'image/*'}),
    )

    def __init__(self, user, *args, **kwargs):
        super().__init__(*args, **kwargs)
        qs = Equipo.objects.filter(activo=True, contrato_actual__isnull=False).exclude(estado='BAJA')
        # RN-01: Restringe el selector de equipos únicamente a los contratos del operador
        if user.rol == 'operador':
            qs = qs.filter(contrato_actual__in=user.contratos.all())
        self.fields['equipo'].queryset = qs

    def clean_observaciones(self):
        return validar_texto_seguro(self.cleaned_data.get('observaciones', ''), 'observaciones')


class OrdenTrabajoCrearForm(forms.ModelForm):
    class Meta:
        model = OrdenTrabajo
        fields = ['equipo', 'contrato_imputado', 'tipo', 'descripcion_problema', 'diagnostico_tecnico', 'costo_estimado']
        widgets = {
            'equipo': forms.Select(attrs={'class': 'form-select'}),
            'contrato_imputado': forms.Select(attrs={'class': 'form-select'}),
            'tipo': forms.Select(attrs={'class': 'form-select'}),
            'descripcion_problema': forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
            'diagnostico_tecnico': forms.Textarea(attrs={'class': 'form-control', 'rows': 2}),
            'costo_estimado': forms.NumberInput(attrs={'class': 'form-control', 'min': 0, 'step': '1000'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['equipo'].queryset = Equipo.objects.filter(activo=True).exclude(estado='BAJA')
        self.fields['contrato_imputado'].queryset = Contrato.objects.filter(activo=True)


class OrdenTrabajoEstadoForm(forms.Form):
    ESTADOS_ACTIVOS = [
        ('ABIERTA', 'Abierta'),
        ('EN_PROCESO', 'En proceso'),
        ('EN_ESPERA_REPUESTO', 'En espera de repuesto'),
    ]
    estado = forms.ChoiceField(choices=ESTADOS_ACTIVOS, widget=forms.Select(attrs={'class': 'form-select'}))
    diagnostico_tecnico = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={'class': 'form-control', 'rows': 2, 'placeholder': 'Actualización diagnóstico técnico'}),
    )


class ItemCostoOTForm(forms.ModelForm):
    class Meta:
        model = ItemCostoOT
        fields = ['categoria', 'descripcion', 'cantidad', 'costo_unitario', 'documento_respaldo']
        widgets = {
            'categoria': forms.Select(attrs={'class': 'form-select form-select-sm'}),
            'descripcion': forms.TextInput(attrs={'class': 'form-control form-control-sm', 'placeholder': 'Ej. Filtro hidráulico / HH taller'}),
            'cantidad': forms.NumberInput(attrs={'class': 'form-control form-control-sm', 'step': '0.1', 'min': '0.1'}),
            'costo_unitario': forms.NumberInput(attrs={'class': 'form-control form-control-sm', 'step': '100', 'min': '0'}),
            'documento_respaldo': forms.TextInput(attrs={'class': 'form-control form-control-sm', 'placeholder': 'N° Factura / Guía'}),
        }