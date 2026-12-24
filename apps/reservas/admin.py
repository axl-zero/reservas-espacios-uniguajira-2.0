from django.contrib import admin, messages
from django.core.exceptions import ValidationError
from django.db.models import Count
from django.utils import timezone
from django.utils.html import format_html

from .models import DetalleReserva, Espacio, Reserva, ServicioAdicional, TipoEspacio

admin.site.site_header = 'Reservas de espacios, Uniguajira'
admin.site.site_title = 'Reservas Uniguajira'
admin.site.index_title = 'Administración'


@admin.register(TipoEspacio)
class TipoEspacioAdmin(admin.ModelAdmin):
    list_display = ('nombre', 'descripcion', 'cuantos')
    search_fields = ('nombre',)

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(n=Count('espacios'))

    @admin.display(description='espacios', ordering='n')
    def cuantos(self, tipo):
        return tipo.n


@admin.register(Espacio)
class EspacioAdmin(admin.ModelAdmin):
    list_display = ('nombre', 'ubicacion', 'tipo_espacio', 'capacidad', 'requiere_aprobacion', 'activo')
    list_filter = ('tipo_espacio', 'activo', 'requiere_aprobacion')
    search_fields = ('nombre', 'ubicacion')
    list_select_related = ('tipo_espacio',)


class DetalleReservaInline(admin.StackedInline):
    model = DetalleReserva
    can_delete = False
    fk_name = 'reserva'
    fields = ('motivo', 'asistentes', 'observaciones_admin', 'atendida_por', 'atendida_en')
    readonly_fields = ('atendida_por', 'atendida_en')


class ServicioInline(admin.TabularInline):
    model = ServicioAdicional.reservas.through
    extra = 0
    verbose_name = 'servicio adicional'
    verbose_name_plural = 'servicios adicionales'


@admin.register(Reserva)
class ReservaAdmin(admin.ModelAdmin):
    list_display = ('espacio', 'dia', 'horario', 'usuario', 'etiqueta_estado')
    list_filter = ('estado', 'espacio', 'fecha_hora_inicio')
    search_fields = ('usuario__username', 'usuario__first_name', 'usuario__last_name', 'espacio__nombre')
    date_hierarchy = 'fecha_hora_inicio'
    ordering = ('-fecha_hora_inicio',)
    autocomplete_fields = ('usuario', 'espacio')
    list_select_related = ('usuario', 'espacio')
    inlines = (DetalleReservaInline, ServicioInline)
    actions = ('aprobar', 'rechazar', 'cancelar')

    class Media:
        css = {'all': ('css/admin.css',)}

    @admin.display(description='día', ordering='fecha_hora_inicio')
    def dia(self, reserva):
        return timezone.localtime(reserva.fecha_hora_inicio).strftime('%d/%m/%Y')

    @admin.display(description='estado', ordering='estado')
    def etiqueta_estado(self, reserva):
        return format_html(
            '<span class="estado estado--{}">{}</span>', reserva.estado.lower(), reserva.get_estado_display()
        )

    # Las acciones pasan por los métodos del modelo: comprueban el horario y registran quién respondió.

    def _aplicar(self, request, reservas, metodo, hecho):
        bien = 0
        for reserva in reservas.order_by('creada_en'):
            try:
                getattr(reserva, metodo)(request.user)
                bien += 1
            except ValidationError as error:
                self.message_user(request, f'{reserva}: {error.messages[0]}', messages.ERROR)
        if bien:
            self.message_user(request, f'Reservas {hecho}: {bien}.', messages.SUCCESS)

    @admin.action(description='Aprobar las seleccionadas', permissions=['change'])
    def aprobar(self, request, reservas):
        self._aplicar(request, reservas, 'aprobar', 'aprobadas')

    @admin.action(description='Rechazar las seleccionadas', permissions=['change'])
    def rechazar(self, request, reservas):
        self._aplicar(request, reservas, 'rechazar', 'rechazadas')

    @admin.action(description='Cancelar las seleccionadas', permissions=['change'])
    def cancelar(self, request, reservas):
        self._aplicar(request, reservas, 'cancelar', 'canceladas')

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        if 'estado' in form.changed_data and form.instance.estado != Reserva.Estado.PENDIENTE:
            DetalleReserva.objects.update_or_create(
                reserva=form.instance, defaults={'atendida_por': request.user, 'atendida_en': timezone.now()}
            )


@admin.register(DetalleReserva)
class DetalleReservaAdmin(admin.ModelAdmin):
    list_display = ('reserva', 'motivo', 'asistentes', 'atendida_por', 'atendida_en')
    search_fields = ('motivo', 'reserva__espacio__nombre', 'reserva__usuario__username')
    list_select_related = ('reserva__espacio', 'reserva__usuario', 'atendida_por')
    autocomplete_fields = ('reserva',)
    readonly_fields = ('atendida_por', 'atendida_en')


@admin.register(ServicioAdicional)
class ServicioAdicionalAdmin(admin.ModelAdmin):
    list_display = ('nombre', 'descripcion', 'cuantas')
    search_fields = ('nombre',)
    autocomplete_fields = ('reservas',)

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(n=Count('reservas'))

    @admin.display(description='reservas', ordering='n')
    def cuantas(self, servicio):
        return servicio.n
