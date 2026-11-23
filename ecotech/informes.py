"""Paquete Informes: Informe (abstracta), InformePDF, InformeExcel.

Polimorfismo: quien genera un informe llama a `exportar()` sin saber el formato.
Minimización de datos: el informe NO incluye salario ni dirección.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import date
from pathlib import Path

from .dominio import Departamento, Empleado, Proyecto, RegistroTiempo
from .excepciones import ErrorEcoTech, ValidacionError
from .seguridad import Validador


def _neutralizar(valor) -> str:
    """Evita 'inyección de fórmulas' en Excel: una celda que empiece con = + - @
    se ejecutaría como fórmula al abrir el archivo."""
    texto = str(valor)
    return "'" + texto if texto[:1] in ("=", "+", "-", "@") else texto


class Informe(ABC):
    CARPETA_SALIDA = Path("salidas")
    EXTENSION = ""

    def __init__(self, titulo: str):
        Validador.exigir(Validador.validar_texto(titulo, 100), "Título de informe inválido.")
        self._titulo = titulo.strip()
        self._fecha_generacion = date.today()
        self._secciones: dict[str, list[list[str]]] = {}

    def generar(self, empleados: list[Empleado], proyectos: list[Proyecto],
                departamentos: list[Departamento], registros: list[RegistroTiempo]) -> dict:
        self._secciones = {
            "Empleados": [["ID", "Nombre", "Correo", "Inicio de contrato", "Departamento"]] + [
                [e.id, e.nombre, e.correo, e.fecha_inicio_contrato.isoformat(),
                 e.departamento.get_nombre() if e.departamento else "-"] for e in empleados],
            "Departamentos": [["Departamento", "Gerente", "N° empleados"]] + [
                [d.get_nombre(), d.gerente.nombre, len(d.get_empleados())] for d in departamentos],
            "Proyectos": [["Proyecto", "Inicio", "Descripción"]] + [
                [p.get_nombre(), p.get_fecha_inicio().isoformat(), p.get_descripcion()]
                for p in proyectos],
            "Registros de tiempo": [["Fecha", "Empleado", "Proyecto", "Horas", "Tareas"]] + [
                [r.get_fecha().isoformat(), r.empleado.nombre if r.empleado else "-",
                 r.proyecto.get_nombre(), r.get_horas(), r.get_descripcion()] for r in registros],
        }
        return {"titulo": self._titulo, "fecha": self._fecha_generacion.isoformat(),
                "secciones": self._secciones}

    def _ruta_segura(self, nombre_archivo: str) -> Path:
        """Solo se escribe dentro de CARPETA_SALIDA (evita path traversal: ../../x)."""
        base = self.CARPETA_SALIDA.resolve()
        destino = (base / nombre_archivo).resolve()
        if destino.parent != base or destino.suffix.lower() != self.EXTENSION:
            raise ValidacionError(f"Nombre de archivo inválido (solo {self.EXTENSION}, "
                                  "sin carpetas).")
        base.mkdir(parents=True, exist_ok=True)
        return destino

    @abstractmethod
    def exportar(self, nombre_archivo: str) -> Path:
        """Cada subclase implementa su formato."""


class InformePDF(Informe):
    EXTENSION = ".pdf"

    def exportar(self, nombre_archivo: str) -> Path:
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import A4, landscape
        from reportlab.lib.styles import getSampleStyleSheet
        from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
        ruta = self._ruta_segura(nombre_archivo)
        try:
            estilos = getSampleStyleSheet()
            elementos = [Paragraph(self._titulo, estilos["Title"]),
                         Paragraph(f"Generado el {self._fecha_generacion}", estilos["Normal"])]
            for nombre, filas in self._secciones.items():
                elementos += [Spacer(1, 12), Paragraph(nombre, estilos["Heading2"])]
                datos = [[Paragraph(str(c), estilos["BodyText"]) for c in f] for f in filas]
                tabla = Table(datos, repeatRows=1)
                tabla.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey),
                                           ("GRID", (0, 0), (-1, -1), 0.4, colors.grey)]))
                elementos.append(tabla)
            SimpleDocTemplate(str(ruta), pagesize=landscape(A4)).build(elementos)
        except OSError as e:
            raise ErrorEcoTech("No se pudo escribir el archivo PDF.") from e
        return ruta


class InformeExcel(Informe):
    EXTENSION = ".xlsx"

    def exportar(self, nombre_archivo: str) -> Path:
        from openpyxl import Workbook
        ruta = self._ruta_segura(nombre_archivo)
        try:
            libro = Workbook()
            libro.remove(libro.active)
            for nombre, filas in self._secciones.items():
                hoja = libro.create_sheet(nombre[:31])
                for fila in filas:
                    hoja.append([_neutralizar(c) for c in fila])
            libro.save(ruta)
        except OSError as e:
            raise ErrorEcoTech("No se pudo escribir el archivo Excel.") from e
        return ruta
