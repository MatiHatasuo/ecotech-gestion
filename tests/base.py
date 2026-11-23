import unittest
from datetime import date

from ecotech.api_externa import ClienteIndicadores
from ecotech.base_datos import (BaseDatos, RepositorioDepartamentos, RepositorioEmpleados,
                                RepositorioIndicadores, RepositorioProyectos,
                                RepositorioRegistros, RepositorioUsuarios)
from ecotech.dominio import Empleado
from ecotech.gestores import GestorAcceso, GestorPersonal, GestorProyectos
from ecotech.seguridad import Rol, ServicioSeguridad

ServicioSeguridad.ITERACIONES = 1000   # hash rápido solo para las pruebas
CLAVE_PRUEBA_PWD = "Clave-Segura-123"


class BaseTest(unittest.TestCase):
    def setUp(self):
        Empleado._siguiente_id = 1
        self.bd = BaseDatos(":memory:")
        self.seg = ServicioSeguridad(ServicioSeguridad.generar_clave())
        self.r_emp = RepositorioEmpleados(self.bd, self.seg)
        self.r_dep = RepositorioDepartamentos(self.bd, self.r_emp)
        self.r_proy = RepositorioProyectos(self.bd, self.r_emp)
        self.r_reg = RepositorioRegistros(self.bd, self.r_emp, self.r_proy)
        self.r_usr = RepositorioUsuarios(self.bd, self.r_emp)
        self.acceso = GestorAcceso(self.r_usr)
        self.personal = GestorPersonal(self.r_emp, self.r_dep)
        self.proyectos = GestorProyectos(self.r_proy, self.r_emp, self.r_reg)
        self.api = ClienteIndicadores(RepositorioIndicadores(self.bd))
        # admin inicial + sesión
        admin = Empleado("Ana Admin", "Calle 1", "+56911112222", "ana@eco.cl",
                         date(2024, 1, 10), 1_500_000)
        self.r_emp.insertar(admin)
        self.acceso.crear_usuario("ana.admin", CLAVE_PRUEBA_PWD, Rol.ADMIN_RRHH, admin)
        self.sesion = self.acceso.iniciar_sesion("ana.admin", CLAVE_PRUEBA_PWD)
        self.admin = admin

    def tearDown(self):
        self.bd.cerrar()

    def nuevo_empleado(self, nombre="Camila Rojas", correo="camila@eco.cl"):
        return self.personal.registrar_empleado(self.sesion, {
            "nombre": nombre, "direccion": "Av. Siempre Viva 742", "telefono": "+56912345678",
            "correo": correo, "fecha_inicio_contrato": date(2025, 3, 3), "salario": 900_000})
