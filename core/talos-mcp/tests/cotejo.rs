//! Lo de `talos/tests/cotejo.rs` por MCP (D-140): el mismo cotejo, con lo que esta cara tiene de suyo. El recibo llega en
//! corto y se copia de la carpeta de estado (D-098), y un trabajo de fuera de las raíces no existe (D-038).

mod comun;

use std::path::Path;

use comun::*;
use serde_json::{json, Value};

fn banco(nombre: &str) -> Banco {
    let ejecutor = json!({ "version": "0.1.0", "max_memory_mb": 200, "max_time_s": 60,
        "argv": ["python3", raiz_repo().join("core/pruebas/sintetico.py").canonicalize().unwrap()] });
    let mut b = Banco::con(
        nombre,
        json!({ "format": "talos-executors/1", "slots": 1,
                "commands": { "primera": ejecutor, "segunda": ejecutor, "tercera": ejecutor } }),
    );
    let ordenes = raiz_repo().join("core/pruebas/ordenes_recibos");
    b.env_extra = vec![(
        "TALOS_EXTRA_COMMANDS".into(),
        ordenes.canonicalize().unwrap().to_string_lossy().into(),
    )];
    b
}

/// Pide la orden y copia su recibo entero a `ruta`, como dice la habilidad: `cp "<recibo.ruta>" …`.
fn pedir_y_copiar(s: &mut ClienteMcp, base: &Path, orden: &str, args: Value, ruta: &str) -> Value {
    let r = s.llamar_hasta_recibo(orden, con_base(args, base), PLAZO);
    assert_eq!(r.json["format"], "talos-short-receipt/1", "{}", r.json);
    std::fs::copy(r.json["receipt"]["path"].as_str().unwrap(), base.join(ruta)).unwrap();
    r.json
}

fn con_base(mut args: Value, base: &Path) -> Value {
    args["base_folder"] = json!(base);
    args
}

fn rechaza(b: &Banco, s: &mut ClienteMcp, orden: &str, args: Value, codigo: &str, dice: &str) {
    let antes = b.trabajos();
    let r = s.llamar(orden, con_base(args, &b.base()), PLAZO);
    assert!(r.es_error, "{}", r.json);
    assert_eq!(r.json["code"], codigo, "{}", r.json);
    let mensaje = r.json["message"].as_str().unwrap();
    assert!(mensaje.contains(dice), "falta «{dice}» en: {mensaje}");
    assert_eq!(b.trabajos(), antes, "dejó un trabajo");
}

#[test]
fn por_mcp_un_recibo_retocado_o_en_corto_no_entra_y_el_copiado_si() {
    let b = banco("cross_check");
    let base = b.base();
    let mut s = b.servidor();
    let corto = pedir_y_copiar(&mut s, &base, "primera", json!({}), "r.json");
    let mut v = leer_json(&base.join("r.json"));
    v["data"]["parameters"]["etiqueta"] = json!("b");
    std::fs::write(base.join("forjado.json"), v.to_string()).unwrap();
    std::fs::write(base.join("corto.json"), corto.to_string()).unwrap();
    let con = |r: &str| json!({ "receipt": r });
    let no = "edited_receipt";
    rechaza(
        &b,
        &mut s,
        "segunda",
        con("forjado.json"),
        no,
        "Repeat `primera`",
    );
    rechaza(
        &b,
        &mut s,
        "segunda",
        con("corto.json"),
        no,
        "short receipt",
    );
    pedir_y_copiar(&mut s, &base, "segunda", con("r.json"), "s.json");
    pedir_y_copiar(
        &mut s,
        &base,
        "tercera",
        json!({ "receipts": ["s.json"] }),
        "t.json",
    );
}

/// D-038: por esta cara no se dice nada de un trabajo de otra carpeta, tampoco que su recibo esté retocado. El que es igual
/// entra: lo publicó el núcleo, y quien lo trae ya sabe lo que dice.
#[test]
fn por_mcp_de_un_trabajo_de_fuera_de_las_raices_no_se_dice_que_este_retocado() {
    let b = banco("cotejo_fuera");
    let fuera = b.dir.join("fuera");
    std::fs::create_dir_all(&fuera).unwrap();
    std::fs::write(fuera.join("args.json"), "{}").unwrap();
    let (salida, recibo) = b.talos(&["primera", "args.json", "--until-done"], &fuera);
    assert_eq!(salida, 0, "{recibo}");
    let base = b.base();
    std::fs::write(base.join("bueno.json"), recibo.to_string()).unwrap();
    let mut v = recibo.clone();
    v["message"] = json!("Otro.");
    std::fs::write(base.join("forjado.json"), v.to_string()).unwrap();
    let mut s = b.servidor();
    let args = json!({ "receipt": "forjado.json" });
    let dice = "This does not mean it was tampered with";
    rechaza(
        &b,
        &mut s,
        "segunda",
        args.clone(),
        "receipt_without_job",
        dice,
    );
    // Su trabajo, dañado: tampoco se dice que esté ahí.
    let id = recibo["job_id"].as_str().unwrap();
    let de_su_trabajo = b.carpeta_trabajo(id).join("receipt.json");
    let guardado = std::fs::read(&de_su_trabajo).unwrap();
    std::fs::remove_file(&de_su_trabajo).unwrap();
    rechaza(&b, &mut s, "segunda", args, "receipt_without_job", dice);
    std::fs::write(&de_su_trabajo, guardado).unwrap();
    let args = json!({ "receipt": "bueno.json" });
    pedir_y_copiar(&mut s, &base, "segunda", args, "s.json");
}
