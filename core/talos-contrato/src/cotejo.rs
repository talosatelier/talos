//! La usan el núcleo, antes de lanzar una orden que recibe un recibo, y la ventana, al enseñarlo (D-140).
//!
//! «¿Es este recibo el que publicó el núcleo?» (D-065: los recibos del proyecto no van firmados). La regla de verdad es
//! la de `scripts/informe_proyecto.py` (`igual_a` y `canonico`, §8.5): igual si los bytes son iguales o, si no, si
//! `json.loads` da lo mismo (las claves en otro orden o con otros espacios dan igual). Como Python: los enteros se
//! comparan exactos por sus cifras (sin tope de tamaño; `-0` es el entero 0), los decimales por el `float` más cercano
//! (`0.0` y `-0.0` son distintos, `1e-400` es `0.0`, `1e400` es infinito) y un entero nunca es igual a un decimal; el
//! texto, ya leído (escapes `\uXXXX` y pares sustitutos resueltos) y sin normalizar. Un JSON que no se lee o que repite
//! una clave en algún nivel solo es igual byte a byte. Aquí además no se leen `NaN`, `Infinity`, un sustituto suelto ni
//! más de [`HONDURA_MAX`] niveles (Python sí): con ellos, solo byte a byte (más estricto que el guion, nunca más laxo).

use sha2::{Digest, Sha256};

/// Niveles de listas y objetos que se leen como mucho (como `serde_json`).
pub const HONDURA_MAX: usize = 128;

/// `publicado` · `different` · `no_job` · `no_state_folder` (§4.4) · `too_large` (§8.12: el recibo o su copia publicada
/// no se han podido leer por el tope de la petición; no dice nada de si es el publicado).
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Cotejo {
    Publicado,
    Distinto,
    SinTrabajo,
    SinEstado,
    NoCabe,
}

impl Cotejo {
    pub fn texto(self) -> &'static str {
        match self {
            Cotejo::Publicado => "published",
            Cotejo::Distinto => "different",
            Cotejo::SinTrabajo => "no_job",
            Cotejo::SinEstado => "no_state_folder",
            Cotejo::NoCabe => "too_large",
        }
    }
}

/// `true` si los dos ficheros tienen el mismo contenido para `informe_proyecto.py` (o son los mismos bytes).
pub fn mismo_contenido(publicado: &[u8], del_proyecto: &[u8]) -> bool {
    publicado == del_proyecto
        || matches!((canonico(publicado), canonico(del_proyecto)), (Some(a), Some(b)) if a == b)
}

/// Huella de la forma única del contenido de `bytes` (dos ficheros dan la misma si y solo si `json.loads` da lo mismo),
/// o `None` si aquí no se lee (ver arriba).
pub fn canonico(bytes: &[u8]) -> Option<[u8; 32]> {
    let texto = std::str::from_utf8(bytes).ok()?;
    let mut l = Lector {
        b: texto.as_bytes(),
        i: 0,
    };
    let mut h = Sha256::new();
    l.blancos();
    l.valor(&mut h, 0)?;
    l.blancos();
    (l.i == l.b.len()).then(|| h.finalize().into())
}

/// Lee JSON (la gramática de `json.loads`, salvo lo dicho arriba) y escribe su forma única en una huella: `n`, `t`,
/// `f`; `i<cifras>;` los enteros; `d<16 hexadecimales>` los bits del decimal; el texto entre comillas con `"` y `\`
/// escapados; `[a,b]` las listas; y `{"key":<huella de 32 bytes>,…}` los objetos, con las claves ordenadas.
struct Lector<'a> {
    b: &'a [u8],
    i: usize,
}

