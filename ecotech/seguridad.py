"""Paquete Seguridad del diagrama UML: Validador, ServicioSeguridad, Rol,
Usuario (y Sesion, que controla el flujo de acceso)."""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import re
import secrets
from datetime import date, datetime, timedelta
from enum import Enum

from cryptography.fernet import Fernet, InvalidToken

from .excepciones import (AccesoDenegadoError, ValidacionError)


# --------------------------------------------------------------------------
# Validador: lista blanca de caracteres permitidos (nunca "lista negra").
# --------------------------------------------------------------------------
class Validador:
    _RE_CORREO = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")
    _RE_TELEFONO = re.compile(r"^\+?[0-9 ]{7,15}$")
    _RE_TEXTO = re.compile(r"^[\w\s.,;:()'#/°\-]+$", re.UNICODE)
    _RE_USUARIO = re.compile(r"^[A-Za-z0-9._\-]{3,30}$")

    @staticmethod
    def validar_correo(correo: str) -> bool:
        return (isinstance(correo, str) and len(correo) <= 254
                and bool(Validador._RE_CORREO.match(correo)))

    @staticmethod
    def validar_telefono(telefono: str) -> bool:
        return isinstance(telefono, str) and bool(Validador._RE_TELEFONO.match(telefono))

    @staticmethod
    def validar_texto(texto: str, largo_maximo: int = 200) -> bool:
        return (isinstance(texto, str) and 0 < len(texto.strip()) <= largo_maximo
                and bool(Validador._RE_TEXTO.match(texto)))

    @staticmethod
    def validar_horas(horas: float) -> bool:
        return (isinstance(horas, (int, float)) and not isinstance(horas, bool)
                and 0 < horas <= 24)

    @staticmethod
    def validar_contrasena_segura(contrasena: str) -> bool:
        return (isinstance(contrasena, str) and len(contrasena) >= 10
                and re.search(r"[a-z]", contrasena) is not None
                and re.search(r"[A-Z]", contrasena) is not None
                and re.search(r"[0-9]", contrasena) is not None
                and re.search(r"[^A-Za-z0-9]", contrasena) is not None)

    @staticmethod
    def validar_nombre_usuario(nombre: str) -> bool:
        return isinstance(nombre, str) and bool(Validador._RE_USUARIO.match(nombre))

    @staticmethod
    def validar_fecha(fecha: date) -> bool:
        return isinstance(fecha, date) and not isinstance(fecha, datetime)

    @staticmethod
    def validar_salario(salario: float) -> bool:
        return (isinstance(salario, (int, float)) and not isinstance(salario, bool)
                and 0 < salario < 1_000_000_000)

    @staticmethod
    def exigir(condicion: bool, mensaje: str) -> None:
        """Atajo usado por las clases: lanza ValidacionError si no se cumple."""
        if not condicion:
            raise ValidacionError(mensaje)


# --------------------------------------------------------------------------
# ServicioSeguridad: cifrado reversible (datos personales) y hash (contraseñas)
# --------------------------------------------------------------------------
class ServicioSeguridad:
    ITERACIONES = 600_000  # costo del hash; se baja solo en las pruebas

    def __init__(self, clave: bytes):
        try:
            self._fernet = Fernet(clave)
        except (ValueError, TypeError) as e:
            raise ValidacionError("La clave de cifrado no es válida.") from e

    @staticmethod
    def generar_clave() -> bytes:
        return Fernet.generate_key()

    def cifrar(self, texto: str) -> str:
        return self._fernet.encrypt(texto.encode("utf-8")).decode("ascii")

    def descifrar(self, token: str) -> str:
        try:
            return self._fernet.decrypt(token.encode("ascii")).decode("utf-8")
        except (InvalidToken, ValueError) as e:
            raise ValidacionError("Dato cifrado ilegible o clave incorrecta.") from e

    @staticmethod
    def hashear_contrasena(contrasena: str) -> str:
        sal = os.urandom(16)
        derivado = hashlib.pbkdf2_hmac("sha256", contrasena.encode("utf-8"), sal,
                                       ServicioSeguridad.ITERACIONES)
        b64 = lambda b: base64.b64encode(b).decode("ascii")
        return f"pbkdf2_sha256${ServicioSeguridad.ITERACIONES}${b64(sal)}${b64(derivado)}"

    @staticmethod
    def verificar_contrasena(contrasena: str, hash_guardado: str) -> bool:
        try:
            algoritmo, iteraciones, sal, esperado = hash_guardado.split("$")
            if algoritmo != "pbkdf2_sha256":
                return False
            derivado = hashlib.pbkdf2_hmac("sha256", contrasena.encode("utf-8"),
                                           base64.b64decode(sal), int(iteraciones))
            # compare_digest evita ataques de temporización
            return hmac.compare_digest(derivado, base64.b64decode(esperado))
        except (ValueError, AttributeError):
            return False


