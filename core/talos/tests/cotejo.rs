//! Ningún recibo entra en una orden sin ser el que publicó el núcleo (D-140, D-065), por la terminal: con la orden
//! genérica y con `talos lanzar`. Por MCP, `talos-mcp/tests/cotejo.rs`; con los trabajadores de verdad, las tablas de
//! `contracts/casos/`. Las órdenes son las de `core/pruebas/ordenes_recibos/` (`primera` ← `segunda` ← `tercera`) con
//! `core/pruebas/sintetico.py` de trabajador.

mod comun;

use std::path::{Path, PathBuf};
use std::time::Duration;

use comun::*;
use serde_json::{json, Value};

const ORDENES: &str = "core/pruebas/ordenes_recibos";

fn banco(nombre: &str) -> Banco {
    let ejecutor = json!({ "version": "0.1.0", "memoria_max_mb": 200, "tiempo_max_s": 60,
        "argv": ["python3", raiz_repo().join("core/pruebas/sintetico.py")] });
    let mut b = Banco::con(
        nombre,
        json!({ "formato": "talos-ejecutores/1", "turnos": 2,
                "ordenes": { "primera": ejecutor, "segunda": ejecutor, "tercera": ejecutor } }),
    );
    declaradas_en(&mut b, &raiz_repo().join(ORDENES));
    b
}

fn declaradas_en(b: &mut Banco, carpeta: &Path) {
    b.env_extra = vec![(
        "TALOS_ORDENES_EXTRA".into(),
        carpeta.to_string_lossy().into_owned(),
    )];
}

/// Las mismas declaraciones sin `x-recibo-de`: como eran antes de D-140, cuando nadie cotejaba.
fn declaraciones_de_antes(b: &Banco) -> PathBuf {
    let dir = b.dir.join("ordenes_de_antes");
    std::fs::create_dir_all(&dir).unwrap();
    for nombre in ["primera", "segunda", "tercera"] {
        let f = format!("{nombre}.json");
        let mut v = leer_json(&raiz_repo().join(ORDENES).join(&f));
        for (_, campo) in v["entrada"]["properties"].as_object_mut().unwrap() {
            campo.as_object_mut().unwrap().remove("x-recibo-de");
        }
        std::fs::write(dir.join(f), v.to_string()).unwrap();
    }
    dir
}

/// `talos <orden> … --hasta-acabar`; lo que sale por la salida estándar, tal cual.
fn pedir(b: &Banco, orden: &str, args: Value) -> (Salida, Vec<u8>) {
    let f = b.peticion_texto(&args.to_string());
    let args = [orden, f.to_str().unwrap(), "--hasta-acabar"];
    let out = b.orden(&args).output().unwrap();
    (b.talos(&args), out.stdout)
}

/// Pide `orden` y guarda su recibo en `ruta` como lo haría un agente: la salida estándar a un fichero.
fn guardar(b: &Banco, orden: &str, args: Value, ruta: &str) -> Value {
    let (s, texto) = pedir(b, orden, args);
    assert_eq!(s.codigo, 0, "{}", s.json);
    std::fs::write(b.dir.join(ruta), texto).unwrap();
    s.json
}

fn cambiar(b: &Banco, ruta: &str, destino: &str, f: impl Fn(&mut Value)) {
    let mut v = leer_json(&b.dir.join(ruta));
    f(&mut v);
    std::fs::write(b.dir.join(destino), v.to_string()).unwrap();
}

fn trabajos(b: &Banco) -> usize {
    std::fs::read_dir(b.estado.join("trabajos"))
        .unwrap()
        .count()
}

/// La petición se rechaza con `codigo`, no queda ningún trabajo nuevo y el mensaje dice cada trozo de `dice`.
fn rechaza(b: &Banco, orden: &str, args: Value, codigo: &str, dice: &[&str]) {
    let antes = trabajos(b);
    let (s, _) = pedir(b, orden, args.clone());
    assert_eq!(
        (s.codigo, s.json["codigo"].as_str()),
        (3, Some(codigo)),
        "{orden} {args}: {}",
        s.json
    );
    let mensaje = s.json["mensaje"].as_str().unwrap();
    for d in dice {
        assert!(mensaje.contains(d), "“{d}” is missing in: {mensaje}");
    }
    assert_eq!(trabajos(b), antes, "it left a half-done job");
}

