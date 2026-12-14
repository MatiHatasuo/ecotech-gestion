"""Programa de consola del Sistema de Gestión Interna de EcoTech Solutions."""
from __future__ import annotations

import getpass
import logging
import os
import stat
from datetime import date
from pathlib import Path

from ecotech.api_externa import ClienteIndicadores
from ecotech.base_datos import (BaseDatos, RepositorioDepartamentos, RepositorioEmpleados,
                                RepositorioIndicadores, RepositorioProyectos,
                                RepositorioRegistros, RepositorioUsuarios)
from ecotech.dominio import Empleado
from ecotech.excepciones import ErrorEcoTech
from ecotech.gestores import GestorAcceso, GestorPersonal, GestorProyectos
from ecotech.informes import InformeExcel, InformePDF
from ecotech.seguridad import Rol, ServicioSeguridad, Validador

RUTA_BD = "ecotech.db"
RUTA_CLAVE = Path("clave.key")


def cargar_clave() -> bytes:
    """La clave de cifrado va FUERA de la BD: variable de entorno o archivo local."""
    desde_entorno = os.environ.get("ECOTECH_CLAVE")
    if desde_entorno:
        return desde_entorno.encode()
    if not RUTA_CLAVE.exists():
        RUTA_CLAVE.write_bytes(ServicioSeguridad.generar_clave())
        RUTA_CLAVE.chmod(stat.S_IRUSR | stat.S_IWUSR)    # solo el dueño puede leerla
        print(f"[Se creó {RUTA_CLAVE}. Guárdala: sin ella no se pueden leer los datos.]")
    return RUTA_CLAVE.read_bytes().strip()


def pedir(mensaje: str, convertir=str):
    """Pide un dato y repite hasta que sea convertible (sin romper el programa)."""
    while True:
        try:
            return convertir(input(mensaje).strip())
        except ValueError:
            print("  Dato inválido, intente nuevamente.")


def pedir_fecha(mensaje: str) -> date:
    return pedir(mensaje + " (AAAA-MM-DD): ", date.fromisoformat)


def mostrar_empleado(e, usd=None):
    extra = f" | ≈ US$ {usd['usd']:,.2f} ({usd['origen']})" if usd else ""
    print(f"  [{e.id}] {e.nombre} | {e.correo} | {e.telefono} | salario ${e.salario:,.0f}{extra}")


def configurar():
    bd = BaseDatos(RUTA_BD)
    seg = ServicioSeguridad(cargar_clave())
    r_emp = RepositorioEmpleados(bd, seg)
    r_dep = RepositorioDepartamentos(bd, r_emp)
    r_proy = RepositorioProyectos(bd, r_emp)
    r_reg = RepositorioRegistros(bd, r_emp, r_proy)
    r_usr = RepositorioUsuarios(bd, r_emp)
    return {
        "bd": bd, "r_emp": r_emp, "r_dep": r_dep, "r_proy": r_proy, "r_reg": r_reg,
        "acceso": GestorAcceso(r_usr), "personal": GestorPersonal(r_emp, r_dep),
        "proyectos": GestorProyectos(r_proy, r_emp, r_reg),
        "api": ClienteIndicadores(RepositorioIndicadores(bd)),
    }


def pedir_contrasena_nueva() -> str:
    """Pide la contraseña y la confirmación; solo repite ESTA pregunta si hay error."""
    while True:
        clave = getpass.getpass("Contraseña (10+ caracteres, mayús., minús., número, símbolo): ")
        if not Validador.validar_contrasena_segura(clave):
            print("  La contraseña no cumple la política de seguridad. Intente nuevamente.")
            continue
        if clave != getpass.getpass("Repita la contraseña: "):
            print("  Las contraseñas no coinciden. Intente nuevamente.")
            continue
        return clave


def arranque_primer_admin(c):
    print("=== Primer uso: crear al administrador de RR.HH. ===")
    while True:                                   # 1) datos del empleado
        try:
            e = Empleado(input("Nombre completo: ").strip(), input("Dirección: ").strip(),
                         input("Teléfono: ").strip(), input("Correo: ").strip(),
                         pedir_fecha("Inicio de contrato"), pedir("Salario: ", float))
            break
        except ErrorEcoTech as err:
            print(f"  Error: {err}")
    while True:                                   # 2) nombre de usuario
        usuario = input("Nombre de usuario: ").strip()
        if Validador.validar_nombre_usuario(usuario):
            break
        print("  Nombre de usuario inválido (3-30 caracteres: letras, números, . _ -).")
    clave = pedir_contrasena_nueva()              # 3) contraseña (se valida ANTES de guardar nada)
    try:
        c["r_emp"].insertar(e)
        c["acceso"].crear_usuario(usuario, clave, Rol.ADMIN_RRHH, e)
        print("Administrador creado.\n")
    except ErrorEcoTech as err:
        c["r_emp"].eliminar(e.id)                 # no deja un empleado huérfano si algo falla
        print(f"  Error: {err}")
        arranque_primer_admin(c)


