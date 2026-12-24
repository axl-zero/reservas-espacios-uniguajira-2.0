"""Prepara los datos de la primera versión para las reglas nuevas. En una base de datos vacía no hace nada."""

from datetime import timedelta

from django.db import migrations
from django.db.models import F


def corregir(apps, schema_editor):
    TipoEspacio, Espacio, Reserva, ServicioAdicional = (
        apps.get_model('reservas', m) for m in ('TipoEspacio', 'Espacio', 'Reserva', 'ServicioAdicional')
    )

    # La versión anterior trabajaba en UTC: quien escribía 08:00 guardaba las 08:00 de Londres,
    # que en Colombia son las 03:00.
    Reserva.objects.update(
        fecha_hora_inicio=F('fecha_hora_inicio') + timedelta(hours=5),
        fecha_hora_fin=F('fecha_hora_fin') + timedelta(hours=5),
    )

    # Una reserva que termina antes de empezar no tiene horario: se conserva, pero cancelada.
    Reserva.objects.filter(fecha_hora_fin__lte=F('fecha_hora_inicio')).update(
        fecha_hora_fin=F('fecha_hora_inicio') + timedelta(minutes=15), estado='CANCELADA'
    )

    # Los nombres pasan a ser únicos.
    unidos = {}
    for tipo in TipoEspacio.objects.order_by('pk'):
        igual = unidos.setdefault(tipo.nombre, tipo)
        if igual is not tipo:
            Espacio.objects.filter(tipo_espacio=tipo).update(tipo_espacio=igual)
            tipo.delete()
    unidos = {}
    for servicio in ServicioAdicional.objects.order_by('pk'):
        igual = unidos.setdefault(servicio.nombre, servicio)
        if igual is not servicio:
            igual.reservas.add(*servicio.reservas.all())
            servicio.delete()
    vistos = set()
    for espacio in Espacio.objects.order_by('pk'):
        base, n = espacio.nombre[:90], 1
        while (espacio.nombre, espacio.ubicacion) in vistos:
            n += 1
            espacio.nombre = f'{base} ({n})'
        vistos.add((espacio.nombre, espacio.ubicacion))
        espacio.capacidad = max(1, espacio.capacidad)
        espacio.save()


class Migration(migrations.Migration):
    dependencies = [('reservas', '0001_initial')]
    operations = [migrations.RunPython(corregir, migrations.RunPython.noop)]
