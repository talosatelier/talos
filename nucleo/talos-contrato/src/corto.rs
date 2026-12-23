//! El recibo en corto (`talos-recibo-corto/1`, D-098): lo que decide, entero; lo demás, dicho y a petición.
//!
//! Un solo recorte para todas las órdenes, guiado por el `corto` de cada declaración (`contratos/orden.schema.json`).
//! La declaración dice lo que **sale**, no lo que se queda: un campo que nadie ha nombrado va entero. Nada sale sin
//! quedar apuntado en `al_detalle`, y lo que lleve dentro un veredicto que no es «pasa» no sale aunque la declaración
//! lo mande. El recibo de verdad no se toca: esto es una lectura suya.

use std::collections::{BTreeMap, BTreeSet};

use serde::{Deserialize, Serialize};
use serde_json::{json, Map, Value};

use crate::declaracion::Orden;

pub const FORMATO_CORTO: &str = "talos-recibo-corto/1";
pub const FORMATO_DETALLE: &str = "talos-recibo-detalle/1";
/// Lo que se pide para tener el recibo entero.
pub const TODO: &str = "todo";
/// Una lista o un objeto que ocupa esto o menos se queda: decir que falta costaría lo mismo.
const CABE: usize = 60;
/// Lo que sale de todo recibo, sea de la orden que sea.
const COMUN: [&str; 3] = ["contexto", "entradas", "herramientas"];
/// Un valor igual a uno de estos dentro de una parte la deja en el corto.
const NO_ES_PASA: [&str; 4] = ["a_mirar", "falla", "no_evaluable", "rechazado"];
pub const COMO_PEDIR: &str =
    "Each name in al_detalle is a part of the whole receipt that is not whole here. Through MCP: estado with this \
     id_trabajo and `detalle` with those names (one or several), or `todo`.";

/// El `corto` de una declaración. Las rutas van con puntos, dentro de `datos`.
#[derive(Debug, Clone, Default, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Recorte {
    /// Campos de `datos` que nunca dicen si algo va mal.
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub al_detalle: Vec<String>,
    /// Listas de las que salen las filas que pasan.
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    pub filas: BTreeMap<String, Filas>,
    /// Código del recibo, o un texto que salga en lo que se queda (el `tipo` de algo a mirar…) → los umbrales que lo
    /// decidieron (`holgura_*`: los que empiezan así). Un umbral cuyo nombre sale tal cual en lo que se queda va sin
    /// apuntarlo.
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    pub umbrales: BTreeMap<String, Vec<String>>,
    /// Argumento opcional que mueve el veredicto sin ser lo que se comprueba → lo que vale si nadie lo pide (D-120).
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    pub vara: BTreeMap<String, Vara>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Vara {
    /// Un número (el del umbral del mismo nombre) o, en una frase, de dónde sale.
    pub de_serie: Value,
    /// La parte de `datos` que dice qué se pidió, si no basta con su valor: con lo pedido, no sale al detalle.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub en: Option<String>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Filas {
    /// Una fila sale si cumple alguna de estas condiciones.
    pub pasa_si: Vec<PasaSi>,
    /// Qué tienen en común las que salen, en una frase.
    pub porque: String,
    /// Los campos que se dejan de cada una de las que salen.
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub en_breve: Vec<String>,
    /// De las que salen, cuál va más justa.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub mas_justa: Option<MasJusta>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MasJusta {
    /// El número que se compara: gana el menor.
    pub campo: String,
    /// Los campos que se dejan de ella.
    pub deja: Vec<String>,
}

/// Se cumple si se cumple todo lo que lleva.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PasaSi {
    /// La fila cumple este esquema JSON.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub esquema: Option<Value>,
    /// Cada campo de la fila es un número no menor que ese umbral del mismo recibo.
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    pub al_menos: BTreeMap<String, String>,
}

