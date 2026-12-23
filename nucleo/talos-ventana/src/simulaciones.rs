//! §9: las simulaciones ya hechas de un conjunto (`<proyecto>/simulaciones/<id>/simulacion.json`, formato
//! `talos-simulacion/1`) y los ficheros de datos que nombran, servidos por su huella. No es un recibo: ni cotejo ni
//! cadena. Una simulación que no cumple §9.2 no sale nunca a medias: no sale y deja un aviso `simulacion_ilegible`.
//!
//! El servidor no mira los valores de quien simuló: comprueba la forma (tipos, nombres de fichero, topes), que cada
//! fichero esté en la carpeta de la simulación sin salir por un enlace y que mida exactamente lo que dicen sus números,
//! y que la pieza esté en el conjunto. **No mira los índices de los triángulos** (uno fuera de rango lo tiene que
//! rechazar la ventana). Los textos y números de quien simuló salen con sus bytes (§8.5): sin pasar por un decimal.
//! De cómo se enseña (§9.8) mira además lo que la ventana necesita para dibujarlo: campos que existen, factor, vectores
//! no nulos ni paralelos, topes, y que el fichero de apoyos solo traiga 0 y 1.

use std::collections::{HashMap, HashSet};
use std::fmt;
use std::fs::File;
use std::io::{self, Read, Seek, SeekFrom};
use std::os::unix::fs::FileExt;
use std::sync::Arc;

use serde::de::{DeserializeSeed, Deserializer, MapAccess, SeqAccess, Visitor};
use serde_json::{json, Value};

use crate::carpeta::Carpeta;
use crate::conjuntos::{self, ConjuntoLeido};
use crate::proyecto::{DatoDado, DePaso, Fallo, Lectura, Leido, NoSeLee, Proyecto, Respuesta};

pub const FORMATO_SIMULACION: &str = "talos-simulacion/1";
pub const FORMATO_SIMULACIONES: &str = "talos-ventana-simulaciones/1";
/// La carpeta de las simulaciones, en la raíz del proyecto.
pub const CARPETA: &str = "simulaciones";
/// Tope de `n_vertices` y de `n_triangulos` (§9.2).
pub const CUANTOS_MAX: u64 = 4_000_000;
/// Tope de una imagen (§9.2).
pub const PNG_MAX: u64 = 16 << 20;
const FIRMA_PNG: [u8; 8] = [0x89, b'P', b'N', b'G', 0x0D, 0x0A, 0x1A, 0x0A];
/// Topes de §9.8.
pub const CARGAS_MAX: usize = 64;
pub const APOYOS_MAX: usize = 16;
pub const TEXTO_MAX: usize = 200;
pub const FACTOR_MAX: f64 = 1e6;
/// Tope de las `entradas` de una simulación (§9.9).
pub const ENTRADAS_MAX: usize = 256;
/// Las unidades de longitud que la ventana sabe pasar a la de la malla (§9.8): la deformada solo va con una de estas.
pub const UNIDADES_DE_LONGITUD: [&str; 4] = ["mm", "m", "um", "µm"];

/// `[a-z0-9_-]{1,64}`: lo que vale como id de una simulación (el nombre de su carpeta).
pub fn es_id_de_simulacion(id: &str) -> bool {
    (1..=64).contains(&id.len())
        && id
            .bytes()
            .all(|b| b.is_ascii_lowercase() || b.is_ascii_digit() || b == b'_' || b == b'-')
}

/// Un `fichero` de §9.2: un nombre de la misma carpeta, sin `/`, `\`, `..` ni byte nulo.
pub fn es_nombre_de_fichero(n: &str) -> bool {
    !n.is_empty() && n != "." && !n.contains("..") && !n.contains(['/', '\\', '\0'])
}

/// Un aviso de la lista (§9.3).
struct Aviso {
    ruta: String,
    codigo: &'static str,
    texto: String,
}

fn ilegible(ruta: &str, texto: impl Into<String>) -> Aviso {
    Aviso {
        ruta: ruta.to_string(),
        codigo: "simulacion_ilegible",
        texto: texto.into(),
    }
}

/// El aviso de un `simulacion.json` que no se ha podido leer.
fn no_se_lee(ruta_json: &str, e: NoSeLee) -> Aviso {
    match e {
        NoSeLee::NoExiste => ilegible(ruta_json, "Its `simulacion.json` is not in the folder."),
        NoSeLee::RutaNoValida(_) => ilegible(
            ruta_json,
            "Its `simulacion.json` is a link that leaves the folder or is not a regular file: it is not read.",
        ),
        NoSeLee::Ilegible(d) => ilegible(ruta_json, format!("It cannot be read as JSON ({d}).")),
        NoSeLee::DemasiadoGrande => Aviso {
            ruta: ruta_json.to_string(),
            codigo: "demasiado_grande",
            texto: format!(
                "It was not read: with it, this request would go over {} MiB read.",
                crate::proyecto::LECTURA_MAX >> 20
            ),
        },
    }
}

/// Un número con comas de millar, como se escribe en inglés (`4,000,000`).
fn en_llano(n: u64) -> String {
    let cifras = n.to_string();
    let mut s = String::new();
    for (i, c) in cifras.chars().enumerate() {
        if i > 0 && (cifras.len() - i).is_multiple_of(3) {
            s.push(',');
        }
        s.push(c);
    }
    s
}

// ---------------------------------------------------------------------------------------------------------------
// Dónde está cada valor en los bytes del fichero (para servirlo tal cual)
// ---------------------------------------------------------------------------------------------------------------

/// Un valor de un JSON ya comprobado y sus bytes (`inicio..fin`).
struct Tramo {
    inicio: usize,
    fin: usize,
    hijos: Hijos,
}

enum Hijos {
    Hoja,
    Objeto(Vec<(String, Tramo)>),
    Lista(Vec<Tramo>),
}

impl Tramo {
    fn clave(&self, k: &str) -> Option<&Tramo> {
        match &self.hijos {
            Hijos::Objeto(o) => o.iter().find(|(c, _)| c == k).map(|(_, t)| t),
            _ => None,
        }
    }

    fn en(&self, i: usize) -> Option<&Tramo> {
        match &self.hijos {
            Hijos::Lista(l) => l.get(i),
            _ => None,
        }
    }

    fn de<'a>(&self, b: &'a [u8]) -> &'a [u8] {
        &b[self.inicio..self.fin]
    }
}

/// Los tramos de un JSON que `serde_json` ya ha leído sin error. `None` si un objeto repite una clave (entonces no se
/// sabe cuál de las dos vale: la simulación no se enseña).
fn tramos(b: &[u8]) -> Option<Tramo> {
    let mut l = Lector { b, i: 0 };
    l.valor()
}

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

    /// Salta un texto que empieza en la comilla de `self.i`.
    fn texto(&mut self) -> Option<()> {
        self.i += 1;
        loop {
            match *self.b.get(self.i)? {
                b'\\' => self.i += 2,
                b'"' => {
                    self.i += 1;
                    return Some(());
                }
                _ => self.i += 1,
            }
        }
    }

    fn valor(&mut self) -> Option<Tramo> {
        self.blancos();
        let inicio = self.i;
        let hijos = match *self.b.get(self.i)? {
            b'{' => {
                self.i += 1;
                let mut o = Vec::new();
                let mut vistas = HashSet::new();
                loop {
                    self.blancos();
                    match *self.b.get(self.i)? {
                        b'}' => {
                            self.i += 1;
                            break;
                        }
                        b',' => self.i += 1,
                        _ => {
                            let k = self.i;
                            self.texto()?;
                            let clave: String = serde_json::from_slice(&self.b[k..self.i]).ok()?;
                            if !vistas.insert(clave.clone()) {
                                return None;
                            }
                            self.blancos();
                            self.i += 1; // «:»
                            o.push((clave, self.valor()?));
                        }
                    }
                }
                Hijos::Objeto(o)
            }
            b'[' => {
                self.i += 1;
                let mut l = Vec::new();
                loop {
                    self.blancos();
                    match *self.b.get(self.i)? {
                        b']' => {
                            self.i += 1;
                            break;
                        }
                        b',' => self.i += 1,
                        _ => l.push(self.valor()?),
                    }
                }
                Hijos::Lista(l)
            }
            b'"' => {
                self.texto()?;
                Hijos::Hoja
            }
            _ => {
                while !matches!(
                    self.b.get(self.i),
                    None | Some(b',' | b']' | b'}' | b' ' | b'\t' | b'\n' | b'\r')
                ) {
                    self.i += 1;
                }
                Hijos::Hoja
            }
        };
        Some(Tramo {
            inicio,
            fin: self.i,
            hijos,
        })
    }
}

// ---------------------------------------------------------------------------------------------------------------
// De quién es un `simulacion.json`, sin montarlo entero
// ---------------------------------------------------------------------------------------------------------------

