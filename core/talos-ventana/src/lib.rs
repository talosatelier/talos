//! `talos-ventana`: servidor local de solo lectura para la ventana de TALOS (contrato
//! `contracts/ventana/README.md`, v1).
//!
//! Sirve a la página los conjuntos, recibos, fichas y mallas de un proyecto tal como están en el disco, dice si cada
//! recibo sigue al día y si es el que publicó el núcleo, y avisa de los cambios. No interpreta `datos` de ningún recibo
//! (D-012) salvo `datos.malla` de `medir`, y solo para localizar el fichero de la malla.
//!
//! Capas: el dominio (`proyecto`, `recibos`, `conjuntos`, `cotejo`, `huellas`, `stl`, `tiempo`, `rafagas`) no sabe
//! nada de HTTP y se prueba solo; `acceso` son las reglas de §2 sobre cabeceras ya leídas; `http` es la capa fina que
//! lee la petición, aplica `acceso` y llama al dominio; `arranque` monta todo. Nada tiene efectos al importar.

pub mod acceso;
pub mod arranque;
pub mod carpeta;
pub mod conjuntos;
pub mod etapas;
pub mod http;
pub mod huellas;
pub mod proyecto;
pub mod rafagas;
pub mod recibos;
pub mod simulaciones;
pub mod stl;
pub mod tiempo;

/// La comparación de recibos es una, la del contrato: el núcleo la usa al pedir y la ventana al enseñar (D-140).
pub use talos_contrato::cotejo;

/// Versión del servidor (la del crate): va en la línea de arranque y en `salud`.
pub const VERSION: &str = env!("CARGO_PKG_VERSION");

/// Tope de lectura de un JSON del proyecto o del estado (conjunto, recibo, ficha). Uno más grande no se lee.
pub const JSON_MAX: u64 = 8 << 20;

/// `[A-Za-z0-9_-]+`: lo que vale como identificador de un conjunto (el nombre de su fichero sin `.json`).
pub fn es_id_de_conjunto(id: &str) -> bool {
    !id.is_empty()
        && id
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || b == b'_' || b == b'-')
}

/// Una ruta escrita dentro de un fichero del proyecto es un dato sin confianza (§2): vale solo si es relativa, sin
/// `..`, sin `~`, sin unidad ni esquema y sin barras invertidas (el patrón de `entradas[].ruta` del recibo, D-023) y
/// sin bytes nulos. Que, resuelta con sus enlaces, quede dentro lo mira la apertura (`openat2`, D-030).
pub fn es_ruta_aceptable(ruta: &str) -> bool {
    !ruta.contains('\0') && talos_contrato::es_ruta_de_entrada(ruta)
}

#[cfg(test)]
mod pruebas {
    use super::*;

    #[test]
    fn un_id_de_conjunto_solo_lleva_letras_cifras_guion_y_guion_bajo() {
        for bueno in ["pata_colgando", "A-1", "x"] {
            assert!(es_id_de_conjunto(bueno), "{bueno}");
        }
        for malo in ["", "a.b", "a/b", "..", "ñ", "a b", "a%2e"] {
            assert!(!es_id_de_conjunto(malo), "{malo}");
        }
    }

    #[test]
    fn una_ruta_de_un_fichero_del_proyecto_no_puede_salir_ni_ser_absoluta() {
        for buena in [
            "piezas/muslo.step",
            "a",
            "./a/b.stl",
            "salida/malla/muslo.stl",
        ] {
            assert!(es_ruta_aceptable(buena), "{buena}");
        }
        for mala in [
            "",
            "/etc/passwd",
            "../fuera.stl",
            "a/../../b",
            "a/..",
            "~/x",
            "C:/x",
            "file:x",
            "a\\b",
            "a\0b",
        ] {
            assert!(!es_ruta_aceptable(mala), "{mala:?}");
        }
    }
}
