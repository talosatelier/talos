//! Las cinco etapas de un proyecto (`talos stages <proyecto>`, D-096, `contracts/core/stages.schema.json`): encargo,
//! forma, piezas, conjunto e informe, con el estado de cada una **calculado** con los ficheros de hoy.
//!
//! - Las de recibos (3 y 4) están hechas si cada orden de la cadena tiene, para cada pieza o conjunto, un recibo
//!   publicado, al día y de la versión de hoy en «pasa» o «a mirar», y ninguno más que diga otra cosa (D-081). El cotejo
//!   es el de la ventana ([`crate::recibos`], [`crate::conjuntos`]); aquí no hay otro.
//! - Las de la persona (1, 2 y 5) lo están con su «vale» en la sección «Sign-offs» de `PROJECT.md`, que lleva la huella de
//!   lo que cubre: si cambia un fichero, la huella es otra y el vale deja de contar, sin que nadie lo apunte.
//!
//! Solo lee. Quién escribió un «vale» no se puede saber todavía: va dicho en `not_checked`.

mod ficheros;
mod sueltos;

use std::collections::{BTreeMap, BTreeSet};
use std::io::ErrorKind;

use serde_json::{json, Map, Value};
use talos_contrato::corto::no_de_serie;
use talos_contrato::Orden;
use talos_nucleo::disco::leer_hasta;

use self::ficheros::{DeHoy, Ficheros};
use crate::conjuntos;
use crate::proyecto::{Fallo, Lectura, Proyecto};
use crate::recibos::{self, Cadena, ReciboDelProyecto, CADENA_CONJUNTO, CADENA_PIEZA};

pub const FORMATO_ETAPAS: &str = "talos-stages/1";
pub const PAGINA: &str = "PROJECT.md";
pub const INFORME: &str = "REPORT.md";
/// Lo que puede ocupar la página: es lo que lee cada agente nuevo.
pub const PAGINA_LINEAS_MAX: usize = 60;
const PAGINA_BYTES_MAX: u64 = 1 << 20;
const TITULO_VALES: &str = "## Sign-offs";
const SIN_RELLENAR: &str = "<fill in";
/// Lo que no comprueba: va en cada respuesta.
const NO_COMPROBADO: [&str; 2] = [
    "A sign-off (`sign_off`) is a line in PROJECT.md: TALOS cannot tell whether the person or an agent wrote it.",
    "`done` in stages 3 and 4 does not remove what the receipts leave to review (`to_review`) or what they do not \
     cover (scope.does_not_cover): that goes in the report.",
];

fn motivo(codigo: &str, texto: impl Into<String>) -> Value {
    json!({ "code": codigo, "text": texto.into() })
}

/// Un «vale» de la sección «Sign-offs»: `- 1 Brief: sign-off by Ale, 2026-12-19, fingerprint 3f2a9c0d1b7e`.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Vale {
    pub quien: String,
    pub fecha: String,
    pub huella: String,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum LineaDeVale {
    SinVale,
    Vale(Vale),
    /// Escrita, pero no con la forma que da `talos stages`; o dos líneas para la misma etapa.
    Ilegible,
}

/// Lo que se lee de `PROJECT.md`: el encargo (todo lo de antes de «Sign-offs») y los vales, por número de etapa.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Pagina {
    pub encargo: String,
    pub vales: BTreeMap<u8, LineaDeVale>,
    pub tiene_vales: bool,
    pub lineas: usize,
}

fn vale_de(texto: &str) -> LineaDeVale {
    let texto = texto.trim();
    if texto.is_empty() || texto.starts_with("no sign-off") {
        return LineaDeVale::SinVale;
    }
    let leer = || {
        let (resto, huella) = texto
            .strip_prefix("sign-off by ")?
            .rsplit_once(", fingerprint ")?;
        let (quien, fecha) = resto.rsplit_once(", ")?;
        let huella = huella.trim().trim_matches('`');
        let es_fecha = fecha.len() == 10
            && fecha.bytes().enumerate().all(|(i, b)| match i {
                4 | 7 => b == b'-',
                _ => b.is_ascii_digit(),
            });
        let es_huella = huella.len() == HUELLA_LARGO
            && huella
                .bytes()
                .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b));
        (es_fecha && es_huella && !quien.trim().is_empty()).then(|| Vale {
            quien: quien.trim().to_string(),
            fecha: fecha.to_string(),
            huella: huella.to_string(),
        })
    };
    leer().map_or(LineaDeVale::Ilegible, LineaDeVale::Vale)
}

/// Lee la página. Los finales de línea y los espacios que los preceden no cuentan (un editor los cambia sin decirlo).
pub fn leer_pagina(texto: &str) -> Pagina {
    let lineas: Vec<&str> = texto.lines().map(str::trim_end).collect();
    let corte = lineas.iter().position(|l| *l == TITULO_VALES);
    let encargo = lineas[..corte.unwrap_or(lineas.len())].join("\n");
    let mut vales = BTreeMap::new();
    if let Some(i) = corte {
        for l in lineas[i + 1..].iter().take_while(|l| !l.starts_with("## ")) {
            // «- 1 Brief: …»: el número manda; el nombre es para quien lee.
            let Some((numero, resto)) = l
                .strip_prefix("- ")
                .and_then(|l| l.split_once(' '))
                .and_then(|(n, resto)| Some((n.parse::<u8>().ok()?, resto)))
            else {
                continue;
            };
            let dicho = match resto.split_once(':') {
                Some((_, v)) => vale_de(v),
                None => LineaDeVale::Ilegible,
            };
            vales
                .entry(numero)
                .and_modify(|v| *v = LineaDeVale::Ilegible)
                .or_insert(dicho);
        }
    }
    Pagina {
        encargo: encargo.trim_end().to_string(),
        vales,
        tiene_vales: corte.is_some(),
        lineas: lineas.len(),
    }
}

const HUELLA_LARGO: usize = 12;

