from datetime import datetime, timedelta

from django import forms
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from .models import DetalleReserva, Espacio, Reserva, ServicioAdicional, TipoEspacio

HORA = {'type': 'time', 'step': 900}


class CampoFecha(forms.DateField):
    def __init__(self, **kwargs):
        super().__init__(widget=forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}), **kwargs)


class CampoHora(forms.TimeField):
    def __init__(self, **kwargs):
        super().__init__(widget=forms.TimeInput(format='%H:%M', attrs=HORA), **kwargs)


class HorarioForm(forms.Form):
    """Un día con su hora de inicio y de fin. Lo usan la consulta de disponibilidad y la reserva."""

    fecha = CampoFecha()
    hora_inicio = CampoHora(label='Desde')
    hora_fin = CampoHora(label='Hasta')

    def clean(self):
        datos = super().clean()
        fecha, desde, hasta = (datos.get(c) for c in ('fecha', 'hora_inicio', 'hora_fin'))
        if fecha and desde and hasta:
            if hasta <= desde:
                self.add_error('hora_fin', 'La hora de fin debe ser posterior a la de inicio.')
            else:
                datos['inicio'] = timezone.make_aware(datetime.combine(fecha, desde))
                datos['fin'] = timezone.make_aware(datetime.combine(fecha, hasta))
        return datos


class DisponibilidadForm(HorarioForm):
    personas = forms.IntegerField(min_value=1, required=False, label='Personas')
    tipo = forms.ModelChoiceField(TipoEspacio.objects.all(), required=False, empty_label='Cualquiera')


class ReservaForm(HorarioForm):
    usuario = forms.ModelChoiceField(
        get_user_model().objects.none(), label='Para quién', help_text='Puedes reservar en nombre de otra persona.'
    )
    espacio = forms.ModelChoiceField(Espacio.objects.none(), empty_label='Elige un espacio')
    asistentes = forms.IntegerField(min_value=1, required=False, label='Cuántas personas irán')
    motivo = forms.CharField(
        required=False,
        max_length=1000,
        widget=forms.Textarea(attrs={'rows': 3}),
        help_text='Opcional, pero ayuda a quien aprueba.',
    )
    servicios = forms.ModelMultipleChoiceField(
        ServicioAdicional.objects.all(),
        required=False,
        widget=forms.CheckboxSelectMultiple,
        label='Servicios adicionales',
    )
    field_order = ['usuario', 'espacio', 'fecha', 'hora_inicio', 'hora_fin', 'asistentes', 'motivo', 'servicios']

    def __init__(self, *args, persona, reserva=None, **kwargs):
        self.persona = persona
        self.reserva = reserva or Reserva(usuario=persona)
        if reserva:
            inicio, fin = timezone.localtime(reserva.fecha_hora_inicio), timezone.localtime(reserva.fecha_hora_fin)
            detalle = getattr(reserva, 'detalle', None)
            kwargs['initial'] = {
                'usuario': reserva.usuario_id,
                'espacio': reserva.espacio_id,
                'fecha': inicio.date(),
                'hora_inicio': inicio.time(),
                'hora_fin': fin.time(),
                'asistentes': detalle and detalle.asistentes,
                'motivo': detalle and detalle.motivo,
                'servicios': reserva.servicios_adicionales.all(),
            } | kwargs.get('initial', {})
        super().__init__(*args, **kwargs)
        self.fields['espacio'].queryset = (
            Espacio.objects.filter(activo=True) | Espacio.objects.filter(pk=self.reserva.espacio_id)
        ).select_related('tipo_espacio')
        self.fields['fecha'].widget.attrs['min'] = timezone.localdate().isoformat()
        if persona.is_staff:
            self.fields['usuario'].queryset = get_user_model().objects.filter(is_active=True).order_by('username')
            self.fields['usuario'].label_from_instance = lambda u: u.get_full_name() or u.username
            self.fields['usuario'].initial = self.reserva.usuario_id
        else:
            # El campo ni siquiera existe para un solicitante: nadie puede reservar a nombre de otro.
            del self.fields['usuario']
        if not self.fields['servicios'].queryset.exists():
            del self.fields['servicios']

    def clean(self):
        datos = super().clean()
        espacio, asistentes = datos.get('espacio'), datos.get('asistentes')
        if espacio and asistentes and asistentes > espacio.capacidad:
            self.add_error('asistentes', f'En {espacio.nombre} caben {espacio.capacidad} personas.')
        if 'inicio' in datos and datos['inicio'] <= timezone.now():
            self.add_error('hora_inicio' if datos['fecha'] == timezone.localdate() else 'fecha', 'Ese horario ya pasó.')
        if espacio and 'inicio' in datos:
            self._llenar(datos)
            try:
                self.reserva.full_clean()
            except ValidationError as error:
                self.add_error(None, error.messages)
        return datos

    def _llenar(self, datos):
        self.reserva.usuario = datos.get('usuario') or self.reserva.usuario
        self.reserva.espacio = datos['espacio']
        self.reserva.fecha_hora_inicio, self.reserva.fecha_hora_fin = datos['inicio'], datos['fin']

    @transaction.atomic
    def save(self):
        """Guarda la reserva. Nace aprobada si la hace un administrador o si el espacio no exige aprobación.

        Vuelve a comprobar todo con la reserva y el espacio bloqueados: mientras la persona llenaba el formulario,
        otra pudo quedarse con el horario o un administrador pudo responder la solicitud.
        """
        datos, reserva = self.cleaned_data, self.reserva
        nueva = reserva.pk is None
        if not nueva and not Reserva.objects.select_for_update().get(pk=reserva.pk).puede_editar(self.persona):
            raise ValidationError('Esta reserva cambió mientras la editabas. Vuelve a abrirla.')
        espacio = Espacio.objects.select_for_update().get(pk=reserva.espacio_id)
        reserva.clean()
        if not espacio.requiere_aprobacion or (nueva and self.persona.is_staff):
            reserva.estado = Reserva.Estado.APROBADA
        reserva.save()
        detalle = {'motivo': datos['motivo'].strip(), 'asistentes': datos['asistentes']}
        if nueva and self.persona.is_staff:
            detalle |= {'atendida_por': self.persona, 'atendida_en': timezone.now()}
        DetalleReserva.objects.update_or_create(reserva=reserva, defaults=detalle)
        if 'servicios' in datos:
            reserva.servicios_adicionales.set(datos['servicios'])
        return reserva


