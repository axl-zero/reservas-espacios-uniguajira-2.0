"""Lo que hace un administrador en el sitio y en el panel de Django."""

from unittest import mock

from django.apps import apps
from django.contrib import admin
from django.core import mail
from django.urls import reverse

from apps.reservas.models import Espacio, Reserva, TipoEspacio

from .base import Caso, Estado, dia


class Solicitudes(Caso):
    def setUp(self):
        self.entrar(self.admin)

    def decidir(self, reserva, decision, **datos):
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(
                reverse('decidir_reserva', args=[reserva.pk]), {'decision': decision} | datos, follow=True
            )

    def test_aprueba_y_avisa_por_correo(self):
        reserva = self.reservar()
        self.assertContains(self.decidir(reserva, 'aprobar', observaciones='Pide la llave.'), 'Reserva aprobada')
        self.assertEstado(reserva, Estado.APROBADA)
        (correo,) = mail.outbox
        self.assertEqual((correo.to, correo.subject), (['ana@example.com'], 'Reserva aprobada: Laboratorio de redes'))
        for texto in ('de 08:00 a 10:00', 'Pide la llave.', reverse('reserva', args=[reserva.pk])):
            self.assertIn(texto, correo.body)

    def test_rechaza_con_una_respuesta(self):
        reserva = self.reservar()
        self.decidir(reserva, 'rechazar', observaciones='Hay mantenimiento.')
        self.assertEstado(reserva, Estado.RECHAZADA)
        self.entrar(self.ana)
        self.assertContains(self.client.get(reverse('mis_reservas')), 'Hay mantenimiento.')

    def test_no_aprueba_dos_que_se_cruzan(self):
        self.reservar(8, 10, Estado.APROBADA)
        otra = self.reservar(9, 11, usuario=self.luis)
        self.assertContains(self.client.get(reverse('solicitudes')), 'Choca con una reserva aprobada')
        self.assertContains(self.decidir(otra, 'aprobar'), 'ya está reservado')
        self.assertEstado(otra, Estado.PENDIENTE)
        self.assertEqual(mail.outbox, [])

    def test_sin_decision_no_cambia_nada(self):
        reserva = self.reservar()
        self.assertEqual(self.decidir(reserva, '').status_code, 400)
        self.assertEstado(reserva, Estado.PENDIENTE)

    def test_un_correo_que_falla_no_deshace_la_respuesta(self):
        reserva = self.reservar()
        with mock.patch('apps.reservas.avisos.send_mail', side_effect=OSError), self.assertLogs('apps.reservas.avisos'):
            self.decidir(reserva, 'aprobar')
        self.assertEstado(reserva, Estado.APROBADA)

    def test_lista_y_busca(self):
        vieja, segunda, primera = self.reservar(dias=-1), self.reservar(12, 14), self.reservar(8, 13, usuario=self.luis)
        respuesta = self.client.get(reverse('solicitudes'))
        self.assertEqual(list(respuesta.context['pagina']), [primera, segunda, vieja])
        self.assertEqual(respuesta.context['solicitudes_pendientes'], 2)
        self.assertContains(respuesta, '1 solicitud más pide', count=2)
        hallado = self.client.get(reverse('solicitudes'), {'buscar': 'pushaina'})
        self.assertEqual(list(hallado.context['pagina']), [primera])

    def test_reserva_en_nombre_de_otra_persona(self):
        datos = {'espacio': self.lab.pk, 'fecha': dia(1), 'hora_inicio': '08:00', 'hora_fin': '10:00'}
        self.client.post(reverse('crear_reserva'), datos | {'usuario': self.luis.pk})
        reserva = Reserva.objects.get()
        self.assertEqual((reserva.usuario, reserva.estado), (self.luis, Estado.APROBADA))
        self.assertEqual(reserva.detalle.atendida_por, self.admin)

    def test_corregir_una_solicitud_no_la_aprueba(self):
        reserva = self.reservar()
        datos = {
            'usuario': self.ana.pk,
            'espacio': self.lab.pk,
            'fecha': dia(1),
            'hora_inicio': '08:00',
            'hora_fin': '09:00',
        }
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse('editar_reserva', args=[reserva.pk]), datos)
        self.assertEstado(reserva, Estado.PENDIENTE)
        self.assertEqual(reserva.horario, 'de 08:00 a 09:00')
        self.assertIn('fue cambiada', mail.outbox[0].body)

    def test_elimina_solo_lo_que_ya_no_esta_activo(self):
        activa, rechazada = self.reservar(), self.reservar(12, 14, Estado.RECHAZADA)
        self.client.post(reverse('eliminar_reserva', args=[rechazada.pk]))
        respuesta = self.client.post(reverse('eliminar_reserva', args=[activa.pk]), follow=True)
        self.assertContains(respuesta, 'Cancela la reserva antes de eliminarla')
        self.assertEqual(list(Reserva.objects.all()), [activa])


