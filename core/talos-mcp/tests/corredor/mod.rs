//! Corredor de una tabla de casos (`talos-casos/1`, `contracts/README.md`): corre cada caso por la terminal
//! (`talos <orden> … --hasta-acabar`) y por el MCP (`talos-mcp`, cliente por stdio, la orden y luego `estado`
//! hasta el recibo) y exige lo mismo por las dos caras: tipo de respuesta, veredicto, código, `completo` e
//! identificador de trabajo, y lo que pide `espera`. Un caso con `espera.error` es un error sin trabajo (D-027).
//! Por MCP el recibo llega en corto (D-098): se pide además el entero, que es el que se compara, y el corto se mira
//! contra él (`comun/corto.rs`: nada se pierde sin decirlo y nada que no sea «pasa» se esconde).
//! El servidor arranca con `--raiz <carpeta de los casos>` (D-029).
//!
//! Vale para cualquier orden: recibe la tabla, la carpeta de declaraciones extra (o ninguna, para las de serie),
//! el fichero de ejecutores y cómo preparar la carpeta base de cada caso. Cada cara tiene su carpeta de estado, así
//! que cada una ejecuta el trabajo de verdad (no lee el recibo que dejó la otra). Con `turnos` < 2 en los ejecutores
//! las dos caras van una detrás de otra (cada una lleva su propia cola: en paralelo correrían dos trabajos a la vez).
//!
//! **Gancho `preparar`.** Todo guion se corre como `<python> <raiz>/<guion> --salida <carpeta>`, desde `raiz`, y
//! tiene que salir con 0 e imprimir un JSON (el contrato de `test_parts/README.md`):
//! - `auxiliares` (p. ej. `test_parts/ficheros_de_casos.py`), una vez para toda la tabla en una carpeta aparte; lo que
//!   deja se copia en cada carpeta base. Lo que no pudo generar (`no_generados` de su JSON: ruta → motivo) deja «NO
//!   CORRIDO» a todo caso cuya petición lo nombra en un campo con `x-papel`, salvo los de `espera.error` (el error lo
//!   da el núcleo antes de abrir nada que la operación necesite). Los NO CORRIDOS se cuentan aparte, nunca como pasados.
//! - la `probeta` del caso, en su carpeta base; los ficheros que dice (`ficheros`, relativos a la base) van como lista
//!   en `campo_probeta` de la petición, si se da. Si su JSON trae `no_generados` (ruta relativa a la base → motivo),
//!   cuenta como lo de `auxiliares` para ese caso.

use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::time::{Duration, Instant};

use serde_json::{json, Map, Value};

use crate::comun::*;

pub mod publicar;

/// Cómo se monta la carpeta base de un caso (ver «Gancho `preparar`»).
pub struct Preparador {
    /// El Python de los guiones.
    pub python: PathBuf,
    /// Desde dónde se leen las rutas de los guiones (`probeta` de la tabla y `auxiliares`); su carpeta actual.
    pub raiz: PathBuf,
    /// Guion de los ficheros auxiliares de los casos, o ninguno.
    pub auxiliares: Option<PathBuf>,
    /// Campo de la petición que recibe los ficheros de la probeta; `None` = los nombra el caso en su `peticion`.
    pub campo_probeta: Option<String>,
}

pub struct Corredor {
    /// La tabla de casos.
    pub tabla: PathBuf,
    /// Carpeta de declaraciones (`TALOS_ORDENES_EXTRA`); `None` = solo las de `contracts/ordenes/`.
    pub declaraciones: Option<PathBuf>,
    /// El fichero de ejecutores (`talos-ejecutores/1`).
    pub ejecutores: Value,
    pub preparar: Option<Preparador>,
    /// Carpeta que se copia en la carpeta base de cada caso antes de preparar (reglas, aceptados…).
    pub plantilla: Option<PathBuf>,
    /// Lo que se mezcla con `peticion` de cada caso. `None` = el valor mínimo que cumple la entrada (como
    /// `contracts/pruebas/test_contratos.py`).
    pub peticion_base: Option<Value>,
    /// Lo más que se espera al recibo de un caso por cada cara.
    pub maximo: Duration,
    /// Carpeta en la que se crean las de las dos caras; `None` = la de las pruebas (`CARGO_TARGET_TMPDIR`).
    pub carpeta: Option<PathBuf>,
    /// Variables que reciben la terminal y el servidor además de las del banco (p. ej. `PATH`).
    pub entorno: Vec<(String, String)>,
    /// Lo más que puede tardar la tabla entera, preparación incluida; los casos que no llegan dan un fallo.
    pub tope_total: Option<Duration>,
}

