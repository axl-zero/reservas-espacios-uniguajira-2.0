"""Cabecera que solo deja cargar archivos del propio sitio. Si alguien logra inyectar un script, no se ejecuta."""

POLITICA = '; '.join(
    (
        "default-src 'self'",
        "style-src 'self' 'unsafe-inline'",  # el tablero coloca cada reserva con un estilo en línea
        "img-src 'self' data:",
        "form-action 'self' https://accounts.google.com https://github.com",
        "base-uri 'self'",
        "frame-ancestors 'none'",
        "object-src 'none'",
    )
)


def politica_de_contenido(get_response):
    def middleware(request):
        respuesta = get_response(request)
        respuesta.headers.setdefault('Content-Security-Policy', POLITICA)
        return respuesta

    return middleware