impl Recorte {
    /// Lo que el esquema de la declaración no puede decir: que las rutas empiezan por un campo de `datos`, que los
    /// esquemas valen, que toda condición pide algo y que la vara son argumentos opcionales. `Err` dice qué.
    pub fn comprobar(&self, entrada: &Value, datos: &Value) -> Result<(), String> {
        for argumento in self.vara.keys() {
            let obligatorios = entrada["required"].as_array();
            if entrada["properties"].get(argumento).is_none()
                || obligatorios.is_some_and(|o| o.iter().any(|x| x == argumento))
            {
                return Err(format!(
                    "corto: `{argumento}` in vara is not an optional argument of the command"
                ));
            }
        }
        let de_la_vara = self.vara.values().filter_map(|v| v.en.as_ref());
        for ruta in self
            .al_detalle
            .iter()
            .chain(self.filas.keys())
            .chain(de_la_vara)
        {
            let campo = ruta.split('.').next().unwrap_or_default();
            if datos["properties"].get(campo).is_none() {
                return Err(format!(
                    "corto: `{ruta}` does not start with a field declared in datos"
                ));
            }
        }
        for (ruta, f) in &self.filas {
            for c in &f.pasa_si {
                if c.esquema.is_none() && c.al_menos.is_empty() {
                    return Err(format!("corto: a condition of `{ruta}` asks for nothing"));
                }
                if let Some(e) = &c.esquema {
                    jsonschema::validator_for(e).map_err(|e| {
                        format!("corto: a schema of `{ruta}` is not a valid JSON schema: {e}")
                    })?;
                }
            }
        }
        Ok(())
    }
}

/// `true` si en `v`, a cualquier nivel, hay un texto que es un veredicto distinto de «pasa».
fn lleva_algo_que_mirar(v: &Value) -> bool {
    match v {
        Value::String(s) => NO_ES_PASA.contains(&s.as_str()),
        Value::Array(l) => l.iter().any(lleva_algo_que_mirar),
        Value::Object(m) => m.values().any(lleva_algo_que_mirar),
        _ => false,
    }
}

fn textos<'a>(v: &'a Value, en: &mut BTreeSet<&'a str>) {
    match v {
        Value::String(s) => {
            en.insert(s);
        }
        Value::Array(l) => l.iter().for_each(|x| textos(x, en)),
        Value::Object(m) => m.values().for_each(|x| textos(x, en)),
        _ => {}
    }
}

fn largo(v: &Value) -> usize {
    v.to_string().len()
}

fn cuantos(v: &Value) -> usize {
    match v {
        Value::Array(l) => l.len(),
        Value::Object(m) => m.len(),
        _ => 1,
    }
}

/// Cuánto falta de cada parte: cuántos elementos no están y cuántos tiene en el recibo.
#[derive(Default)]
struct AlDetalle(BTreeMap<String, (usize, usize)>);

impl AlDetalle {
    fn a_json(&self) -> Value {
        let partes = self
            .0
            .iter()
            .map(|(parte, (faltan, de))| (parte.clone(), json!({ "faltan": faltan, "de": de })));
        Value::Object(partes.collect())
    }
}

/// El objeto que lleva el último campo de `ruta`, y ese campo; `None` si no está.
fn sitio<'a, 'r>(
    datos: &'a mut Value,
    ruta: &'r str,
) -> Option<(&'a mut Map<String, Value>, &'r str)> {
    let (padre, campo) = match ruta.rsplit_once('.') {
        Some((p, c)) => (p.split('.').try_fold(datos, |v, k| v.get_mut(k))?, c),
        None => (datos, ruta),
    };
    let m = padre.as_object_mut()?;
    m.contains_key(campo).then_some((m, campo))
}

/// Saca de `datos` una ruta de `al_detalle`, si está y no lleva nada que mirar.
fn sacar(datos: &mut Value, entero: &Value, ruta: &str, fuera: &mut AlDetalle) {
    let Some((m, campo)) = sitio(datos, ruta) else {
        return;
    };
    let v = &m[campo];
    if lleva_algo_que_mirar(v) {
        return;
    }
    if v.is_array() || v.is_object() {
        if largo(v) <= CABE {
            return;
        }
        fuera
            .0
            .insert(format!("datos.{ruta}"), (cuantos(v), cuantos(v)));
    } else {
        // Un valor suelto se cuenta en lo que lo lleva: nombrarlos uno a uno ocuparía más que ellos.
        let (nombre, de) = match ruta.rsplit_once('.') {
            Some((p, _)) => (
                format!("datos.{p}"),
                cuantos(p.split('.').fold(entero, |v, k| &v[k])),
            ),
            None => ("datos".to_string(), cuantos(entero)),
        };
        fuera.0.entry(nombre).or_insert((0, de)).0 += 1;
    }
    m.remove(campo);
}

/// Una fila con solo esos campos.
fn dejar(fila: &Value, campos: &[String]) -> Value {
    let campos = campos.iter();
    Value::Object(
        campos
            .filter_map(|k| Some((k.clone(), fila.get(k)?.clone())))
            .collect(),
    )
}