# --------------------------------------------------------------------------
# Rol y Usuario
# --------------------------------------------------------------------------
class Rol(Enum):
    ADMIN_RRHH = "ADMIN_RRHH"
    GERENTE = "GERENTE"
    EMPLEADO = "EMPLEADO"


PERMISOS = {
    Rol.ADMIN_RRHH: {"empleados", "departamentos", "proyectos", "tiempo",
                     "informes", "indicadores_api"},
    Rol.GERENTE: {"proyectos", "tiempo", "informes", "indicadores_api"},
    Rol.EMPLEADO: {"tiempo"},
}


class Usuario:
    def __init__(self, nombre_usuario: str, contrasena: str | None, rol: Rol, empleado,
                 id_usuario: int | None = None, hash_contrasena: str | None = None):
        Validador.exigir(Validador.validar_nombre_usuario(nombre_usuario),
                         "Nombre de usuario inválido (3-30 caracteres: letras, números, . _ -).")
        Validador.exigir(isinstance(rol, Rol), "Rol inválido.")
        Validador.exigir(empleado is not None, "Todo usuario pertenece a un empleado.")
        self._nombre_usuario = nombre_usuario
        self._rol = rol
        self._empleado = empleado
        self._id = id_usuario
        if hash_contrasena is not None:          # usuario cargado desde la BD
            self._hash_contrasena = hash_contrasena
        else:                                    # usuario nuevo
            Validador.exigir(Validador.validar_contrasena_segura(contrasena),
                             "La contraseña debe tener 10+ caracteres con mayúscula, "
                             "minúscula, número y símbolo.")
            self._hash_contrasena = ServicioSeguridad.hashear_contrasena(contrasena)

    @property
    def id(self): return self._id
    @property
    def nombre_usuario(self): return self._nombre_usuario
    @property
    def rol(self) -> Rol: return self._rol
    @property
    def empleado(self): return self._empleado
    @property
    def hash_contrasena(self) -> str: return self._hash_contrasena

    def _asignar_id(self, id_usuario: int) -> None:
        self._id = id_usuario

    def autenticar(self, contrasena: str) -> bool:
        return ServicioSeguridad.verificar_contrasena(contrasena, self._hash_contrasena)

    def tiene_permiso(self, modulo: str) -> bool:
        return modulo in PERMISOS[self._rol]

    def cambiar_contrasena(self, actual: str, nueva: str) -> bool:
        if not self.autenticar(actual):
            return False
        Validador.exigir(Validador.validar_contrasena_segura(nueva),
                         "La nueva contraseña no cumple la política de seguridad.")
        self._hash_contrasena = ServicioSeguridad.hashear_contrasena(nueva)
        return True


# --------------------------------------------------------------------------
# Sesion: controla el flujo de acceso (expiración, permisos, límite de uso)
# --------------------------------------------------------------------------
class Sesion:
    DURACION = timedelta(minutes=30)
    MAX_CONSULTAS_API = 10
    VENTANA_API = timedelta(minutes=1)

    def __init__(self, usuario: Usuario, ahora: datetime | None = None):
        self._usuario = usuario
        self._token = secrets.token_urlsafe(32)
        self._inicio = ahora or datetime.now()
        self._consultas_api: list[datetime] = []

    @property
    def usuario(self) -> Usuario: return self._usuario

    def activa(self, ahora: datetime | None = None) -> bool:
        return (ahora or datetime.now()) < self._inicio + self.DURACION

    def exigir_permiso(self, modulo: str, ahora: datetime | None = None) -> None:
        if not self.activa(ahora):
            raise AccesoDenegadoError("La sesión expiró. Inicie sesión nuevamente.")
        if not self._usuario.tiene_permiso(modulo):
            raise AccesoDenegadoError("No tiene permiso para esta operación.")

    def registrar_consulta_api(self, ahora: datetime | None = None) -> None:
        """Limita cuántas consultas a la API puede hacer una sesión por minuto."""
        ahora = ahora or datetime.now()
        self._consultas_api = [t for t in self._consultas_api if ahora - t < self.VENTANA_API]
        if len(self._consultas_api) >= self.MAX_CONSULTAS_API:
            raise AccesoDenegadoError("Demasiadas consultas a la API. Espere un momento.")
        self._consultas_api.append(ahora)
