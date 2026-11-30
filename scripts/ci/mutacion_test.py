import unittest

from mutacion import agrupar, comprobar

MODULOS = [f"src/m{i}.py" for i in range(18)]


class PruebasDeMutacion(unittest.TestCase):
    def test_todos_los_modulos_se_reparten_una_sola_vez(self):
        modulos = [f"src/m{i}.py" for i in range(19)]
        lotes = [agrupar(modulos, i) for i in range(8)]
        self.assertCountEqual([m for lote in lotes for m in lote], modulos)
        self.assertTrue(all(lotes))

    def test_umbral_global_ponderado_admite_un_lote_por_debajo(self):
        datos = {f"parte_{i}": f"{i},10,8" for i in range(8)}
        datos.update(parte_0="0,15,10", parte_1="1,5,6")
        with self.assertRaises(ValueError):  # más muertos que mutantes
            comprobar(datos, 0.8, MODULOS)
        datos.update(parte_0="0,15,11", parte_1="1,5,5")
        self.assertEqual(comprobar(datos, 0.8, MODULOS), (80, 64))
        datos["parte_0"] = "0,15,10"
        with self.assertRaises(ValueError):
            comprobar(datos, 0.8, MODULOS)

    def test_faltan_lotes_o_identidad_incorrecta(self):
        datos = {f"parte_{i}": f"{i},10,8" for i in range(8)}
        del datos["parte_2"]
        with self.assertRaises(ValueError):
            comprobar(datos, 0.8, MODULOS)
        datos["parte_2"] = datos["parte_0"]
        with self.assertRaises(ValueError):
            comprobar(datos, 0.8, MODULOS)

    def test_solo_se_admite_un_resultado_vacio_si_no_hay_modulos_asignados(self):
        datos = {f"parte_{i}": f"{i},10,9" for i in range(8)}
        datos["parte_3"] = "3,0,0"
        with self.assertRaises(ValueError):
            comprobar(datos, 0.8, MODULOS)
        for i in range(2, 8):
            datos[f"parte_{i}"] = f"{i},0,0"
        self.assertEqual(comprobar(datos, 0.8, MODULOS[:2]), (20, 18))
        datos["parte_7"] = "7,20,18"
        with self.assertRaises(ValueError):
            comprobar(datos, 0.8, MODULOS[:2])
