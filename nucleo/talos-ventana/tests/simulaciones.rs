//! §9 contra el binario de verdad: la lista de simulaciones de un conjunto, sus datos por huella, `al_dia`, cada forma
//! de estar mal formada (no sale y avisa) y las reglas de siempre (clave, `Host`, `Origin`, solo GET, nada escribe),
//! también las de §8 que estas dos rutas heredan de sus hermanas (`/recibos` y `/mallas/{id}`): plazas, plazo de
//! salida, topes de lo leído, registro y corte de lo que cambia al mandarse.

mod comun;

use std::collections::BTreeMap;
use std::io::{Read, Seek, SeekFrom, Write};
use std::net::TcpStream;
use std::path::Path;
use std::time::{Duration, Instant};

use comun::*;
use serde_json::{json, Value};
use sha2::{Digest, Sha256};

/// Un PNG de 1×1 de verdad.
const PNG: &[u8] = &[
    0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A, 0x00, 0x00, 0x00, 0x0D, 0x49, 0x48, 0x44, 0x52,
    0x00, 0x00, 0x00, 0x01, 0x00, 0x00, 0x00, 0x01, 0x08, 0x06, 0x00, 0x00, 0x00, 0x1F, 0x15, 0xC4,
    0x89, 0x00, 0x00, 0x00, 0x0D, 0x49, 0x44, 0x41, 0x54, 0x78, 0x9C, 0x63, 0x00, 0x01, 0x00, 0x00,
    0x05, 0x00, 0x01, 0x0D, 0x0A, 0x2D, 0xB4, 0x00, 0x00, 0x00, 0x00, 0x49, 0x45, 0x4E, 0x44, 0xAE,
    0x42, 0x60, 0x82,
];

fn f32s(v: &[f32]) -> Vec<u8> {
    v.iter().flat_map(|x| x.to_le_bytes()).collect()
}

fn u32s(v: &[u32]) -> Vec<u8> {
    v.iter().flat_map(|x| x.to_le_bytes()).collect()
}

/// Los ficheros de datos de una simulación de un tetraedro (4 vértices, 4 triángulos), como los de E0.
fn datos_del_tetraedro() -> Vec<(&'static str, Vec<u8>)> {
    vec![
        (
            "vertices.f32",
            f32s(&[
                0.0, 0.0, 0.0, 10.0, 0.0, 0.0, 0.0, 10.0, 0.0, 0.0, 0.0, 10.0,
            ]),
        ),
        (
            "triangulos.u32",
            u32s(&[0, 2, 1, 0, 1, 3, 0, 3, 2, 1, 2, 3]),
        ),
        (
            "von_mises.f32",
            f32s(&[0.009_759_366, 1.5, 3.25, 9.843_034]),
        ),
        (
            "desplazamiento_xyz.f32",
            f32s(&[
                0.0, 0.0, 0.0, 0.001, 0.0, 0.002, 0.0, 0.0, 0.0, 0.003_34, -0.000_04, 0.009_99,
            ]),
        ),
        ("vista.png", PNG.to_vec()),
    ]
}

/// El `simulacion.json` de una simulación válida de la mano, escrito como lo escribe Python (`json.dump` con
/// `indent=1` y `ensure_ascii=False`): textos con acentos y comillas «», un decimal con 17 cifras, `1e-05`, un entero de
/// 30 cifras y `-0.0` (lo que no puede salir retocado), y un campo de más (`registro`) que no se sirve.
fn texto_valido(id: &str, pieza_sha256: &str) -> String {
    format!(
        r#"{{
 "formato": "talos-simulacion/1",
 "id": "{id}",
 "tipo": "elementos_finitos",
 "titulo": "Tensiones en la mano «de prueba»",
 "conjunto": "brazo_y_mano",
 "pieza": "mano",
 "pieza_sha256": "{pieza_sha256}",
 "generado": "2026-12-04T22:26:49+01:00",
 "programas": [
  {{"nombre": "gmsh", "version": "4.15.2", "licencia": "GPL-2.0-or-later"}},
  {{"nombre": "scikit-fem", "version": "12.0.2", "licencia": "BSD-3-Clause"}}
 ],
 "supuestos": ["10 N hacia arriba en la punta (supuesto)", "PLA macizo e isótropo, E = 3500 MPa (supuesto)"],
 "no_cubre": ["Una pieza impresa por capas no es maciza ni isótropa.", "Nada de esto es real: es una prueba."],
 "comprobacion": {{"texto": "Voladizo contra su fórmula", "error_pct": 0.25824992052822238}},
 "numeros": [
  {{"nombre": "von Mises máximo", "valor": 9.843033790588379, "unidad": "MPa", "nota": "en la punta"}},
  {{"nombre": "residuo", "valor": 1e-05, "unidad": "", "nota": "como lo escribe Python"}},
  {{"nombre": "entero largo", "valor": 123456789012345678901234567890, "unidad": "", "nota": "con sus cifras"}},
  {{"nombre": "menos cero", "valor": -0.0, "unidad": "mm", "nota": ""}}
 ],
 "malla": {{"sistema": "pieza", "unidad": "mm", "n_vertices": 4, "n_triangulos": 4,
           "vertices": "vertices.f32", "triangulos": "triangulos.u32"}},
 "campos": [
  {{"id": "von_mises", "nombre": "Tensión de von Mises", "unidad": "MPa", "componentes": 1,
    "fichero": "von_mises.f32", "min": 0.00975936558097601, "max": 9.843033790588379, "tope_escala": 3.5}},
  {{"id": "desplazamiento", "nombre": "Desplazamiento", "unidad": "mm", "componentes": 3,
    "fichero": "desplazamiento_xyz.f32", "min": 0.0, "max": 0.010531879961490631}}
 ],
 "imagenes": [{{"fichero": "vista.png", "titulo": "Vista de lado"}}],
 "registro": {{"de_mas": true}}
}}
"#
    )
}

/// Escribe en `simulaciones/<id>/` los datos del tetraedro y su `simulacion.json` (de la mano, al día) y devuelve el
/// texto del JSON.
fn escribir_valida(e: &Escenario, id: &str) -> String {
    for (nombre, bytes) in datos_del_tetraedro() {
        e.escribir(&format!("simulaciones/{id}/{nombre}"), &bytes);
    }
    let texto = texto_valido(id, &e.huella("piezas/mano.stl"));
    e.escribir(
        &format!("simulaciones/{id}/simulacion.json"),
        texto.as_bytes(),
    );
    texto
}

/// Como [`escribir_valida`], pero el JSON pasa por `f` (y se escribe con `serde_json`).
fn escribir_cambiada(e: &Escenario, id: &str, f: impl FnOnce(&mut Value)) {
    let mut v: Value = serde_json::from_str(&escribir_valida(e, id)).unwrap();
    f(&mut v);
    e.escribir_json(&format!("simulaciones/{id}/simulacion.json"), &v);
}

fn lista(s: &Servidor, conjunto: &str) -> Value {
    let v = s.json(&format!("/api/v1/simulaciones?conjunto={conjunto}"));
    validar("simulaciones", &v);
    v
}

fn ids(lista: &Value) -> Vec<String> {
    lista["simulaciones"]
        .as_array()
        .unwrap()
        .iter()
        .map(|s| s["id"].as_str().unwrap().to_string())
        .collect()
}

/// Los avisos de la lista por ruta: (código, texto).
fn avisos(lista: &Value) -> BTreeMap<String, (String, String)> {
    lista["avisos"]
        .as_array()
        .unwrap()
        .iter()
        .map(|a| {
            (
                a["ruta"].as_str().unwrap().to_string(),
                (
                    a["codigo"].as_str().unwrap().to_string(),
                    a["texto"].as_str().unwrap().to_string(),
                ),
            )
        })
        .collect()
}

/// Las huellas de datos que da una simulación de la lista (malla, campos, imágenes).
fn huellas_de(sim: &Value) -> Vec<String> {
    let mut h = Vec::new();
    if sim["malla"].is_object() {
        h.push(sim["malla"]["vertices"]["id"].as_str().unwrap().to_string());
        h.push(
            sim["malla"]["triangulos"]["id"]
                .as_str()
                .unwrap()
                .to_string(),
        );
    }
    for c in sim["campos"].as_array().unwrap() {
        h.push(c["datos"]["id"].as_str().unwrap().to_string());
    }
    for i in sim["imagenes"].as_array().unwrap() {
        h.push(i["datos"]["id"].as_str().unwrap().to_string());
    }
    h
}

#[test]
fn el_fichero_de_una_simulacion_valida_cumple_su_esquema() {
    let v: Value = serde_json::from_str(&texto_valido("sim", &"a".repeat(64))).unwrap();
    validar("simulacion", &v);
}

#[test]
fn una_simulacion_valida_sale_entera_al_dia_y_con_sus_textos_y_numeros_tal_cual() {
    let (e, _) = Escenario::de_prueba("sim-valida");
    escribir_valida(&e, "tensiones_mano");
    let s = arrancar_en(&e);
    let r = s.get("/api/v1/simulaciones?conjunto=brazo_y_mano");
    assert_eq!(r.estado, 200, "{}", r.texto());
    let l = lista(&s, "brazo_y_mano");
    assert_eq!(l["formato"], "talos-ventana-simulaciones/1");
    assert_eq!(l["conjunto"], "brazo_y_mano");
    assert_eq!(l["avisos"], json!([]), "{l}");
    assert_eq!(ids(&l), ["tensiones_mano"]);
    let sim = &l["simulaciones"][0];
    assert_eq!(sim["tipo"], "elementos_finitos");
    assert_eq!(sim["titulo"], "Tensiones en la mano «de prueba»");
    assert_eq!(sim["pieza"], "mano");
    assert_eq!(sim["generado"], "2026-12-04T22:26:49+01:00");
    assert_eq!(sim["al_dia"], true);
    assert_eq!(sim["programas"][1]["licencia"], "BSD-3-Clause");
    assert_eq!(
        sim["supuestos"][1],
        "PLA macizo e isótropo, E = 3500 MPa (supuesto)"
    );
    assert_eq!(sim["no_cubre"].as_array().unwrap().len(), 2);
    assert_eq!(sim["comprobacion"]["texto"], "Voladizo contra su fórmula");
    assert_eq!(sim["numeros"][0]["nombre"], "von Mises máximo");
    // La malla, con la huella y el tamaño de cada fichero.
    let datos: BTreeMap<&str, Vec<u8>> = datos_del_tetraedro().into_iter().collect();
    let dato = |nombre: &str| json!({ "id": sha256(&datos[nombre]), "bytes": datos[nombre].len() });
    assert_eq!(
        sim["malla"],
        json!({ "sistema": "pieza", "unidad": "mm", "n_vertices": 4, "n_triangulos": 4,
                "vertices": dato("vertices.f32"), "triangulos": dato("triangulos.u32") })
    );
    assert_eq!(sim["campos"][0]["id"], "von_mises");
    assert_eq!(sim["campos"][0]["componentes"], 1);
    assert_eq!(sim["campos"][0]["tope_escala"], 3.5);
    assert_eq!(sim["campos"][0]["datos"], dato("von_mises.f32"));
    assert_eq!(sim["campos"][1]["componentes"], 3);
    assert_eq!(sim["campos"][1]["tope_escala"], Value::Null);
    assert_eq!(sim["campos"][1]["datos"], dato("desplazamiento_xyz.f32"));
    assert_eq!(
        sim["imagenes"],
        json!([{ "titulo": "Vista de lado", "datos": dato("vista.png") }])
    );
    // Los números de quien simuló salen con sus bytes, sin pasar por un decimal de 64 bits.
    let texto = r.texto();
    for cifras in [
        "0.25824992052822238",
        "1e-05",
        "123456789012345678901234567890",
        "-0.0",
        "0.00975936558097601",
        "0.010531879961490631",
    ] {
        assert!(texto.contains(cifras), "falta {cifras} en {texto}");
    }
    // Lo que no es del contrato no se sirve.
    assert!(!texto.contains("de_mas"), "{texto}");
    assert!(
        !texto.contains("vertices.f32"),
        "los nombres de fichero no salen: {texto}"
    );
}

