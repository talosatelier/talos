//! La tabla de casos de `holds` (`contracts/cases/holds.json`) por las dos caras con el trabajador de verdad
//! (D-007): `talos holds … --until-done` y `talos-mcp`, con `workers/ejecutores.ejemplo.json`. Lo común
//! (carpetas, entorno, «NO CORRIDO» sin Bambu Studio, resumen a stderr) está en `con_trabajadores`, el mismo camino
//! que las tablas de `se_imprime`, `medir`, `encaja` y `simula`.
//!
//! La base de cada caso: lo que deja `<python> test_parts/<test_part>.py --output <base>` (sin auxiliares): el conjunto,
//! sus STEP, la ficha del servo, los recibos de `se_imprime` y de `medir` de sus piezas y el fichero de cargas de
//! `simula` corrido sobre ellos. La petición base es la de la rodilla (`test_parts/_aguanta.py`, `PETICION`); cada caso
//! cambia lo suyo. La probeta que lamina de verdad (`AGUANTA_LAMINAN` en `test_parts/__init__.py`, el caso
//! `rodilla-sana`) necesita Bambu Studio: sin él no deja impresiones, medidas ni cargas, lo dice en `not_generated` y
//! su caso queda «NO CORRIDO».

mod comun;
mod con_trabajadores;
mod corredor;

use std::time::Duration;

use serde_json::json;

/// Lo más que se espera el recibo de un caso por cada cara (la rodilla tarda unos 2 s como proceso, OCP incluido).
const POR_CASO: Duration = Duration::from_secs(300);
/// Lo más que puede tardar la tabla entera, preparación incluida (con Bambu Studio, una probeta lamina dos piezas).
const TOPE_TOTAL: Duration = Duration::from_secs(30 * 60);

#[test]
fn la_tabla_de_casos_de_aguanta_da_lo_que_espera_por_terminal_y_por_mcp() {
    con_trabajadores::correr(con_trabajadores::Tabla {
        orden: "holds",
        importa: "import talos_trabajadores, cadquery, jsonschema, numpy, mujoco, trimesh, shapely",
        auxiliares: None,
        campo_probeta: None,
        peticion_base: json!({
            "assembly": "assembly.json",
            "solids": ["parts/muslo.step", "parts/tibia.step"],
            "datasheets": ["datasheets/xl330-m288-t.json"],
            "measure_receipts": ["medidas/muslo.measure.json", "medidas/tibia.measure.json"],
            "print_receipts": ["receipts/muslo.prints.json", "receipts/tibia.prints.json"],
            "loads": "loads.json",
            "simulate_receipt": "receipts/simulate.json"
        }),
        por_caso: POR_CASO,
        tope_total: TOPE_TOTAL,
    });
}
