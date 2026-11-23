# Sistema de Gestión Interna – EcoTech Solutions (Python)

Implementación del diagrama de clases UML de la Unidad 1 (evaluación Unidades 2 y 3, TI3V21).

## Cómo ejecutarlo
```bash
pip install -r requirements.txt
python main.py                    # la primera vez pide crear al administrador de RR.HH.
python -m unittest discover -s tests -t .      # 41 pruebas automáticas
```
La primera ejecución crea `ecotech.db` (SQLite) y `clave.key` (clave de cifrado de datos personales).
**No subas `clave.key` ni `ecotech.db` a ningún repositorio.** También puedes usar la variable de entorno `ECOTECH_CLAVE`.

## Estructura (y su relación con el UML)
| Archivo | Paquete UML | Contenido |
|---|---|---|
| `ecotech/dominio.py` | Dominio | `Empleado`, `Departamento`, `Proyecto`, `RegistroTiempo` |
| `ecotech/seguridad.py` | Seguridad | `Validador`, `ServicioSeguridad`, `Rol`, `Usuario`, `Sesion` |
| `ecotech/gestores.py` | Gestión | `GestorPersonal`, `GestorProyectos`, `GestorAcceso` |
| `ecotech/informes.py` | Informes | `Informe` (abstracta), `InformePDF`, `InformeExcel` |
| `ecotech/base_datos.py` | (persistencia) | `BaseDatos` + repositorios con CRUD en SQLite |
| `ecotech/api_externa.py` | (Unidad 3) | `ClienteIndicadores` (mindicador.cl) |
| `ecotech/excepciones.py` | — | jerarquía de errores propios |
| `main.py` | — | menú de consola |

### Cómo se tradujeron las relaciones del UML a Python
- **Agregación** Departamento ◇ Empleado → `Departamento._empleados` (lista); al borrar el departamento los empleados siguen existiendo (`ON DELETE SET NULL`).
- **Asociación «gerente»** → atributo `Departamento._gerente`.
- **Composición** Empleado ◆ RegistroTiempo → `Empleado.registrar_horas()` crea el registro y lo guarda en `_registros`; en la BD, `ON DELETE CASCADE`.
- **Asociación** RegistroTiempo → Proyecto → atributo `_proyecto`.
- **Asociación** Empleado * — * Proyecto → listas en ambos lados + tabla `empleado_proyecto`.
- **Herencia** InformePDF/InformeExcel → `Informe` (clase abstracta con `abc.ABC` y `@abstractmethod exportar`).
- **Dependencias «use»** → imports y llamadas (por ejemplo `Usuario` usa `ServicioSeguridad.verificar_contrasena`).

### Diferencias respecto al diagrama de la Unidad 1 (actualiza tu diagrama o explícalas en la defensa)
1. Se agregaron las clases **`Sesion`** y **`GestorAcceso`** (login, bloqueo, expiración): la Unidad 3 exige controles de sesión.
2. Se agregó **`ClienteIndicadores`** y **`ecotech/base_datos.py`** (repositorios): son las capas de API y persistencia que el diagrama dejó fuera a propósito.
3. Las entidades guardan un `id` de base de datos (`Departamento`, `Proyecto`, `RegistroTiempo`) y `RegistroTiempo` recibe su `proyecto` en el constructor y conoce a su `empleado`.
4. Los métodos de los gestores reciben `sesion` como primer parámetro (para verificar permisos).
5. Los nombres siguen la convención de Python (`snake_case`: `registrar_horas`, `asignar_empleado`).

## Medidas de seguridad implementadas
- **SQL injection:** todas las consultas usan parámetros `?`; nunca se concatena texto del usuario.
- **Contraseñas:** hash PBKDF2-HMAC-SHA256 con sal aleatoria y 600.000 iteraciones; comparación en tiempo constante; política de contraseña fuerte.
- **Datos personales cifrados** (dirección, teléfono, correo, salario) con Fernet (`cryptography`); la clave vive fuera de la BD.
- **Login:** mensaje de error idéntico para usuario o clave incorrectos, bloqueo de 5 min tras 5 fallos, sesión con expiración a 30 min.
- **Autorización por roles** en la lógica (`Sesion.exigir_permiso`), no solo en el menú; un EMPLEADO solo registra sus propias horas.
- **Validación con lista blanca** de caracteres y rangos en cada setter.
- **API:** HTTPS, lista blanca de indicadores, timeout, reintentos con espera, manejo de 200/404/429/5xx/otros, validación del JSON, caché local de respaldo, límite de 10 consultas por minuto por sesión.
- **Informes:** sin salario ni dirección; escritura solo dentro de `salidas/` (evita path traversal); neutralización de fórmulas en Excel.
- **Errores:** los mensajes al usuario no revelan rutas, SQL ni trazas; el detalle va a `ecotech.log`.

## Qué NO está probado
- La llamada real a mindicador.cl (las pruebas usan respuestas simuladas); pruébala tú con internet.
- La entrada de contraseña interactiva (`getpass`) en tu terminal.
