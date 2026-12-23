//! Los recibos del proyecto (§4.4, §4.5): todos los `*.json` de `<proyecto>/recibos/` (con subcarpetas) cuyo
//! `formato` es `talos-recibo/1`, casados con un conjunto **por sus entradas** (no por su nombre ni su carpeta), con
//! la huella de hoy de cada entrada, el cotejo con el estado y lo que le falta a la cadena del conjunto.

use std::cmp::Reverse;
use std::collections::{BTreeSet, HashMap};
use std::fmt;
use std::sync::Arc;

use serde::de::{DeserializeSeed, Deserializer, IgnoredAny, MapAccess, SeqAccess, Visitor};
use serde_json::{json, Map, Value};

use crate::carpeta::Carpeta;
use crate::cotejo::Cotejo;
use crate::proyecto::{
    registrar, DePaso, Fallo, Lectura, Leido, NoSeLee, Proyecto, Reserva, Respuesta,
};

pub const FORMATO_RECIBO: &str = "talos-recibo/1";
pub const FORMATO_RECIBOS: &str = "talos-ventana-recibos/1";
pub const FORMATO_RECIBO_VENTANA: &str = "talos-ventana-recibo/1";
/// Carpetas de `recibos/` que se bajan como mucho (de hondo) y ficheros que se miran como mucho.
const HONDURA_MAX: usize = 16;
const FICHEROS_MAX: usize = 10_000;
/// La cadena de un conjunto (§4.4, `faltan`): por pieza y por conjunto.
pub const CADENA_PIEZA: [&str; 2] = ["se_imprime", "medir"];
pub const CADENA_CONJUNTO: [&str; 3] = ["encaja", "simula", "aguanta"];

/// Un recibo de `recibos/` del conjunto pedido.
pub struct ReciboDelProyecto {
    /// Relativa al proyecto (`recibos/pata_colgando/encaja.json`).
    pub ruta: String,
    /// Huella del fichero: es su identificador para la página.
    pub id: String,
    /// Su valor sin el contenido de `datos` (ver [`valor_ligero`]). Si no cupo en el tope de la petición (`leido`
    /// falso), solo `orden`, `contexto.generado` y las entradas con las que casa con el conjunto.
    pub valor: Value,
    /// Con qué partes del conjunto casa (§4.4).
    pub sobres: Vec<Sobre>,
    /// Su cotejo con el estado, hecho al cargarlo.
    pub cotejo: Cotejo,
    /// `false` si no cupo en el tope de la petición (§8.12): su cotejo es `no_cabe` y no se sabe si está al día.
    pub leido: bool,
}

impl ReciboDelProyecto {
    pub fn orden(&self) -> Option<&str> {
        self.valor.get("orden").and_then(Value::as_str)
    }

    pub fn entradas(&self) -> &[Value] {
        self.valor
            .get("entradas")
            .and_then(Value::as_array)
            .map_or(&[], Vec::as_slice)
    }

    pub fn generado_ms(&self) -> i64 {
        self.valor
            .get("contexto")
            .and_then(|c| c.get("generado"))
            .and_then(Value::as_str)
            .and_then(crate::tiempo::milisegundos)
            .unwrap_or(i64::MIN)
    }

    /// `true` si alguna entrada tiene ese papel y esa ruta (texto exacto).
    pub fn tiene_entrada(&self, papeles: &[&str], ruta: &str) -> bool {
        self.entradas().iter().any(|e| {
            e.get("papel")
                .and_then(Value::as_str)
                .is_some_and(|p| papeles.contains(&p))
                && e.get("ruta").and_then(Value::as_str) == Some(ruta)
        })
    }
}

/// Lo único de `datos` que se guarda de un recibo: la malla (§4.3) y, para las etapas (D-120, D-121), las cargas que
/// publicó `simula` y lo que cambió quien pidió `se_imprime`.
const DE_DATOS: [&str; 4] = [
    "malla",
    "cargas",
    "laminado.cambios",
    "puerta.reglas_cambiadas",
];

/// El recibo sin el contenido de `datos` (puede ser enorme): `datos` queda como un objeto con los campos de
/// [`DE_DATOS`] que lleve, `{}` si es un objeto sin ninguno y `null` si no es un objeto. Lo demás, como lo leería
/// [`Value`]. `Ilegible` si no es JSON.
pub fn valor_ligero(bytes: &[u8]) -> Result<Value, NoSeLee> {
    let mut d = serde_json::Deserializer::from_slice(bytes);
    Ligero::Recibo
        .deserialize(&mut d)
        .and_then(|v| d.end().map(|()| v))
        .map_err(|e| NoSeLee::Ilegible(format!("not JSON: {e}")))
}

/// Lo que se está leyendo en [`valor_ligero`]: el recibo (se guarda todo salvo `datos`), su `datos`, o un objeto de
/// `datos` del que solo se guarda algún campo.
#[derive(Clone, Copy)]
enum Ligero {
    Recibo,
    Datos,
    De(&'static str),
}

/// Qué se hace con un campo al leer.
enum Campo {
    Guardar,
    Mirar(Ligero),
    Saltar,
}

impl Ligero {
    fn hoja(self, v: Value) -> Value {
        match self {
            Ligero::Recibo => v,
            _ => Value::Null,
        }
    }

