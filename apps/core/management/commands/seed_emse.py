# ==============================================================================
# ARCHIVO: apps/core/management/commands/seed_emse.py
# PROPÓSITO: Comando CLI que carga datos maestros realistas de EMSE S.A.
# (contratos KAN/Biodiésel/D.A.E./TR310, 6 usuarios con los 5 roles RBAC,
# 6 equipos en distintos estados, documentos HSEQ, pautas preventivas y OTs).
# Uso: python manage.py seed_emse
# ==============================================================================
from datetime import timedelta
from decimal import Decimal
from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.core.models import ConfiguracionOperativa
from apps.cuentas.models import Usuario
from apps.flota.models import (
    Contrato, TipoDocumento, TipoEquipo, Equipo, PautaPreventiva, DocumentoEquipo, AsignacionEquipo
)
from apps.operaciones.models import OrdenTrabajo, ItemCostoOT, AlertaOperativa, LecturaUso
from apps.notificaciones.services import NotificacionService


class Command(BaseCommand):
    help = "Carga datos maestros realistas de EMSE S.A. (Concepción - Talcahuano) para evaluación y pruebas."

    def handle(self, *args, **options):
        # Inicializa parámetros globales por defecto
        ConfiguracionOperativa.obtener()
        hoy = timezone.localdate()

        # 1. Creación de los 4 contratos operativos reales del caso EMSE S.A.
        c_kan, _ = Contrato.objects.get_or_create(
            codigo='KAN',
            defaults={'nombre': 'Servicio Integral Izaje Planta KAN', 'cliente': 'ENAP Refinerías Bío Bío', 'ubicacion': 'Hualpén'}
        )
        c_bio, _ = Contrato.objects.get_or_create(
            codigo='Biodiésel',
            defaults={'nombre': 'Operación y Soporte Planta Biodiésel', 'cliente': 'ENAP Bío Bío', 'ubicacion': 'Talcahuano'}
        )
        c_dae, _ = Contrato.objects.get_or_create(
            codigo='D.A.E.',
            defaults={'nombre': 'Detención Programada D.A.E.', 'cliente': 'Complejo Industrial Talcahuano', 'ubicacion': 'Talcahuano'}
        )
        c_tr, _ = Contrato.objects.get_or_create(
            codigo='TR310XXXX',
            defaults={'nombre': 'Servicio Transporte y Vacío Industrial TR310', 'cliente': 'Cliente Petroquímico', 'ubicacion': 'Concepción - Talcahuano'}
        )

       
      # 2. Creación de los 6 usuarios cubriendo los 5 roles RBAC (con RUT chileno válido)
        usuarios_data = [
            ('admin', 'Camila', 'Valenzuela', '16.543.210-K', 'admin@emse.cl', 'administracion', 'EmseAdmin2026!', []),
            ('operador.bio', 'Rodrigo', 'Sepúlveda', '18.234.567-9', 'r.sepulveda@emse.cl', 'operador', 'EmseOper2026!', [c_bio]),
            ('operador.kan', 'Matías', 'Riquelme', '19.345.678-2', 'm.riquelme@emse.cl', 'operador', 'EmseOper2026!', [c_kan, c_dae]),
            ('mantenimiento', 'Héctor', 'Contreras', '15.876.543-8', 'jefe.taller@emse.cl', 'mantenimiento', 'EmseMant2026!', []),
            ('bodega', 'Daniela', 'Soto', '17.654.321-3', 'bodega@emse.cl', 'bodega', 'EmseBod2026!', []),
            ('hseq', 'Patricia', 'Navarro', '16.987.654-1', 'hseq@emse.cl', 'hseq', 'EmseHseq2026!', []),
        ]

        users = {}
        for uname, fname, lname, rut, email, rol, pwd, contratos_list in usuarios_data:
            u, created = Usuario.objects.get_or_create(
                username=uname,
                defaults={
                    'first_name': fname,
                    'last_name': lname,
                    'rut': rut,
                    'email': email,
                    'rol': rol,
                    'is_staff': (rol == 'administracion'),
                    'is_superuser': (rol == 'administracion'),
                }
            )
            if created:
                u.set_password(pwd)
                u.save()
            if contratos_list:
                u.contratos.set(contratos_list)
            users[uname] = u

        # 3. Catálogo de documentos HSEQ exigibles y familias de equipos
        doc_rev, _ = TipoDocumento.objects.get_or_create(
            nombre='Revisión Técnica Vigente',
            defaults={'descripcion': 'Certificado Planta Revisión Técnica (PRT) Chile'}
        )
        doc_soap, _ = TipoDocumento.objects.get_or_create(
            nombre='Permiso de Circulación y SOAP',
            defaults={'descripcion': 'Permiso municipal y seguro obligatorio vigente'}
        )
        doc_izaje, _ = TipoDocumento.objects.get_or_create(
            nombre='Certificación de Izaje y Pluma',
            defaults={'descripcion': 'Certificación anual organismo acreditado para grúas y plumas'}
        )
        doc_acredit, _ = TipoDocumento.objects.get_or_create(
            nombre='Acreditación Faena Industrial',
            defaults={'descripcion': 'Habilitación ingreso planta mandante'}
        )

        te_grua, _ = TipoEquipo.objects.get_or_create(nombre='Grúa Hidráulica Móvil', defaults={'familia': 'Izaje'})
        te_grua.documentos_exigidos.set([doc_rev, doc_soap, doc_izaje, doc_acredit])

        te_pluma, _ = TipoEquipo.objects.get_or_create(nombre='Camión Pluma', defaults={'familia': 'Izaje'})
        te_pluma.documentos_exigidos.set([doc_rev, doc_soap, doc_izaje])

        te_camioneta, _ = TipoEquipo.objects.get_or_create(nombre='Camioneta 4x4', defaults={'familia': 'Vehículo liviano'})
        te_camioneta.documentos_exigidos.set([doc_rev, doc_soap, doc_acredit])

        te_vacio, _ = TipoEquipo.objects.get_or_create(nombre='Camión de Vacío', defaults={'familia': 'Residuos y vacío'})
        te_vacio.documentos_exigidos.set([doc_rev, doc_soap, doc_acredit])

        # 4. Flota inicial de 6 equipos cubriendo todos los escenarios operativos (disponible, en operación, bloqueado HSEQ, en mantención)
        equipos_specs = [
            {
                'codigo': 'GR-001', 'patente': 'KCRW-12', 'tipo': te_grua,
                'marca': 'XCMG', 'modelo': 'QY75KN', 'anio': 2022,
                'unidad': 'horas', 'lectura': Decimal('4120.0'), 'criticidad': 'Alta',
                'estado': 'EN_OPERACION', 'contrato': c_bio,
                'ubicacion': 'Planta Biodiésel - Talcahuano', 'responsable': 'Rodrigo Sepúlveda',
                'intervalo': Decimal('250.0'), 'umbral': Decimal('200.0'), 'ultima_mant': Decimal('4000.0'),
                'docs_estado': 'VIGENTE',
            },
            {
                'codigo': 'GR-002', 'patente': 'LPTZ-48', 'tipo': te_grua,
                'marca': 'Grove', 'modelo': 'GMK5130', 'anio': 2021,
                'unidad': 'horas', 'lectura': Decimal('6810.0'), 'criticidad': 'Alta',
                'estado': 'DISPONIBLE', 'contrato': c_kan,
                'ubicacion': 'Base Central Hualpén', 'responsable': 'Matías Riquelme',
                'intervalo': Decimal('250.0'), 'umbral': Decimal('200.0'), 'ultima_mant': Decimal('6750.0'),
                'docs_estado': 'POR_VENCER_18D',
            },
            {
                'codigo': 'CP-001', 'patente': 'PGRS-74', 'tipo': te_pluma,
                'marca': 'Scania', 'modelo': 'P360 Hiab', 'anio': 2020,
                'unidad': 'horas', 'lectura': Decimal('5340.0'), 'criticidad': 'Alta',
                'estado': 'BLOQUEADO_DOC', 'contrato': c_dae,
                'ubicacion': 'Patio Taller Concepción', 'responsable': 'Patricia Navarro (HSEQ)',
                'intervalo': Decimal('250.0'), 'umbral': Decimal('200.0'), 'ultima_mant': Decimal('5200.0'),
                'docs_estado': 'VENCIDO',
            },
            {
                'codigo': 'CAM-001', 'patente': 'RTVB-89', 'tipo': te_camioneta,
                'marca': 'Toyota', 'modelo': 'Hilux 2.8 4x4', 'anio': 2023,
                'unidad': 'km', 'lectura': Decimal('59750.0'), 'criticidad': 'Media',
                'estado': 'EN_OPERACION', 'contrato': c_bio,
                'ubicacion': 'Planta Biodiésel - Talcahuano', 'responsable': 'Rodrigo Sepúlveda',
                'intervalo': Decimal('10000.0'), 'umbral': Decimal('9500.0'), 'ultima_mant': Decimal('50000.0'),
                'docs_estado': 'VIGENTE',
            },
            {
                'codigo': 'CAM-002', 'patente': 'HJKL-34', 'tipo': te_camioneta,
                'marca': 'Mitsubishi', 'modelo': 'L200 Katana', 'anio': 2023,
                'unidad': 'km', 'lectura': Decimal('32400.0'), 'criticidad': 'Media',
                'estado': 'DISPONIBLE', 'contrato': c_kan,
                'ubicacion': 'Base Central Concepción', 'responsable': 'Matías Riquelme',
                'intervalo': Decimal('10000.0'), 'umbral': Decimal('9500.0'), 'ultima_mant': Decimal('30000.0'),
                'docs_estado': 'VIGENTE',
            },
            {
                'codigo': 'CV-001', 'patente': 'BCDF-56', 'tipo': te_vacio,
                'marca': 'Mercedes-Benz', 'modelo': 'Actros 3344', 'anio': 2021,
                'unidad': 'km', 'lectura': Decimal('84200.0'), 'criticidad': 'Alta',
                'estado': 'EN_MANTENCION', 'contrato': c_tr,
                'ubicacion': 'Taller Mecánico EMSE', 'responsable': 'Héctor Contreras',
                'intervalo': Decimal('15000.0'), 'umbral': Decimal('14000.0'), 'ultima_mant': Decimal('75000.0'),
                'docs_estado': 'VIGENTE',
            },
        ]

        equipos_obj = {}
        for sp in equipos_specs:
            eq, created = Equipo.objects.get_or_create(
                codigo_interno=sp['codigo'],
                defaults={
                    'patente': sp['patente'],
                    'tipo': sp['tipo'],
                    'marca': sp['marca'],
                    'modelo': sp['modelo'],
                    'anio': sp['anio'],
                    'numero_motor': f"MOT-{sp['codigo']}-CL",
                    'numero_chasis': f"VIN9EMSE{sp['codigo'].replace('-', '')}2026",
                    'unidad_uso': sp['unidad'],
                    'lectura_actual': sp['lectura'],
                    'criticidad': sp['criticidad'],
                    'estado': sp['estado'],
                    'contrato_actual': sp['contrato'],
                    'ubicacion': sp['ubicacion'],
                    'responsable': sp['responsable'],
                }
            )
            equipos_obj[sp['codigo']] = eq

            PautaPreventiva.objects.get_or_create(
                equipo=eq,
                defaults={
                    'descripcion': f"Pauta Preventiva {sp['tipo'].nombre}",
                    'intervalo': sp['intervalo'],
                    'umbral_aviso': sp['umbral'],
                    'lectura_ultima_mantencion': sp['ultima_mant'],
                }
            )

            if created:
                LecturaUso.objects.create(
                    equipo=eq,
                    lectura_anterior=sp['ultima_mant'],
                    lectura_nueva=sp['lectura'],
                    origen="Carga inicial inventario EMSE",
                    registrado_por=users['admin'],
                )

                for td in sp['tipo'].documentos_exigidos.all():
                    venc = hoy + timedelta(days=180)
                    est_rev = 'APROBADO'
                    motivo_rev = 'Certificado verificado por HSEQ EMSE.'
                    if sp['docs_estado'] == 'POR_VENCER_18D' and td == doc_izaje:
                        venc = hoy + timedelta(days=18)
                    elif sp['docs_estado'] == 'VENCIDO' and td == doc_izaje:
                        venc = hoy - timedelta(days=5)
                        motivo_rev = 'Certificación de izaje expirada; requiere recertificación.'

                    DocumentoEquipo.objects.create(
                        equipo=eq,
                        tipo_documento=td,
                        numero_folio=f"DOC-{eq.codigo_interno}-{td.id}",
                        fecha_emision=hoy - timedelta(days=180),
                        fecha_vencimiento=venc,
                        estado_revision=est_rev,
                        motivo_revision=motivo_rev,
                        revisado_por=users['hseq'],
                        subido_por=users['admin'],
                    )

                if eq.estado in ('EN_OPERACION', 'ASIGNADO') and eq.contrato_actual:
                    AsignacionEquipo.objects.create(
                        equipo=eq,
                        contrato=eq.contrato_actual,
                        fecha_inicio=hoy - timedelta(days=3),
                        fecha_fin=hoy + timedelta(days=15),
                        estado='ACTIVA',
                        creado_por=users['admin'],
                    )

        # 5. Creación de Orden de Trabajo activa de ejemplo con costos T2 y T4
        cv001 = equipos_obj['CV-001']
        if not OrdenTrabajo.objects.filter(equipo=cv001).exists():
            ot1 = OrdenTrabajo.objects.create(
                equipo=cv001,
                contrato_imputado=c_tr,
                tipo='CORRECTIVA',
                estado='EN_PROCESO',
                descripcion_problema='Fuga hidráulica en bomba de succión de vacío durante faena TR310XXXX.',
                diagnostico_tecnico='Sellos y manguera de alta presión fatigados.',
                costo_estimado=Decimal('450000'),
                abierta_por=users['mantenimiento'],
            )
            ItemCostoOT.objects.create(
                orden_trabajo=ot1,
                categoria='T2',
                descripcion='Kit sellos hidráulicos bomba vacío Actros',
                cantidad=Decimal('1'),
                costo_unitario=Decimal('210000'),
                documento_respaldo='FACT-8841',
                estado_costo='CONFIRMADO',
                registrado_por=users['bodega'],
            )
            ItemCostoOT.objects.create(
                orden_trabajo=ot1,
                categoria='T4',
                descripcion='Mano de obra técnico hidráulico taller (8 HH)',
                cantidad=Decimal('8'),
                costo_unitario=Decimal('22000'),
                documento_respaldo='OT-HH-01',
                estado_costo='CONFIRMADO',
                registrado_por=users['bodega'],
            )

        # 6. Generación de alertas iniciales (preventiva y bloqueo documental)
        cam001 = equipos_obj['CAM-001']
        if not AlertaOperativa.objects.filter(equipo=cam001, tipo='PREVENTIVO').exists():
            AlertaOperativa.objects.create(
                equipo=cam001,
                tipo='PREVENTIVO',
                titulo='Umbral preventivo alcanzado (59.750 / 60.000 km)',
                detalle='Camioneta Toyota Hilux RTVB-89 superó los 59.500 km de umbral. Programar pauta 60.000 km.',
            )
            NotificacionService.evento_1_umbral_preventivo(cam001, cam001.pauta_preventiva)

        cp001 = equipos_obj['CP-001']
        if not AlertaOperativa.objects.filter(equipo=cp001, tipo='DOCUMENTAL').exists():
            AlertaOperativa.objects.create(
                equipo=cp001,
                tipo='DOCUMENTAL',
                titulo='Equipo bloqueado por Certificación de Izaje vencida',
                detalle='Camión Pluma PGRS-74 inhabilitado automáticamente hasta cargar y aprobar nueva certificación.',
            )

        self.stdout.write(self.style.SUCCESS("Datos maestros de EMSE S.A. cargados correctamente."))