"""Paquete Dominio del diagrama UML: Empleado, Departamento, Proyecto, RegistroTiempo.

Relaciones del UML y cómo se traducen a Python:
  Departamento <>-- Empleado   (agregación)  -> Departamento guarda una lista de Empleado
  Departamento --> Empleado    (gerente)     -> atributo _gerente
  Empleado <*>-- RegistroTiempo (composición)-> Empleado crea y guarda sus registros
  RegistroTiempo --> Proyecto  (asociación)  -> atributo _proyecto
  Empleado * -- * Proyecto     (asociación)  -> listas en ambos lados
"""
from __future__ import annotations

from datetime import date

from .excepciones import ReglaNegocioError
from .seguridad import Validador

exigir = Validador.exigir


class Empleado:
    _siguiente_id = 1  # atributo estático del UML: genera el ID único automático

    def __init__(self, nombre: str, direccion: str, telefono: str, correo: str,
                 fecha_inicio_contrato: date, salario: float,
                 id_empleado: int | None = None):
        # Se validan los datos ANTES de consumir un ID, así un error no deja huecos.
        self.nombre = nombre
        self.direccion = direccion
        self.telefono = telefono
        self.correo = correo
        self.fecha_inicio_contrato = fecha_inicio_contrato
        self.salario = salario
        if id_empleado is None:
            self._id = Empleado._siguiente_id
            Empleado._siguiente_id += 1
        else:  # empleado que ya existe en la base de datos
            self._id = id_empleado
            Empleado.sincronizar_contador(id_empleado)
        self._departamento: Departamento | None = None
        self._proyectos: list[Proyecto] = []
        self._registros: list[RegistroTiempo] = []

    @classmethod
    def sincronizar_contador(cls, ultimo_id: int) -> None:
        cls._siguiente_id = max(cls._siguiente_id, ultimo_id + 1)

    # --- encapsulamiento: atributos privados + propiedades que validan ---
    @property
    def id(self) -> int: return self._id

    @property
    def nombre(self) -> str: return self._nombre
    @nombre.setter
    def nombre(self, valor: str):
        exigir(Validador.validar_texto(valor, 100), "Nombre inválido.")
        self._nombre = valor.strip()

    @property
    def direccion(self) -> str: return self._direccion
    @direccion.setter
    def direccion(self, valor: str):
        exigir(Validador.validar_texto(valor, 200), "Dirección inválida.")
        self._direccion = valor.strip()

    @property
    def telefono(self) -> str: return self._telefono
    @telefono.setter
    def telefono(self, valor: str):
        exigir(Validador.validar_telefono(valor), "Teléfono inválido (7 a 15 dígitos).")
        self._telefono = valor

    @property
    def correo(self) -> str: return self._correo
    @correo.setter
    def correo(self, valor: str):
        exigir(Validador.validar_correo(valor), "Correo electrónico inválido.")
        self._correo = valor.lower()

    @property
    def fecha_inicio_contrato(self) -> date: return self._fecha_inicio_contrato
    @fecha_inicio_contrato.setter
    def fecha_inicio_contrato(self, valor: date):
        exigir(Validador.validar_fecha(valor), "Fecha de inicio de contrato inválida.")
        self._fecha_inicio_contrato = valor

    @property
    def salario(self) -> float: return self._salario
    @salario.setter
    def salario(self, valor: float):
        exigir(Validador.validar_salario(valor), "Salario inválido.")
        self._salario = float(valor)

    @property
    def departamento(self) -> Departamento | None: return self._departamento
    def get_proyectos(self) -> list[Proyecto]: return list(self._proyectos)
    def get_registros(self) -> list[RegistroTiempo]: return list(self._registros)

    # --- comportamiento ---
    def asignar_proyecto(self, proyecto: Proyecto) -> None:
        if proyecto not in self._proyectos:
            self._proyectos.append(proyecto)
            proyecto._registrar_empleado(self)

    def desasignar_proyecto(self, proyecto: Proyecto) -> None:
        if proyecto in self._proyectos:
            self._proyectos.remove(proyecto)
            proyecto._quitar_empleado(self)

    def registrar_horas(self, fecha: date, horas: float, descripcion: str,
                        proyecto: Proyecto) -> RegistroTiempo:
        """Composición: el registro se crea desde su dueño, el empleado."""
        if proyecto not in self._proyectos:
            raise ReglaNegocioError("El empleado no está asignado a ese proyecto.")
        registro = RegistroTiempo(fecha, horas, descripcion, proyecto)
        registro._empleado = self
        self._registros.append(registro)
        return registro

    def __eq__(self, otro):
        return isinstance(otro, Empleado) and self._id == otro._id
    def __hash__(self): return hash(self._id)
    def __repr__(self): return f"Empleado(id={self._id}, nombre={self._nombre!r})"


