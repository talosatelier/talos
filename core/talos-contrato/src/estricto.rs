//! Lo que `serde_json` deja pasar y el identificador no puede (B6): claves repetidas en cualquier nivel (gana la
//! última sin aviso) y números que no se representan sin pérdida en un f64 (dos peticiones distintas darían el mismo
//! id y el trabajador recibiría otro valor).
//!
//! Un número vale si su valor absoluto es como mucho 2^53 y el f64 más cercano tiene exactamente su valor decimal
//! (escrito con los dígitos más cortos que lo devuelven). `0.4` vale (el f64 más cercano se escribe `0.4`);
//! `0.30000000000000000001`, `9007199254740993` y `1e300` no.

use std::collections::BTreeSet;

use serde_json::Value;

/// Mayor entero que un f64 representa sin huecos: 2^53.
pub const ENTERO_EXACTO_MAX: f64 = 9_007_199_254_740_992.0;

/// Comprueba un texto que `serde_json` ya aceptó como JSON (sintaxis y profundidad ya validadas). `Err` dice qué y
/// dónde (ruta con `/`), para el mensaje de `peticion_invalida`.
pub fn comprobar(texto: &str) -> Result<(), String> {
    let mut l = Lector {
        b: texto.as_bytes(),
        t: texto,
        i: 0,
    };
    l.valor("")
}

/// Pasa a entero todo número con parte decimal nula (`1.0`, `1e0`, `-0.0`): el trabajador recibe `1` en los tres
/// casos. Solo para valores ya comprobados con [`comprobar`] (caben en un i64).
pub fn normalizar_numeros(v: &mut Value) {
    match v {
        Value::Number(n) if n.is_f64() => {
            if let Some(f) = n.as_f64() {
                if f.fract() == 0.0 && f.abs() <= ENTERO_EXACTO_MAX {
                    *v = Value::from(f as i64);
                }
            }
        }
        Value::Array(lista) => lista.iter_mut().for_each(normalizar_numeros),
        Value::Object(mapa) => mapa.values_mut().for_each(normalizar_numeros),
        _ => {}
    }
}

struct Lector<'a> {
    b: &'a [u8],
    t: &'a str,
    i: usize,
}

impl Lector<'_> {
    fn blancos(&mut self) {
        while self.i < self.b.len() && matches!(self.b[self.i], b' ' | b'\t' | b'\n' | b'\r') {
            self.i += 1;
        }
    }

    fn mirar(&self) -> u8 {
        self.b.get(self.i).copied().unwrap_or(0)
    }

    /// Salta una cadena (con el cursor en la comilla inicial) y devuelve su texto tal cual, comillas incluidas.
    fn cadena(&mut self) -> &str {
        let inicio = self.i;
        self.i += 1;
        while self.i < self.b.len() {
            match self.b[self.i] {
                b'\\' => self.i += 2,
                b'"' => {
                    self.i += 1;
                    break;
                }
                _ => self.i += 1,
            }
        }
        &self.t[inicio..self.i.min(self.b.len())]
    }

    fn valor(&mut self, ruta: &str) -> Result<(), String> {
        self.blancos();
        match self.mirar() {
            b'{' => {
                self.i += 1;
                let mut vistas = BTreeSet::new();
                loop {
                    self.blancos();
                    match self.mirar() {
                        b'}' => {
                            self.i += 1;
                            return Ok(());
                        }
                        b',' => {
                            self.i += 1;
                            continue;
                        }
                        b'"' => {}
                        _ => return Err(format!("malformed JSON at “{ruta}/”")),
                    }
                    let crudo = self.cadena().to_string();
                    let clave: String = serde_json::from_str(&crudo).unwrap_or(crudo);
                    let dentro = format!("{ruta}/{clave}");
                    if !vistas.insert(clave) {
                        return Err(format!(
                            "the key “{dentro}” is repeated: in an object each key goes only once"
                        ));
                    }
                    self.blancos();
                    if self.mirar() == b':' {
                        self.i += 1;
                    }
                    self.valor(&dentro)?;
                }
            }
            b'[' => {
                self.i += 1;
                let mut k = 0usize;
                loop {
                    self.blancos();
                    match self.mirar() {
                        b']' => {
                            self.i += 1;
                            return Ok(());
                        }
                        b',' => {
                            self.i += 1;
                            continue;
                        }
                        0 => return Err(format!("malformed JSON at “{ruta}/”")),
                        _ => {}
                    }
                    self.valor(&format!("{ruta}/{k}"))?;
                    k += 1;
                }
            }
            b'"' => {
                self.cadena();
                Ok(())
            }
            b't' | b'f' | b'n' => {
                while self.mirar().is_ascii_alphabetic() {
                    self.i += 1;
                }
                Ok(())
            }
            _ => {
                let inicio = self.i;
                while matches!(self.mirar(), b'0'..=b'9' | b'-' | b'+' | b'.' | b'e' | b'E') {
                    self.i += 1;
                }
                if self.i == inicio {
                    return Err(format!("malformed JSON at “{ruta}”"));
                }
                numero_exacto(&self.t[inicio..self.i]).map_err(|por| {
                    format!("the number {} at “{ruta}” {por}", &self.t[inicio..self.i])
                })
            }
        }
    }
}