    fn campo(self, k: &str) -> Campo {
        match self {
            Ligero::Recibo if k == "datos" => Campo::Mirar(Ligero::Datos),
            Ligero::Recibo => Campo::Guardar,
            Ligero::Datos if DE_DATOS.contains(&k) => Campo::Guardar,
            Ligero::Datos => DE_DATOS
                .iter()
                .filter_map(|r| Some(r.split_once('.')?.0))
                .find(|padre| *padre == k)
                .map_or(Campo::Saltar, |padre| Campo::Mirar(Ligero::De(padre))),
            Ligero::De(padre) => {
                match DE_DATOS
                    .iter()
                    .any(|r| r.split_once('.') == Some((padre, k)))
                {
                    true => Campo::Guardar,
                    false => Campo::Saltar,
                }
            }
        }
    }
}

impl<'de> DeserializeSeed<'de> for Ligero {
    type Value = Value;
    fn deserialize<D: Deserializer<'de>>(self, d: D) -> Result<Value, D::Error> {
        d.deserialize_any(self)
    }
}

impl<'de> Visitor<'de> for Ligero {
    type Value = Value;

    fn expecting(&self, f: &mut fmt::Formatter) -> fmt::Result {
        f.write_str("a JSON value")
    }
    fn visit_bool<E>(self, b: bool) -> Result<Value, E> {
        Ok(self.hoja(Value::Bool(b)))
    }
    fn visit_i64<E>(self, n: i64) -> Result<Value, E> {
        Ok(self.hoja(Value::from(n)))
    }
    fn visit_u64<E>(self, n: u64) -> Result<Value, E> {
        Ok(self.hoja(Value::from(n)))
    }
    fn visit_f64<E>(self, n: f64) -> Result<Value, E> {
        Ok(self.hoja(serde_json::Number::from_f64(n).map_or(Value::Null, Value::Number)))
    }
    fn visit_str<E>(self, s: &str) -> Result<Value, E> {
        Ok(self.hoja(Value::String(s.to_string())))
    }
    fn visit_string<E>(self, s: String) -> Result<Value, E> {
        Ok(self.hoja(Value::String(s)))
    }
    fn visit_unit<E>(self) -> Result<Value, E> {
        Ok(Value::Null)
    }
    fn visit_seq<A: SeqAccess<'de>>(self, mut s: A) -> Result<Value, A::Error> {
        match self {
            Ligero::Recibo => {
                let mut v = Vec::new();
                while let Some(x) = s.next_element::<Value>()? {
                    v.push(x);
                }
                Ok(Value::Array(v))
            }
            _ => {
                while s.next_element::<IgnoredAny>()?.is_some() {}
                Ok(Value::Null)
            }
        }
    }
    fn visit_map<A: MapAccess<'de>>(self, mut m: A) -> Result<Value, A::Error> {
        let mut o = Map::new();
        while let Some(k) = m.next_key::<String>()? {
            match self.campo(&k) {
                Campo::Guardar => {
                    let v = m.next_value::<Value>()?;
                    o.insert(k, v);
                }
                Campo::Mirar(dentro) => {
                    let v = m.next_value_seed(dentro)?;
                    // De un objeto de `datos` sin nada suyo no se guarda ni el nombre.
                    if matches!(self, Ligero::Recibo)
                        || v.as_object().is_some_and(|v| !v.is_empty())
                    {
                        o.insert(k, v);
                    }
                }
                Campo::Saltar => {
                    m.next_value::<IgnoredAny>()?;
                }
            }
        }
        Ok(Value::Object(o))
    }
}

/// Bytes como mucho de `orden` y de `contexto.generado` que se guardan de un recibo que no cabe en el tope (§8.12): lo
/// justo para saber de qué prueba es y de cuándo.
const RESUMEN_TEXTO_MAX: usize = 64;

/// Un recibo del conjunto visto en la primera pasada de [`cargar`].
struct Candidato {
    ruta: String,
    clave: (u64, u64),
    id: String,
    tam: u64,
    generado_ms: i64,
    /// Lo que se sabe de él si no cabe ([`resumen`]).
    resumen: Value,
    sobres: Vec<Sobre>,
    /// Sus bytes y su valor siguen guardados: de momento caben en lo que le queda a la petición.
    guardado: bool,
}

/// Bytes y valor de un recibo del conjunto guardados en la primera pasada, y cuántos candidatos los usan (un fichero
/// con varios nombres es un candidato por nombre).
struct Guardado {
    leido: Arc<Leido>,
    valor: Value,
    usos: usize,
    /// Lo que tomó de la bolsa del servidor (§8.12): vuelve si se suelta.
    reserva: Option<Reserva>,
}

/// El orden en que se gasta el tope (§8.12): de más nuevo a más viejo; a igualdad, por ruta (los candidatos se ven
/// por ruta, así que por su número).
type Edad = (Reverse<i64>, usize);