/// La huella de una etapa de la persona: sus textos y, por cada fichero, su ruta y su huella de hoy. Corta: sirve para
/// ver que algo ha cambiado, no para probar quién dio el vale.
fn huella(textos: &[&str], ficheros: &Ficheros) -> String {
    let mut t = String::from(FORMATO_ETAPAS);
    for x in textos {
        t += &format!("\ntexto {}", talos_contrato::sha256_hex(x.as_bytes()));
    }
    for (ruta, hoy) in ficheros {
        t += &format!("\n{} {ruta}", hoy.para_la_huella());
    }
    talos_contrato::sha256_hex(t.as_bytes())[..HUELLA_LARGO].to_string()
}

/// Los ficheros de una carpeta del proyecto (sin subcarpetas ni ocultos) que cumplen `vale`, con su ruta relativa.
fn ficheros_de(p: &Proyecto, carpeta: &str, vale: impl Fn(&str) -> bool) -> Vec<String> {
    let Ok(entradas) = p.carpeta.abrir_subcarpeta(carpeta).and_then(|c| c.listar()) else {
        return vec![];
    };
    let mut rutas: Vec<String> = entradas
        .iter()
        .filter(|e| !e.tipo.is_dir())
        .filter_map(|e| e.nombre.to_str())
        .filter(|n| !n.starts_with('.') && vale(n))
        .map(|n| match carpeta {
            "" => n.to_string(),
            _ => format!("{carpeta}/{n}"),
        })
        .collect();
    rutas.sort();
    rutas
}

fn acaba_en(nombre: &str, extensiones: &[&str]) -> bool {
    let n = nombre.to_ascii_lowercase();
    extensiones.iter().any(|e| n.ends_with(e))
}

/// Una comprobación de una etapa de recibos: una orden sobre una pieza (su sólido) o sobre un conjunto (su fichero).
struct Comprobacion {
    orden: String,
    sobre: String,
    /// La fila del recibo que cuenta (o el más reciente, si ninguno vale).
    fila: Option<Value>,
    motivo: Option<Value>,
}

impl Comprobacion {
    /// `true` si no está hecha y su motivo es uno de estos.
    fn con_motivo(&self, codigos: &[&str]) -> bool {
        self.motivo
            .as_ref()
            .is_some_and(|m| codigos.contains(&texto_de(m, "code")))
    }

    fn a_json(&self) -> Value {
        let campo = |k: &str| {
            self.fila
                .as_ref()
                .and_then(|f| f.get(k))
                .cloned()
                .unwrap_or(Value::Null)
        };
        json!({
            "command": self.orden,
            "target": self.sobre,
            "done": self.motivo.is_none(),
            "verdict": campo("verdict"),
            "code": campo("code"),
            "receipt": campo("path"),
            "reason": self.motivo,
        })
    }
}

fn texto_de<'a>(v: &'a Value, campo: &str) -> &'a str {
    v.get(campo).and_then(Value::as_str).unwrap_or("?")
}

/// Publicado y al día de verdad: hay al menos una entrada y todas lo confirman (D-081).
fn cuenta(f: &Value) -> bool {
    f["cross_check"] == "published"
        && f["up_to_date"] == true
        && f["inputs"]
            .as_array()
            .is_some_and(|e| !e.is_empty() && e.iter().all(|e| e["up_to_date"] == true))
}

/// Por qué un recibo que no cuenta no cuenta.
fn motivo_de_no_contar(f: &Value) -> Value {
    match texto_de(f, "cross_check") {
        "too_large" => motivo(
            "too_large",
            "It was not read: the project's receipts go over the read limit.",
        ),
        _ if f["up_to_date"] != true => {
            let cambiados: Vec<&str> = f["inputs"]
                .as_array()
                .map_or(&[][..], Vec::as_slice)
                .iter()
                .filter(|e| e["up_to_date"] != true)
                .map(|e| texto_de(e, "path"))
                .collect();
            motivo(
                "out_of_date",
                format!("Changed since the receipt: {}.", cambiados.join(", ")),
            )
        }
        c => motivo(
            "not_checked",
            match c {
                "different" => {
                    "It is not the same as the receipt the command published in the state folder."
                }
                "no_state_folder" => "There is no state folder to compare it with.",
                _ => "Its job is not in the state folder: there is no way to know whether TALOS published it.",
            },
        ),
    }
}

/// El estado de una comprobación con las filas de su orden y su sobre (§4.4: de más nueva a más vieja). `falta`: lo
/// que dice de ella la lista de la ventana (`faltan`: sin recibo al día y publicado, o con uno más nuevo sin leer).
fn comprobar(orden: &str, sobre: &str, filas: Vec<&Value>, falta: bool) -> Comprobacion {
    let hecha = |fila: Option<&Value>, motivo: Option<Value>| Comprobacion {
        orden: orden.to_string(),
        sobre: sobre.to_string(),
        fila: fila.cloned(),
        motivo,
    };
    let Some(reciente) = filas.first().copied() else {
        return hecha(
            None,
            Some(motivo(
                "no_receipt",
                format!("There is no {orden} receipt in receipts/."),
            )),
        );
    };
    let validas: Vec<&Value> = filas.iter().copied().filter(|f| cuenta(f)).collect();
    if falta || validas.is_empty() {
        let sin_leer = filas
            .iter()
            .copied()
            .find(|f| f["cross_check"] == "too_large");
        let f = sin_leer.unwrap_or(reciente);
        return hecha(Some(f), Some(motivo_de_no_contar(f)));
    }
    let veredictos: BTreeSet<&str> = validas.iter().map(|f| texto_de(f, "verdict")).collect();
    if veredictos.len() > 1 {
        let cada_uno: Vec<String> = validas
            .iter()
            .map(|f| format!("{}: {}", texto_de(f, "path"), texto_de(f, "verdict")))
            .collect();
        return hecha(
            Some(validas[0]),
            Some(motivo(
                "do_not_match",
                format!(
                    "There are {} up-to-date receipts that do not say the same ({}). If one was asked for with other \
                     arguments, take it out of receipts/ and say so in the report.",
                    validas.len(),
                    cada_uno.join("; ")
                ),
            )),
        );
    }
    let de_hoy =
        |f: &Value| f["version_now"].is_string() && f["version_now"] == f["command_version"];
    let Some(f) = validas.iter().copied().find(|f| de_hoy(f)) else {
        let f = validas[0];
        return hecha(
            Some(f),
            Some(motivo(
                "older_version",
                format!(
                    "It is from {orden} {}; today's is {}: it has to be run again.",
                    texto_de(f, "command_version"),
                    texto_de(f, "version_now")
                ),
            )),
        );
    };
    let veredicto = texto_de(f, "verdict");
    let porque = match veredicto {
        // D-047: medir sin el laminado da la geometría y no la masa, que es lo que pide `simulate`.
        "passes" | "to_review" if f["code"] == "measured_without_mass" => Some(motivo(
            "no_mass",
            "It is a measurement without the mass: repeat it with this part's prints receipt in `print_receipt`.",
        )),
        "passes" | "to_review" if f["complete"] == true => None,
        "passes" | "to_review" => Some(motivo(
            "incomplete",
            "The command did not look at the whole input (complete: false).",
        )),
        "fails" | "not_evaluable" | "rejected" => Some(motivo(
            veredicto,
            format!("{}: {}", texto_de(f, "code"), texto_de(f, "message")),
        )),
        otro => Some(motivo(
            "unknown_verdict",
            format!("The receipt says “{otro}”, which is not a verdict."),
        )),
    };
    hecha(Some(f), porque)
}

