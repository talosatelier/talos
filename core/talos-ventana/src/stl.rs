//! STL binario: 80 bytes de cabecera, el número de triángulos (u32, bytes 80–83, little endian) y 50 bytes por
//! triángulo. Si `84 + 50·n` no es el tamaño del fichero, no es un STL binario (§4.3: `stl_not_binary`).

use std::fs::File;
use std::os::unix::fs::FileExt;

/// El número de triángulos de la cabecera si el fichero de `bytes` bytes es un STL binario; si no, `None`.
pub fn triangulos(f: &File, bytes: u64) -> Option<u32> {
    if bytes < 84 {
        return None;
    }
    let mut cabecera = [0u8; 84];
    f.read_exact_at(&mut cabecera, 0).ok()?;
    triangulos_de_cabecera(&cabecera, bytes)
}

/// Lo mismo sobre los 84 primeros bytes ya leídos.
pub fn triangulos_de_cabecera(cabecera: &[u8; 84], bytes: u64) -> Option<u32> {
    let n = u32::from_le_bytes([cabecera[80], cabecera[81], cabecera[82], cabecera[83]]);
    (84 + 50 * u64::from(n) == bytes).then_some(n)
}

#[cfg(test)]
mod pruebas {
    use super::*;

    fn cabecera(n: u32) -> [u8; 84] {
        let mut c = [0u8; 84];
        c[..5].copy_from_slice(b"solid");
        c[80..84].copy_from_slice(&n.to_le_bytes());
        c
    }

    #[test]
    fn un_stl_binario_es_el_que_mide_84_mas_50_por_triangulo() {
        assert_eq!(triangulos_de_cabecera(&cabecera(0), 84), Some(0));
        assert_eq!(triangulos_de_cabecera(&cabecera(2), 184), Some(2));
        assert_eq!(triangulos_de_cabecera(&cabecera(2), 185), None);
        assert_eq!(triangulos_de_cabecera(&cabecera(u32::MAX), 84), None);
        // Un STL de texto: la «cabecera» la ponen las primeras letras y casi nunca cuadra.
        let mut texto = [b' '; 84];
        texto[..14].copy_from_slice(b"solid prueba\n ");
        assert_eq!(triangulos_de_cabecera(&texto, 300), None);
    }
}