/// Lo que hace falta de un `simulacion.json` para saber si es una simulación y de qué conjunto: si algún objeto, en
/// cualquier sitio, repite una clave (entonces no se sabe cuál vale), y su `formato` y su `conjunto` si son textos.
#[derive(Default)]
struct Ligero {
    repite: bool,
    formato: Option<String>,
    conjunto: Option<String>,
}

/// [`Ligero`] de `b`, sin montar su valor ni sus tramos: de cada objeto solo se guardan sus claves mientras se lee.
/// `None` si no es JSON (lo mismo que [`Leido::valor`]: mismos topes y mismos errores).
fn ligero(b: &[u8]) -> Option<Ligero> {
    let mut g = Ligero::default();
    let mut d = serde_json::Deserializer::from_slice(b);
    Mira {
        g: &mut g,
        arriba: true,
        guarda: None,
    }
    .deserialize(&mut d)
    .and_then(|()| d.end())
    .ok()?;
    Some(g)
}

/// Qué texto de primer nivel se guarda en [`Ligero`].
#[derive(Clone, Copy)]
enum Guarda {
    Formato,
    Conjunto,
}

/// Recorre un valor como lo leería [`Value`] (todo con `deserialize_any`) apuntando en `g` lo de [`Ligero`].
struct Mira<'a> {
    g: &'a mut Ligero,
    /// Es el valor de primer nivel.
    arriba: bool,
    guarda: Option<Guarda>,
}

impl<'de> DeserializeSeed<'de> for Mira<'_> {
    type Value = ();
    fn deserialize<D: Deserializer<'de>>(self, d: D) -> Result<(), D::Error> {
        d.deserialize_any(self)
    }
}

impl<'de> Visitor<'de> for Mira<'_> {
    type Value = ();

    fn expecting(&self, f: &mut fmt::Formatter) -> fmt::Result {
        f.write_str("a JSON value")
    }
    fn visit_bool<E>(self, _: bool) -> Result<(), E> {
        Ok(())
    }
    fn visit_i64<E>(self, _: i64) -> Result<(), E> {
        Ok(())
    }
    fn visit_u64<E>(self, _: u64) -> Result<(), E> {
        Ok(())
    }
    fn visit_f64<E>(self, _: f64) -> Result<(), E> {
        Ok(())
    }
    fn visit_str<E>(self, s: &str) -> Result<(), E> {
        match self.guarda {
            Some(Guarda::Formato) => self.g.formato = Some(s.to_string()),
            Some(Guarda::Conjunto) => self.g.conjunto = Some(s.to_string()),
            None => {}
        }
        Ok(())
    }
    fn visit_unit<E>(self) -> Result<(), E> {
        Ok(())
    }
    fn visit_seq<A: SeqAccess<'de>>(self, mut s: A) -> Result<(), A::Error> {
        while s
            .next_element_seed(Mira {
                g: &mut *self.g,
                arriba: false,
                guarda: None,
            })?
            .is_some()
        {}
        Ok(())
    }
    fn visit_map<A: MapAccess<'de>>(self, mut m: A) -> Result<(), A::Error> {
        let mut claves = HashSet::new();
        while let Some(k) = m.next_key::<String>()? {
            let guarda = match (self.arriba, k.as_str()) {
                (true, "formato") => Some(Guarda::Formato),
                (true, "conjunto") => Some(Guarda::Conjunto),
                _ => None,
            };
            if !claves.insert(k) {
                self.g.repite = true;
            }
            m.next_value_seed(Mira {
                g: &mut *self.g,
                arriba: false,
                guarda,
            })?;
        }
        Ok(())
    }
}

/// Lo que ya se sabe en esta petición de un `simulacion.json` (por dispositivo e inodo, §8.9) para no volver a leerlo
/// si lo nombra otra carpeta: lo leído, no lo que salió en la carpeta que lo leyó (cada carpeta saca lo suyo).
struct Mirado {
    /// Lo ligero de su JSON ([`ligero`]); `None` si no se lee como JSON.
    ligero: Option<Ligero>,
    /// La petición se ha quedado sus bytes ([`Lectura::adoptar`]): se le vuelven a pedir a ella.
    adoptado: bool,
}

/// Si el `simulacion.json` de lo ligero `g` es del conjunto `c`: `Err(aviso)` si no se lee como simulación o no dice
/// de qué conjunto es (avisa en la lista de todos), `Ok(false)` si es de otro.
fn del_conjunto(ruta_json: &str, g: Option<&Ligero>, c: &ConjuntoLeido) -> Result<bool, Aviso> {
    let Some(g) = g else {
        return Err(ilegible(ruta_json, "It cannot be read as JSON."));
    };
    if g.repite {
        return Err(ilegible(
            ruta_json,
            "The JSON repeats a key in the same object: there is no way to know which one counts. It is not shown.",
        ));
    }
    if g.formato.as_deref() != Some(FORMATO_SIMULACION) {
        return Err(ilegible(
            ruta_json,
            format!("Its `formato` is not {FORMATO_SIMULACION}: it is not read as a simulation."),
        ));
    }
    let Some(conjunto) = g.conjunto.as_deref() else {
        return Err(ilegible(
            ruta_json,
            "It does not say which assembly it is from (`conjunto` has to be a text): it is not shown.",
        ));
    };
    Ok(conjunto == c.id)
}

/// Un objeto JSON escrito a mano: valores del servidor y trozos tal cual del fichero de quien simuló.
struct Objeto<'a> {
    s: &'a mut Vec<u8>,
    primero: bool,
}

impl<'a> Objeto<'a> {
    fn abrir(s: &'a mut Vec<u8>) -> Objeto<'a> {
        s.push(b'{');
        Objeto { s, primero: true }
    }

    fn clave(&mut self, k: &str) -> serde_json::Result<()> {
        if !self.primero {
            self.s.push(b',');
        }
        self.primero = false;
        serde_json::to_writer(&mut *self.s, k)?;
        self.s.push(b':');
        Ok(())
    }

    fn crudo(&mut self, k: &str, b: &[u8]) -> serde_json::Result<()> {
        self.clave(k)?;
        self.s.extend_from_slice(b);
        Ok(())
    }

    /// El trozo tal cual si está; si no, `null`.
    fn crudo_o_nulo(&mut self, k: &str, b: Option<&[u8]>) -> serde_json::Result<()> {
        self.crudo(k, b.unwrap_or(b"null"))
    }

    fn valor(&mut self, k: &str, v: &Value) -> serde_json::Result<()> {
        self.clave(k)?;
        serde_json::to_writer(&mut *self.s, v)
    }

    fn cerrar(self) {
        self.s.push(b'}');
    }
}

// ---------------------------------------------------------------------------------------------------------------
// Una simulación
// ---------------------------------------------------------------------------------------------------------------

/// Un fichero de datos ya comprobado.
struct Fichero {
    nombre: String,
    sha256: String,
    bytes: u64,
    png: bool,
}

impl Fichero {
    fn datos(&self) -> Value {
        json!({ "id": self.sha256, "bytes": self.bytes })
    }
}

/// Lo que se lee de una carpeta de simulación.
struct Lectura1<'a> {
    p: &'a Proyecto,
    carpeta: &'a Carpeta,
    ruta_json: &'a str,
}