#[test]
fn un_recibo_retocado_no_entra_y_el_publicado_si() {
    let b = banco("cotejo_retocado");
    guardar(&b, "primera", json!({ "etiqueta": "a" }), "r.json");
    let bueno = guardar(&b, "segunda", json!({ "recibo": "r.json" }), "s.json");
    cambiar(&b, "r.json", "forjado.json", |v| {
        v["datos"]["parametros"]["etiqueta"] = json!("b")
    });
    let dice = ["“forjado.json”", "tampered with", "Repeat `primera`"];
    rechaza(
        &b,
        "segunda",
        json!({ "recibo": "forjado.json" }),
        "recibo_retocado",
        &dice,
    );
    // `talos lanzar`, que no pasa por la declaración para armar la petición, tampoco lo deja pasar.
    let antes = trabajos(&b);
    let p = json!({ "formato": "talos-peticion/1", "orden": "segunda",
                    "entradas": [{ "papel": "de_primera", "ruta": "forjado.json" }] });
    let s = b.talos(&["lanzar", b.peticion_texto(&p.to_string()).to_str().unwrap()]);
    assert_eq!(
        (s.codigo, s.json["codigo"].as_str()),
        (3, Some("recibo_retocado"))
    );
    assert_eq!(trabajos(&b), antes);
    // Con otras claves delante y otros espacios es el mismo recibo, como en la ventana.
    let v = leer_json(&b.dir.join("r.json"));
    std::fs::write(b.dir.join("compacto.json"), v.to_string()).unwrap();
    let (s, _) = pedir(&b, "segunda", json!({ "recibo": "compacto.json" }));
    assert_eq!(s.codigo, 0, "{}", s.json);
    assert_ne!(s.json["id_trabajo"], bueno["id_trabajo"]);
    // Y lo que no es un recibo no se mira: solo los campos que lo dicen en su declaración.
    let (s, _) = pedir(&b, "segunda", json!({ "otro": "forjado.json" }));
    assert_eq!(s.codigo, 0, "{}", s.json);
}

/// El hueco de D-065 tal cual: la petición con el recibo retocado ya se aceptó una vez, antes del cotejo, y su trabajo
/// sigue guardado. La misma petición no devuelve ese resultado.
#[test]
fn lo_que_se_hizo_antes_con_un_recibo_retocado_no_se_sirve_ni_vale_para_la_siguiente() {
    let mut b = banco("cotejo_cadena");
    guardar(&b, "primera", json!({ "etiqueta": "a" }), "r.json");
    cambiar(&b, "r.json", "forjado.json", |v| {
        v["datos"]["parametros"]["etiqueta"] = json!("b")
    });
    let antes = declaraciones_de_antes(&b);
    declaradas_en(&mut b, &antes);
    guardar(
        &b,
        "segunda",
        json!({ "recibo": "forjado.json" }),
        "s_de_antes.json",
    );
    declaradas_en(&mut b, &raiz_repo().join(ORDENES));
    rechaza(
        &b,
        "segunda",
        json!({ "recibo": "forjado.json" }),
        "recibo_retocado",
        &["“forjado.json”"],
    );
    // En cadena (D-121): el recibo de `segunda` es el publicado, pero se hizo con uno que no.
    rechaza(
        &b,
        "tercera",
        json!({ "recibos": ["s_de_antes.json"] }),
        "recibo_retocado",
        &[
            "“s_de_antes.json” was made with another one that is not valid",
            "“forjado.json” has been tampered with",
            "Repeat `primera` and then `segunda`",
        ],
    );
    // Con la cadena buena, sí: y repetir un recibo en la lista no molesta.
    guardar(&b, "segunda", json!({ "recibo": "r.json" }), "s.json");
    let (s, _) = pedir(&b, "tercera", json!({ "recibos": ["s.json", "./s.json"] }));
    assert_eq!(s.codigo, 0, "{}", s.json);
    // De una lista se miran todos, no solo el primero.
    cambiar(&b, "s.json", "s_forjado.json", |v| {
        v["mensaje"] = json!("Otro.")
    });
    rechaza(
        &b,
        "tercera",
        json!({ "recibos": ["s.json", "s_forjado.json"] }),
        "recibo_retocado",
        &["“s_forjado.json”", "Repeat `segunda`,"],
    );
}

