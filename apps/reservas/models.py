"""Modelos del sistema y sus reglas: qué horario es válido y quién puede cambiar el estado de una reserva."""

from datetime import datetime, time, timedelta

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models, transaction
from django.utils import timezone

DURACION_MINIMA = timedelta(minutes=15)


class TipoEspacio(models.Model):
    nombre = models.CharField(max_length=100, unique=True)
    descripcion = models.TextField('descripción', blank=True, default='')

    class Meta:
        ordering = ['nombre']
        verbose_name = 'tipo de espacio'
        verbose_name_plural = 'tipos de espacio'

    def __str__(self):
        return self.nombre


class Espacio(models.Model):
    nombre = models.CharField(max_length=100)
    ubicacion = models.CharField('ubicación', max_length=200, help_text='Por ejemplo: Bloque 5, segundo piso.')
    capacidad = models.PositiveIntegerField(validators=[MinValueValidator(1)], help_text='Personas que caben.')
    # PROTECT: borrar un tipo no debe llevarse por delante sus espacios y todas sus reservas.
    tipo_espacio = models.ForeignKey(
        TipoEspacio, on_delete=models.PROTECT, related_name='espacios', verbose_name='tipo de espacio'
    )
    hora_apertura = models.TimeField('abre a las', default=time(6))
    hora_cierre = models.TimeField('cierra a las', default=time(22))
    requiere_aprobacion = models.BooleanField(
        'un administrador debe aprobar cada reserva',
        default=True,
        help_text='Si lo desmarcas, la reserva queda aprobada al momento cuando el horario está libre.',
    )
    activo = models.BooleanField('se puede reservar', default=True)

    class Meta:
        ordering = ['tipo_espacio__nombre', 'nombre']
        constraints = [
            models.UniqueConstraint(
                fields=['nombre', 'ubicacion'],
                name='espacio_unico_por_ubicacion',
                violation_error_message='Ya existe un espacio con ese nombre en esa ubicación.',
            ),
            models.CheckConstraint(condition=models.Q(capacidad__gte=1), name='espacio_capacidad_positiva'),
            models.CheckConstraint(
                condition=models.Q(hora_cierre__gt=models.F('hora_apertura')),
                name='espacio_cierra_despues_de_abrir',
                violation_error_message='La hora de cierre debe ser posterior a la de apertura.',
            ),
        ]

    def __str__(self):
        return f'{self.nombre} ({self.ubicacion})'


class ReservaQuerySet(models.QuerySet):
    def aprobadas(self):
        return self.filter(estado=Reserva.Estado.APROBADA)

    def pendientes(self):
        return self.filter(estado=Reserva.Estado.PENDIENTE)

    def activas(self):
        return self.filter(estado__in=Reserva.ACTIVAS)

    def por_responder(self):
        """Pendientes cuyo horario todavía no ha pasado."""
        return self.pendientes().filter(fecha_hora_fin__gt=timezone.now())

    def solapadas(self, inicio, fin):
        """Las que comparten al menos un minuto con ese horario. Terminar a las 10 y empezar a las 10 no choca."""
        return self.filter(fecha_hora_inicio__lt=fin, fecha_hora_fin__gt=inicio)

    def del_dia(self, fecha):
        inicio = timezone.make_aware(datetime.combine(fecha, time.min))
        return self.solapadas(inicio, inicio + timedelta(days=1))

    def con_datos(self):
        return self.select_related('usuario', 'espacio__tipo_espacio', 'detalle')