impl Lectura1<'_> {
    /// Comprueba el fichero `nombre` (de `que`, para el texto): nombre válido, en la carpeta sin salir por un enlace,
    /// regular, del tamaño exacto `tamano` (o, si es PNG, con su firma y hasta [`PNG_MAX`]).
    fn fichero(
        &self,
        que: &str,
        nombre: Option<&Value>,
        tamano: Option<u64>,
    ) -> Result<Fichero, Aviso> {
        let Some(nombre) = nombre.and_then(Value::as_str) else {
            return Err(ilegible(
                self.ruta_json,
                format!("The file name of {que} is missing (or is not a text): it is not shown."),
            ));
        };
        if !es_nombre_de_fichero(nombre) {
            return Err(ilegible(
                self.ruta_json,
                format!(
                    "The file name “{nombre}” of {que} is not valid: it has to be a file in the same folder, without \
                     “/”, “\\” or “..”. It is not read."
                ),
            ));
        }
        let mut f = self.carpeta.abrir_fichero(nombre).map_err(|e| {
            let texto = match e.kind() {
                io::ErrorKind::NotFound | io::ErrorKind::NotADirectory => {
                    format!("The file “{nombre}” of {que} is not in the simulation's folder.")
                }
                io::ErrorKind::InvalidInput => format!(
                    "The file “{nombre}” of {que} is a link that leaves the simulation's folder or is not a regular \
                     file: it is not read."
                ),
                _ => format!("The file “{nombre}” of {que} cannot be opened ({e})."),
            };
            ilegible(self.ruta_json, texto)
        })?;
        let mide = f
            .metadata()
            .map_err(|e| {
                ilegible(
                    self.ruta_json,
                    format!("The file “{nombre}” of {que} cannot be read ({e})."),
                )
            })?
            .len();
        let png = tamano.is_none();
        match tamano {
            Some(t) if mide != t => {
                return Err(ilegible(
                    self.ruta_json,
                    format!(
                        "The file “{nombre}” of {que} is {} bytes and, by its numbers, should be {}: it is not \
                         shown.",
                        en_llano(mide),
                        en_llano(t)
                    ),
                ))
            }
            Some(_) => {}
            None if mide > PNG_MAX => {
                return Err(ilegible(
                    self.ruta_json,
                    format!(
                        "The image “{nombre}” is over 16 MiB ({} bytes): it is not shown.",
                        en_llano(mide)
                    ),
                ))
            }
            None => {
                let mut firma = [0u8; 8];
                if f.read_exact_at(&mut firma, 0).is_err() || firma != FIRMA_PNG {
                    return Err(ilegible(
                        self.ruta_json,
                        format!("The image “{nombre}” is not a PNG: it is not shown."),
                    ));
                }
            }
        }
        let h = self.p.huellas.de(&mut f).map_err(|e| {
            ilegible(
                self.ruta_json,
                format!("The file “{nombre}” of {que} cannot be read ({e})."),
            )
        })?;
        // Si cambió entre medirlo y leerlo, lo que cuenta es lo leído.
        if h.bytes != mide {
            return Err(ilegible(
                self.ruta_json,
                format!(
                    "The file “{nombre}” of {que} changed while it was being read: it is not shown."
                ),
            ));
        }
        Ok(Fichero {
            nombre: nombre.to_string(),
            sha256: h.sha256,
            bytes: h.bytes,
            png,
        })
    }

    /// `apoyos[].vertices` (§9.8): como [`Lectura1::fichero`], de `n_vertices` bytes, y cada byte 0 o 1. Se mira a
    /// trozos, y la huella que se da es la de los bytes mirados.
    fn apoyo(&self, que: &str, nombre: Option<&Value>, nv: u64) -> Result<Fichero, Aviso> {
        let f = self.fichero(que, nombre, Some(nv))?;
        let no_se_lee = |e: io::Error| {
            ilegible(
                self.ruta_json,
                format!("The file “{}” of {que} cannot be read ({e}).", f.nombre),
            )
        };
        let abierto = self.carpeta.abrir_fichero(&f.nombre).map_err(no_se_lee)?;
        let mut mirado = CerosYUnos {
            r: abierto,
            leidos: 0,
            otro: None,
        };
        let sha256 = crate::huellas::sha256_de(&mut mirado).map_err(no_se_lee)?;
        if let Some((vertice, byte)) = mirado.otro {
            return Err(ilegible(
                self.ruta_json,
                format!(
                    "The file “{}” of {que} has a {byte} at vertex {}: only 0 and 1 are valid. It is not shown.",
                    f.nombre,
                    en_llano(vertice)
                ),
            ));
        }
        if sha256 != f.sha256 || mirado.leidos != f.bytes {
            return Err(ilegible(
                self.ruta_json,
                format!(
                    "The file “{}” of {que} changed while it was being read: it is not shown.",
                    f.nombre
                ),
            ));
        }
        Ok(f)
    }
}

/// Lo que se lee de `r`, apuntando el primer byte que no es 0 ni 1 (su posición y su valor).
struct CerosYUnos<R> {
    r: R,
    leidos: u64,
    otro: Option<(u64, u8)>,
}

impl<R: Read> Read for CerosYUnos<R> {
    fn read(&mut self, trozo: &mut [u8]) -> io::Result<usize> {
        let n = self.r.read(trozo)?;
        if self.otro.is_none() {
            if let Some(i) = trozo[..n].iter().position(|b| *b > 1) {
                self.otro = Some((self.leidos + i as u64, trozo[i]));
            }
        }
        self.leidos += n as u64;
        Ok(n)
    }
}

fn es_texto(v: Option<&Value>) -> bool {
    v.is_some_and(Value::is_string)
}

fn es_lista_de_textos(v: Option<&Value>) -> bool {
    v.and_then(Value::as_array)
        .is_some_and(|l| l.iter().all(Value::is_string))
}

/// `n_vertices` o `n_triangulos`: un entero de 1 a [`CUANTOS_MAX`].
fn cuantos(ruta: &str, malla: &Value, campo: &str) -> Result<u64, Aviso> {
    match malla.get(campo).and_then(Value::as_u64) {
        Some(n) if n > CUANTOS_MAX => Err(ilegible(
            ruta,
            format!(
                "`malla.{campo}` is {} and goes over the limit of {}: it is not shown.",
                en_llano(n),
                en_llano(CUANTOS_MAX)
            ),
        )),
        Some(n) if n >= 1 => Ok(n),
        _ => Err(ilegible(
            ruta,
            format!(
                "`malla.{campo}` has to be a whole number from 1 to {}.",
                en_llano(CUANTOS_MAX)
            ),
        )),
    }
}

// ---------------------------------------------------------------------------------------------------------------
// §9.8: cómo se enseña. Se comprueba la forma; los valores salen tal cual.
// ---------------------------------------------------------------------------------------------------------------

/// Lo que dice de sí un campo de `campos` ya comprobado.
struct CampoDicho<'a> {
    id: &'a str,
    componentes: u64,
    unidad: &'a str,
}

/// Tres números finitos.
fn tres(v: Option<&Value>) -> Option<[f64; 3]> {
    let l = v?.as_array()?;
    if l.len() != 3 {
        return None;
    }
    let mut r = [0.0; 3];
    for (x, y) in r.iter_mut().zip(l) {
        *x = y.as_f64().filter(|f| f.is_finite())?;
    }
    Some(r)
}

fn es_nulo(v: &[f64; 3]) -> bool {
    v.iter().all(|x| *x == 0.0)
}

/// Dos vectores no nulos en la misma recta (a favor o en contra): el seno del ángulo entre ellos no pasa de 1e-9.
fn paralelos(a: &[f64; 3], b: &[f64; 3]) -> bool {
    // Divididos por su mayor componente, para que el producto no se salga de los f64.
    let normal = |v: &[f64; 3]| {
        let m = v.iter().fold(0.0f64, |m, x| m.max(x.abs()));
        v.map(|x| x / m)
    };
    let (a, b) = (normal(a), normal(b));
    let largo = |v: [f64; 3]| v.iter().map(|x| x * x).sum::<f64>().sqrt();
    let cruz = [
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    ];
    largo(cruz) <= 1e-9 * largo(a) * largo(b)
}

/// Un `texto` de §9.8: si está, un texto de [`TEXTO_MAX`] caracteres como mucho.
fn texto_corto(t: Option<&Value>, de: &str) -> Result<(), String> {
    match t {
        None => Ok(()),
        Some(Value::String(s)) if s.chars().count() <= TEXTO_MAX => Ok(()),
        Some(Value::String(s)) => Err(format!(
            "The `texto` of {de} has {} characters and the limit is {TEXTO_MAX}",
            s.chars().count()
        )),
        Some(_) => Err(format!("The `texto` of {de} has to be a text")),
    }
}

/// `presentacion` (§9.8). El motivo en llano si no vale.
fn mira_presentacion(p: &Value, campos: &[CampoDicho]) -> Result<(), String> {
    let Some(p) = p.as_object() else {
        return Err("`presentacion` has to be an object".into());
    };
    if let Some(c) = p.get("campo") {
        let Some(c) = c.as_str() else {
            return Err("`presentacion.campo` has to be a text (the id of a field)".into());
        };
        if !campos.iter().any(|x| x.id == c) {
            return Err(format!(
                "`presentacion.campo` names the field “{c}”, which is not in `campos`"
            ));
        }
    }
    if let Some(d) = p.get("deformada") {
        let Some(d) = d.as_object() else {
            return Err("`presentacion.deformada` has to be an object".into());
        };
        let Some(c) = d.get("campo").and_then(Value::as_str) else {
            return Err(
                "`presentacion.deformada.campo` has to be a text (the id of a field)".into(),
            );
        };
        let Some(campo) = campos.iter().find(|x| x.id == c) else {
            return Err(format!(
                "`presentacion.deformada.campo` names the field “{c}”, which is not in `campos`"
            ));
        };
        if campo.componentes != 3 {
            return Err(format!(
                "The deformed shape uses the field “{c}”, which does not have 3 components: it does not say which \
                 way each vertex moves"
            ));
        }
        if !UNIDADES_DE_LONGITUD.contains(&campo.unidad) {
            return Err(format!(
                "The deformed shape uses the field “{c}”, whose unit (“{}”) is not a length (mm, m, um or µm)",
                campo.unidad
            ));
        }
        match d.get("factor").and_then(Value::as_f64) {
            Some(f) if f.is_finite() && f > 0.0 && f <= FACTOR_MAX => {}
            _ => {
                return Err(
                    "`presentacion.deformada.factor` has to be a number greater than 0 and at most 1,000,000"
                        .into(),
                )
            }
        }
        if !d.get("contorno_sin_deformar").is_none_or(Value::is_boolean) {
            return Err(
                "`presentacion.deformada.contorno_sin_deformar` has to be true or false".into(),
            );
        }
    }
    if let Some(vista) = p.get("vista") {
        let (Some(desde), Some(arriba)) = (tres(vista.get("desde")), tres(vista.get("arriba")))
        else {
            return Err(
                "`presentacion.vista` has to have `desde` and `arriba`, three finite numbers each"
                    .into(),
            );
        };
        if es_nulo(&desde) || es_nulo(&arriba) {
            return Err(
                "A vector of `presentacion.vista` is zero (0, 0, 0): it does not say where it is viewed from or what \
                 points up"
                    .into(),
            );
        }
        if paralelos(&desde, &arriba) {
            return Err(
                "`presentacion.vista.desde` and `presentacion.vista.arriba` are parallel: they do not say what \
                 points up"
                    .into(),
            );
        }
    }
    for k in ["aristas", "luces"] {
        if !p.get(k).is_none_or(Value::is_boolean) {
            return Err(format!("`presentacion.{k}` has to be true or false"));
        }
    }
    Ok(())
}