class Espacios(Caso):
    def setUp(self):
        self.entrar(self.admin)

    def guardar(self, ruta, **cambios):
        datos = {
            'nombre': 'Auditorio',
            'tipo_espacio': self.tipo.pk,
            'ubicacion': 'Bloque 1',
            'capacidad': 200,
            'hora_apertura': '07:00',
            'hora_cierre': '20:00',
            'requiere_aprobacion': 'on',
            'activo': 'on',
        }
        return self.client.post(ruta, datos | cambios)

    def test_crear_consultar_editar_y_eliminar(self):
        self.guardar(reverse('crear_espacio'))
        espacio = Espacio.objects.get(nombre='Auditorio')
        ruta = [espacio.pk]
        self.assertContains(self.client.get(reverse('espacio', args=ruta)), 'Bloque 1')
        self.guardar(reverse('editar_espacio', args=ruta), capacidad=150)
        espacio.refresh_from_db()
        self.assertEqual(espacio.capacidad, 150)
        self.client.post(reverse('eliminar_espacio', args=ruta))
        self.assertFalse(Espacio.objects.filter(pk=espacio.pk).exists())

    def test_con_un_tipo_nuevo_o_uno_que_ya_existe(self):
        self.guardar(reverse('crear_espacio'), tipo_espacio='', tipo_nuevo='Cancha')
        self.assertEqual(Espacio.objects.get(nombre='Auditorio').tipo_espacio.nombre, 'Cancha')
        self.guardar(reverse('crear_espacio'), nombre='Lab 2', tipo_espacio='', tipo_nuevo='laboratorio')
        self.assertEqual(Espacio.objects.get(nombre='Lab 2').tipo_espacio, self.tipo)
        self.assertEqual(TipoEspacio.objects.count(), 2)

    def test_errores_que_se_explican(self):
        casos = (
            ({'tipo_espacio': ''}, 'Elige un tipo o escribe uno nuevo'),
            ({'capacidad': 0}, 'mayor o igual a 1'),
            ({'hora_cierre': '06:00'}, 'posterior a la de apertura'),
            ({'nombre': self.lab.nombre, 'ubicacion': self.lab.ubicacion}, 'Ya existe un espacio con ese nombre'),
        )
        for cambios, mensaje in casos:
            with self.subTest(mensaje):
                self.assertContains(self.guardar(reverse('crear_espacio'), **cambios), mensaje)
        self.assertEqual(Espacio.objects.count(), 2)

    def test_con_reservas_no_se_elimina(self):
        self.reservar(estado=Estado.CANCELADA)
        respuesta = self.client.post(reverse('eliminar_espacio', args=[self.lab.pk]), follow=True)
        self.assertContains(respuesta, 'Puedes desactivarlo')
        self.assertTrue(Espacio.objects.filter(pk=self.lab.pk).exists())


