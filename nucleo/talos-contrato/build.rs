//! Mete en el binario las declaraciones de `contratos/ordenes/*.json` (D-007): se descubren, no se nombran.
//! Genera `$OUT_DIR/declaraciones.rs` con una lista de (nombre del fichero, contenido).

use std::path::PathBuf;

fn main() {
    let raiz =
        PathBuf::from(std::env::var_os("CARGO_MANIFEST_DIR").expect("cargo da CARGO_MANIFEST_DIR"));
    let carpeta = raiz.join("../../contratos/ordenes");
    println!("cargo:rerun-if-changed={}", carpeta.display());
    let mut ficheros: Vec<PathBuf> = std::fs::read_dir(&carpeta)
        .unwrap_or_else(|e| panic!("no se puede leer {}: {e}", carpeta.display()))
        .map(|f| f.expect("entrada de contratos/ordenes/").path())
        .filter(|p| p.extension().is_some_and(|x| x == "json"))
        .collect();
    ficheros.sort();
    let mut codigo = String::from("&[\n");
    for f in &ficheros {
        println!("cargo:rerun-if-changed={}", f.display());
        let nombre = f
            .file_name()
            .and_then(|n| n.to_str())
            .expect("nombre UTF-8");
        let ruta = std::fs::canonicalize(f).expect("ruta de la declaración");
        codigo.push_str(&format!(
            "    ({nombre:?}, include_str!({:?})),\n",
            ruta.display().to_string()
        ));
    }
    codigo.push(']');
    let salida = PathBuf::from(std::env::var_os("OUT_DIR").expect("cargo da OUT_DIR"))
        .join("declaraciones.rs");
    std::fs::write(&salida, codigo).expect("se escribe declaraciones.rs");
}