class Reserva(models.Model):
    class Estado(models.TextChoices):
        PENDIENTE = 'PENDIENTE', 'Pendiente'
        APROBADA = 'APROBADA', 'Aprobada'
        RECHAZADA = 'RECHAZADA', 'Rechazada'
        CANCELADA = 'CANCELADA', 'Cancelada'

    ACTIVAS = (Estado.PENDIENTE, Estado.APROBADA)

    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='reservas')
    # PROTECT: un espacio con historial se desactiva, no se borra.
    espacio = models.ForeignKey(Espacio, on_delete=models.PROTECT, related_name='reservas')
    fecha_hora_inicio = models.DateTimeField('inicio')
    fecha_hora_fin = models.DateTimeField('fin')
    estado = models.CharField(max_length=20, choices=Estado, default=Estado.PENDIENTE)
    creada_en = models.DateTimeField('solicitada', auto_now_add=True)

    objects = ReservaQuerySet.as_manager()

    class Meta:
        ordering = ['fecha_hora_inicio']
        indexes = [models.Index(fields=['espacio', 'estado', 'fecha_hora_inicio'], name='reserva_por_horario')]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(fecha_hora_fin__gt=models.F('fecha_hora_inicio')),
                name='reserva_termina_despues_de_empezar',
                violation_error_message='La hora de fin debe ser posterior a la de inicio.',
            ),
        ]

    def __str__(self):
        inicio = timezone.localtime(self.fecha_hora_inicio)
        return f'{self.espacio.nombre}, {inicio:%d/%m/%Y %H:%M}, {self.usuario}'

    # Reglas del horario ---------------------------------------------------------

    def clean(self):
        inicio, fin = self.fecha_hora_inicio, self.fecha_hora_fin
        if not (inicio and fin and self.espacio_id) or fin <= inicio:
            return  # Falta un dato o está al revés: ya lo dicen su campo y la restricción de Meta.
        if fin - inicio < DURACION_MINIMA:
            raise ValidationError('La reserva debe durar al menos 15 minutos.')
        desde, hasta = timezone.localtime(inicio), timezone.localtime(fin)
        if desde.date() != hasta.date():
            raise ValidationError('La reserva debe empezar y terminar el mismo día.')
        espacio = self.espacio
        if desde.time() < espacio.hora_apertura or hasta.time() > espacio.hora_cierre:
            raise ValidationError(
                f'{espacio.nombre} abre de {espacio.hora_apertura:%H:%M} a {espacio.hora_cierre:%H:%M}.'
            )
        if self.estado in self.ACTIVAS and (choque := self.choques().first()):
            raise ValidationError(f'{espacio.nombre} ya está reservado {choque.horario}.')

    def choques(self):
        """Reservas aprobadas del mismo espacio que ocupan parte de este horario."""
        return (
            Reserva.objects.aprobadas()
            .filter(espacio_id=self.espacio_id)
            .solapadas(self.fecha_hora_inicio, self.fecha_hora_fin)
            .exclude(pk=self.pk)
        )

    @property
    def horario(self):
        inicio, fin = timezone.localtime(self.fecha_hora_inicio), timezone.localtime(self.fecha_hora_fin)
        return f'de {inicio:%H:%M} a {fin:%H:%M}'

    # Cambios de estado ----------------------------------------------------------
    #
    # Cada cambio bloquea la reserva y su espacio antes de comprobar nada. Si dos administradores aprueban a la
    # vez dos solicitudes que se cruzan, la segunda espera a la primera y encuentra el horario ocupado.

    def _bloquear(self):
        Reserva.objects.select_for_update().get(pk=self.pk)
        self.refresh_from_db()
        Espacio.objects.select_for_update().get(pk=self.espacio_id)

    def _atender(self, estado, quien, observaciones):
        self.estado = estado
        self.save(update_fields=['estado'])
        datos = {'atendida_por': quien, 'atendida_en': timezone.now()}
        if observaciones:
            datos['observaciones_admin'] = observaciones
        DetalleReserva.objects.update_or_create(reserva=self, defaults=datos)

    @transaction.atomic
    def aprobar(self, quien, observaciones=''):
        self._bloquear()
        if self.estado != self.Estado.PENDIENTE:
            raise ValidationError(f'Esta solicitud ya está {self.get_estado_display().lower()}.')
        if self.vencida:
            raise ValidationError('Ese horario ya pasó. Solo puedes rechazar la solicitud.')
        self.clean()
        self._atender(self.Estado.APROBADA, quien, observaciones)

    @transaction.atomic
    def rechazar(self, quien, observaciones=''):
        self._bloquear()
        if self.estado != self.Estado.PENDIENTE:
            raise ValidationError(f'Esta solicitud ya está {self.get_estado_display().lower()}.')
        self._atender(self.Estado.RECHAZADA, quien, observaciones)

    @transaction.atomic
    def cancelar(self, quien, observaciones=''):
        self._bloquear()
        if not self.puede_cancelar(quien):
            raise ValidationError('Esta reserva ya no se puede cancelar.')
        self._atender(self.Estado.CANCELADA, quien, observaciones)

    # Permisos -------------------------------------------------------------------

    @property
    def ya_empezo(self):
        return self.fecha_hora_inicio <= timezone.now()

    @property
    def vencida(self):
        """Pasó la hora y nadie respondió la solicitud."""
        return self.estado == self.Estado.PENDIENTE and self.fecha_hora_fin <= timezone.now()

    def puede_ver(self, persona):
        return persona.is_staff or persona == self.usuario

    def puede_editar(self, persona):
        """El solicitante corrige mientras espera respuesta. El administrador, también una ya aprobada."""
        if self.ya_empezo:
            return False
        if persona.is_staff:
            return self.estado in self.ACTIVAS
        return persona == self.usuario and self.estado == self.Estado.PENDIENTE

    def puede_cancelar(self, persona):
        if self.estado not in self.ACTIVAS:
            return False
        return persona.is_staff or (persona == self.usuario and not self.ya_empezo)


class DetalleReserva(models.Model):
    """Lo que acompaña a la solicitud y la respuesta del administrador. Hay uno por reserva."""

    reserva = models.OneToOneField(Reserva, on_delete=models.CASCADE, related_name='detalle')
    motivo = models.TextField(blank=True, default='')
    asistentes = models.PositiveIntegerField(null=True, blank=True, validators=[MinValueValidator(1)])
    observaciones_admin = models.TextField('respuesta del administrador', blank=True, default='')
    atendida_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='reservas_atendidas'
    )
    atendida_en = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = 'detalle de reserva'
        verbose_name_plural = 'detalles de reserva'

    def __str__(self):
        return f'Detalle de {self.reserva}'


class ServicioAdicional(models.Model):
    nombre = models.CharField(max_length=100, unique=True)
    descripcion = models.TextField('descripción', blank=True, default='')
    reservas = models.ManyToManyField(Reserva, related_name='servicios_adicionales', blank=True)

    class Meta:
        ordering = ['nombre']
        verbose_name = 'servicio adicional'
        verbose_name_plural = 'servicios adicionales'

    def __str__(self):
        return self.nombre