/// `cargas` (§9.8). El motivo en llano si no vale.
fn mira_cargas(c: &Value) -> Result<(), String> {
    let Some(l) = c.as_array() else {
        return Err("`cargas` has to be a list".into());
    };
    if l.len() > CARGAS_MAX {
        return Err(format!(
            "It has {} loads and the limit is {CARGAS_MAX}",
            l.len()
        ));
    }
    for (i, x) in l.iter().enumerate() {
        let de = format!("`cargas[{i}]`");
        if !es_texto(x.get("tipo")) || !es_texto(x.get("unidad")) {
            return Err(format!(
                "{de} has to be an object with `tipo` and `unidad`, texts"
            ));
        }
        let (Some(_), Some(vector)) = (tres(x.get("punto")), tres(x.get("vector"))) else {
            return Err(format!(
                "{de}: `punto` and `vector` have to be three finite numbers each"
            ));
        };
        if es_nulo(&vector) {
            return Err(format!(
                "{de}: its `vector` is zero (0, 0, 0): it does not say which way it pushes"
            ));
        }
        texto_corto(x.get("texto"), &de)?;
    }
    Ok(())
}

/// Las `entradas` de §9.9, (ruta, huella); None si no tienen su forma. Una ruta que no vale (sale del proyecto) tiene
/// forma, pero nunca será la de hoy.
fn entradas(x: &Value) -> Option<Vec<(&str, &str)>> {
    let mut out = Vec::new();
    for e in x.as_array().filter(|l| l.len() <= ENTRADAS_MAX)? {
        let ruta = e.get("ruta")?.as_str().filter(|r| !r.is_empty())?;
        let huella = e.get("sha256")?.as_str()?;
        if !talos_contrato::es_id_valido(huella) {
            return None;
        }
        out.push((ruta, huella));
    }
    Some(out)
}

