# Reservas de espacios, Uniguajira

Aplicación web en Django para solicitar y administrar reservas de salones, laboratorios y auditorios. Muestra qué está libre, no deja que dos reservas aprobadas se crucen y permite que un administrador responda cada solicitud.

![Agenda del día: una fila por espacio y una columna por hora](capturas/agenda.png)

## Instalación

Necesitas Python 3.10 o más reciente y Git.

```bash
git clone https://github.com/axl-zero/reservas-espacios-uniguajira-2.0.git
cd reservas-espacios-uniguajira-2.0
python -m venv venv
```

Activa el entorno virtual:

| Sistema | Comando |
|---|---|
| Windows | `venv\Scripts\activate` |
| Linux y macOS | `source venv/bin/activate` |

Instala las dependencias, crea la base de datos y crea tu usuario administrador:

```bash
pip install -r requirements.txt
python manage.py migrate
python manage.py createsuperuser
```

Enciende el servidor:

```bash
python manage.py runserver
```

- El sitio queda en <http://127.0.0.1:8000/>.
- El panel de Django queda en <http://127.0.0.1:8000/admin/>. Entra con el usuario que creaste en `createsuperuser`.

Si PowerShell no permite activar el entorno, no hace falta activarlo: escribe `venv\Scripts\python` donde aquí dice `python`, y `venv\Scripts\pip` donde dice `pip`.

### Verlo con datos de ejemplo

En una base de datos sin espacios, este comando crea seis espacios, tres usuarios y varias reservas:

```bash
python manage.py datos_de_ejemplo
```

Al terminar muestra los usuarios y una contraseña al azar. Es solo para probar: no lo uses en un sitio publicado.

## Qué pide la actividad y dónde está