def login(c):
    for _ in range(3):
        usuario = input("Usuario: ").strip()
        clave = getpass.getpass("Contraseña: ")
        try:
            return c["acceso"].iniciar_sesion(usuario, clave)
        except ErrorEcoTech as err:
            print(f"  {err}")
    return None


def crear_usuario(c, s):
    """Crea una cuenta de acceso para un empleado existente (solo ADMIN_RRHH)."""
    roles = {"1": Rol.ADMIN_RRHH, "2": Rol.GERENTE, "3": Rol.EMPLEADO}
    empleado = c["personal"].obtener_empleado(s, pedir("ID del empleado: ", int))
    nombre = input("Nombre de usuario: ").strip()
    rol = roles.get(input("Rol (1 ADMIN_RRHH, 2 GERENTE, 3 EMPLEADO): ").strip())
    if rol is None:
        print("  Rol inválido."); return
    clave = pedir_contrasena_nueva()
    c["acceso"].crear_usuario(nombre, clave, rol, empleado, sesion=s)
    print(f"  Usuario «{nombre}» creado con rol {rol.value}.")


def menu_empleados(c, s):
    g = c["personal"]
    while True:
        print("\n-- Empleados --\n1 Registrar  2 Listar  3 Buscar  4 Ver con salario en USD (API)"
              "  5 Editar  6 Eliminar  7 Crear usuario  0 Volver")
        op = input("> ").strip()
        try:
            if op == "1":
                e = g.registrar_empleado(s, {
                    "nombre": input("Nombre: ").strip(), "direccion": input("Dirección: ").strip(),
                    "telefono": input("Teléfono: ").strip(), "correo": input("Correo: ").strip(),
                    "fecha_inicio_contrato": pedir_fecha("Inicio de contrato"),
                    "salario": pedir("Salario: ", float)})
                print(f"  Registrado con ID {e.id}.")
            elif op == "2":
                for e in g.listar_empleados(s): mostrar_empleado(e)
            elif op == "3":
                for e in g.buscar_empleados(s, input("Nombre a buscar: ").strip()): mostrar_empleado(e)
            elif op == "4":
                e = g.obtener_empleado(s, pedir("ID: ", int))
                mostrar_empleado(e, c["api"].convertir_clp_a_usd(s, e.salario))
            elif op == "5":
                id_e = pedir("ID: ", int)
                campo = input("Campo (nombre/direccion/telefono/correo/salario): ").strip()
                valor = input("Nuevo valor: ").strip()
                g.editar_empleado(s, id_e, {campo: float(valor) if campo == "salario" else valor})
                print("  Actualizado.")
            elif op == "6":
                g.eliminar_empleado(s, pedir("ID: ", int)); print("  Eliminado.")
            elif op == "7":
                crear_usuario(c, s)
            elif op == "0":
                return
        except ValueError:
            print("  Dato numérico inválido.")
        except ErrorEcoTech as err:
            print(f"  Error: {err}")


def menu_departamentos(c, s):
    g = c["personal"]
    while True:
        print("\n-- Departamentos --\n1 Crear  2 Listar  3 Buscar  4 Editar nombre  5 Eliminar"
              "  6 Asignar/reasignar empleado  0 Volver")
        op = input("> ").strip()
        try:
            if op == "1":
                gerente = g.obtener_empleado(s, pedir("ID del gerente: ", int))
                d = g.crear_departamento(s, input("Nombre: ").strip(), gerente)
                print(f"  Creado con ID {d.id}.")
            elif op == "2":
                for d in g.listar_departamentos(s):
                    print(f"  [{d.id}] {d.get_nombre()} | gerente: {d.gerente.nombre} | "
                          f"empleados: {len(d.get_empleados())}")
            elif op == "3":
                for d in g.buscar_departamento(s, input("Nombre: ").strip()):
                    print(f"  [{d.id}] {d.get_nombre()}")
            elif op == "4":
                g.editar_departamento(s, pedir("ID: ", int), nombre=input("Nuevo nombre: ").strip())
                print("  Actualizado.")
            elif op == "5":
                g.eliminar_departamento(s, pedir("ID: ", int)); print("  Eliminado.")
            elif op == "6":
                g.asignar_a_departamento(s, pedir("ID empleado: ", int), pedir("ID departamento: ", int))
                print("  Asignado.")
            elif op == "0":
                return
        except ErrorEcoTech as err:
            print(f"  Error: {err}")