fn aviso_no_cabe(ruta: &str, texto: String) -> Value {
    registrar(&format!(
        "{ruta}: does not fit in what this request has left"
    ));
    json!({ "codigo": "demasiado_grande", "ruta": ruta, "texto": texto })
}

/// Lo que se guarda de un recibo que no cabe: `orden` y `contexto.generado` (si son textos cortos) y las entradas
/// con las que casa con el conjunto (papel, ruta y huella), para saber qué pruebas podría tapar.
fn resumen(r: &ReciboDelProyecto, c: &Cadena<'_>) -> Value {
    let corto = |v: Option<&Value>| {
        v.and_then(Value::as_str)
            .filter(|t| t.len() <= RESUMEN_TEXTO_MAX)
            .map_or(Value::Null, |t| json!(t))
    };
    let entradas: Vec<Value> = r
        .entradas()
        .iter()
        .filter(|e| {
            let ruta = e.get("ruta").and_then(Value::as_str);
            match e.get("papel").and_then(Value::as_str) {
                Some("conjunto") => ruta == Some(c.ruta),
                Some("solido" | "pieza") => c.piezas.iter().any(|(_, s)| s.is_some() && *s == ruta),
                _ => false,
            }
        })
        .map(|e| {
            let sha = e
                .get("sha256")
                .and_then(Value::as_str)
                .filter(|s| talos_contrato::es_id_valido(s));
            json!({ "papel": e.get("papel"), "ruta": e.get("ruta"), "sha256": sha })
        })
        .collect();
    json!({
        "orden": corto(r.valor.get("orden")),
        "contexto": { "generado": corto(r.valor.pointer("/contexto/generado")) },
        "entradas": entradas,
    })
}