/// La simulación de la carpeta `simulaciones/<id>` si es del conjunto `c`: `Ok(Some(bytes del elemento de la
/// lista))` si es válida (y sus ficheros quedan dados para §9.4), `Ok(None)` si es de otro conjunto o la carpeta ya no
/// está, `Err(aviso)` si no cumple §9.2. En `mirados`, lo ya leído en esta petición.
fn una(
    p: &Proyecto,
    l: &mut Lectura,
    raiz: &Carpeta,
    id: &str,
    c: &ConjuntoLeido,
    mirados: &mut HashMap<(u64, u64), Mirado>,
) -> Result<Option<Vec<u8>>, Aviso> {
    let ruta_carpeta = format!("{CARPETA}/{id}");
    let ruta_json = format!("{ruta_carpeta}/simulacion.json");
    let ruta_json = ruta_json.as_str();
    let carpeta = match raiz.abrir_subcarpeta(id) {
        Ok(c) => c,
        Err(e) => {
            let texto = match e.kind() {
                io::ErrorKind::NotFound => return Ok(None), // se borró entre listar y abrir
                io::ErrorKind::InvalidInput => {
                    "This folder is a link that leaves the project: nothing in it is read."
                        .to_string()
                }
                io::ErrorKind::NotADirectory => {
                    "This is not a folder (it is a link to a file): it is not read.".to_string()
                }
                _ => format!("This folder cannot be opened ({e})."),
            };
            return Err(ilegible(&ruta_carpeta, texto));
        }
    };
    // De paso (§8.12): solo cuenta para el tope de la petición si es del conjunto pedido. Un fichero (dispositivo,
    // inodo) se lee una vez por petición aunque lo nombren varias carpetas (§8.9), y del que no es del conjunto pedido
    // solo se mira lo ligero.
    let paso = l
        .de_paso(&carpeta, "simulacion.json", |k| {
            mirados.get(k).is_some_and(|m| !m.adoptado)
        })
        .map_err(|e| no_se_lee(ruta_json, e))?;
    let (leido, reserva) = match paso {
        DePaso::Leido(leido, reserva) => (leido, reserva),
        // Ya mirado y sin adoptar: no es una simulación, es de otro conjunto o no cupo (y sigue sin caber).
        DePaso::Ya(clave) => {
            return if del_conjunto(ruta_json, mirados[&clave].ligero.as_ref(), c)? {
                Err(no_se_lee(ruta_json, NoSeLee::DemasiadoGrande))
            } else {
                Ok(None)
            };
        }
    };
    let mirado = mirados.entry(leido.clave).or_insert_with(|| Mirado {
        ligero: ligero(&leido.bytes),
        adoptado: false,
    });
    if !del_conjunto(ruta_json, mirado.ligero.as_ref(), c)? {
        return Ok(None);
    }
    l.adoptar(&leido, reserva)
        .map_err(|e| no_se_lee(ruta_json, e))?;
    mirado.adoptado = true;
    // Del conjunto pedido: ahora sí, su valor y sus tramos.
    l.montados += 1;
    let v = leido
        .valor()
        .map_err(|_| ilegible(ruta_json, "It cannot be read as JSON."))?;
    let Some(t) = tramos(&leido.bytes) else {
        return Err(ilegible(
            ruta_json,
            "The JSON repeats a key in the same object: there is no way to know which one counts. It is not shown.",
        ));
    };
    let b = leido.bytes.as_slice();
    let conjunto = c.id.as_str();
    if v.get("id").and_then(Value::as_str) != Some(id) {
        return Err(ilegible(
            ruta_json,
            "Its `id` is not the name of its folder: it is not shown.",
        ));
    }
    for campo in ["tipo", "titulo"] {
        if !es_texto(v.get(campo)) {
            return Err(ilegible(
                ruta_json,
                format!("`{campo}` has to be a text: it is not shown."),
            ));
        }
    }
    if !es_lista_de_textos(v.get("supuestos")) {
        return Err(ilegible(
            ruta_json,
            "`supuestos` has to be a list of texts: it is not shown.",
        ));
    }
    if !es_lista_de_textos(v.get("no_cubre"))
        || v.get("no_cubre")
            .and_then(Value::as_array)
            .is_some_and(Vec::is_empty)
    {
        return Err(ilegible(
            ruta_json,
            "Its `no_cubre` is missing (a list of texts with at least one): without it, it is not shown.",
        ));
    }
    for (campo, bien) in [
        ("generado", v.get("generado").is_none_or(Value::is_string)),
        ("programas", v.get("programas").is_none_or(Value::is_array)),
        (
            "comprobacion",
            v.get("comprobacion").is_none_or(Value::is_object),
        ),
        ("numeros", v.get("numeros").is_none_or(Value::is_array)),
    ] {
        if !bien {
            return Err(ilegible(
                ruta_json,
                format!("`{campo}` does not have the form of §9.2: it is not shown."),
            ));
        }
    }
    // La pieza: las dos cosas o ninguna, y la pieza en el conjunto.
    let al_dia = match (v.get("pieza"), v.get("pieza_sha256")) {
        (None, None) => Value::Null,
        (Some(Value::String(pieza)), Some(Value::String(huella)))
            if talos_contrato::es_id_valido(huella) =>
        {
            let piezas = c.piezas();
            let Some((_, solido)) = piezas.iter().find(|(i, _)| *i == Some(pieza.as_str())) else {
                return Err(ilegible(
                    ruta_json,
                    format!("The part “{pieza}” is not in the assembly “{conjunto}”: it is not shown."),
                ));
            };
            let hoy = solido.and_then(|s| p.huella_hoy(s));
            Value::Bool(hoy.is_some_and(|h| h.sha256 == *huella))
        }
        _ => {
            return Err(ilegible(
                ruta_json,
                "`pieza` and `pieza_sha256` go together (a text and a fingerprint of 64 hexadecimal digits) or not \
                 at all: it is not shown.",
            ))
        }
    };
    // Lo demás que cambiaría el resultado (§9.9): con una que ya no sea la de hoy, tampoco está al día.
    let al_dia = match v.get("entradas") {
        None => al_dia,
        Some(x) => {
            let Some(entradas) = entradas(x) else {
                return Err(ilegible(
                    ruta_json,
                    format!(
                        "`entradas` has to be a list of at most {ENTRADAS_MAX}, each one with its `ruta` and its \
                         `sha256`: it is not shown."
                    ),
                ));
            };
            let de_hoy = |(ruta, huella): &(&str, &str)| {
                p.huella_hoy(ruta).is_some_and(|h| h.sha256 == *huella)
            };
            Value::Bool(al_dia != Value::Bool(false) && entradas.iter().all(de_hoy))
        }
    };
    let lee = Lectura1 {
        p,
        carpeta: &carpeta,
        ruta_json,
    };
    let mut ficheros: Vec<Fichero> = Vec::new();
    let mut s = Vec::new();
    let r = (|| -> Result<(), Aviso> {
        let interno =
            |e: serde_json::Error| ilegible(ruta_json, format!("It could not be written ({e})."));
        let mut o = Objeto::abrir(&mut s);
        let crudo = |k: &str| t.clave(k).map(|x| x.de(b));
        for k in ["id", "tipo", "titulo"] {
            o.crudo_o_nulo(k, crudo(k)).map_err(interno)?;
        }
        o.crudo_o_nulo("pieza", crudo("pieza")).map_err(interno)?;
        o.crudo_o_nulo("generado", crudo("generado"))
            .map_err(interno)?;
        o.valor("al_dia", &al_dia).map_err(interno)?;
        for k in [
            "programas",
            "supuestos",
            "no_cubre",
            "comprobacion",
            "numeros",
        ] {
            o.crudo_o_nulo(k, crudo(k)).map_err(interno)?;
        }
        // La malla.
        let n_vertices = match v.get("malla") {
            None => {
                o.valor("malla", &Value::Null).map_err(interno)?;
                None
            }
            Some(m) if m.is_object() => {
                let sistema = m.get("sistema").and_then(Value::as_str);
                if !matches!(sistema, Some("pieza" | "conjunto")) {
                    return Err(ilegible(
                        ruta_json,
                        "`malla.sistema` has to be `pieza` or `conjunto`: it is not shown.",
                    ));
                }
                if sistema == Some("pieza") && v.get("pieza").is_none() {
                    return Err(ilegible(
                        ruta_json,
                        "The mesh is in the part's system (`malla.sistema`: `pieza`) but it does not say which part: \
                         it cannot be placed. It is not shown.",
                    ));
                }
                if m.get("unidad").and_then(Value::as_str) != Some("mm") {
                    return Err(ilegible(
                        ruta_json,
                        "`malla.unidad` has to be `mm` (the app draws in millimeters): it is not shown.",
                    ));
                }
                let nv = cuantos(ruta_json, m, "n_vertices")?;
                let nt = cuantos(ruta_json, m, "n_triangulos")?;
                let fv = lee.fichero("`malla.vertices`", m.get("vertices"), Some(nv * 12))?;
                let ft = lee.fichero("`malla.triangulos`", m.get("triangulos"), Some(nt * 12))?;
                let tm = t.clave("malla");
                let crudo_m = |k: &str| tm.and_then(|x| x.clave(k)).map(|x| x.de(b));
                o.clave("malla").map_err(interno)?;
                let mut om = Objeto::abrir(&mut *o.s);
                for k in ["sistema", "unidad", "n_vertices", "n_triangulos"] {
                    om.crudo_o_nulo(k, crudo_m(k)).map_err(interno)?;
                }
                om.valor("vertices", &fv.datos()).map_err(interno)?;
                om.valor("triangulos", &ft.datos()).map_err(interno)?;
                om.cerrar();
                ficheros.extend([fv, ft]);
                Some(nv)
            }
            Some(_) => {
                return Err(ilegible(
                    ruta_json,
                    "`malla` has to be an object: it is not shown.",
                ))
            }
        };
        // Los campos (piden malla).
        let mut dichos: Vec<CampoDicho> = Vec::new();
        o.clave("campos").map_err(interno)?;
        o.s.push(b'[');
        match (v.get("campos"), n_vertices) {
            (None, _) => {}
            (Some(_), None) => {
                return Err(ilegible(
                    ruta_json,
                    "It has `campos` without `malla`: a field is one value per vertex of the mesh. It is not shown.",
                ))
            }
            (Some(Value::Array(campos)), Some(nv)) => {
                let mut ids = HashSet::new();
                for (i, cv) in campos.iter().enumerate() {
                    let que = format!("`campos[{i}]`");
                    let id_campo = cv.get("id").and_then(Value::as_str).filter(|x| !x.is_empty());
                    let Some(id_campo) = id_campo else {
                        return Err(ilegible(
                            ruta_json,
                            format!("{que} has no `id` (a text): it is not shown."),
                        ));
                    };
                    if !ids.insert(id_campo) {
                        return Err(ilegible(
                            ruta_json,
                            format!("Two fields with the same `id` (“{id_campo}”): it is not shown."),
                        ));
                    }
                    let componentes = cv.get("componentes").and_then(Value::as_u64);
                    let bien = es_texto(cv.get("nombre"))
                        && es_texto(cv.get("unidad"))
                        && matches!(componentes, Some(1 | 3))
                        && cv.get("min").is_some_and(Value::is_number)
                        && cv.get("max").is_some_and(Value::is_number)
                        && cv.get("tope_escala").is_none_or(Value::is_number);
                    let (true, Some(componentes)) = (bien, componentes) else {
                        return Err(ilegible(
                            ruta_json,
                            format!(
                                "{que} does not have the form of §9.2 (nombre and unidad, texts; componentes, 1 or \
                                 3; min, max and tope_escala, numbers): it is not shown."
                            ),
                        ));
                    };
                    let f = lee.fichero(&que, cv.get("fichero"), Some(nv * componentes * 4))?;
                    let tc = t.clave("campos").and_then(|x| x.en(i));
                    let crudo_c = |k: &str| tc.and_then(|x| x.clave(k)).map(|x| x.de(b));
                    if i > 0 {
                        o.s.push(b',');
                    }
                    let mut oc = Objeto::abrir(&mut *o.s);
                    for k in ["id", "nombre", "unidad", "componentes", "min", "max", "tope_escala"] {
                        oc.crudo_o_nulo(k, crudo_c(k)).map_err(interno)?;
                    }
                    oc.valor("datos", &f.datos()).map_err(interno)?;
                    oc.cerrar();
                    ficheros.push(f);
                    dichos.push(CampoDicho {
                        id: id_campo,
                        componentes,
                        unidad: cv.get("unidad").and_then(Value::as_str).unwrap_or_default(),
                    });
                }
            }
            (Some(_), Some(_)) => {
                return Err(ilegible(ruta_json, "`campos` has to be a list: it is not shown."))
            }
        }
        o.s.push(b']');
        // Las imágenes.
        o.clave("imagenes").map_err(interno)?;
        o.s.push(b'[');
        match v.get("imagenes") {
            None => {}
            Some(Value::Array(imagenes)) => {
                for (i, iv) in imagenes.iter().enumerate() {
                    let que = format!("`imagenes[{i}]`");
                    if !es_texto(iv.get("titulo")) {
                        return Err(ilegible(
                            ruta_json,
                            format!("{que} has no `titulo` (a text): it is not shown."),
                        ));
                    }
                    let f = lee.fichero(&que, iv.get("fichero"), None)?;
                    let ti = t.clave("imagenes").and_then(|x| x.en(i));
                    if i > 0 {
                        o.s.push(b',');
                    }
                    let mut oi = Objeto::abrir(&mut *o.s);
                    oi.crudo_o_nulo(
                        "titulo",
                        ti.and_then(|x| x.clave("titulo")).map(|x| x.de(b)),
                    )
                    .map_err(interno)?;
                    oi.valor("datos", &f.datos()).map_err(interno)?;
                    oi.cerrar();
                    ficheros.push(f);
                }
            }
            Some(_) => {
                return Err(ilegible(
                    ruta_json,
                    "`imagenes` has to be a list: it is not shown.",
                ))
            }
        }
        o.s.push(b']');
        // Cómo se enseña (§9.8): opcional; sin ello, la simulación sale como siempre (sin estas claves).
        let nv = match n_vertices {
            Some(nv) => nv,
            None if ["presentacion", "cargas", "apoyos"]
                .iter()
                .any(|k| v.get(k).is_some()) =>
            {
                return Err(ilegible(
                    ruta_json,
                    "It has `presentacion`, `cargas` or `apoyos` without `malla`: they are drawn on the mesh. It is \
                     not shown.",
                ))
            }
            None => 0,
        };
        let mal = |texto: String| ilegible(ruta_json, format!("{texto}: it is not shown."));
        if let Some(pv) = v.get("presentacion") {
            mira_presentacion(pv, &dichos).map_err(mal)?;
            o.crudo_o_nulo("presentacion", crudo("presentacion"))
                .map_err(interno)?;
        }
        if let Some(cv) = v.get("cargas") {
            mira_cargas(cv).map_err(mal)?;
            o.crudo_o_nulo("cargas", crudo("cargas")).map_err(interno)?;
        }
        match v.get("apoyos") {
            None => {}
            Some(Value::Array(apoyos)) if apoyos.len() <= APOYOS_MAX => {
                o.clave("apoyos").map_err(interno)?;
                o.s.push(b'[');
                for (i, av) in apoyos.iter().enumerate() {
                    let que = format!("`apoyos[{i}]`");
                    if !es_texto(av.get("tipo")) {
                        return Err(mal(format!(
                            "{que} has to be an object with `tipo`, a text"
                        )));
                    }
                    texto_corto(av.get("texto"), &que).map_err(mal)?;
                    let f = lee.apoyo(&que, av.get("vertices"), nv)?;
                    let ta = t.clave("apoyos").and_then(|x| x.en(i));
                    let crudo_a = |k: &str| ta.and_then(|x| x.clave(k)).map(|x| x.de(b));
                    if i > 0 {
                        o.s.push(b',');
                    }
                    let mut oa = Objeto::abrir(&mut *o.s);
                    for k in ["tipo", "texto"] {
                        oa.crudo_o_nulo(k, crudo_a(k)).map_err(interno)?;
                    }
                    oa.valor("vertices", &f.datos()).map_err(interno)?;
                    oa.cerrar();
                    ficheros.push(f);
                }
                o.s.push(b']');
            }
            Some(Value::Array(apoyos)) => {
                return Err(mal(format!(
                    "It has {} supports and the limit is {APOYOS_MAX}",
                    apoyos.len()
                )))
            }
            Some(_) => return Err(mal("`apoyos` has to be a list".into())),
        }
        o.cerrar();
        Ok(())
    })();
    r?;
    // Válida entera: solo ahora quedan dados sus ficheros.
    for f in ficheros {
        p.dar_dato(
            &f.sha256,
            DatoDado {
                simulacion: id.to_string(),
                fichero: f.nombre,
                json_sha256: leido.sha256.clone(),
                png: f.png,
            },
        );
    }
    Ok(Some(s))
}