#[test]
fn los_datos_de_una_simulacion_bajan_por_su_huella_y_son_sus_bytes() {
    let (e, _) = Escenario::de_prueba("sim-datos");
    escribir_valida(&e, "tensiones_mano");
    let s = arrancar_en(&e);
    let l = lista(&s, "brazo_y_mano");
    for (nombre, bytes) in datos_del_tetraedro() {
        let id = sha256(&bytes);
        assert!(huellas_de(&l["simulaciones"][0]).contains(&id), "{nombre}");
        let r = s.get(&format!("/api/v1/datos/{id}"));
        assert_eq!(r.estado, 200, "{nombre}: {}", r.texto());
        assert_eq!(r.cuerpo, bytes, "{nombre}");
        let tipo = if nombre.ends_with(".png") {
            "image/png"
        } else {
            "application/octet-stream"
        };
        assert_eq!(r.cabecera("content-type"), Some(tipo), "{nombre}");
        assert_eq!(
            r.cabecera("content-length"),
            Some(bytes.len().to_string().as_str())
        );
        assert_eq!(r.cabecera("etag"), Some(format!("\"{id}\"").as_str()));
        assert_eq!(
            r.cabecera("cache-control"),
            Some("private, max-age=31536000, immutable")
        );
    }
}

#[test]
fn si_la_pieza_cambia_al_dia_es_falso_y_sin_pieza_es_nulo() {
    let (e, _) = Escenario::de_prueba("sim-al-dia");
    escribir_valida(&e, "tensiones_mano");
    escribir_cambiada(&e, "aire", |v| {
        let o = v.as_object_mut().unwrap();
        o.remove("pieza");
        o.remove("pieza_sha256");
        o["malla"]["sistema"] = json!("conjunto");
        o["tipo"] = json!("fluidos");
    });
    let s = arrancar_en(&e);
    let l = lista(&s, "brazo_y_mano");
    assert_eq!(ids(&l), ["aire", "tensiones_mano"], "por id, byte a byte");
    assert_eq!(l["simulaciones"][0]["al_dia"], Value::Null);
    assert_eq!(l["simulaciones"][0]["pieza"], Value::Null);
    assert_eq!(l["simulaciones"][1]["al_dia"], true);
    // La mano cambia: la simulación sigue saliendo, pero ya no está al día.
    e.escribir("piezas/mano.stl", &stl_binario(3, b'n'));
    let l = lista(&s, "brazo_y_mano");
    assert_eq!(ids(&l), ["aire", "tensiones_mano"]);
    assert_eq!(l["simulaciones"][1]["al_dia"], false);
    assert_eq!(l["simulaciones"][0]["al_dia"], Value::Null);
}

/// `entradas` de una simulación: cada ruta con su huella de hoy.
fn entradas(e: &Escenario, rutas: &[&str]) -> Value {
    let x: Vec<Value> = rutas
        .iter()
        .map(|r| json!({"ruta": r, "sha256": e.huella(r)}))
        .collect();
    json!(x)
}

#[test]
fn con_entradas_al_dia_es_falso_si_cualquiera_ya_no_es_la_de_hoy() {
    let (e, _) = Escenario::de_prueba("sim-entradas");
    e.escribir("cargas.json", b"{\"formato\":\"talos-cargas/1\"}");
    e.escribir("notas/apunte.json", b"{}");
    let de_hoy = entradas(&e, &["brazo_y_mano.json", "cargas.json", "piezas/mano.stl"]);
    escribir_cambiada(&e, "con_entradas", |v| {
        v["entradas"] = de_hoy.clone();
        validar("simulacion", v);
    });
    escribir_cambiada(&e, "del_aire", |v| {
        let o = v.as_object_mut().unwrap();
        o.remove("pieza");
        o.remove("pieza_sha256");
        o["malla"]["sistema"] = json!("conjunto");
        o.insert("entradas".into(), de_hoy.clone());
    });
    // Nombra lo mismo pero se hizo con otra pieza: manda la pieza.
    escribir_cambiada(&e, "otra_pieza", |v| {
        v["entradas"] = de_hoy.clone();
        v["pieza_sha256"] = json!("0".repeat(64));
    });
    escribir_cambiada(&e, "rara", |v| {
        v["entradas"] = json!([{"ruta": "../fuera.json", "sha256": "0".repeat(64)}])
    });
    escribir_valida(&e, "sin_entradas");
    let s = arrancar_en(&e);
    let al_dia = || -> Vec<Value> {
        let l = lista(&s, "brazo_y_mano");
        assert_eq!(
            ids(&l),
            [
                "con_entradas",
                "del_aire",
                "otra_pieza",
                "rara",
                "sin_entradas"
            ],
            "{l:#}"
        );
        assert!(avisos(&l).is_empty());
        for x in l["simulaciones"].as_array().unwrap() {
            assert!(x.get("entradas").is_none(), "no se sirven");
        }
        l["simulaciones"]
            .as_array()
            .unwrap()
            .iter()
            .map(|x| x["al_dia"].clone())
            .collect()
    };
    assert_eq!(al_dia(), [true, true, false, false, true]);
    // Cambia algo que no es entrada: nada.
    e.escribir("notas/apunte.json", b"{\"otro\":1}");
    assert_eq!(al_dia(), [true, true, false, false, true]);
    // Cambian las cargas: las que las nombran, ya no; la vieja sin `entradas` solo mira su pieza, como antes.
    let cargas = std::fs::read(e.proyecto.join("cargas.json")).unwrap();
    e.escribir("cargas.json", b"{\"formato\":\"talos-cargas/1\",\"x\":2}");
    assert_eq!(al_dia(), [false, false, false, false, true]);
    e.escribir("cargas.json", &cargas);
    assert_eq!(al_dia(), [true, true, false, false, true]);
    // Y si falta, tampoco.
    std::fs::remove_file(e.proyecto.join("cargas.json")).unwrap();
    assert_eq!(al_dia(), [false, false, false, false, true]);
}

#[test]
fn unas_entradas_mal_escritas_dejan_la_simulacion_fuera_con_su_aviso() {
    let (e, _) = Escenario::de_prueba("sim-entradas-malas");
    let h = "0".repeat(64);
    let una = json!({"ruta": "cargas.json", "sha256": h});
    for (id, malas) in [
        ("a", json!("cargas.json")),
        ("b", json!(["cargas.json"])),
        ("c", json!([{"ruta": "cargas.json"}])),
        ("d", json!([{"ruta": 3, "sha256": h}])),
        ("e", json!([{"ruta": "", "sha256": h}])),
        ("f", json!([{"ruta": "cargas.json", "sha256": "corta"}])),
        ("g", Value::Null),
        ("h", json!(vec![una.clone(); 257])),
    ] {
        escribir_cambiada(&e, id, |v| v["entradas"] = malas);
    }
    escribir_cambiada(&e, "tope", |v| {
        v["entradas"] = json!(vec![una.clone(); 256])
    });
    escribir_cambiada(&e, "vacia", |v| v["entradas"] = json!([]));
    let s = arrancar_en(&e);
    let l = lista(&s, "brazo_y_mano");
    assert_eq!(ids(&l), ["tope", "vacia"]);
    assert_eq!(l["simulaciones"][0]["al_dia"], false);
    assert_eq!(l["simulaciones"][1]["al_dia"], true);
    let dados = avisos(&l);
    assert_eq!(dados.len(), 8, "{dados:#?}");
    for (codigo, texto) in dados.values() {
        assert_eq!(codigo, "simulacion_ilegible");
        assert!(texto.contains("`entradas`"), "{texto}");
    }
}

#[test]
fn una_carpeta_oculta_de_simulaciones_es_una_a_medio_escribir_y_ni_sale_ni_avisa() {
    let (e, _) = Escenario::de_prueba("sim-oculta");
    escribir_valida(&e, "buena");
    escribir_valida(&e, ".talos-generar-123-abc");
    let l = lista(&arrancar_en(&e), "brazo_y_mano");
    assert_eq!(ids(&l), ["buena"]);
    assert!(avisos(&l).is_empty(), "{l:#}");
}