/// Una lista sin las filas que pasan: `{filas, en_breve, mas_justa, al_detalle, de, porque}`. Se queda como está si no pasa
/// ninguna o si así no ocupa menos.
fn sin_las_que_pasan(
    datos: &mut Value,
    ruta: &str,
    f: &Filas,
    umbrales: &Value,
    fuera: &mut AlDetalle,
) {
    let Some((m, campo)) = sitio(datos, ruta) else {
        return;
    };
    let Some(lista) = m[campo].as_array() else {
        return;
    };
    let condiciones: Vec<_> =
        f.pasa_si
            .iter()
            .map(|c| {
                let esquema = c.esquema.as_ref().map(|e| {
                    jsonschema::validator_for(e).expect("it was checked when the declaration was read")
                });
                (esquema, &c.al_menos)
            })
            .collect();
    let pasa = |fila: &Value| {
        !lleva_algo_que_mirar(fila)
            && condiciones.iter().any(|(esquema, al_menos)| {
                esquema.as_ref().is_none_or(|e| e.is_valid(fila))
                    && al_menos.iter().all(|(campo, umbral)| {
                        let medido = fila[campo.as_str()].as_f64();
                        let pedido = umbrales[umbral.as_str()]["valor"].as_f64();
                        medido.zip(pedido).is_some_and(|(m, p)| m >= p)
                    })
            })
    };
    let (pasan, quedan): (Vec<&Value>, Vec<&Value>) = lista.iter().partition(|fila| pasa(fila));
    if pasan.is_empty() {
        return;
    }
    let cuenta = (pasan.len(), lista.len());
    let mut corta =
        json!({ "filas": quedan, "al_detalle": cuenta.0, "de": cuenta.1, "porque": f.porque });
    if !f.en_breve.is_empty() {
        corta["en_breve"] = pasan.iter().map(|fila| dejar(fila, &f.en_breve)).collect();
    }
    if let Some(j) = &f.mas_justa {
        let numero = |fila: &Value| fila[j.campo.as_str()].as_f64();
        let justa = pasan
            .iter()
            .filter(|fila| numero(fila).is_some())
            .min_by(|a, b| {
                numero(a)
                    .partial_cmp(&numero(b))
                    .expect("a JSON carries no NaN")
            });
        if let Some(fila) = justa {
            corta["mas_justa"] = dejar(fila, &j.deja);
        }
    }
    if largo(&corta) < largo(&m[campo]) {
        fuera.0.insert(format!("datos.{ruta}"), cuenta);
        m.insert(campo.to_string(), corta);
    }
}

/// El `corto` de la declaración, si es la de la versión del recibo: con otra no se sabe qué dice cada campo.
fn recorte_de<'a>(recibo: &Value, orden: Option<&'a Orden>) -> Option<(&'a Orden, &'a Recorte)> {
    let orden = orden.filter(|o| recibo["version_orden"] == o.declaracion.version.as_str())?;
    Some((orden, orden.declaracion.corto.as_ref()?))
}

/// Lo que se pidió distinto de lo de serie, y mueve el veredicto: `{argumento, valor, de_serie, en}` por cada argumento de
/// la `vara` de la declaración (D-120). Se lee del recibo: el umbral del mismo nombre con origen `peticion`, el fichero que
/// llegó con su papel o, si no es ninguna de las dos cosas, la parte de `datos` que lo dice. `valor` falta en ese último
/// caso; `en`, si no hay más que ver.
pub fn no_de_serie(recibo: &Value, orden: &Orden) -> Vec<Value> {
    let Some((orden, recorte)) = recorte_de(recibo, Some(orden)) else {
        return vec![];
    };
    let campos = orden.campos();
    let pedido = |argumento: &str, v: &Vara| -> Option<Value> {
        let mut dicho = json!({ "argumento": argumento });
        let papel = campos
            .iter()
            .find(|c| c.nombre == argumento)
            .and_then(|c| c.papel);
        let umbral = &recibo["umbrales"][argumento];
        if let Some(papel) = papel {
            let rutas: Vec<&Value> = recibo["entradas"]
                .as_array()
                .map_or(&[][..], Vec::as_slice)
                .iter()
                .filter(|e| e["papel"] == papel)
                .map(|e| &e["ruta"])
                .collect();
            dicho["valor"] = match rutas[..] {
                [] => return None,
                [una] => una.clone(),
                _ => json!(rutas),
            };
        } else if umbral.is_object() {
            let igual = umbral["valor"] == v.de_serie
                || umbral["valor"].as_f64().is_some()
                    && umbral["valor"].as_f64() == v.de_serie.as_f64();
            if umbral["origen"] != "peticion" || igual {
                return None;
            }
            dicho["valor"] = umbral["valor"].clone();
        } else {
            let hay = recibo["datos"].pointer(&format!("/{}", v.en.as_ref()?.replace('.', "/")))?;
            if hay.is_null() || cuantos(hay) == 0 {
                return None;
            }
        }
        dicho["de_serie"] = v.de_serie.clone();
        if let Some(en) = &v.en {
            dicho["en"] = format!("datos.{en}").into();
        }
        Some(dicho)
    };
    recorte
        .vara
        .iter()
        .filter_map(|(a, v)| pedido(a, v))
        .collect()
}

