//! Disco lleno en la carpeta de estado (A2): un tmpfs pequeño dentro de un espacio de nombres, sin sudo.

mod comun;

use comun::*;
use serde_json::json;

#[test]
fn con_el_disco_lleno_el_recibo_bueno_no_se_pierde_y_el_estado_dice_sin_espacio() {
    let b = Banco::nuevo("disco_lleno");
    let p = b.peticion(json!({ "mode": "recibo_y_espera", "seconds": 1.5 }));
    let guion = format!(
        r#"
"$TALOS" submit '{p}' > "$OUT/lanzar.json"; echo $? > "$OUT/lanzar.rc"
ID=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["job_id"])' "$OUT/lanzar.json")
T="$D/est/jobs/$ID"
for i in $(seq 200); do [ -f "$T/output/receipt.json" ] && break; sleep 0.05; done
dd if=/dev/zero of="$D/relleno" bs=4k 2>/dev/null
sleep 3
"$TALOS" status "$ID" > "$OUT/lleno.json"; echo $? > "$OUT/lleno.rc"
ls -A "$T" > "$OUT/lleno.ls"
rm -f "$D/relleno"
"$TALOS" status "$ID" --wait 10 > "$OUT/final.json"; echo $? > "$OUT/final.rc"
sleep 0.5
ls -A "$T" > "$OUT/final.ls"
"#,
        p = p.display()
    );
    let Some(out) = en_disco_pequeno(&b, 512, &guion) else {
        return;
    };
    let rc = |n: &str| {
        std::fs::read_to_string(out.join(n))
            .unwrap()
            .trim()
            .to_string()
    };
    let lleno = leer_json(&out.join("lleno.json"));
    validar_con("contracts/core/status.schema.json", &lleno);
    assert_eq!(rc("lleno.rc"), "75", "{lleno}");
    assert_eq!(lleno["status"], "no_space", "{lleno}");
    assert_eq!(lleno["code"], "no_space", "{lleno}");
    let final_ = leer_json(&out.join("final.json"));
    assert_eq!(rc("final.rc"), "0", "{final_}");
    validar_recibo(&final_);
    assert_eq!(final_["verdict"], "passes", "{final_}");
    assert_eq!(final_["data"]["ok"], 1);
    for ls in ["lleno.ls", "final.ls"] {
        let nombres = std::fs::read_to_string(out.join(ls)).unwrap();
        assert!(
            !nombres.contains(".tmp-"),
            "temporary files are left in {ls}: {nombres}"
        );
    }
}