fn lista<'a>(v: &'a Value, campo: &str) -> &'a [Value] {
    v.get(campo)
        .and_then(Value::as_array)
        .map_or(&[], Vec::as_slice)
}

/// Las comprobaciones de `ordenes` sobre lo que diga `es` (la pieza `id` o el conjunto), con la lista de §4.4.
fn de_la_lista(l: &Value, ordenes: &[&str], pieza: Option<&str>, sobre: &str) -> Vec<Comprobacion> {
    let es = |s: &Value| match pieza {
        Some(id) => s["type"] == "part" && s["part"] == id,
        None => s["type"] == "assembly",
    };
    ordenes
        .iter()
        .map(|orden| {
            let filas = lista(l, "receipts")
                .iter()
                .filter(|f| f["command"] == *orden && es(&f["target"]))
                .collect();
            let falta = lista(l, "missing")
                .iter()
                .any(|f| f["command"] == *orden && es(&f["target"]));
            comprobar(orden, sobre, filas, falta)
        })
        .collect()
}

/// `holds` solo cierra con las cargas que publicó la `simulate` que cuenta (`datos.cargas.sha256` de su recibo): con las
/// de otra, o tocadas a mano, el recibo es de verdad y contesta a otra pregunta.
fn exigir_las_cargas_de_simula(comprobaciones: &mut [Comprobacion], suyos: &[ReciboDelProyecto]) {
    let hecha = |orden: &str| {
        comprobaciones
            .iter()
            .position(|c| c.orden == orden && c.motivo.is_none())
    };
    let (Some(s), Some(a)) = (hecha("simulate"), hecha("holds")) else {
        return;
    };
    let ruta = |i: usize| {
        let f: &Comprobacion = &comprobaciones[i];
        f.fila.as_ref().map_or("?", |f| texto_de(f, "path"))
    };
    let publicadas = suyos
        .iter()
        .find(|r| r.ruta == ruta(s))
        .and_then(|r| r.valor.pointer("/data/loads/sha256"))
        .and_then(Value::as_str);
    let usadas = comprobaciones[a]
        .fila
        .iter()
        .flat_map(|f| lista(f, "inputs"))
        .find(|e| e["role"] == "loads");
    if publicadas.is_some() && usadas.map(|e| e["sha256_in_receipt"].as_str()) == Some(publicadas) {
        return;
    }
    let texto = format!(
        "Its loads ({}) are not the ones published by {}, which is the simulate that counts: copy those \
         (`output/loads.json` of its job) and repeat holds.",
        usadas.map_or("?", |e| texto_de(e, "path")),
        ruta(s)
    );
    comprobaciones[a].motivo = Some(motivo("loads_of_another_simulation", texto));
}

/// Lo que TALOS no sabe comprobar de un conjunto, con el código que lo dice y si es por llevar una pieza de malla (con
/// todo en STEP, el mismo código es un fichero roto). Nada que cambie el agente lo arregla sin cambiar lo que se pidió.
const NO_SE_PUEDE: [(&str, &str, bool); 3] = [
    ("fits", "mesh_not_evaluable", true),
    ("simulate", "unreadable_solid", true),
    ("simulate", "no_joints", false),
];
const NO_SE_PUEDE_COMPROBAR: &str = "cannot_be_checked";

/// Marca las comprobaciones de un conjunto que TALOS no sabe hacer, solo con el recibo que lo dice delante (D-122). Sin
/// cargas de `simulate` tampoco hay `holds`.
fn marcar_lo_que_no_se_puede(comprobaciones: &mut [Comprobacion], con_malla: bool) {
    let no_se_puede = |c: &Comprobacion| {
        let codigo = c.fila.as_ref().map(|f| texto_de(f, "code"));
        c.con_motivo(&["rejected", "not_evaluable"])
            && NO_SE_PUEDE.iter().any(|(orden, cod, por_malla)| {
                c.orden == *orden && codigo == Some(*cod) && (con_malla || !por_malla)
            })
    };
    let mut sin_simula = None;
    for c in comprobaciones.iter_mut() {
        let porque = if no_se_puede(c) {
            let f = c.fila.as_ref().expect("its receipt says so");
            let codigo = texto_de(f, "code").to_string();
            let dicho = format!("({codigo}): {}", texto_de(f, "message"));
            if c.orden == "simulate" {
                sin_simula = Some(codigo);
            }
            dicho
        } else if let (Some(codigo), true) = (
            &sin_simula,
            c.orden == "holds" && c.con_motivo(&["no_receipt", "out_of_date", "rejected"]),
        ) {
            format!("({codigo} in simulate): without its loads there is nothing to do it with.")
        } else {
            continue;
        };
        c.motivo = Some(motivo(
            NO_SE_PUEDE_COMPROBAR,
            format!(
                "TALOS cannot check it {porque} Say so in {INFORME}, and do not take it as done."
            ),
        ));
    }
}

