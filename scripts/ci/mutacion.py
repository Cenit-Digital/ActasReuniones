"""Divide los módulos de Cosmic Ray. El umbral se evalúa sobre todos los mutantes."""

import json
import os
import sys
import tomllib
from pathlib import Path

PARTES = 8


def agrupar(modulos, indice):
    if indice not in range(PARTES) or not modulos or len(modulos) != len(set(modulos)):
        raise ValueError("Índice o lista de módulos de Cosmic Ray no válidos")
    return modulos[indice::PARTES]


def comprobar(datos, umbral, modulos):
    total = muertos = 0
    for indice in range(PARTES):
        valores = datos.get(f"parte_{indice}", "").split(",")
        if len(valores) != 3 or any(not v.isdecimal() for v in valores):
            raise ValueError(f"Falta el resultado de la parte {indice}")
        numero, n, m = map(int, valores)
        if numero != indice or m > n or bool(n) != bool(agrupar(modulos, indice)):
            raise ValueError(f"Parte {indice} incoherente")
        total += n
        muertos += m
    if not total or muertos / total < umbral:
        raise ValueError(f"Mutación insuficiente: {muertos}/{total}, umbral {umbral}")
    return total, muertos


def main():
    accion = sys.argv[1]
    if accion == "comprobar":
        datos = json.loads(os.environ["PARTES_MUTACION"])
        umbral = json.loads(Path("harness.config.json").read_text())["mutation"]["threshold"]
        modulos = tomllib.loads(Path("cosmic-ray.toml").read_text())["cosmic-ray"]["module-path"]
        total, muertos = comprobar(datos, umbral, modulos)
        print(f"Cosmic Ray: {muertos}/{total} mutantes muertos ({muertos / total:.1%})")
        return
    indice = int(sys.argv[2])
    fichero = Path(sys.argv[3])
    if accion == "configurar":
        import toml

        config = tomllib.loads(Path("cosmic-ray.toml").read_text())
        modulos = agrupar(config["cosmic-ray"]["module-path"], indice)
        if not all(Path(modulo).is_file() for modulo in modulos):
            raise ValueError("Falta al menos uno de los módulos declarados")
        config["cosmic-ray"]["module-path"] = modulos
        fichero.write_text(toml.dumps(config))
        print("Módulos:", *modulos)
    elif accion == "resultado":
        from cosmic_ray.tools.survival_rate import kills_count
        from cosmic_ray.work_db import WorkDB, use_db

        with use_db(fichero, WorkDB.Mode.open) as db:
            if not db.num_work_items or db.num_results != db.num_work_items:
                raise ValueError(f"Cosmic Ray dejó pendientes en la parte {indice}")
            resumen = f"{indice},{db.num_work_items},{kills_count(db)}"
        with Path(os.environ["GITHUB_OUTPUT"]).open("a") as salida:
            print(f"parte_{indice}={resumen}", file=salida)
    else:
        raise ValueError("Acción de mutación desconocida")


if __name__ == "__main__":
    main()
