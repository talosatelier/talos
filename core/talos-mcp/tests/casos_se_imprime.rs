//! La tabla de casos de `prints` (`contracts/cases/prints.json`) por las dos caras con el trabajador de verdad
//! (D-007): `talos prints … --until-done` y `talos-mcp`, con `workers/ejecutores.ejemplo.json`. Lo común
//! (carpetas, entorno, «NO CORRIDO» sin Bambu Studio, resumen a stderr) está en `con_trabajadores`.
//!
//! La base de cada caso: lo que deja `<python> test_parts/ficheros_de_casos.py --output …` y
//! `<python> test_parts/<test_part>.py --output <base>`. Las piezas de la petición son los ficheros de la probeta; el
//! proyecto, `project.3mf` (donde `ficheros_de_casos.py` deja el neutro).

mod comun;
mod con_trabajadores;
mod corredor;

use std::time::Duration;

use serde_json::json;

/// Lo más que se espera el recibo de un caso por cada cara (un laminado tarda decenas de segundos con una pieza real).
const POR_CASO: Duration = Duration::from_secs(300);
/// Lo más que puede tardar la tabla entera, preparación incluida (las dos caras, una detrás de otra). Medido el
/// 29-11-2026 con Bambu Studio 02.08.02.61: 46 s; sin él, 5 s.
const TOPE_TOTAL: Duration = Duration::from_secs(20 * 60);
/// Donde `test_parts/ficheros_de_casos.py` deja el proyecto neutro.
const PROYECTO: &str = "project.3mf";

#[test]
fn la_tabla_de_casos_de_se_imprime_da_lo_que_espera_por_terminal_y_por_mcp() {
    con_trabajadores::correr(con_trabajadores::Tabla {
        orden: "prints",
        importa: "import talos_trabajadores, numpy, shapely, trimesh",
        auxiliares: Some("test_parts/ficheros_de_casos.py"),
        campo_probeta: Some("parts"),
        peticion_base: json!({ "project": PROYECTO }),
        por_caso: POR_CASO,
        tope_total: TOPE_TOTAL,
    });
}
