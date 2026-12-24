import csv
from datetime import timedelta
from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db.models import Case, Count, DurationField, ExpressionWrapper, F, ProtectedError, Q, Sum, When
from django.http import HttpResponse, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.views.decorators.http import require_POST

from . import tablero
from .avisos import avisar
from .forms import DisponibilidadForm, EspacioForm, HorarioForm, ReporteForm, ReservaForm
from .models import Espacio, Reserva

Estado = Reserva.Estado


def solo_administradores(vista):
    """Pide entrar si hace falta y responde 403 a quien entró sin ser administrador."""

    @wraps(vista)
    @login_required
    def envoltura(request, *args, **kwargs):
        if not request.user.is_staff:
            raise PermissionDenied
        return vista(request, *args, **kwargs)

    return envoltura


def fecha_pedida(request):
    try:
        return parse_date(request.GET.get('fecha', '')) or timezone.localdate()
    except ValueError:  # 2026-02-31 tiene forma de fecha, pero no existe
        return timezone.localdate()


# Consulta -------------------------------------------------------------------------


def inicio(request):
    if request.user.is_authenticated:
        return agenda(request)
    return render(request, 'reservas/portada.html', {'tablero': tablero.de_muestra()})


@login_required
def agenda(request):
    fecha, hoy = fecha_pedida(request), timezone.localdate()
    contexto = {
        'fecha': fecha,
        'hoy': hoy,
        'anterior': fecha - timedelta(days=1),
        'siguiente': fecha + timedelta(days=1),
        'tablero': tablero.del_dia(fecha, request.user),
    }
    if fecha == hoy:
        contexto['libres'], contexto['total'] = tablero.libres_ahora()
        contexto['proxima'] = (
            request.user.reservas.aprobadas().filter(fecha_hora_fin__gt=timezone.now()).con_datos().first()
        )
    return render(request, 'reservas/agenda.html', contexto)


@login_required
def disponibilidad(request):
    form = DisponibilidadForm(request.GET or None, initial={'fecha': timezone.localdate()})
    contexto = {'form': form}
    if form.is_valid():
        datos = form.cleaned_data
        espacios = Espacio.objects.filter(activo=True).select_related('tipo_espacio')
        if datos['personas']:
            espacios = espacios.filter(capacidad__gte=datos['personas'])
        if datos['tipo']:
            espacios = espacios.filter(tipo_espacio=datos['tipo'])
        cruzadas = Reserva.objects.solapadas(datos['inicio'], datos['fin'])
        ocupacion = {r.espacio_id: r for r in cruzadas.aprobadas().order_by('-fecha_hora_inicio')}
        pedidos = set(cruzadas.pendientes().values_list('espacio', flat=True))
        libres, ocupados = [], []
        for e in espacios:
            if datos['hora_inicio'] < e.hora_apertura or datos['hora_fin'] > e.hora_cierre:
                ocupados.append((e, f'Abre de {e.hora_apertura:%H:%M} a {e.hora_cierre:%H:%M}'))
            elif choque := ocupacion.get(e.pk):
                ocupados.append((e, f'Reservado {choque.horario}'))
            else:
                e.pedido = e.pk in pedidos  # todavía libre, pero alguien ya lo solicitó
                libres.append(e)
        contexto |= {
            'consultado': True,
            'libres': libres,
            'ocupados': ocupados,
            'pasado': datos['inicio'] <= timezone.now(),
        }
    return render(request, 'reservas/disponibilidad.html', contexto)


# Reservas -------------------------------------------------------------------------


@login_required
def mis_reservas(request):
    ahora = timezone.now()
    todas = request.user.reservas.con_datos()
    return render(
        request,
        'reservas/mis_reservas.html',
        {
            'proximas': todas.filter(fecha_hora_fin__gt=ahora, estado__in=Reserva.ACTIVAS),
            'pagina': Paginator(
                todas.exclude(fecha_hora_fin__gt=ahora, estado__in=Reserva.ACTIVAS).order_by('-fecha_hora_inicio'), 20
            ).get_page(request.GET.get('pagina')),
        },
    )


