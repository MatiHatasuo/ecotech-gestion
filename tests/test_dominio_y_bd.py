from datetime import date, timedelta

from ecotech.dominio import Departamento, Empleado, Proyecto
from ecotech.excepciones import (AccesoDenegadoError, ErrorBaseDatos, ReglaNegocioError,
                                 ValidacionError)
from ecotech.seguridad import Rol, Sesion, Usuario
from tests.base import BaseTest


class TestDominio(BaseTest):
    def test_id_unico_automatico(self):
        a, b = self.nuevo_empleado("Ana Uno", "a1@eco.cl"), self.nuevo_empleado("Beto Dos", "b2@eco.cl")
        self.assertEqual(b.id, a.id + 1)

    def test_datos_invalidos_no_consumen_id(self):
        siguiente = Empleado._siguiente_id
        with self.assertRaises(ValidacionError):
            Empleado("Nombre", "dir", "123", "correo-malo", date(2025, 1, 1), 1000)
        self.assertEqual(Empleado._siguiente_id, siguiente)

    def test_un_empleado_un_solo_departamento(self):
        e = self.nuevo_empleado()
        d1, d2 = Departamento("Ventas", self.admin), Departamento("Investigación", self.admin)
        d1.asignar_empleado(e)
        d2.asignar_empleado(e)                       # reasignación
        self.assertIs(e.departamento, d2)
        self.assertNotIn(e, d1.get_empleados())

    def test_horas_requieren_proyecto_asignado(self):
        e = self.nuevo_empleado()
        p = Proyecto("Paneles", "Paneles solares", date(2025, 1, 1))
        with self.assertRaises(ReglaNegocioError):
            e.registrar_horas(date.today(), 5, "Pruebas", p)
        e.asignar_proyecto(p)
        r = e.registrar_horas(date.today(), 5, "Pruebas", p)
        self.assertIs(r.empleado, e)                 # composición: el registro conoce a su dueño

    def test_no_horas_futuras_ni_excesivas(self):
        e = self.nuevo_empleado(); p = Proyecto("P1", "desc", date(2025, 1, 1)); e.asignar_proyecto(p)
        with self.assertRaises(ValidacionError):
            e.registrar_horas(date.today() + timedelta(days=1), 5, "x tareas", p)
        with self.assertRaises(ValidacionError):
            e.registrar_horas(date.today(), 30, "tareas", p)