class Departamento:
    def __init__(self, nombre: str, gerente: Empleado, id_departamento: int | None = None):
        exigir(Validador.validar_texto(nombre, 100), "Nombre de departamento inválido.")
        exigir(isinstance(gerente, Empleado), "El departamento necesita un gerente (Empleado).")
        self._id = id_departamento
        self._nombre = nombre.strip()
        self._gerente = gerente
        self._empleados: list[Empleado] = []

    @property
    def id(self) -> int | None: return self._id
    @property
    def gerente(self) -> Empleado: return self._gerente
    def _asignar_id(self, i: int) -> None: self._id = i

    def get_nombre(self) -> str: return self._nombre
    def set_nombre(self, nombre: str) -> None:
        exigir(Validador.validar_texto(nombre, 100), "Nombre de departamento inválido.")
        self._nombre = nombre.strip()

    def cambiar_gerente(self, gerente: Empleado) -> None:
        exigir(isinstance(gerente, Empleado), "El gerente debe ser un Empleado.")
        self._gerente = gerente

    def asignar_empleado(self, empleado: Empleado) -> None:
        """Regla: un empleado pertenece a un solo departamento a la vez (reasigna)."""
        if empleado in self._empleados:
            return
        anterior = empleado.departamento
        if anterior is not None and anterior is not self:
            anterior.quitar_empleado(empleado)
        self._empleados.append(empleado)
        empleado._departamento = self

    def quitar_empleado(self, empleado: Empleado) -> None:
        if empleado in self._empleados:
            self._empleados.remove(empleado)
            empleado._departamento = None

    def get_empleados(self) -> list[Empleado]: return list(self._empleados)

    def __eq__(self, otro):
        return isinstance(otro, Departamento) and self._id is not None and self._id == otro._id
    def __hash__(self): return hash(self._id) if self._id is not None else id(self)
    def __repr__(self): return f"Departamento({self._nombre!r})"


class Proyecto:
    def __init__(self, nombre: str, descripcion: str, fecha_inicio: date,
                 id_proyecto: int | None = None):
        self._id = id_proyecto
        self._empleados: list[Empleado] = []
        self.editar(nombre, descripcion, fecha_inicio)

    @property
    def id(self) -> int | None: return self._id
    def _asignar_id(self, i: int) -> None: self._id = i

    def get_nombre(self) -> str: return self._nombre
    def get_descripcion(self) -> str: return self._descripcion
    def get_fecha_inicio(self) -> date: return self._fecha_inicio

    def editar(self, nombre: str, descripcion: str, fecha_inicio: date) -> None:
        exigir(Validador.validar_texto(nombre, 100), "Nombre de proyecto inválido.")
        exigir(Validador.validar_texto(descripcion, 500), "Descripción de proyecto inválida.")
        exigir(Validador.validar_fecha(fecha_inicio), "Fecha de inicio inválida.")
        self._nombre, self._descripcion = nombre.strip(), descripcion.strip()
        self._fecha_inicio = fecha_inicio

    def get_empleados(self) -> list[Empleado]: return list(self._empleados)

    # métodos "internos": los usa Empleado para mantener ambos lados sincronizados
    def _registrar_empleado(self, e: Empleado) -> None:
        if e not in self._empleados:
            self._empleados.append(e)
    def _quitar_empleado(self, e: Empleado) -> None:
        if e in self._empleados:
            self._empleados.remove(e)

    def __eq__(self, otro):
        return isinstance(otro, Proyecto) and self._id is not None and self._id == otro._id
    def __hash__(self): return hash(self._id) if self._id is not None else id(self)
    def __repr__(self): return f"Proyecto({self._nombre!r})"


class RegistroTiempo:
    """Inmutable una vez creado: solo tiene getters (trazabilidad de horas)."""

    def __init__(self, fecha: date, horas: float, descripcion: str, proyecto: Proyecto,
                 id_registro: int | None = None):
        exigir(Validador.validar_fecha(fecha), "Fecha inválida.")
        exigir(fecha <= date.today(), "No se pueden registrar horas en una fecha futura.")
        exigir(Validador.validar_horas(horas), "Las horas deben ser mayores a 0 y hasta 24.")
        exigir(Validador.validar_texto(descripcion, 300), "Descripción de tareas inválida.")
        exigir(isinstance(proyecto, Proyecto), "El registro debe asociarse a un proyecto.")
        self._fecha, self._horas = fecha, float(horas)
        self._descripcion, self._proyecto = descripcion.strip(), proyecto
        self._id = id_registro
        self._empleado: Empleado | None = None

    @property
    def id(self) -> int | None: return self._id
    def _asignar_id(self, i: int) -> None: self._id = i
    @property
    def empleado(self) -> Empleado | None: return self._empleado
    @property
    def proyecto(self) -> Proyecto: return self._proyecto
    def get_fecha(self) -> date: return self._fecha
    def get_horas(self) -> float: return self._horas
    def get_descripcion(self) -> str: return self._descripcion
