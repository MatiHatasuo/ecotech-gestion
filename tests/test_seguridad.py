import unittest
from datetime import datetime, timedelta

from ecotech.excepciones import AccesoDenegadoError, AutenticacionError, ErrorBaseDatos, ValidacionError
from ecotech.seguridad import Rol, ServicioSeguridad, Sesion, Usuario, Validador
from tests.base import BaseTest, CLAVE_PRUEBA_PWD


class TestValidador(unittest.TestCase):
    def test_correo(self):
        self.assertTrue(Validador.validar_correo("a@b.cl"))
        for malo in ["", "a@b", "a b@c.cl", "<script>@x.cl", None, 5]:
            self.assertFalse(Validador.validar_correo(malo))

    def test_texto_bloquea_caracteres_peligrosos(self):
        # Nota: comillas y ; sí se permiten (nombres como O'Higgins). La defensa contra SQL
        # injection son las consultas con parámetros, probadas en test_inyeccion_sql_no_funciona.
        self.assertTrue(Validador.validar_texto("María O'Higgins, Av. 123"))
        for malo in ["<script>alert(1)</script>", "=cmd|calc", "a{b}", "", "   ", "a" * 500]:
            self.assertFalse(Validador.validar_texto(malo))

    def test_horas(self):
        self.assertTrue(Validador.validar_horas(8))
        for malo in [0, -1, 25, True, "8", None]:
            self.assertFalse(Validador.validar_horas(malo))

    def test_contrasena_segura(self):
        self.assertTrue(Validador.validar_contrasena_segura("Abcdefgh1!"))
        for malo in ["corta1A!", "todominusculas1!", "TODOMAYUSCULAS1!", "SinNumeros!!!!", "SinSimbolo1234A"]:
            self.assertFalse(Validador.validar_contrasena_segura(malo))


class TestServicioSeguridad(unittest.TestCase):
    def setUp(self):
        ServicioSeguridad.ITERACIONES = 1000
        self.s = ServicioSeguridad(ServicioSeguridad.generar_clave())

    def test_cifrado_ida_y_vuelta_y_no_es_texto_plano(self):
        token = self.s.cifrar("+56912345678")
        self.assertNotIn("56912345678", token)
        self.assertEqual(self.s.descifrar(token), "+56912345678")

    def test_clave_incorrecta_falla_controladamente(self):
        otro = ServicioSeguridad(ServicioSeguridad.generar_clave())
        with self.assertRaises(ValidacionError):
            otro.descifrar(self.s.cifrar("dato"))

    def test_hash_usa_sal_y_verifica(self):
        h1 = ServicioSeguridad.hashear_contrasena("Clave-123456!")
        h2 = ServicioSeguridad.hashear_contrasena("Clave-123456!")
        self.assertNotEqual(h1, h2)               # sal distinta
        self.assertTrue(ServicioSeguridad.verificar_contrasena("Clave-123456!", h1))
        self.assertFalse(ServicioSeguridad.verificar_contrasena("otra", h1))
        self.assertFalse(ServicioSeguridad.verificar_contrasena("x", "basura"))


class TestAcceso(BaseTest):
    def test_login_correcto_e_incorrecto(self):
        with self.assertRaises(AutenticacionError):
            self.acceso.iniciar_sesion("ana.admin", "incorrecta")
        with self.assertRaises(AutenticacionError):
            self.acceso.iniciar_sesion("noexiste", "x")

    def test_bloqueo_tras_5_intentos(self):
        ahora = datetime.now()
        for _ in range(5):
            with self.assertRaises(AutenticacionError):
                self.acceso.iniciar_sesion("ana.admin", "mala", ahora)
        with self.assertRaises(AutenticacionError) as cm:   # ni con la clave correcta
            self.acceso.iniciar_sesion("ana.admin", CLAVE_PRUEBA_PWD, ahora)
        self.assertIn("bloqueada", str(cm.exception))
        # pasado el bloqueo vuelve a funcionar
        self.acceso.iniciar_sesion("ana.admin", CLAVE_PRUEBA_PWD, ahora + timedelta(minutes=6))

    def test_la_contrasena_nunca_se_guarda_en_claro(self):
        fila = self.bd.consultar("SELECT hash_contrasena FROM usuarios")[0]
        self.assertNotIn(CLAVE_PRUEBA_PWD, fila["hash_contrasena"])

    def test_sesion_expira_y_permisos(self):
        futuro = datetime.now() + timedelta(minutes=31)
        with self.assertRaises(AccesoDenegadoError):
            self.sesion.exigir_permiso("empleados", futuro)
        emp = self.nuevo_empleado()
        u = Usuario("camila.r", "Clave-Segura-999", Rol.EMPLEADO, emp)
        s = Sesion(u)
        with self.assertRaises(AccesoDenegadoError):
            s.exigir_permiso("empleados")

    def test_admin_crea_usuario_y_este_puede_iniciar_sesion(self):
        emp = self.nuevo_empleado()
        self.acceso.crear_usuario("camila.r", "Clave-Segura-999", Rol.GERENTE, emp, sesion=self.sesion)
        s = self.acceso.iniciar_sesion("camila.r", "Clave-Segura-999")
        self.assertIs(s.usuario.rol, Rol.GERENTE)
        self.assertTrue(s.usuario.tiene_permiso("informes"))
        self.assertFalse(s.usuario.tiene_permiso("empleados"))
        with self.assertRaises(ErrorBaseDatos):        # un empleado solo puede tener una cuenta
            self.acceso.crear_usuario("camila.2", "Clave-Segura-999", Rol.EMPLEADO, emp, sesion=self.sesion)

    def test_contrasena_debil_no_crea_usuario(self):
        emp = self.nuevo_empleado()
        with self.assertRaises(ValidacionError):
            self.acceso.crear_usuario("camila.r", "debil", Rol.EMPLEADO, emp, sesion=self.sesion)

    def test_solo_admin_crea_usuarios(self):
        emp = self.nuevo_empleado()
        with self.assertRaises(AccesoDenegadoError):
            self.acceso.crear_usuario("otro.usuario", "Clave-Segura-999", Rol.EMPLEADO, emp)