def _guardar_reserva(request, reserva=None):
    inicial = {} if reserva else {k: v for k, v in request.GET.items() if k in ReservaForm.field_order}
    form = ReservaForm(request.POST or None, persona=request.user, reserva=reserva, initial=inicial)
    if form.is_valid():
        try:
            guardada = form.save()
        except ValidationError as error:  # algo cambió mientras se llenaba el formulario
            form.add_error(None, error.messages)
        else:
            if reserva and guardada.usuario != request.user:
                avisar(guardada, 'cambiada', _enlace(request, guardada))
            messages.success(request, _resultado(guardada, nueva=reserva is None))
            return redirect('reserva', guardada.pk)
    return render(request, 'reservas/formulario_reserva.html', {'form': form, 'reserva': reserva})


def _resultado(reserva, nueva):
    if not nueva:
        return 'Cambios guardados.'
    if reserva.estado == Estado.APROBADA:
        return 'Reserva aprobada. El horario ya quedó apartado.'
    return 'Solicitud enviada. Un administrador debe aprobarla.'


@login_required
def crear_reserva(request):
    return _guardar_reserva(request)


@login_required
def editar_reserva(request, pk):
    reserva = get_object_or_404(Reserva.objects.con_datos(), pk=pk)
    if not reserva.puede_editar(request.user):
        raise PermissionDenied
    return _guardar_reserva(request, reserva)


@login_required
def reserva(request, pk):
    reserva = get_object_or_404(Reserva.objects.con_datos(), pk=pk)
    if not reserva.puede_ver(request.user):
        raise PermissionDenied
    activa = reserva.estado == Estado.PENDIENTE
    return render(
        request,
        'reservas/reserva.html',
        {
            'reserva': reserva,
            'puede_editar': reserva.puede_editar(request.user),
            # A una solicitud ajena el administrador le responde; cancelar es para las que ya aprobó.
            'puede_cancelar': reserva.puede_cancelar(request.user)
            and (reserva.usuario == request.user or reserva.estado == Estado.APROBADA),
            'puede_eliminar': request.user.is_staff and reserva.estado not in Reserva.ACTIVAS,
            'choque': reserva.choques().first() if activa else None,
            'rivales': _rivales(reserva).count() if activa and request.user.is_staff else 0,
        },
    )


def _rivales(reserva):
    """Otras solicitudes sin responder que piden el mismo espacio a la misma hora."""
    return (
        Reserva.objects.pendientes()
        .filter(espacio=reserva.espacio_id)
        .solapadas(reserva.fecha_hora_inicio, reserva.fecha_hora_fin)
        .exclude(pk=reserva.pk)
    )


@login_required
@require_POST
def cancelar_reserva(request, pk):
    reserva = get_object_or_404(Reserva.objects.con_datos(), pk=pk)
    if not reserva.puede_ver(request.user):
        raise PermissionDenied
    try:
        reserva.cancelar(request.user, request.POST.get('observaciones', '').strip())
    except ValidationError as error:
        messages.error(request, error.messages[0])
    else:
        if reserva.usuario != request.user:
            avisar(reserva, 'cancelada', _enlace(request, reserva))
        messages.success(request, 'Reserva cancelada. El horario quedó libre.')
    return redirect('reserva', pk)


def _enlace(request, reserva):
    return request.build_absolute_uri(reverse('reserva', args=[reserva.pk]))


# Administración -------------------------------------------------------------------


@solo_administradores
def solicitudes(request):
    estado = request.GET.get('estado', Estado.PENDIENTE)
    reservas = Reserva.objects.con_datos()
    if estado in Estado.values:
        reservas = reservas.filter(estado=estado)
    if texto := request.GET.get('buscar', '').strip():
        reservas = reservas.filter(
            Q(usuario__username__icontains=texto)
            | Q(usuario__first_name__icontains=texto)
            | Q(usuario__last_name__icontains=texto)
            | Q(espacio__nombre__icontains=texto)
            | Q(detalle__motivo__icontains=texto)
        )
    if estado == Estado.PENDIENTE:
        # De la más próxima a la más lejana. Las que pasaron sin respuesta quedan al final.
        ya_paso = Case(When(fecha_hora_fin__lte=timezone.now(), then=1), default=0)
        reservas = reservas.order_by(ya_paso, 'fecha_hora_inicio')
    else:
        reservas = reservas.order_by('-fecha_hora_inicio')
    pagina = Paginator(reservas, 20).get_page(request.GET.get('pagina'))
    if estado == Estado.PENDIENTE:
        for r in pagina:
            r.choque, r.rivales = r.choques().first(), _rivales(r).count()
    return render(
        request,
        'reservas/solicitudes.html',
        {'pagina': pagina, 'estado': estado, 'estados': Estado.choices, 'buscar': texto},
    )