/// Lo que dio una cara para un caso.
#[derive(Debug, Clone, PartialEq)]
pub enum Tipo {
    Recibo,
    Error,
    /// Otra cosa (un estado en curso tras esperar el máximo, un código de salida inesperado…).
    Otro(String),
}

#[derive(Debug, Clone)]
pub struct Cara {
    pub tipo: Tipo,
    /// El recibo entero (por MCP, el que da `estado` con `detalle: "todo"`), o lo que haya dado.
    pub json: Value,
    /// Por MCP, el recibo en corto: lo que se contesta de verdad (D-098).
    pub corto: Option<Value>,
    /// Código de salida (solo la terminal).
    pub salida: Option<i32>,
    /// La segunda vez, si el caso pide `al_repetir`.
    pub repetida: Option<Box<Cara>>,
}

impl Cara {
    fn id(&self) -> Option<&str> {
        self.json["id_trabajo"].as_str()
    }
}

/// Lo que se corrió: por caso, (id, terminal, MCP). `fallos` vacío = las dos caras dan lo que pide la tabla en los
/// casos corridos. `no_corridos`: (id, motivo) de los que no se corrieron por ninguna cara.
pub struct Informe {
    pub casos: Vec<(String, Cara, Cara)>,
    pub no_corridos: Vec<(String, String)>,
    pub fallos: Vec<String>,
}

/// `<python> <raiz>/<guion> --salida <carpeta>` desde `raiz`: su JSON (tiene que salir con 0).
fn guion(p: &Preparador, guion: &Path, carpeta: &Path, para: &str) -> Value {
    let out = Command::new(&p.python)
        .arg(p.raiz.join(guion))
        .arg("--salida")
        .arg(carpeta)
        .current_dir(&p.raiz)
        .stdin(Stdio::null())
        .output()
        .unwrap_or_else(|e| panic!("no arranca {} ({para}): {e}", p.python.display()));
    assert!(
        out.status.success(),
        "{} --salida {} ({para}) salió con {:?}: {}",
        guion.display(),
        carpeta.display(),
        out.status,
        String::from_utf8_lossy(&out.stderr)
    );
    serde_json::from_slice(&out.stdout).unwrap_or_else(|e| {
        panic!(
            "{} ({para}) no sacó JSON ({e}): {}",
            guion.display(),
            String::from_utf8_lossy(&out.stdout)
        )
    })
}

/// Lo que queda de `maximo` antes de `fin`; `None` si ya pasó.
fn plazo(fin: Option<Instant>, maximo: Duration) -> Option<Duration> {
    match fin {
        None => Some(maximo),
        Some(f) => {
            let queda = f.saturating_duration_since(Instant::now());
            (!queda.is_zero()).then(|| queda.min(maximo))
        }
    }
}

fn sin_tiempo() -> Cara {
    Cara {
        tipo: Tipo::Otro("se acabó el tope total de la tabla antes de este caso".into()),
        json: Value::Null,
        salida: None,
        corto: None,
        repetida: None,
    }
}

/// El valor más pequeño que cumple un esquema (los objetos, solo sus `required`). El mismo que
/// `valor_minimo` de `contracts/pruebas/test_contratos.py`.
pub fn valor_minimo(esquema: &Value) -> Value {
    if let Some(c) = esquema.get("const") {
        return c.clone();
    }
    if let Some(e) = esquema.get("enum").and_then(|e| e.get(0)) {
        return e.clone();
    }
    let tipo = match &esquema["type"] {
        Value::Array(l) => l
            .iter()
            .find(|t| *t != "null")
            .and_then(Value::as_str)
            .unwrap_or("null"),
        t => t.as_str().unwrap_or_default(),
    };
    match tipo {
        "string" => {
            let n = esquema["minLength"].as_u64().unwrap_or(0) as usize;
            json!(format!("{:x<n$}", "base"))
        }
        "integer" | "number" => esquema.get("minimum").cloned().unwrap_or(json!(0)),
        "boolean" => json!(false),
        "array" => {
            let n = esquema["minItems"].as_u64().unwrap_or(0);
            Value::Array((0..n).map(|_| valor_minimo(&esquema["items"])).collect())
        }
        "object" => {
            let mut m = Map::new();
            for r in esquema["required"].as_array().into_iter().flatten() {
                let k = r.as_str().unwrap();
                m.insert(k.into(), valor_minimo(&esquema["properties"][k]));
            }
            Value::Object(m)
        }
        _ => Value::Null,
    }
}