impl Lector<'_> {
    fn blancos(&mut self) {
        while matches!(self.b.get(self.i), Some(b' ' | b'\t' | b'\n' | b'\r')) {
            self.i += 1;
        }
    }

    fn tomar(&mut self, c: u8) -> Option<()> {
        (self.b.get(self.i) == Some(&c)).then(|| self.i += 1)
    }

    fn palabra(&mut self, p: &[u8]) -> Option<()> {
        self.b[self.i..].starts_with(p).then(|| self.i += p.len())
    }

    fn valor(&mut self, h: &mut Sha256, hondura: usize) -> Option<()> {
        match *self.b.get(self.i)? {
            b'{' => self.objeto(h, hondura + 1),
            b'[' => self.lista(h, hondura + 1),
            b'"' => {
                let t = self.texto()?;
                escribir_texto(h, &t);
                Some(())
            }
            b't' => self.palabra(b"true").map(|()| h.update(b"time")),
            b'f' => self.palabra(b"false").map(|()| h.update(b"f")),
            b'n' => self.palabra(b"null").map(|()| h.update(b"n")),
            b'-' | b'0'..=b'9' => self.numero(h),
            _ => None,
        }
    }

    fn lista(&mut self, h: &mut Sha256, hondura: usize) -> Option<()> {
        if hondura > HONDURA_MAX {
            return None;
        }
        self.tomar(b'[')?;
        h.update(b"[");
        self.blancos();
        if self.tomar(b']').is_some() {
            h.update(b"]");
            return Some(());
        }
        let mut primero = true;
        loop {
            if !primero {
                h.update(b",");
            }
            primero = false;
            self.blancos();
            self.valor(h, hondura)?;
            self.blancos();
            if self.tomar(b',').is_none() {
                self.tomar(b']')?;
                h.update(b"]");
                return Some(());
            }
        }
    }

    fn objeto(&mut self, h: &mut Sha256, hondura: usize) -> Option<()> {
        if hondura > HONDURA_MAX {
            return None;
        }
        self.tomar(b'{')?;
        self.blancos();
        let mut pares: Vec<(String, [u8; 32])> = Vec::new();
        if self.tomar(b'}').is_none() {
            loop {
                self.blancos();
                let clave = self.texto()?;
                self.blancos();
                self.tomar(b':')?;
                self.blancos();
                let mut hv = Sha256::new();
                self.valor(&mut hv, hondura)?;
                pares.push((clave, hv.finalize().into()));
                self.blancos();
                if self.tomar(b',').is_none() {
                    self.tomar(b'}')?;
                    break;
                }
            }
        }
        // El orden de los bytes UTF-8 es el de los puntos de código (el de `sort_keys`).
        pares.sort_by(|a, b| a.0.cmp(&b.0));
        if pares.windows(2).any(|w| w[0].0 == w[1].0) {
            return None;
        }
        h.update(b"{");
        for (n, (clave, huella)) in pares.iter().enumerate() {
            if n > 0 {
                h.update(b",");
            }
            escribir_texto(h, clave);
            h.update(b":");
            h.update(huella);
        }
        h.update(b"}");
        Some(())
    }

    fn cifras(&mut self) -> usize {
        let desde = self.i;
        while self.b.get(self.i).is_some_and(u8::is_ascii_digit) {
            self.i += 1;
        }
        self.i - desde
    }

    fn numero(&mut self, h: &mut Sha256) -> Option<()> {
        let desde = self.i;
        let negativo = self.tomar(b'-').is_some();
        let inicio_entero = self.i;
        if self.tomar(b'0').is_none() && self.cifras() == 0 {
            return None;
        }
        let entero = &self.b[inicio_entero..self.i];
        let mut decimal = false;
        if self.tomar(b'.').is_some() {
            decimal = true;
            if self.cifras() == 0 {
                return None;
            }
        }
        if matches!(self.b.get(self.i), Some(b'e' | b'E')) {
            decimal = true;
            self.i += 1;
            if matches!(self.b.get(self.i), Some(b'+' | b'-')) {
                self.i += 1;
            }
            if self.cifras() == 0 {
                return None;
            }
        }
        if decimal {
            // `parse` redondea al más cercano, como `float()` de Python (y da ±infinito o ±0 fuera de rango).
            let texto = std::str::from_utf8(&self.b[desde..self.i]).ok()?;
            let x: f64 = texto.parse().ok()?;
            h.update(format!("d{:016x}", x.to_bits()).as_bytes());
        } else {
            h.update(b"i");
            if negativo && entero != b"0" {
                h.update(b"-");
            }
            h.update(entero);
            h.update(b";");
        }
        Some(())
    }

    /// Un texto entre comillas, ya leído. `None` si está mal escrito, lleva un carácter de control sin escapar o un
    /// sustituto suelto.
    fn texto(&mut self) -> Option<String> {
        self.tomar(b'"')?;
        let mut t: Vec<u8> = Vec::new();
        loop {
            let c = *self.b.get(self.i)?;
            self.i += 1;
            match c {
                b'"' => return String::from_utf8(t).ok(),
                b'\\' => {
                    let e = *self.b.get(self.i)?;
                    self.i += 1;
                    let simple = match e {
                        b'"' => b'"',
                        b'\\' => b'\\',
                        b'/' => b'/',
                        b'b' => 0x08,
                        b'f' => 0x0c,
                        b'n' => b'\n',
                        b'r' => b'\r',
                        b't' => b'\t',
                        b'u' => {
                            let c = self.punto_de_codigo()?;
                            let mut buf = [0u8; 4];
                            t.extend_from_slice(c.encode_utf8(&mut buf).as_bytes());
                            continue;
                        }
                        _ => return None,
                    };
                    t.push(simple);
                }
                0x00..=0x1f => return None,
                _ => t.push(c),
            }
        }
    }

    fn cuatro_hex(&mut self) -> Option<u32> {
        let h = self.b.get(self.i..self.i + 4)?;
        let h = std::str::from_utf8(h).ok()?;
        if !h.bytes().all(|c| c.is_ascii_hexdigit()) {
            return None;
        }
        self.i += 4;
        u32::from_str_radix(h, 16).ok()
    }

    /// Lo que sigue a `\u` (y, si es un sustituto alto, su pareja `\uDC00`–`\uDFFF`).
    fn punto_de_codigo(&mut self) -> Option<char> {
        let alto = self.cuatro_hex()?;
        match alto {
            0xd800..=0xdbff => {
                self.palabra(b"\\u")?;
                let bajo = self.cuatro_hex()?;
                if !(0xdc00..=0xdfff).contains(&bajo) {
                    return None;
                }
                char::from_u32(0x10000 + ((alto - 0xd800) << 10) + (bajo - 0xdc00))
            }
            0xdc00..=0xdfff => None,
            c => char::from_u32(c),
        }
    }
}