/// La línea con la que el informe dice que una comprobación no se ha hecho.
fn linea_sin_comprobar(c: &Comprobacion) -> String {
    format!("- Not checked: {} on {}", c.orden, c.sobre)
}

/// Un recibo que se apoya en otro (`medir` en el de `se_imprime`; `simulate` y `holds`, en los de las piezas; `holds`,
/// en el de `simulate`) solo cuenta si ese otro cuenta. Que lo publicara el núcleo lo mira ya cada orden al recibirlo
/// (D-140); aquí, además, que esté al día con los ficheros de hoy. Qué entradas son recibos lo dice la declaración de la
/// orden (`x-receipt-of`). `cuentan`: la huella de los que sí.
fn exigir_recibos_que_cuentan(
    comprobaciones: &mut [Comprobacion],
    ordenes: &[Orden],
    cuentan: &BTreeSet<String>,
) {
    for c in comprobaciones.iter_mut().filter(|c| c.motivo.is_none()) {
        let ajenos: Vec<&str> = c
            .fila
            .iter()
            .flat_map(|f| lista(f, "inputs"))
            .filter(|e| {
                let orden = ordenes.iter().find(|o| o.declaracion.nombre == c.orden);
                orden.is_some_and(|o| o.recibo_de(texto_de(e, "role")).is_some())
            })
            .filter(|e| !cuentan.contains(texto_de(e, "sha256_in_receipt")))
            .map(|e| texto_de(e, "path"))
            .collect();
        if !ajenos.is_empty() {
            c.motivo = Some(motivo(
                "receipt_that_does_not_count",
                format!(
                    "It was made with receipts that are not the published, up-to-date ones of their check ({}): \
                     repeat it with those.",
                    ajenos.join(", ")
                ),
            ));
        }
    }
}

/// Un número, como se escribe; un texto, tal cual.
fn legible(v: &Value) -> String {
    match v {
        Value::String(s) => s.clone(),
        Value::Number(n) => match n.as_f64() {
            Some(x) => x.to_string(),
            None => n.to_string(),
        },
        otro => otro.to_string(),
    }
}

/// Lo que cambió quien pidió cada recibo que cuenta, con su valor y el de serie (D-120): un aviso por recibo, y ninguno
/// si todo es de serie. Qué argumentos son lo dice la `vara` de la declaración de su orden, la misma que usa el corto.
fn lo_que_no_es_de_serie(
    comprobaciones: &[Comprobacion],
    suyos: &[ReciboDelProyecto],
    ordenes: &[Orden],
) -> Vec<Value> {
    let aviso = |c: &Comprobacion| -> Option<Value> {
        let fila = c.fila.as_ref().filter(|f| cuenta(f))?;
        let ruta = texto_de(fila, "path");
        let recibo = &suyos.iter().find(|r| r.ruta == ruta)?.valor;
        let orden = ordenes.iter().find(|o| o.declaracion.nombre == c.orden)?;
        let dichos: Vec<String> = no_de_serie(recibo, orden)
            .iter()
            .map(|m| un_cambio(m, recibo))
            .collect();
        (!dichos.is_empty()).then(|| {
            motivo(
                "non_default",
                format!(
                    "{ruta} was not asked for with the defaults: {}. It goes in the report.",
                    dichos.join("; ")
                ),
            )
        })
    };
    comprobaciones.iter().filter_map(aviso).collect()
}

/// Un argumento de [`no_de_serie`] en una frase, con lo que el recibo diga de él en sus `datos`, si se guarda
/// ([`recibos::valor_ligero`]).
fn un_cambio(m: &Value, recibo: &Value) -> String {
    let dentro = m["at"]
        .as_str()
        .and_then(|en| recibo.pointer(&format!("/{}", en.replace('.', "/"))));
    let mas = match dentro {
        // `{ajuste: {nuevo, proyecto}}`: los `cambios` de `se_imprime`.
        Some(Value::Object(ajustes)) => ajustes
            .iter()
            .map(|(k, x)| {
                let (nuevo, proyecto) = (legible(&x["new"]), legible(&x["project"]));
                format!("{k}: {nuevo} (the project's, {proyecto})")
            })
            .collect::<Vec<_>>()
            .join(", "),
        Some(Value::Array(frases)) => frases.iter().map(legible).collect::<Vec<_>>().join(", "),
        _ => String::new(),
    };
    let argumento = texto_de(m, "argument");
    let Some(valor) = m.get("value") else {
        return format!("`{argumento}` {mas}");
    };
    let dicho = format!(
        "`{argumento}` {} (default, {})",
        legible(valor),
        legible(&m["default"])
    );
    match mas.is_empty() {
        true => dicho,
        false => format!("{dicho}: {mas}"),
    }
}

/// Lo que tiene el proyecto, leído una vez.
struct Contenido {
    /// Ficheros `talos-assembly/1` de la raíz.
    conjuntos: Vec<String>,
    /// Los sólidos que nombran los conjuntos o, si no hay ninguno, los de `parts/`.
    solidos: BTreeSet<String>,
    /// Las fichas que nombran los conjuntos.
    fichas: BTreeSet<String>,
    piezas: Vec<Comprobacion>,
    de_conjunto: Vec<Comprobacion>,
    /// Los ficheros de la raíz que no se leen y pueden ser un conjunto: motivos de la etapa 4.
    sin_leer: Vec<Value>,
    /// Las piezas de `parts/` que, mientras haya alguno sin leer, no se sabe si son de él.
    sin_saber: Vec<Value>,
    avisos: Vec<Value>,
}