/// `peticion_base` mezclada con lo que cambia el caso (un nivel, como en `test_contratos.py`).
pub fn mezclar(base: &Value, cambios: &Value) -> Value {
    let mut m = base.as_object().cloned().unwrap_or_default();
    for (k, v) in cambios.as_object().into_iter().flatten() {
        m.insert(k.clone(), v.clone());
    }
    Value::Object(m)
}

fn copiar_carpeta(origen: &Path, destino: &Path) {
    for e in std::fs::read_dir(origen).unwrap().flatten() {
        let a = destino.join(e.file_name());
        if e.file_type().unwrap().is_dir() {
            std::fs::create_dir_all(&a).unwrap();
            copiar_carpeta(&e.path(), &a);
        } else {
            std::fs::copy(e.path(), &a).unwrap();
        }
    }
}

/// `b ⊆ a`: cada clave de `b` está en `a` con el mismo valor (recursivo en los objetos).
fn contiene(a: &Value, b: &Value) -> bool {
    match (a, b) {
        (Value::Object(a), Value::Object(b)) => b
            .iter()
            .all(|(k, v)| a.get(k).is_some_and(|x| contiene(x, v))),
        _ => a == b,
    }
}

impl Corredor {
    /// El banco de una cara: su carpeta de estado, el fichero de ejecutores y las declaraciones.
    fn banco(&self, nombre: &str) -> Banco {
        let mut b = match &self.carpeta {
            Some(c) => Banco::en(c, nombre, self.ejecutores.clone()),
            None => Banco::con(nombre, self.ejecutores.clone()),
        };
        b.env_extra = self
            .declaraciones
            .iter()
            .map(|d| {
                (
                    "TALOS_ORDENES_EXTRA".to_string(),
                    d.to_string_lossy().into_owned(),
                )
            })
            .chain(self.entorno.iter().cloned())
            .collect();
        b
    }

    /// La carpeta base de un caso, preparada (plantilla, copia de `auxiliares` y probeta), los ficheros de su
    /// probeta, relativos a la base, y lo que la probeta no pudo generar (`no_generados` de su JSON, o nada).
    pub fn preparar_caso(
        &self,
        dir: &Path,
        caso: &Value,
        auxiliares: Option<&Path>,
    ) -> (PathBuf, Vec<String>, Map<String, Value>) {
        let id = caso["id"].as_str().unwrap();
        let base = dir.join("casos").join(id);
        std::fs::create_dir_all(&base).unwrap();
        for p in self.plantilla.as_deref().into_iter().chain(auxiliares) {
            copiar_carpeta(p, &base);
        }
        let mut ficheros = vec![];
        let mut no_generados = Map::new();
        if let Some(probeta) = caso["probeta"].as_str() {
            let p = self.preparar.as_ref().unwrap_or_else(|| {
                panic!("el caso «{id}» trae probeta ({probeta}) y el corredor no tiene preparador")
            });
            let r = guion(
                p,
                Path::new(probeta),
                &base,
                &format!("la probeta de «{id}»"),
            );
            for f in r["ficheros"]
                .as_array()
                .unwrap_or_else(|| panic!("la probeta de «{id}» no dice sus ficheros: {r}"))
            {
                let f = Path::new(f.as_str().unwrap());
                ficheros.push(
                    f.strip_prefix(&base)
                        .unwrap_or(f)
                        .to_string_lossy()
                        .into_owned(),
                );
            }
            if let Some(no) = r.get("no_generados") {
                no_generados = no.as_object().cloned().unwrap_or_else(|| {
                    panic!("la probeta de «{id}» da no_generados que no es un objeto: {r}")
                });
            }
        }
        (base, ficheros, no_generados)
    }