#[test]
fn un_recibo_de_otro_equipo_no_se_llama_retocado() {
    let (aqui, otro) = (banco("cotejo_aqui"), banco("cotejo_otro"));
    guardar(&aqui, "primera", json!({}), "r.json");
    guardar(&otro, "primera", json!({ "etiqueta": "x" }), "r.json");
    std::fs::copy(otro.dir.join("r.json"), aqui.dir.join("de_otro.json")).unwrap();
    let dice = [
        "is not in this state folder",
        "This does not mean it was tampered with",
        "Repeat `primera`",
    ];
    rechaza(
        &aqui,
        "segunda",
        json!({ "recibo": "de_otro.json" }),
        "recibo_sin_trabajo",
        &dice,
    );
    // Un fichero que ni siquiera es un recibo.
    for (i, texto) in ["", "{roto", "[]", "{\"id_trabajo\": \"../../x\"}", "\u{0}"]
        .iter()
        .enumerate()
    {
        let f = format!("raro{i}.json");
        std::fs::write(aqui.dir.join(&f), texto).unwrap();
        rechaza(
            &aqui,
            "segunda",
            json!({ "recibo": f }),
            "recibo_sin_trabajo",
            &["is not a receipt published by TALOS"],
        );
    }
}

#[test]
fn si_el_estado_no_se_lee_no_se_da_por_bueno_ni_por_retocado() {
    let b = banco("cotejo_sin_leer");
    let id = guardar(&b, "primera", json!({}), "r.json")["id_trabajo"]
        .as_str()
        .unwrap()
        .to_string();
    let dir = b.carpeta_trabajo(&id);
    let estado = std::fs::read(dir.join("estado.json")).unwrap();
    let recibo = std::fs::read(dir.join("recibo.json")).unwrap();
    let args = json!({ "recibo": "r.json" });
    let no_se_sabe = |dice: &str| {
        let dice = [dice, "There is no way to know whether it is right or wrong"];
        rechaza(&b, "segunda", args.clone(), "recibo_sin_contrastar", &dice)
    };
    let poner = |nombre: &str, bytes: &[u8]| {
        let _ = std::fs::remove_file(dir.join(nombre));
        std::fs::write(dir.join(nombre), bytes).unwrap();
    };
    poner("estado.json", b"{roto");
    no_se_sabe("the state of its job cannot be read");
    let mut v: Value = serde_json::from_slice(&estado).unwrap();
    v["formato"] = json!("talos-estado-interno/1");
    poner("estado.json", v.to_string().as_bytes());
    no_se_sabe("talos-estado-interno/1");
    v = serde_json::from_slice(&estado).unwrap();
    v["recibo_sha256"] = Value::Null;
    poner("estado.json", v.to_string().as_bytes());
    no_se_sabe("has not published any receipt yet");
    poner("estado.json", &estado);
    // Un `recibo.json` del trabajo que no es el que publicó el núcleo no vale de referencia, aunque sea igual al dado.
    let mut v: Value = serde_json::from_slice(&recibo).unwrap();
    v["mensaje"] = json!("Otro.");
    poner("recibo.json", v.to_string().as_bytes());
    std::fs::write(b.dir.join("r.json"), v.to_string()).unwrap();
    no_se_sabe("is not the one the core published");
    std::fs::remove_file(dir.join("recibo.json")).unwrap();
    no_se_sabe("cannot be read");
    poner("recibo.json", &recibo);
    std::fs::write(b.dir.join("r.json"), &recibo).unwrap();
    assert_eq!(pedir(&b, "segunda", args.clone()).0.codigo, 0);
}

#[test]
fn un_recibo_que_no_cabe_lo_dice() {
    let b = banco("cotejo_no_cabe");
    guardar(&b, "primera", json!({}), "r.json");
    let mut bytes = std::fs::read(b.dir.join("r.json")).unwrap();
    bytes.resize((32 << 20) + 1, b' ');
    std::fs::write(b.dir.join("r.json"), bytes).unwrap();
    rechaza(
        &b,
        "segunda",
        json!({ "recibo": "r.json" }),
        "recibo_no_cabe",
        &["“r.json”", "32 MiB"],
    );
}

/// D-141: los números largos vuelven iguales por la salida estándar. El lector de serie de `serde_json` cambia la última
/// cifra de uno de cada diez: con él, el recibo guardado por la terminal no sería igual que el publicado.
#[test]
fn el_recibo_que_sale_por_la_terminal_es_igual_que_el_publicado_tambien_con_decimales_largos() {
    let b = banco("cotejo_decimales");
    let mut x = 0.123_456_789_012_345_68_f64;
    let numeros: Vec<f64> = (0..500)
        .map(|i| {
            x = (x * 997.0 + 0.1).fract();
            (x - 0.5) * 10f64.powi(i % 12 - 6)
        })
        .collect();
    let r = guardar(&b, "primera", json!({ "numeros": numeros }), "r.json");
    assert_eq!(r["datos"]["parametros"]["numeros"], json!(numeros));
    let (s, _) = pedir(&b, "segunda", json!({ "recibo": "r.json" }));
    assert_eq!(s.codigo, 0, "{}", s.json);
}

