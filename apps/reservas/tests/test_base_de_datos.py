"""Lo que depende de la base de datos real: escrituras simultáneas, migraciones y datos de ejemplo."""

from datetime import datetime, timezone
from io import StringIO
from threading import Barrier, Thread

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.management import CommandError, call_command
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import Client, TestCase, TransactionTestCase
from django.urls import reverse

from apps.reservas.models import Espacio, Reserva

from .base import Estado, crear_datos, dia, reservar


def a_la_vez(tareas):
    """Ejecuta las tareas en hilos que arrancan juntos y devuelve lo que respondió cada una."""
    salida, respuestas = Barrier(len(tareas)), [None] * len(tareas)

    def correr(i, tarea):
        try:
            salida.wait()
            respuestas[i] = tarea()
        except Exception as error:
            respuestas[i] = error
        finally:
            connection.close()

    hilos = [Thread(target=correr, args=par) for par in enumerate(tareas)]
    for hilo in hilos:
        hilo.start()
    for hilo in hilos:
        hilo.join()
    return respuestas


class Simultaneas(TransactionTestCase):
    def setUp(self):
        crear_datos(self)

    def test_dos_administradores_aprueban_solicitudes_que_se_cruzan(self):
        for intento in range(5):
            cruzadas = [reservar(self, 8, 10, dias=intento + 1, usuario=u) for u in (self.ana, self.luis)]
            respuestas = a_la_vez([lambda r=r: r.aprobar(self.admin) for r in cruzadas])
            self.assertCountEqual([type(r) for r in respuestas], [type(None), ValidationError])
            self.assertEqual(Reserva.objects.aprobadas().del_dia(dia(intento + 1)).count(), 1)

    def test_varias_personas_piden_el_mismo_horario(self):
        personas = [get_user_model().objects.create_user(f'persona{n}') for n in range(6)]
        clientes = [Client() for _ in personas]
        for cliente, persona in zip(clientes, personas, strict=True):
            cliente.force_login(persona)
        datos = {'espacio': self.salon.pk, 'fecha': dia(1), 'hora_inicio': '08:00', 'hora_fin': '10:00'}
        respuestas = a_la_vez([lambda c=c: c.post(reverse('crear_reserva'), datos).status_code for c in clientes])
        self.assertCountEqual(respuestas, [302] + [200] * 5)
        self.assertEqual(Reserva.objects.count(), 1)


class Migraciones(TransactionTestCase):
    """Una base de datos de la primera versión, con los problemas que aquella permitía."""

    def migrar(self, nombre):
        ejecutor = MigrationExecutor(connection)
        ejecutor.migrate([('reservas', nombre)])
        return MigrationExecutor(connection).loader.project_state([('reservas', nombre)]).apps

    def tearDown(self):
        call_command('migrate', verbosity=0)

    def test_los_datos_anteriores_se_conservan(self):
        viejos = self.migrar('0001_initial')
        TipoEspacio, EspacioViejo, ReservaVieja, Detalle, Servicio = (
            viejos.get_model('reservas', m)
            for m in ('TipoEspacio', 'Espacio', 'Reserva', 'DetalleReserva', 'ServicioAdicional')
        )
        persona = viejos.get_model('auth', 'User').objects.create(username='ana')
        tipos = [TipoEspacio.objects.create(nombre='Salón', descripcion=None) for _ in range(2)]
        espacios = [
            EspacioViejo.objects.create(nombre='204', ubicacion='B4', capacidad=0, tipo_espacio=t) for t in tipos
        ]
        # Quien escribía las 08:00 guardaba las 08:00 en UTC.
        ocho, diez = (datetime(2026, 6, 1, h, tzinfo=timezone.utc) for h in (8, 10))
        normal, al_reves = (
            ReservaVieja.objects.create(
                usuario=persona, espacio=e, fecha_hora_inicio=i, fecha_hora_fin=f, estado='APROBADA'
            )
            for e, i, f in ((espacios[0], ocho, diez), (espacios[1], diez, ocho))
        )
        Detalle.objects.create(reserva=normal, motivo='Clase', observaciones_admin=None)
        for reserva in (normal, al_reves):
            Servicio.objects.create(nombre='Sonido', descripcion=None).reservas.add(reserva)

        self.migrar('0003_reglas')

        self.assertEqual([e.nombre for e in Espacio.objects.order_by('pk')], ['204', '204 (2)'])
        self.assertEqual({(e.capacidad, e.tipo_espacio.nombre) for e in Espacio.objects.all()}, {(1, 'Salón')})
        primera, segunda = Reserva.objects.order_by('pk')
        self.assertEqual((primera.horario, primera.estado), ('de 08:00 a 10:00', Estado.APROBADA))
        self.assertEqual((primera.detalle.motivo, primera.detalle.observaciones_admin), ('Clase', ''))
        self.assertEqual((segunda.horario, segunda.estado), ('de 10:00 a 10:15', Estado.CANCELADA))
        self.assertEqual(list(primera.servicios_adicionales.all()), list(segunda.servicios_adicionales.all()))

    def test_no_faltan_migraciones(self):
        call_command('makemigrations', check=True, dry_run=True, verbosity=0)


class DatosDeEjemplo(TestCase):
    def test_llena_una_base_vacia_y_no_toca_una_con_datos(self):
        claves = []
        for _ in range(2):
            salida = StringIO()
            call_command('datos_de_ejemplo', stdout=salida)
            claves.append(salida.getvalue().split('Contraseña de los tres: ')[1].split()[0])
            self.assertTrue(self.client.login(username='demo.admin', password=claves[-1]))
            self.assertEqual(self.client.get('/').status_code, 200)
            with self.assertRaisesMessage(CommandError, 'Ya hay espacios'):
                call_command('datos_de_ejemplo', stdout=StringIO())
            for reserva in Reserva.objects.aprobadas():
                reserva.clean()
            Reserva.objects.all().delete()
            Espacio.objects.all().delete()
            get_user_model().objects.all().delete()
            for modelo in ('TipoEspacio', 'ServicioAdicional'):
                Reserva._meta.apps.get_model('reservas', modelo).objects.all().delete()
        self.assertNotEqual(*claves)