/// Parte los avisos de la lista de §4.2: los de un fichero que puede ser un conjunto y no se lee (o es un conjunto con
/// un nombre que no vale) son motivos; los de un fichero oculto, solo avisos.
fn conjuntos_sin_leer(raiz: &Value) -> (Vec<Value>, Vec<Value>) {
    let (ocultos, visibles): (Vec<&Value>, Vec<&Value>) = lista(raiz, "warnings")
        .iter()
        .partition(|a| texto_de(a, "path").starts_with('.'));
    let dicho = |a: &Value| format!("{}: {}", texto_de(a, "path"), texto_de(a, "text"));
    (
        visibles
            .into_iter()
            .map(|a| {
                let texto = format!(
                    "{} It may be an assembly: fix it or take it out of the project root.",
                    dicho(a)
                );
                motivo("assembly_not_read", texto)
            })
            .collect(),
        ocultos
            .into_iter()
            .map(|a| motivo(texto_de(a, "code"), dicho(a)))
            .collect(),
    )
}

fn contenido(p: &Proyecto, ordenes: &[Orden]) -> Result<Contenido, Fallo> {
    let raiz = conjuntos::lista(p)?;
    let (sin_leer, mut avisos) = conjuntos_sin_leer(&raiz);
    avisos.extend(sueltos::avisos(p));
    let (mut sin_saber, mut movidos) = (Vec::new(), Vec::new());
    let (mut solidos, mut fichas) = (BTreeSet::new(), BTreeSet::new());
    let (mut rutas, mut de_conjunto) = (Vec::new(), Vec::new());
    let mut cuentan = BTreeSet::new();
    fn los_que_cuentan(l: &Value) -> impl Iterator<Item = &Value> {
        lista(l, "receipts").iter().filter(|f| cuenta(f))
    }
    let id_de = |f: &Value| texto_de(f, "id").to_string();
    for c in lista(&raiz, "assemblies") {
        let id = texto_de(c, "id");
        let mut lectura = Lectura::default();
        let leido = conjuntos::leer(p, &mut lectura, id)?;
        for (_, solido) in leido.piezas() {
            solidos.extend(solido.map(str::to_string));
        }
        fichas.extend(
            lista(&leido.valor, "components")
                .iter()
                .filter_map(|c| c.get("datasheet").and_then(Value::as_str))
                .map(str::to_string),
        );
        // Lo mismo que `conjuntos::recibos_de`, con los recibos a mano.
        let (cadena, mut de_carga) = (leido.cadena(), Vec::new());
        let suyos = recibos::cargar(p, &mut lectura, &cadena, None, &mut de_carga)?;
        let l = recibos::lista(p, id, &cadena, &suyos, de_carga);
        let mut suyas = de_la_lista(&l, &CADENA_CONJUNTO, None, &leido.ruta);
        let de_su_cadena = |f: &&Value| CADENA_CONJUNTO.contains(&texto_de(f, "command"));
        cuentan.extend(los_que_cuentan(&l).filter(de_su_cadena).map(id_de));
        exigir_las_cargas_de_simula(&mut suyas, &suyos);
        let con_malla = leido
            .piezas()
            .iter()
            .any(|(_, s)| conjuntos::tipo_de_solido(*s) == "stl");
        marcar_lo_que_no_se_puede(&mut suyas, con_malla);
        movidos.extend(lo_que_no_es_de_serie(&suyas, &suyos, ordenes));
        de_conjunto.extend(suyas);
        rutas.push(leido.ruta);
    }
    let en_piezas = ficheros_de(p, "parts", |n| acaba_en(n, &[".step", ".stp", ".stl"]));
    if rutas.is_empty() {
        solidos.extend(en_piezas);
    } else {
        for suelta in en_piezas.iter().filter(|s| !solidos.contains(*s)) {
            if sin_leer.is_empty() {
                avisos.push(motivo(
                    "loose_part",
                    format!("{suelta} is not in any assembly: it is not counted."),
                ));
            } else {
                sin_saber.push(motivo(
                    "assembly_not_read",
                    format!(
                        "{suelta} is not in any of the assemblies that can be read, and there is one that cannot \
                         (stage 4): it may belong to that one."
                    ),
                ));
            }
        }
    }
    // Las piezas se casan por su sólido, en una lista propia: así valen antes de que haya conjunto y una pieza que esté
    // en dos conjuntos se cuenta una vez.
    let cadena = Cadena {
        ruta: "",
        piezas: solidos
            .iter()
            .map(|s| (Some(s.as_str()), Some(s.as_str())))
            .collect(),
    };
    let mut sin_usar = Vec::new();
    let suyos = recibos::cargar(p, &mut Lectura::default(), &cadena, None, &mut sin_usar)?;
    let l = recibos::lista(p, "", &cadena, &suyos, vec![]);
    let mut piezas: Vec<Comprobacion> = solidos
        .iter()
        .flat_map(|s| de_la_lista(&l, &CADENA_PIEZA, Some(s), s))
        .collect();
    cuentan.extend(los_que_cuentan(&l).map(id_de));
    avisos.extend(lo_que_no_es_de_serie(&piezas, &suyos, ordenes));
    avisos.extend(movidos);
    exigir_recibos_que_cuentan(&mut piezas, ordenes, &cuentan);
    exigir_recibos_que_cuentan(&mut de_conjunto, ordenes, &cuentan);
    Ok(Contenido {
        conjuntos: rutas,
        solidos,
        fichas,
        piezas,
        de_conjunto,
        sin_leer,
        sin_saber,
        avisos,
    })
}

/// Una etapa ya calculada.
struct Etapa {
    numero: u8,
    nombre: &'static str,
    quien: &'static str,
    motivos: Vec<Value>,
    /// Lo demás de su objeto: de la persona, `ficheros`, `huella`, `vale` y `line_to_add`; de recibos, `comprobaciones`.
    resto: Map<String, Value>,
    /// Todo lo que le falta es lo que TALOS no sabe comprobar: se queda pendiente y no le toca a nadie.
    sin_salida: bool,
}