    /// Por la terminal: `talos <orden> <argumentos> --hasta-acabar`, desde la carpeta base.
    pub fn por_terminal(
        b: &Banco,
        orden: &str,
        args: &Value,
        base: &Path,
        maximo: Duration,
    ) -> Cara {
        let fichero = b.dir.join(format!(
            "args-{}.json",
            base.file_name().unwrap().to_string_lossy()
        ));
        std::fs::write(&fichero, args.to_string()).unwrap();
        let mut c = b.orden_talos(&[orden, fichero.to_str().unwrap(), "--hasta-acabar"], base);
        // La salida va a un fichero y no a una tubería: un recibo de más de 64 KB (el de `aguanta` de la rodilla ocupa
        // ~80 KB) llenaba la tubería mientras se esperaba al proceso, y talos se quedaba bloqueado escribiéndolo.
        let fichero_salida = b.dir.join(format!(
            "salida-{}.json",
            base.file_name().unwrap().to_string_lossy()
        ));
        let mut hijo = c
            .stdout(std::fs::File::create(&fichero_salida).unwrap())
            .spawn()
            .expect("no arranca talos");
        let inicio = Instant::now();
        while hijo.try_wait().unwrap().is_none() {
            if inicio.elapsed() > maximo {
                let _ = hijo.kill();
                let _ = hijo.wait();
                return Cara {
                    tipo: Tipo::Otro(format!("la terminal no acabó en {maximo:?}")),
                    json: Value::Null,
                    salida: None,
                    corto: None,
                    repetida: None,
                };
            }
            std::thread::sleep(Duration::from_millis(10));
        }
        let estado = hijo.wait().unwrap();
        let texto = std::fs::read(&fichero_salida).unwrap_or_default();
        let json: Value = serde_json::from_slice(&texto).unwrap_or(Value::Null);
        validar_salida(&json);
        let salida = estado.code();
        let tipo = match (salida, json["formato"].as_str(), json["estado"].as_str()) {
            (Some(0..=2), Some("talos-recibo/1"), _) => Tipo::Recibo,
            (Some(3), Some("talos-estado/1"), Some("error")) => Tipo::Error,
            otro => Tipo::Otro(format!("{otro:?}")),
        };
        Cara {
            tipo,
            json,
            salida,
            corto: None,
            repetida: None,
        }
    }

    /// Por el MCP: la herramienta de la orden y luego `estado` hasta el recibo.
    pub fn por_mcp(
        s: &mut ClienteMcp,
        orden: &str,
        args: &Value,
        base: Option<&Path>,
        maximo: Duration,
    ) -> Cara {
        let mut a = args.as_object().cloned().unwrap_or_default();
        if let Some(base) = base {
            a.insert("carpeta_base".into(), json!(base));
        }
        a.entry("esperar_s").or_insert(json!(25));
        let r = s.llamar_hasta_recibo(orden, Value::Object(a), maximo);
        let tipo = match (r.es_error, r.es_recibo(), r.json["estado"].as_str()) {
            (false, true, _) => Tipo::Recibo,
            (true, false, Some("error")) => Tipo::Error,
            otro => Tipo::Otro(format!("{otro:?}")),
        };
        let (json, corto) = match tipo {
            Tipo::Recibo => {
                let entero = s.recibo_entero(r.json["id_trabajo"].as_str().unwrap_or_default());
                (entero, Some(r.json))
            }
            _ => (r.json, None),
        };
        Cara {
            tipo,
            json,
            salida: None,
            corto,
            repetida: None,
        }
    }