class TestCRUDyBD(BaseTest):
    def test_datos_personales_se_guardan_cifrados(self):
        e = self.nuevo_empleado()
        fila = self.bd.consultar("SELECT * FROM empleados WHERE id=?", (e.id,))[0]
        for campo in ("direccion_cif", "telefono_cif", "correo_cif", "salario_cif"):
            self.assertNotIn("Siempre Viva", fila[campo]); self.assertNotIn("camila@eco.cl", fila[campo])
        self.assertEqual(self.r_emp.obtener(e.id).correo, "camila@eco.cl")   # y se leen bien

    def test_crud_empleado(self):
        e = self.nuevo_empleado()
        self.assertEqual(len(self.personal.listar_empleados(self.sesion)), 2)
        self.personal.editar_empleado(self.sesion, e.id, {"telefono": "+56900000000", "salario": 1_000_000})
        self.assertEqual(self.r_emp.obtener(e.id).salario, 1_000_000)
        self.assertEqual(len(self.personal.buscar_empleados(self.sesion, "Camila")), 1)
        self.personal.eliminar_empleado(self.sesion, e.id)
        self.assertIsNone(self.r_emp.obtener(e.id))

    def test_editar_con_dato_invalido_no_modifica_la_bd(self):
        e = self.nuevo_empleado()
        with self.assertRaises(ValidacionError):
            self.personal.editar_empleado(self.sesion, e.id, {"correo": "malo"})
        self.assertEqual(self.r_emp.obtener(e.id).correo, "camila@eco.cl")

    def test_inyeccion_sql_no_funciona(self):
        self.nuevo_empleado()
        with self.assertRaises(ValidacionError):           # la validación la rechaza...
            self.personal.buscar_empleados(self.sesion, "' OR '1'='1")
        # ...y aunque llegara a la capa de datos, el parámetro (?) lo trata como texto
        self.assertEqual(self.r_emp.buscar_por_nombre("' OR '1'='1"), [])
        self.assertEqual(len(self.r_emp.listar()), 2)

    def test_crud_departamentos_y_reasignacion(self):
        e = self.nuevo_empleado()
        d1 = self.personal.crear_departamento(self.sesion, "Ventas", self.admin)
        d2 = self.personal.crear_departamento(self.sesion, "Recursos Humanos", self.admin)
        self.personal.asignar_a_departamento(self.sesion, e.id, d1.id)
        self.personal.asignar_a_departamento(self.sesion, e.id, d2.id)
        self.assertEqual(len(self.r_dep.obtener(d1.id).get_empleados()), 0)
        self.assertEqual(len(self.r_dep.obtener(d2.id).get_empleados()), 1)
        self.personal.editar_departamento(self.sesion, d2.id, nombre="RR.HH.")
        self.assertEqual(len(self.personal.buscar_departamento(self.sesion, "RR")), 1)
        self.personal.eliminar_departamento(self.sesion, d2.id)
        self.assertIsNone(self.r_dep.obtener(d2.id))
        self.assertIsNotNone(self.r_emp.obtener(e.id))     # el empleado NO se borra (agregación)

    def test_departamento_duplicado_falla_controlado(self):
        self.personal.crear_departamento(self.sesion, "Ventas", self.admin)
        with self.assertRaises(ErrorBaseDatos):
            self.personal.crear_departamento(self.sesion, "Ventas", self.admin)

    def test_no_se_puede_eliminar_al_gerente_de_un_departamento(self):
        self.personal.crear_departamento(self.sesion, "Ventas", self.admin)
        with self.assertRaises(ErrorBaseDatos):
            self.personal.eliminar_empleado(self.sesion, self.admin.id)

    def test_proyectos_asignacion_y_registro_de_horas(self):
        e = self.nuevo_empleado()
        p = self.proyectos.crear_proyecto(self.sesion, "Reciclaje de baterías", "Reciclaje", date(2025, 5, 1))
        with self.assertRaises(ReglaNegocioError):          # sin asignar no puede registrar
            self.proyectos.registrar_horas(self.sesion, e.id, p.id, date.today(), 4, "Pruebas piloto")
        self.proyectos.asignar_empleado(self.sesion, e.id, p.id)
        r = self.proyectos.registrar_horas(self.sesion, e.id, p.id, date.today(), 4, "Pruebas piloto")
        self.assertIsNotNone(r.id)
        self.assertEqual(len(self.proyectos.listar_registros(self.sesion)), 1)
        self.proyectos.desasignar_empleado(self.sesion, e.id, p.id)
        self.proyectos.editar_proyecto(self.sesion, p.id, {"nombre": "Reciclaje v2"})
        self.proyectos.eliminar_proyecto(self.sesion, p.id)
        self.assertEqual(self.proyectos.listar_proyectos(self.sesion), [])

    def test_empleado_solo_registra_sus_propias_horas(self):
        e1, e2 = self.nuevo_empleado("Ana Uno", "a1@eco.cl"), self.nuevo_empleado("Beto Dos", "b2@eco.cl")
        p = self.proyectos.crear_proyecto(self.sesion, "P1", "descripcion", date(2025, 1, 1))
        self.proyectos.asignar_empleado(self.sesion, e1.id, p.id)
        self.proyectos.asignar_empleado(self.sesion, e2.id, p.id)
        s2 = Sesion(Usuario("beto.dos", "Clave-Segura-999", Rol.EMPLEADO, e2))
        with self.assertRaises(AccesoDenegadoError):
            self.proyectos.registrar_horas(s2, e1.id, p.id, date.today(), 3, "ajenas")
        self.proyectos.registrar_horas(s2, e2.id, p.id, date.today(), 3, "propias")
        with self.assertRaises(AccesoDenegadoError):
            self.personal.listar_empleados(s2)             # sin permiso de empleados