#[test]
fn una_simulacion_mal_formada_no_sale_y_da_su_aviso_simulacion_ilegible() {
    let (e, _) = Escenario::de_prueba("sim-malas");
    escribir_valida(&e, "buena");
    let json_de = |id: &str| format!("simulaciones/{id}/simulacion.json");
    // (ruta del aviso, palabra que tiene que salir en su texto)
    let mut esperados: Vec<(String, &str)> = Vec::new();

    escribir_valida(&e, "json_roto");
    e.escribir(
        &json_de("json_roto"),
        b"{ \"formato\": \"talos-simulacion/1\", ",
    );
    esperados.push((json_de("json_roto"), "JSON"));

    escribir_cambiada(&e, "formato_otro", |v| {
        v["formato"] = json!("talos-simulacion/2")
    });
    esperados.push((json_de("formato_otro"), "formato"));

    escribir_valida(&e, "falta_fichero");
    std::fs::remove_file(e.proyecto.join("simulaciones/falta_fichero/triangulos.u32")).unwrap();
    esperados.push((json_de("falta_fichero"), "not in the"));

    escribir_cambiada(&e, "vertices_de_mas", |v| {
        v["malla"]["n_vertices"] = json!(5)
    });
    esperados.push((json_de("vertices_de_mas"), "by its numbers"));

    escribir_cambiada(&e, "triangulos_de_menos", |v| {
        v["malla"]["n_triangulos"] = json!(3)
    });
    esperados.push((json_de("triangulos_de_menos"), "by its numbers"));

    escribir_cambiada(&e, "componentes_que_no_cuadran", |v| {
        v["campos"][0]["componentes"] = json!(3)
    });
    esperados.push((json_de("componentes_que_no_cuadran"), "by its numbers"));

    escribir_cambiada(&e, "fichero_con_barra", |v| {
        v["malla"]["vertices"] = json!("sub/vertices.f32")
    });
    e.escribir(
        "simulaciones/fichero_con_barra/sub/vertices.f32",
        &datos_del_tetraedro()[0].1,
    );
    esperados.push((json_de("fichero_con_barra"), "file name"));

    escribir_cambiada(&e, "fichero_que_sube", |v| {
        v["campos"][0]["fichero"] = json!("../buena/von_mises.f32")
    });
    esperados.push((json_de("fichero_que_sube"), "file name"));

    escribir_valida(&e, "enlace_fuera");
    let vertices = e.proyecto.join("simulaciones/enlace_fuera/vertices.f32");
    std::fs::rename(&vertices, e.fuera.join("vertices.f32")).unwrap();
    std::os::unix::fs::symlink(e.fuera.join("vertices.f32"), &vertices).unwrap();
    esperados.push((json_de("enlace_fuera"), "is a link"));

    escribir_cambiada(&e, "pieza_ajena", |v| v["pieza"] = json!("brazo_de_otro"));
    esperados.push((json_de("pieza_ajena"), "The part"));

    escribir_cambiada(&e, "tope_vertices", |v| {
        v["malla"]["n_vertices"] = json!(4_000_001)
    });
    esperados.push((json_de("tope_vertices"), "4,000,000"));

    escribir_valida(&e, "png_grande");
    let mut grande = PNG.to_vec();
    grande.resize((16 << 20) + 1, 0);
    e.escribir("simulaciones/png_grande/vista.png", &grande);
    esperados.push((json_de("png_grande"), "16 MiB"));

    escribir_cambiada(&e, "id_otro", |v| v["id"] = json!("otra_cosa"));
    esperados.push((json_de("id_otro"), "its folder"));

    escribir_valida(&e, "Mayusculas");
    esperados.push(("simulaciones/Mayusculas".into(), "folder's name"));

    escribir_valida(&e, "con.punto");
    esperados.push(("simulaciones/con.punto".into(), "folder's name"));

    std::fs::create_dir_all(e.proyecto.join("simulaciones/sin_json")).unwrap();
    esperados.push((json_de("sin_json"), "not in the"));

    // Una carpeta entera que es un enlace hacia fuera del proyecto, con una simulación válida dentro.
    let fuera = e.fuera.join("sim");
    std::fs::create_dir_all(&fuera).unwrap();
    for (nombre, bytes) in datos_del_tetraedro() {
        std::fs::write(fuera.join(nombre), bytes).unwrap();
    }
    std::fs::write(
        fuera.join("simulacion.json"),
        texto_valido("carpeta_fuera", &e.huella("piezas/mano.stl")),
    )
    .unwrap();
    std::os::unix::fs::symlink(&fuera, e.proyecto.join("simulaciones/carpeta_fuera")).unwrap();
    esperados.push(("simulaciones/carpeta_fuera".into(), "is a link"));

    let s = arrancar_en(&e);
    let l = lista(&s, "brazo_y_mano");
    assert_eq!(ids(&l), ["buena"], "nunca media simulación: {l:#}");
    let dados = avisos(&l);
    for (ruta, palabra) in &esperados {
        let (codigo, texto) = dados
            .get(ruta)
            .unwrap_or_else(|| panic!("sin aviso de {ruta}: {dados:#?}"));
        assert_eq!(codigo, "simulacion_ilegible", "{ruta}");
        assert!(
            texto.contains(palabra),
            "{ruta}: «{texto}» no dice «{palabra}»"
        );
    }
    assert_eq!(dados.len(), esperados.len(), "{dados:#?}");
    // Los datos de las que no salen no se sirven (los de la buena son otros ficheros con los mismos bytes: se sirven
    // por la buena; el PNG grande y el de la carpeta de fuera, no).
    assert_eq!(
        s.get(&format!("/api/v1/datos/{}", sha256(&grande))).estado,
        404
    );
}

#[test]
fn un_indice_de_triangulo_fuera_de_rango_no_se_mira_lo_valida_la_ventana() {
    let (e, _) = Escenario::de_prueba("sim-indices");
    escribir_valida(&e, "indices_raros");
    e.escribir(
        "simulaciones/indices_raros/triangulos.u32",
        &u32s(&[0, 2, 1, 0, 1, 99, 0, 3, 2, 1, 2, u32::MAX]),
    );
    let s = arrancar_en(&e);
    let l = lista(&s, "brazo_y_mano");
    assert_eq!(ids(&l), ["indices_raros"]);
}

#[test]
fn una_simulacion_de_otro_conjunto_no_sale_ni_avisa_y_sale_en_el_suyo() {
    let (e, _) = Escenario::de_prueba("sim-otro");
    escribir_cambiada(&e, "del_otro", |v| {
        v["conjunto"] = json!("otro");
        v["pieza"] = json!("brazo");
        v["pieza_sha256"] = json!(sha256(
            &std::fs::read(e.proyecto.join("piezas/brazo.step")).unwrap()
        ));
    });
    // Mal formada y del otro conjunto: tampoco avisa en este.
    escribir_cambiada(&e, "del_otro_rota", |v| {
        v["conjunto"] = json!("otro");
        v["malla"]["n_vertices"] = json!(7);
    });
    let s = arrancar_en(&e);
    let l = lista(&s, "brazo_y_mano");
    assert_eq!(ids(&l), Vec::<String>::new());
    assert_eq!(l["avisos"], json!([]));
    let otro = lista(&s, "otro");
    assert_eq!(ids(&otro), ["del_otro"]);
    assert_eq!(otro["simulaciones"][0]["al_dia"], true);
    assert_eq!(
        avisos(&otro).keys().collect::<Vec<_>>(),
        ["simulaciones/del_otro_rota/simulacion.json"]
    );
}

#[test]
fn los_datos_de_una_huella_que_ninguna_simulacion_valida_nombra_dan_404() {
    let (e, ids_proyecto) = Escenario::de_prueba("sim-404");
    escribir_valida(&e, "buena");
    let suelto = b"un fichero en la carpeta que la simulacion no nombra".to_vec();
    e.escribir("simulaciones/buena/suelto.f32", &suelto);
    // Una simulación que no sale (tamaño que no cuadra) con un fichero que solo está en ella.
    escribir_cambiada(&e, "mala", |v| v["malla"]["n_vertices"] = json!(5));
    let solo_en_la_mala = f32s(&[1.0, 2.0, 3.0, 4.0]);
    e.escribir("simulaciones/mala/von_mises.f32", &solo_en_la_mala);
    let s = arrancar_en(&e);
    let vertices = sha256(&datos_del_tetraedro()[0].1);
    // Antes de dar la lista, nada.
    assert_eq!(s.get(&format!("/api/v1/datos/{vertices}")).estado, 404);
    let l = lista(&s, "brazo_y_mano");
    assert_eq!(ids(&l), ["buena"]);
    assert_eq!(s.get(&format!("/api/v1/datos/{vertices}")).estado, 200);
    for (que, id) in [
        ("suelto", sha256(&suelto)),
        ("de la mala", sha256(&solo_en_la_mala)),
        ("un conjunto", e.huella("brazo_y_mano.json")),
        (
            "el simulacion.json",
            e.huella("simulaciones/buena/simulacion.json"),
        ),
    ] {
        let r = s.get(&format!("/api/v1/datos/{id}"));
        assert_eq!(r.estado, 404, "{que}");
        validar("error", &r.json());
        assert_eq!(r.json()["codigo"], "no_existe");
    }
    // Las mallas y los datos no se cruzan.
    s.json("/api/v1/conjuntos/brazo_y_mano");
    assert_eq!(
        s.get(&format!("/api/v1/mallas/{}", ids_proyecto.malla_mano))
            .estado,
        200
    );
    assert_eq!(
        s.get(&format!("/api/v1/datos/{}", ids_proyecto.malla_mano))
            .estado,
        404
    );
    assert_eq!(s.get(&format!("/api/v1/mallas/{vertices}")).estado, 404);
    for malo in [
        "corto",
        &"G".repeat(64),
        &vertices.to_uppercase(),
        "../../etc/passwd",
    ] {
        assert_eq!(
            s.get(&format!("/api/v1/datos/{malo}")).estado,
            404,
            "{malo}"
        );
    }
    // Cambia el fichero después de darse: ya no es esa huella.
    e.escribir("simulaciones/buena/vertices.f32", &f32s(&[9.0; 12]));
    assert_eq!(s.get(&format!("/api/v1/datos/{vertices}")).estado, 404);
}

/// Vértices y triángulos de la garra real (`garra_central_tensiones`): sus triángulos pasan de 64 KiB.
const NV_GARRA: usize = 4280;
const NT_GARRA: usize = 8556;