/// `Ok` si el número escrito en `texto` tiene exactamente el valor del f64 más cercano y cabe en ±2^53.
fn numero_exacto(texto: &str) -> Result<(), String> {
    let f: f64 = texto
        .parse()
        .map_err(|_| "cannot be read as a number".to_string())?;
    if !f.is_finite() || f.abs() > ENTERO_EXACTO_MAX {
        return Err(
            "is over ±2^53 (9007199254740992): it cannot be represented without loss; if it is an identifier, send \
             it as text"
                .into(),
        );
    }
    let escrito = decimal(texto);
    if escrito.is_none() || escrito != decimal(&format!("{f:e}")) {
        return Err(format!(
            "cannot be represented without loss in double precision (it would be read as {f}); write it with fewer \
             digits"
        ));
    }
    Ok(())
}

/// Valor decimal exacto de un número JSON: (negativo, cifras sin ceros a los lados, exponente). Cero = (false, "",
/// 0). `None` si el exponente no cabe en un i64.
fn decimal(texto: &str) -> Option<(bool, String, i64)> {
    let (negativo, resto) = match texto.strip_prefix('-') {
        Some(r) => (true, r),
        None => (false, texto),
    };
    let (mantisa, exp) = match resto.find(['e', 'E']) {
        Some(k) => (&resto[..k], resto[k + 1..].parse::<i64>().ok()?),
        None => (resto, 0),
    };
    let (entera, fraccion) = mantisa.split_once('.').unwrap_or((mantisa, ""));
    let mut exp = exp.checked_sub(fraccion.len() as i64)?;
    let cifras = format!("{entera}{fraccion}");
    let sin_ceros_delante = cifras.trim_start_matches('0');
    let cifras = sin_ceros_delante.trim_end_matches('0');
    if cifras.is_empty() {
        return Some((false, String::new(), 0));
    }
    exp = exp.checked_add((sin_ceros_delante.len() - cifras.len()) as i64)?;
    Some((negativo, cifras.to_string(), exp))
}

#[cfg(test)]
mod pruebas {
    use super::*;

    #[test]
    fn claves_repetidas_en_cualquier_nivel_se_rechazan() {
        for malo in [
            r#"{"a":1,"a":2}"#,
            r#"{"x":{"b":1,"c":{"d":1,"d":1}}}"#,
            r#"{"x":[{"k":1},{"k":2,"k":3}]}"#,
            r#"{"x":{"a":1,"a":2}}"#,
        ] {
            let e = comprobar(malo).unwrap_err();
            assert!(e.contains("repeated"), "{malo}: {e}");
        }
        comprobar(r#"{"x":[{"k":1},{"k":2}],"y":{"k":{"k":1}}}"#).unwrap();
    }

    #[test]
    fn numeros_que_no_caben_sin_perdida_se_rechazan() {
        for malo in [
            "9007199254740993",
            "9007199254740994",
            "-9007199254740994",
            "18446744073709551616",
            "18446744073709551617",
            "0.30000000000000000001",
            "1.00000000000000000001",
            "1e300",
            "1e-99999999999999999999999",
        ] {
            assert!(comprobar(&format!("[{malo}]")).is_err(), "aceptó {malo}");
        }
        for bueno in [
            "0",
            "-0",
            "-0.0",
            "1",
            "1.0",
            "1e0",
            "0.4",
            "0.1",
            "2.5",
            "-12.75e-3",
            "9007199254740992",
            "-9007199254740992",
            "5e-324",
            "1.7976931348623157e-300",
        ] {
            comprobar(&format!("[{bueno}]")).unwrap_or_else(|e| panic!("rechazó {bueno}: {e}"));
        }
    }

    #[test]
    fn la_parte_decimal_nula_se_vuelve_entera() {
        let mut v: Value =
            serde_json::from_str(r#"{"a":[1.0,1e0,-0.0,2.5],"b":{"c":3E2}}"#).unwrap();
        normalizar_numeros(&mut v);
        assert_eq!(v.to_string(), r#"{"a":[1,1,0,2.5],"b":{"c":300}}"#);
        assert!(v["a"][0].is_i64());
    }
}
