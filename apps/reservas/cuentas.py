"""Formularios de entrada y registro: los de django-allauth con los textos del sitio."""

from allauth.account import forms as allauth
from django import forms

AYUDA_CLAVE = 'Mínimo 8 caracteres. No uses tu nombre ni una contraseña común.'


class TextosPropios:
    """El campo ya tiene su etiqueta: se quita la que allauth repite adentro y se acortan las ayudas."""

    ayudas = {}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for nombre, campo in self.fields.items():
            campo.widget.attrs.pop('placeholder', None)
            campo.help_text = self.ayudas.get(nombre, '')


class EntradaForm(TextosPropios, allauth.LoginForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['login'].label = 'Usuario o correo'
        self.fields['remember'].label = 'Seguir conectado en este equipo'


class RegistroForm(TextosPropios, allauth.SignupForm):
    """Pide nombre y apellidos: quien aprueba necesita saber quién solicita el espacio."""

    first_name = forms.CharField(max_length=150, label='Nombre')
    last_name = forms.CharField(max_length=150, label='Apellidos')
    field_order = ['first_name', 'last_name', 'username', 'email', 'password1', 'password2']
    ayudas = {'password1': AYUDA_CLAVE}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['password2'].label = 'Repite la contraseña'

    def custom_signup(self, request, user):
        user.first_name, user.last_name = self.cleaned_data['first_name'], self.cleaned_data['last_name']
        user.save(update_fields=['first_name', 'last_name'])


class CambiarClaveForm(TextosPropios, allauth.ChangePasswordForm):
    ayudas = {'password1': AYUDA_CLAVE}
