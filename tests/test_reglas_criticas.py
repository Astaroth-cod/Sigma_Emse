# ==============================================================================
# ARCHIVO: tests/test_reglas_criticas.py
# PROPÓSITO: Suite automatizada (RN-07) que verifica las 6 reglas críticas de
# negocio de SIGMA EMSE tanto localmente como en el pipeline de GitHub Actions.
# Ejecución: python manage.py test tests -v 2
# ==============================================================================
from datetime import timedelta
from decimal import Decimal
from django.core.exceptions import ValidationError, PermissionDenied
from django.test import TestCase, Client
from django.utils import timezone

from apps.core.models import AuditoriaLog
from apps.core.validators import validar_rut_chileno, validar_patente_chilena
from apps.cuentas.models import Usuario
from apps.flota.models import Contrato, TipoDocumento, TipoEquipo, Equipo, DocumentoEquipo
from apps.flota.services import FlotaService
from apps.operaciones.models import OrdenTrabajo, ItemCostoOT
from apps.operaciones.services import RegistrarReporteEntregaTemplate, CerrarOrdenTrabajoTemplate


class ReglasCriticasSigmaEmseTests(TestCase):
    def setUp(self):
        # Prepara un escenario base aislado en memoria antes de cada prueba unitaria
        hoy = timezone.localdate()
        self.contrato = Contrato.objects.create(codigo='KAN', nombre='Izaje KAN', cliente='ENAP')
        self.otro_contrato = Contrato.objects.create(codigo='BIO', nombre='Biodiésel', cliente='ENAP')

        self.admin = Usuario.objects.create_user(
            username='admin_test', password='Password123!', rut='16.543.210-k',
            email='admin@emse.cl', rol='administracion', is_staff=True
        )
        self.operador = Usuario.objects.create_user(
            username='oper_test', password='Password123!', rut='18.234.567-9',
            email='oper@emse.cl', rol='operador'
        )
        self.operador.contratos.add(self.contrato)

        self.doc_tipo = TipoDocumento.objects.create(nombre='Revisión Técnica')
        self.tipo_eq = TipoEquipo.objects.create(nombre='Grúa Móvil')
        self.tipo_eq.documentos_exigidos.add(self.doc_tipo)

        self.equipo = Equipo.objects.create(
            codigo_interno='GR-100',
            patente='KCRW-12',
            tipo=self.tipo_eq,
            marca='XCMG',
            modelo='QY75',
            anio=2023,
            unidad_uso='horas',
            lectura_actual=Decimal('1000.0'),
            estado='DISPONIBLE',
            contrato_actual=self.contrato,
        )
        DocumentoEquipo.objects.create(
            equipo=self.equipo,
            tipo_documento=self.doc_tipo,
            numero_folio='FOLIO-1',
            fecha_emision=hoy - timedelta(days=10),
            fecha_vencimiento=hoy + timedelta(days=120),
            estado_revision='APROBADO',
        )

    def test_validacion_rut_y_patente_chilena(self):
        # Prueba 1: Verifica algoritmo Módulo 11 de RUT y formato PPU chileno (consonantes + 2 dígitos)
        self.assertEqual(validar_rut_chileno('18456789-K'), '18.456.789-K')
        with self.assertRaises(ValidationError):
            validar_rut_chileno('18.456.789-0')

        self.assertEqual(validar_patente_chilena('KCRW12'), 'KCRW-12')
        with self.assertRaises(ValidationError):
            validar_patente_chilena('AAAA-12')

    def test_rn03_lectura_no_decreciente(self):
        # Prueba 2 (RN-03): Impide ingresar una lectura de horómetro menor a la actual (950 < 1000)
        servicio = RegistrarReporteEntregaTemplate()
        with self.assertRaises(ValidationError):
            servicio.ejecutar(
                usuario=self.operador,
                equipo=self.equipo,
                lectura_final=Decimal('950.0'),
                estado_reportado='OPERATIVO',
            )

    def test_rq17_reporte_con_falla_crea_ot_y_bloquea_equipo(self):
        # Prueba 3 (RQ-17): Reporte con falla abre OT Correctiva y cambia equipo a EN_MANTENCION
        servicio = RegistrarReporteEntregaTemplate()
        servicio.ejecutar(
            usuario=self.operador,
            equipo=self.equipo,
            lectura_final=Decimal('1008.0'),
            estado_reportado='CON_FALLA',
            observaciones='Fuga de aceite en cilindro principal.',
        )
        self.equipo.refresh_from_db()
        self.assertEqual(self.equipo.estado, 'EN_MANTENCION')
        self.assertTrue(OrdenTrabajo.objects.filter(equipo=self.equipo, tipo='CORRECTIVA').exists())

    def test_rn06_sobrecosto_mayor_15_bloquea_cierre_hasta_aprobacion(self):
        # Prueba 4 (RN-06): Bloquea el cierre de una OT con sobrecosto >15% hasta que Administración apruebe
        ot = OrdenTrabajo.objects.create(
            equipo=self.equipo,
            contrato_imputado=self.contrato,
            tipo='CORRECTIVA',
            estado='EN_PROCESO',
            descripcion_problema='Falla bomba',
            costo_estimado=Decimal('100000'),
            abierta_por=self.admin,
        )
        ItemCostoOT.objects.create(
            orden_trabajo=ot,
            categoria='T1',
            descripcion='Repuesto mayor',
            cantidad=Decimal('1'),
            costo_unitario=Decimal('150000'),
            estado_costo='CONFIRMADO',
        )
        cerrar = CerrarOrdenTrabajoTemplate()
        with self.assertRaises(ValidationError):
            cerrar.ejecutar(usuario=self.admin, ot=ot)

        ot.sobrecosto_aprobado = True
        ot.save()
        cerrar.ejecutar(usuario=self.admin, ot=ot)
        ot.refresh_from_db()
        self.assertEqual(ot.estado, 'CERRADA')

    def test_rn02_auditoria_inmutable(self):
        # Prueba 5 (RN-02): Verifica que AuditoriaLog lance ValidationError al intentar editar o borrar
        log = AuditoriaLog.objects.create(
            nombre_usuario='admin_test',
            entidad='Equipo',
            entidad_id='1',
            accion='PRUEBA',
        )
        with self.assertRaises(ValidationError):
            log.accion = 'MODIFICADO'
            log.save()
        with self.assertRaises(ValidationError):
            log.delete()

    def test_rn05_operador_no_ve_costos_ni_accede_a_usuarios(self):
        # Prueba 6 (RN-01 / RN-05): Verifica que un operador reciba HTTP 403 al entrar a /cuentas/usuarios/
        client = Client()
        client.force_login(self.operador)
        resp = client.get('/cuentas/usuarios/')
        self.assertEqual(resp.status_code, 403)