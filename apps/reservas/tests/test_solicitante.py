"""Lo que puede y no puede hacer un usuario solicitante."""

from datetime import timezone

from django.urls import reverse

from apps.reservas.models import Reserva, ServicioAdicional

from .base import Caso, Estado, dia


class Entrada(Caso):
    PRIVADAS = ('agenda', 'disponibilidad', 'mis_reservas', 'crear_reserva', 'espacios', 'solicitudes', 'reporte')

    def test_sin_entrar_solo_se_ve_la_portada(self):
        self.reservar(estado=Estado.APROBADA, dias=0)
        respuesta = self.client.get('/')
        self.assertContains(respuesta, 'Crear cuenta')
        self.assertNotContains(respuesta, 'Epieyú')
        for nombre in self.PRIVADAS:
            with self.subTest(nombre):
                self.assertRedirects(self.client.get(reverse(nombre)), f'/accounts/login/?next={reverse(nombre)}')

    def test_un_solicitante_no_entra_a_la_administracion(self):
        reserva = self.reservar()
        self.entrar(self.ana)
        rutas = [reverse(n) for n in ('solicitudes', 'reporte', 'exportar_reporte', 'crear_espacio')]
        rutas += [reverse('editar_espacio', args=[self.lab.pk])]
        for ruta in rutas:
            with self.subTest(ruta):
                self.assertContains(self.client.get(ruta), 'No tienes permiso', status_code=403)
                self.assertEqual(self.client.post(ruta, {'nombre': 'X'}).status_code, 403)
        for nombre, objeto in (
            ('decidir_reserva', reserva),
            ('eliminar_reserva', reserva),
            ('eliminar_espacio', self.salon),
        ):
            with self.subTest(nombre):
                self.assertEqual(
                    self.client.post(reverse(nombre, args=[objeto.pk]), {'decision': 'aprobar'}).status_code, 403
                )
        self.assertEstado(reserva, Estado.PENDIENTE)

    def test_registro_con_nombre_y_entrada_con_correo(self):
        clave = 'una-clave-larga-73'
        datos = {'first_name': 'Eva', 'last_name': 'Uriana', 'username': 'eva', 'email': 'eva@example.com'}
        self.client.post(reverse('account_signup'), datos | {'password1': clave, 'password2': clave})
        self.assertContains(self.client.get('/'), 'Eva Uriana')
        self.client.post(reverse('account_logout'))
        respuesta = self.client.post(reverse('account_login'), {'login': 'eva@example.com', 'password': clave})
        self.assertRedirects(respuesta, '/')

    def test_sin_credenciales_no_aparecen_google_ni_github(self):
        respuesta = self.client.get(reverse('account_login'))
        self.assertNotContains(respuesta, 'Google')
        self.assertNotContains(respuesta, 'GitHub')

    def test_todas_las_paginas_llevan_la_politica_de_contenido(self):
        self.assertIn("default-src 'self'", self.client.get('/').headers['Content-Security-Policy'])


