"""Paquete Gestión: GestorPersonal y GestorProyectos (más GestorAcceso para el login).

Los gestores NO guardan datos: coordinan casos de uso. Cada operación pública
recibe la `sesion` y exige el permiso del módulo (autorización en la lógica,
no solo en el menú).
"""
from __future__ import annotations

from datetime import date, datetime, timedelta

from .base_datos import (RepositorioDepartamentos, RepositorioEmpleados,
                         RepositorioProyectos, RepositorioRegistros, RepositorioUsuarios)
from .dominio import Departamento, Empleado, Proyecto, RegistroTiempo
from .excepciones import AccesoDenegadoError, AutenticacionError, ReglaNegocioError
from .seguridad import Rol, ServicioSeguridad, Sesion, Usuario, Validador


class GestorAcceso:
    MAX_INTENTOS = 5
    BLOQUEO = timedelta(minutes=5)
    _HASH_FALSO = None  # se usa para que el tiempo de respuesta no delate si el usuario existe

    def __init__(self, repo_usuarios: RepositorioUsuarios):
        self._repo = repo_usuarios

    def hay_usuarios(self) -> bool:
        return self._repo.existe_alguno()

    def crear_usuario(self, nombre_usuario: str, contrasena: str, rol: Rol,
                      empleado: Empleado, sesion: Sesion | None = None) -> Usuario:
        """Solo un ADMIN_RRHH crea usuarios, salvo el primer administrador (arranque)."""
        if self._repo.existe_alguno():
            if sesion is None:
                raise AccesoDenegadoError("Solo un administrador puede crear usuarios.")
            sesion.exigir_permiso("empleados")
        usuario = Usuario(nombre_usuario, contrasena, rol, empleado)
        self._repo.insertar(usuario)
        return usuario

    def iniciar_sesion(self, nombre_usuario: str, contrasena: str,
                       ahora: datetime | None = None) -> Sesion:
        ahora = ahora or datetime.now()
        mensaje = "Usuario o contraseña incorrectos."   # mismo mensaje siempre
        if not (Validador.validar_nombre_usuario(nombre_usuario) and isinstance(contrasena, str)
                and 0 < len(contrasena) <= 200):
            raise AutenticacionError(mensaje)
        encontrado = self._repo.obtener_por_nombre(nombre_usuario)
        if encontrado is None:
            if GestorAcceso._HASH_FALSO is None:
                GestorAcceso._HASH_FALSO = ServicioSeguridad.hashear_contrasena("x")
            ServicioSeguridad.verificar_contrasena(contrasena, GestorAcceso._HASH_FALSO)
            raise AutenticacionError(mensaje)
        usuario, intentos, bloqueado_hasta = encontrado
        if bloqueado_hasta and ahora < bloqueado_hasta:
            raise AutenticacionError("Cuenta bloqueada temporalmente. Intente más tarde.")
        if not usuario.autenticar(contrasena):
            intentos += 1
            bloqueo = ahora + self.BLOQUEO if intentos >= self.MAX_INTENTOS else None
            self._repo.registrar_fallo(usuario.id, 0 if bloqueo else intentos, bloqueo)
            raise AutenticacionError(mensaje)
        self._repo.reiniciar_fallos(usuario.id)
        return Sesion(usuario, ahora)


class GestorPersonal:
    def __init__(self, repo_empleados: RepositorioEmpleados,
                 repo_departamentos: RepositorioDepartamentos):
        self._emp, self._dep = repo_empleados, repo_departamentos

    # --- empleados ---
    def registrar_empleado(self, sesion: Sesion, datos: dict) -> Empleado:
        sesion.exigir_permiso("empleados")
        empleado = Empleado(datos["nombre"], datos["direccion"], datos["telefono"],
                            datos["correo"], datos["fecha_inicio_contrato"], datos["salario"])
        self._emp.insertar(empleado)       # el repositorio cifra los datos sensibles
        return empleado

    def listar_empleados(self, sesion: Sesion) -> list[Empleado]:
        sesion.exigir_permiso("empleados")
        return self._emp.listar()

    def buscar_empleados(self, sesion: Sesion, texto: str) -> list[Empleado]:
        sesion.exigir_permiso("empleados")
        Validador.exigir(Validador.validar_texto(texto, 100), "Texto de búsqueda inválido.")
        return self._emp.buscar_por_nombre(texto)

    def obtener_empleado(self, sesion: Sesion, id_empleado: int) -> Empleado:
        sesion.exigir_permiso("empleados")
        e = self._emp.obtener(id_empleado)
        if e is None:
            raise ReglaNegocioError("El empleado no existe.")
        return e

    def editar_empleado(self, sesion: Sesion, id_empleado: int, cambios: dict) -> Empleado:
        e = self.obtener_empleado(sesion, id_empleado)
        for campo, valor in cambios.items():
            if campo not in {"nombre", "direccion", "telefono", "correo", "salario"}:
                raise ReglaNegocioError("Campo no editable.")
            setattr(e, campo, valor)       # los setters validan
        self._emp.actualizar(e)
        return e

    def eliminar_empleado(self, sesion: Sesion, id_empleado: int) -> None:
        sesion.exigir_permiso("empleados")
        self._emp.eliminar(id_empleado)

    # --- departamentos ---
    def crear_departamento(self, sesion: Sesion, nombre: str, gerente: Empleado) -> Departamento:
        sesion.exigir_permiso("departamentos")
        d = Departamento(nombre, gerente)
        self._dep.insertar(d)
        return d

    def listar_departamentos(self, sesion: Sesion) -> list[Departamento]:
        sesion.exigir_permiso("departamentos")
        return self._dep.listar()

    def buscar_departamento(self, sesion: Sesion, nombre: str) -> list[Departamento]:
        sesion.exigir_permiso("departamentos")
        Validador.exigir(Validador.validar_texto(nombre, 100), "Texto de búsqueda inválido.")
        return self._dep.buscar_por_nombre(nombre)

    def editar_departamento(self, sesion: Sesion, id_departamento: int,
                            nombre: str | None = None, gerente: Empleado | None = None) -> Departamento:
        sesion.exigir_permiso("departamentos")
        d = self._dep.obtener(id_departamento)
        if d is None:
            raise ReglaNegocioError("El departamento no existe.")
        if nombre is not None:
            d.set_nombre(nombre)
        if gerente is not None:
            d.cambiar_gerente(gerente)
        self._dep.actualizar(d)
        return d

    def eliminar_departamento(self, sesion: Sesion, id_departamento: int) -> None:
        sesion.exigir_permiso("departamentos")
        self._dep.eliminar(id_departamento)

    def asignar_a_departamento(self, sesion: Sesion, id_empleado: int,
                               id_departamento: int) -> None:
        """Asigna o REASIGNA: un empleado queda en un solo departamento."""
        sesion.exigir_permiso("departamentos")
        e = self._emp.obtener(id_empleado)
        d = self._dep.obtener(id_departamento)
        if e is None or d is None:
            raise ReglaNegocioError("Empleado o departamento inexistente.")
        d.asignar_empleado(e)                                   # regla en el dominio
        self._emp.asignar_departamento(e.id, d.id)              # persistencia


