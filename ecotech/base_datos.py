"""Acceso a datos con SQLite (librería oficial `sqlite3`).

Regla de oro de seguridad: TODAS las consultas usan parámetros (?), nunca se
concatenan datos del usuario dentro del SQL. Eso evita la inyección SQL.
Los datos personales del empleado se guardan CIFRADOS.
"""
from __future__ import annotations

import sqlite3
from datetime import date, datetime

from .dominio import Departamento, Empleado, Proyecto, RegistroTiempo
from .excepciones import ErrorBaseDatos, ReglaNegocioError
from .seguridad import Rol, ServicioSeguridad, Usuario

ESQUEMA = """
CREATE TABLE IF NOT EXISTS empleados (
    id INTEGER PRIMARY KEY,
    nombre TEXT NOT NULL,
    direccion_cif TEXT NOT NULL,
    telefono_cif TEXT NOT NULL,
    correo_cif TEXT NOT NULL,
    fecha_inicio TEXT NOT NULL,
    salario_cif TEXT NOT NULL,
    departamento_id INTEGER REFERENCES departamentos(id) ON DELETE SET NULL
);
CREATE TABLE IF NOT EXISTS departamentos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nombre TEXT NOT NULL UNIQUE,
    gerente_id INTEGER NOT NULL REFERENCES empleados(id) ON DELETE RESTRICT
);
CREATE TABLE IF NOT EXISTS proyectos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nombre TEXT NOT NULL UNIQUE,
    descripcion TEXT NOT NULL,
    fecha_inicio TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS empleado_proyecto (
    empleado_id INTEGER NOT NULL REFERENCES empleados(id) ON DELETE CASCADE,
    proyecto_id INTEGER NOT NULL REFERENCES proyectos(id) ON DELETE CASCADE,
    PRIMARY KEY (empleado_id, proyecto_id)
);
CREATE TABLE IF NOT EXISTS registros_tiempo (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    empleado_id INTEGER NOT NULL REFERENCES empleados(id) ON DELETE CASCADE,
    proyecto_id INTEGER NOT NULL REFERENCES proyectos(id) ON DELETE CASCADE,
    fecha TEXT NOT NULL,
    horas REAL NOT NULL CHECK (horas > 0 AND horas <= 24),
    descripcion TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS usuarios (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nombre_usuario TEXT NOT NULL UNIQUE,
    hash_contrasena TEXT NOT NULL,
    rol TEXT NOT NULL,
    empleado_id INTEGER NOT NULL UNIQUE REFERENCES empleados(id) ON DELETE CASCADE,
    intentos_fallidos INTEGER NOT NULL DEFAULT 0,
    bloqueado_hasta TEXT
);
CREATE TABLE IF NOT EXISTS indicadores_cache (
    codigo TEXT PRIMARY KEY,
    valor REAL NOT NULL,
    fecha_dato TEXT NOT NULL,
    consultado_en TEXT NOT NULL
);
"""


class BaseDatos:
    """Encapsula la conexión: ningún otro módulo toca `sqlite3` directamente."""

    def __init__(self, ruta: str = ":memory:"):
        try:
            self._con = sqlite3.connect(ruta)
            self._con.row_factory = sqlite3.Row
            self._con.execute("PRAGMA foreign_keys = ON")   # SQLite lo trae apagado
            self._con.executescript(ESQUEMA)
            self._con.commit()
        except sqlite3.Error as e:
            raise ErrorBaseDatos("No se pudo abrir la base de datos.") from e

    def ejecutar(self, sql: str, params: tuple = ()) -> sqlite3.Cursor:
        try:
            with self._con:          # commit si todo sale bien, rollback si falla
                return self._con.execute(sql, params)
        except sqlite3.IntegrityError as e:
            raise ErrorBaseDatos("La operación viola una restricción de datos "
                                 "(duplicado o dato en uso).") from e
        except sqlite3.Error as e:
            raise ErrorBaseDatos("Error al escribir en la base de datos.") from e

    def consultar(self, sql: str, params: tuple = ()) -> list[sqlite3.Row]:
        try:
            return self._con.execute(sql, params).fetchall()
        except sqlite3.Error as e:
            raise ErrorBaseDatos("Error al consultar la base de datos.") from e

    def cerrar(self) -> None:
        self._con.close()


