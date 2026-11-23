import unittest
from unittest.mock import MagicMock, patch

import requests

from ecotech.api_externa import ClienteIndicadores
from ecotech.dominio import Departamento
from ecotech.excepciones import AccesoDenegadoError, ErrorAPI, ValidacionError
from ecotech.informes import Informe, InformeExcel, InformePDF
from ecotech.seguridad import Rol, Sesion, Usuario
from tests.base import BaseTest
from datetime import date
import tempfile
from pathlib import Path


def respuesta(codigo, json_=None, lanza=False):
    r = MagicMock(); r.status_code = codigo
    if lanza: r.json.side_effect = ValueError("no es json")
    else: r.json.return_value = json_
    return r

OK = {"serie": [{"fecha": "2026-11-20T03:00:00.000Z", "valor": 950.5}]}


@patch("ecotech.api_externa.time.sleep")
class TestAPI(BaseTest):
    @patch("ecotech.api_externa.requests.get")
    def test_exito_guarda_en_cache(self, get, _s):
        get.return_value = respuesta(200, OK)
        d = self.api.consultar(self.sesion, "dolar")
        self.assertEqual((d["valor"], d["fecha"], d["origen"]), (950.5, "2026-11-20", "API en línea"))
        self.assertIsNotNone(self.api._repo.obtener("dolar"))
        self.assertEqual(get.call_args.kwargs["timeout"], ClienteIndicadores.TIMEOUT)

    @patch("ecotech.api_externa.requests.get")
    def test_codigos_http(self, get, _s):
        get.return_value = respuesta(404)
        with self.assertRaisesRegex(ErrorAPI, "no existe"): self.api.consultar(self.sesion, "dolar")
        get.return_value = respuesta(403)
        with self.assertRaisesRegex(ErrorAPI, "rechazó"): self.api.consultar(self.sesion, "dolar")

    @patch("ecotech.api_externa.requests.get")
    def test_error_500_reintenta_y_luego_falla(self, get, _s):
        get.return_value = respuesta(503)
        with self.assertRaises(ErrorAPI): self.api.consultar(self.sesion, "dolar")
        self.assertEqual(get.call_count, ClienteIndicadores.REINTENTOS + 1)

    @patch("ecotech.api_externa.requests.get")
    def test_recupera_tras_fallo_transitorio(self, get, _s):
        get.side_effect = [respuesta(503), respuesta(200, OK)]
        self.assertEqual(self.api.consultar(self.sesion, "dolar")["valor"], 950.5)

    @patch("ecotech.api_externa.requests.get")
    def test_timeout_y_conexion_usan_cache(self, get, _s):
        get.return_value = respuesta(200, OK); self.api.consultar(self.sesion, "dolar")
        for falla in (requests.exceptions.Timeout(), requests.exceptions.ConnectionError()):
            get.side_effect = falla
            d = self.api.consultar(self.sesion, "dolar")
            self.assertIn("caché", d["origen"]); self.assertEqual(d["valor"], 950.5)

    @patch("ecotech.api_externa.requests.get")
    def test_sin_cache_el_error_se_comunica_sin_detalles_internos(self, get, _s):
        get.side_effect = requests.exceptions.ConnectionError("detalle interno 10.0.0.5")
        with self.assertRaises(ErrorAPI) as cm: self.api.consultar(self.sesion, "uf")
        self.assertNotIn("10.0.0.5", str(cm.exception))

    @patch("ecotech.api_externa.requests.get")
    def test_json_invalido_o_estructura_inesperada(self, get, _s):
        for mala in (respuesta(200, lanza=True), respuesta(200, {"x": 1}), respuesta(200, {"serie": []}),
                     respuesta(200, {"serie": [{"fecha": "2026-01-01", "valor": "abc"}]}),
                     respuesta(200, {"serie": [{"fecha": "2026-01-01", "valor": -5}]})):
            get.return_value = mala
            with self.assertRaisesRegex(ErrorAPI, "formato|inválido"): self.api.consultar(self.sesion, "dolar")

    @patch("ecotech.api_externa.requests.get")
    def test_lista_blanca_y_no_se_llama_a_la_red(self, get, _s):
        with self.assertRaises(ErrorAPI): self.api.consultar(self.sesion, "../admin")
        get.assert_not_called()

    @patch("ecotech.api_externa.requests.get")
    def test_acceso_restringido_por_permiso_y_limite(self, get, _s):
        get.return_value = respuesta(200, OK)
        e = self.nuevo_empleado()
        s_emp = Sesion(Usuario("camila.r", "Clave-Segura-999", Rol.EMPLEADO, e))
        with self.assertRaises(AccesoDenegadoError): self.api.consultar(s_emp, "dolar")
        for _ in range(Sesion.MAX_CONSULTAS_API): self.api.consultar(self.sesion, "dolar")
        with self.assertRaisesRegex(AccesoDenegadoError, "Demasiadas"): self.api.consultar(self.sesion, "dolar")

    @patch("ecotech.api_externa.requests.get")
    def test_conversion_a_usd(self, get, _s):
        get.return_value = respuesta(200, OK)
        self.assertEqual(self.api.convertir_clp_a_usd(self.sesion, 950_500)["usd"], 1000.0)


class TestInformes(BaseTest):
    def setUp(self):
        super().setUp()
        self.tmp = tempfile.TemporaryDirectory(); Informe.CARPETA_SALIDA = Path(self.tmp.name)
        e = self.nuevo_empleado()
        d = Departamento("Ventas", self.admin); d.asignar_empleado(e)
        p = self.proyectos.crear_proyecto(self.sesion, "P1", "Proyecto de prueba", date(2025, 1, 1))
        self.proyectos.asignar_empleado(self.sesion, e.id, p.id)
        self.proyectos.registrar_horas(self.sesion, e.id, p.id, date.today(), 4, "Pruebas")
        self.args = ([e], [p], [d], self.r_reg.listar())

    def tearDown(self):
        self.tmp.cleanup(); super().tearDown()

    def test_polimorfismo_mismo_codigo_dos_formatos(self):
        for clase, ext in ((InformePDF, ".pdf"), (InformeExcel, ".xlsx")):
            inf = clase("Informe de prueba"); inf.generar(*self.args)
            ruta = inf.exportar("salida" + ext)
            self.assertTrue(ruta.exists() and ruta.stat().st_size > 0)

    def test_informe_es_abstracto(self):
        with self.assertRaises(TypeError): Informe("x")

    def test_no_incluye_salario_ni_direccion(self):
        inf = InformePDF("Informe"); datos = inf.generar(*self.args)
        self.assertNotIn("900000", str(datos)); self.assertNotIn("Siempre Viva", str(datos))

    def test_path_traversal_bloqueado(self):
        inf = InformeExcel("Informe"); inf.generar(*self.args)
        for malo in ("../fuera.xlsx", "sub/x.xlsx", "/tmp/x.xlsx", "archivo.exe"):
            with self.assertRaises(ValidacionError): inf.exportar(malo)

    def test_excel_neutraliza_formulas(self):
        # defensa en profundidad: aunque un dato con "=" llegara aquí, no queda como fórmula
        from ecotech.informes import _neutralizar
        for peligroso in ("=cmd|' /C calc'!A0", "+1+1", "-2", "@SUM(A1)"):
            self.assertTrue(_neutralizar(peligroso).startswith("'"))
        self.assertEqual(_neutralizar("Normal"), "Normal")