impl Etapa {
    fn hecha(&self) -> bool {
        self.motivos.is_empty()
    }

    fn tiene(&self, codigos: &[&str]) -> bool {
        self.motivos
            .iter()
            .any(|m| codigos.contains(&texto_de(m, "code")))
    }

    /// `true` si lo único que le falta es el vale de la persona.
    fn solo_el_vale(&self) -> bool {
        self.quien == "person"
            && self.motivos.iter().all(|m| {
                [
                    "no_sign_off",
                    "sign_off_of_another_version",
                    "unreadable_sign_off",
                ]
                .contains(&texto_de(m, "code"))
            })
    }

    fn a_json(&self) -> Value {
        let mut v = json!({
            "number": self.numero,
            "name": self.nombre,
            "who": self.quien,
            "status": if self.hecha() { "done" } else { "pending" },
            "reasons": self.motivos,
        });
        for (k, x) in &self.resto {
            v[k] = x.clone();
        }
        v
    }
}

/// Una etapa de la persona: hecha si no hay `motivos` propios y su vale lleva la huella de hoy.
fn de_la_persona(
    numero: u8,
    nombre: &'static str,
    pagina: &LaPagina,
    mut motivos: Vec<Value>,
    textos: &[&str],
    ficheros: Ficheros,
) -> Etapa {
    let mut resto = Map::new();
    let sin_vales = |codigo, texto| Etapa {
        numero,
        nombre,
        quien: "person",
        motivos: vec![motivo(codigo, texto)],
        resto: Map::new(),
        sin_salida: false,
    };
    let pagina = match pagina {
        LaPagina::Leida(p) => p,
        LaPagina::NoEsta => {
            return sin_vales(
                "no_page",
                format!("The project has no {PAGINA}: no stages for the person."),
            )
        }
        LaPagina::NoSeLee(porque) => {
            return sin_vales(
                "page_not_read",
                format!(
                    "{PAGINA} is there and cannot be read ({porque}): until it can be read, neither the brief nor \
                     the sign-offs count."
                ),
            )
        }
    };
    let hoy = huella(textos, &ficheros);
    let listo = motivos.is_empty();
    let mut vale = Value::Null;
    match pagina.vales.get(&numero) {
        Some(LineaDeVale::Vale(v)) => {
            vale = json!({ "who": v.quien, "date": v.fecha, "fingerprint": v.huella });
            if v.huella != hoy {
                motivos.push(motivo(
                    "sign_off_of_another_version",
                    format!(
                        "The sign-off by {} ({}) is for another version: something it covers has changed since then.",
                        v.quien, v.fecha
                    ),
                ));
            }
        }
        Some(LineaDeVale::Ilegible) => motivos.push(motivo(
            "unreadable_sign_off",
            format!("Its line under «Sign-offs» in {PAGINA} cannot be understood: paste the one in `line_to_add`, only once."),
        )),
        Some(LineaDeVale::SinVale) | None => {
            motivos.push(motivo("no_sign_off", "The person has not given their sign-off."))
        }
    }
    resto.insert("files".into(), json!(ficheros.keys().collect::<Vec<_>>()));
    resto.insert("fingerprint".into(), json!(hoy));
    resto.insert("sign_off".into(), vale);
    if listo && !motivos.is_empty() {
        resto.insert(
            "line_to_add".into(),
            json!(format!(
                "- {numero} {nombre}: sign-off by <who>, <YYYY-MM-DD>, fingerprint {hoy}"
            )),
        );
    }
    Etapa {
        numero,
        nombre,
        quien: "person",
        motivos,
        resto,
        sin_salida: false,
    }
}

/// Una etapa de recibos: hecha si no hay `motivos` propios, tiene comprobaciones y todas lo están.
fn de_recibos(
    numero: u8,
    nombre: &'static str,
    mut motivos: Vec<Value>,
    comprobaciones: &[Comprobacion],
    vacia: Value,
) -> Etapa {
    let sin_hacer = comprobaciones.iter().filter(|c| c.motivo.is_some()).count();
    let imposibles = comprobaciones
        .iter()
        .filter(|c| c.con_motivo(&[NO_SE_PUEDE_COMPROBAR]))
        .count();
    let sin_salida = motivos.is_empty() && imposibles > 0 && imposibles == sin_hacer;
    if comprobaciones.is_empty() {
        motivos.push(vacia);
    } else if sin_salida {
        motivos.push(motivo(
            NO_SE_PUEDE_COMPROBAR,
            format!(
                "{imposibles} of {} checks are ones TALOS cannot do: the stage stays pending, and the work goes on \
                 with the report, which has to say so.",
                comprobaciones.len()
            ),
        ));
    } else if sin_hacer > 0 {
        motivos.push(motivo(
            "pending_checks",
            format!(
                "{sin_hacer} of {} checks not done: those in `checks` with `done`: false.",
                comprobaciones.len()
            ),
        ));
    }
    let mut resto = Map::new();
    resto.insert(
        "checks".into(),
        comprobaciones.iter().map(Comprobacion::a_json).collect(),
    );
    Etapa {
        numero,
        nombre,
        quien: "receipts",
        motivos,
        resto,
        sin_salida,
    }
}

/// Qué etapa toca y quién la mueve. La primera sin hacer, salvo una: si la forma solo tiene el vale de otra versión
/// (se cambió un sólido para arreglar un recibo), no frena las etapas 3 y 4 y el vale se pide otra vez al final. Una a la
/// que solo le falta lo que TALOS no sabe comprobar no le toca a nadie.
fn toca(etapas: &[Etapa], con_pagina: bool) -> Value {
    let sin_hacer: Vec<&Etapa> = etapas
        .iter()
        .filter(|e| !e.hecha() && !e.sin_salida && (con_pagina || e.quien == "receipts"))
        .collect();
    let Some(primera) = sin_hacer.first().copied() else {
        return Value::Null;
    };
    let caduco_por_iterar = primera.numero == 2
        && primera.solo_el_vale()
        && primera.tiene(&["sign_off_of_another_version"]);
    let e = match sin_hacer.iter().copied().find(|e| e.quien == "receipts") {
        Some(de_recibos) if caduco_por_iterar => de_recibos,
        _ => primera,
    };
    let (quien, que) = if e.solo_el_vale() {
        (
            "person",
            format!(
                "Show them stage {} and wait for their sign-off: they add the `line_to_add` line to {PAGINA}.",
                e.numero
            ),
        )
    } else {
        (
            "agent",
            format!(
                "Read stages/{}-{}.md and resolve what its reasons say.",
                e.numero,
                e.nombre.to_lowercase()
            ),
        )
    };
    json!({ "stage": e.numero, "name": e.nombre, "who": quien, "what": que })
}