class Solicitar(Caso):
    def setUp(self):
        self.entrar(self.ana)

    def enviar(self, ruta=None, **cambios):
        datos = {
            'espacio': self.lab.pk,
            'fecha': dia(1),
            'hora_inicio': '08:00',
            'hora_fin': '10:00',
            'motivo': 'Clase',
        }
        return self.client.post(ruta or reverse('crear_reserva'), datos | cambios)

    def test_queda_pendiente_y_a_su_nombre_aunque_envie_otra_cosa(self):
        self.enviar(usuario=self.luis.pk, estado='APROBADA')
        reserva = Reserva.objects.get()
        self.assertEqual((reserva.usuario, reserva.estado), (self.ana, Estado.PENDIENTE))
        self.assertEqual(reserva.detalle.motivo, 'Clase')
        self.assertIsNone(reserva.detalle.atendida_por)

    def test_se_guarda_la_hora_de_colombia(self):
        self.enviar()
        self.assertEqual(Reserva.objects.get().fecha_hora_inicio.astimezone(timezone.utc).hour, 13)

    def test_un_espacio_sin_aprobacion_queda_reservado_al_momento(self):
        self.enviar(espacio=self.salon.pk)
        self.assertEqual(Reserva.objects.get().estado, Estado.APROBADA)

    def test_errores_que_se_explican_sin_guardar_nada(self):
        self.reservar(12, 14, Estado.APROBADA, usuario=self.luis)
        self.salon.activo = False
        self.salon.save()
        casos = (
            ({'fecha': '', 'hora_inicio': '', 'hora_fin': ''}, 'Este campo es obligatorio'),
            ({'fecha': '2026-02-31'}, 'fecha válida'),
            ({'hora_fin': '07:00'}, 'posterior a la de inicio'),
            ({'fecha': dia(-1)}, 'Ese horario ya pasó'),
            ({'hora_inicio': '13:00', 'hora_fin': '15:00'}, 'ya está reservado de 12:00 a 14:00'),
            ({'hora_inicio': '05:00'}, 'abre de 06:00 a 22:00'),
            ({'asistentes': 31}, 'caben 30 personas'),
            ({'espacio': self.salon.pk}, 'opción válida'),
        )
        for cambios, mensaje in casos:
            with self.subTest(mensaje):
                self.assertContains(self.enviar(**cambios), mensaje)
        self.assertEqual(Reserva.objects.count(), 1)

    def test_el_formulario_llega_lleno_desde_la_agenda(self):
        respuesta = self.client.get(
            reverse('crear_reserva'), {'espacio': self.lab.pk, 'fecha': dia(2), 'hora_inicio': '09:00', 'usuario': 1}
        )
        self.assertContains(respuesta, 'value="09:00"')
        self.assertContains(respuesta, f'value="{dia(2)}"')
        self.assertContains(respuesta, f'<option value="{self.lab.pk}" selected>')

    def test_servicios_adicionales(self):
        proyector = ServicioAdicional.objects.create(nombre='Proyector')
        self.enviar(servicios=[proyector.pk])
        self.assertEqual(list(Reserva.objects.get().servicios_adicionales.all()), [proyector])

    def test_corrige_su_solicitud_mientras_espera(self):
        reserva = self.reservar(8, 10)
        self.enviar(
            reverse('editar_reserva', args=[reserva.pk]), hora_inicio='09:00', hora_fin='11:00', motivo='Taller'
        )
        reserva = Reserva.objects.get()
        self.assertEqual(reserva.horario, 'de 09:00 a 11:00')
        self.assertEqual((reserva.estado, reserva.detalle.motivo), (Estado.PENDIENTE, 'Taller'))

    def test_no_toca_lo_que_no_le_corresponde(self):
        ajena, aprobada = self.reservar(usuario=self.luis), self.reservar(12, 14, Estado.APROBADA)
        self.assertEqual(self.client.get(reverse('reserva', args=[ajena.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse('cancelar_reserva', args=[ajena.pk])).status_code, 403)
        for reserva in (ajena, aprobada):
            self.assertEqual(self.enviar(reverse('editar_reserva', args=[reserva.pk])).status_code, 403)
        self.assertEstado(ajena, Estado.PENDIENTE)

    def test_cancela_la_suya(self):
        reserva = self.reservar(estado=Estado.APROBADA)
        ruta = reverse('cancelar_reserva', args=[reserva.pk])
        self.assertEqual(self.client.get(ruta).status_code, 405)
        self.assertContains(self.client.post(ruta, follow=True), 'Reserva cancelada')
        self.assertEstado(reserva, Estado.CANCELADA)

    def test_mis_reservas_separa_lo_que_viene_de_lo_que_paso(self):
        proxima, pasada = self.reservar(), self.reservar(dias=-2, estado=Estado.APROBADA)
        self.reservar(usuario=self.luis)
        contexto = self.client.get(reverse('mis_reservas')).context
        self.assertEqual(list(contexto['proximas']), [proxima])
        self.assertEqual(list(contexto['pagina']), [pasada])


class Consultar(Caso):
    def setUp(self):
        self.entrar(self.ana)

    def consultar(self, **cambios):
        datos = {'fecha': dia(1), 'hora_inicio': '08:00', 'hora_fin': '10:00'}
        return self.client.get(reverse('disponibilidad'), datos | cambios)

    def test_separa_libres_de_ocupados(self):
        self.reservar(9, 11, Estado.APROBADA)
        contexto = self.consultar().context
        self.assertEqual(contexto['libres'], [self.salon])
        self.assertEqual(contexto['ocupados'], [(self.lab, 'Reservado de 09:00 a 11:00')])

    def test_avisa_si_alguien_ya_lo_pidio(self):
        self.reservar(9, 11)
        self.assertContains(self.consultar(), 'Alguien ya lo solicitó', count=1)

    def test_filtra_por_capacidad_y_respeta_el_horario_de_apertura(self):
        self.assertEqual(self.consultar(personas=40).context['libres'], [self.salon])
        self.assertEqual(self.consultar(hora_inicio='05:00').context['libres'], [])

    def test_no_responde_a_un_horario_al_reves(self):
        respuesta = self.consultar(hora_fin='07:00')
        self.assertContains(respuesta, 'posterior a la de inicio')
        self.assertNotIn('libres', respuesta.context)

    def test_la_agenda_no_revela_quien_reservo(self):
        self.reservar(8, 10, Estado.APROBADA, usuario=self.luis, motivo='Asunto privado')
        self.reservar(12, 14)
        respuesta = self.client.get(reverse('agenda'), {'fecha': dia(1)})
        self.assertContains(respuesta, 'Reservado')
        self.assertContains(respuesta, 'Tu reserva')
        for secreto in ('Pushaina', 'Asunto privado'):
            self.assertNotContains(respuesta, secreto)
        self.entrar(self.admin)
        self.assertContains(self.client.get(reverse('agenda'), {'fecha': dia(1)}), 'Luis Pushaina')

    def test_una_fecha_imposible_muestra_hoy(self):
        for fecha in ('2026-02-31', 'hola', ''):
            with self.subTest(fecha):
                self.assertEqual(self.client.get(reverse('agenda'), {'fecha': fecha}).context['fecha'], dia(0))

    def test_el_formulario_consulta_el_dia_mientras_se_llena(self):
        reserva = self.reservar(8, 10, Estado.APROBADA)
        ruta = reverse('dia_espacio', args=[self.lab.pk])
        datos = {'fecha': dia(1), 'hora_inicio': '09:00', 'hora_fin': '11:00'}
        self.assertContains(self.client.get(ruta, datos), 'ya está reservado')
        self.assertContains(self.client.get(ruta, datos | {'excluir': reserva.pk}), 'Libre en ese horario')
        self.assertContains(self.client.get(ruta, {'fecha': dia(1)}), 'Elige la hora')

    def test_un_espacio_desactivado_no_se_ofrece(self):
        self.lab.activo = False
        self.lab.save()
        self.assertNotContains(self.client.get(reverse('espacios')), self.lab.nombre)
        self.assertEqual(self.client.get(reverse('espacio', args=[self.lab.pk])).status_code, 403)
        self.assertEqual(self.consultar().context['libres'], [self.salon])