/// Los recibos de `<proyecto>/recibos/` del conjunto de la cadena `c` (y, con `solo`, solo los de esa orden), con su
/// cotejo hecho. Sin carpeta `recibos/`, ninguno.
///
/// El tope de la petición se gasta así (§8.12): todos los ficheros se leen de paso, uno a uno, y los que no son del
/// conjunto se sueltan sin contar; de los del conjunto se cuentan sus bytes y los de su copia publicada **de más nuevo
/// a más viejo**, hasta el primero que no cabe. Ese y todos los más viejos salen sin leer, con cotejo `no_cabe` y un
/// aviso `demasiado_grande` en `avisos`. Lo que no se puede leer o no es un recibo se salta (y va al registro). Un
/// mismo fichero con varios nombres (enlaces duros) se lee y se analiza una vez.
pub fn cargar(
    p: &Proyecto,
    l: &mut Lectura,
    c: &Cadena<'_>,
    solo: Option<&str>,
    avisos: &mut Vec<Value>,
) -> Result<Vec<ReciboDelProyecto>, Fallo> {
    p.comprobar_viva()?;
    let raiz = match p.carpeta.abrir_subcarpeta("recibos") {
        Ok(c) => c,
        Err(e) => {
            if e.kind() != std::io::ErrorKind::NotFound {
                registrar(&format!("recibos/ cannot be opened: {e}"));
            }
            return Ok(Vec::new());
        }
    };
    let mut ficheros = Vec::new();
    recorrer(&raiz, "recibos", 0, &mut ficheros);
    ficheros.sort();
    // Primera pasada: de cada fichero, si es un recibo del conjunto. De los del conjunto se guardan bytes y valor
    // mientras quepan en lo que le queda a la petición; si no caben, se sueltan los más viejos (y ya no se guarda
    // ninguno más viejo que el último soltado: lo guardado es siempre lo más nuevo).
    let presupuesto = l.queda();
    let mut candidatos: Vec<Candidato> = Vec::new();
    let mut guardados: HashMap<(u64, u64), Guardado> = HashMap::new();
    let mut por_edad: BTreeSet<Edad> = BTreeSet::new();
    let mut corte: Option<Edad> = None;
    let mut total = 0u64;
    // Ficheros ya mirados: el candidato que dieron, o `None` si no eran del conjunto.
    let mut mirados: HashMap<(u64, u64), Option<usize>> = HashMap::new();
    for ruta in ficheros {
        let i = candidatos.len();
        let (cand, cuerpo) = match l.de_paso(&p.carpeta, &ruta, |k| mirados.contains_key(k)) {
            Ok(DePaso::Ya(clave)) => {
                let Some(primero) = mirados[&clave] else {
                    continue;
                };
                let o = &candidatos[primero];
                let cand = Candidato {
                    ruta,
                    clave,
                    id: o.id.clone(),
                    tam: o.tam,
                    generado_ms: o.generado_ms,
                    resumen: o.resumen.clone(),
                    sobres: o.sobres.clone(),
                    guardado: false,
                };
                (cand, None)
            }
            Ok(DePaso::Leido(j, reserva)) => {
                let valor = match valor_ligero(&j.bytes) {
                    Ok(v) => v,
                    Err(e) => {
                        registrar(&format!("{ruta}: cannot be read ({e:?}), skipped"));
                        mirados.insert(j.clave, None);
                        continue;
                    }
                };
                if valor.get("formato").and_then(Value::as_str) != Some(FORMATO_RECIBO) {
                    p.registrar_una_vez(&format!("{ruta}: not a receipt (format), skipped"));
                    mirados.insert(j.clave, None);
                    continue;
                }
                let mut r = ReciboDelProyecto {
                    ruta,
                    id: j.sha256.clone(),
                    valor,
                    sobres: Vec::new(),
                    cotejo: Cotejo::NoCabe,
                    leido: true,
                };
                r.sobres = sobre(&r, c);
                if r.sobres.is_empty() || solo.is_some_and(|o| r.orden() != Some(o)) {
                    mirados.insert(j.clave, None);
                    continue;
                }
                mirados.insert(j.clave, Some(i));
                let (generado_ms, resumen) = (r.generado_ms(), resumen(&r, c));
                let cand = Candidato {
                    clave: j.clave,
                    id: r.id,
                    tam: j.bytes.len() as u64,
                    generado_ms,
                    resumen,
                    sobres: r.sobres,
                    ruta: r.ruta,
                    guardado: false,
                };
                (cand, Some((j, r.valor, reserva)))
            }
            Err(e) => {
                registrar(&format!("{ruta}: cannot be read ({e:?}), skipped"));
                continue;
            }
        };
        let edad: Edad = (Reverse(cand.generado_ms), i);
        let clave = cand.clave;
        let tam = cand.tam;
        candidatos.push(cand);
        if corte.is_some_and(|c| edad > c) {
            continue;
        }
        if let Some((leido, valor, reserva)) = cuerpo {
            guardados.insert(
                clave,
                Guardado {
                    leido,
                    valor,
                    usos: 0,
                    reserva: Some(reserva),
                },
            );
        }
        let Some(g) = guardados.get_mut(&clave) else {
            continue; // otro nombre de un fichero ya soltado
        };
        g.usos += 1;
        candidatos[i].guardado = true;
        total += tam;
        por_edad.insert(edad);
        while total > presupuesto {
            let Some(viejo) = por_edad.pop_last() else {
                break;
            };
            let cv = &mut candidatos[viejo.1];
            cv.guardado = false;
            total -= cv.tam;
            if let Some(g) = guardados.get_mut(&cv.clave) {
                g.usos -= 1;
                if g.usos == 0 {
                    guardados.remove(&cv.clave);
                }
            }
            corte = Some(viejo);
        }
    }
    // Segunda pasada, de más nuevo a más viejo: cada recibo guardado se cuenta para el tope y se coteja (su copia
    // publicada también cuenta). Desde el primero que no cabe, ninguno más.
    let mut orden: Vec<usize> = (0..candidatos.len()).collect();
    orden.sort_by_key(|&i| (Reverse(candidatos[i].generado_ms), i));
    let mut lleno = false;
    let mut recibos = Vec::with_capacity(candidatos.len());
    for i in orden {
        let cand = &candidatos[i];
        let adoptado = if lleno || !cand.guardado {
            None
        } else {
            let g = guardados
                .get_mut(&cand.clave)
                .expect("a stored candidate has its bytes");
            g.usos -= 1;
            // La reserva pasa a la petición con el primer uso (los demás nombres del mismo fichero no leen más).
            let reserva = g.reserva.take();
            let (leido, valor) = if g.usos == 0 {
                let g = guardados
                    .remove(&cand.clave)
                    .expect("a stored candidate has its bytes");
                (g.leido, g.valor)
            } else {
                (g.leido.clone(), g.valor.clone())
            };
            l.adoptar(&leido, reserva.unwrap_or_else(|| l.reserva_vacia()))
                .ok()
                .map(|j| (j, valor))
        };
        let Some((leido, valor)) = adoptado else {
            lleno = true;
            avisos.push(aviso_no_cabe(
                &cand.ruta,
                format!(
                    "This receipt was not read: with it, this request would go over {} MiB read. It comes out with \
                     cotejo `no_cabe`, and whatever it might cover stays in `faltan`.",
                    crate::proyecto::LECTURA_MAX >> 20
                ),
            ));
            recibos.push(ReciboDelProyecto {
                ruta: cand.ruta.clone(),
                id: cand.id.clone(),
                valor: cand.resumen.clone(),
                sobres: cand.sobres.clone(),
                cotejo: Cotejo::NoCabe,
                leido: false,
            });
            continue;
        };
        let mut r = ReciboDelProyecto {
            ruta: cand.ruta.clone(),
            id: cand.id.clone(),
            valor,
            sobres: cand.sobres.clone(),
            cotejo: Cotejo::NoCabe,
            leido: true,
        };
        r.cotejo = cotejo(p, l, &r, &leido);
        if r.cotejo == Cotejo::NoCabe {
            lleno = true;
            avisos.push(aviso_no_cabe(
                &r.ruta,
                format!(
                    "The published copy of this receipt was not read: with it, this request would go over {} MiB \
                     read. It comes out with cotejo `no_cabe`, and whatever it might cover stays in `faltan`.",
                    crate::proyecto::LECTURA_MAX >> 20
                ),
            ));
        }
        recibos.push(r);
    }
    Ok(recibos)
}