#[test]
fn los_datos_de_una_simulacion_que_falla_despues_de_leer_sus_ficheros_dan_404() {
    let (e, _) = Escenario::de_prueba("sim-404-tarde");
    escribir_presentada(&e, "buena");
    // Del tamaño de la garra real y con ficheros que solo están en ella: su malla, sus campos y su imagen se leen y
    // valen, y lo que falla va después (su «presentacion» nombra un campo que no existe).
    escribir_presentada_cambiada(&e, "tarde", |v| {
        v["malla"]["n_vertices"] = json!(NV_GARRA);
        v["malla"]["n_triangulos"] = json!(NT_GARRA);
        v["presentacion"]["campo"] = json!("temperatura");
    });
    let cuantos = |n: usize, f: fn(usize) -> f32| f32s(&(0..n).map(f).collect::<Vec<_>>());
    let suyos: Vec<(&str, Vec<u8>)> = vec![
        ("vertices.f32", cuantos(NV_GARRA * 3, |i| i as f32 * 0.5)),
        (
            "triangulos.u32",
            u32s(
                &(0..NT_GARRA * 3)
                    .map(|i| (i % NV_GARRA) as u32)
                    .collect::<Vec<_>>(),
            ),
        ),
        ("von_mises.f32", cuantos(NV_GARRA, |i| i as f32 * 0.003)),
        (
            "desplazamiento_xyz.f32",
            cuantos(NV_GARRA * 3, |i| i as f32 * 1e-6),
        ),
        ("vista.png", [PNG, b"solo de la que falla tarde"].concat()),
        (
            "empotrado.u8",
            (0..NV_GARRA).map(|i| u8::from(i % 5 == 0)).collect(),
        ),
    ];
    for (nombre, bytes) in &suyos {
        e.escribir(&format!("simulaciones/tarde/{nombre}"), bytes);
    }
    let s = arrancar_en(&e);
    let l = lista(&s, "brazo_y_mano");
    assert_eq!(ids(&l), ["buena"]);
    let (codigo, texto) = &avisos(&l)["simulaciones/tarde/simulacion.json"];
    assert_eq!(codigo, "simulacion_ilegible");
    assert!(texto.contains("presentacion.campo"), "{texto}");
    for (nombre, bytes) in &suyos {
        let r = s.get(&format!("/api/v1/datos/{}", sha256(bytes)));
        assert_eq!(r.estado, 404, "{nombre}");
    }
    // Con su «presentacion» bien, la misma simulación sale y sus ficheros se sirven: valían.
    let json = "simulaciones/tarde/simulacion.json";
    let mut v: Value =
        serde_json::from_slice(&std::fs::read(e.proyecto.join(json)).unwrap()).unwrap();
    v["presentacion"]["campo"] = json!("von_mises");
    e.escribir_json(json, &v);
    let l = lista(&s, "brazo_y_mano");
    assert_eq!(ids(&l), ["buena", "tarde"], "{:#}", l["avisos"]);
    for (nombre, bytes) in &suyos {
        let r = s.get(&format!("/api/v1/datos/{}", sha256(bytes)));
        assert_eq!(r.estado, 200, "{nombre}");
        assert_eq!(r.cuerpo, *bytes, "{nombre}");
    }
}

#[test]
fn si_cambia_el_simulacion_json_sus_datos_dejan_de_servirse_hasta_la_lista_nueva() {
    let (e, _) = Escenario::de_prueba("sim-json-cambia");
    escribir_valida(&e, "buena");
    let s = arrancar_en(&e);
    lista(&s, "brazo_y_mano");
    let von_mises = sha256(&datos_del_tetraedro()[2].1);
    assert_eq!(s.get(&format!("/api/v1/datos/{von_mises}")).estado, 200);
    // Ahora el campo no está nombrado (y la simulación sigue siendo válida).
    escribir_cambiada(&e, "buena", |v| {
        v["campos"].as_array_mut().unwrap().remove(0);
    });
    assert_eq!(s.get(&format!("/api/v1/datos/{von_mises}")).estado, 404);
    let l = lista(&s, "brazo_y_mano");
    assert_eq!(l["simulaciones"][0]["campos"].as_array().unwrap().len(), 1);
    assert_eq!(s.get(&format!("/api/v1/datos/{von_mises}")).estado, 404);
}

#[test]
fn tras_reescribir_el_simulacion_json_y_listar_otra_vez_un_dato_que_sigue_nombrado_se_sirve() {
    let (e, _) = Escenario::de_prueba("sim-json-reescrito");
    escribir_valida(&e, "buena");
    let s = arrancar_en(&e);
    lista(&s, "brazo_y_mano");
    let vertices = datos_del_tetraedro()[0].1.clone();
    let ruta = format!("/api/v1/datos/{}", sha256(&vertices));
    assert_eq!(s.get(&ruta).estado, 200);
    // Quien simuló lo vuelve a escribir: solo cambia «generado». Hasta la lista nueva, sus datos no se sirven.
    let nuevo = "2026-12-06T23:40:00+01:00";
    escribir_cambiada(&e, "buena", |v| v["generado"] = json!(nuevo));
    assert_eq!(s.get(&ruta).estado, 404);
    let l = lista(&s, "brazo_y_mano");
    assert_eq!(l["simulaciones"][0]["generado"], nuevo);
    // La lista nueva lo sigue nombrando: se sirve, con sus bytes.
    let r = s.get(&ruta);
    assert_eq!(r.estado, 200, "{}", r.texto());
    assert_eq!(r.cuerpo, vertices);
}

fn cab(pares: &[(&str, &str)]) -> Vec<(String, String)> {
    pares
        .iter()
        .map(|(k, v)| (k.to_string(), v.to_string()))
        .collect()
}

#[test]
fn las_simulaciones_y_sus_datos_piden_clave_host_y_origen_y_solo_admiten_get() {
    let (e, _) = Escenario::de_prueba("sim-seguridad");
    escribir_valida(&e, "buena");
    let s = arrancar_en(&e);
    let l = lista(&s, "brazo_y_mano");
    let dato = huellas_de(&l["simulaciones"][0])[0].clone();
    let host = format!("127.0.0.1:{}", s.puerto);
    let bearer = format!("Bearer {}", s.clave);
    for ruta in [
        "/api/v1/simulaciones?conjunto=brazo_y_mano".to_string(),
        format!("/api/v1/datos/{dato}"),
    ] {
        let r = pedir(s.puerto, "GET", &ruta, &cab(&[("Host", &host)]));
        assert_eq!(r.estado, 401, "{ruta}");
        assert_eq!(r.json()["codigo"], "sin_clave");
        let r = pedir(
            s.puerto,
            "GET",
            &ruta,
            &cab(&[("Host", "evil.example:80"), ("Authorization", &bearer)]),
        );
        assert_eq!(r.estado, 403, "{ruta}");
        assert_eq!(r.json()["codigo"], "host_no_permitido");
        let mut c = s.cabeceras();
        c.push(("Origin".into(), "https://evil.example".into()));
        let r = pedir(s.puerto, "GET", &ruta, &c);
        assert_eq!(r.estado, 403, "{ruta}");
        assert_eq!(r.json()["codigo"], "origen_no_permitido");
        let mut c = s.cabeceras();
        c.push(("Origin".into(), "talos://ventana".into()));
        let r = pedir(s.puerto, "GET", &ruta, &c);
        assert_eq!(r.estado, 200, "{ruta}");
        assert_eq!(
            r.cabecera("access-control-allow-origin"),
            Some("talos://ventana")
        );
        for metodo in ["POST", "PUT", "DELETE"] {
            let r = pedir_con_cuerpo(s.puerto, metodo, &ruta, &s.cabeceras(), b"{}");
            assert_eq!(r.estado, 405, "{metodo} {ruta}");
            assert_eq!(r.json()["codigo"], "metodo_no_permitido");
        }
        // §7.7: la clave se mira antes que el método.
        let r = pedir_con_cuerpo(s.puerto, "POST", &ruta, &cab(&[("Host", &host)]), b"{}");
        assert_eq!(r.estado, 401, "POST sin clave {ruta}");
        let r = pedir(
            s.puerto,
            "OPTIONS",
            &ruta,
            &cab(&[("Host", &host), ("Origin", "talos://ventana")]),
        );
        assert_eq!(r.estado, 204, "OPTIONS {ruta}");
        assert_eq!(
            r.cabecera("access-control-allow-origin"),
            Some("talos://ventana")
        );
    }
}

/// (ruta relativa, bytes, fecha de modificación) de todo lo que hay bajo `d`, sin seguir enlaces.
fn foto(d: &Path) -> BTreeMap<String, (u64, std::time::SystemTime)> {
    let mut f = BTreeMap::new();
    let mut pendientes = vec![d.to_path_buf()];
    while let Some(c) = pendientes.pop() {
        for e in std::fs::read_dir(&c).unwrap() {
            let e = e.unwrap();
            let m = std::fs::symlink_metadata(e.path()).unwrap();
            if m.is_dir() {
                pendientes.push(e.path());
            }
            f.insert(
                e.path()
                    .strip_prefix(d)
                    .unwrap()
                    .to_string_lossy()
                    .into_owned(),
                (m.len(), m.modified().unwrap()),
            );
        }
    }
    f
}

#[test]
fn pedir_simulaciones_y_sus_datos_no_escribe_nada_en_el_disco() {
    let (e, _) = Escenario::de_prueba("sim-solo-lee");
    escribir_valida(&e, "buena");
    escribir_cambiada(&e, "mala", |v| v["malla"]["n_vertices"] = json!(5));
    let antes = (foto(&e.proyecto), foto(&e.estado));
    let s = arrancar_en(&e);
    for _ in 0..2 {
        let l = lista(&s, "brazo_y_mano");
        for id in huellas_de(&l["simulaciones"][0]) {
            assert_eq!(s.get(&format!("/api/v1/datos/{id}")).estado, 200);
        }
        lista(&s, "otro");
    }
    assert_eq!((foto(&e.proyecto), foto(&e.estado)), antes);
}

#[test]
fn sin_carpeta_de_simulaciones_la_lista_esta_vacia_y_un_conjunto_que_no_existe_da_404() {
    let (e, _) = Escenario::de_prueba("sim-vacia");
    let s = arrancar_en(&e);
    let l = lista(&s, "brazo_y_mano");
    assert_eq!(l["simulaciones"], json!([]));
    assert_eq!(l["avisos"], json!([]));
    for ruta in [
        "/api/v1/simulaciones?conjunto=nada",
        "/api/v1/simulaciones?conjunto=cargas",
        "/api/v1/simulaciones?conjunto=..%2Fproyecto",
        "/api/v1/simulaciones",
        "/api/v1/simulaciones?conjunto=a&conjunto=b",
        "/api/v1/datos/",
    ] {
        let r = s.get(ruta);
        assert_eq!(r.estado, 404, "{ruta}");
        validar("error", &r.json());
        assert_eq!(r.json()["codigo"], "no_existe");
    }
}

// ---------------------------------------------------------------------------------------------------------------
// Lo que la lista y los datos heredan de §8 (como `/recibos` y `/mallas/{id}`)
// ---------------------------------------------------------------------------------------------------------------