/// Lo de arriba no ve si el núcleo deja de pedirlo: hoy ese lector lo enciende también `jsonschema`, por su cuenta.
#[test]
fn el_nucleo_pide_el_lector_de_numeros_que_no_pierde_cifras() {
    let t = std::fs::read_to_string(raiz_repo().join("core/Cargo.toml")).unwrap();
    let linea = t.lines().find(|l| l.starts_with("serde_json")).unwrap();
    assert!(linea.contains("\"float_roundtrip\""), "{linea}");
}

/// Se coteja la copia que va a leer el trabajador: mientras un hilo intercambia el bueno y el retocado con
/// `renameat2(RENAME_EXCHANGE)`, ningún trabajo se lanza con el retocado.
#[test]
fn cambiar_el_fichero_mientras_se_pide_no_cuela_el_retocado() {
    use std::sync::atomic::{AtomicBool, Ordering};
    use std::sync::Arc;
    let b = banco("cotejo_carrera");
    guardar(&b, "primera", json!({}), "r.json");
    let bueno = guardar(&b, "segunda", json!({ "recibo": "r.json" }), "s.json");
    cambiar(&b, "r.json", "forjado.json", |v| {
        v["mensaje"] = json!("Otro.")
    });
    let c = |n: &str| std::ffi::CString::new(b.dir.join(n).to_str().unwrap()).unwrap();
    let (a, z) = (c("r.json"), c("forjado.json"));
    let parar = Arc::new(AtomicBool::new(false));
    let p = parar.clone();
    let hilo = std::thread::spawn(move || {
        while !p.load(Ordering::Relaxed) {
            // SAFETY: `renameat2` con dos rutas terminadas en nulo que son nuestras.
            unsafe {
                libc::renameat2(
                    libc::AT_FDCWD,
                    a.as_ptr(),
                    libc::AT_FDCWD,
                    z.as_ptr(),
                    libc::RENAME_EXCHANGE,
                )
            };
        }
    });
    let f = b.peticion_texto(&json!({ "recibo": "r.json" }).to_string());
    let mut vistos = std::collections::BTreeMap::new();
    for _ in 0..200 {
        let s = b.talos_con_limite(&["segunda", f.to_str().unwrap()], Duration::from_secs(20));
        let que = match s.json["codigo"].as_str() {
            Some("hecho") => {
                assert_eq!(
                    s.json["id_trabajo"], bueno["id_trabajo"],
                    "the tampered one got through"
                );
                "hecho"
            }
            Some("recibo_retocado") => "recibo_retocado",
            _ => panic!("it launched another job: {}", s.json),
        };
        *vistos.entry(que).or_insert(0) += 1;
    }
    parar.store(true, Ordering::Relaxed);
    hilo.join().unwrap();
    assert_eq!(vistos.len(), 2, "the race did not happen: {vistos:?}");
}

/// `x-recibo-de` se comprueba al cargar la declaración: un campo mal marcado no se cotejaría y nadie lo vería.
#[test]
fn una_declaracion_que_marca_mal_un_recibo_no_se_carga() {
    let mut b = banco("cotejo_declaracion");
    let buena = leer_json(&raiz_repo().join(ORDENES).join("segunda.json"));
    let dir = b.dir.join("malas");
    std::fs::create_dir_all(&dir).unwrap();
    declaradas_en(&mut b, &dir);
    let mal = |v: &Value, dice: &str| {
        std::fs::write(dir.join("segunda.json"), v.to_string()).unwrap();
        let s = b.talos(&["explicar"]);
        assert_eq!(s.json["codigo"], "declaraciones_invalidas", "{}", s.json);
        let m = s.json["mensaje"].as_str().unwrap();
        assert!(m.contains(dice), "“{dice}” is missing in {m}");
    };
    // Sola en la carpeta: `primera` no está declarada.
    mal(&buena, "not a declared command");
    let mut v = buena.clone();
    let campo = v["entrada"]["properties"]["recibo"]
        .as_object_mut()
        .unwrap();
    campo.remove("x-papel");
    mal(&v, "x-papel");
    let mut v = buena.clone();
    v["entrada"]["properties"]["lista"] = json!({ "type": "array", "x-papel": "l",
        "items": { "type": "string", "x-recibo-de": "primera" } });
    mal(&v, "inside `lista`");
    let mut v = buena;
    v["entrada"]["properties"]["recibo"]["x-recibo-de"] = json!(1);
    mal(&v, "orden.schema.json");
}