def _escapar_like(texto: str) -> str:
    return texto.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


class RepositorioEmpleados:
    def __init__(self, bd: BaseDatos, seguridad: ServicioSeguridad):
        self._bd, self._seg = bd, seguridad
        fila = bd.consultar("SELECT COALESCE(MAX(id), 0) AS m FROM empleados")[0]
        Empleado.sincronizar_contador(fila["m"])

    def _a_empleado(self, f) -> Empleado:
        d = self._seg.descifrar
        return Empleado(f["nombre"], d(f["direccion_cif"]), d(f["telefono_cif"]),
                        d(f["correo_cif"]), date.fromisoformat(f["fecha_inicio"]),
                        float(d(f["salario_cif"])), id_empleado=f["id"])

    def insertar(self, e: Empleado) -> None:
        c = self._seg.cifrar
        self._bd.ejecutar(
            "INSERT INTO empleados (id, nombre, direccion_cif, telefono_cif, correo_cif,"
            " fecha_inicio, salario_cif) VALUES (?,?,?,?,?,?,?)",
            (e.id, e.nombre, c(e.direccion), c(e.telefono), c(e.correo),
             e.fecha_inicio_contrato.isoformat(), c(str(e.salario))))

    def obtener(self, id_empleado: int) -> Empleado | None:
        filas = self._bd.consultar("SELECT * FROM empleados WHERE id = ?", (id_empleado,))
        return self._a_empleado(filas[0]) if filas else None

    def listar(self) -> list[Empleado]:
        return [self._a_empleado(f) for f in
                self._bd.consultar("SELECT * FROM empleados ORDER BY id")]

    def buscar_por_nombre(self, texto: str) -> list[Empleado]:
        patron = f"%{_escapar_like(texto)}%"
        return [self._a_empleado(f) for f in self._bd.consultar(
            "SELECT * FROM empleados WHERE nombre LIKE ? ESCAPE '\\' ORDER BY id", (patron,))]

    def actualizar(self, e: Empleado) -> None:
        c = self._seg.cifrar
        cur = self._bd.ejecutar(
            "UPDATE empleados SET nombre=?, direccion_cif=?, telefono_cif=?, correo_cif=?,"
            " fecha_inicio=?, salario_cif=? WHERE id=?",
            (e.nombre, c(e.direccion), c(e.telefono), c(e.correo),
             e.fecha_inicio_contrato.isoformat(), c(str(e.salario)), e.id))
        if cur.rowcount == 0:
            raise ReglaNegocioError("El empleado no existe.")

    def eliminar(self, id_empleado: int) -> None:
        cur = self._bd.ejecutar("DELETE FROM empleados WHERE id = ?", (id_empleado,))
        if cur.rowcount == 0:
            raise ReglaNegocioError("El empleado no existe.")

    def asignar_departamento(self, id_empleado: int, id_departamento: int | None) -> None:
        self._bd.ejecutar("UPDATE empleados SET departamento_id = ? WHERE id = ?",
                          (id_departamento, id_empleado))

    def id_departamento_de(self, id_empleado: int) -> int | None:
        f = self._bd.consultar("SELECT departamento_id FROM empleados WHERE id = ?",
                               (id_empleado,))
        return f[0]["departamento_id"] if f else None