/// §9.3.
pub fn lista(p: &Proyecto, id: &str) -> Result<Respuesta, Fallo> {
    lista_con(p, &mut Lectura::default(), id)
}

/// §9.3 con lo leído en `l` (las pruebas le dan otro tope y cuentan lo leído).
pub fn lista_con(p: &Proyecto, l: &mut Lectura, id: &str) -> Result<Respuesta, Fallo> {
    let c = conjuntos::leer(p, l, id)?;
    let mut avisos: Vec<Aviso> = Vec::new();
    let mut validas: Vec<(String, Vec<u8>)> = Vec::new();
    let mut mirados = HashMap::new();
    match p.carpeta.abrir_subcarpeta(CARPETA) {
        Err(e) if e.kind() == io::ErrorKind::NotFound => {}
        Err(e) => avisos.push(ilegible(
            CARPETA,
            match e.kind() {
                io::ErrorKind::InvalidInput => {
                    "The simulations folder is a link that leaves the project: nothing in it is read.".to_string()
                }
                io::ErrorKind::NotADirectory => "`simulaciones` is not a folder: it is not read.".to_string(),
                _ => format!("The simulations folder cannot be opened ({e})."),
            },
        )),
        Ok(raiz) => match raiz.listar() {
            Err(e) => avisos.push(ilegible(
                CARPETA,
                format!("The simulations folder cannot be listed ({e})."),
            )),
            Ok(mut entradas) => {
                // Por id, byte a byte: lo que cabe en el tope de la petición es siempre lo mismo (§8.12).
                entradas.sort_by(|a, b| a.nombre.cmp(&b.nombre));
                for e in entradas {
                    if !(e.tipo.is_dir() || e.tipo.is_symlink()) {
                        continue;
                    }
                    // Oculta: la está escribiendo quien simula, y le cambiará el nombre cuando esté entera (§9.9).
                    if e.nombre.as_encoded_bytes().starts_with(b".") {
                        continue;
                    }
                    let nombre = e.nombre.to_str().filter(|n| es_id_de_simulacion(n));
                    let Some(nombre) = nombre else {
                        avisos.push(ilegible(
                            &format!("{CARPETA}/{}", e.nombre.to_string_lossy()),
                            "The folder's name is not valid as a simulation id (1 to 64 lower-case letters without \
                             accents, digits, “-” and “_”): it is not read.",
                        ));
                        continue;
                    };
                    match una(p, l, &raiz, nombre, &c, &mut mirados) {
                        Ok(Some(bytes)) => validas.push((nombre.to_string(), bytes)),
                        Ok(None) => {}
                        Err(a) => avisos.push(a),
                    }
                }
            }
        },
    }
    avisos.sort_by(|a, b| a.ruta.cmp(&b.ruta));
    for a in &avisos {
        p.registrar_una_vez(&format!("{}: {}", a.ruta, a.texto));
    }
    let mut lista = vec![b'['];
    for (i, (_, bytes)) in validas.iter().enumerate() {
        if i > 0 {
            lista.push(b',');
        }
        lista.extend_from_slice(bytes);
    }
    lista.push(b']');
    let avisos: Vec<Value> = avisos
        .into_iter()
        .map(|a| json!({ "codigo": a.codigo, "ruta": a.ruta, "texto": a.texto }))
        .collect();
    // La lista va como un trozo ya escrito (con los bytes de quien simuló dentro): ver [`Respuesta`].
    Ok(Respuesta {
        valor: json!({
            "formato": FORMATO_SIMULACIONES,
            "conjunto": c.id,
            "simulaciones": null,
            "avisos": avisos,
        }),
        crudos: vec![(
            vec!["simulaciones".to_string()],
            Arc::new(Leido {
                clave: (0, 0),
                sha256: String::new(),
                bytes: lista,
            }),
        )],
    })
}

/// Un fichero de datos listo para servir (§9.4): abierto al principio, sus bytes comprobados y su tipo.
pub struct DatoAbierto {
    pub fichero: File,
    pub bytes: u64,
    pub tipo: &'static str,
}

/// §9.4: el fichero de huella `id`, solo si lo nombró una simulación válida en una lista de §9.3 desde el arranque,
/// su `simulacion.json` sigue siendo el de entonces y el fichero sigue teniendo esa huella.
pub fn dato(p: &Proyecto, id: &str) -> Result<DatoAbierto, Fallo> {
    if !talos_contrato::es_id_valido(id) {
        return Err(Fallo::NoExiste);
    }
    for d in p.datos_dados(id) {
        let Ok(carpeta) = p
            .carpeta
            .abrir_subcarpeta(&format!("{CARPETA}/{}", d.simulacion))
        else {
            continue;
        };
        let json_igual = carpeta
            .abrir_fichero("simulacion.json")
            .and_then(|mut j| p.huellas.de(&mut j))
            .is_ok_and(|h| h.sha256 == d.json_sha256);
        if !json_igual {
            continue;
        }
        let Ok(mut f) = carpeta.abrir_fichero(&d.fichero) else {
            continue;
        };
        let Ok(h) = p.huellas.de(&mut f) else {
            continue;
        };
        if h.sha256 == id && f.seek(SeekFrom::Start(0)).is_ok() {
            return Ok(DatoAbierto {
                fichero: f,
                bytes: h.bytes,
                tipo: if d.png {
                    "image/png"
                } else {
                    "application/octet-stream"
                },
            });
        }
    }
    Err(Fallo::NoExiste)
}

/// Para las pruebas de [`tramos`]: el texto de cada valor de primer nivel.
#[cfg(test)]
fn primer_nivel(b: &[u8]) -> Option<std::collections::HashMap<String, String>> {
    let t = tramos(b)?;
    let Hijos::Objeto(o) = &t.hijos else {
        return None;
    };
    Some(
        o.iter()
            .map(|(k, v)| (k.clone(), String::from_utf8_lossy(v.de(b)).into_owned()))
            .collect(),
    )
}

#[cfg(test)]
mod pruebas {
    use super::*;
    use crate::proyecto::LECTURA_MAX;
    use std::collections::BTreeMap;
    use std::path::PathBuf;