@solo_administradores
@require_POST
def decidir_reserva(request, pk):
    reserva = get_object_or_404(Reserva.objects.con_datos(), pk=pk)
    responder = {'aprobar': reserva.aprobar, 'rechazar': reserva.rechazar}.get(request.POST.get('decision'))
    if responder is None:
        return HttpResponseBadRequest('Falta decir si se aprueba o se rechaza.')
    try:
        responder(request.user, request.POST.get('observaciones', '').strip())
    except ValidationError as error:
        messages.error(request, error.messages[0])
    else:
        hecho = reserva.get_estado_display().lower()
        avisar(reserva, hecho, _enlace(request, reserva))
        messages.success(request, f'Reserva {hecho}: {reserva}.')
    return redirect('solicitudes') if request.POST.get('volver') == 'solicitudes' else redirect('reserva', pk)


@solo_administradores
@require_POST
def eliminar_reserva(request, pk):
    reserva = get_object_or_404(Reserva, pk=pk)
    if reserva.estado in Reserva.ACTIVAS:
        messages.error(request, 'Cancela la reserva antes de eliminarla, para que el solicitante se entere.')
        return redirect('reserva', pk)
    reserva.delete()
    messages.success(request, 'Reserva eliminada.')
    return redirect('solicitudes')


# Espacios -------------------------------------------------------------------------


@login_required
def espacios(request):
    lista = Espacio.objects.select_related('tipo_espacio')
    if not request.user.is_staff:
        lista = lista.filter(activo=True)
    return render(request, 'reservas/espacios.html', {'espacios': lista})


@login_required
def espacio(request, pk):
    espacio = get_object_or_404(Espacio.objects.select_related('tipo_espacio'), pk=pk)
    if not espacio.activo and not request.user.is_staff:
        raise PermissionDenied
    desde = fecha_pedida(request)
    return render(
        request,
        'reservas/espacio.html',
        {
            'espacio': espacio,
            'fecha': desde,
            'hoy': timezone.localdate(),
            'anterior': desde - timedelta(days=7),
            'siguiente': desde + timedelta(days=7),
            'tablero': tablero.de_la_semana(espacio, desde, request.user),
            'usada': request.user.is_staff and espacio.reservas.exists(),
        },
    )


@login_required
def dia_espacio(request, pk):
    """Fragmento que acompaña al formulario: cómo está ese día y si el horario escrito está libre."""
    espacio = get_object_or_404(Espacio, pk=pk, activo=True)
    fecha, horario = fecha_pedida(request), HorarioForm(request.GET)
    contexto = {'espacio': espacio, 'tablero': tablero.de_la_semana(espacio, fecha, request.user, dias=1)}
    if horario.is_valid():
        excluir = request.GET.get('excluir', '')
        prueba = Reserva(
            pk=int(excluir) if excluir.isdecimal() else None,
            espacio=espacio,
            fecha_hora_inicio=horario.cleaned_data['inicio'],
            fecha_hora_fin=horario.cleaned_data['fin'],
        )
        contexto['tablero'].filas[0].bloques.append(tablero.elegido(prueba.fecha_hora_inicio, prueba.fecha_hora_fin))
        try:
            prueba.clean()
            contexto['libre'] = True
        except ValidationError as error:
            contexto['problema'] = error.messages[0]
    return render(request, 'reservas/_dia.html', contexto)


def _guardar_espacio(request, espacio=None):
    form = EspacioForm(request.POST or None, instance=espacio)
    if form.is_valid():
        guardado = form.save()
        messages.success(request, f'{guardado.nombre} quedó guardado.')
        return redirect('espacio', guardado.pk)
    return render(request, 'reservas/formulario_espacio.html', {'form': form, 'espacio': espacio})


@solo_administradores
def crear_espacio(request):
    return _guardar_espacio(request)


