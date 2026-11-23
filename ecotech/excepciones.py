"""Excepciones propias del sistema.

Tener una jerarquía propia permite capturar con un solo `except ErrorEcoTech`
todos los fallos *esperados* (datos inválidos, permisos, base de datos, API)
sin esconder los errores de programación inesperados.
"""


class ErrorEcoTech(Exception):
    """Clase base de todos los errores controlados del sistema."""


class ValidacionError(ErrorEcoTech):
    """Un dato ingresado no cumple las reglas de validación."""


class ReglaNegocioError(ErrorEcoTech):
    """Se intentó una operación que rompe una regla del negocio."""


class AutenticacionError(ErrorEcoTech):
    """Credenciales inválidas o cuenta bloqueada."""


class AccesoDenegadoError(ErrorEcoTech):
    """El usuario no tiene permiso (o su sesión expiró) para la operación."""


class ErrorBaseDatos(ErrorEcoTech):
    """Falla al conectar o ejecutar una operación en la base de datos."""


class ErrorAPI(ErrorEcoTech):
    """Falla al consumir un servicio externo."""
