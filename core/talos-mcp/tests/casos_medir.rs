//! La tabla de casos de `measure` (`contracts/cases/measure.json`) por las dos caras con el trabajador de verdad (D-007):
//! `talos measure … --until-done` y `talos-mcp`, con `workers/ejecutores.ejemplo.json`. Lo común (carpetas,
//! entorno, «NO CORRIDO» sin Bambu Studio, resumen a stderr) está en `con_trabajadores`, el mismo camino que la tabla
//! de `se_imprime`.
//!
//! La base de cada caso: lo que deja `<python> test_parts/<test_part>.py --output <base>` (sin auxiliares). La pieza de la
//! petición es `pieza.step` (los casos `malla-stl-*` la cambian por `pieza.stl`); `malla` e `impresion` las nombra el
//! caso. Sin Bambu Studio, las cuatro probetas que laminan de verdad no dejan el recibo y lo dicen en `not_generated`:
//! sus casos quedan «NO CORRIDO».

mod comun;
mod con_trabajadores;
mod corredor;

use std::time::Duration;

use serde_json::json;

/// Lo más que se espera el recibo de un caso por cada cara (medir el cubo de 20 tarda segundos, cadquery incluido).
const POR_CASO: Duration = Duration::from_secs(300);
/// Lo más que puede tardar la tabla entera, preparación incluida (con Bambu Studio, cuatro probetas laminan de verdad).
const TOPE_TOTAL: Duration = Duration::from_secs(20 * 60);
/// Donde deja cada probeta de `measure` el sólido del caso.
const SOLIDO: &str = "pieza.step";

#[test]
fn la_tabla_de_casos_de_medir_da_lo_que_espera_por_terminal_y_por_mcp() {
    con_trabajadores::correr(con_trabajadores::Tabla {
        orden: "measure",
        importa: "import talos_trabajadores, cadquery, jsonschema, numpy, shapely, trimesh",
        auxiliares: None,
        campo_probeta: None,
        peticion_base: json!({ "solid": SOLIDO }),
        por_caso: POR_CASO,
        tope_total: TOPE_TOTAL,
    });
}