    /// Corre la tabla entera por las dos caras.
    pub fn correr(&self) -> Informe {
        let tabla = leer_json(&self.tabla);
        assert_eq!(
            tabla["formato"],
            "talos-casos/1",
            "{}",
            self.tabla.display()
        );
        let orden = tabla["orden"].as_str().unwrap().to_string();
        let catalogo = talos_contrato::Catalogo::cargar(self.declaraciones.as_deref()).unwrap();
        let declarada = catalogo
            .buscar(&orden)
            .unwrap_or_else(|| panic!("la orden «{orden}» de la tabla no está declarada"));
        let decl = &declarada.declaracion;
        let base_peticion = self
            .peticion_base
            .clone()
            .unwrap_or_else(|| valor_minimo(&decl.entrada));
        let casos = tabla["casos"].as_array().unwrap().clone();
        let fin = self.tope_total.map(|t| Instant::now() + t);
        // Los campos que son ficheros (`x-papel`, D-032: solo de primer nivel).
        let rutas_en = |args: &Value, k: &str| match &args[k] {
            Value::String(s) => vec![s.clone()],
            Value::Array(l) => l
                .iter()
                .filter_map(|x| x.as_str().map(String::from))
                .collect(),
            _ => vec![],
        };
        let papeles: Vec<String> = decl.entrada["properties"]
            .as_object()
            .into_iter()
            .flatten()
            .filter(|(_, v)| v.get("x-papel").is_some())
            .map(|(k, _)| k.clone())
            .collect();

        let terminal = self.banco("talos-corredor-terminal");
        let mut mcp = self.banco("talos-corredor-mcp");
        // Las carpetas base de los casos cuelgan de aquí: es la raíz del servidor (D-029).
        let casos_dir = terminal.dir.join("casos");
        std::fs::create_dir_all(&casos_dir).unwrap();
        mcp.raices = vec![casos_dir];
        let (auxiliares, no_generados) = match self
            .preparar
            .as_ref()
            .and_then(|p| p.auxiliares.as_ref().map(|g| (p, g)))
        {
            None => (None, Map::new()),
            Some((p, g)) => {
                let d = terminal.dir.join("auxiliares");
                std::fs::create_dir_all(&d).unwrap();
                let r = guion(p, g, &d, "los ficheros auxiliares de los casos");
                let no = r["no_generados"]
                    .as_object()
                    .cloned()
                    .unwrap_or_else(|| panic!("{} no dice no_generados: {r}", g.display()));
                (Some(d), no)
            }
        };
        let campo_probeta = self.preparar.as_ref().and_then(|p| p.campo_probeta.clone());
        let mut llamadas: Vec<(Value, Value, PathBuf)> = Vec::new();
        let mut no_corridos = Vec::new();
        for c in &casos {
            let (base, ficheros, de_la_probeta) =
                self.preparar_caso(&terminal.dir, c, auxiliares.as_deref());
            let mut args = base_peticion.clone();
            if let (Some(campo), false) = (&campo_probeta, ficheros.is_empty()) {
                args[campo.as_str()] = json!(ficheros);
            }
            let args = mezclar(&args, &c["peticion"]);
            let faltan: Vec<String> = if c["espera"].get("error").is_some() {
                vec![]
            } else {
                papeles
                    .iter()
                    .flat_map(|k| rutas_en(&args, k))
                    .filter_map(|r| {
                        no_generados
                            .get(&r)
                            .or_else(|| de_la_probeta.get(&r))
                            .map(|m| format!("{r}: {}", m.as_str().unwrap_or_default()))
                    })
                    .collect()
            };
            if faltan.is_empty() {
                let recibos: Vec<String> = declarada
                    .campos()
                    .iter()
                    .filter(|f| f.recibo_de.is_some())
                    .flat_map(|f| rutas_en(&args, f.nombre))
                    .collect();
                publicar::publicar(
                    &base,
                    &terminal.dir.join("casos/.publicados"),
                    &recibos,
                    &[&terminal.estado, &mcp.estado],
                    &catalogo,
                );
                publicar::retocar(&base, &c["retoca"]);
                llamadas.push((c.clone(), args, base));
            } else {
                no_corridos.push((c["id"].as_str().unwrap().to_string(), faltan.join("; ")));
            }
        }
        let maximo = self.maximo;
        let paralelo = self.ejecutores["turnos"].as_u64().unwrap_or(1) >= 2;
        let caras_de_terminal = move |terminal: &Banco, o: &str, l: &[(Value, Value, PathBuf)]| {
            l.iter()
                .map(|(caso, args, base)| {
                    let Some(m) = plazo(fin, maximo) else {
                        return sin_tiempo();
                    };
                    let mut cara = Corredor::por_terminal(terminal, o, args, base, m);
                    if caso["espera"].get("al_repetir").is_some() {
                        cara.repetida = Some(Box::new(match plazo(fin, maximo) {
                            Some(m) => Corredor::por_terminal(terminal, o, args, base, m),
                            None => sin_tiempo(),
                        }));
                    }
                    cara
                })
                .collect::<Vec<Cara>>()
        };
        let (o, l) = (orden.clone(), llamadas.clone());
        let (en_terminal, en_serie) = if paralelo {
            let hilo = std::thread::spawn(move || {
                let caras = caras_de_terminal(&terminal, &o, &l);
                (terminal, caras)
            });
            (Some(hilo), None)
        } else {
            let caras = caras_de_terminal(&terminal, &o, &l);
            (None, Some((terminal, caras)))
        };
        let mut s = mcp.servidor();
        let caras_mcp: Vec<Cara> = llamadas
            .iter()
            .map(|(caso, args, base)| {
                let Some(m) = plazo(fin, maximo) else {
                    return sin_tiempo();
                };
                let mut cara = Corredor::por_mcp(&mut s, &orden, args, Some(base), m);
                if caso["espera"].get("al_repetir").is_some() {
                    cara.repetida = Some(Box::new(match plazo(fin, maximo) {
                        Some(m) => Corredor::por_mcp(&mut s, &orden, args, Some(base), m),
                        None => sin_tiempo(),
                    }));
                }
                cara
            })
            .collect();
        drop(s);
        let (terminal, caras_terminal) = match (en_terminal, en_serie) {
            (Some(hilo), _) => hilo.join().expect("la cara de terminal entró en pánico"),
            (None, hecho) => hecho.unwrap(),
        };

        let mut fallos = Vec::new();
        let mut resultado = Vec::new();
        for (((caso, _, _), t), m) in llamadas.iter().zip(caras_terminal).zip(caras_mcp) {
            let id = caso["id"].as_str().unwrap().to_string();
            comprobar_caso(&id, &caso["espera"], &t, &m, &mut fallos);
            if let Some(corto) = &m.corto {
                let mal = comprobar_corto(&m.json, corto);
                fallos.extend(mal.into_iter().map(|f| format!("{id} (en corto): {f}")));
                // La operación de prueba no tiene vara: sus argumentos dicen qué recibo tiene que dar.
                if orden != "operacion_falsa" {
                    fallos.extend(vara_callada(&id, &caso["peticion"], corto));
                }
                guardar(&orden, &id, &m.json, corto);
            }
            resultado.push((id, t, m));
        }
        for (id, t, m) in &resultado {
            let caso = casos.iter().find(|c| c["id"] == id.as_str()).unwrap();
            if let Some(otro) = caso["espera"]["id_distinto_de"].as_str() {
                match resultado.iter().find(|(i, _, _)| i == otro) {
                    None if no_corridos.iter().any(|(i, _)| i == otro) => fallos.push(format!(
                        "{id}: id_distinto_de «{otro}», que no se corrió: no se puede comparar"
                    )),
                    None => fallos.push(format!(
                        "{id}: id_distinto_de «{otro}», que no es un caso de la tabla"
                    )),
                    Some((_, ot, om)) => {
                        for (cara, a, b) in [("terminal", t, ot), ("MCP", m, om)] {
                            if a.id().is_none() || a.id() == b.id() {
                                fallos.push(format!(
                                    "{id} ({cara}): el id {:?} no es distinto del de «{otro}»",
                                    a.id()
                                ));
                            }
                        }
                    }
                }
            }
        }
        drop(terminal);
        drop(mcp);
        Informe {
            casos: resultado,
            no_corridos,
            fallos,
        }
    }
}