/// El corto de un recibo (su JSON entero). `orden`: su declaración; con otra versión que la del recibo (o sin ella) no
/// se sabe qué se puede sacar de `datos`, y va entero. `guardado`: dónde está el recibo entero y su huella.
pub fn en_corto(recibo: &Value, orden: Option<&Orden>, guardado: Value) -> Value {
    let mut c = recibo.clone();
    let mut fuera = AlDetalle::default();
    let nada = Recorte::default();
    let recorte = recorte_de(recibo, orden).map_or(&nada, |(_, r)| r);
    let movida = orden.map(|o| no_de_serie(recibo, o)).unwrap_or_default();
    let suyo = |ruta: &str| movida.iter().any(|m| m["en"] == format!("datos.{ruta}"));
    for ruta in recorte.al_detalle.iter().filter(|r| !suyo(r)) {
        sacar(&mut c["datos"], &recibo["datos"], ruta, &mut fuera);
    }
    for (ruta, f) in &recorte.filas {
        sin_las_que_pasan(&mut c["datos"], ruta, f, &recibo["umbrales"], &mut fuera);
    }
    // Los umbrales que decidieron: los del código, los de cada cosa que se queda y los que se nombran en ella. Y
    // siempre los que cambió quien pide: mover la vara decide.
    let mut dichos = BTreeSet::new();
    textos(&c["datos"], &mut dichos);
    dichos.extend(recibo["codigo"].as_str());
    let deciden: BTreeSet<&str> = dichos
        .iter()
        .filter_map(|t| recorte.umbrales.get(*t))
        .flatten()
        .map(String::as_str)
        .collect();
    let decide = |nombre: &str| {
        dichos.contains(nombre)
            || deciden.iter().any(|d| match d.strip_suffix('*') {
                Some(empieza) => nombre.starts_with(empieza),
                None => nombre == *d,
            })
    };
    let todos = recibo["umbrales"].as_object().cloned().unwrap_or_default();
    let de = todos.len();
    let quedan: Map<String, Value> = todos
        .into_iter()
        .filter(|(nombre, u)| decide(nombre) || u["origen"] == "peticion")
        .collect();
    if quedan.len() < de {
        fuera.0.insert("umbrales".into(), (de - quedan.len(), de));
    }
    c["umbrales"] = Value::Object(quedan);
    let conocida = orden.is_some_and(|o| recibo["version_orden"] == o.declaracion.version.as_str());
    for campo in COMUN {
        if campo == "entradas" && !conocida {
            continue; // sin la declaración de su versión no se sabe si alguna movió la vara
        }
        // Una vacía (un recibo del núcleo sin entradas) no se apunta: no falta nada suyo.
        if let Some(v) = c.as_object_mut().and_then(|m| m.remove(campo)) {
            if cuantos(&v) > 0 {
                fuera.0.insert(campo.into(), (cuantos(&v), cuantos(&v)));
            }
        }
    }
    if !movida.is_empty() {
        c["no_de_serie"] = movida.into();
    }
    c["formato"] = FORMATO_CORTO.into();
    c["recibo"] = guardado;
    c["al_detalle"] = fuera.a_json();
    c["como_pedir_el_detalle"] = COMO_PEDIR.into();
    c
}

/// Las partes pedidas de un recibo: rutas con puntos desde su raíz (`umbrales`, `datos.uniones`) y, dentro de una
/// lista, una posición o un tramo con los dos extremos (`datos.uniones.0-39`). `Err` dice cuál no está y qué hay ahí.
pub fn partes(recibo: &Value, pedidas: &[String]) -> Result<Value, String> {
    let mut m = Map::new();
    for ruta in pedidas {
        m.insert(ruta.clone(), parte(recibo, ruta)?);
    }
    Ok(Value::Object(m))
}