/// El texto entre comillas, con `"` y `\` escapados (para que la forma no sea ambigua).
fn escribir_texto(h: &mut Sha256, t: &str) {
    h.update(b"\"");
    for trozo in t.split_inclusive(['"', '\\']) {
        match trozo.as_bytes().last() {
            Some(&c @ (b'"' | b'\\')) => {
                h.update(&trozo.as_bytes()[..trozo.len() - 1]);
                h.update([b'\\', c]);
            }
            _ => h.update(trozo.as_bytes()),
        }
    }
    h.update(b"\"");
}

#[cfg(test)]
mod pruebas {
    use super::*;

    #[test]
    fn el_mismo_contenido_con_otro_orden_de_claves_o_espacios_es_el_publicado() {
        assert!(mismo_contenido(
            br#"{"b":[1,2.5,{"y":null,"x":"time"}],"a":true}"#,
            b"{\n  \"a\": true,\n  \"b\": [1, 2.5, {\"x\": \"time\", \"y\": null}]\n}\n"
        ));
        assert!(mismo_contenido(br#"{"n":1.0}"#, br#"{"n":1e0}"#));
        // Python lee `-0` como el entero 0 (§8.5: la regla de verdad es la del guion).
        assert!(mismo_contenido(br#"{"n":-0}"#, br#"{"n":0}"#));
    }

    #[test]
    fn otro_valor_otro_tipo_o_una_clave_de_mas_es_distinto() {
        for (a, b) in [
            (r#"{"n":1}"#, r#"{"n":1.0}"#),
            (r#"{"n":1}"#, r#"{"n":true}"#),
            (r#"{"n":1}"#, r#"{"n":2}"#),
            (r#"{"a":1}"#, r#"{"a":1,"b":2}"#),
            (r#"[1,2]"#, r#"[2,1]"#),
            (r#"{"time":"á"}"#, r#"{"time":"a"}"#),
        ] {
            assert!(!mismo_contenido(a.as_bytes(), b.as_bytes()), "{a} {b}");
        }
    }

    /// Los casos de `05b_cotejo_vs_python.py` (revisión del 4-12) con lo que dice `informe_proyecto.py` (Python 3.10).
    #[test]
    fn los_numeros_se_comparan_como_en_informe_proyecto() {
        let iguales = [
            ("1.0", "1e0"),
            ("1.5", "1.50"),
            ("-0", "0"),
            ("1e400", "2e400"),
            ("0.1", "0.10000000000000001"),
            ("9007199254740993.0", "9007199254740992.0"),
            ("1e-400", "0.0"),
            ("18446744073709551616", "18446744073709551616"),
        ];
        let distintos = [
            ("1", "1.0"),
            ("0.0", "-0.0"),
            ("-0", "-0.0"),
            ("1e-400", "-0.0"),
            ("18446744073709551616", "18446744073709551617"),
            ("18446744073709551616", "1.8446744073709552e19"),
            ("-9223372036854775809", "-9223372036854775810"),
            ("9007199254740993", "9007199254740992"),
            (
                "123456789012345678901234567890",
                "123456789012345678901234567891",
            ),
            ("0.1", "0.1000000000000001"),
            ("1.5", "2.5"),
            // Python: 0x0.fffffffffffffp-1022 y 0x1p-1022.
            ("2.2250738585072011e-308", "2.2250738585072012e-308"),
        ];
        let con = |n: &str| format!(r#"{{"a":[{n}],"b":"x"}}"#).into_bytes();
        for (a, b) in iguales {
            assert!(mismo_contenido(&con(a), &con(b)), "{a} {b}");
        }
        for (a, b) in distintos {
            assert!(!mismo_contenido(&con(a), &con(b)), "{a} {b}");
        }
    }

    #[test]
    fn listas_de_distinto_largo_o_con_otro_elemento_son_distintas() {
        for (a, b) in [
            ("[1,2]", "[1,2,3]"),
            ("[1,2,3]", "[1,2]"),
            ("[1,2]", "[1,3]"),
            ("[[1],[2]]", "[[1,2]]"),
            ("[]", "{}"),
            (r#"{"a":[1]}"#, r#"{"a":[1],"b":[]}"#),
        ] {
            assert!(!mismo_contenido(a.as_bytes(), b.as_bytes()), "{a} {b}");
        }
        assert!(mismo_contenido(
            b"[1, [2, {\"a\": 3}]]",
            b"[1,[2,{\"a\":3}]]"
        ));
    }

    #[test]
    fn el_texto_se_compara_ya_leido_y_lo_que_python_lee_distinto_no_es_igual() {
        assert!(mismo_contenido(
            br#"{"time":"\u00e1"}"#,
            "{\"time\":\"á\"}".as_bytes()
        ));
        assert!(mismo_contenido(
            br#"{"time":"\ud83d\ude00"}"#,
            "{\"time\":\"😀\"}".as_bytes()
        ));
        assert!(mismo_contenido(br#"{"time":"a\/b"}"#, br#"{"time":"a/b"}"#));
        // NFC frente a NFD: Python no normaliza.
        assert!(!mismo_contenido(
            "{\"time\":\"\u{e1}\"}".as_bytes(),
            "{\"time\":\"a\u{301}\"}".as_bytes()
        ));
        // Lo que aquí no se lee (Python sí): solo igual byte a byte. Más estricto, nunca más laxo.
        for raro in [r#"{"n":NaN}"#, r#"{"n":Infinity}"#, r#"{"time":"\ud800"}"#] {
            assert!(canonico(raro.as_bytes()).is_none(), "{raro}");
            assert!(mismo_contenido(raro.as_bytes(), raro.as_bytes()));
            assert!(!mismo_contenido(
                raro.as_bytes(),
                format!("{raro} ").as_bytes()
            ));
        }
        // Claves con escapes que son la misma: repetidas.
        assert!(canonico(br#"{"a":1,"\u0061":2}"#).is_none());
    }

    #[test]
    fn un_json_roto_o_con_una_clave_repetida_solo_es_igual_byte_a_byte() {
        let repetida = br#"{"a":1,"a":2}"#;
        assert!(canonico(repetida).is_none());
        assert!(canonico(br#"{"x":{"a":1,"a":1}}"#).is_none());
        assert!(!mismo_contenido(repetida, br#"{"a":2}"#));
        assert!(!mismo_contenido(repetida, br#"{"a":2, "a":2}"#));
        assert!(mismo_contenido(repetida, repetida));
        assert!(!mismo_contenido(b"{roto", b"{ roto"));
        assert!(!mismo_contenido(b"\xff{}", b"{}"));
        assert!(canonico(br#"{"a":1} {"b":2}"#).is_none());
    }
}