def menu_proyectos(c, s):
    g = c["proyectos"]
    while True:
        print("\n-- Proyectos --\n1 Crear  2 Listar  3 Editar  4 Eliminar  5 Asignar empleado"
              "  6 Desasignar empleado  0 Volver")
        op = input("> ").strip()
        try:
            if op == "1":
                p = g.crear_proyecto(s, input("Nombre: ").strip(), input("Descripción: ").strip(),
                                     pedir_fecha("Fecha de inicio"))
                print(f"  Creado con ID {p.id}.")
            elif op == "2":
                for p in g.listar_proyectos(s):
                    print(f"  [{p.id}] {p.get_nombre()} (inicio {p.get_fecha_inicio()})")
            elif op == "3":
                g.editar_proyecto(s, pedir("ID: ", int), {"nombre": input("Nuevo nombre: ").strip()})
                print("  Actualizado.")
            elif op == "4":
                g.eliminar_proyecto(s, pedir("ID: ", int)); print("  Eliminado.")
            elif op == "5":
                g.asignar_empleado(s, pedir("ID empleado: ", int), pedir("ID proyecto: ", int))
                print("  Asignado.")
            elif op == "6":
                g.desasignar_empleado(s, pedir("ID empleado: ", int), pedir("ID proyecto: ", int))
                print("  Desasignado.")
            elif op == "0":
                return
        except ErrorEcoTech as err:
            print(f"  Error: {err}")


def registrar_horas(c, s):
    try:
        id_e = s.usuario.empleado.id if s.usuario.rol is Rol.EMPLEADO else pedir("ID empleado: ", int)
        r = c["proyectos"].registrar_horas(s, id_e, pedir("ID proyecto: ", int),
                                           pedir_fecha("Fecha"), pedir("Horas: ", float),
                                           input("Tareas realizadas: ").strip())
        print(f"  Registro {r.id} guardado.")
    except ErrorEcoTech as err:
        print(f"  Error: {err}")


def informes(c, s):
    try:
        s.exigir_permiso("informes")
        formato = input("Formato (pdf/excel): ").strip().lower()
        clase = {"pdf": InformePDF, "excel": InformeExcel}.get(formato)
        if clase is None:
            print("  Formato no soportado."); return
        informe = clase("Informe de gestión EcoTech")
        informe.generar(c["r_emp"].listar(), c["r_proy"].listar(), c["r_dep"].listar(),
                        c["r_reg"].listar())
        ruta = informe.exportar(input("Nombre del archivo: ").strip())   # mismo código para ambos
        print(f"  Informe guardado en {ruta}")
    except ErrorEcoTech as err:
        print(f"  Error: {err}")


def indicador(c, s):
    try:
        d = c["api"].consultar(s, input("Indicador (dolar/uf/euro/utm): ").strip().lower())
        print(f"  {d['codigo']}: {d['valor']} al {d['fecha']}  [{d['origen']}]")
    except ErrorEcoTech as err:
        print(f"  Error: {err}")


def main():
    logging.basicConfig(filename="ecotech.log", level=logging.WARNING,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    try:
        c = configurar()
    except ErrorEcoTech as err:
        print(f"No se pudo iniciar el sistema: {err}"); return
    try:
        if not c["acceso"].hay_usuarios():
            arranque_primer_admin(c)
        s = login(c)
        if s is None:
            print("Demasiados intentos fallidos."); return
        while True:
            try:
                s.exigir_permiso("tiempo")  # comprueba que la sesión siga activa
            except ErrorEcoTech as err:
                print(err); return
            print(f"\n=== EcoTech | {s.usuario.nombre_usuario} ({s.usuario.rol.value}) ===")
            opciones = [("empleados", "Empleados", menu_empleados),
                        ("departamentos", "Departamentos", menu_departamentos),
                        ("proyectos", "Proyectos", menu_proyectos),
                        ("tiempo", "Registrar horas", registrar_horas),
                        ("informes", "Informes", informes),
                        ("indicadores_api", "Consultar indicador económico", indicador)]
            visibles = [o for o in opciones if s.usuario.tiene_permiso(o[0])]
            for i, (_, nombre, _) in enumerate(visibles, 1):
                print(f"{i}. {nombre}")
            print("0. Salir")
            op = input("> ").strip()
            if op == "0":
                return
            if op.isdigit() and 1 <= int(op) <= len(visibles):
                visibles[int(op) - 1][2](c, s)
    except (KeyboardInterrupt, EOFError):
        print("\nSaliendo...")
    except Exception:   # último recurso: nunca mostrar trazas ni datos internos al usuario
        logging.exception("Error inesperado")
        print("Ocurrió un error inesperado. Se registró en ecotech.log.")
    finally:
        c["bd"].cerrar()


if __name__ == "__main__":
    main()
