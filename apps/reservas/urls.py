from django.urls import path

from . import views

urlpatterns = [
    path('', views.inicio, name='inicio'),
    path('agenda/', views.agenda, name='agenda'),
    path('disponibilidad/', views.disponibilidad, name='disponibilidad'),
    path('reservas/', views.mis_reservas, name='mis_reservas'),
    path('reservas/nueva/', views.crear_reserva, name='crear_reserva'),
    path('reservas/<int:pk>/', views.reserva, name='reserva'),
    path('reservas/<int:pk>/editar/', views.editar_reserva, name='editar_reserva'),
    path('reservas/<int:pk>/cancelar/', views.cancelar_reserva, name='cancelar_reserva'),
    path('reservas/<int:pk>/decidir/', views.decidir_reserva, name='decidir_reserva'),
    path('reservas/<int:pk>/eliminar/', views.eliminar_reserva, name='eliminar_reserva'),
    path('solicitudes/', views.solicitudes, name='solicitudes'),
    path('espacios/', views.espacios, name='espacios'),
    path('espacios/nuevo/', views.crear_espacio, name='crear_espacio'),
    path('espacios/<int:pk>/', views.espacio, name='espacio'),
    path('espacios/<int:pk>/dia/', views.dia_espacio, name='dia_espacio'),
    path('espacios/<int:pk>/editar/', views.editar_espacio, name='editar_espacio'),
    path('espacios/<int:pk>/eliminar/', views.eliminar_espacio, name='eliminar_espacio'),
    path('reporte/', views.reporte, name='reporte'),
    path('reporte/exportar/', views.exportar_reporte, name='exportar_reporte'),
]