/// Los `*.json` bajo `c` (rutas relativas al proyecto). Las carpetas que son enlaces no se siguen.
fn recorrer(c: &Carpeta, rel: &str, hondura: usize, ficheros: &mut Vec<String>) {
    if hondura > HONDURA_MAX {
        registrar(&format!(
            "{rel}: more than {HONDURA_MAX} folders deep, not going any further down"
        ));
        return;
    }
    let entradas = match c.listar() {
        Ok(e) => e,
        Err(e) => {
            registrar(&format!("{rel}: cannot be listed ({e})"));
            return;
        }
    };
    for e in entradas {
        if ficheros.len() >= FICHEROS_MAX {
            registrar(&format!(
                "recibos/: more than {FICHEROS_MAX} files, no more are looked at"
            ));
            return;
        }
        let Some(nombre) = e.nombre.to_str() else {
            registrar(&format!(
                "{rel}/{}: the name is not UTF-8, skipped",
                e.nombre.to_string_lossy()
            ));
            continue;
        };
        let ruta = format!("{rel}/{nombre}");
        if e.tipo.is_dir() {
            match c.abrir_subcarpeta(nombre) {
                Ok(sub) => recorrer(&sub, &ruta, hondura + 1, ficheros),
                Err(err) => registrar(&format!("{ruta}: cannot be opened ({err})")),
            }
        } else if nombre.ends_with(".json") {
            ficheros.push(ruta);
        }
    }
}

/// §4.4: `publicado` si el `recibo.json` de su trabajo en el estado tiene el mismo contenido que `bytes` (el fichero
/// del recibo `r`). La carpeta del trabajo es siempre `<estado>/trabajos/<id_trabajo>/` con `id_trabajo` de 64
/// hexadecimales (`contexto.ruta_detalle` no se usa para nada). Lo leído cuenta para el tope de la petición: si no
/// cabe, `no_cabe` (§8.12).
pub fn cotejo(p: &Proyecto, l: &mut Lectura, r: &ReciboDelProyecto, bytes: &Leido) -> Cotejo {
    if p.estado.is_none() {
        return Cotejo::SinEstado;
    }
    let Some(id) = r
        .valor
        .get("id_trabajo")
        .and_then(Value::as_str)
        .filter(|id| talos_contrato::es_id_valido(id))
    else {
        registrar(&format!(
            "{}: id_trabajo is not 64 hexadecimal digits: not looked up in the state",
            r.ruta
        ));
        return Cotejo::SinTrabajo;
    };
    let trabajo = match p.carpeta_de_trabajo(id) {
        Ok(t) => t,
        Err(e) => return sin_trabajo_o_distinto(&r.ruta, &e),
    };
    match l.leer(&trabajo, "recibo.json") {
        Ok(publicado) => {
            // La forma única solo hace falta si los bytes no son los mismos, y se calcula una vez por fichero (M3).
            let canon = |j: &Leido| match l.firma(j.clave) {
                Some(f) => p.huellas.canon(j.clave, f, &j.sha256, &j.bytes),
                None => crate::cotejo::canonico(&j.bytes),
            };
            let igual = publicado.sha256 == bytes.sha256
                || matches!((canon(&publicado), canon(bytes)), (Some(a), Some(b)) if a == b);
            if igual {
                Cotejo::Publicado
            } else {
                Cotejo::Distinto
            }
        }
        Err(NoSeLee::NoExiste) => Cotejo::SinTrabajo,
        Err(NoSeLee::DemasiadoGrande) => Cotejo::NoCabe,
        Err(e) => {
            registrar(&format!(
                "{}: the published receipt cannot be read ({e:?})",
                r.ruta
            ));
            Cotejo::Distinto
        }
    }
}

fn sin_trabajo_o_distinto(ruta: &str, e: &std::io::Error) -> Cotejo {
    match e.kind() {
        std::io::ErrorKind::NotFound | std::io::ErrorKind::NotADirectory => Cotejo::SinTrabajo,
        _ => {
            // Existe algo, pero no se lee (un enlace que sale del estado, una carpeta, sin permiso): no es el publicado.
            registrar(&format!(
                "{ruta}: the job of its receipt is in the state but cannot be read ({e})"
            ));
            Cotejo::Distinto
        }
    }
}