    /// Vértices y triángulos de la garra real (`garra_central_tensiones`).
    const NV: usize = 4280;
    const NT: usize = 8556;

    /// Un proyecto en una carpeta temporal (se borra al soltarse) con dos conjuntos: `pie`, con la pieza `garra`, y
    /// `otro`, con la pieza `muslo`, cada una con su STL.
    struct Banco {
        dir: PathBuf,
    }

    impl Drop for Banco {
        fn drop(&mut self) {
            let _ = std::fs::remove_dir_all(&self.dir);
        }
    }

    impl Banco {
        fn nuevo(nombre: &str) -> Banco {
            let dir = std::env::temp_dir()
                .join(format!("talos-ventana-sim-{nombre}-{}", std::process::id()));
            let _ = std::fs::remove_dir_all(&dir);
            let b = Banco { dir };
            for (c, pieza) in [("pie", "garra"), ("otro", "muslo")] {
                b.escribir(
                    &format!("piezas/{pieza}.stl"),
                    format!("solid {pieza}\nendsolid {pieza}\n").as_bytes(),
                );
                let v = json!({
                    "formato": "talos-conjunto/1", "nombre": format!("conjunto {c}"),
                    "piezas": [{ "id": pieza, "solido": format!("piezas/{pieza}.stl"),
                                 "colocacion": { "posicion_mm": [0.0, 0.0, 0.0] } }],
                    "componentes": [], "uniones": [], "juntas": [], "montaje": []
                });
                b.escribir(
                    &format!("{c}.json"),
                    serde_json::to_string_pretty(&v).unwrap().as_bytes(),
                );
            }
            b
        }

        fn escribir(&self, rel: &str, bytes: &[u8]) {
            let r = self.dir.join(rel);
            std::fs::create_dir_all(r.parent().unwrap()).unwrap();
            std::fs::write(&r, bytes).unwrap();
        }

        /// `a` como otro nombre (enlace duro) del fichero `de`.
        fn enlazar(&self, de: &str, a: &str) {
            let r = self.dir.join(a);
            std::fs::create_dir_all(r.parent().unwrap()).unwrap();
            std::fs::hard_link(self.dir.join(de), r).unwrap();
        }

        fn tamano(&self, rel: &str) -> u64 {
            std::fs::metadata(self.dir.join(rel)).unwrap().len()
        }

        fn proyecto(&self) -> Proyecto {
            Proyecto::new(Carpeta::abrir(&self.dir).unwrap(), None, Vec::new())
        }

        /// Una simulación con la forma de la garra real (4 280 vértices, 8 556 triángulos, von Mises y
        /// desplazamiento, cómo se enseña y un apoyo) en `simulaciones/<carpeta>/`, del conjunto `conjunto` y sobre
        /// su pieza, al día. Escribe sus datos y devuelve el texto de su `simulacion.json` (sin escribirlo): pasa de
        /// 64 KiB por sus `numeros` y el último lleva la nota «fin».
        fn garra(&self, carpeta: &str, id: &str, conjunto: &str) -> String {
            let pieza = if conjunto == "pie" { "garra" } else { "muslo" };
            let f32s = |n: usize| -> Vec<u8> {
                (0..n)
                    .flat_map(|i| (i as f32 * 0.125).to_le_bytes())
                    .collect()
            };
            let triangulos: Vec<u8> = (0..NT * 3)
                .flat_map(|i| ((i % NV) as u32).to_le_bytes())
                .collect();
            let empotrado: Vec<u8> = (0..NV).map(|i| u8::from(i % 7 == 0)).collect();
            for (nombre, bytes) in [
                ("vertices.f32", f32s(NV * 3)),
                ("triangulos.u32", triangulos),
                ("von_mises.f32", f32s(NV)),
                ("desplazamiento_xyz.f32", f32s(NV * 3)),
                ("empotrado.u8", empotrado),
            ] {
                self.escribir(&format!("simulaciones/{carpeta}/{nombre}"), &bytes);
            }
            let stl = std::fs::read(self.dir.join(format!("piezas/{pieza}.stl"))).unwrap();
            let mut numeros: Vec<Value> = (0..1000)
                .map(|i| json!({ "nombre": format!("tensión en el punto {i}"), "valor": f64::from(i) * 0.0125,
                                 "unidad": "MPa", "nota": "" }))
                .collect();
            numeros.push(json!({ "nombre": "von Mises máximo", "valor": 9.843, "unidad": "MPa", "nota": "fin" }));
            let v = json!({
                "formato": FORMATO_SIMULACION, "id": id, "tipo": "elementos_finitos",
                "titulo": "Tensiones en la garra central", "conjunto": conjunto, "pieza": pieza,
                "pieza_sha256": talos_contrato::sha256_hex(&stl), "generado": "2026-12-04T22:26:45+01:00",
                "programas": [{ "nombre": "scikit-fem", "version": "12.0.2", "licencia": "BSD-3-Clause" }],
                "supuestos": ["Material: PLA de ficha, macizo e isótropo, E = 3500 MPa (supuesto)"],
                "no_cubre": ["La pieza se calcula maciza e isótropa."],
                "comprobacion": { "texto": "Voladizo contra su fórmula", "error_pct": 0.2582499205282224 },
                "numeros": numeros,
                "malla": { "sistema": "pieza", "unidad": "mm", "n_vertices": NV, "n_triangulos": NT,
                           "vertices": "vertices.f32", "triangulos": "triangulos.u32" },
                "campos": [
                    { "id": "von_mises", "nombre": "Tensión de von Mises", "unidad": "MPa", "componentes": 1,
                      "fichero": "von_mises.f32", "min": 0.00975936558097601, "max": 9.843033790588379,
                      "tope_escala": 3.5 },
                    { "id": "desplazamiento", "nombre": "Desplazamiento", "unidad": "mm", "componentes": 3,
                      "fichero": "desplazamiento_xyz.f32", "min": 0.0, "max": 0.010531879961490631 }
                ],
                "presentacion": { "campo": "von_mises",
                                  "deformada": { "campo": "desplazamiento", "factor": 140, "contorno_sin_deformar": true },
                                  "vista": { "desde": [0, -1, 0], "arriba": [0, 0, 1] }, "aristas": false, "luces": true },
                "cargas": [{ "tipo": "fuerza", "punto": [97.5, 0.157, 7.0], "vector": [0.0, 0.0, 10.0], "unidad": "N" }],
                "apoyos": [{ "tipo": "empotrado", "vertices": "empotrado.u8", "texto": "raíz empotrada (supuesto)" }]
            });
            let texto = serde_json::to_string_pretty(&v).unwrap();
            assert!(texto.len() > 64 << 10, "{}", texto.len());
            texto
        }
    }

    /// Los ids de la lista y sus avisos por ruta: (código, texto).
    fn ver(r: &Respuesta) -> (Vec<String>, BTreeMap<String, (String, String)>) {
        let sims: Value = serde_json::from_slice(&r.crudos[0].1.bytes).unwrap();
        let ids = sims
            .as_array()
            .unwrap()
            .iter()
            .map(|s| s["id"].as_str().unwrap().to_string())
            .collect();
        let avisos = r.valor["avisos"]
            .as_array()
            .unwrap()
            .iter()
            .map(|a| {
                let t = |k: &str| a[k].as_str().unwrap().to_string();
                (t("ruta"), (t("codigo"), t("texto")))
            })
            .collect();
        (ids, avisos)
    }

    fn json_de(carpeta: &str) -> String {
        format!("simulaciones/{carpeta}/simulacion.json")
    }

    #[test]
    fn un_simulacion_json_que_nombran_muchas_carpetas_se_lee_una_vez_por_peticion_y_cada_carpeta_da_lo_suyo(
    ) {
        let b = Banco::nuevo("enlaces");
        // 64 carpetas con el mismo `simulacion.json` (enlaces duros) de otro conjunto.
        let texto = b.garra("z000", "z000", "otro");
        b.escribir(&json_de("z000"), texto.as_bytes());
        for i in 1..64 {
            b.enlazar(&json_de("z000"), &json_de(&format!("z{i:03}")));
        }
        // Dos carpetas con la misma simulación del conjunto pedido: su `id` es el nombre de una sola.
        let suya = b.garra("a", "a", "pie");
        b.escribir(&json_de("a"), suya.as_bytes());
        b.enlazar(&json_de("a"), &json_de("b"));
        // Dos con el mismo JSON roto.
        b.escribir(
            &json_de("rota1"),
            b"{ \"formato\": \"talos-simulacion/1\", ",
        );
        b.enlazar(&json_de("rota1"), &json_de("rota2"));
        let p = b.proyecto();
        let mut l = Lectura::default();
        let (ids, avisos) = ver(&lista_con(&p, &mut l, "pie").unwrap());
        assert_eq!(
            l.del_disco, 4,
            "el conjunto y cada `simulacion.json` una vez"
        );
        assert_eq!(ids, ["a"]);
        assert_eq!(
            avisos.keys().cloned().collect::<Vec<_>>(),
            [json_de("b"), json_de("rota1"), json_de("rota2")],
            "{avisos:#?}"
        );
        assert!(avisos[&json_de("b")].1.contains("folder"), "{avisos:#?}");
        for rota in ["rota1", "rota2"] {
            assert!(avisos[&json_de(rota)].1.contains("JSON"), "{avisos:#?}");
        }
        // En la lista de su conjunto sale la carpeta que se llama como su `id`; las otras 63 avisan, cada una.
        let mut l = Lectura::default();
        let (ids, avisos) = ver(&lista_con(&p, &mut l, "otro").unwrap());
        assert_eq!(l.del_disco, 4);
        assert_eq!(ids, ["z000"]);
        assert_eq!(avisos.len(), 63 + 2, "{avisos:#?}");
        for i in 1..64 {
            let (codigo, texto) = &avisos[&json_de(&format!("z{i:03}"))];
            assert_eq!(codigo, "simulacion_ilegible");
            assert!(texto.contains("folder"), "{texto}");
        }
    }