/// Con `TALOS_PRUEBAS_RECIBOS=<carpeta>`, deja ahí el recibo entero y el corto de cada caso, para mirarlos.
fn guardar(orden: &str, id: &str, entero: &Value, corto: &Value) {
    let Some(dir) = std::env::var_os("TALOS_PRUEBAS_RECIBOS").map(PathBuf::from) else {
        return;
    };
    std::fs::create_dir_all(&dir).unwrap();
    for (nombre, v) in [("entero", entero), ("corto", corto)] {
        std::fs::write(
            dir.join(format!("{orden}.{id}.{nombre}.json")),
            v.to_string(),
        )
        .unwrap();
    }
}

/// Argumentos opcionales que no mueven el veredicto, de las cinco órdenes: son lo que se comprueba o solo se apuntan.
const SIN_VARA: [&str; 7] = [
    "capas",
    "ciclos",
    "fichas",
    "horas_sosteniendo",
    "impresion",
    "malla",
    "temperatura_c",
];

/// Lo que el caso cambia de lo de serie y el corto no dice (D-120), mirado desde la petición: los obligatorios y los de
/// `SIN_VARA` no cuentan, y todo lo demás, sí.
fn vara_callada(id: &str, peticion: &Value, corto: &Value) -> Vec<String> {
    let obligatorios = [
        "cargas",
        "conjunto",
        "impresiones",
        "medidas",
        "piezas",
        "proyecto",
        "simulacion",
        "solido",
        "solidos",
    ];
    let dichos: Vec<&Value> = corto["no_de_serie"]
        .as_array()
        .into_iter()
        .flatten()
        .collect();
    let pedidos = peticion.as_object().into_iter().flatten();
    pedidos
        .filter(|(k, _)| !obligatorios.contains(&k.as_str()) && !SIN_VARA.contains(&k.as_str()))
        .filter(|(k, v)| {
            let Some(dicho) = dichos.iter().find(|d| d["argumento"] == k.as_str()) else {
                // Lo que se rechaza no llega a usarlo: no hay veredicto que mover.
                return corto["veredicto"] != "rechazado";
            };
            // El valor, o la parte del recibo que lo dice.
            let mismo =
                dicho["valor"] == **v || v.is_number() && dicho["valor"].as_f64() == v.as_f64();
            !mismo && dicho["en"].is_null() || dicho["de_serie"].is_null()
        })
        .map(|(k, v)| format!("{id} (en corto): se pidió {k} = {v} y no se dice: {dichos:?}"))
        .collect()
}