fn parte(recibo: &Value, ruta: &str) -> Result<Value, String> {
    let mut v = recibo.clone();
    for trozo in ruta.split('.') {
        let siguiente = match &v {
            Value::Object(m) => m
                .get(trozo)
                .cloned()
                .ok_or_else(|| m.keys().cloned().collect::<Vec<_>>().join(", ")),
            Value::Array(l) => de_la_lista(l, trozo).ok_or_else(|| {
                format!(
                    "{} items: one by its position, from 0, or a range (`0-39`)",
                    l.len()
                )
            }),
            _ => Err("nothing further inside".into()),
        };
        v = siguiente.map_err(|hay| {
            format!("`{ruta}` is not a part of this receipt: `{trozo}` is not there. What is there: {hay}.")
        })?;
    }
    Ok(v)
}

fn de_la_lista(l: &[Value], trozo: &str) -> Option<Value> {
    match trozo.split_once('-') {
        None => l.get(trozo.parse::<usize>().ok()?).cloned(),
        Some((desde, hasta)) => {
            let (d, h) = (desde.parse::<usize>().ok()?, hasta.parse::<usize>().ok()?);
            (d <= h && d < l.len()).then(|| l[d..=h.min(l.len() - 1)].into())
        }
    }
}

#[cfg(test)]
mod pruebas {
    use super::*;

    fn orden(corto: Value) -> Orden {
        let archivo = |papel: &str| json!({ "type": "string", "x-papel": papel });
        let mut d = json!({
            "formato": "talos-orden/1", "nombre": "prueba", "version": "1.2.3", "descripcion": "De prueba.",
            "marcas": { "solo_lectura": true, "idempotente": true, "larga": false },
            "entrada": { "type": "object", "additionalProperties": false, "required": ["pieza"], "properties": {
                "pieza": archivo("pieza"), "tabla": archivo("tabla"), "minimo": { "type": "number" },
                "ajustes": { "type": "object" }
            } },
            "datos": { "type": "object", "properties": { "filas": {}, "como": {}, "a_mirar": {}, "nota": {},
                                                         "tabla": {} } },
            "codigos": [{ "codigo": "hecho", "veredicto": "pasa", "frase": "Hecho." }]
        });
        d["corto"] = corto;
        Orden::leer("prueba", &d.to_string()).unwrap()
    }

    fn recibo(datos: Value) -> Value {
        json!({
            "formato": "talos-recibo/1", "orden": "prueba", "version_orden": "1.2.3", "id_trabajo": "a".repeat(64),
            "veredicto": "a_mirar", "codigo": "justo", "mensaje": "Justo.", "completo": true,
            "entradas": [{ "papel": "pieza", "ruta": "p.step", "sha256": "0", "bytes": 1 }],
            "herramientas": [{ "nombre": "t", "version": "1" }],
            "umbrales": {
                "minimo": { "valor": 2, "origen": "propuesta" },
                "cerca": { "valor": 0.2, "origen": "propuesta" },
                "otro": { "valor": 9, "origen": "fuente" }
            },
            "alcance": { "medido_sobre": "nada", "no_cubre": ["todo"] },
            "contexto": { "generado": "hoy", "segundos": 1 },
            "datos": datos
        })
    }

    fn corto(datos: Value, regla: Value) -> Value {
        en_corto(&recibo(datos), Some(&orden(regla)), json!({ "ruta": "/r" }))
    }

    /// Una fila larga, para que sacarla compense.
    fn fila(id: &str, coef: Value) -> Value {
        json!({ "id": id, "coeficiente": coef, "relleno": "x".repeat(120) })
    }

    fn por_coeficiente() -> Value {
        json!({ "filas": { "filas": {
            "pasa_si": [{ "al_menos": { "coeficiente": "minimo" } }], "porque": "llegan", "en_breve": ["id"]
        } } })
    }

    #[test]
    fn salen_solo_las_filas_que_se_sabe_que_pasan() {
        let filas = json!([
            fila("bien", json!(2.0)),
            fila("baja", json!(1.99)),
            fila("sin_numero", Value::Null),
            { "id": "sin_campo", "relleno": "x".repeat(120) }
        ]);
        let c = corto(json!({ "filas": filas }), por_coeficiente());
        let l = &c["datos"]["filas"];
        assert_eq!(l["en_breve"], json!([{ "id": "bien" }]));
        assert_eq!(
            l["filas"],
            json!([filas[1], filas[2], filas[3]]),
            "lo que no llega, lo que no se sabe y lo que no lo dice se quedan enteros"
        );
        assert_eq!((&l["al_detalle"], &l["de"]), (&json!(1), &json!(4)));
        assert_eq!(
            c["al_detalle"]["datos.filas"],
            json!({ "faltan": 1, "de": 4 })
        );
    }