/// Las entradas del recibo con la huella de hoy (`sha256_hoy`, `al_dia`) y si están todas al día.
pub fn entradas_hoy(
    p: &Proyecto,
    r: &ReciboDelProyecto,
    memoria: &mut HashMap<String, Option<String>>,
) -> (Vec<Value>, bool) {
    let mut todas = true;
    let mut filas = Vec::new();
    for e in r.entradas() {
        let ruta = e.get("ruta").and_then(Value::as_str);
        let del_recibo = e.get("sha256").and_then(Value::as_str);
        let hoy = match ruta {
            Some(ruta) => memoria
                .entry(ruta.to_string())
                .or_insert_with(|| p.huella_hoy(ruta).map(|h| h.sha256))
                .clone(),
            None => None,
        };
        let al_dia = hoy.is_some() && hoy.as_deref() == del_recibo;
        todas &= al_dia;
        filas.push(json!({
            "papel": e.get("papel").cloned().unwrap_or(Value::Null),
            "ruta": e.get("ruta").cloned().unwrap_or(Value::Null),
            "sha256_recibo": e.get("sha256").cloned().unwrap_or(Value::Null),
            "sha256_hoy": hoy,
            "al_dia": al_dia,
        }));
    }
    (filas, todas)
}

/// Sobre qué es un recibo dentro de un conjunto.
#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Hash)]
pub enum Sobre {
    Conjunto,
    /// La pieza `i` del conjunto (en su orden).
    Pieza(usize),
}

/// Lo que hace falta de un conjunto para casar recibos: su ruta y, por pieza, su id y su sólido.
pub struct Cadena<'a> {
    pub ruta: &'a str,
    pub piezas: Vec<(Option<&'a str>, Option<&'a str>)>,
}

/// Con qué partes del conjunto casa un recibo (§4.4): por una entrada `conjunto` con su ruta; si no tiene ninguna
/// entrada `conjunto`, por una `solido` o `pieza` con el sólido de una pieza (una vez por pieza).
pub fn sobre(r: &ReciboDelProyecto, c: &Cadena<'_>) -> Vec<Sobre> {
    let es_de_conjunto = r
        .entradas()
        .iter()
        .any(|e| e.get("papel").and_then(Value::as_str) == Some("conjunto"));
    if es_de_conjunto {
        return if r.tiene_entrada(&["conjunto"], c.ruta) {
            vec![Sobre::Conjunto]
        } else {
            vec![]
        };
    }
    c.piezas
        .iter()
        .enumerate()
        .filter(|(_, (id, solido))| {
            id.is_some() && solido.is_some_and(|s| r.tiene_entrada(&["solido", "pieza"], s))
        })
        .map(|(i, _)| Sobre::Pieza(i))
        .collect()
}

/// Puesto de una orden en la lista: `se_imprime, medir, encaja, simula, aguanta, <resto alfabético>`.
fn puesto(orden: Option<&str>) -> (usize, String) {
    let fijo = ["se_imprime", "medir", "encaja", "simula", "aguanta"];
    match orden {
        Some(o) => match fijo.iter().position(|f| *f == o) {
            Some(i) => (i, String::new()),
            None => (fijo.len(), o.to_string()),
        },
        None => (fijo.len() + 1, String::new()),
    }
}

fn valor_sobre(s: Sobre, c: &Cadena<'_>) -> Value {
    match s {
        Sobre::Conjunto => json!({ "tipo": "conjunto" }),
        Sobre::Pieza(i) => json!({ "tipo": "pieza", "pieza": c.piezas.get(i).and_then(|p| p.0) }),
    }
}

/// La fila de §4.4 de un recibo, sin `sobre` (va aparte: un recibo puede dar varias filas). De uno que no cupo en el
/// tope no se sabe si está al día: sin entradas y `al_dia` falso.
pub fn fila(
    p: &Proyecto,
    r: &ReciboDelProyecto,
    memoria: &mut HashMap<String, Option<String>>,
    cotejo_hecho: Cotejo,
) -> (Map<String, Value>, bool) {
    let (entradas, al_dia) = if r.leido {
        entradas_hoy(p, r, memoria)
    } else {
        (Vec::new(), false)
    };
    let v = &r.valor;
    let campo = |k: &str| v.get(k).cloned().unwrap_or(Value::Null);
    let contexto = |k: &str| {
        v.get("contexto")
            .and_then(|c| c.get(k))
            .cloned()
            .unwrap_or(Value::Null)
    };
    let mut fila = Map::new();
    fila.insert("id".into(), json!(r.id));
    fila.insert("ruta".into(), json!(r.ruta));
    fila.insert("orden".into(), campo("orden"));
    fila.insert("version_orden".into(), campo("version_orden"));
    fila.insert(
        "version_hoy".into(),
        json!(r.orden().and_then(|o| p.version_hoy(o))),
    );
    for k in ["veredicto", "codigo", "mensaje", "completo"] {
        fila.insert(k.into(), campo(k));
    }
    fila.insert("generado".into(), contexto("generado"));
    fila.insert("segundos".into(), contexto("segundos"));
    fila.insert("id_trabajo".into(), campo("id_trabajo"));
    fila.insert("entradas".into(), Value::Array(entradas));
    fila.insert("al_dia".into(), json!(al_dia));
    fila.insert("cotejo".into(), json!(cotejo_hecho.texto()));
    fila.insert(
        "no_cubre".into(),
        v.get("alcance")
            .and_then(|a| a.get("no_cubre"))
            .cloned()
            .unwrap_or(Value::Null),
    );
    (fila, al_dia)
}

