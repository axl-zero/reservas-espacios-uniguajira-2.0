"""Correos al solicitante. Si el envío falla, la reserva ya quedó guardada: se anota el error y se sigue."""

import logging

from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction
from django.utils import timezone
from django.utils.formats import date_format

registro = logging.getLogger(__name__)


def avisar(reserva, hecho, enlace):
    """Cuenta al solicitante qué pasó con su reserva: aprobada, rechazada, cancelada o cambiada."""
    if not reserva.usuario.email:
        return
    fecha = date_format(timezone.localtime(reserva.fecha_hora_inicio), 'l j \\d\\e F').lower()
    lineas = [f'Tu reserva de {reserva.espacio.nombre} para el {fecha}, {reserva.horario}, fue {hecho}.']
    if respuesta := reserva.detalle.observaciones_admin:
        lineas += ['', f'Respuesta: {respuesta}']
    lineas += ['', f'Puedes verla en {enlace}']

    def enviar():
        try:
            send_mail(
                f'Reserva {hecho}: {reserva.espacio.nombre}',
                '\n'.join(lineas),
                settings.DEFAULT_FROM_EMAIL,
                [reserva.usuario.email],
            )
        except Exception:
            registro.exception('No se pudo avisar por correo de la reserva %s', reserva.pk)

    transaction.on_commit(enviar)  # cuando el cambio ya está guardado de verdad