@solo_administradores
def editar_espacio(request, pk):
    return _guardar_espacio(request, get_object_or_404(Espacio, pk=pk))


@solo_administradores
@require_POST
def eliminar_espacio(request, pk):
    espacio = get_object_or_404(Espacio, pk=pk)
    try:
        espacio.delete()
    except ProtectedError:
        messages.error(request, f'{espacio.nombre} tiene reservas, así que no se puede eliminar. Puedes desactivarlo.')
        return redirect('espacio', pk)
    messages.success(request, f'{espacio.nombre} fue eliminado.')
    return redirect('espacios')


# Reporte --------------------------------------------------------------------------


@solo_administradores
def reporte(request):
    form = ReporteForm(request.GET or None)
    reservas = form.filtrar(Reserva.objects.all())
    por_estado = {e: 0 for e in Estado.values} | dict(
        reservas.order_by().values_list('estado').annotate(total=Count('pk'))
    )
    duracion = ExpressionWrapper(F('fecha_hora_fin') - F('fecha_hora_inicio'), DurationField())
    conteos = {f'n_{e.lower()}': Count('pk', filter=Q(estado=e)) for e in Estado.values}
    por_espacio = (
        reservas.order_by()
        .values('espacio', nombre=F('espacio__nombre'), ubicacion=F('espacio__ubicacion'))
        .annotate(total=Count('pk'), tiempo=Sum(duracion, filter=Q(estado=Estado.APROBADA)), **conteos)
        .order_by('-total', 'nombre')
    )
    filas = [
        fila
        | {
            'horas': (fila['tiempo'] or timedelta()).total_seconds() / 3600,
            'estados': [fila[f'n_{e.lower()}'] for e in Estado.values],
        }
        for fila in por_espacio
    ]
    vacia = {'estados': [0] * len(Estado), 'total': 0, 'horas': 0}
    sin_reservas = Espacio.objects.filter(activo=True).exclude(pk__in=[f['espacio'] for f in filas])
    filas += [{'espacio': e.pk, 'nombre': e.nombre, 'ubicacion': e.ubicacion} | vacia for e in sin_reservas]
    total = sum(por_estado.values())
    return render(
        request,
        'reservas/reporte.html',
        {
            'form': form,
            'total': total,
            'por_estado': [
                {
                    'valor': e,
                    'nombre': n,
                    'total': por_estado[e],
                    'parte': round(100 * por_estado[e] / total) if total else 0,
                }
                for e, n in Estado.choices
            ],
            'por_espacio': filas,
            'horas': sum(f['horas'] for f in filas),
        },
    )


def _celda(valor):
    """Un texto que empieza por =, +, - o @ se ejecutaría como fórmula al abrir el archivo en Excel."""
    texto = str(valor)
    return f"'{texto}" if texto[:1] in ('=', '+', '-', '@', '\t', '\r') else texto


@solo_administradores
def exportar_reporte(request):
    respuesta = HttpResponse(content_type='text/csv; charset=utf-8')
    respuesta['Content-Disposition'] = f'attachment; filename="reservas-{timezone.localdate():%Y-%m-%d}.csv"'
    respuesta.write('\ufeff')  # para que Excel reconozca las tildes
    archivo = csv.writer(respuesta, delimiter=';')
    archivo.writerow(
        ['Espacio', 'Ubicación', 'Fecha', 'Inicio', 'Fin', 'Estado', 'Solicitante', 'Asistentes', 'Motivo']
    )
    for r in ReporteForm(request.GET or None).filtrar(Reserva.objects.con_datos()):
        inicio, fin = timezone.localtime(r.fecha_hora_inicio), timezone.localtime(r.fecha_hora_fin)
        detalle = getattr(r, 'detalle', None)
        fila = [
            r.espacio.nombre,
            r.espacio.ubicacion,
            f'{inicio:%d/%m/%Y}',
            f'{inicio:%H:%M}',
            f'{fin:%H:%M}',
            r.get_estado_display(),
            r.usuario.get_full_name() or r.usuario.username,
            detalle and detalle.asistentes or '',
            detalle and detalle.motivo or '',
        ]
        archivo.writerow([_celda(v) for v in fila])
    return respuesta