/// Vértices de una simulación «grande»: 24 MB de datos, más de lo que cabe en las colas del sistema de una conexión
/// local (unos 10 MB). Quien no lee deja al servidor a mitad de mandarlos.
const VERTICES_GRANDE: u64 = 2_000_000;
/// Un supuesto de 7,5 MiB: con el conjunto, ocho simulaciones así caben en lo que lee una petición (64 MiB) y nueve no.
const PESADA: usize = 15 << 19;
/// Uno de casi 8 MiB (el tope de un JSON): ocho simulaciones así llenan casi entero lo que lee una petición.
const LLENA: usize = (8 << 20) - (8 << 10);

/// Una simulación del aire de `conjunto` (sin pieza) con una malla de `n` vértices y un triángulo: sus vértices (todo
/// `A`) miden 12·n bytes. Devuelve su huella y su tamaño.
fn escribir_con_vertices(e: &Escenario, id: &str, conjunto: &str, n: u64) -> (String, u64) {
    escribir_cambiada(e, id, |v| {
        let o = v.as_object_mut().unwrap();
        for k in ["pieza", "pieza_sha256", "campos", "imagenes"] {
            o.remove(k);
        }
        o["conjunto"] = json!(conjunto);
        o["malla"]["sistema"] = json!("conjunto");
        o["malla"]["n_vertices"] = json!(n);
        o["malla"]["n_triangulos"] = json!(1);
    });
    e.escribir(
        &format!("simulaciones/{id}/triangulos.u32"),
        &u32s(&[0, 1, 2]),
    );
    let vertices = vec![b'A'; 12 * n as usize];
    e.escribir(&format!("simulaciones/{id}/vertices.f32"), &vertices);
    (sha256(&vertices), vertices.len() as u64)
}

/// Una simulación válida de `conjunto`, sin pieza ni malla (solo su imagen), cuyo `simulacion.json` pasa de `bytes`
/// bytes por un supuesto muy largo.
fn escribir_pesada(e: &Escenario, id: &str, conjunto: &str, bytes: usize) {
    escribir_cambiada(e, id, |v| {
        let o = v.as_object_mut().unwrap();
        for k in ["pieza", "pieza_sha256", "malla", "campos"] {
            o.remove(k);
        }
        o["conjunto"] = json!(conjunto);
        o["supuestos"] = json!(["x".repeat(bytes)]);
    });
}

fn tamano(e: &Escenario, rel: &str) -> u64 {
    std::fs::metadata(e.proyecto.join(rel)).unwrap().len()
}

/// Una conexión que manda media cabecera y se queda esperando: ocupa una plaza (como mucho 10 s, §8.8).
fn a_medias(s: &Servidor) -> TcpStream {
    let mut c = TcpStream::connect(("127.0.0.1", s.puerto)).unwrap();
    c.write_all(b"GET /api/v1/salud HTTP/1.1\r\n").unwrap();
    c
}

/// Pide `ruta` con la clave y no lee nada de la respuesta.
fn sin_leer(s: &Servidor, ruta: &str) -> TcpStream {
    let mut c = TcpStream::connect(("127.0.0.1", s.puerto)).unwrap();
    write!(
        c,
        "GET {ruta} HTTP/1.1\r\nHost: 127.0.0.1:{}\r\nAuthorization: Bearer {}\r\n\r\n",
        s.puerto, s.clave
    )
    .unwrap();
    c
}

/// Pide `ruta` y lee solo hasta acabar la cabecera: la conexión y la respuesta (su cuerpo, lo que llegó con ella).
fn hasta_la_cabecera(s: &Servidor, ruta: &str) -> (TcpStream, Respuesta) {
    let mut c = sin_leer(s, ruta);
    c.set_read_timeout(Some(Duration::from_secs(30))).unwrap();
    let mut leido = Vec::new();
    let mut buf = [0u8; 4096];
    while !leido.windows(4).any(|w| w == b"\r\n\r\n") {
        let n = c.read(&mut buf).unwrap();
        assert!(n > 0, "se cerró antes de acabar la cabecera");
        leido.extend_from_slice(&buf[..n]);
    }
    (c, leer_respuesta(&leido))
}

/// Lee hasta que el servidor cierra, sin guardar: cuántos bytes del cuerpo llegaron (con `ya`, lo llegado con la
/// cabecera), su sha256 y si todos son `A` (los de [`escribir_con_vertices`]).
fn leer_el_resto(c: &mut TcpStream, ya: &[u8]) -> (u64, String, bool) {
    let mut h = Sha256::new();
    h.update(ya);
    let mut n = ya.len() as u64;
    let mut solo_a = ya.iter().all(|b| *b == b'A');
    let mut buf = vec![0u8; 1 << 16];
    loop {
        match c.read(&mut buf) {
            Ok(0) | Err(_) => break,
            Ok(k) => {
                h.update(&buf[..k]);
                n += k as u64;
                solo_a &= buf[..k].iter().all(|b| *b == b'A');
            }
        }
    }
    (n, talos_contrato::hex(&h.finalize()), solo_a)
}

#[test]
fn sin_plaza_libre_la_lista_y_los_datos_contestan_503_ocupado_y_vuelven_solos() {
    let (e, _) = Escenario::de_prueba("sim-ocupado");
    escribir_valida(&e, "buena");
    let s = arrancar_en(&e);
    let l = lista(&s, "brazo_y_mano");
    let rutas = [
        "/api/v1/simulaciones?conjunto=brazo_y_mano".to_string(),
        format!("/api/v1/datos/{}", huellas_de(&l["simulaciones"][0])[0]),
    ];
    let mudas: Vec<TcpStream> = (0..64).map(|_| a_medias(&s)).collect();
    std::thread::sleep(Duration::from_millis(300));
    for ruta in &rutas {
        let r = s.get(ruta);
        assert_eq!(r.estado, 503, "{ruta}: {}", r.texto());
        validar("error", &r.json());
        assert_eq!(r.json()["codigo"], "ocupado", "{ruta}");
    }
    drop(mudas);
    let fin = Instant::now() + umbral(Duration::from_secs(2));
    for ruta in &rutas {
        loop {
            let r = s.get(ruta);
            if r.estado == 200 {
                break;
            }
            assert!(
                Instant::now() < fin,
                "{ruta}: el servicio no vuelve ({})",
                r.estado
            );
            std::thread::sleep(Duration::from_millis(50));
        }
    }
}

#[test]
fn la_lista_y_los_datos_devuelven_su_plaza_al_acabar_y_una_descarga_cortada_al_cortarse() {
    let (e, _) = Escenario::de_prueba("sim-plaza-vuelve");
    escribir_valida(&e, "buena");
    let (grande, _) = escribir_con_vertices(&e, "grande", "otro", VERTICES_GRANDE);
    let s = arrancar_en(&e);
    let l = lista(&s, "brazo_y_mano");
    let pequeno = huellas_de(&l["simulaciones"][0])[0].clone();
    // Más peticiones seguidas que plazas (64): cada una devuelve la suya al acabar.
    for i in 0..70 {
        let r = s.get("/api/v1/simulaciones?conjunto=brazo_y_mano");
        assert_eq!(r.estado, 200, "lista {i}");
        let r = s.get(&format!("/api/v1/datos/{pequeno}"));
        assert_eq!(r.estado, 200, "datos {i}");
    }
    // Una descarga a mitad ocupa su plaza; cortada por el otro lado, la devuelve enseguida.
    lista(&s, "otro");
    let (c, r) = hasta_la_cabecera(&s, &format!("/api/v1/datos/{grande}"));
    assert_eq!(r.estado, 200);
    let t0 = Instant::now();
    let mudas: Vec<TcpStream> = (0..63).map(|_| a_medias(&s)).collect();
    std::thread::sleep(Duration::from_millis(300));
    let r = s.get("/api/v1/salud");
    assert_eq!(
        r.estado,
        503,
        "la descarga a mitad no ocupa su plaza: {}",
        r.texto()
    );
    drop(c);
    // Las 63 a medias caducan a los 10 s de abrirse: lo que vuelva antes es la plaza de la descarga cortada.
    while s.get("/api/v1/salud").estado != 200 {
        assert!(
            t0.elapsed() < Duration::from_secs(9),
            "la plaza de la descarga cortada no vuelve"
        );
        std::thread::sleep(Duration::from_millis(50));
    }
    drop(mudas);
}

#[test]
fn quien_pide_la_lista_o_unos_datos_y_no_lee_ocupa_su_plaza_y_la_suelta_a_los_30_s() {
    let (e, _) = Escenario::de_prueba("sim-no-lee");
    let (grande, _) = escribir_con_vertices(&e, "grande", "brazo_y_mano", VERTICES_GRANDE);
    // La lista de `otro`: tres de unos 7,5 MiB, unos 22 MB de respuesta.
    for i in 0..3 {
        escribir_pesada(&e, &format!("pesada_{i}"), "otro", PESADA);
    }
    let s = arrancar_en(&e);
    lista(&s, "brazo_y_mano");
    std::thread::sleep(umbral(Duration::from_millis(1500)));
    let antes = hilos(s.pid);
    let t0 = Instant::now();
    let mudas = [
        sin_leer(&s, &format!("/api/v1/datos/{grande}")),
        sin_leer(&s, "/api/v1/simulaciones?conjunto=otro"),
    ];
    // Mientras no se leen, ocupan su plaza: con otras 62 a medias no queda ninguna.
    std::thread::sleep(Duration::from_millis(300));
    let otras: Vec<TcpStream> = (0..62).map(|_| a_medias(&s)).collect();
    std::thread::sleep(Duration::from_millis(300));
    let r = s.get("/api/v1/salud");
    assert_eq!(
        r.estado,
        503,
        "la lista o los datos que no se leen no ocupan su plaza: {}",
        r.texto()
    );
    drop(otras);
    std::thread::sleep(umbral(Duration::from_secs(2)));
    assert!(
        hilos(s.pid) >= antes + 2,
        "la lista o los datos ya se habían mandado enteros"
    );
    // A los 30 s sin que el sistema acepte entera una escritura, se sueltan (más 1 s de drenaje, ya sin plaza).
    while hilos(s.pid) > antes {
        assert!(
            t0.elapsed() < umbral(Duration::from_secs(40)),
            "quien no lee sigue reteniendo su plaza: {} hilos de más",
            hilos(s.pid) - antes
        );
        std::thread::sleep(Duration::from_millis(200));
    }
    let otras: Vec<TcpStream> = (0..63).map(|_| a_medias(&s)).collect();
    std::thread::sleep(Duration::from_millis(300));
    assert_eq!(s.get("/api/v1/salud").estado, 200, "su plaza no ha vuelto");
    drop(otras);
    drop(mudas);
}

