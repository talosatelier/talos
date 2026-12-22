//! La tabla de casos de `encaja` (`contratos/casos/encaja.json`) por las dos caras con el trabajador de verdad
//! (D-007): `talos encaja … --hasta-acabar` y `talos-mcp`, con `trabajadores/ejecutores.ejemplo.json`. Lo común
//! (carpetas, entorno, resumen a stderr) está en `con_trabajadores`, el mismo camino que las tablas de `se_imprime` y
//! `medir`.
//!
//! La base de cada caso: lo que deja `<python> probetas/<probeta>.py --salida <base>` (sin auxiliares): el conjunto,
//! sus STEP y la ficha del servo. La petición base es la de la rodilla (`probetas/_rodilla.py`, `PETICION`); cada caso
//! cambia lo suyo. Ningún caso necesita Bambu Studio: con o sin él, corren los 23.

mod comun;
mod con_trabajadores;
mod corredor;

use std::time::Duration;

use serde_json::json;

/// Lo más que se espera el recibo de un caso por cada cara (la rodilla tarda unos 21 s como proceso desde encaja 0.2.0).
const POR_CASO: Duration = Duration::from_secs(300);
/// Lo más que puede tardar la tabla entera, preparación incluida.
const TOPE_TOTAL: Duration = Duration::from_secs(30 * 60);

#[test]
fn la_tabla_de_casos_de_encaja_da_lo_que_espera_por_terminal_y_por_mcp() {
    con_trabajadores::correr(con_trabajadores::Tabla {
        orden: "encaja",
        importa: "import talos_trabajadores, cadquery, jsonschema, numpy",
        auxiliares: None,
        campo_probeta: None,
        peticion_base: json!({
            "conjunto": "conjunto.json",
            "solidos": ["piezas/muslo.step", "piezas/tibia.step"],
            "fichas": ["fichas/xl330-m288-t.json"]
        }),
        por_caso: POR_CASO,
        tope_total: TOPE_TOTAL,
    });
}
