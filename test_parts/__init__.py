"""Probetas sintéticas: guiones que generan la pieza en el momento (en el repo no entra ningún STL, D-003 y D-004).
Contrato común en test_parts/README.md."""

PROBETAS = (
    "hueco_0_20",
    "hueco_0_38",
    "hueco_0_38_tramo_0_20",
    "aleta_0_09",
    "bloque_sano",
    "bloque_mayor_que_la_cama",
    "pared_1_0",
    "cubo_20",
    "placa_muchos_rasgos",
    "dos_partes",
    "banco_rasgos",
    "banco_huecos",
    "banco_paredes",
    "otra_version",
    "copias_iguales",
    "lamina_0_05",
    "voladizo_10",
    "voladizo_aleta",
    "bloque_hundido",
    "pasador_arriba",
    "parte_en_el_aire",
)

# Probetas en STEP (con CadQuery): mismo contrato que PROBETAS, pero escriben un STEP de un solo sólido, no STL.
SOLIDOS = (
    "bloque_sano_step",
)

# Probetas de contracts/casos/medir.json (una por caso, con lo común en _solido.py): mismo contrato, pero cada una deja
# en la carpeta lo que necesita su caso con las rutas de su petición (pieza.step y, si las pide, mallas/pieza.stl y
# recibos/pieza.se_imprime.json; las solido_malla_*, la pieza en pieza.stl), y la `caso` de su ficha es de esa tabla.
# Las cuatro que laminan de verdad (solido_cubo_20_laminado, solido_cubo_20_laminado_de_stl, solido_cubo_20_macizo y
# solido_malla_laminado) necesitan Bambu Studio para el recibo: sin él lo dicen en `no_generados`.
MEDIR = (
    "solido_cubo_20",
    "solido_cubo_20_laminado",
    "solido_cubo_20_laminado_de_stl",
    "solido_cubo_20_macizo",
    "solido_ele",
    "solido_cubo_20_recibo_gordo",
    "solido_truncado",
    "solido_stl",
    "solido_sin_formato",
    "solido_cascara_abierta",
    "solido_dos_cuerpos",
    "solido_cubo_20_malla_ajena",
    "solido_cubo_20_recibo_de_malla",
    "solido_cubo_20_recibo_ajeno",
    "solido_cubo_20_recibo_de_medir",
    "solido_malla_caja",
    "solido_malla_laminado",
    "solido_malla_abierta",
    "solido_malla_dos_cuerpos",
)
LAMINAN = ("solido_cubo_20_laminado", "solido_cubo_20_laminado_de_stl", "solido_cubo_20_macizo",
           "solido_malla_laminado")

# Probetas de contracts/casos/encaja.json (una por caso; la rodilla paramétrica en _rodilla.py): mismo contrato, pero
# cada una deja en la carpeta el conjunto (conjunto.json), sus STEP (piezas/) y la ficha del servo
# (fichas/xl330-m288-t.json) que nombra la petición de su caso (la base, _rodilla.PETICION, con lo que cambia el caso).
# Ninguna necesita Bambu Studio. conjunto_rodilla_horquilla es otra rodilla (_rodilla_horquilla.py, encargo D1) y
# conjunto_rodilla_zona_invadida deja una ficha de prueba (las zonas de cable como «fuente»), no la del repo.
ENCAJA = (
    "conjunto_dos_piezas",
    "conjunto_rodilla",
    "conjunto_rodilla_horquilla",
    "conjunto_rodilla_choca_montada",
    "conjunto_rodilla_choca_al_girar",
    "conjunto_rodilla_servo_encerrado",
    "conjunto_rodilla_tornillo_tapado",
    "conjunto_rodilla_zona_invadida",
    "conjunto_rodilla_holgura_corta",
    "conjunto_rodilla_agujero_corrido",
    "conjunto_rodilla_tornillo_largo",
    "conjunto_rodilla_tornillo_corto",
    "conjunto_rodilla_cabeza_en_el_aire",
    "conjunto_cabeza_sobre_componente",
    "conjunto_agujero_declarado",
    "conjunto_servo_por_las_orejas",
    "conjunto_cabeza_contra_el_reborde",
    "conjunto_rodilla_sin_montaje",
    "conjunto_id_repetido",
    "conjunto_junta_huerfana",
    "conjunto_rodilla_falta_solido",
    "conjunto_rodilla_ficha_rota",
    "conjunto_rodilla_step_truncado",
    "conjunto_pata_dos_servos",
    "conjunto_dos_piezas_stl",
    "conjunto_rodilla_muslo_stl",
    "conjunto_rodilla_stl_abierto",
)

