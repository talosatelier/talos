//! §8.9 y §8.5 con el binario de verdad: un fichero nombrado de varias formas se lee una vez por petición (la memoria
//! del servidor no crece con cada nombre) y lo que sale «tal cual» sale con sus cifras.

mod comun;

use serde_json::{json, Value};

use comun::*;

/// Una ficha de unos 6 MiB que es una lista de ceros (lo que más crece al leerla como árbol).
fn ficha_grande() -> Vec<u8> {
    let ceros = vec!["0"; 3 << 20].join(",");
    format!(r#"{{"format":"talos-datasheet/1","name":"grande","shapes":[{ceros}]}}"#).into_bytes()
}

#[test]
fn una_ficha_nombrada_de_cuatro_formas_se_lee_una_vez_y_sale_tal_cual() {
    let e = Escenario::vacio("ficha-alias");
    let ficha = ficha_grande();
    e.escribir("datasheets/f.json", &ficha);
    let alias = [
        "datasheets/f.json",
        "./datasheets/f.json",
        "datasheets/./f.json",
        "././datasheets/f.json",
    ];
    let componentes: Vec<Value> = alias
        .iter()
        .enumerate()
        .map(|(i, r)| json!({ "id": format!("c{i}"), "datasheet": r }))
        .collect();
    e.escribir_json(
        "c.json",
        &json!({ "format": "talos-assembly/1", "name": "alias", "parts": [], "components": componentes }),
    );
    let s = arrancar_en(&e);
    let antes = memoria_kib(s.pid).1;
    let r = s.get("/api/v1/assemblies/c");
    assert_eq!(r.estado, 200, "{}", &r.texto()[..200.min(r.texto().len())]);
    let v = r.json();
    validar("assembly", &v);
    let original: Value = serde_json::from_slice(&ficha).unwrap();
    for a in alias {
        assert_eq!(v["datasheets"][a]["sha256"], sha256(&ficha), "{a}");
        assert!(v["datasheets"][a]["datasheet"] == original, "{a}");
    }
    // Leída como árbol, cada nombre costaba ~260 MB (revisión del 4-12); leída una vez y servida tal cual, unas
    // pocas veces su tamaño en total.
    let crecio = memoria_kib(s.pid).1.saturating_sub(antes);
    assert!(crecio < 150 * 1024, "la memoria creció {crecio} KiB");
}

#[test]
fn los_numeros_de_lo_que_sale_tal_cual_conservan_sus_cifras() {
    let e = Escenario::vacio("cifras");
    e.escribir(
        "datasheets/f.json",
        br#"{"format":"talos-datasheet/1","name":"f","grande":123456789012345678901234567890,"menos_cero":-0.0}"#,
    );
    e.escribir(
        "c.json",
        br#"{"format":"talos-assembly/1","name":"c","x":123456789012345678901234567891,"e":1e5,
            "parts":[],"components":[{"id":"c0","datasheet":"datasheets/f.json"}]}"#,
    );
    let s = arrancar_en(&e);
    let r = s.get("/api/v1/assemblies/c");
    assert_eq!(r.estado, 200);
    validar("assembly", &r.json());
    let texto = r.texto();
    for cifras in [
        "123456789012345678901234567890",
        "123456789012345678901234567891",
        "-0.0",
        "1e5",
    ] {
        assert!(texto.contains(cifras), "falta {cifras} en {texto}");
    }
}

#[test]
fn un_recibo_sale_tal_cual_con_sus_bytes() {
    let (e, _) = Escenario::de_prueba("recibo-tal-cual");
    let s = arrancar_en(&e);
    let lista = s.json("/api/v1/receipts?assembly=brazo_y_mano");
    for fila in lista["receipts"].as_array().unwrap() {
        let (id, ruta) = (fila["id"].as_str().unwrap(), fila["path"].as_str().unwrap());
        let r = s.get(&format!("/api/v1/receipts/{id}"));
        assert_eq!(r.estado, 200);
        validar("receipt", &r.json());
        let bytes = std::fs::read(e.proyecto.join(ruta)).unwrap();
        assert!(
            r.cuerpo.windows(bytes.len()).any(|w| w == bytes),
            "{ruta} no sale tal cual"
        );
    }
}

#[test]
fn con_mucho_leido_a_la_vez_las_que_no_caben_contestan_503_ocupado_y_ninguna_sale_a_medias() {
    // Ocho recibos del conjunto de casi 8 MiB: cada petición lee casi su tope entero (64 MiB); ocho a la vez pasan de
    // lo que el servidor lee a la vez (§8.12, final).
    let e = Escenario::vacio("bolsa");
    let conjunto =
        json!({ "format": "talos-assembly/1", "name": "c", "parts": [], "components": [] });
    e.escribir_json("c.json", &conjunto);
    for i in 0..8u8 {
        let mut r = e.recibo(
            "holds",
            &format!("{i:02x}").repeat(32),
            "2026-12-01T21:10:18.200+01:00",
            vec![e.entrada("assembly", "c.json")],
            json!({}),
        );
        let sin = serde_json::to_string(&r).unwrap().len();
        r["data"] = json!({ "r": "y".repeat((8 << 20) - 8192 - sin) });
        e.escribir(
            &format!("receipts/g/r{i}.json"),
            serde_json::to_string(&r).unwrap().as_bytes(),
        );
    }
    let s = arrancar_en(&e);
    let hilos: Vec<_> = (0..8)
        .map(|_| {
            let (puerto, cab) = (s.puerto, s.cabeceras());
            std::thread::spawn(move || pedir(puerto, "GET", "/api/v1/receipts?assembly=c", &cab))
        })
        .collect();
    let respuestas: Vec<Respuesta> = hilos.into_iter().map(|h| h.join().unwrap()).collect();
    let estados: Vec<u16> = respuestas.iter().map(|r| r.estado).collect();
    assert!(estados.contains(&503), "{estados:?}");
    for r in &respuestas {
        match r.estado {
            503 => {
                validar("error", &r.json());
                assert_eq!(r.json()["code"], "busy");
            }
            200 => {
                let v = r.json();
                validar("receipts", &v);
                assert!(
                    v.get("warnings").is_none(),
                    "una respuesta a medias: {:?}",
                    v.get("warnings")
                );
                assert_eq!(v["receipts"].as_array().unwrap().len(), 8);
            }
            otro => panic!("{otro}: {}", r.texto()),
        }
    }
    // Al acabar, la bolsa vuelve: una sola petición cabe entera.
    let v = s.json("/api/v1/receipts?assembly=c");
    assert!(v.get("warnings").is_none());
}