#[test]
fn unos_datos_de_24_mb_se_sirven_enteros_sin_que_el_proceso_suba_mas_de_unos_pocos_mb() {
    let (e, _) = Escenario::de_prueba("sim-datos-grandes");
    let (id, largo) = escribir_con_vertices(&e, "grande", "brazo_y_mano", VERTICES_GRANDE);
    let s = arrancar_en(&e);
    lista(&s, "brazo_y_mano");
    let (antes, _) = memoria_kib(s.pid);
    let (mut c, r) = hasta_la_cabecera(&s, &format!("/api/v1/datos/{id}"));
    assert_eq!(r.estado, 200);
    assert_eq!(
        r.cabecera("content-length"),
        Some(largo.to_string().as_str())
    );
    let (cuerpo, huella, _) = leer_el_resto(&mut c, &r.cuerpo);
    assert_eq!(cuerpo, largo);
    assert_eq!(huella, id);
    let (_, maximo) = memoria_kib(s.pid);
    assert!(
        maximo.saturating_sub(antes) < 8 * 1024,
        "el servidor subió {} KiB sirviendo los datos",
        maximo.saturating_sub(antes)
    );
}

#[test]
fn unos_datos_que_cambian_mientras_se_mandan_se_cortan_antes_de_acabar() {
    let (e, _) = Escenario::de_prueba("sim-datos-cambian");
    let (id, largo) = escribir_con_vertices(&e, "grande", "brazo_y_mano", VERTICES_GRANDE);
    let s = arrancar_en(&e);
    lista(&s, "brazo_y_mano");
    let (mut c, r) = hasta_la_cabecera(&s, &format!("/api/v1/datos/{id}"));
    assert_eq!(r.estado, 200);
    // El servidor espera a que se lea lo ya mandado (unos 10 MB en las colas del sistema): el final aún no lo ha leído.
    let mut f = std::fs::OpenOptions::new()
        .write(true)
        .open(e.proyecto.join("simulaciones/grande/vertices.f32"))
        .unwrap();
    f.seek(SeekFrom::Start(largo - 4)).unwrap();
    f.write_all(b"ZZZZ").unwrap();
    drop(f);
    let (cuerpo, _, solo_a) = leer_el_resto(&mut c, &r.cuerpo);
    assert!(
        cuerpo < largo,
        "salió entera ({cuerpo} bytes) con bytes que no son los de su huella"
    );
    assert!(solo_a, "llegaron bytes que no son los de la huella");
}

#[test]
fn con_el_registro_roto_la_lista_con_sus_avisos_y_los_datos_siguen_contestando() {
    let (e, _) = Escenario::de_prueba("sim-registro-roto");
    escribir_valida(&e, "buena");
    escribir_cambiada(&e, "mala", |v| v["malla"]["n_vertices"] = json!(5));
    let mut s = arrancar_como_la_app(&[
        "--proyecto",
        e.proyecto.to_str().unwrap(),
        "--estado",
        e.estado.to_str().unwrap(),
    ]);
    drop(s.registro_tuberia.take().expect("arrancado como la app"));
    for _ in 0..2 {
        let l = lista(&s, "brazo_y_mano");
        assert_eq!(ids(&l), ["buena"]);
        assert_eq!(
            avisos(&l).keys().collect::<Vec<_>>(),
            ["simulaciones/mala/simulacion.json"]
        );
        for id in huellas_de(&l["simulaciones"][0]) {
            assert_eq!(s.get(&format!("/api/v1/datos/{id}")).estado, 200);
        }
    }
}

#[test]
fn el_aviso_de_una_simulacion_ilegible_va_al_registro_una_vez_por_arranque() {
    let (e, _) = Escenario::de_prueba("sim-registro-una-vez");
    escribir_valida(&e, "buena");
    // Un JSON roto no dice de qué conjunto es: avisa en la lista de todos.
    e.escribir("simulaciones/rota/simulacion.json", b"{ roto");
    let s = arrancar_en(&e);
    for _ in 0..2 {
        for conjunto in ["brazo_y_mano", "otro"] {
            let l = lista(&s, conjunto);
            assert_eq!(
                avisos(&l).keys().collect::<Vec<_>>(),
                ["simulaciones/rota/simulacion.json"]
            );
        }
    }
    // El registro va en orden: con la línea de la cuarta lista ya están sus avisos.
    let fin = Instant::now() + umbral(Duration::from_secs(2));
    while s
        .registro()
        .matches("GET /api/v1/simulaciones → 200")
        .count()
        < 4
    {
        assert!(Instant::now() < fin, "{}", s.registro());
        std::thread::sleep(Duration::from_millis(10));
    }
    assert_eq!(
        s.registro()
            .matches("simulaciones/rota/simulacion.json")
            .count(),
        1,
        "{}",
        s.registro()
    );
}

#[test]
fn la_clave_o_un_trozo_de_ella_pedidos_como_dato_o_como_conjunto_no_van_al_registro() {
    let (e, _) = Escenario::de_prueba("sim-clave-registro");
    escribir_valida(&e, "buena");
    let s = arrancar_en(&e);
    lista(&s, "brazo_y_mano");
    // Entera en la dirección: 401 antes de llegar a la ruta (§2.4).
    for ruta in [
        format!("/api/v1/datos/{}", s.clave),
        format!("/api/v1/datos/{}", s.clave.to_ascii_uppercase()),
        format!("/api/v1/simulaciones?conjunto={}", s.clave),
    ] {
        assert_eq!(s.get(&ruta).estado, 401, "{ruta}");
    }
    // Un trozo no es la clave: llega a la ruta, que no lo conoce.
    for ruta in [
        format!("/api/v1/datos/{}{}", &s.clave[..32], "0".repeat(32)),
        format!("/api/v1/simulaciones?conjunto={}", &s.clave[..32]),
    ] {
        assert_eq!(s.get(&ruta).estado, 404, "{ruta}");
    }
    assert_eq!(s.get("/api/v1/proyecto").estado, 200);
    assert!(s.esperar_registro("GET /api/v1/proyecto → 200", umbral(Duration::from_secs(2))));
    let registro = s.registro().to_ascii_lowercase();
    for i in 0..=s.clave.len() - 16 {
        assert!(
            !registro.contains(&s.clave[i..i + 16]),
            "un trozo de la clave en el registro: {registro}"
        );
    }
}

#[test]
fn las_simulaciones_salen_por_id_byte_a_byte() {
    let (e, _) = Escenario::de_prueba("sim-orden");
    let orden = ["a", "a-b", "a_b", "ab", "b", "z9"];
    for id in orden.iter().rev() {
        escribir_cambiada(&e, id, |v| {
            let o = v.as_object_mut().unwrap();
            o.remove("pieza");
            o.remove("pieza_sha256");
            o["malla"]["sistema"] = json!("conjunto");
        });
    }
    let s = arrancar_en(&e);
    assert_eq!(ids(&lista(&s, "brazo_y_mano")), orden);
}

#[test]
fn las_simulaciones_que_no_caben_en_lo_leido_por_peticion_no_salen_y_avisan_demasiado_grande() {
    let (e, _) = Escenario::de_prueba("sim-tope");
    for i in 0..9 {
        escribir_pesada(&e, &format!("pesada_{i}"), "brazo_y_mano", PESADA);
    }
    let una = tamano(&e, "simulaciones/pesada_0/simulacion.json");
    let conjunto = tamano(&e, "brazo_y_mano.json");
    assert!(8 * una + conjunto <= 64 << 20 && 9 * una + conjunto > 64 << 20);
    let s = arrancar_en(&e);
    for _ in 0..2 {
        let l = lista(&s, "brazo_y_mano");
        // Las que caben son siempre las mismas: las primeras por id.
        let ocho: Vec<String> = (0..8).map(|i| format!("pesada_{i}")).collect();
        assert_eq!(ids(&l), ocho);
        let a = avisos(&l);
        assert_eq!(
            a.keys().collect::<Vec<_>>(),
            ["simulaciones/pesada_8/simulacion.json"]
        );
        assert_eq!(
            a["simulaciones/pesada_8/simulacion.json"].0,
            "demasiado_grande"
        );
    }
}

#[test]
fn las_simulaciones_de_otro_conjunto_no_quitan_sitio_a_las_del_conjunto_pedido() {
    let (e, _) = Escenario::de_prueba("sim-tope-otro");
    // Nueve de `otro` que juntas pasan de lo que lee una petición; la de la mano va detrás por id.
    for i in 0..9 {
        escribir_pesada(&e, &format!("otra_{i}"), "otro", PESADA);
    }
    escribir_valida(&e, "z_mano");
    let s = arrancar_en(&e);
    let l = lista(&s, "brazo_y_mano");
    assert_eq!(ids(&l), ["z_mano"]);
    assert_eq!(l["avisos"], json!([]), "{:#}", l["avisos"]);
}

#[test]
fn con_mucho_leido_a_la_vez_las_listas_que_no_caben_dan_503_y_ninguna_sale_a_medias() {
    // Ocho de casi 8 MiB: cada lista lee casi su tope entero (64 MiB); ocho a la vez pasan de lo que el servidor lee a
    // la vez (§8.12, final: 256 MiB).
    let e = Escenario::de_prueba("sim-bolsa").0;
    for i in 0..8 {
        escribir_pesada(&e, &format!("llena_{i}"), "brazo_y_mano", LLENA);
    }
    let una = tamano(&e, "simulaciones/llena_0/simulacion.json");
    assert!(una <= 8 << 20);
    assert!(8 * una + tamano(&e, "brazo_y_mano.json") <= 64 << 20);
    let s = arrancar_en(&e);
    let hilos: Vec<_> = (0..8)
        .map(|_| {
            let (puerto, cab) = (s.puerto, s.cabeceras());
            std::thread::spawn(move || {
                pedir(
                    puerto,
                    "GET",
                    "/api/v1/simulaciones?conjunto=brazo_y_mano",
                    &cab,
                )
            })
        })
        .collect();
    let respuestas: Vec<Respuesta> = hilos.into_iter().map(|h| h.join().unwrap()).collect();
    let estados: Vec<u16> = respuestas.iter().map(|r| r.estado).collect();
    assert!(estados.contains(&503), "{estados:?}");
    for r in &respuestas {
        match r.estado {
            503 => {
                validar("error", &r.json());
                assert_eq!(r.json()["codigo"], "ocupado");
            }
            200 => {
                let v = r.json();
                validar("simulaciones", &v);
                assert_eq!(v["avisos"], json!([]), "una lista a medias");
                assert_eq!(ids(&v).len(), 8);
            }
            otro => panic!(
                "{otro}: {}",
                r.texto().chars().take(300).collect::<String>()
            ),
        }
    }
    // Al acabar, lo leído vuelve: una sola lista cabe entera.
    let l = lista(&s, "brazo_y_mano");
    assert_eq!(l["avisos"], json!([]));
    assert_eq!(ids(&l).len(), 8);
}

