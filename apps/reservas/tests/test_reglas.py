"""Las reglas de los modelos: horarios válidos, conflictos y cambios de estado."""

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError

from apps.reservas.models import DetalleReserva, Espacio, Reserva, ServicioAdicional

from .base import Caso, Estado, a_las, dia


class Horario(Caso):
    def nueva(self, desde, hasta, espacio=None, **kwargs):
        return Reserva(
            usuario=self.luis, espacio=espacio or self.lab, fecha_hora_inicio=desde, fecha_hora_fin=hasta, **kwargs
        )

    def test_una_aprobada_bloquea_cualquier_cruce(self):
        self.reservar(10, 12, Estado.APROBADA)
        for desde, hasta in ((9, 11), (11, 13), (10, 12), (9, 13)):
            with self.subTest(desde=desde, hasta=hasta), self.assertRaisesMessage(ValidationError, 'ya está reservado'):
                self.nueva(a_las(desde), a_las(hasta)).full_clean()
        with self.assertRaisesMessage(ValidationError, 'de 10:00 a 12:00'):
            self.nueva(a_las(10, 30), a_las(11, 30)).full_clean()

    def test_puede_empezar_cuando_otra_termina(self):
        self.reservar(10, 12, Estado.APROBADA)
        self.nueva(a_las(8), a_las(10)).full_clean()
        self.nueva(a_las(12), a_las(13)).full_clean()

    def test_otro_espacio_u_otro_dia_no_chocan(self):
        self.reservar(10, 12, Estado.APROBADA)
        self.nueva(a_las(10), a_las(12), self.salon).full_clean()
        self.nueva(a_las(10, dias=2), a_las(12, dias=2)).full_clean()

    def test_solo_las_aprobadas_bloquean(self):
        for estado in (Estado.PENDIENTE, Estado.RECHAZADA, Estado.CANCELADA):
            self.reservar(10, 12, estado)
        self.nueva(a_las(10), a_las(12)).full_clean()

    def test_horarios_que_no_valen(self):
        casos = (
            (a_las(10), a_las(9), 'posterior a la de inicio'),
            (a_las(10), a_las(10), 'posterior a la de inicio'),
            (a_las(10), a_las(10, 10), 'al menos 15 minutos'),
            (a_las(20), a_las(8, dias=2), 'el mismo día'),
            (a_las(5), a_las(7), 'abre de 06:00 a 22:00'),
            (a_las(21), a_las(22, 30), 'abre de 06:00 a 22:00'),
        )
        for desde, hasta, mensaje in casos:
            with self.subTest(mensaje), self.assertRaisesMessage(ValidationError, mensaje):
                self.nueva(desde, hasta).full_clean()
        self.nueva(a_las(6), a_las(22)).full_clean()

    def test_la_base_de_datos_tampoco_acepta_un_horario_al_reves(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.nueva(a_las(10), a_las(9)).save()

    def test_la_noche_pertenece_a_su_dia_en_colombia(self):
        """Las 8 de la noche en Colombia ya son el día siguiente en UTC."""
        self.reservar(20, 21)
        self.assertEqual(Reserva.objects.del_dia(dia(1)).count(), 1)
        self.assertEqual(Reserva.objects.del_dia(dia(2)).count(), 0)


class Respuesta(Caso):
    def test_aprobar_registra_quien_y_cuando(self):
        reserva = self.reservar()
        reserva.aprobar(self.admin, 'Lleva tu carné.')
        self.assertEstado(reserva, Estado.APROBADA)
        self.assertEqual(reserva.detalle.atendida_por, self.admin)
        self.assertIsNotNone(reserva.detalle.atendida_en)
        self.assertEqual(reserva.detalle.observaciones_admin, 'Lleva tu carné.')
        self.assertEqual(reserva.detalle.motivo, 'Clase')

    def test_no_se_aprueban_dos_que_se_cruzan(self):
        primera, segunda = self.reservar(8, 10), self.reservar(9, 11, usuario=self.luis)
        primera.aprobar(self.admin)
        with self.assertRaisesMessage(ValidationError, 'ya está reservado de 08:00 a 10:00'):
            segunda.aprobar(self.admin)
        self.assertEstado(segunda, Estado.PENDIENTE)

    def test_solo_se_responde_una_vez(self):
        reserva = self.reservar()
        reserva.rechazar(self.admin)
        for accion in (reserva.aprobar, reserva.rechazar):
            with self.assertRaisesMessage(ValidationError, 'ya está rechazada'):
                accion(self.admin)

    def test_un_horario_que_paso_solo_se_puede_rechazar(self):
        reserva = self.reservar(dias=-1)
        self.assertTrue(reserva.vencida)
        self.assertFalse(Reserva.objects.por_responder().exists())
        with self.assertRaisesMessage(ValidationError, 'ya pasó'):
            reserva.aprobar(self.admin)
        reserva.rechazar(self.admin)
        self.assertEstado(reserva, Estado.RECHAZADA)

    def test_cancelar_libera_el_horario(self):
        primera, segunda = self.reservar(8, 10, Estado.APROBADA), self.reservar(9, 11, usuario=self.luis)
        primera.cancelar(self.ana)
        segunda.aprobar(self.admin)
        self.assertEstado(segunda, Estado.APROBADA)

    def test_quien_puede_cancelar(self):
        futura, pasada = self.reservar(), self.reservar(estado=Estado.APROBADA, dias=-1)
        for reserva, persona in ((futura, self.luis), (pasada, self.ana)):
            with self.assertRaisesMessage(ValidationError, 'ya no se puede cancelar'):
                reserva.cancelar(persona)
        futura.cancelar(self.ana)
        pasada.cancelar(self.admin)
        self.assertEstado(futura, Estado.CANCELADA)
        self.assertEstado(pasada, Estado.CANCELADA)


class Relaciones(Caso):
    def test_una_reserva_tiene_un_solo_detalle(self):
        reserva = self.reservar()
        with self.assertRaises(IntegrityError), transaction.atomic():
            DetalleReserva.objects.create(reserva=reserva, motivo='Otro')

    def test_servicios_y_reservas_son_muchos_a_muchos(self):
        proyector, sonido = (ServicioAdicional.objects.create(nombre=n) for n in ('Proyector', 'Sonido'))
        una, otra = self.reservar(8, 10), self.reservar(12, 14)
        una.servicios_adicionales.add(proyector, sonido)
        otra.servicios_adicionales.add(proyector)
        self.assertEqual(proyector.reservas.count(), 2)
        self.assertEqual(una.servicios_adicionales.count(), 2)

    def test_no_se_borra_lo_que_tiene_historial(self):
        self.reservar(estado=Estado.CANCELADA)
        for objeto in (self.lab, self.tipo):
            with self.assertRaises(ProtectedError):
                objeto.delete()

    def test_restricciones_de_espacio(self):
        datos = {'ubicacion': 'Bloque 5', 'tipo_espacio': self.tipo}
        for extra in ({'nombre': 'A', 'capacidad': 0}, {'nombre': self.lab.nombre, 'capacidad': 5}):
            with self.subTest(extra), self.assertRaises(IntegrityError), transaction.atomic():
                Espacio.objects.create(**datos, **extra)