# Probetas de contracts/casos/simula.json (una por caso, salvo rodilla-justa y rodilla-a-menos-tension, que comparten
# la suya; lo común en _simula.py): dejan el conjunto, sus STEP, la ficha y las medidas de `medir` que nombra la
# petición de su caso (la base, _simula.PETICION). Las de SIMULA_LAMINAN sacan la masa de un laminado de verdad: sin
# Bambu Studio no dejan las medidas y lo dicen en `no_generados`.
SIMULA = (
    "simula_rodilla",
    "simula_rodilla_todo_medido",
    "simula_rodilla_brazo_largo",
    "simula_rodilla_justa",
    "simula_rodilla_medida_sin_masa",
    "simula_rodilla_medida_ajena",
    "simula_dos_piezas",
    "simula_rodilla_sin_base",
    "simula_rodilla_ficha_sin_par",
    "simula_rodilla_falta_solido",
    "simula_pata_cadena",
    "simula_pata_dos_servos",
)
SIMULA_LAMINAN = ("simula_rodilla", "simula_rodilla_todo_medido", "simula_rodilla_brazo_largo", "simula_rodilla_justa")

# Probetas de contracts/casos/aguanta.json (una por caso, salvo rodilla-pieza-sin-impresion y solido-sin-pasar, que
# usan la sintética; lo común en _aguanta.py): dejan el conjunto, sus STEP, la ficha, los recibos de se_imprime y de
# medir y el fichero de cargas de simula que nombra la petición de su caso (la base, _aguanta.PETICION). Las de
# AGUANTA_LAMINAN laminan de verdad: sin Bambu Studio no dejan impresiones, medidas ni cargas y lo dicen en
# `no_generados`.
AGUANTA = (
    "aguanta_rodilla_sana",
    "aguanta_rodilla_sintetica",
    "aguanta_rodilla_de_serie",
    "aguanta_rodilla_pared_fina",
    "aguanta_rodilla_capas_en_contra",
    "aguanta_rodilla_tornillo_al_borde",
    "aguanta_rodilla_material_raro",
    "aguanta_rodilla_cargas_ajenas",
    "aguanta_rodilla_cargas_rotas",
    "aguanta_rodilla_cargas_movidas",
    "aguanta_rodilla_cargas_retocadas",
    "aguanta_rodilla_materiales_rotos",
    "aguanta_rodilla_materiales_propios",
    "aguanta_pata_dos_servos",
    "aguanta_brazos_estrechos",
    "aguanta_lengueta",
    "aguanta_placa_con_agujero",
    "aguanta_hueco_torcido",
    "aguanta_rodilla_puente_fino",
    "aguanta_brazo_de_lado",
    "aguanta_ranura_atravesada",
)
AGUANTA_LAMINAN = ("aguanta_rodilla_sana",)

# Ficheros auxiliares que nombran los casos de contracts/casos/se_imprime.json (ruta relativa a la carpeta base →
# guion que lo genera); no son STL. aceptados_uno y proyecto_dos_filamentos necesitan Bambu Studio (el primero, también
# el proyecto del caso); proyecto_truncado corta el proyecto que se le da (--origen) o uno mínimo. Todos de una vez, y
# el proyecto neutro: ficheros_de_casos.py.
AUXILIARES = {
    "reglas/incoherentes.json": "reglas_incoherentes",
    "reglas/hueco_min_relajado.json": "reglas_hueco_min_relajado",
    "aceptados/uno.json": "aceptados_uno",
    "proyectos/truncado.3mf": "proyecto_truncado",
    "pieza.step": "pieza_step",
    "pieza.obj": "pieza_obj",
    "proyectos/dos_objetos.3mf": "proyecto_dos_objetos",
    "aceptados/a_medias.json": "aceptados_a_medias",
    "proyectos/dos_filamentos.3mf": "proyecto_dos_filamentos",
    "proyectos/escalado.3mf": "proyecto_escalado",
}

# Auxiliares de los casos propuestos a la ventana A: mismo contrato que AUXILIARES y ficheros_de_casos.py los deja
# también, pero ningún caso de la tabla los nombra todavía (su FICHA lleva "caso": null). Cuando sus casos entren en
# contracts/casos/se_imprime.json, pasan a AUXILIARES con su caso en la ficha.
PROPUESTOS = {}