// ---------------------------------------------------------------------------------------------------------------
// §9.8: cómo se enseña (presentacion, cargas, apoyos)
// ---------------------------------------------------------------------------------------------------------------

/// Cómo se enseña la simulación del tetraedro, escrito como lo escribe Python: un `1e-05` y un `-0.0` (lo que no puede
/// salir retocado) y una clave de más dentro de `presentacion` (va tal cual) y de un apoyo (no se sirve).
const PRESENTACION: &str = r#" "presentacion": {"campo": "von_mises", "deformada": {"campo": "desplazamiento", "factor": 140, "contorno_sin_deformar": true},
  "vista": {"desde": [0, -1, 0], "arriba": [0, 0, 1.0]}, "aristas": false, "luces": true, "detalle": 1e-05},
 "cargas": [{"tipo": "fuerza", "punto": [9.5, 0.045, -0.0], "vector": [0.0, 0.0, 10.0], "unidad": "N",
   "texto": "10 N hacia arriba en la punta (supuesto)"}],
 "apoyos": [{"tipo": "empotrado", "vertices": "empotrado.u8", "texto": "raíz empotrada (supuesto)", "otro": 3}],
"#;

/// Qué vértices del tetraedro están empotrados (uno por vértice, 0 o 1).
const EMPOTRADO: [u8; 4] = [1, 0, 0, 1];

/// El texto de [`texto_valido`] con [`PRESENTACION`] delante de su campo de más.
fn texto_presentado(id: &str, pieza_sha256: &str) -> String {
    texto_valido(id, pieza_sha256).replacen(
        " \"registro\":",
        &format!("{PRESENTACION} \"registro\":"),
        1,
    )
}

/// Escribe la simulación válida del tetraedro con cómo se enseña y su `empotrado.u8`, y devuelve el texto del JSON.
fn escribir_presentada(e: &Escenario, id: &str) -> String {
    escribir_valida(e, id);
    e.escribir(&format!("simulaciones/{id}/empotrado.u8"), &EMPOTRADO);
    let texto = texto_presentado(id, &e.huella("piezas/mano.stl"));
    e.escribir(
        &format!("simulaciones/{id}/simulacion.json"),
        texto.as_bytes(),
    );
    texto
}

/// Como [`escribir_presentada`], pero el JSON pasa por `f` (y se escribe con `serde_json`).
fn escribir_presentada_cambiada(e: &Escenario, id: &str, f: impl FnOnce(&mut Value)) {
    let mut v: Value = serde_json::from_str(&escribir_presentada(e, id)).unwrap();
    f(&mut v);
    e.escribir_json(&format!("simulaciones/{id}/simulacion.json"), &v);
}

#[test]
fn el_fichero_de_una_simulacion_con_como_se_ensena_cumple_su_esquema() {
    let v: Value = serde_json::from_str(&texto_presentado("sim", &"a".repeat(64))).unwrap();
    validar("simulacion", &v);
}

#[test]
fn la_presentacion_y_las_cargas_salen_tal_cual_y_los_apoyos_con_la_huella_de_su_fichero() {
    let (e, _) = Escenario::de_prueba("sim-presentada");
    escribir_presentada(&e, "presentada");
    escribir_valida(&e, "sin_presentacion");
    let s = arrancar_en(&e);
    let r = s.get("/api/v1/simulaciones?conjunto=brazo_y_mano");
    assert_eq!(r.estado, 200, "{}", r.texto());
    let l = lista(&s, "brazo_y_mano");
    assert_eq!(l["avisos"], json!([]), "{l:#}");
    assert_eq!(ids(&l), ["presentada", "sin_presentacion"]);
    // Con sus bytes: tal cual, también lo que el servidor no conoce.
    let texto = r.texto();
    let crudo = |desde: &str, hasta: &str| {
        let i = PRESENTACION.find(desde).unwrap() + desde.len();
        PRESENTACION[i..].split(hasta).next().unwrap().to_string()
    };
    let presentacion = crudo("\"presentacion\": ", ",\n \"cargas\"");
    let cargas = crudo("\"cargas\": ", ",\n \"apoyos\"");
    assert!(
        texto.contains(&presentacion),
        "falta {presentacion} en {texto}"
    );
    assert!(texto.contains(&cargas), "falta {cargas} en {texto}");
    let sim = &l["simulaciones"][0];
    assert_eq!(sim["presentacion"]["detalle"], 1e-05);
    assert_eq!(
        sim["cargas"][0]["texto"],
        "10 N hacia arriba en la punta (supuesto)"
    );
    let empotrado = json!({ "id": sha256(&EMPOTRADO), "bytes": 4 });
    assert_eq!(
        sim["apoyos"],
        json!([{ "tipo": "empotrado", "texto": "raíz empotrada (supuesto)", "vertices": empotrado }])
    );
    assert!(
        !texto.contains("empotrado.u8"),
        "los nombres de fichero no salen: {texto}"
    );
    // Sin ellos, sale como hoy: sin las claves.
    let sin = l["simulaciones"][1].as_object().unwrap();
    for k in ["presentacion", "cargas", "apoyos"] {
        assert!(!sin.contains_key(k), "{k} en {sin:?}");
    }
    // El fichero de apoyos baja por su huella como los demás, y deja de bajar si cambia.
    let id = sha256(&EMPOTRADO);
    let r = s.get(&format!("/api/v1/datos/{id}"));
    assert_eq!(r.estado, 200, "{}", r.texto());
    assert_eq!(r.cuerpo, EMPOTRADO);
    assert_eq!(r.cabecera("content-type"), Some("application/octet-stream"));
    let nuevo = [1u8, 1, 1, 1];
    e.escribir("simulaciones/presentada/empotrado.u8", &nuevo);
    assert_eq!(s.get(&format!("/api/v1/datos/{id}")).estado, 404);
    let l = lista(&s, "brazo_y_mano");
    assert_eq!(
        l["simulaciones"][0]["apoyos"][0]["vertices"]["id"],
        sha256(&nuevo)
    );
    assert_eq!(
        s.get(&format!("/api/v1/datos/{}", sha256(&nuevo))).cuerpo,
        nuevo
    );
}

