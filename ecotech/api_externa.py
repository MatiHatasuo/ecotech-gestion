"""Consumo seguro de una API externa: mindicador.cl (indicadores económicos de Chile).

Se usa `requests` (librería estándar de facto para HTTP en Python).
Medidas: solo HTTPS, lista blanca de indicadores, timeout, reintentos con espera,
manejo de cada código de respuesta, validación del JSON, caché local de respaldo,
y acceso restringido por sesión/permiso/límite de consultas.
"""
from __future__ import annotations

import logging
import time

import requests

from .base_datos import RepositorioIndicadores
from .excepciones import ErrorAPI
from .seguridad import Sesion

log = logging.getLogger(__name__)


class ClienteIndicadores:
    URL_BASE = "https://mindicador.cl/api"
    CODIGOS_PERMITIDOS = {"dolar", "uf", "euro", "utm"}
    TIMEOUT = (3.05, 8)     # (segundos para conectar, segundos para leer)
    REINTENTOS = 2
    ESPERA = 0.5

    def __init__(self, repo_indicadores: RepositorioIndicadores):
        self._repo = repo_indicadores

    def _solicitar(self, codigo: str) -> dict:
        """Una consulta HTTP con reintentos para fallos transitorios."""
        url = f"{self.URL_BASE}/{codigo}"
        ultimo_error = "desconocido"
        for intento in range(self.REINTENTOS + 1):
            try:
                resp = requests.get(url, timeout=self.TIMEOUT, headers={"Accept": "application/json"})
            except requests.exceptions.Timeout:
                ultimo_error = "tiempo de espera agotado"
            except requests.exceptions.ConnectionError:
                ultimo_error = "sin conexión con el servicio"
            except requests.exceptions.RequestException as e:
                log.warning("Error de red inesperado: %s", type(e).__name__)
                raise ErrorAPI("Error de red al consultar el servicio externo.") from e
            else:
                if resp.status_code == 200:
                    return self._extraer(resp, codigo)
                if resp.status_code == 404:
                    raise ErrorAPI("El indicador solicitado no existe en el servicio.")
                if resp.status_code == 429 or resp.status_code >= 500:   # transitorios
                    ultimo_error = f"servicio no disponible (código {resp.status_code})"
                else:                                                   # 400, 401, 403...
                    raise ErrorAPI(f"El servicio rechazó la consulta (código {resp.status_code}).")
            if intento < self.REINTENTOS:
                time.sleep(self.ESPERA * (2 ** intento))
        raise ErrorAPI(f"No se pudo consultar el servicio: {ultimo_error}.")

    @staticmethod
    def _extraer(resp, codigo: str) -> dict:
        """Valida la ESTRUCTURA del JSON antes de usar cualquier dato."""
        try:
            datos = resp.json()
            ultimo = datos["serie"][0]
            valor = float(ultimo["valor"])
            fecha = str(ultimo["fecha"])[:10]
        except (ValueError, KeyError, IndexError, TypeError) as e:
            raise ErrorAPI("La respuesta del servicio no tiene el formato esperado.") from e
        if valor <= 0:
            raise ErrorAPI("El servicio devolvió un valor inválido.")
        return {"codigo": codigo, "valor": valor, "fecha": fecha}

    def consultar(self, sesion: Sesion, codigo: str) -> dict:
        sesion.exigir_permiso("indicadores_api")
        if codigo not in self.CODIGOS_PERMITIDOS:        # lista blanca: no se arma la URL con basura
            raise ErrorAPI(f"Indicador no permitido. Opciones: {sorted(self.CODIGOS_PERMITIDOS)}")
        sesion.registrar_consulta_api()
        try:
            dato = self._solicitar(codigo)
        except ErrorAPI as error:
            en_cache = self._repo.obtener(codigo)
            if en_cache is None:
                raise
            log.warning("Usando caché para %s: %s", codigo, error)
            return {"codigo": codigo, "valor": en_cache["valor"], "fecha": en_cache["fecha_dato"],
                    "origen": "caché local (puede estar desactualizado)"}
        self._repo.guardar(dato["codigo"], dato["valor"], dato["fecha"])
        dato["origen"] = "API en línea"
        return dato

    def convertir_clp_a_usd(self, sesion: Sesion, monto_clp: float) -> dict:
        dolar = self.consultar(sesion, "dolar")
        return {"usd": round(monto_clp / dolar["valor"], 2), "tipo_cambio": dolar["valor"],
                "fecha": dolar["fecha"], "origen": dolar["origen"]}
