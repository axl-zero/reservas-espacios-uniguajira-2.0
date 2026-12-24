"""Arma el tablero de horarios: una fila por espacio (la agenda) o por día (la semana de un espacio)."""

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, time, timedelta

from django.urls import reverse
from django.utils import timezone

from .models import Espacio, Reserva


def en_horas(hora):
    return hora.hour + hora.minute / 60


def corta(hora):
    """8 en vez de 08:00, para que quepa en un bloque de una hora."""
    return f'{hora.hour}:{hora.minute:02}' if hora.minute else str(hora.hour)


def css(numero):
    """Número con punto decimal. Las plantillas lo escribirían con coma, que en CSS no vale."""
    return f'{numero:.3f}'.rstrip('0').rstrip('.')


@dataclass
class Bloque:
    desde: str
    hasta: str
    horario: str
    corto: str
    texto: str
    estado: str
    url: str = ''
    propia: bool = False


@dataclass
class Fila:
    titulo: str
    detalle: str
    url: str = ''
    nueva: str = ''  # dirección para reservar en esta fila; vacía si ya no se puede
    bloques: list[Bloque] = field(default_factory=list)
    cerrado: list[tuple[str, str]] = field(default_factory=list)
    ahora: str = ''


@dataclass
class Tablero:
    desde: int
    hasta: int
    filas: list[Fila]

    @property
    def horas(self):
        return range(self.desde, self.hasta)

    @property
    def cuantas(self):
        return self.hasta - self.desde

    @property
    def hay_cerrado(self):
        return any(fila.cerrado for fila in self.filas)


def _limites(espacios):
    desde = min((e.hora_apertura.hour for e in espacios), default=6)
    hasta = max((e.hora_cierre.hour + (e.hora_cierre.minute > 0) for e in espacios), default=22)
    return desde, hasta


def _bloque(reserva, persona):
    inicio, fin = timezone.localtime(reserva.fecha_hora_inicio), timezone.localtime(reserva.fecha_hora_fin)
    visible = reserva.puede_ver(persona)
    texto = 'Reservado' if reserva.estado == Reserva.Estado.APROBADA else 'Por aprobar'
    if visible:
        texto = 'Tu reserva' if reserva.usuario == persona else reserva.usuario.get_full_name() or str(reserva.usuario)
    return Bloque(
        css(en_horas(inicio)),
        css(en_horas(fin)),
        reserva.horario,
        f'{corta(inicio)} a {corta(fin)}',
        texto,
        reserva.estado.lower(),
        reverse('reserva', args=[reserva.pk]) if visible else '',
        reserva.usuario == persona,
    )


def elegido(inicio, fin):
    """El horario que alguien está escribiendo en el formulario, para verlo junto a las demás reservas."""
    inicio, fin = timezone.localtime(inicio), timezone.localtime(fin)
    corto = f'{corta(inicio)} a {corta(fin)}'
    return Bloque(css(en_horas(inicio)), css(en_horas(fin)), f'de {corto}', corto, 'Tu elección', 'elegido')


def _fila(espacio, fecha, reservas, persona, limites, titulo, detalle, url=''):
    desde, hasta = limites
    abre, cierra = en_horas(espacio.hora_apertura), en_horas(espacio.hora_cierre)
    ahora = timezone.localtime()
    reservable = espacio.activo and fecha >= ahora.date()
    return Fila(
        titulo,
        detalle,
        url,
        f'{reverse("crear_reserva")}?espacio={espacio.pk}&fecha={fecha:%Y-%m-%d}' if reservable else '',
        [_bloque(r, persona) for r in reservas],
        [(css(a), css(b)) for a, b in ((desde, abre), (cierra, hasta)) if b > a],
        css(en_horas(ahora)) if fecha == ahora.date() and desde <= en_horas(ahora) < hasta else '',
    )


def del_dia(fecha, persona):
    """Todos los espacios en un día. Uno desactivado aparece solo si ese día tiene reservas."""
    por_espacio = defaultdict(list)
    for reserva in Reserva.objects.activas().del_dia(fecha).con_datos():
        por_espacio[reserva.espacio_id].append(reserva)
    espacios = [e for e in Espacio.objects.select_related('tipo_espacio') if e.activo or e.pk in por_espacio]
    limites = _limites(espacios)
    filas = []
    for e in espacios:
        url = reverse('espacio', args=[e.pk])
        filas.append(_fila(e, fecha, por_espacio[e.pk], persona, limites, e.nombre, f'{e.capacidad} personas', url))
    return Tablero(*limites, filas)


def de_la_semana(espacio, desde, persona, dias=7):
    """Un espacio durante varios días seguidos."""
    por_dia = defaultdict(list)
    fechas = [desde + timedelta(days=n) for n in range(dias)]
    for fecha in fechas:
        por_dia[fecha] = list(espacio.reservas.activas().del_dia(fecha).con_datos())
    limites = _limites([espacio])
    hoy = timezone.localdate()
    filas = [_fila(espacio, f, por_dia[f], persona, limites, _nombre_del_dia(f, hoy), f'{f:%d/%m/%Y}') for f in fechas]
    return Tablero(*limites, filas)


def de_muestra():
    """Ejemplo fijo para la portada. No lee la base de datos: sin entrar no se ve nada real."""
    datos = (
        ('Auditorio principal', '200 personas', ((8, 10.5, 'aprobada'), (14, 17, 'aprobada'))),
        ('Laboratorio de redes', '30 personas', ((7, 9, 'aprobada'), (10, 12, 'pendiente'))),
        ('Sala de juntas', '12 personas', ((9, 10, 'aprobada'), (11, 12.5, 'aprobada'), (15, 16, 'pendiente'))),
        ('Salón 204', '45 personas', ((13, 15, 'aprobada'),)),
    )
    textos = {'aprobada': 'Reservado', 'pendiente': 'Por aprobar'}
    filas = []
    for nombre, detalle, reservas in datos:
        bloques = []
        for desde, hasta, estado in reservas:
            corto = f'{corta(_hora(desde))} a {corta(_hora(hasta))}'
            bloques.append(Bloque(css(desde), css(hasta), f'de {corto}', corto, textos[estado], estado))
        filas.append(Fila(nombre, detalle, bloques=bloques))
    return Tablero(7, 18, filas)


def libres_ahora():
    """Cuántos espacios están abiertos y sin reserva en este momento, y cuántos hay en total."""
    ahora = timezone.localtime()
    activos = Espacio.objects.filter(activo=True)
    abiertos = activos.filter(hora_apertura__lte=ahora.time(), hora_cierre__gt=ahora.time())
    ocupados = Reserva.objects.aprobadas().solapadas(ahora, ahora + timedelta(minutes=1)).values('espacio')
    return abiertos.exclude(pk__in=ocupados).count(), activos.count()


DIAS = ('Lunes', 'Martes', 'Miércoles', 'Jueves', 'Viernes', 'Sábado', 'Domingo')


def _nombre_del_dia(fecha: date, hoy: date):
    return {hoy: 'Hoy', hoy + timedelta(days=1): 'Mañana'}.get(fecha, DIAS[fecha.weekday()])


def _hora(numero):
    return time(int(numero), round(numero % 1 * 60))