    #[test]
    fn una_fila_o_un_campo_con_un_veredicto_que_no_es_pasa_no_sale_aunque_lo_mande_la_declaracion()
    {
        let mut mala = fila("mala", json!(50));
        mala["detalle"] = json!([{ "veredicto": "no_evaluable" }]);
        let como = json!({ "pasos": ["x".repeat(80), { "nivel": "falla" }] });
        let mut regla = por_coeficiente();
        regla["al_detalle"] = json!(["como"]);
        let datos = json!({ "filas": [fila("bien", json!(50)), mala], "como": como });
        let c = corto(datos, regla);
        assert_eq!(c["datos"]["filas"]["filas"], json!([mala]));
        assert_eq!(c["datos"]["como"], como);
        assert!(c["al_detalle"].get("datos.como").is_none());
    }

    #[test]
    fn lo_que_nadie_ha_nombrado_se_queda_y_lo_que_sale_se_cuenta() {
        let datos = json!({
            "como": { "ajustes": { "a": "x".repeat(80), "b": 2 }, "log": "x", "nuevo": { "z": "x".repeat(80) },
                      "corto": [1, 2] },
            "nota": "n"
        });
        let regla = json!({ "al_detalle": ["como.ajustes", "como.log", "como.corto", "como.no_esta", "nota"] });
        let c = corto(datos.clone(), regla);
        assert_eq!(
            c["datos"],
            json!({ "como": { "nuevo": datos["como"]["nuevo"], "corto": [1, 2] } }),
            "lo nuevo se queda; una lista que ocupa menos que decir que falta, también"
        );
        assert_eq!(
            c["al_detalle"],
            json!({
                "contexto": { "faltan": 2, "de": 2 }, "entradas": { "faltan": 1, "de": 1 },
                "herramientas": { "faltan": 1, "de": 1 }, "umbrales": { "faltan": 3, "de": 3 },
                "datos": { "faltan": 1, "de": 2 }, "datos.como": { "faltan": 1, "de": 4 },
                "datos.como.ajustes": { "faltan": 2, "de": 2 }
            })
        );
    }

    #[test]
    fn van_los_umbrales_que_decidieron_y_se_dice_cuantos_no() {
        let regla = json!({ "umbrales": { "justo": ["min*"], "paso_justo": ["cerca"], "ninguno": ["otro"] } });
        let c = corto(json!({ "a_mirar": [{ "tipo": "paso_justo" }] }), regla);
        let van: Vec<&String> = c["umbrales"].as_object().unwrap().keys().collect();
        assert_eq!(
            van,
            ["cerca", "minimo"],
            "el del código (por cómo empieza su nombre) y el del tipo a mirar"
        );
        assert_eq!(
            c["umbrales"]["cerca"],
            json!({ "valor": 0.2, "origen": "propuesta" })
        );
        assert_eq!(c["al_detalle"]["umbrales"], json!({ "faltan": 1, "de": 3 }));
        // Y uno que se nombra tal cual en lo que se queda, sin apuntarlo en la declaración.
        let c = corto(json!({ "a_mirar": [{ "regla": "otro" }] }), json!({}));
        assert!(c["umbrales"].get("otro").is_some());
        // Quien pide ha movido la vara: eso se ve siempre, pase lo que pase.
        let mut r = recibo(json!({}));
        r["umbrales"]["otro"]["origen"] = json!("peticion");
        let c = en_corto(&r, Some(&orden(json!({}))), json!({}));
        assert_eq!(c["umbrales"], json!({ "otro": r["umbrales"]["otro"] }));
    }

    fn con_vara() -> Value {
        json!({
            "al_detalle": ["tabla", "como.ajustes"],
            "umbrales": { "justo": ["minimo"] },
            "vara": {
                "minimo": { "de_serie": 2 },
                "tabla": { "de_serie": "la de la orden", "en": "tabla" },
                "ajustes": { "de_serie": "los del proyecto", "en": "como.ajustes" }
            }
        })
    }

