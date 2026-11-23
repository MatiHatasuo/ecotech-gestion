# Bitácora de uso de IA (Criterios 2.1.5 y 3.1.4)

## 1. Herramienta y fragmento generado con IA
La estructura inicial del proyecto en Python (`ecotech/*.py`, `main.py`, `tests/*`) fue generada con apoyo de **Claude (Anthropic)** tomando como base el diagrama de clases UML validado en la Unidad 1 y los requerimientos de seguridad y consumo de APIs de las Unidades 2 y 3.

**Prompt de referencia usado (17 de noviembre de 2026):**  
> *"Hola, necesito ayuda con la segunda parte del trabajo de Programación Orientada a Objetos Seguro (EcoTech Solutions). Te adjunto la guía y el contexto del modelo UML: implementa el sistema en Python aplicando programación orientada a objetos, conexión a base de datos con operaciones CRUD, manejo de errores y validaciones, seguridad (autenticación, cifrado/hash y control de acceso), consumo de API externa con caché y manejo de errores, además de pruebas unitarias y un menú de consola para probarlo."*

---

## 2. Errores, inconsistencias y vulnerabilidades detectadas y corregidas
Durante la revisión y ejecución del código generado, se identificaron y ajustaron los siguientes puntos:

| N.º | Hallazgo / Problema detectado | Ajuste realizado y justificación técnica |
|---|---|---|
| 1 | **Desalineación entre validación de texto y prevención de SQL Injection:** Una prueba inicial asumía que `Validador.validar_texto` debía bloquear comillas simples y punto y coma (`'; DROP TABLE...`), pero la lista blanca los permite para nombres válidos (ej. *O'Higgins*). | Se separaron responsabilidades: `Validador` valida formato y caracteres permitidos, mientras que la prevención contra inyección SQL recae exclusivamente en el uso de **consultas parametrizadas (`?`)** en `BaseDatos` (`base_datos.py`). Se actualizó la suite de pruebas para validar ambos mecanismos por separado. |
| 2 | **Validación de entrada bloqueando pruebas de inyección en Excel:** Al intentar probar la neutralización de fórmulas creando un proyecto con nombre `P=1`, `Validador.validar_texto` rechazaba el carácter `=`, impidiendo verificar el comportamiento de `InformeExcel`. | Se mantuvo el bloqueo estricto en la capa de dominio/entrada y se incorporó una prueba unitaria directa sobre la función `_neutralizar()` en `ecotech/informes.py` como **defensa en profundidad** frente a inyección de fórmulas (`=`, `+`, `-`, `@`). |
| 3 | **Brecha entre el UML de Unidad 1 y los requerimientos de seguridad de Unidad 3:** El diagrama original de la Unidad 1 no contemplaba control de sesión, bloqueo por intentos fallidos, capa de persistencia ni cliente HTTP. | Se incorporaron explícitamente las clases `Sesion` y `GestorAcceso` (`seguridad.py` y `gestores.py`), la capa de repositorios en SQLite (`base_datos.py`) y `ClienteIndicadores` (`api_externa.py`), documentando estas extensiones en el `README.md`. |
| 4 | **Exposición potencial de información interna en fallos de red o BD:** El código preliminar podía propagar mensajes técnicos de `requests` o `sqlite3` hacia la consola si ocurría una excepción no controlada. | Se centralizó el manejo de errores mediante una jerarquía propia (`ErrorEcoTech`, `ErrorBaseDatos`, `ErrorAPI`, `AutenticacionError`, `AccesoDenegadoError`) en `excepciones.py`, entregando mensajes genéricos al usuario y registrando la traza técnica únicamente en `ecotech.log`. |

---

## 3. Decisiones técnicas (Adoptar / Modificar / Descartar)

### Qué se adoptó
* **SQLite con librería oficial `sqlite3` (`base_datos.py`):** Elegido por ser estándar en Python, no requerir servidor externo para la evaluación y soportar integridad referencial (`PRAGMA foreign_keys = ON`) y transacciones atómicas (`with self._con:`).
* **Hash PBKDF2-HMAC-SHA256 con sal (`seguridad.py`):** Implementado con `hashlib.pbkdf2_hmac` (600.000 iteraciones) y comparación en tiempo constante (`hmac.compare_digest`) para evitar ataques de temporización, evitando almacenar contraseñas en texto plano.
* **Cifrado simétrico Fernet (`cryptography`) para datos sensibles:** Aplicado a dirección, teléfono, correo y salario de los empleados en `RepositorioEmpleados`, manteniendo la clave (`clave.key` o `ECOTECH_CLAVE`) fuera de la base de datos.
* **Consumo seguro de API externa con `requests` (`api_externa.py`):** Uso exclusivo de HTTPS (`https://mindicador.cl/api`), lista blanca de indicadores (`dolar`, `uf`, `euro`, `utm`), `timeout=(3.05, 8)`, reintentos con espera exponencial, validación estricta del JSON y respaldo en caché local (`indicadores_cache`).

### Qué se modificó
* **Control de autorización en la capa de negocio (`gestores.py`):** En lugar de restringir acciones únicamente ocultando opciones en el menú de consola (`main.py`), se exigió validar `sesion.exigir_permiso(...)` dentro de cada método de los gestores y restringir que el rol `EMPLEADO` solo registre sus propias horas.
* **Limitación de tasa de consultas a la API (`Sesion.registrar_consulta_api`):** Se ajustó la clase `Sesion` para limitar el consumo a un máximo de 10 consultas por minuto por sesión, evitando abuso o bloqueo por parte del servicio externo.
* **Minimización de datos y protección contra *Path Traversal* en informes (`informes.py`):** Se excluyeron salarios y direcciones de los reportes PDF y Excel, y se validó la ruta de salida (`_ruta_segura`) para impedir escritura fuera de la carpeta `salidas/`.

### Qué se descartó
* **Concatenación de consultas SQL con *f-strings*:** Descartado por riesgo crítico de inyección SQL; reemplazado al 100% por parámetros `?`.
* **Almacenar la clave de cifrado dentro de la base de datos o en el código fuente:** Descartado porque comprometería los datos cifrados si se filtra el archivo `.db` o el repositorio; se externalizó en archivo local con permisos restringidos o variable de entorno.
* **Mostrar trazas de error (*tracebacks*) en pantalla:** Descartado para evitar fuga de rutas internas, estructura de tablas o direcciones IP ante el usuario final.

---

## 4. Validación y pruebas realizadas
Se validó el funcionamiento integral del sistema mediante:
1. **Pruebas unitarias automatizadas (`python -m unittest discover -s tests -t .`):** Ejecución de los módulos `test_dominio_y_bd.py`, `test_seguridad.py` y `test_api_e_informes.py`, verificando reglas de negocio (un empleado por departamento, horas válidas solo en proyectos asignados), cifrado en BD, bloqueo tras 5 intentos fallidos, expiración de sesión a los 30 minutos, manejo de errores HTTP (`404`, `429`, `503`), respaldo con caché ante caída de red y generación polimórfica de informes PDF y Excel.
2. **Pruebas funcionales en consola (`python main.py`):** Verificación del flujo completo de arranque inicial (creación de `clave.key`, `ecotech.db` y primer usuario `ADMIN_RRHH`), inicio de sesión, operaciones CRUD de empleados, departamentos y proyectos, registro de horas, consulta en tiempo real de indicadores económicos y exportación de reportes en `salidas/`.
