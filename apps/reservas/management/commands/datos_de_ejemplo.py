"""Llena una base de datos vacía para poder ver el sistema funcionando.

python manage.py datos_de_ejemplo
"""

import secrets
from datetime import datetime, time, timedelta

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.reservas.models import DetalleReserva, Espacio, Reserva, ServicioAdicional, TipoEspacio

ESPACIOS = (
    ('Auditorio', 'Auditorio principal', 'Bloque administrativo', 200, True),
    ('Laboratorio', 'Laboratorio de redes', 'Bloque 5, segundo piso', 30, True),
    ('Laboratorio', 'Sala de cómputo 1', 'Bloque 5, primer piso', 35, True),
    ('Salón', 'Salón 204', 'Bloque 4, segundo piso', 45, False),
    ('Salón', 'Salón 301', 'Bloque 4, tercer piso', 40, False),
    ('Oficina', 'Sala de juntas', 'Facultad de Ingeniería', 12, True),
)
PERSONAS = (('demo.docente', 'Marta', 'Ejemplo'), ('demo.estudiante', 'Luis', 'Prueba'))
E = Reserva.Estado
# día respecto a hoy, espacio, desde, hasta, persona, estado, motivo, asistentes
RESERVAS = (
    (0, 0, 8, 10.5, 0, E.APROBADA, 'Conferencia de bienvenida', 150),
    (0, 0, 14, 17, 0, E.APROBADA, 'Sustentación de proyectos', 80),
    (0, 1, 7, 9, 0, E.APROBADA, 'Práctica de enrutamiento', 28),
    (0, 1, 18, 20, 1, E.PENDIENTE, 'Semillero de investigación', 15),
    (0, 3, 10, 12, 1, E.APROBADA, 'Grupo de estudio', 12),
    (0, 5, 9, 10, 0, E.APROBADA, 'Comité curricular', 8),
    (0, 5, 16, 17.5, 0, E.APROBADA, 'Reunión de docentes', 10),
    (1, 0, 9, 12, 0, E.PENDIENTE, 'Foro de egresados', 120),
    (1, 0, 11, 13, 1, E.PENDIENTE, 'Ensayo del grupo de danza', 25),
    (1, 2, 8, 11, 0, E.APROBADA, 'Parcial de programación', 34),
    (2, 1, 14, 16, 1, E.PENDIENTE, 'Práctica libre', 10),
    (3, 3, 7, 9, 0, E.APROBADA, 'Clase de recuperación', 40),
    (-3, 0, 10, 12, 0, E.APROBADA, 'Asamblea', 180),
    (-5, 1, 8, 10, 1, E.RECHAZADA, 'Torneo de videojuegos', 30),
    (-8, 5, 15, 16, 0, E.CANCELADA, 'Comité de grado', 6),
    (-12, 2, 9, 12, 0, E.APROBADA, 'Taller de bases de datos', 30),
)


class Command(BaseCommand):
    help = 'Crea espacios, personas y reservas de ejemplo en una base de datos sin espacios.'

    @transaction.atomic
    def handle(self, *args, **opciones):
        if Espacio.objects.exists():
            raise CommandError('Ya hay espacios registrados. Este comando es solo para una base de datos vacía.')
        clave = secrets.token_urlsafe(9)
        Usuario = get_user_model()
        admin = Usuario.objects.create_superuser('demo.admin', password=clave, first_name='Rosa', last_name='Muestra')
        personas = [
            Usuario.objects.create_user(usuario, password=clave, first_name=nombre, last_name=apellido)
            for usuario, nombre, apellido in PERSONAS
        ]
        espacios = [
            Espacio.objects.create(
                tipo_espacio=TipoEspacio.objects.get_or_create(nombre=tipo)[0],
                nombre=nombre,
                ubicacion=ubicacion,
                capacidad=capacidad,
                requiere_aprobacion=aprobacion,
            )
            for tipo, nombre, ubicacion, capacidad, aprobacion in ESPACIOS
        ]
        servicios = [ServicioAdicional.objects.create(nombre=n) for n in ('Proyector', 'Sonido', 'Transmisión en vivo')]
        hoy = timezone.localdate()
        for dia, espacio, desde, hasta, persona, estado, motivo, asistentes in RESERVAS:
            medianoche = timezone.make_aware(datetime.combine(hoy + timedelta(days=dia), time.min))
            reserva = Reserva.objects.create(
                usuario=personas[persona],
                espacio=espacios[espacio],
                fecha_hora_inicio=medianoche + timedelta(hours=desde),
                fecha_hora_fin=medianoche + timedelta(hours=hasta),
                estado=estado,
            )
            respondida = estado != E.PENDIENTE and espacios[espacio].requiere_aprobacion
            DetalleReserva.objects.create(
                reserva=reserva,
                motivo=motivo,
                asistentes=asistentes,
                atendida_por=admin if respondida else None,
                atendida_en=timezone.now() if respondida else None,
                observaciones_admin='El laboratorio es solo para prácticas académicas.'
                if estado == E.RECHAZADA
                else '',
            )
            if asistentes > 100:
                reserva.servicios_adicionales.add(*servicios[:2])
        self.stdout.write(self.style.SUCCESS('Listo. Entra con cualquiera de estos usuarios:'))
        self.stdout.write('  demo.admin        administra espacios y solicitudes')
        self.stdout.write('  demo.docente      solicita espacios')
        self.stdout.write('  demo.estudiante   solicita espacios')
        self.stdout.write(f'Contraseña de los tres: {clave}')
        self.stdout.write('Solo se muestra esta vez. No uses estos usuarios en un sitio publicado.')
