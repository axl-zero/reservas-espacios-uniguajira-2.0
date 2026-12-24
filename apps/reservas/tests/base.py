from datetime import datetime, time, timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from apps.reservas.models import DetalleReserva, Espacio, Reserva, TipoEspacio

Estado = Reserva.Estado


def dia(cuantos=1):
    """La fecha de dentro de tantos días, en hora de Colombia."""
    return timezone.localdate() + timedelta(days=cuantos)


def a_las(hora, minuto=0, dias=1):
    return timezone.make_aware(datetime.combine(dia(dias), time(hora, minuto)))


def crear_datos(caso):
    """Dos solicitantes, un administrador y dos espacios: uno pide aprobación y el otro no."""
    crear = get_user_model().objects.create_user
    caso.ana = crear('ana', 'ana@example.com', first_name='Ana', last_name='Epieyú')
    caso.luis = crear('luis', 'luis@example.com', first_name='Luis', last_name='Pushaina')
    caso.admin = crear('admin', 'admin@example.com', first_name='Rosa', is_staff=True, is_superuser=True)
    caso.tipo = TipoEspacio.objects.create(nombre='Laboratorio')
    caso.lab = Espacio.objects.create(
        nombre='Laboratorio de redes', ubicacion='Bloque 5', capacidad=30, tipo_espacio=caso.tipo
    )
    caso.salon = Espacio.objects.create(
        nombre='Salón 204', ubicacion='Bloque 4', capacidad=45, tipo_espacio=caso.tipo, requiere_aprobacion=False
    )


def reservar(caso, desde=8, hasta=10, estado=Estado.PENDIENTE, dias=1, usuario=None, espacio=None, motivo='Clase'):
    reserva = Reserva.objects.create(
        usuario=usuario or caso.ana,
        espacio=espacio or caso.lab,
        fecha_hora_inicio=a_las(desde, dias=dias),
        fecha_hora_fin=a_las(hasta, dias=dias),
        estado=estado,
    )
    DetalleReserva.objects.create(reserva=reserva, motivo=motivo)
    return reserva


class Caso(TestCase):
    @classmethod
    def setUpTestData(cls):
        crear_datos(cls)

    def reservar(self, *args, **kwargs):
        return reservar(self, *args, **kwargs)

    def entrar(self, usuario):
        self.client.force_login(usuario)

    def assertEstado(self, reserva, estado):
        reserva.refresh_from_db()
        self.assertEqual(reserva.estado, estado)