class Reporte(Caso):
    def setUp(self):
        self.entrar(self.admin)
        self.reservar(8, 10, Estado.APROBADA)
        self.reservar(10, 13, Estado.APROBADA)
        self.reservar(8, 10, Estado.RECHAZADA)
        self.reservar(8, 10, espacio=self.salon, dias=5, motivo='=1+1')

    def test_cuenta_por_estado_y_por_espacio(self):
        contexto = self.client.get(reverse('reporte')).context
        self.assertEqual({e['valor']: e['total'] for e in contexto['por_estado']},
                         {'PENDIENTE': 1, 'APROBADA': 2, 'RECHAZADA': 1, 'CANCELADA': 0})  # fmt: skip
        self.assertEqual(
            [(f['nombre'], f['estados'], f['total'], f['horas']) for f in contexto['por_espacio']],
            [(self.lab.nombre, [0, 2, 1, 0], 3, 5.0), (self.salon.nombre, [1, 0, 0, 0], 1, 0.0)],
        )

    def test_el_periodo_incluye_los_dos_extremos(self):
        for desde, hasta, total in ((dia(1), dia(1), 3), (dia(5), '', 1), ('', dia(4), 3), (dia(2), dia(4), 0)):
            with self.subTest(desde=desde, hasta=hasta):
                respuesta = self.client.get(reverse('reporte'), {'desde': desde, 'hasta': hasta})
                self.assertEqual(respuesta.context['total'], total)

    def test_el_archivo_se_abre_en_excel_sin_ejecutar_formulas(self):
        texto = self.client.get(reverse('exportar_reporte'), {'desde': dia(5)}).content.decode()
        self.assertTrue(texto.startswith('\ufeffEspacio;Ubicación;Fecha'))
        (fila,) = texto.splitlines()[1:]
        self.assertEqual(fila, f"Salón 204;Bloque 4;{dia(5):%d/%m/%Y};08:00;10:00;Pendiente;Ana Epieyú;;'=1+1")


class PanelDeDjango(Caso):
    def setUp(self):
        self.entrar(self.admin)

    def accion(self, nombre, *reservas):
        datos = {'action': nombre, '_selected_action': [r.pk for r in reservas]}
        return self.client.post(reverse('admin:reservas_reserva_changelist'), datos, follow=True)

    def test_todos_los_modelos_estan_registrados_y_abren(self):
        reserva = self.reservar()
        for modelo in apps.get_app_config('reservas').get_models():
            with self.subTest(modelo.__name__):
                self.assertTrue(admin.site.is_registered(modelo))
                base = f'admin:reservas_{modelo._meta.model_name}'
                self.assertEqual(self.client.get(reverse(f'{base}_changelist'), {'q': 'a'}).status_code, 200)
                self.assertEqual(self.client.get(reverse(f'{base}_add')).status_code, 200)
                if objeto := modelo.objects.first():
                    self.assertEqual(self.client.get(reverse(f'{base}_change', args=[objeto.pk])).status_code, 200)
        self.assertEstado(reserva, Estado.PENDIENTE)

    def test_aprobar_en_bloque_respeta_los_conflictos(self):
        primera, segunda = self.reservar(8, 10), self.reservar(9, 11, usuario=self.luis)
        respuesta = self.accion('aprobar', primera, segunda)
        self.assertContains(respuesta, 'Reservas aprobadas: 1.')
        self.assertContains(respuesta, 'ya está reservado de 08:00 a 10:00')
        self.assertEstado(primera, Estado.APROBADA)
        self.assertEstado(segunda, Estado.PENDIENTE)

    def test_rechazar_y_cancelar_en_bloque(self):
        una, otra = self.reservar(8, 10), self.reservar(12, 14, Estado.APROBADA)
        self.accion('rechazar', una)
        self.accion('cancelar', otra)
        self.assertEstado(una, Estado.RECHAZADA)
        self.assertEstado(otra, Estado.CANCELADA)
        self.assertEqual(otra.detalle.atendida_por, self.admin)