/// Una fila de la lista, con lo que hace falta para ordenarla y para `faltan`.
struct FilaOrdenable {
    puesto: (usize, String),
    sobre: Sobre,
    generado_ms: i64,
    ruta: String,
    orden: Option<String>,
    /// Al día y con cotejo `publicado`: tapa su hueco de la cadena (§8.4).
    cubre: bool,
    /// No cupo en el tope (§8.12): no tapa nada, ni deja que lo tape uno más viejo.
    no_cabe: bool,
    valor: Map<String, Value>,
}

impl FilaOrdenable {
    fn clave(&self) -> ((usize, &str), Sobre, Reverse<i64>, &str) {
        (
            (self.puesto.0, self.puesto.1.as_str()),
            self.sobre,
            Reverse(self.generado_ms),
            self.ruta.as_str(),
        )
    }
}

/// De una prueba y parte: el `generado` del recibo más reciente que la tapa y el del más reciente que no cupo.
type Recientes = (Option<i64>, Option<i64>);

/// §4.4 para el conjunto de la cadena `c`, con sus recibos ya cargados y cotejados ([`cargar`]) y los avisos de la
/// carga, que solo salen si hay alguno.
pub fn lista(
    p: &Proyecto,
    id_conjunto: &str,
    c: &Cadena<'_>,
    recibos: &[ReciboDelProyecto],
    avisos: Vec<Value>,
) -> Value {
    let mut memoria = HashMap::new();
    let mut filas: Vec<FilaOrdenable> = Vec::new();
    for r in recibos {
        let (base, al_dia) = fila(p, r, &mut memoria, r.cotejo);
        p.dar_recibo(&r.id, &r.ruta);
        for &s in &r.sobres {
            let mut valor = base.clone();
            valor.insert("sobre".into(), valor_sobre(s, c));
            filas.push(FilaOrdenable {
                puesto: puesto(r.orden()),
                sobre: s,
                generado_ms: r.generado_ms(),
                ruta: r.ruta.clone(),
                orden: r.orden().map(str::to_string),
                cubre: al_dia && r.cotejo == Cotejo::Publicado,
                no_cabe: r.cotejo == Cotejo::NoCabe,
                valor,
            });
        }
    }
    filas.sort_by(|a, b| a.clave().cmp(&b.clave()));
    // Por prueba y parte, el más reciente que la tapa y el más reciente que no cupo (una vez: antes se recorrían todas
    // las filas por cada hueco, cuadrático con muchas piezas). Tapa solo si no hay uno igual de reciente o más que no
    // se ha podido leer (§8.12): ese podría decir otra cosa.
    let mut mas_reciente: HashMap<(&str, Sobre), Recientes> = HashMap::new();
    for f in &filas {
        let Some(orden) = f.orden.as_deref() else {
            continue;
        };
        let e = mas_reciente.entry((orden, f.sobre)).or_default();
        if f.cubre {
            e.0 = e.0.max(Some(f.generado_ms));
        }
        if f.no_cabe {
            e.1 = e.1.max(Some(f.generado_ms));
        }
    }
    let hay = |orden: &str, s: Sobre| match mas_reciente.get(&(orden, s)) {
        Some((Some(tapa), sin_leer)) => sin_leer.is_none_or(|n| n < *tapa),
        _ => false,
    };
    let mut faltan: Vec<(usize, Sobre, &str)> = Vec::new();
    for (i, (id, _)) in c.piezas.iter().enumerate() {
        if id.is_none() {
            continue;
        }
        for orden in CADENA_PIEZA {
            if !hay(orden, Sobre::Pieza(i)) {
                faltan.push((puesto(Some(orden)).0, Sobre::Pieza(i), orden));
            }
        }
    }
    for orden in CADENA_CONJUNTO {
        if !hay(orden, Sobre::Conjunto) {
            faltan.push((puesto(Some(orden)).0, Sobre::Conjunto, orden));
        }
    }
    faltan.sort_by_key(|f| (f.0, f.1));
    let faltan: Vec<Value> = faltan
        .into_iter()
        .map(|(_, s, orden)| json!({ "orden": orden, "sobre": valor_sobre(s, c) }))
        .collect();
    let mut v = json!({
        "formato": FORMATO_RECIBOS,
        "conjunto": id_conjunto,
        "recibos": filas.into_iter().map(|f| Value::Object(f.valor)).collect::<Vec<_>>(),
        "faltan": faltan,
    });
    if !avisos.is_empty() {
        v["avisos"] = Value::Array(avisos);
    }
    v
}