    #[test]
    fn lo_que_cambio_quien_pide_se_dice_con_su_valor_y_el_de_serie_y_va_entero() {
        let larga = json!([{ "material": "PLA", "valor": 390, "fuente": "x".repeat(200) }]);
        let datos = json!({ "tabla": larga, "como": { "ajustes": {}, "otro": 1 } });
        // Con lo de serie no se dice nada, y la tabla va al detalle: es la de siempre.
        let c = corto(datos.clone(), con_vara());
        assert!(c.get("no_de_serie").is_none(), "{c}");
        assert!(c["datos"].get("tabla").is_none());
        assert_eq!(
            c["al_detalle"]["datos.tabla"],
            json!({ "faltan": 1, "de": 1 })
        );
        // La tabla de quien pide: un fichero de entrada que no es el diseño.
        let con = |r: &Value| en_corto(r, Some(&orden(con_vara())), json!({}));
        let mut r = recibo(datos);
        let suya = json!({ "papel": "tabla", "ruta": "t/mia.json", "sha256": "1", "bytes": 2 });
        r["entradas"].as_array_mut().unwrap().push(suya);
        let c = con(&r);
        assert_eq!(
            c["no_de_serie"],
            json!([{ "argumento": "tabla", "valor": "t/mia.json", "de_serie": "la de la orden", "en": "datos.tabla" }])
        );
        assert_eq!(c["datos"]["tabla"], larga);
        assert!(c["al_detalle"].get("datos.tabla").is_none());
        // Un número pedido, aunque nadie diga que decidió; el mismo que el de serie no cambia nada.
        r["umbrales"]["minimo"] = json!({ "valor": 0.1, "origen": "peticion" });
        let c = con(&r);
        assert_eq!(
            c["no_de_serie"][0],
            json!({ "argumento": "minimo", "valor": 0.1, "de_serie": 2 })
        );
        assert_eq!(c["no_de_serie"].as_array().unwrap().len(), 2);
        r["umbrales"]["minimo"]["valor"] = json!(2.0);
        assert_eq!(con(&r)["no_de_serie"].as_array().unwrap().len(), 1);
        // Y lo que solo se ve en los datos del recibo.
        r["datos"]["como"]["ajustes"] = json!({ "relleno": { "nuevo": "x".repeat(80) } });
        let c = con(&r);
        assert_eq!(
            c["no_de_serie"][0],
            json!({ "argumento": "ajustes", "de_serie": "los del proyecto", "en": "datos.como.ajustes" })
        );
        assert_eq!(c["datos"]["como"], r["datos"]["como"]);
    }

    #[test]
    fn de_las_filas_que_pasan_se_dice_la_mas_justa() {
        let mut regla = por_coeficiente();
        regla["filas"]["filas"]["en_breve"] = Value::Null;
        regla["filas"]["filas"]
            .as_object_mut()
            .unwrap()
            .remove("en_breve");
        regla["filas"]["filas"]["mas_justa"] =
            json!({ "campo": "coeficiente", "deja": ["id", "coeficiente"] });
        let filas = json!([
            fila("holgada", json!(90)),
            fila("baja", json!(1)),
            fila("justa", json!(2.0000001)),
            fila("sobrada", json!(5))
        ]);
        let c = corto(json!({ "filas": filas }), regla.clone());
        assert_eq!(
            c["datos"]["filas"]["mas_justa"],
            json!({ "id": "justa", "coeficiente": 2.0000001 })
        );
        assert_eq!(c["datos"]["filas"]["filas"], json!([filas[1]]));
        // Sin ningún número entre las que salen no hay más justa que decir.
        regla["filas"]["filas"]["pasa_si"] =
            json!([{ "esquema": { "type": "object", "required": ["id"] } }]);
        let sin = corto(json!({ "filas": [fila("a", Value::Null)] }), regla);
        assert!(sin["datos"]["filas"].get("mas_justa").is_none(), "{sin}");
    }