/// Lo que pide `espera` y que las dos caras den lo mismo. Con `espera.error`, un error sin trabajo con ese código
/// (terminal: salida 3; MCP: `isError`); sin él, un recibo.
fn comprobar_caso(id: &str, espera: &Value, t: &Cara, m: &Cara, fallos: &mut Vec<String>) {
    let mut fallo = |m: String| fallos.push(format!("{id}: {m}"));
    if t.tipo != m.tipo {
        fallo(format!(
            "tipo de respuesta: terminal {:?}, MCP {:?}",
            t.tipo, m.tipo
        ));
    }
    for (cara, c) in [("terminal", t), ("MCP", m)] {
        match (espera.get("error"), &c.tipo) {
            (Some(e), Tipo::Error) if &c.json["codigo"] == e => {}
            (Some(e), _) => fallo(format!(
                "{cara}: la tabla espera el error {e} y dio {:?} {}",
                c.tipo, c.json
            )),
            (None, Tipo::Recibo) => {}
            (None, _) => fallo(format!(
                "{cara}: la tabla espera un recibo y dio {:?} {}",
                c.tipo, c.json
            )),
        }
        for campo in ["veredicto", "codigo", "completo"] {
            if let Some(e) = espera.get(campo) {
                if &c.json[campo] != e {
                    fallo(format!(
                        "{cara}: {campo} {} y la tabla espera {e}",
                        c.json[campo]
                    ));
                }
            }
        }
        if let Some(d) = espera.get("datos_contiene") {
            if !contiene(&c.json["datos"], d) {
                fallo(format!("{cara}: datos {} no contiene {d}", c.json["datos"]));
            }
        }
        if let Some(rep) = espera.get("al_repetir") {
            match &c.repetida {
                None => fallo(format!("{cara}: no se repitió")),
                Some(r) => {
                    if rep["mismo_id"] == true && r.id() != c.id() {
                        fallo(format!(
                            "{cara}: al repetir, otro id ({:?} frente a {:?})",
                            r.id(),
                            c.id()
                        ));
                    }
                    let relanzado =
                        r.json["contexto"]["generado"] != c.json["contexto"]["generado"];
                    if rep.get("relanzado").and_then(Value::as_bool) == Some(!relanzado) {
                        fallo(format!(
                            "{cara}: al repetir, relanzado = {relanzado} y la tabla espera {}",
                            rep["relanzado"]
                        ));
                    }
                    if rep["relanzado"] == false && r.json != c.json {
                        fallo(format!("{cara}: al repetir, el recibo no es el guardado"));
                    }
                }
            }
        }
    }
    if let Some(s) = espera.get("salida").and_then(Value::as_i64) {
        if t.salida != Some(s as i32) {
            fallo(format!(
                "terminal: salida {:?} y la tabla espera {s}",
                t.salida
            ));
        }
    }
    // Con la misma petición, el mismo trabajo por las dos caras; y el mismo veredicto y código.
    for campo in ["id_trabajo", "veredicto", "codigo", "completo"] {
        if t.json[campo] != m.json[campo] {
            fallo(format!(
                "{campo}: terminal {} y MCP {}",
                t.json[campo], m.json[campo]
            ));
        }
    }
}