class RepositorioDepartamentos:
    def __init__(self, bd: BaseDatos, repo_empleados: RepositorioEmpleados):
        self._bd, self._emp = bd, repo_empleados

    def _a_departamento(self, f) -> Departamento:
        gerente = self._emp.obtener(f["gerente_id"])
        d = Departamento(f["nombre"], gerente, id_departamento=f["id"])
        for fe in self._bd.consultar("SELECT id FROM empleados WHERE departamento_id = ?",
                                     (f["id"],)):
            d.asignar_empleado(self._emp.obtener(fe["id"]))
        return d

    def insertar(self, d: Departamento) -> None:
        cur = self._bd.ejecutar("INSERT INTO departamentos (nombre, gerente_id) VALUES (?,?)",
                                (d.get_nombre(), d.gerente.id))
        d._asignar_id(cur.lastrowid)

    def obtener(self, id_departamento: int) -> Departamento | None:
        f = self._bd.consultar("SELECT * FROM departamentos WHERE id = ?", (id_departamento,))
        return self._a_departamento(f[0]) if f else None

    def listar(self) -> list[Departamento]:
        return [self._a_departamento(f) for f in
                self._bd.consultar("SELECT * FROM departamentos ORDER BY id")]

    def buscar_por_nombre(self, texto: str) -> list[Departamento]:
        patron = f"%{_escapar_like(texto)}%"
        return [self._a_departamento(f) for f in self._bd.consultar(
            "SELECT * FROM departamentos WHERE nombre LIKE ? ESCAPE '\\' ORDER BY id", (patron,))]

    def actualizar(self, d: Departamento) -> None:
        cur = self._bd.ejecutar("UPDATE departamentos SET nombre=?, gerente_id=? WHERE id=?",
                                (d.get_nombre(), d.gerente.id, d.id))
        if cur.rowcount == 0:
            raise ReglaNegocioError("El departamento no existe.")

    def eliminar(self, id_departamento: int) -> None:
        # ON DELETE SET NULL deja a sus empleados sin departamento (no los borra)
        cur = self._bd.ejecutar("DELETE FROM departamentos WHERE id = ?", (id_departamento,))
        if cur.rowcount == 0:
            raise ReglaNegocioError("El departamento no existe.")


class RepositorioProyectos:
    def __init__(self, bd: BaseDatos, repo_empleados: RepositorioEmpleados):
        self._bd, self._emp = bd, repo_empleados

    def _a_proyecto(self, f) -> Proyecto:
        return Proyecto(f["nombre"], f["descripcion"], date.fromisoformat(f["fecha_inicio"]),
                        id_proyecto=f["id"])

    def insertar(self, p: Proyecto) -> None:
        cur = self._bd.ejecutar(
            "INSERT INTO proyectos (nombre, descripcion, fecha_inicio) VALUES (?,?,?)",
            (p.get_nombre(), p.get_descripcion(), p.get_fecha_inicio().isoformat()))
        p._asignar_id(cur.lastrowid)

    def obtener(self, id_proyecto: int) -> Proyecto | None:
        f = self._bd.consultar("SELECT * FROM proyectos WHERE id = ?", (id_proyecto,))
        return self._a_proyecto(f[0]) if f else None

    def listar(self) -> list[Proyecto]:
        return [self._a_proyecto(f) for f in
                self._bd.consultar("SELECT * FROM proyectos ORDER BY id")]

    def actualizar(self, p: Proyecto) -> None:
        cur = self._bd.ejecutar(
            "UPDATE proyectos SET nombre=?, descripcion=?, fecha_inicio=? WHERE id=?",
            (p.get_nombre(), p.get_descripcion(), p.get_fecha_inicio().isoformat(), p.id))
        if cur.rowcount == 0:
            raise ReglaNegocioError("El proyecto no existe.")

    def eliminar(self, id_proyecto: int) -> None:
        cur = self._bd.ejecutar("DELETE FROM proyectos WHERE id = ?", (id_proyecto,))
        if cur.rowcount == 0:
            raise ReglaNegocioError("El proyecto no existe.")

    def asignar_empleado(self, id_empleado: int, id_proyecto: int) -> None:
        self._bd.ejecutar("INSERT OR IGNORE INTO empleado_proyecto VALUES (?,?)",
                          (id_empleado, id_proyecto))

    def desasignar_empleado(self, id_empleado: int, id_proyecto: int) -> None:
        self._bd.ejecutar("DELETE FROM empleado_proyecto WHERE empleado_id=? AND proyecto_id=?",
                          (id_empleado, id_proyecto))

    def proyectos_de(self, id_empleado: int) -> list[Proyecto]:
        return [self._a_proyecto(f) for f in self._bd.consultar(
            "SELECT p.* FROM proyectos p JOIN empleado_proyecto ep ON ep.proyecto_id = p.id"
            " WHERE ep.empleado_id = ? ORDER BY p.id", (id_empleado,))]

    def empleados_de(self, id_proyecto: int) -> list[Empleado]:
        return [self._emp.obtener(f["empleado_id"]) for f in self._bd.consultar(
            "SELECT empleado_id FROM empleado_proyecto WHERE proyecto_id = ?", (id_proyecto,))]