class EspacioForm(forms.ModelForm):
    tipo_nuevo = forms.CharField(
        max_length=100, required=False, label='O escribe un tipo nuevo', help_text='Solo si no está en la lista.'
    )

    class Meta:
        model = Espacio
        fields = [
            'nombre',
            'tipo_espacio',
            'tipo_nuevo',
            'ubicacion',
            'capacidad',
            'hora_apertura',
            'hora_cierre',
            'requiere_aprobacion',
            'activo',
        ]
        widgets = {c: forms.TimeInput(format='%H:%M', attrs=HORA) for c in ('hora_apertura', 'hora_cierre')}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['tipo_espacio'].required = False
        self.fields['tipo_espacio'].empty_label = 'Elige un tipo'
        self.order_fields(self.Meta.fields)

    def clean(self):
        datos = super().clean()
        nuevo = (datos.get('tipo_nuevo') or '').strip()
        if nuevo:
            datos['tipo_espacio'] = TipoEspacio.objects.filter(nombre__iexact=nuevo).first() or TipoEspacio(
                nombre=nuevo
            )
        elif not datos.get('tipo_espacio') and 'tipo_espacio' not in self.errors:
            self.add_error('tipo_espacio', 'Elige un tipo o escribe uno nuevo.')
        return datos

    def _post_clean(self):
        # El tipo nuevo todavía no existe en la base de datos: se valida aparte y se guarda en save().
        tipo = self.cleaned_data.get('tipo_espacio')
        self._tipo_sin_guardar = tipo if tipo is not None and tipo.pk is None else None
        if self._tipo_sin_guardar:
            del self.cleaned_data['tipo_espacio']
        super()._post_clean()

    @transaction.atomic
    def save(self, commit=True):
        if self._tipo_sin_guardar:
            self._tipo_sin_guardar.save()
            self.instance.tipo_espacio = self._tipo_sin_guardar
        return super().save(commit)


class ReporteForm(forms.Form):
    desde = CampoFecha(required=False)
    hasta = CampoFecha(required=False)

    def clean(self):
        datos = super().clean()
        if datos.get('desde') and datos.get('hasta') and datos['hasta'] < datos['desde']:
            self.add_error('hasta', 'Debe ser posterior a la fecha inicial.')
        return datos

    def filtrar(self, reservas):
        """Aplica el periodo. Un formulario con errores no filtra nada."""
        datos = self.cleaned_data if self.is_valid() else {}
        for campo, dias, filtro in (('desde', 0, 'fecha_hora_inicio__gte'), ('hasta', 1, 'fecha_hora_inicio__lt')):
            if fecha := datos.get(campo):
                medianoche = datetime.combine(fecha + timedelta(days=dias), datetime.min.time())
                reservas = reservas.filter(**{filtro: timezone.make_aware(medianoche)})
        return reservas