    /// `aguanta` 0.7.0 trae de cada unión su peor fila; `sin_calcular` dice que otra no tiene número (encargo 5b, M1).
    #[test]
    fn de_aguanta_no_sale_una_union_con_algo_sin_calcular() {
        let catalogo = crate::declaracion::Catalogo::cargar(None).unwrap();
        let orden = catalogo.buscar("aguanta").unwrap();
        let union = |id: &str, coeficiente: Value, solicitacion: f64| {
            json!({ "union": id, "caso": "c", "modo": "aplastamiento", "coeficiente": coeficiente,
                    "solicitacion": solicitacion, "filas": 10, "relleno": "x".repeat(300) })
        };
        let mut tapada = union("tapada", json!(1.5), 3.0);
        tapada["sin_calcular"] = json!(2);
        // La primera de sus filas sin número no tiene nada que aguantar; otra, sí.
        let mut toda = union("toda", Value::Null, 0.0);
        toda["sin_calcular"] = json!(4);
        let uniones = json!([
            union("bien", json!(2.0), 3.0),
            tapada,
            union("quieta", Value::Null, 0.0),
            toda
        ]);
        let mut r = recibo(json!({ "uniones": uniones }));
        r["orden"] = json!("aguanta");
        r["version_orden"] = json!(orden.declaracion.version);
        r["umbrales"] = json!({ "coeficiente_min": { "valor": 1.0, "origen": "propuesta" } });
        let c = en_corto(&r, Some(orden), json!({}));
        assert_eq!(c["datos"]["uniones"]["filas"], json!([tapada, toda]), "{c}");
        assert_eq!(c["datos"]["uniones"]["al_detalle"], json!(2));
    }

    #[test]
    fn con_otra_version_de_la_orden_o_sin_declaracion_los_datos_van_enteros() {
        let datos = json!({ "filas": [fila("bien", json!(9))] });
        let mut r = recibo(datos.clone());
        // Y las entradas: no se sabe cuáles puso quien pide para mover la vara.
        let sin = en_corto(&r, None, json!({}));
        assert_eq!((&sin["datos"], &sin["entradas"]), (&datos, &r["entradas"]));
        assert!(sin["al_detalle"].get("entradas").is_none());
        r["version_orden"] = json!("1.2.2");
        let c = en_corto(&r, Some(&orden(por_coeficiente())), json!({}));
        assert_eq!(c["datos"], datos);
        assert_eq!(c["al_detalle"]["umbrales"], json!({ "faltan": 3, "de": 3 }));
    }

    #[test]
    fn una_declaracion_con_un_corto_que_no_vale_no_se_lee() {
        for (corto, dice) in [
            (json!({ "al_detalle": ["cmo.x"] }), "`cmo.x`"),
            (
                json!({ "filas": { "filas": { "pasa_si": [{ "esquema": { "type": 3 } }], "porque": "p" } } }),
                "is not a valid JSON schema",
            ),
            (
                json!({ "filas": { "filas": { "pasa_si": [{}], "porque": "p" } } }),
                "orden.schema.json",
            ),
            (json!({ "quedan": ["como"] }), "orden.schema.json"),
            (json!({ "vara": { "mnimo": { "de_serie": 1 } } }), "`mnimo`"),
            (
                json!({ "vara": { "tabla": { "de_serie": "x", "en": "tbla" } } }),
                "`tbla`",
            ),
            // Un argumento obligatorio es lo que se comprueba, no con qué vara.
            (
                json!({ "vara": { "pieza": { "de_serie": "x" } } }),
                "`pieza`",
            ),
        ] {
            let mut d = serde_json::to_value(&orden(json!({})).declaracion).unwrap();
            d["corto"] = corto.clone();
            let e = Orden::leer("prueba", &d.to_string()).unwrap_err();
            assert!(e.contains(dice), "{corto} → {e}");
        }
    }

    #[test]
    fn las_partes_se_piden_por_su_nombre_y_una_lista_por_tramos() {
        let r = recibo(json!({ "filas": [{ "id": 0 }, { "id": 1 }, { "id": 2 }] }));
        let pedir = |p: &str| partes(&r, &[p.to_string()]);
        for (p, v) in [
            ("umbrales", r["umbrales"].clone()),
            ("datos.filas", r["datos"]["filas"].clone()),
            ("datos.filas.1", json!({ "id": 1 })),
            ("datos.filas.1.id", json!(1)),
            ("datos.filas.1-9", json!([{ "id": 1 }, { "id": 2 }])),
        ] {
            assert_eq!(pedir(p).unwrap()[p], v, "{p}");
        }
        for (p, dice) in [
            ("datos.fils", "filas"),
            ("nada", "umbrales"),
            ("datos.filas.3", "3 items"),
            ("datos.filas.2-1", "3 items"),
            ("datos.filas.0.id.x", "nothing further inside"),
            ("", "datos"),
        ] {
            let e = pedir(p).unwrap_err();
            assert!(e.contains(dice), "{p} → {e}");
        }
    }
}
