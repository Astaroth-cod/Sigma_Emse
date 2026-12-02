# ==============================================================================
# ARCHIVO: apps/core/management/commands/verificar_corte_y_vencimientos.py
# PROPÓSITO: Comando CLI ejecutable por cron/programador de tareas para revisar
# vencimientos documentales a 30 días (RQ-12) y jornadas sin reporte diario (RQ-18).
# Uso: python manage.py verificar_corte_y_vencimientos
# ==============================================================================
from django.core.management.base import BaseCommand
from apps.flota.services import FlotaService
from apps.operaciones.services import verificar_jornadas_sin_reporte_corte


class Command(BaseCommand):
    help = "Ejecuta revisión de vencimientos documentales a 30 días (RQ-12) y corte de reportes diarios (RQ-18)."

    def handle(self, *args, **options):
        avisos_doc = FlotaService.revisar_vencimientos_30_dias()
        sin_reporte = verificar_jornadas_sin_reporte_corte()
        self.stdout.write(
            self.style.SUCCESS(
                f"Proceso completado: {avisos_doc} avisos documentales emitidos | {sin_reporte} jornadas sin reporte detectadas."
            )
        )