/// Lo que TALOS no sabe comprobar y el informe no dice con su línea.
fn sin_decir(p: &Proyecto, comprobaciones: &[Comprobacion]) -> Option<Value> {
    let informe = p
        .carpeta
        .abrir_fichero(INFORME)
        .and_then(|f| leer_hasta(f, PAGINA_BYTES_MAX))
        .unwrap_or_default();
    let informe = String::from_utf8_lossy(&informe);
    let faltan: Vec<String> = comprobaciones
        .iter()
        .filter(|c| c.con_motivo(&[NO_SE_PUEDE_COMPROBAR]))
        .map(linea_sin_comprobar)
        .filter(|linea| !informe.lines().any(|l| l.trim().starts_with(linea)))
        .map(|linea| format!("`{linea}`"))
        .collect();
    (!faltan.is_empty()).then(|| {
        motivo(
            "not_stated",
            format!(
                "{INFORME} does not say what was not checked: it is missing these lines, each one followed by its \
                 reason: {}.",
                faltan.join(", ")
            ),
        )
    })
}

/// `PROJECT.md` tal como está hoy.
enum LaPagina {
    NoEsta,
    /// Está y no se puede leer: por qué.
    NoSeLee(String),
    Leida(Pagina),
}

impl LaPagina {
    fn de(p: &Proyecto) -> LaPagina {
        let bytes = match p.carpeta.abrir_fichero(PAGINA) {
            Ok(f) => leer_hasta(f, PAGINA_BYTES_MAX),
            Err(e) if e.kind() == ErrorKind::NotFound => return LaPagina::NoEsta,
            Err(e) => Err(e),
        };
        let porque = match bytes.map(String::from_utf8) {
            Ok(Ok(texto)) => return LaPagina::Leida(leer_pagina(&texto)),
            Ok(Err(_)) => "it is not UTF-8 text: save it with that encoding".to_string(),
            Err(e) if e.kind() == ErrorKind::FileTooLarge => {
                format!("it is over {} MiB", PAGINA_BYTES_MAX >> 20)
            }
            Err(e) => ficheros::porque(&e),
        };
        LaPagina::NoSeLee(porque)
    }

    fn leida(&self) -> Option<&Pagina> {
        match self {
            LaPagina::Leida(p) => Some(p),
            _ => None,
        }
    }
}