class RepositorioRegistros:
    def __init__(self, bd: BaseDatos, repo_empleados: RepositorioEmpleados,
                 repo_proyectos: RepositorioProyectos):
        self._bd, self._emp, self._proy = bd, repo_empleados, repo_proyectos

    def insertar(self, r: RegistroTiempo) -> None:
        cur = self._bd.ejecutar(
            "INSERT INTO registros_tiempo (empleado_id, proyecto_id, fecha, horas, descripcion)"
            " VALUES (?,?,?,?,?)",
            (r.empleado.id, r.proyecto.id, r.get_fecha().isoformat(), r.get_horas(),
             r.get_descripcion()))
        r._asignar_id(cur.lastrowid)

    def listar(self, id_empleado: int | None = None) -> list[RegistroTiempo]:
        if id_empleado is None:
            filas = self._bd.consultar("SELECT * FROM registros_tiempo ORDER BY fecha, id")
        else:
            filas = self._bd.consultar(
                "SELECT * FROM registros_tiempo WHERE empleado_id = ? ORDER BY fecha, id",
                (id_empleado,))
        registros = []
        for f in filas:
            r = RegistroTiempo(date.fromisoformat(f["fecha"]), f["horas"], f["descripcion"],
                               self._proy.obtener(f["proyecto_id"]), id_registro=f["id"])
            r._empleado = self._emp.obtener(f["empleado_id"])
            registros.append(r)
        return registros


class RepositorioUsuarios:
    def __init__(self, bd: BaseDatos, repo_empleados: RepositorioEmpleados):
        self._bd, self._emp = bd, repo_empleados

    def insertar(self, u: Usuario) -> None:
        cur = self._bd.ejecutar(
            "INSERT INTO usuarios (nombre_usuario, hash_contrasena, rol, empleado_id)"
            " VALUES (?,?,?,?)", (u.nombre_usuario, u.hash_contrasena, u.rol.value,
                                  u.empleado.id))
        u._asignar_id(cur.lastrowid)

    def existe_alguno(self) -> bool:
        return self._bd.consultar("SELECT COUNT(*) AS n FROM usuarios")[0]["n"] > 0

    def obtener_por_nombre(self, nombre_usuario: str):
        """Devuelve (Usuario, intentos_fallidos, bloqueado_hasta) o None."""
        f = self._bd.consultar("SELECT * FROM usuarios WHERE nombre_usuario = ?",
                               (nombre_usuario,))
        if not f:
            return None
        f = f[0]
        u = Usuario(f["nombre_usuario"], None, Rol(f["rol"]),
                    self._emp.obtener(f["empleado_id"]), id_usuario=f["id"],
                    hash_contrasena=f["hash_contrasena"])
        bloqueo = datetime.fromisoformat(f["bloqueado_hasta"]) if f["bloqueado_hasta"] else None
        return u, f["intentos_fallidos"], bloqueo

    def registrar_fallo(self, id_usuario: int, intentos: int, bloqueado_hasta) -> None:
        self._bd.ejecutar("UPDATE usuarios SET intentos_fallidos=?, bloqueado_hasta=? WHERE id=?",
                          (intentos, bloqueado_hasta.isoformat() if bloqueado_hasta else None,
                           id_usuario))

    def reiniciar_fallos(self, id_usuario: int) -> None:
        self.registrar_fallo(id_usuario, 0, None)


class RepositorioIndicadores:
    """Almacenamiento local de lo consumido desde la API (caché)."""

    def __init__(self, bd: BaseDatos):
        self._bd = bd

    def guardar(self, codigo: str, valor: float, fecha_dato: str) -> None:
        self._bd.ejecutar(
            "INSERT INTO indicadores_cache (codigo, valor, fecha_dato, consultado_en)"
            " VALUES (?,?,?,?) ON CONFLICT(codigo) DO UPDATE SET valor=excluded.valor,"
            " fecha_dato=excluded.fecha_dato, consultado_en=excluded.consultado_en",
            (codigo, valor, fecha_dato, datetime.now().isoformat(timespec="seconds")))

    def obtener(self, codigo: str):
        f = self._bd.consultar("SELECT * FROM indicadores_cache WHERE codigo = ?", (codigo,))
        return dict(f[0]) if f else None