class GestorProyectos:
    def __init__(self, repo_proyectos: RepositorioProyectos, repo_empleados: RepositorioEmpleados,
                 repo_registros: RepositorioRegistros):
        self._proy, self._emp, self._reg = repo_proyectos, repo_empleados, repo_registros

    def crear_proyecto(self, sesion: Sesion, nombre: str, descripcion: str,
                       fecha_inicio: date) -> Proyecto:
        sesion.exigir_permiso("proyectos")
        p = Proyecto(nombre, descripcion, fecha_inicio)
        self._proy.insertar(p)
        return p

    def listar_proyectos(self, sesion: Sesion) -> list[Proyecto]:
        sesion.exigir_permiso("proyectos")
        return self._proy.listar()

    def editar_proyecto(self, sesion: Sesion, id_proyecto: int, datos: dict) -> Proyecto:
        sesion.exigir_permiso("proyectos")
        p = self._proy.obtener(id_proyecto)
        if p is None:
            raise ReglaNegocioError("El proyecto no existe.")
        p.editar(datos.get("nombre", p.get_nombre()),
                 datos.get("descripcion", p.get_descripcion()),
                 datos.get("fecha_inicio", p.get_fecha_inicio()))
        self._proy.actualizar(p)
        return p

    def eliminar_proyecto(self, sesion: Sesion, id_proyecto: int) -> None:
        sesion.exigir_permiso("proyectos")
        self._proy.eliminar(id_proyecto)

    def asignar_empleado(self, sesion: Sesion, id_empleado: int, id_proyecto: int) -> None:
        sesion.exigir_permiso("proyectos")
        e, p = self._emp.obtener(id_empleado), self._proy.obtener(id_proyecto)
        if e is None or p is None:
            raise ReglaNegocioError("Empleado o proyecto inexistente.")
        e.asignar_proyecto(p)
        self._proy.asignar_empleado(e.id, p.id)

    def desasignar_empleado(self, sesion: Sesion, id_empleado: int, id_proyecto: int) -> None:
        sesion.exigir_permiso("proyectos")
        self._proy.desasignar_empleado(id_empleado, id_proyecto)

    def registrar_horas(self, sesion: Sesion, id_empleado: int, id_proyecto: int,
                        fecha: date, horas: float, descripcion: str) -> RegistroTiempo:
        sesion.exigir_permiso("tiempo")
        # Un EMPLEADO solo puede registrar horas propias
        if (sesion.usuario.rol is Rol.EMPLEADO
                and sesion.usuario.empleado.id != id_empleado):
            raise AccesoDenegadoError("Solo puede registrar sus propias horas.")
        e, p = self._emp.obtener(id_empleado), self._proy.obtener(id_proyecto)
        if e is None or p is None:
            raise ReglaNegocioError("Empleado o proyecto inexistente.")
        for asignado in self._proy.proyectos_de(e.id):   # cargar asignaciones guardadas
            e.asignar_proyecto(asignado)
        registro = e.registrar_horas(fecha, horas, descripcion, p)   # valida y aplica reglas
        self._reg.insertar(registro)
        return registro

    def listar_registros(self, sesion: Sesion) -> list[RegistroTiempo]:
        sesion.exigir_permiso("tiempo")
        if sesion.usuario.rol is Rol.EMPLEADO:
            return self._reg.listar(sesion.usuario.empleado.id)
        return self._reg.listar()
