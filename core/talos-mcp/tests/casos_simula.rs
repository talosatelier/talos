//! La tabla de casos de `simula` (`contracts/casos/simula.json`) por las dos caras con el trabajador de verdad
//! (D-007): `talos simula … --hasta-acabar` y `talos-mcp`, con `workers/ejecutores.ejemplo.json`. Lo común
//! (carpetas, entorno, «NO CORRIDO» sin Bambu Studio, resumen a stderr) está en `con_trabajadores`, el mismo camino
//! que las tablas de `se_imprime`, `medir` y `encaja`.
//!
//! La base de cada caso: lo que deja `<python> test_parts/<probeta>.py --salida <base>` (sin auxiliares): el conjunto,
//! sus STEP, la ficha del servo y las medidas de `medir` de sus piezas. La petición base es la de la rodilla
//! (`test_parts/_simula.py`, `PETICION`); cada caso cambia lo suyo. Las cuatro probetas que sacan la masa de un laminado
//! de verdad (`SIMULA_LAMINAN` en `test_parts/__init__.py`, cinco casos) necesitan Bambu Studio: sin él no dejan las
//! medidas, lo dicen en `no_generados` y sus casos quedan «NO CORRIDO».

mod comun;
mod con_trabajadores;
mod corredor;

use std::time::Duration;

use serde_json::json;

/// Lo más que se espera el recibo de un caso por cada cara (la rodilla tarda 1,5 s como proceso, importar OCP incluido).
const POR_CASO: Duration = Duration::from_secs(300);
/// Lo más que puede tardar la tabla entera, preparación incluida (con Bambu Studio, cuatro probetas laminan dos piezas).
const TOPE_TOTAL: Duration = Duration::from_secs(30 * 60);

#[test]
fn la_tabla_de_casos_de_simula_da_lo_que_espera_por_terminal_y_por_mcp() {
    con_trabajadores::correr(con_trabajadores::Tabla {
        orden: "simula",
        importa: "import talos_trabajadores, cadquery, jsonschema, numpy, mujoco",
        auxiliares: None,
        campo_probeta: None,
        peticion_base: json!({
            "conjunto": "conjunto.json",
            "solidos": ["piezas/muslo.step", "piezas/tibia.step"],
            "fichas": ["fichas/xl330-m288-t.json"],
            "medidas": ["medidas/muslo.medir.json", "medidas/tibia.medir.json"]
        }),
        por_caso: POR_CASO,
        tope_total: TOPE_TOTAL,
    });
}