#[test]
fn el_supervisor_no_espera_sitio_para_siempre_y_el_siguiente_estado_publica_lo_anotado() {
    let b = Banco::nuevo("disco_lleno_tope");
    let p = b.peticion(json!({ "mode": "recibo_y_espera", "seconds": 1.5 }));
    // Con TALOS_MAX_SPACE_WAIT_S=1 el supervisor se rinde al segundo de no poder cerrar y sale.
    let guion = format!(
        r#"
export TALOS_MAX_SPACE_WAIT_S=1
date +%s.%N > "$OUT/t_lanzar"
"$TALOS" submit '{p}' > "$OUT/lanzar.json"
ID=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["job_id"])' "$OUT/lanzar.json")
T="$D/est/jobs/$ID"
SUP=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["supervisor_pid"])' "$T/status.json")
for i in $(seq 200); do [ -f "$T/output/receipt.json" ] && break; sleep 0.05; done
dd if=/dev/zero of="$D/relleno" bs=4k 2>/dev/null
for i in $(seq 300); do kill -0 "$SUP" 2>/dev/null || break; sleep 0.05; done
if kill -0 "$SUP" 2>/dev/null; then echo vivo > "$OUT/supervisor"; else echo salio > "$OUT/supervisor"; fi
date +%s.%N > "$OUT/t_salio"
"$TALOS" status "$ID" > "$OUT/lleno.json"; echo $? > "$OUT/lleno.rc"
rm -f "$D/relleno"
sleep 3
"$TALOS" status "$ID" > "$OUT/final.json"; echo $? > "$OUT/final.rc"
"#,
        p = p.display()
    );
    let Some(out) = en_disco_pequeno(&b, 512, &guion) else {
        return;
    };
    let leer = |n: &str| {
        std::fs::read_to_string(out.join(n))
            .unwrap()
            .trim()
            .to_string()
    };
    assert_eq!(
        leer("supervisor"),
        "salio",
        "the supervisor is still waiting for room"
    );
    let lleno = leer_json(&out.join("lleno.json"));
    validar_con("contracts/core/status.schema.json", &lleno);
    assert_eq!(
        (leer("lleno.rc").as_str(), lleno["status"].as_str()),
        ("75", Some("no_space")),
        "{lleno}"
    );
    let final_ = leer_json(&out.join("final.json"));
    assert_eq!(leer("final.rc"), "0", "{final_}");
    validar_recibo(&final_);
    assert_eq!(final_["data"]["ok"], 1, "{final_}");
    // B3: `segundos` es lo que anotó el supervisor (lo que corrió el trabajador), no hasta que alguien preguntó (3 s
    // después de que saliera el supervisor).
    let t = |n: &str| leer(n).parse::<f64>().unwrap();
    let corrio_como_mucho = t("t_salio") - t("t_lanzar");
    let segundos = final_["context"]["seconds"].as_f64().unwrap();
    assert!(
        segundos >= 1.5 && segundos <= corrio_como_mucho,
        "segundos {segundos}: the worker slept 1.5 s and everything happened in {corrio_como_mucho:.2} s"
    );
}

/// B4: `--until-done` con el disco de la carpeta de estado lleno no espera para siempre sin decir nada: devuelve el
/// estado `no_space` (salida 75, «vuelve a preguntar»), con el mensaje que dice qué hacer.
#[test]
fn hasta_acabar_con_el_disco_lleno_devuelve_sin_espacio_en_vez_de_colgarse() {
    let b = Banco::nuevo("hasta_acabar_lleno");
    std::fs::write(
        b.dir.join("args.json"),
        json!({ "mode": "tarda", "seconds": 3 }).to_string(),
    )
    .unwrap();
    let guion = format!(
        r#"
export TALOS_EXTRA_COMMANDS='{extra}'
"$TALOS" operacion_falsa args.json --until-done > "$OUT/orden.json" 2> "$OUT/orden.err" &
ORDEN=$!
for i in $(seq 200); do ls "$D/est/jobs/"*/output/progress.jsonl >/dev/null 2>&1 && break; sleep 0.05; done
dd if=/dev/zero of="$D/relleno" bs=4k 2>/dev/null
for i in $(seq 400); do kill -0 "$ORDEN" 2>/dev/null || break; sleep 0.05; done
if kill -0 "$ORDEN" 2>/dev/null; then echo colgada > "$OUT/orden"; kill "$ORDEN"; else echo volvio > "$OUT/orden"; fi
wait "$ORDEN"; echo $? > "$OUT/command.rc"
rm -f "$D/relleno"
"#,
        extra = ordenes_de_prueba().display()
    );
    let Some(out) = en_disco_pequeno(&b, 512, &guion) else {
        return;
    };
    let leer = |n: &str| {
        std::fs::read_to_string(out.join(n))
            .unwrap()
            .trim()
            .to_string()
    };
    assert_eq!(
        leer("orden"),
        "volvio",
        "--until-done is still waiting with the disk full"
    );
    let v = leer_json(&out.join("orden.json"));
    validar_con("contracts/core/status.schema.json", &v);
    assert_eq!(
        (leer("command.rc").as_str(), v["status"].as_str()),
        ("75", Some("no_space")),
        "{v}"
    );
    assert!(v["message"].as_str().unwrap().contains("is full"), "{v}");
}