/// El estado de las cinco etapas (`talos-stages/1`). `ordenes`: las declaraciones de hoy.
pub fn estado(p: &Proyecto, ordenes: &[Orden]) -> Result<Value, Fallo> {
    p.comprobar_viva()?;
    let pagina = LaPagina::de(p);
    let c = contenido(p, ordenes)?;
    let mut avisos = c.avisos;
    let encargo = pagina.leida().map_or("", |p| p.encargo.as_str());
    let mut rutas = c.fichas.clone();
    let mut sin_leer = Ficheros::new();
    for carpeta in ["datasheets", "brief"] {
        let r = ficheros::recorrer(p, carpeta);
        rutas.extend(r.rutas);
        sin_leer.extend(r.sin_leer);
    }
    rutas.extend(ficheros_de(p, "", |n| acaba_en(n, &[".3mf"])));
    rutas.extend(ficheros::nombrados(p, encargo));
    let mut del_encargo = ficheros::de_hoy(p, rutas, Some(ficheros::BYTES_MAX));
    del_encargo.extend(sin_leer);

    if let Some(pg) = pagina.leida() {
        if pg.lineas > PAGINA_LINEAS_MAX {
            avisos.push(motivo(
                "page_too_long",
                format!(
                    "{PAGINA} has {} lines and the most is {PAGINA_LINEAS_MAX}: whatever is no longer needed to go \
                     on, move it to PROGRESS.md.",
                    pg.lineas
                ),
            ));
        }
        if !pg.tiene_vales {
            avisos.push(motivo(
                "no_sign_offs",
                format!("{PAGINA} does not have the section «{TITULO_VALES}»: all its text counts as the brief."),
            ));
        }
        for n in pg.vales.keys().filter(|n| ![1, 2, 5].contains(*n)) {
            avisos.push(motivo(
                "extra_sign_off",
                format!(
                    "Stage {n} takes no sign-off: the receipts close it. That line does not count."
                ),
            ));
        }
    }
    let con_otro_laminado: BTreeSet<String> = c
        .piezas
        .iter()
        .filter(|x| x.motivo.is_none())
        .flat_map(|x| x.fila.iter().flat_map(|f| lista(f, "inputs")))
        .filter(|e| e["role"] == "project")
        .map(|e| texto_de(e, "path").to_string())
        .filter(|r| !del_encargo.contains_key(r))
        .collect();
    for r in &con_otro_laminado {
        avisos.push(motivo(
            "slicing_outside_brief",
            format!("There are receipts made with {r}, which is not among the files of the brief."),
        ));
    }

    let mut falta_encargo = vec![];
    let huecos = encargo.matches(SIN_RELLENAR).count();
    if huecos > 0 {
        falta_encargo.push(motivo(
            "not_filled_in",
            format!("Template gaps «{SIN_RELLENAR}: …>» left in {PAGINA}: {huecos}."),
        ));
    }
    if !del_encargo.keys().any(|r| acaba_en(r, &[".3mf"])) {
        falta_encargo.push(motivo(
            "no_3mf",
            "There is no 3MF project from the slicer at the root, and the page does not name one: without it there \
             is no prints.",
        ));
    }
    falta_encargo.extend(ficheros::motivos(&del_encargo));
    let e1 = de_la_persona(
        1,
        "Brief",
        &pagina,
        falta_encargo,
        &[encargo],
        del_encargo.clone(),
    );

    let solidos = ficheros::de_hoy(p, c.solidos, None);
    let sin_piezas = || motivo("no_parts", "There is no solid in parts/ or in an assembly.");
    let mut falta_forma = c.sin_saber.clone();
    if solidos.is_empty() {
        falta_forma.push(sin_piezas());
    }
    falta_forma.extend(ficheros::motivos(&solidos));
    let e2 = de_la_persona(2, "Shape", &pagina, falta_forma, &[], solidos.clone());
    let e3 = de_recibos(3, "Parts", c.sin_saber, &c.piezas, sin_piezas());
    let e4 = de_recibos(
        4,
        "Assembly",
        c.sin_leer,
        &c.de_conjunto,
        motivo(
            "no_assembly",
            "There is no assembly (talos-assembly/1) at the project root.",
        ),
    );

    let mut falta_informe = vec![];
    let sin_cerrar: Vec<String> = [&e1, &e2, &e3, &e4]
        .iter()
        .filter(|e| !e.hecha() && !e.sin_salida)
        .map(|e| e.numero.to_string())
        .collect();
    if !sin_cerrar.is_empty() {
        falta_informe.push(motivo(
            "earlier_stages",
            format!("Not done yet: {}.", sin_cerrar.join(", ")),
        ));
    }
    let mut del_informe = ficheros::de_hoy(p, [INFORME.to_string()], None);
    if del_informe[INFORME] == DeHoy::NoEsta {
        falta_informe.push(motivo(
            "no_report",
            format!("There is no {INFORME} at the project root."),
        ));
    } else {
        falta_informe.extend(ficheros::motivos(&del_informe));
        falta_informe.extend(sin_decir(p, &c.de_conjunto));
    }
    del_informe.extend(ficheros::de_hoy(p, c.conjuntos, None));
    del_informe.extend(del_encargo);
    del_informe.extend(solidos);
    for x in c.piezas.iter().chain(&c.de_conjunto) {
        if let Some(f) = &x.fila {
            del_informe.insert(
                texto_de(f, "path").into(),
                DeHoy::Huella(texto_de(f, "id").into()),
            );
        }
    }
    let e5 = de_la_persona(5, "Report", &pagina, falta_informe, &[encargo], del_informe);

    let etapas = [e1, e2, e3, e4, e5];
    let con_pagina = !matches!(pagina, LaPagina::NoEsta);
    Ok(json!({
        "format": FORMATO_ETAPAS,
        "project": p.carpeta.ruta.to_string_lossy(),
        "state_folder": p.estado.as_ref().map(|e| e.ruta.to_string_lossy()),
        "page": con_pagina.then_some(PAGINA),
        "next": toca(&etapas, con_pagina),
        "stages": etapas.iter().map(Etapa::a_json).collect::<Vec<_>>(),
        "warnings": avisos,
        "not_checked": NO_COMPROBADO,
    }))
}

#[cfg(test)]
mod pruebas {
    use super::*;

    #[test]
    fn la_pagina_se_parte_por_vales_y_el_formato_del_vale_es_uno() {
        let p = leer_pagina(
            "# P  \r\n\r\nmeta\n\n## Sign-offs\ntexto libre\n- 1 Brief: sign-off by Ale M., 2026-12-19, fingerprint 0123456789ab\n\
             - 2 Shape: no sign-off\n- otra cosa\n\n## Por dónde va\n- 5 cosas: hechas\n",
        );
        assert_eq!(p.encargo, "# P\n\nmeta");
        assert_eq!(
            p.vales,
            BTreeMap::from([
                (
                    1,
                    LineaDeVale::Vale(Vale {
                        quien: "Ale M.".into(),
                        fecha: "2026-12-19".into(),
                        huella: "0123456789ab".into(),
                    })
                ),
                (2, LineaDeVale::SinVale),
            ])
        );
        assert!(p.tiene_vales);
        let sin = leer_pagina("todo es encargo");
        assert_eq!(
            (sin.encargo.as_str(), sin.tiene_vales),
            ("todo es encargo", false)
        );
        for malo in [
            "sign_off",
            "sign-off by Ale, 2026-12-19",
            "sign-off by Ale, 19-12-2026, fingerprint 0123456789ab",
            "sign-off by Ale, 2026-12-19, fingerprint 0123456789AB",
            "sign-off by Ale, 2026-12-19, fingerprint 0123",
            "OK",
        ] {
            assert_eq!(vale_de(malo), LineaDeVale::Ilegible, "{malo}");
        }
    }

    #[test]
    fn la_huella_cambia_con_el_texto_la_ruta_el_contenido_y_lo_que_falta() {
        let f = |v: &[(&str, Option<&str>)]| {
            v.iter()
                .map(|(r, s)| {
                    let hoy = s.map_or(DeHoy::NoEsta, |s| DeHoy::Huella(s.into()));
                    (r.to_string(), hoy)
                })
                .collect::<Ficheros>()
        };
        let casos = [
            huella(&["a"], &f(&[("x", Some("1"))])),
            huella(&["b"], &f(&[("x", Some("1"))])),
            huella(&["a"], &f(&[("y", Some("1"))])),
            huella(&["a"], &f(&[("x", Some("2"))])),
            huella(&["a"], &f(&[("x", None)])),
            huella(&["a"], &f(&[])),
            huella(&[], &f(&[("x", Some("1"))])),
        ];
        assert_eq!(
            casos.iter().collect::<BTreeSet<_>>().len(),
            casos.len(),
            "{casos:?}"
        );
        assert!(casos.iter().all(|h| h.len() == HUELLA_LARGO));
    }
}