    #[test]
    fn de_una_simulacion_de_otro_conjunto_solo_se_mira_de_quien_es() {
        let b = Banco::nuevo("ligero");
        let texto = b.garra("garra", "garra", "pie");
        b.escribir(&json_de("garra"), texto.as_bytes());
        let p = b.proyecto();
        let mut l = Lectura::default();
        let (ids, avisos) = ver(&lista_con(&p, &mut l, "otro").unwrap());
        assert!(ids.is_empty() && avisos.is_empty(), "{avisos:#?}");
        assert_eq!(l.del_disco, 2);
        assert_eq!(l.montados, 0, "de otro conjunto no se monta su valor");
        assert_eq!(l.queda(), LECTURA_MAX - b.tamano("otro.json"), "ni cuenta");
        // En su conjunto, sí.
        let mut l = Lectura::default();
        let (ids, _) = ver(&lista_con(&p, &mut l, "pie").unwrap());
        assert_eq!(ids, ["garra"]);
        assert_eq!(l.montados, 1);
        assert_eq!(
            l.queda(),
            LECTURA_MAX - b.tamano("pie.json") - texto.len() as u64
        );
    }

    #[test]
    fn una_clave_repetida_lejos_del_principio_avisa_aunque_la_simulacion_sea_de_otro_conjunto() {
        let b = Banco::nuevo("repetida");
        let texto = b.garra("rep", "rep", "otro");
        let fin = "\"nota\": \"fin\"";
        assert!(texto.rfind(fin).unwrap() > 64 << 10);
        let texto = texto.replacen(fin, "\"nota\": \"fin\", \"nota\": \"otra\"", 1);
        b.escribir(&json_de("rep"), texto.as_bytes());
        let p = b.proyecto();
        for c in ["pie", "otro"] {
            let (ids, avisos) = ver(&lista_con(&p, &mut Lectura::default(), c).unwrap());
            assert!(ids.is_empty(), "{c}");
            let (codigo, texto) = &avisos[&json_de("rep")];
            assert_eq!(codigo, "simulacion_ilegible");
            assert!(texto.contains("repeats a key"), "{c}: {texto}");
        }
    }

    #[test]
    fn un_simulacion_json_del_conjunto_que_no_cabe_se_lee_una_vez_y_avisa_en_cada_carpeta_que_lo_nombra(
    ) {
        let b = Banco::nuevo("no-cabe");
        let texto = b.garra("a", "a", "pie");
        b.escribir(&json_de("a"), texto.as_bytes());
        for c in ["b", "c"] {
            b.enlazar(&json_de("a"), &json_de(c));
        }
        let p = b.proyecto();
        let mut l = Lectura::con_tope(b.tamano("pie.json") + texto.len() as u64 - 1);
        let (ids, avisos) = ver(&lista_con(&p, &mut l, "pie").unwrap());
        assert!(ids.is_empty());
        assert_eq!(l.del_disco, 2);
        assert_eq!(
            avisos.keys().cloned().collect::<Vec<_>>(),
            [json_de("a"), json_de("b"), json_de("c")]
        );
        for (codigo, _) in avisos.values() {
            assert_eq!(codigo, "demasiado_grande");
        }
    }

    #[test]
    fn lo_ligero_lee_como_json_lo_mismo_que_el_valor_y_solo_guarda_formato_y_conjunto_de_primer_nivel(
    ) {
        let hondo = |n: usize| format!("{}{}", "[".repeat(n), "]".repeat(n)).into_bytes();
        for texto in [
            &br#"{"formato":"talos-simulacion/1","a":[1,2.5,null,true,"x",-0.0,1e-05]}"#[..],
            b"{\"a\":1e400}",
            b"{\"a\":123456789012345678901234567890}",
            b"{\"a\":",
            b"{\"a\":1,}",
            b"[1] [2]",
            b"\"\\ud800\"",
            b"\"\xED\xA0\x80\"",
            b"\xEF\xBB\xBF{}",
            b"{\"a\":NaN}",
            &hondo(128),
            &hondo(129),
            br#"{"a":1,"a":2,"#,
        ] {
            assert_eq!(
                ligero(texto).is_some(),
                serde_json::from_slice::<Value>(texto).is_ok(),
                "{}",
                String::from_utf8_lossy(texto)
            );
        }
        let g = ligero(
            br#"{"x":{"conjunto":"no","formato":"no"},"formato":"talos-simulacion/1","l":[{"conjunto":"no"}],"conjunto":"pie"}"#,
        )
        .unwrap();
        assert_eq!(g.formato.as_deref(), Some(FORMATO_SIMULACION));
        assert_eq!(g.conjunto.as_deref(), Some("pie"));
        assert!(!g.repite);
        let g = ligero(br#"{"formato":1,"conjunto":["pie"]}"#).unwrap();
        assert!(g.formato.is_none() && g.conjunto.is_none());
        assert!(ligero(br#"[{"a":1},{"a":2}]"#).unwrap().conjunto.is_none());
        for repetida in [
            &br#"{"a":1,"a":2}"#[..],
            br#"{"l":[{"b":{"c":1,"\u0063":2}}]}"#,
        ] {
            assert!(
                ligero(repetida).unwrap().repite,
                "{}",
                String::from_utf8_lossy(repetida)
            );
        }
        assert!(
            !ligero(br#"[{"a":1},{"a":2},{"b":{"a":3}}]"#)
                .unwrap()
                .repite
        );
    }

    #[test]
    fn un_id_de_simulacion_son_minusculas_cifras_guion_y_guion_bajo_hasta_64() {
        for bueno in ["garra_central_tensiones", "a", "x-1", &"a".repeat(64)] {
            assert!(es_id_de_simulacion(bueno), "{bueno}");
        }
        for malo in ["", "Garra", "a.b", "a/b", "..", "ñ", "a b", &"a".repeat(65)] {
            assert!(!es_id_de_simulacion(malo), "{malo}");
        }
    }

    #[test]
    fn un_fichero_de_una_simulacion_es_un_nombre_de_su_carpeta() {
        for bueno in ["vertices.f32", "a", "von_mises.f32", ".oculto"] {
            assert!(es_nombre_de_fichero(bueno), "{bueno}");
        }
        for malo in ["", ".", "..", "a/b", "../a", "a..b", "a\\b", "a\0b", "/a"] {
            assert!(!es_nombre_de_fichero(malo), "{malo:?}");
        }
    }

    #[test]
    fn los_tramos_dan_los_bytes_de_cada_valor_tal_cual() {
        let b = br#" { "a" : 1e-05 , "b\"c":[1, {"x":"}]"}], "d": -0.0,"e":"\\","f":{} } "#;
        let m = primer_nivel(b).unwrap();
        assert_eq!(m["a"], "1e-05");
        assert_eq!(m["b\"c"], r#"[1, {"x":"}]"}]"#);
        assert_eq!(m["d"], "-0.0");
        assert_eq!(m["e"], r#""\\""#);
        assert_eq!(m["f"], "{}");
    }

    #[test]
    fn un_objeto_con_una_clave_repetida_no_da_tramos() {
        assert!(tramos(br#"{"a":1,"b":{"c":1,"c":2}}"#).is_none());
        assert!(
            tramos(br#"{"a":1,"a":2}"#).is_none(),
            "la misma clave escrita de otra forma"
        );
        assert!(tramos(br#"[{"a":1},{"a":2}]"#).is_some());
    }

    #[test]
    fn los_numeros_en_llano_llevan_comas_de_millar() {
        assert_eq!(en_llano(4_000_000), "4,000,000");
        assert_eq!(en_llano(51_360), "51,360");
        assert_eq!(en_llano(12), "12");
    }
}
