//! Turnos con cerrojo de fichero y tope de memoria por trabajo, con el binario ensamblado.

mod comun;

use comun::*;
use serde_json::{json, Value};

fn intervalo(recibo: &Value) -> (f64, f64) {
    (
        recibo["datos"]["inicio"].as_f64().unwrap(),
        recibo["datos"]["fin"].as_f64().unwrap(),
    )
}

/// Lanza dos trabajos distintos a la vez y devuelve sus recibos (a, b).
fn dos_trabajos(b: &Banco) -> (Value, Value) {
    let (ia, _) =
        b.lanzar(json!({ "modo": "tarda", "segundos": 1.5, "pasos": 3, "etiqueta": "a" }));
    let (ib, _) =
        b.lanzar(json!({ "modo": "tarda", "segundos": 1.5, "pasos": 3, "etiqueta": "b" }));
    assert_ne!(ia, ib);
    let ra = b.esperar_recibo(&ia, ESPERA_LARGA).json;
    let rb = b.esperar_recibo(&ib, ESPERA_LARGA).json;
    // Ninguno pisa los ficheros del otro: cada recibo, con su id y su etiqueta, en su carpeta.
    for (id, r, etiqueta) in [(&ia, &ra, "a"), (&ib, &rb, "b")] {
        assert_eq!(r["datos"]["etiqueta"], etiqueta);
        let en_disco: Value = serde_json::from_slice(
            &std::fs::read(b.carpeta_trabajo(id).join("recibo.json")).unwrap(),
        )
        .unwrap();
        assert_eq!(&en_disco, r);
        let progreso =
            std::fs::read_to_string(b.carpeta_trabajo(id).join("progreso.jsonl")).unwrap();
        assert_eq!(
            progreso.lines().count(),
            4,
            "progress of {etiqueta}: {progreso}"
        );
    }
    (ra, rb)
}

#[test]
fn con_un_turno_dos_trabajos_distintos_van_en_serie() {
    let b = Banco::con("serie", ejecutores(1, 200, 60));
    let (ra, rb) = dos_trabajos(&b);
    let ((a0, a1), (b0, b1)) = (intervalo(&ra), intervalo(&rb));
    assert!(
        a1 <= b0 || b1 <= a0,
        "they overlapped with 1 slot: a {a0}–{a1}, b {b0}–{b1}"
    );
}

#[test]
fn con_dos_turnos_dos_trabajos_distintos_van_en_paralelo() {
    let b = Banco::con("paralelo", ejecutores(2, 200, 60));
    let (ra, rb) = dos_trabajos(&b);
    let ((a0, a1), (b0, b1)) = (intervalo(&ra), intervalo(&rb));
    assert!(
        a0 < b1 && b0 < a1,
        "they did not overlap with 2 slots: a {a0}–{a1}, b {b0}–{b1}"
    );
}

fn contexto(r: &Value, k: &str) -> f64 {
    r["contexto"][k]
        .as_f64()
        .unwrap_or_else(|| panic!("without contexto.{k}: {r}"))
}

#[test]
fn segundos_cuenta_desde_que_corre_y_segundos_en_cola_lo_que_espero_turno() {
    let b = Banco::con("segundos", ejecutores(1, 200, 60));
    let (ra, rb) = dos_trabajos(&b);
    let (primero, segundo) = if intervalo(&ra).0 < intervalo(&rb).0 {
        (ra, rb)
    } else {
        (rb, ra)
    };
    // P1: las cotas de arriba, por `umbral` (un corredor cargado arranca más tarde y va más lento).
    let tope = umbral(std::time::Duration::from_secs(3)).as_secs_f64();
    for r in [&primero, &segundo] {
        let s = contexto(r, "segundos");
        assert!(
            (1.5..tope).contains(&s),
            "segundos {s} (umbral {tope}): {r}"
        );
    }
    let (cola1, cola2) = (
        contexto(&primero, "segundos_en_cola"),
        contexto(&segundo, "segundos_en_cola"),
    );
    let tope_cola = umbral(std::time::Duration::from_secs(1)).as_secs_f64();
    assert!(
        cola1 < tope_cola,
        "the first one did not wait for a slot: {cola1} (threshold {tope_cola})"
    );
    assert!(
        cola2 >= 1.3,
        "the second one waited as long as the first one took: {cola2}"
    );

    // Cancelado mientras espera turno: no llegó a correr.
    let (largo, _) = b.lanzar(json!({ "modo": "tarda", "segundos": 3.0, "etiqueta": "largo" }));
    let (en_cola, _) = b.lanzar(json!({ "modo": "tarda", "segundos": 1.0, "etiqueta": "cola" }));
    std::thread::sleep(std::time::Duration::from_millis(700));
    let (quien_espera, quien_corre) = match b.estado_interno(&en_cola)["fase"].as_str() {
        Some("en_cola") => (en_cola, largo),
        _ => (largo, en_cola),
    };
    let c = b.talos(&["cancelar", &quien_espera]);
    assert_eq!(c.json["codigo"], "cancelado", "{}", c.json);
    assert_eq!(contexto(&c.json, "segundos"), 0.0, "{}", c.json);
    assert!(contexto(&c.json, "segundos_en_cola") >= 0.5, "{}", c.json);
    b.esperar_recibo(&quien_corre, ESPERA_LARGA);
}

#[test]
fn el_trabajo_que_come_memoria_acaba_en_memoria_y_el_de_al_lado_acaba_bien() {
    let b = Banco::con("memoria", ejecutores(2, 100, 60));
    let (glot, _) = b.lanzar(json!({ "modo": "come_memoria" }));
    let (otro, _) = b.lanzar(json!({ "modo": "tarda", "segundos": 2.0 }));
    let r = b.esperar_recibo(&glot, ESPERA_LARGA);
    assert_eq!(r.json["veredicto"], "no_evaluable");
    assert_eq!(r.json["codigo"], "memoria", "{}", r.json);
    assert_eq!(r.codigo, 2);
    assert_eq!(r.json["umbrales"]["nucleo_memoria_max"]["valor"], 100);
    let r = b.esperar_recibo(&otro, ESPERA_LARGA);
    assert_eq!(r.json["veredicto"], "pasa", "{}", r.json);
}