| La actividad pide | Dónde está |
|---|---|
| CRUD de espacios | Página **Espacios**: agregar, ver, editar y eliminar |
| CRUD de reservas | **Reservar**, **Mis reservas**, «Cambiar datos», «Cancelar reserva» y «Eliminar» |
| Validar conflictos de horario | `Reserva.clean()` y `Reserva.aprobar()` en [models.py](apps/reservas/models.py) |
| Aprobar y cancelar | Página **Solicitudes** y la página de cada reserva |
| Agenda de reservas por día | Página **Agenda** |
| Reporte por estado y por espacio | Página **Reporte**, con descarga en CSV |
| Consulta de disponibilidad | Página **Disponibilidad** y el formulario de reserva |
| Actores: administrador y usuario | El administrador es quien tiene marcado «Es staff» en el panel de Django |
| Modelos Espacio, Reserva y Motivo | [models.py](apps/reservas/models.py). El motivo es un campo de `DetalleReserva` |
| Uno a uno, llave foránea y muchos a muchos | Tabla de [relaciones](#modelo-de-datos) |
| Todos los modelos en el panel de Django | [admin.py](apps/reservas/admin.py), [evidencia](diagramas/Django%20Admin%20evidencia.png) y [lista de reservas](diagramas/Django%20Admin%20reservas.png) |
| Diagrama de casos de uso | [PDF](diagramas/Diagrama%20de%20actores.pdf), [PNG](diagramas/Diagrama%20de%20actores.png) y [editable](diagramas/Diagrama%20de%20actores.drawio) |
| Diagrama entidad-relación | [PDF](diagramas/diagrama%20entidad-relacion.pdf), [PNG](diagramas/diagrama%20entidad-relacion.png) y [editable](diagramas/diagrama%20entidad-relacion.drawio) |
| Django 5.2 en un entorno virtual | [requirements.txt](requirements.txt). El entorno no se sube: está en `.gitignore` |

Los archivos editables se abren en [diagrams.net](https://app.diagrams.net).

## Qué puede hacer cada persona

**Usuario solicitante**

- Ve la agenda de cualquier día. De las reservas ajenas solo ve que el horario está ocupado, no quién lo pidió ni para qué.
- Consulta qué espacios están libres en un horario, por capacidad y por tipo.
- Solicita un espacio. En el computador basta con hacer clic en un hueco de la agenda.
- Corrige su solicitud mientras espera respuesta y la cancela antes de que empiece.

**Administrador**, además de lo anterior

- Aprueba o rechaza solicitudes, con una respuesta opcional que el solicitante puede leer.
- Agrega, edita, desactiva y elimina espacios.
- Reserva en nombre de otra persona, cancela reservas y elimina las rechazadas o canceladas.
- Consulta el reporte por estado y por espacio en el periodo que elija.

![Solicitudes por responder, con aviso cuando dos piden el mismo horario](capturas/solicitudes.png)

![Formulario de reserva: muestra el día y avisa si el horario está libre](capturas/nueva-reserva.png)

![Reporte por estado y por espacio](capturas/reporte.png)

![Agenda, mis reservas y formulario en un celular](capturas/celular.png)

## Reglas de una reserva

- Dura al menos 15 minutos, empieza y termina el mismo día y respeta el horario del espacio.
- Dos reservas aprobadas del mismo espacio no se cruzan. Una puede empezar a las 10:00 si la otra termina a las 10:00.
- Las solicitudes pendientes no bloquean el horario: pueden competir varias, y el administrador ve cuáles se cruzan.
- Un espacio puede marcarse para que sus reservas queden aprobadas al momento, sin esperar a un administrador.
- El horario se comprueba al enviar la solicitud y otra vez al aprobarla, con el espacio bloqueado. Si dos personas actúan en el mismo instante, solo una lo consigue.
- Un espacio con reservas no se puede eliminar, porque se perdería el historial. Se desactiva.

## Modelo de datos

![Diagrama entidad-relación](diagramas/diagrama%20entidad-relacion.png)

| Relación | Tipo | En el código |
|---|---|---|
| Un tipo clasifica muchos espacios | Llave foránea | `Espacio.tipo_espacio` |
| Un espacio recibe muchas reservas | Llave foránea | `Reserva.espacio` |
| Un usuario solicita muchas reservas | Llave foránea | `Reserva.usuario` |
| Una reserva tiene un detalle | Uno a uno | `DetalleReserva.reserva` |
| Un administrador atiende muchas solicitudes | Llave foránea | `DetalleReserva.atendida_por` |
| Una reserva pide varios servicios y cada servicio sirve a varias reservas | Muchos a muchos | `ServicioAdicional.reservas` |

## Casos de uso

![Diagrama de casos de uso](diagramas/Diagrama%20de%20actores.png)

## Pruebas

```bash
python manage.py test
```

Cubren las reglas de horario, los permisos de cada persona, el panel de Django, dos aprobaciones en el mismo instante y el paso de una base de datos de la versión anterior a esta. GitHub las ejecuta en cada cambio.

## Si ya tenías la versión anterior

`python manage.py migrate` conserva tus datos y los adapta:

- Corrige la hora de las reservas: la versión anterior guardaba la hora de Colombia como si fuera la de Londres.
- Une los tipos y servicios repetidos, y numera los espacios que tenían el mismo nombre y ubicación.

Haz antes una copia de `db.sqlite3`. Si creaste el usuario `admin` con la contraseña que mostraba el README anterior, cámbiala: es pública.

## Publicarlo

En tu computador no hace falta configurar nada. En un servidor, define estas variables de entorno:

| Variable | Para qué | Ejemplo |
|---|---|---|
| `DEBUG` | Apaga el modo de desarrollo | `0` |
| `SECRET_KEY` | Firma las sesiones. Es obligatoria y no se comparte | Un texto largo al azar |
| `ALLOWED_HOSTS` | Dominios del sitio, separados por comas | `reservas.example.com` |
| `CSRF_TRUSTED_ORIGINS` | Los mismos dominios, con `https://` | `https://reservas.example.com` |
| `EMAIL_HOST`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD` | Envía por correo las respuestas y la recuperación de contraseña. Sin ellas, los avisos solo se escriben en la consola | `smtp.example.com` |
| `GOOGLE_CLIENT_ID`, `GOOGLE_SECRET` | Muestra «Entrar con Google» | |
| `GITHUB_CLIENT_ID`, `GITHUB_SECRET` | Muestra «Entrar con GitHub» | |

Para crear la clave secreta:

```bash
python -c "from django.core.management.utils import get_random_secret_key as c; print(c())"
```

Después ejecuta `python manage.py migrate` y `python manage.py collectstatic`, y sirve `mi_proyecto.wsgi` con un servidor WSGI como Gunicorn. El sitio pasa a exigir HTTPS. Los datos están en `db.sqlite3`: el servidor necesita un disco permanente y conviene copiar ese archivo a otro lugar.

## Estructura

```text
apps/reservas/
  models.py        entidades, reglas de horario y cambios de estado
  forms.py         formularios de reserva, espacio, disponibilidad y reporte
  views.py         páginas y permisos
  tablero.py       arma el tablero de la agenda
  avisos.py        correos al solicitante
  cuentas.py       formularios de entrada y registro
  admin.py         panel de Django
  migrations/      cambios de la base de datos
  tests/           pruebas
mi_proyecto/       configuración de Django
templates/         páginas HTML
static/            estilos, JavaScript y tipografía
diagramas/         casos de uso, entidad-relación y evidencia del panel
```

La letra del sitio es [Asap](https://github.com/Omnibus-Type/Asap), con licencia [OFL](static/fuentes/OFL.txt).

## Integrantes

- Alexander Arpuhaina
- Cristian Padilla
