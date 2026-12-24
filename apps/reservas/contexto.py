from django.conf import settings

from .models import Reserva


def general(request):
    """Datos que usa la cabecera en todas las páginas."""
    persona = getattr(request, 'user', None)
    datos = {'hay_correo': settings.HAY_CORREO, 'proveedores': list(settings.SOCIALACCOUNT_PROVIDERS)}
    if persona and persona.is_staff:
        datos['solicitudes_pendientes'] = Reserva.objects.por_responder().count()
    return datos