/// §4.5: el recibo `id`, solo si se dio en una lista de §4.4 (o como recibo de una malla de §4.3) y su fichero sigue
/// teniendo esa huella.
pub fn uno(p: &Proyecto, id: &str) -> Result<Respuesta, Fallo> {
    if !talos_contrato::es_id_valido(id) {
        return Err(Fallo::NoExiste);
    }
    p.comprobar_viva()?;
    let mut l = Lectura::default();
    for ruta in p.rutas_del_recibo(id) {
        let Ok(j) = l.leer(&p.carpeta, &ruta) else {
            continue;
        };
        if j.sha256 != id {
            continue;
        }
        let Ok(valor) = valor_ligero(&j.bytes) else {
            continue;
        };
        let r = ReciboDelProyecto {
            ruta,
            id: j.sha256.clone(),
            valor,
            sobres: Vec::new(),
            cotejo: Cotejo::NoCabe,
            leido: true,
        };
        let (_, al_dia) = entradas_hoy(p, &r, &mut HashMap::new());
        let cotejo_hecho = cotejo(p, &mut l, &r, &j);
        // El recibo sale tal cual (§4.5, §8.5).
        return Ok(Respuesta {
            valor: json!({
                "formato": FORMATO_RECIBO_VENTANA,
                "id": r.id,
                "ruta": r.ruta,
                "al_dia": al_dia,
                "cotejo": cotejo_hecho.texto(),
                "recibo": null,
            }),
            crudos: vec![(vec!["recibo".to_string()], j)],
        });
    }
    Err(Fallo::NoExiste)
}

#[cfg(test)]
mod pruebas {
    use super::*;

    fn cargado(orden: &str, generado: &str, cotejo: Cotejo, leido: bool) -> ReciboDelProyecto {
        ReciboDelProyecto {
            ruta: format!("recibos/{orden}-{generado}.json"),
            id: talos_contrato::sha256_hex(generado.as_bytes()),
            valor: json!({ "orden": orden, "contexto": { "generado": generado }, "entradas": [] }),
            sobres: vec![Sobre::Conjunto],
            cotejo,
            leido,
        }
    }

    #[test]
    fn de_datos_solo_se_guarda_lo_que_se_usa() {
        let ligero = |datos: &str| {
            let b = format!("{{\"orden\": \"o\", \"datos\": {datos}, \"completo\": true}}");
            let v = valor_ligero(b.as_bytes()).unwrap();
            assert_eq!((&v["orden"], &v["completo"]), (&json!("o"), &json!(true)));
            v["datos"].clone()
        };
        for (datos, queda) in [
            (
                r#"{"malla": {"ruta": "m"}, "uniones": [{"malla": 1}], "cargas": {"sha256": "c"}}"#,
                json!({ "malla": { "ruta": "m" }, "cargas": { "sha256": "c" } }),
            ),
            (
                r#"{"laminado": {"ajustes": {"cambios": 1}, "cambios": {"a": 1}}, "puerta": {"tabla": [[1]],
                    "reglas_cambiadas": "una"}, "cambios": 3}"#,
                json!({ "laminado": { "cambios": { "a": 1 } }, "puerta": { "reglas_cambiadas": "una" } }),
            ),
            (
                r#"{"laminado": {"ajustes": 1}, "puerta": null, "otro": {"laminado": {"cambios": 2}}}"#,
                json!({}),
            ),
            (r#"{"laminado": [{"cambios": 1}], "puerta": 3}"#, json!({})),
            ("[1, 2]", Value::Null),
            ("7", Value::Null),
        ] {
            assert_eq!(ligero(datos), queda, "{datos}");
        }
        assert!(valor_ligero(b"{\"datos\": {\"laminado\": {\"cambios\": }}}").is_err());
    }

    #[test]
    fn una_prueba_no_sale_de_faltan_si_su_recibo_mas_nuevo_no_cupo_aunque_uno_mas_viejo_la_tape() {
        let d = std::env::temp_dir().join(format!("talos-ventana-faltan-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&d);
        std::fs::create_dir_all(&d).unwrap();
        let p = Proyecto::new(Carpeta::abrir(&d).unwrap(), None, Vec::new());
        let c = Cadena {
            ruta: "c.json",
            piezas: Vec::new(),
        };
        let falta_encaja = |rs: &[ReciboDelProyecto]| {
            lista(&p, "c", &c, rs, Vec::new())["faltan"]
                .as_array()
                .unwrap()
                .iter()
                .any(|f| f["orden"] == "encaja")
        };
        let tapa = || {
            cargado(
                "encaja",
                "2026-12-02T10:00:00+01:00",
                Cotejo::Publicado,
                true,
            )
        };
        assert!(!falta_encaja(&[tapa()]));
        for no_cupo in [
            cargado("encaja", "2026-12-03T10:00:00+01:00", Cotejo::NoCabe, false),
            cargado("encaja", "2026-12-02T10:00:00+01:00", Cotejo::NoCabe, false),
            cargado("encaja", "2026-12-03T10:00:00+01:00", Cotejo::NoCabe, true),
        ] {
            assert!(falta_encaja(&[tapa(), no_cupo]));
        }
        // Uno más viejo que no cupo no cambia nada; uno de otra prueba, tampoco.
        assert!(!falta_encaja(&[
            tapa(),
            cargado("encaja", "2026-12-01T10:00:00+01:00", Cotejo::NoCabe, false),
            cargado(
                "aguanta",
                "2026-12-09T10:00:00+01:00",
                Cotejo::NoCabe,
                false
            ),
        ]));
        std::fs::remove_dir_all(&d).unwrap();
    }
}