#[test]
fn cada_regla_rota_de_como_se_ensena_deja_la_simulacion_fuera_con_su_aviso() {
    let (e, _) = Escenario::de_prueba("sim-presentacion-mala");
    escribir_presentada(&e, "buena");
    let json_de = |id: &str| format!("simulaciones/{id}/simulacion.json");
    // (id, palabra que tiene que salir en el texto del aviso)
    let mut esperados: Vec<(&str, &str)> = Vec::new();
    let mut mala = |id: &'static str, palabra: &'static str, f: &dyn Fn(&mut Value)| {
        escribir_presentada_cambiada(&e, id, f);
        esperados.push((id, palabra));
    };
    mala("presentacion_no_objeto", "presentacion", &|v| {
        v["presentacion"] = json!("von_mises")
    });
    mala("campo_que_no_existe", "not in `campos`", &|v| {
        v["presentacion"]["campo"] = json!("temperatura")
    });
    mala("campo_no_texto", "presentacion.campo", &|v| {
        v["presentacion"]["campo"] = json!(1)
    });
    mala("deformada_no_objeto", "deformada", &|v| {
        v["presentacion"]["deformada"] = json!(140)
    });
    mala(
        "deformada_de_campo_que_no_existe",
        "not in `campos`",
        &|v| v["presentacion"]["deformada"]["campo"] = json!("velocidad"),
    );
    mala("deformada_de_una_componente", "3 componentes", &|v| {
        v["presentacion"]["deformada"]["campo"] = json!("von_mises")
    });
    mala("deformada_sin_longitud", "not a length", &|v| {
        v["campos"][1]["unidad"] = json!("N")
    });
    mala("factor_cero", "factor", &|v| {
        v["presentacion"]["deformada"]["factor"] = json!(0)
    });
    mala("factor_negativo", "factor", &|v| {
        v["presentacion"]["deformada"]["factor"] = json!(-140)
    });
    mala("factor_de_mas", "factor", &|v| {
        v["presentacion"]["deformada"]["factor"] = json!(1_000_001)
    });
    mala("factor_texto", "factor", &|v| {
        v["presentacion"]["deformada"]["factor"] = json!("140")
    });
    mala("sin_factor", "factor", &|v| {
        v["presentacion"]["deformada"]
            .as_object_mut()
            .unwrap()
            .remove("factor");
    });
    mala("contorno_no_booleano", "contorno_sin_deformar", &|v| {
        v["presentacion"]["deformada"]["contorno_sin_deformar"] = json!("sí")
    });
    mala("vista_desde_nula", "is zero", &|v| {
        v["presentacion"]["vista"]["desde"] = json!([0, -0.0, 0])
    });
    mala("vista_arriba_nula", "is zero", &|v| {
        v["presentacion"]["vista"]["arriba"] = json!([0.0, 0.0, 0.0])
    });
    mala("vista_paralela", "are parallel", &|v| {
        v["presentacion"]["vista"]["arriba"] = json!([0, 2.5, 0])
    });
    mala("vista_en_contra", "are parallel", &|v| {
        v["presentacion"]["vista"]["arriba"] = json!([0, 1e-300, 0])
    });
    mala("vista_de_dos", "three finite numbers", &|v| {
        v["presentacion"]["vista"]["desde"] = json!([0, -1])
    });
    mala("vista_con_texto", "three finite numbers", &|v| {
        v["presentacion"]["vista"]["arriba"] = json!([0, 0, "1"])
    });
    mala("vista_sin_arriba", "three finite numbers", &|v| {
        v["presentacion"]["vista"]
            .as_object_mut()
            .unwrap()
            .remove("arriba");
    });
    mala("aristas_no_booleano", "aristas", &|v| {
        v["presentacion"]["aristas"] = json!(1)
    });
    mala("luces_no_booleano", "luces", &|v| {
        v["presentacion"]["luces"] = json!("no")
    });
    mala("cargas_no_lista", "cargas", &|v| v["cargas"] = json!({}));
    mala("sesenta_y_cinco_cargas", "64", &|v| {
        let una = v["cargas"][0].clone();
        v["cargas"] = Value::Array(vec![una; 65]);
    });
    mala("carga_vector_nulo", "is zero", &|v| {
        v["cargas"][0]["vector"] = json!([0, 0, -0.0])
    });
    mala("carga_punto_de_cuatro", "three finite numbers", &|v| {
        v["cargas"][0]["punto"] = json!([1, 2, 3, 4])
    });
    mala("carga_sin_vector", "three finite numbers", &|v| {
        v["cargas"][0].as_object_mut().unwrap().remove("vector");
    });
    mala("carga_sin_tipo", "tipo", &|v| {
        v["cargas"][0].as_object_mut().unwrap().remove("tipo");
    });
    mala("carga_sin_unidad", "unidad", &|v| {
        v["cargas"][0]["unidad"] = json!(null)
    });
    mala("carga_no_objeto", "tipo", &|v| {
        v["cargas"][0] = json!([1, 2, 3])
    });
    mala("carga_texto_largo", "200", &|v| {
        v["cargas"][0]["texto"] = json!("é".repeat(201))
    });
    mala("carga_texto_no_texto", "texto", &|v| {
        v["cargas"][0]["texto"] = json!(["10 N"])
    });
    mala("apoyos_no_lista", "apoyos", &|v| {
        v["apoyos"] = json!("empotrado.u8")
    });
    mala("diecisiete_apoyos", "16", &|v| {
        let uno = v["apoyos"][0].clone();
        v["apoyos"] = Value::Array(vec![uno; 17]);
    });
    mala("apoyo_sin_tipo", "tipo", &|v| {
        v["apoyos"][0].as_object_mut().unwrap().remove("tipo");
    });
    mala("apoyo_texto_largo", "200", &|v| {
        v["apoyos"][0]["texto"] = json!("x".repeat(201))
    });
    mala("apoyo_sin_fichero", "file name", &|v| {
        v["apoyos"][0].as_object_mut().unwrap().remove("vertices");
    });
    mala("apoyo_con_barra", "file name", &|v| {
        v["apoyos"][0]["vertices"] = json!("sub/empotrado.u8")
    });
    mala("apoyo_que_sube", "file name", &|v| {
        v["apoyos"][0]["vertices"] = json!("../buena/empotrado.u8")
    });
    mala("sin_malla", "malla", &|v| {
        let o = v.as_object_mut().unwrap();
        for k in ["malla", "campos", "presentacion", "cargas"] {
            o.remove(k);
        }
    });
    mala("cargas_sin_malla", "malla", &|v| {
        let o = v.as_object_mut().unwrap();
        for k in ["malla", "campos", "presentacion", "apoyos"] {
            o.remove(k);
        }
    });
    mala("presentacion_sin_malla", "malla", &|v| {
        let o = v.as_object_mut().unwrap();
        for k in ["malla", "campos", "cargas", "apoyos"] {
            o.remove(k);
        }
        o["presentacion"] = json!({ "luces": true });
    });
    // Los que se rompen en el fichero de apoyos, no en el JSON.
    escribir_presentada(&e, "apoyo_que_mide_de_mas");
    e.escribir(
        "simulaciones/apoyo_que_mide_de_mas/empotrado.u8",
        &[1, 0, 0, 1, 0],
    );
    esperados.push(("apoyo_que_mide_de_mas", "by its numbers"));
    escribir_presentada(&e, "apoyo_con_un_dos");
    let con_un_dos = [0u8, 1, 2, 1];
    e.escribir("simulaciones/apoyo_con_un_dos/empotrado.u8", &con_un_dos);
    esperados.push(("apoyo_con_un_dos", "0 and 1"));
    escribir_presentada(&e, "apoyo_que_sale");
    let dentro = e.proyecto.join("simulaciones/apoyo_que_sale/empotrado.u8");
    let fuera_solo = [0u8, 0, 1, 1];
    std::fs::write(e.fuera.join("empotrado.u8"), fuera_solo).unwrap();
    std::fs::remove_file(&dentro).unwrap();
    std::os::unix::fs::symlink(e.fuera.join("empotrado.u8"), &dentro).unwrap();
    esperados.push(("apoyo_que_sale", "is a link"));
    // Un factor que no es finito no se puede leer: el JSON no vale.
    escribir_presentada(&e, "factor_infinito");
    let texto = texto_presentado("factor_infinito", &e.huella("piezas/mano.stl")).replacen(
        "\"factor\": 140",
        "\"factor\": 1e400",
        1,
    );
    e.escribir(&json_de("factor_infinito"), texto.as_bytes());
    esperados.push(("factor_infinito", "JSON"));

    let s = arrancar_en(&e);
    let l = lista(&s, "brazo_y_mano");
    assert_eq!(ids(&l), ["buena"], "nunca media presentación: {l:#}");
    let dados = avisos(&l);
    for (id, palabra) in &esperados {
        let ruta = json_de(id);
        let (codigo, texto) = dados
            .get(&ruta)
            .unwrap_or_else(|| panic!("sin aviso de {ruta}: {dados:#?}"));
        assert_eq!(codigo, "simulacion_ilegible", "{ruta}");
        assert!(
            texto.contains(palabra),
            "{ruta}: «{texto}» no dice «{palabra}»"
        );
    }
    assert_eq!(dados.len(), esperados.len(), "{dados:#?}");
    // Los apoyos de las que no salen no se sirven.
    for bytes in [&con_un_dos, &fuera_solo] {
        assert_eq!(
            s.get(&format!("/api/v1/datos/{}", sha256(bytes))).estado,
            404
        );
    }
}

#[test]
fn en_el_borde_de_cada_tope_de_como_se_ensena_la_simulacion_sale() {
    let (e, _) = Escenario::de_prueba("sim-presentacion-borde");
    let mut buenas: Vec<&str> = Vec::new();
    let mut buena = |id: &'static str, f: &dyn Fn(&mut Value)| {
        escribir_presentada_cambiada(&e, id, f);
        buenas.push(id);
    };
    buena("borde_64_cargas", &|v| {
        let una = v["cargas"][0].clone();
        v["cargas"] = Value::Array(vec![una; 64]);
    });
    buena("borde_16_apoyos", &|v| {
        let uno = v["apoyos"][0].clone();
        v["apoyos"] = Value::Array(vec![uno; 16]);
    });
    buena("borde_factor_un_millon", &|v| {
        v["presentacion"]["deformada"]["factor"] = json!(1_000_000)
    });
    buena("borde_factor_diminuto", &|v| {
        v["presentacion"]["deformada"]["factor"] = json!(1e-300)
    });
    buena("borde_textos_de_200", &|v| {
        v["cargas"][0]["texto"] = json!("é".repeat(200));
        v["apoyos"][0]["texto"] = json!("ñ".repeat(200));
    });
    buena("borde_casi_paralelos", &|v| {
        v["presentacion"]["vista"] = json!({ "desde": [1, 0, 0], "arriba": [1, 0.001, 0] })
    });
    buena("borde_en_metros", &|v| {
        v["campos"][1]["unidad"] = json!("m")
    });
    buena("borde_en_um", &|v| v["campos"][1]["unidad"] = json!("um"));
    buena("borde_en_micras", &|v| {
        v["campos"][1]["unidad"] = json!("µm")
    });
    buena("borde_solo_vista", &|v| {
        let o = v.as_object_mut().unwrap();
        o.remove("cargas");
        o.remove("apoyos");
        o["presentacion"] = json!({ "vista": { "desde": [0, -1, 0], "arriba": [0, 0, 1] } });
    });
    buena("borde_sin_textos", &|v| {
        v["cargas"][0].as_object_mut().unwrap().remove("texto");
        v["apoyos"][0].as_object_mut().unwrap().remove("texto");
    });
    buena("borde_listas_vacias", &|v| {
        v["cargas"] = json!([]);
        v["apoyos"] = json!([]);
    });
    let s = arrancar_en(&e);
    let l = lista(&s, "brazo_y_mano");
    assert_eq!(l["avisos"], json!([]), "{:#}", l["avisos"]);
    let mut esperadas: Vec<&str> = buenas.clone();
    esperadas.sort();
    assert_eq!(ids(&l), esperadas);
    let por_id = |id: &str| {
        l["simulaciones"]
            .as_array()
            .unwrap()
            .iter()
            .find(|s| s["id"] == id)
            .unwrap()
            .clone()
    };
    assert_eq!(
        por_id("borde_64_cargas")["cargas"]
            .as_array()
            .unwrap()
            .len(),
        64
    );
    assert_eq!(
        por_id("borde_16_apoyos")["apoyos"]
            .as_array()
            .unwrap()
            .len(),
        16
    );
    assert_eq!(
        por_id("borde_sin_textos")["apoyos"][0]["texto"],
        Value::Null
    );
    assert_eq!(por_id("borde_listas_vacias")["apoyos"], json!([]));
}

#[test]
fn dieciseis_apoyos_de_4_millones_de_vertices_se_miran_sin_que_el_proceso_suba_mas_de_unos_pocos_mb(
) {
    let (e, _) = Escenario::de_prueba("sim-apoyos-grandes");
    let n = 4_000_000u64;
    escribir_con_vertices(&e, "grande", "brazo_y_mano", n);
    let empotrado: Vec<u8> = (0..n).map(|i| (i % 2) as u8).collect();
    e.escribir("simulaciones/grande/empotrado.u8", &empotrado);
    let json = e.proyecto.join("simulaciones/grande/simulacion.json");
    let mut v: Value = serde_json::from_slice(&std::fs::read(&json).unwrap()).unwrap();
    v["apoyos"] = Value::Array(vec![
        json!({ "tipo": "empotrado", "vertices": "empotrado.u8" });
        16
    ]);
    e.escribir_json("simulaciones/grande/simulacion.json", &v);
    let s = arrancar_en(&e);
    let (antes, _) = memoria_kib(s.pid);
    let l = lista(&s, "brazo_y_mano");
    assert_eq!(l["avisos"], json!([]), "{:#}", l["avisos"]);
    assert_eq!(
        l["simulaciones"][0]["apoyos"][15]["vertices"],
        json!({ "id": sha256(&empotrado), "bytes": n })
    );
    let (_, maximo) = memoria_kib(s.pid);
    assert!(
        maximo.saturating_sub(antes) < 3 * 1024,
        "el servidor subió {} KiB mirando los apoyos",
        maximo.saturating_sub(antes)
    );
}
