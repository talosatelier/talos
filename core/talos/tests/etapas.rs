//! `talos stages <proyecto>` (D-096): el estado de las cinco etapas de un proyecto, calculado con sus ficheros y sus
//! recibos. Proyecto sintético con la plantilla de verdad (`skill/template/`) y recibos con la forma de los
//! reales, publicados a mano en una carpeta de estado.

mod comun;

use std::collections::BTreeMap;
use std::path::{Path, PathBuf};

use comun::*;
use serde_json::{json, Value};

/// Un proyecto y su carpeta de estado, del `Banco` (que se borra solo).
struct Proyecto {
    b: Banco,
    carpeta: PathBuf,
    trabajos: std::cell::Cell<u32>,
}

fn version(orden: &str) -> String {
    leer_json(&raiz_repo().join(format!("contracts/commands/{orden}.json")))["version"]
        .as_str()
        .unwrap()
        .to_string()
}

fn copiar(de: &Path, a: &Path) {
    std::fs::create_dir_all(a).unwrap();
    for e in std::fs::read_dir(de).unwrap() {
        let e = e.unwrap();
        let destino = a.join(e.file_name());
        if e.file_type().unwrap().is_dir() {
            copiar(&e.path(), &destino);
        } else {
            std::fs::copy(e.path(), destino).unwrap();
        }
    }
}

/// Cada fichero de una carpeta (con subcarpetas) con su contenido y su fecha: para ver que no se ha tocado nada.
fn foto(dir: &Path) -> BTreeMap<PathBuf, (Vec<u8>, std::time::SystemTime)> {
    let mut f = BTreeMap::new();
    let mut pendientes = vec![dir.to_path_buf()];
    while let Some(d) = pendientes.pop() {
        for e in std::fs::read_dir(&d).unwrap() {
            let ruta = e.unwrap().path();
            let m = std::fs::metadata(&ruta).unwrap();
            if m.is_dir() {
                f.insert(ruta.clone(), (vec![], m.modified().unwrap()));
                pendientes.push(ruta);
            } else {
                f.insert(
                    ruta.clone(),
                    (std::fs::read(&ruta).unwrap(), m.modified().unwrap()),
                );
            }
        }
    }
    f
}

impl Proyecto {
    /// Sin `PROJECT.md`: la ficha, el 3MF, dos piezas y el conjunto. Sin recibos.
    fn sin_pagina(nombre: &str) -> Proyecto {
        let b = Banco::nuevo(nombre);
        let p = Proyecto {
            carpeta: b.dir.join("project"),
            b,
            trabajos: std::cell::Cell::new(0),
        };
        std::fs::create_dir_all(p.b.estado.join("jobs")).unwrap();
        p.escribir(
            "datasheets/servo.json",
            "{\"format\": \"talos-datasheet/1\"}\n",
        );
        p.escribir("project.3mf", "3mf de prueba");
        p.escribir("parts/muslo.step", "ISO-10303-21; muslo\n");
        p.escribir("parts/tibia.step", "ISO-10303-21; tibia\n");
        p.conjunto("assembly", &["muslo", "tibia"]);
        p
    }

    /// Con la plantilla copiada y el encargo relleno.
    fn con_pagina(nombre: &str) -> Proyecto {
        let p = Proyecto::sin_pagina(nombre);
        copiar(&raiz_repo().join("skill/template"), &p.carpeta);
        let texto = p.leer("PROJECT.md").replace(
            "datasheets/<fill in: datasheet>.json",
            "datasheets/servo.json",
        );
        let (encargo, resto) = texto.split_once("\n## Sign-offs\n").unwrap();
        let mut relleno = String::new();
        let mut queda = encargo;
        while let Some((antes, despues)) = queda.split_once("<fill in: ") {
            relleno += antes;
            let (_, sigue) = despues.split_once('>').unwrap();
            relleno += "datum";
            queda = sigue;
        }
        relleno += queda;
        p.escribir("PROJECT.md", &format!("{relleno}\n## Sign-offs\n{resto}"));
        p
    }

    fn escribir(&self, rel: &str, texto: &str) {
        let r = self.carpeta.join(rel);
        std::fs::create_dir_all(r.parent().unwrap()).unwrap();
        std::fs::write(r, texto).unwrap();
    }

    fn leer(&self, rel: &str) -> String {
        std::fs::read_to_string(self.carpeta.join(rel)).unwrap()
    }

    fn cambiar(&self, rel: &str, de: &str, a: &str) {
        let t = self.leer(rel);
        assert!(t.contains(de), "{rel} does not have {de:?}");
        self.escribir(rel, &t.replacen(de, a, 1));
    }

    fn conjunto(&self, id: &str, piezas: &[&str]) {
        let piezas: Vec<Value> = piezas
            .iter()
            .map(|p| json!({ "id": p, "solid": format!("parts/{p}.step"), "placement": { "position_mm": [0, 0, 0] } }))
            .collect();
        let c = json!({
            "format": "talos-assembly/1", "name": id, "parts": piezas, "joints": [], "connections": [], "assembly_steps": [],
            "components": [{ "id": "servo", "datasheet": "datasheets/servo.json", "placement": { "position_mm": [0, 0, 0] } }]
        });
        self.escribir(
            &format!("{id}.json"),
            &serde_json::to_string_pretty(&c).unwrap(),
        );
    }

    fn entrada(&self, papel: &str, rel: &str) -> Value {
        let b = std::fs::read(self.carpeta.join(rel)).unwrap();
        json!({ "role": papel, "path": rel, "sha256": talos_contrato::sha256_hex(&b), "bytes": b.len() })
    }

    /// Un recibo con la forma de los reales, en `receipts/<name>` y, igual, publicado en la carpeta de estado.
    fn recibo(&self, nombre: &str, orden: &str, veredicto: &str, entradas: Vec<Value>) {
        self.recibo_con(nombre, orden, veredicto, entradas, |_| {});
    }

    fn recibo_con(
        &self,
        nombre: &str,
        orden: &str,
        veredicto: &str,
        entradas: Vec<Value>,
        toque: impl Fn(&mut Value),
    ) {
        let n = self.trabajos.get() + 1;
        self.trabajos.set(n);
        let id = format!("{n:064x}");
        let mut r = json!({
            "format": "talos-receipt/1", "command": orden, "command_version": version(orden), "job_id": id,
            "verdict": veredicto, "code": format!("{orden}_{veredicto}"), "complete": true,
            "message": format!("Recibo de prueba de {orden}."),
            "scope": { "measured_on": "esta prueba", "does_not_cover": ["nada de esto es real"] },
            "context": { "base_folder": self.carpeta, "detail_path": self.b.carpeta_trabajo(&id),
                          "generated_at": format!("2026-12-19T10:{:02}:{:02}.000+01:00", n / 60, n % 60),
                          "seconds": 1.0, "seconds_queued": 0.0 },
            "data": {}, "inputs": entradas, "thresholds": {},
            "tools": [{ "name": "talos_trabajadores", "version": "0.1.0" }]
        });
        if matches!(veredicto, "not_evaluable" | "rejected") {
            r["what_would_work"] = json!("otra cosa");
        }
        toque(&mut r);
        validar_recibo(&r);
        let texto = serde_json::to_string_pretty(&r).unwrap() + "\n";
        self.escribir(&format!("receipts/{nombre}"), &texto);
        let t = self.b.carpeta_trabajo(&id);
        std::fs::create_dir_all(&t).unwrap();
        std::fs::write(t.join("receipt.json"), texto).unwrap();
    }

    fn recibos_de_pieza(&self, pieza: &str) {
        self.recibos_del_solido(pieza, &format!("parts/{pieza}.step"));
    }

    fn recibos_del_solido(&self, pieza: &str, solido: &str) {
        self.recibo(
            &format!("{pieza}.prints.json"),
            "prints",
            "to_review",
            vec![
                self.entrada("part", solido),
                self.entrada("project", "project.3mf"),
            ],
        );
        self.recibo(
            &format!("{pieza}.measure.json"),
            "measure",
            "passes",
            vec![
                self.entrada("solid", solido),
                self.entrada("print_receipt", &format!("receipts/{pieza}.prints.json")),
            ],
        );
    }

    /// El conjunto, los sólidos que nombra y la ficha.
    fn entradas_del_conjunto(&self, id: &str) -> Vec<Value> {
        let rel = format!("{id}.json");
        let c: Value = serde_json::from_str(&self.leer(&rel)).unwrap();
        let mut entradas = vec![self.entrada("assembly", &rel)];
        for p in c["parts"].as_array().unwrap() {
            entradas.push(self.entrada("solid", p["solid"].as_str().unwrap()));
        }
        entradas.push(self.entrada("datasheet", "datasheets/servo.json"));
        entradas
    }

    fn recibos_del_conjunto(&self, id: &str) {
        self.recibo(
            &format!("{id}.fits.json"),
            "fits",
            "to_review",
            self.entradas_del_conjunto(id),
        );
        self.simula(id, "el peso");
        self.aguanta(id);
    }

    /// Más los recibos de la etapa 3 que se le pasan a `simula` (`measure_receipt`) y a `aguanta` (y `print_receipt`), si están.
    fn con_las_piezas(&self, mut entradas: Vec<Value>, papeles: &[&str]) -> Vec<Value> {
        for papel in papeles {
            let orden = if *papel == "measure_receipt" {
                "measure"
            } else {
                "prints"
            };
            for pieza in ["muslo", "tibia"] {
                let rel = format!("receipts/{pieza}.{orden}.json");
                if self.carpeta.join(&rel).is_file() {
                    entradas.push(self.entrada(papel, &rel));
                }
            }
        }
        entradas
    }

    /// El recibo de `simula` de un conjunto y el fichero de cargas que deja, ya copiado a la carpeta del proyecto.
    fn simula(&self, id: &str, cargas: &str) {
        let rel = format!("loads/{id}.json");
        self.escribir(
            &rel,
            &json!({ "format": "talos-loads/1", "assembly": id, "cases": [cargas] }).to_string(),
        );
        let sha = self.entrada("loads", &rel)["sha256"].clone();
        self.recibo_con(
            &format!("{id}.simulate.json"),
            "simulate",
            "to_review",
            self.con_las_piezas(self.entradas_del_conjunto(id), &["measure_receipt"]),
            |r| r["data"] = json!({ "loads": { "path": "output/loads.json", "sha256": sha } }),
        );
    }

    /// El recibo de `aguanta` de un conjunto con el fichero de cargas y el recibo de `simula` que hay en la carpeta.
    fn aguanta(&self, id: &str) {
        self.aguanta_con(id, &format!("receipts/{id}.simulate.json"));
    }

    fn aguanta_con(&self, id: &str, simulacion: &str) {
        let mut entradas = self.con_las_piezas(
            self.entradas_del_conjunto(id),
            &["measure_receipt", "print_receipt"],
        );
        entradas.push(self.entrada("loads", &format!("loads/{id}.json")));
        entradas.push(self.entrada("simulate_receipt", simulacion));
        self.recibo(&format!("{id}.holds.json"), "holds", "to_review", entradas);
    }

    fn con_todos_los_recibos(&self) {
        self.recibos_de_pieza("muslo");
        self.recibos_de_pieza("tibia");
        self.recibos_del_conjunto("assembly");
    }

    /// Con las cinco etapas hechas.
    fn acabado(nombre: &str) -> Proyecto {
        let p = Proyecto::con_pagina(nombre);
        p.con_todos_los_recibos();
        p.escribir("REPORT.md", "# Report\n");
        for n in [1, 2, 5] {
            p.dar_vale(n);
        }
        assert_eq!(hechas(&p.etapas()), [1, 2, 3, 4, 5]);
        p
    }

    /// Lo que contesta `talos stages`, comprobado contra su esquema.
    fn etapas(&self) -> Value {
        let s = self.b.talos(&["stages", self.carpeta.to_str().unwrap()]);
        assert_eq!(s.codigo, 0, "{}", s.json);
        s.json
    }

    /// Hace lo que haría la persona: pega en «Sign-offs» la línea que da `talos stages`, con su nombre y la fecha.
    fn dar_vale(&self, numero: i64) {
        let v = self.etapas();
        let linea = etapa(&v, numero)["line_to_add"]
            .as_str()
            .unwrap_or_else(|| panic!("no line to write down: {v:#}"))
            .replace("<who>", "Ale")
            .replace("<YYYY-MM-DD>", "2026-12-19");
        let t = self.leer("PROJECT.md");
        let nuevas: Vec<String> = t
            .lines()
            .map(|l| match l.starts_with(&format!("- {numero} ")) {
                true => linea.clone(),
                false => l.to_string(),
            })
            .collect();
        self.escribir("PROJECT.md", &(nuevas.join("\n") + "\n"));
    }
}

fn etapa(v: &Value, numero: i64) -> &Value {
    v["stages"]
        .as_array()
        .unwrap()
        .iter()
        .find(|e| e["number"] == numero)
        .unwrap_or_else(|| panic!("without stage {numero}: {v:#}"))
}

/// Los números de las etapas hechas.
fn hechas(v: &Value) -> Vec<i64> {
    v["stages"]
        .as_array()
        .unwrap()
        .iter()
        .filter(|e| e["status"] == "done")
        .map(|e| e["number"].as_i64().unwrap())
        .collect()
}

fn motivos(v: &Value, numero: i64) -> Vec<String> {
    etapa(v, numero)["reasons"]
        .as_array()
        .unwrap()
        .iter()
        .map(|m| m["code"].as_str().unwrap().to_string())
        .collect()
}

/// (orden sobre → código del motivo) de las comprobaciones sin hacer de una etapa de recibos.
fn pendientes(v: &Value, numero: i64) -> BTreeMap<String, String> {
    etapa(v, numero)["checks"]
        .as_array()
        .unwrap()
        .iter()
        .filter(|c| c["done"] == false)
        .map(|c| {
            (
                format!(
                    "{} {}",
                    c["command"].as_str().unwrap(),
                    c["target"].as_str().unwrap()
                ),
                c["reason"]["code"].as_str().unwrap().to_string(),
            )
        })
        .collect()
}

fn toca(v: &Value) -> (i64, &str) {
    (
        v["next"]["stage"].as_i64().unwrap_or(0),
        v["next"]["who"].as_str().unwrap_or("nadie"),
    )
}

#[test]
fn un_proyecto_entero_se_cierra_etapa_a_etapa_y_solo_con_vales_y_recibos() {
    let p = Proyecto::con_pagina("etapas-entero");
    let v = p.etapas();
    assert_eq!(hechas(&v), Vec::<i64>::new(), "{v:#}");
    assert_eq!(motivos(&v, 1), ["no_sign_off"]);
    assert_eq!(toca(&v), (1, "person"));
    p.dar_vale(1);
    let v = p.etapas();
    assert_eq!((hechas(&v), toca(&v)), (vec![1], (2, "person")), "{v:#}");
    assert_eq!(etapa(&v, 1)["sign_off"]["who"], "Ale");
    p.dar_vale(2);
    let v = p.etapas();
    assert_eq!((hechas(&v), toca(&v)), (vec![1, 2], (3, "agent")), "{v:#}");
    assert_eq!(pendientes(&v, 3).len(), 4);
    assert!(
        pendientes(&v, 3).values().all(|m| m == "no_receipt"),
        "{v:#}"
    );
    p.recibos_de_pieza("muslo");
    p.recibos_de_pieza("tibia");
    let v = p.etapas();
    assert_eq!(
        (hechas(&v), toca(&v)),
        (vec![1, 2, 3], (4, "agent")),
        "{v:#}"
    );
    p.recibos_del_conjunto("assembly");
    let v = p.etapas();
    assert_eq!(
        (hechas(&v), toca(&v)),
        (vec![1, 2, 3, 4], (5, "agent")),
        "{v:#}"
    );
    assert_eq!(motivos(&v, 5), ["no_report", "no_sign_off"]);
    p.escribir("REPORT.md", "# Report\n");
    assert_eq!(toca(&p.etapas()), (5, "person"));
    p.dar_vale(5);
    let v = p.etapas();
    assert_eq!(hechas(&v), [1, 2, 3, 4, 5], "{v:#}");
    assert_eq!(v["next"], Value::Null);
    assert_eq!(v["warnings"], json!([]), "{v:#}");
    // Lo que no puede saber lo dice siempre, también con todo hecho.
    assert!(
        v["not_checked"][0]
            .as_str()
            .unwrap()
            .contains("cannot tell"),
        "{v:#}"
    );
}

#[test]
fn cambiar_un_fichero_devuelve_a_pendiente_lo_que_depende_de_el_y_solo_eso() {
    let p = Proyecto::con_pagina("etapas-cambios");
    p.dar_vale(1);
    p.dar_vale(2);
    p.con_todos_los_recibos();
    p.escribir("REPORT.md", "# Report\n");
    p.dar_vale(5);
    assert_eq!(hechas(&p.etapas()), [1, 2, 3, 4, 5]);
    // (fichero, qué cambia, etapas que siguen hechas, la que toca)
    let casos: [(&str, &str, &str, Vec<i64>, i64); 8] = [
        ("parts/muslo.step", "muslo", "muslo v2", vec![1], 3),
        (
            "datasheets/servo.json",
            "talos-datasheet/1",
            "talos-datasheet/1 ",
            vec![2, 3],
            1,
        ),
        // `aguanta` usó ese laminado: tampoco sigue hecha la 4.
        ("project.3mf", "3mf", "otro 3mf", vec![2], 1),
        (
            "assembly.json",
            "\"name\": \"assembly\"",
            "\"name\": \"otro\"",
            vec![1, 2, 3],
            4,
        ),
        (
            "PROJECT.md",
            "## Goal\n",
            "## Goal\nAlso, ",
            vec![2, 3, 4],
            1,
        ),
        ("PROJECT.md", "nothing yet", "v1", vec![1, 2, 3, 4, 5], 0),
        (
            "REPORT.md",
            "Report",
            "Report, the last one",
            vec![1, 2, 3, 4],
            5,
        ),
        (
            "receipts/tibia.measure.json",
            "\"complete\": true",
            "\"complete\":  true",
            vec![1, 2, 3],
            4,
        ),
    ];
    for (ruta, de, a, siguen, le_toca) in casos {
        let antes = p.leer(ruta);
        p.cambiar(ruta, de, a);
        let v = p.etapas();
        assert_eq!(
            (hechas(&v), toca(&v).0),
            (siguen, le_toca),
            "on changing {ruta} ({de} → {a}): {v:#}"
        );
        p.escribir(ruta, &antes);
        assert_eq!(
            hechas(&p.etapas()),
            [1, 2, 3, 4, 5],
            "on putting {ruta} back"
        );
    }
    // Al cambiar un sólido, el vale de la forma caduca, pero no frena las etapas de recibos: se pide otra vez al final.
    p.cambiar("parts/muslo.step", "muslo", "muslo v2");
    let v = p.etapas();
    assert_eq!(motivos(&v, 2), ["sign_off_of_another_version"]);
    assert_eq!(
        pendientes(&v, 3),
        BTreeMap::from([
            ("measure parts/muslo.step".into(), "out_of_date".into()),
            ("prints parts/muslo.step".into(), "out_of_date".into()),
        ])
    );
    p.recibos_de_pieza("muslo");
    p.recibos_del_conjunto("assembly");
    let v = p.etapas();
    assert_eq!((hechas(&v), toca(&v)), (vec![1, 3, 4], (2, "person")));
}

#[test]
fn un_recibo_que_no_vale_no_cierra_su_comprobacion() {
    let p = Proyecto::con_pagina("etapas-recibos");
    let solido = || vec![p.entrada("solid", "parts/muslo.step")];
    let clave = "measure parts/muslo.step";
    let mira = |que: &str| {
        let v = p.etapas();
        assert_eq!(
            pendientes(&v, 3).get(clave).map(String::as_str),
            Some(que),
            "{v:#}"
        );
        let c = etapa(&v, 3)["checks"]
            .as_array()
            .unwrap()
            .iter()
            .find(|c| c["command"] == "measure" && c["target"] == "parts/muslo.step")
            .unwrap()
            .clone();
        assert_eq!(c["receipt"], "receipts/muslo.measure.json", "{c}");
        c
    };
    for veredicto in ["fails", "not_evaluable", "rejected"] {
        p.recibo("muslo.measure.json", "measure", veredicto, solido());
        let c = mira(veredicto);
        assert_eq!(c["verdict"], veredicto);
        let texto = c["reason"]["text"].as_str().unwrap();
        assert!(texto.contains("Recibo de prueba de measure."), "{texto}");
        std::fs::remove_file(p.carpeta.join("receipts/muslo.measure.json")).unwrap();
    }
    // De otra versión de la orden.
    p.recibo_con("muslo.measure.json", "measure", "passes", solido(), |r| {
        r["command_version"] = json!("0.0.1")
    });
    mira("older_version");
    // Un «pasa» tocado a mano en la carpeta del proyecto: no es el que publicó la orden.
    p.recibo("muslo.measure.json", "measure", "fails", solido());
    p.cambiar("receipts/muslo.measure.json", "\"fails\"", "\"passes\"");
    mira("not_checked");
    // Uno inventado, de un trabajo que no está en la carpeta de estado.
    p.recibo("muslo.measure.json", "measure", "passes", solido());
    let id = serde_json::from_str::<Value>(&p.leer("receipts/muslo.measure.json")).unwrap()
        ["job_id"]
        .as_str()
        .unwrap()
        .to_string();
    assert!(!pendientes(&p.etapas(), 3).contains_key(clave));
    std::fs::remove_dir_all(p.b.carpeta_trabajo(&id)).unwrap();
    mira("not_checked");
    // Sin ninguna entrada no se puede decir que esté al día: ni siquiera se casa con la pieza.
    p.recibo("muslo.measure.json", "measure", "passes", vec![]);
    assert_eq!(pendientes(&p.etapas(), 3)[clave], "no_receipt");
}

#[test]
fn un_a_mirar_a_medias_o_una_medida_sin_masa_no_cierran_su_comprobacion() {
    let p = Proyecto::con_pagina("etapas-a-medias");
    p.recibos_de_pieza("muslo");
    p.recibos_de_pieza("tibia");
    assert_eq!(hechas(&p.etapas()), [3]);
    let pieza = || {
        vec![
            p.entrada("part", "parts/muslo.step"),
            p.entrada("project", "project.3mf"),
        ]
    };
    // «a mirar» de una entrada que no se miró entera.
    p.recibo_con("muslo.prints.json", "prints", "to_review", pieza(), |r| {
        r["complete"] = json!(false)
    });
    let v = p.etapas();
    assert_eq!(hechas(&v), Vec::<i64>::new(), "{v:#}");
    assert_eq!(pendientes(&v, 3)["prints parts/muslo.step"], "incomplete");
    p.recibos_de_pieza("muslo");
    assert_eq!(hechas(&p.etapas()), [3]);
    // `measure` sin el laminado: geometría sin masa, que es lo que la etapa tiene que dar.
    p.recibo_con(
        "muslo.measure.json",
        "measure",
        "to_review",
        vec![p.entrada("solid", "parts/muslo.step")],
        |r| r["code"] = json!("measured_without_mass"),
    );
    let v = p.etapas();
    assert_eq!(
        pendientes(&v, 3),
        BTreeMap::from([("measure parts/muslo.step".into(), "no_mass".into())]),
        "{v:#}"
    );
}

#[test]
fn dos_resultados_al_dia_que_no_dicen_lo_mismo_no_cierran_y_se_nombran_los_dos() {
    let p = Proyecto::con_pagina("etapas-dos");
    p.recibos_de_pieza("muslo");
    p.recibos_de_pieza("tibia");
    assert_eq!(pendientes(&p.etapas(), 3).len(), 0);
    p.recibo(
        "historial/muslo.prints.json",
        "prints",
        "fails",
        vec![p.entrada("part", "parts/muslo.step")],
    );
    let v = p.etapas();
    assert_eq!(
        pendientes(&v, 3),
        BTreeMap::from([("prints parts/muslo.step".into(), "do_not_match".into())])
    );
    let texto = v.to_string();
    assert!(
        texto.contains("receipts/historial/muslo.prints.json: fails")
            && texto.contains("receipts/muslo.prints.json: to_review"),
        "{v:#}"
    );
}

#[test]
fn aguanta_con_las_cargas_de_otra_simula_no_cierra_la_4() {
    let p = Proyecto::acabado("etapas-cargas");
    let clave = "holds assembly.json";
    let mira = |que: &str, caso: &str| {
        let v = p.etapas();
        assert_eq!(hechas(&v), [1, 2, 3], "{caso}: {v:#}");
        assert_eq!(
            pendientes(&v, 4),
            BTreeMap::from([(clave.to_string(), que.to_string())]),
            "{caso}: {v:#}"
        );
        let texto = v.to_string();
        assert!(
            texto.contains("receipts/assembly.simulate.json")
                && texto.contains("loads/assembly.json"),
            "{caso}: {v:#}"
        );
    };
    // Las cargas tocadas a mano y `aguanta` repetida con ellas: el recibo está publicado y al día, y no vale.
    p.cambiar("loads/assembly.json", "el peso", "la tercera parte");
    p.aguanta("assembly");
    mira("loads_of_another_simulation", "tocadas a mano");
    // Las de la `simula` que cuenta sí cierran.
    p.simula("assembly", "el peso");
    p.aguanta("assembly");
    assert_eq!(hechas(&p.etapas()), [1, 2, 3, 4]);
    // Otra `simula` (a otra tensión) guardada después, con las cargas de la de antes en `aguanta`.
    let de_antes = p.leer("loads/assembly.json");
    p.simula("assembly", "el peso a 5 V");
    p.escribir("loads/assembly.json", &de_antes);
    p.aguanta("assembly");
    mira("loads_of_another_simulation", "de otra simula");
    // Un recibo de simula que no dice qué cargas publicó: no se sabe, así que tampoco.
    p.recibo(
        "assembly.simulate.json",
        "simulate",
        "to_review",
        p.entradas_del_conjunto("assembly"),
    );
    p.aguanta("assembly");
    mira("loads_of_another_simulation", "sin decirlas");
}

/// `aguanta` apoyada en un recibo de `simula` que no cuenta, aunque las cargas sean las buenas (D-143).
#[test]
fn aguanta_hecha_con_un_recibo_de_simula_que_no_cuenta_no_cierra_la_4() {
    let p = Proyecto::acabado("etapas-simulacion");
    let falso = p
        .leer("receipts/assembly.simulate.json")
        .replace("Recibo de prueba", "Con margen de sobra");
    p.escribir("args/simulate.json", &falso);
    p.aguanta_con("assembly", "args/simulate.json");
    let v = p.etapas();
    assert_eq!(hechas(&v), [1, 2, 3], "{v:#}");
    assert_eq!(
        pendientes(&v, 4),
        BTreeMap::from([(
            "holds assembly.json".into(),
            "receipt_that_does_not_count".into()
        )]),
        "{v:#}"
    );
    assert!(v.to_string().contains("args/simulate.json"), "{v:#}");
    p.aguanta("assembly");
    assert_eq!(hechas(&p.etapas()), [1, 2, 3, 4]);
}

#[test]
fn una_orden_del_conjunto_hecha_con_un_recibo_que_no_cuenta_en_la_3_no_cierra_la_4() {
    let p = Proyecto::acabado("etapas-recibo-ajeno");
    // Un recibo de `aguanta` hecho con uno de laminado escrito a mano, de cuando las órdenes no lo cotejaban (D-065).
    let falso = p
        .leer("receipts/muslo.prints.json")
        .replace("Recibo de prueba", "Relleno al 100 %");
    p.escribir("args/muslo_macizo.json", &falso);
    let mut entradas = p.con_las_piezas(p.entradas_del_conjunto("assembly"), &["measure_receipt"]);
    entradas.push(p.entrada("print_receipt", "args/muslo_macizo.json"));
    entradas.push(p.entrada("print_receipt", "receipts/tibia.prints.json"));
    entradas.push(p.entrada("loads", "loads/assembly.json"));
    entradas.push(p.entrada("simulate_receipt", "receipts/assembly.simulate.json"));
    p.recibo("assembly.holds.json", "holds", "to_review", entradas);
    let v = p.etapas();
    assert_eq!(hechas(&v), [1, 2, 3], "{v:#}");
    assert_eq!(
        pendientes(&v, 4),
        BTreeMap::from([(
            "holds assembly.json".into(),
            "receipt_that_does_not_count".into()
        )])
    );
    let texto = v.to_string();
    assert!(
        texto.contains("args/muslo_macizo.json") && !texto.contains("tibia.prints.json:"),
        "{v:#}"
    );
    p.aguanta("assembly");
    assert_eq!(hechas(&p.etapas()), [1, 2, 3, 4]);
    // Y en la etapa 3: la masa de `measure` sale de ese laminado.
    p.recibo(
        "muslo.measure.json",
        "measure",
        "passes",
        vec![
            p.entrada("solid", "parts/muslo.step"),
            p.entrada("print_receipt", "args/muslo_macizo.json"),
        ],
    );
    let v = p.etapas();
    assert_eq!(
        pendientes(&v, 3),
        BTreeMap::from([(
            "measure parts/muslo.step".into(),
            "receipt_that_does_not_count".into()
        )]),
        "{v:#}"
    );
}

#[test]
fn lo_que_talos_no_sabe_comprobar_se_dice_en_el_informe_y_no_lo_atasca() {
    for (caso, orden, veredicto, codigo, sin_comprobar) in [
        (
            "mesh",
            "simulate",
            "rejected",
            "unreadable_solid",
            vec!["simulate", "holds"],
        ),
        (
            "sin-juntas",
            "simulate",
            "rejected",
            "no_joints",
            vec!["simulate", "holds"],
        ),
        (
            "motor-de-malla",
            "fits",
            "not_evaluable",
            "mesh_not_evaluable",
            vec!["fits", "simulate", "holds"],
        ),
    ] {
        let p = Proyecto::con_pagina(&format!("etapas-imposible-{caso}"));
        let con_malla = caso != "sin-juntas";
        if con_malla {
            p.escribir("parts/tibia.stl", "solid tibia");
            p.cambiar("assembly.json", "parts/tibia.step", "parts/tibia.stl");
            std::fs::remove_file(p.carpeta.join("parts/tibia.step")).unwrap();
            p.recibos_del_solido("tibia", "parts/tibia.stl");
        } else {
            p.recibos_de_pieza("tibia");
        }
        p.recibos_de_pieza("muslo");
        p.dar_vale(1);
        p.dar_vale(2);
        let rechazo = |orden: &str, veredicto: &str, codigo: &str| {
            p.recibo_con(
                &format!("assembly.{orden}.json"),
                orden,
                veredicto,
                p.entradas_del_conjunto("assembly"),
                |r| r["code"] = json!(codigo),
            )
        };
        if orden == "fits" {
            rechazo("simulate", "rejected", "unreadable_solid");
        } else {
            // Sin `fits` no hay nada que contar todavía: eso sí se sabe comprobar.
            rechazo(orden, veredicto, codigo);
            let v = p.etapas();
            assert_eq!(toca(&v), (4, "agent"), "{caso}: {v:#}");
            assert_eq!(pendientes(&v, 4)["fits assembly.json"], "no_receipt");
            p.recibo(
                "assembly.fits.json",
                "fits",
                "to_review",
                p.entradas_del_conjunto("assembly"),
            );
        }
        rechazo(orden, veredicto, codigo);
        // La 4 no está hecha, y lo que toca es el informe.
        let v = p.etapas();
        assert_eq!(
            (hechas(&v), toca(&v)),
            (vec![1, 2, 3], (5, "agent")),
            "{caso}: {v:#}"
        );
        let esperadas: BTreeMap<String, String> = sin_comprobar
            .iter()
            .map(|o| (format!("{o} assembly.json"), "cannot_be_checked".into()))
            .collect();
        assert_eq!(pendientes(&v, 4), esperadas, "{caso}: {v:#}");
        // Un informe que lo calla no se puede aprobar.
        p.escribir("REPORT.md", "# Report\n\nTodo bien.\n");
        let v = p.etapas();
        assert_eq!(
            motivos(&v, 5),
            ["not_stated", "no_sign_off"],
            "{caso}: {v:#}"
        );
        assert!(etapa(&v, 5).get("line_to_add").is_none(), "{caso}");
        let lineas: Vec<String> = sin_comprobar
            .iter()
            .map(|o| format!("- Not checked: {o} on assembly.json"))
            .collect();
        for l in &lineas {
            assert!(textos(&v, 5).contains(l.as_str()), "{caso}: {v:#}");
        }
        p.escribir(
            "REPORT.md",
            &format!(
                "# Report\n\n{}: TALOS no puede.\n",
                lineas.join(": porque sí.\n")
            ),
        );
        assert_eq!(toca(&p.etapas()), (5, "person"), "{caso}");
        p.dar_vale(5);
        let v = p.etapas();
        assert_eq!(hechas(&v), [1, 2, 3, 5], "{caso}: {v:#}");
        assert_eq!(v["next"], Value::Null, "{caso}");
    }
    // El mismo rechazo con todo en STEP es un fichero roto: hay que arreglarlo.
    let p = Proyecto::acabado("etapas-imposible-no");
    p.recibo_con(
        "assembly.simulate.json",
        "simulate",
        "rejected",
        p.entradas_del_conjunto("assembly"),
        |r| r["code"] = json!("unreadable_solid"),
    );
    let v = p.etapas();
    assert_eq!(pendientes(&v, 4)["simulate assembly.json"], "rejected");
    assert_eq!(toca(&v), (4, "agent"), "{v:#}");
    assert_eq!(motivos(&v, 5)[0], "earlier_stages", "{v:#}");
}

#[test]
fn un_conjunto_que_no_cuenta_por_su_sitio_su_extension_o_su_formato_se_avisa() {
    let p = Proyecto::acabado("etapas-conjunto-callado");
    // Lo que no es un conjunto no se avisa: los argumentos de una orden, una ficha, unas cargas, otro JSON.
    p.escribir(
        "args/muslo.prints.json",
        "{\"parts\": [\"parts/muslo.step\"], \"project\": \"project.3mf\"}",
    );
    p.escribir("notas.json", "{\"parts\": 3, \"joints\": []}");
    p.escribir("cad/roto.json", "{");
    assert_eq!(p.etapas()["warnings"], json!([]));
    p.conjunto("de_pie", &["muslo", "tibia"]);
    let entero = p.leer("de_pie.json");
    std::fs::remove_file(p.carpeta.join("de_pie.json")).unwrap();
    let sin_formato = entero.replace("\"format\": \"talos-assembly/1\",", "");
    let otro = entero.replace("talos-assembly/1", "talos-assembly/2");
    assert!(sin_formato != entero && otro != entero);
    for (rel, texto, dice) in [
        ("assemblies/de_pie.json", &entero, "project root"),
        ("assemblies/2026/v2/de_pie.json", &entero, "project root"),
        ("de_pie.JSON", &entero, ".json"),
        ("de_pie.json", &sin_formato, "talos-assembly/1"),
        ("de_pie.json", &otro, "talos-assembly/2"),
    ] {
        p.escribir(rel, texto);
        let v = p.etapas();
        let avisos = v["warnings"].as_array().unwrap();
        assert_eq!(avisos.len(), 1, "{rel}: {v:#}");
        assert_eq!(avisos[0]["code"], "assembly_that_does_not_count", "{rel}");
        let t = avisos[0]["text"].as_str().unwrap();
        assert!(t.contains(rel) && t.contains(dice), "{rel}: {t}");
        // Se avisa y nada más: puede ser uno viejo guardado a propósito.
        assert_eq!(hechas(&v), [1, 2, 3, 4, 5], "{rel}");
        std::fs::remove_file(p.carpeta.join(rel)).unwrap();
    }
    // Muchos guardados son un aviso, no uno por fichero.
    for i in 0..30 {
        p.escribir(&format!("viejos/c{i:02}.json"), &entero);
    }
    let v = p.etapas();
    assert_eq!(v["warnings"].as_array().unwrap().len(), 1, "{v:#}");
    let t = v["warnings"][0]["text"].as_str().unwrap();
    assert!(t.contains("and 20 more") && t.len() < 600, "{t}");
}

#[test]
fn cada_conjunto_lleva_sus_tres_recibos_y_una_pieza_nueva_abre_la_etapa_3() {
    let p = Proyecto::con_pagina("etapas-conjuntos");
    p.con_todos_los_recibos();
    let v = p.etapas();
    assert_eq!(hechas(&v), [3, 4]);
    p.conjunto("de_pie", &["muslo", "tibia"]);
    let v = p.etapas();
    assert_eq!(hechas(&v), [3], "{v:#}");
    assert_eq!(
        pendientes(&v, 4).into_keys().collect::<Vec<_>>(),
        [
            "fits de_pie.json",
            "holds de_pie.json",
            "simulate de_pie.json"
        ]
    );
    p.recibos_del_conjunto("de_pie");
    assert_eq!(hechas(&p.etapas()), [3, 4]);
    // Un sólido que ningún conjunto usa no se cuenta, pero se dice.
    p.escribir("parts/suelta.step", "ISO-10303-21; suelta\n");
    let v = p.etapas();
    assert_eq!(hechas(&v), [3, 4]);
    assert_eq!(v["warnings"][0]["code"], "loose_part", "{v:#}");
    // Sin conjunto todavía, las piezas son las de parts/.
    for c in ["assembly.json", "de_pie.json"] {
        std::fs::remove_file(p.carpeta.join(c)).unwrap();
    }
    let v = p.etapas();
    assert_eq!(hechas(&v), Vec::<i64>::new());
    assert_eq!(
        pendientes(&v, 3).into_keys().collect::<Vec<_>>(),
        ["measure parts/suelta.step", "prints parts/suelta.step"]
    );
    assert_eq!(motivos(&v, 4), ["no_assembly"]);
}

#[test]
fn un_conjunto_que_no_se_lee_o_con_un_nombre_que_no_vale_frena_la_4_y_la_5() {
    let p = Proyecto::acabado("etapas-conjunto-roto");
    p.conjunto("conjunto_pie", &["muslo", "tibia"]);
    let sin_recibos = p.etapas();
    assert_eq!(
        (hechas(&sin_recibos), toca(&sin_recibos).0),
        (vec![1, 2, 3], 4)
    );
    let entero = p.leer("conjunto_pie.json");
    std::fs::remove_file(p.carpeta.join("conjunto_pie.json")).unwrap();
    assert_eq!(hechas(&p.etapas()), [1, 2, 3, 4, 5]);
    // Romperlo, o llamarlo de una forma que TALOS no lee, no lo quita de en medio.
    let cortado = entero.trim_end().strip_suffix('}').unwrap();
    for (nombre, texto) in [
        ("conjunto_pie.json", cortado),
        ("conjunto.pie.json", entero.as_str()),
        ("conjunto pie.json", entero.as_str()),
    ] {
        p.escribir(nombre, texto);
        let v = p.etapas();
        assert_eq!(
            (hechas(&v), toca(&v)),
            (vec![1, 2, 3], (4, "agent")),
            "{nombre}: {v:#}"
        );
        assert_eq!(motivos(&v, 4), ["assembly_not_read"], "{nombre}");
        assert!(
            etapa(&v, 4)["reasons"][0]["text"]
                .as_str()
                .unwrap()
                .contains(nombre),
            "{v:#}"
        );
        assert_eq!(motivos(&v, 5), ["earlier_stages"], "{nombre}");
        std::fs::remove_file(p.carpeta.join(nombre)).unwrap();
    }
    // Una pieza que ningún otro conjunto nombra puede ser suya: no se da por suelta.
    p.escribir("parts/pie.step", "ISO-10303-21; pie\n");
    p.escribir("conjunto_pie.json", cortado);
    let v = p.etapas();
    assert_eq!(hechas(&v), [1], "{v:#}");
    assert_eq!(motivos(&v, 3), ["assembly_not_read"], "{v:#}");
    // Los ocultos (la copia de un editor, un «._» de macOS) no son de nadie: se dicen y no frenan.
    std::fs::remove_file(p.carpeta.join("conjunto_pie.json")).unwrap();
    std::fs::remove_file(p.carpeta.join("parts/pie.step")).unwrap();
    p.escribir("._conjunto.json", "\u{0}basura");
    let v = p.etapas();
    assert_eq!(hechas(&v), [1, 2, 3, 4, 5], "{v:#}");
    assert_eq!(v["warnings"][0]["code"], "unreadable_json", "{v:#}");
}

#[test]
fn un_proyecto_sin_pagina_dice_lo_que_hay_en_los_recibos_y_no_pide_vales() {
    let p = Proyecto::sin_pagina("etapas-sin-pagina");
    let v = p.etapas();
    assert_eq!(v["page"], Value::Null);
    assert_eq!(toca(&v), (3, "agent"));
    for n in [1, 2, 5] {
        assert_eq!(motivos(&v, n), ["no_page"], "{v:#}");
        assert!(etapa(&v, n).get("line_to_add").is_none());
    }
    p.con_todos_los_recibos();
    let v = p.etapas();
    assert_eq!((hechas(&v), &v["next"]), (vec![3, 4], &Value::Null));
}

#[test]
fn una_plantilla_sin_rellenar_o_un_vale_mal_escrito_no_cierran_nada() {
    let p = Proyecto::sin_pagina("etapas-plantilla");
    copiar(&raiz_repo().join("skill/template"), &p.carpeta);
    let v = p.etapas();
    assert_eq!(motivos(&v, 1), ["not_filled_in", "no_sign_off"], "{v:#}");
    assert_eq!(toca(&v), (1, "agent"));
    assert!(
        etapa(&v, 1).get("line_to_add").is_none(),
        "no approval is asked for on a half-written brief"
    );
    let p = Proyecto::con_pagina("etapas-vales");
    let huella = etapa(&p.etapas(), 1)["fingerprint"]
        .as_str()
        .unwrap()
        .to_string();
    for (linea, motivo) in [
        ("- 1 Brief: vale", "unreadable_sign_off"),
        ("- 1 Brief: sign-off by Ale", "unreadable_sign_off"),
        (
            "- 1 Brief: sign-off by Ale, ayer, fingerprint HUELLA",
            "unreadable_sign_off",
        ),
        (
            "- 1 Brief: sign-off by , 2026-12-19, fingerprint HUELLA",
            "unreadable_sign_off",
        ),
        (
            "- 1 Brief: sign-off by Ale, 2026-12-19, fingerprint 000000000000",
            "sign_off_of_another_version",
        ),
        (
            "- 1 Brief: no sign-off\n- 1 Brief: sign-off by Ale, 2026-12-19, fingerprint HUELLA",
            "unreadable_sign_off",
        ),
        ("", "no_sign_off"),
    ] {
        let t = p.leer("PROJECT.md");
        p.cambiar(
            "PROJECT.md",
            "- 1 Brief: no sign-off",
            &linea.replace("HUELLA", &huella),
        );
        let v = p.etapas();
        assert_eq!(motivos(&v, 1), [motivo], "{linea:?}: {v:#}");
        p.escribir("PROJECT.md", &t);
    }
    // Las etapas de recibos no llevan vale: si alguien lo escribe, no cuenta y se dice.
    p.cambiar(
        "PROJECT.md",
        "- 5 Report: no sign-off",
        "- 3 Parts: sign-off by Ale, 2026-12-19, fingerprint 000000000000\n- 5 Report: no sign-off",
    );
    let v = p.etapas();
    assert_eq!(hechas(&v), Vec::<i64>::new());
    assert_eq!(v["warnings"][0]["code"], "extra_sign_off", "{v:#}");
}

#[test]
fn un_componente_o_un_laminado_que_no_estan_en_el_encargo_lo_reabren_o_se_dicen() {
    let p = Proyecto::con_pagina("etapas-fuera");
    p.dar_vale(1);
    p.con_todos_los_recibos();
    assert_eq!(hechas(&p.etapas()), [1, 3, 4]);
    // Otro servo, en otra carpeta, metido en el conjunto: el encargo ya no es el que aprobó la persona.
    p.escribir(
        "otras/servo_gordo.json",
        "{\"format\": \"talos-datasheet/1\"}\n",
    );
    p.cambiar(
        "assembly.json",
        "datasheets/servo.json",
        "otras/servo_gordo.json",
    );
    assert_eq!(motivos(&p.etapas(), 1), ["sign_off_of_another_version"]);
    p.cambiar(
        "assembly.json",
        "otras/servo_gordo.json",
        "datasheets/servo.json",
    );
    assert_eq!(hechas(&p.etapas()), [1, 3, 4]);
    // Un recibo de laminado hecho con otro 3MF cuenta, y se avisa.
    p.escribir("pruebas/otro.3mf", "otro material");
    p.recibo(
        "muslo.prints.json",
        "prints",
        "to_review",
        vec![
            p.entrada("part", "parts/muslo.step"),
            p.entrada("project", "pruebas/otro.3mf"),
        ],
    );
    let v = p.etapas();
    assert_eq!(v["warnings"][0]["code"], "slicing_outside_brief", "{v:#}");
}

/// El texto de los motivos de una etapa, junto.
fn textos(v: &Value, numero: i64) -> String {
    let m = etapa(v, numero)["reasons"].as_array().unwrap();
    m.iter()
        .map(|m| m["text"].as_str().unwrap())
        .collect::<Vec<_>>()
        .join("\n")
}

#[test]
fn el_vale_del_encargo_cubre_las_subcarpetas() {
    let p = Proyecto::acabado("etapas-subcarpetas");
    for rel in ["brief/photos/ref.png", "datasheets/medidas/servo.csv"] {
        p.escribir(rel, "la primera");
        let v = p.etapas();
        assert_eq!(
            motivos(&v, 1),
            ["sign_off_of_another_version"],
            "{rel}: {v:#}"
        );
        p.dar_vale(1);
        let v = p.etapas();
        assert!(hechas(&v).contains(&1), "{rel}: {v:#}");
        let cubre = etapa(&v, 1)["files"].as_array().unwrap();
        assert!(cubre.contains(&json!(rel)), "{v:#}");
        p.escribir(rel, "la segunda");
        assert_eq!(
            motivos(&p.etapas(), 1),
            ["sign_off_of_another_version"],
            "{rel}"
        );
        std::fs::remove_file(p.carpeta.join(rel)).unwrap();
        assert_eq!(
            motivos(&p.etapas(), 1),
            ["sign_off_of_another_version"],
            "{rel}"
        );
        p.dar_vale(1);
    }
    // Un enlace que queda dentro del proyecto se lee: cubre lo que hay detrás.
    p.escribir("cad/plano.svg", "v1");
    std::os::unix::fs::symlink("../cad/plano.svg", p.carpeta.join("brief/plano.svg")).unwrap();
    p.dar_vale(1);
    p.escribir("cad/plano.svg", "v2");
    assert_eq!(motivos(&p.etapas(), 1), ["sign_off_of_another_version"]);
}

#[test]
fn lo_que_no_se_puede_leer_del_encargo_se_dice_y_no_se_da_por_bueno() {
    use std::os::unix::fs::{symlink, PermissionsExt};
    let p = Proyecto::acabado("etapas-no-se-lee");
    p.escribir("brief/foto.png", "foto");
    p.dar_vale(1);
    p.dar_vale(5);
    assert_eq!(hechas(&p.etapas()), [1, 2, 3, 4, 5]);
    let fuera = p.b.dir.join("fuera.txt");
    std::fs::write(&fuera, "v1").unwrap();
    std::fs::create_dir_all(p.b.dir.join("carpeta_fuera")).unwrap();
    let c = |rel: &str| p.carpeta.join(rel);
    let mira = |nombre: &str| {
        let v = p.etapas();
        assert!(
            motivos(&v, 1).contains(&"unreadable".into()),
            "{nombre}: {v:#}"
        );
        assert!(textos(&v, 1).contains(nombre), "{nombre}: {v:#}");
        assert!(etapa(&v, 1).get("line_to_add").is_none(), "{nombre}: {v:#}");
        assert_eq!(toca(&v), (1, "agent"), "{nombre}");
        assert!(!hechas(&v).contains(&5), "{nombre}: {v:#}");
    };
    // Enlaces a fuera: a un fichero y a una carpeta.
    symlink(&fuera, c("brief/plano.txt")).unwrap();
    mira("brief/plano.txt");
    std::fs::remove_file(c("brief/plano.txt")).unwrap();
    symlink(p.b.dir.join("carpeta_fuera"), c("brief/mas")).unwrap();
    mira("brief/mas");
    std::fs::remove_file(c("brief/mas")).unwrap();
    // Algo que no es un fichero.
    let fifo = std::ffi::CString::new(c("brief/tubo").to_str().unwrap()).unwrap();
    // SAFETY: una ruta terminada en nulo, de una carpeta de esta prueba.
    assert_eq!(unsafe { libc::mkfifo(fifo.as_ptr(), 0o600) }, 0);
    mira("brief/tubo");
    std::fs::remove_file(c("brief/tubo")).unwrap();
    assert_eq!(hechas(&p.etapas()), [1, 2, 3, 4, 5]);
    // Sin permiso, un fichero y una carpeta (a root no le falta ninguno).
    // SAFETY: `geteuid` no toca nada.
    if unsafe { libc::geteuid() } != 0 {
        let permiso = |rel: &str, modo: u32| {
            std::fs::set_permissions(c(rel), std::fs::Permissions::from_mode(modo)).unwrap()
        };
        permiso("brief/foto.png", 0o000);
        mira("brief/foto.png");
        permiso("brief/foto.png", 0o644);
        std::fs::create_dir_all(c("brief/cerrada")).unwrap();
        permiso("brief/cerrada", 0o000);
        mira("brief/cerrada");
        permiso("brief/cerrada", 0o755);
    }
    assert_eq!(hechas(&p.etapas()), [1, 2, 3, 4, 5]);
    // El informe por un enlace a fuera está, pero no se lee: no es que falte.
    std::fs::rename(c("REPORT.md"), p.b.dir.join("REPORT.md")).unwrap();
    symlink(p.b.dir.join("REPORT.md"), c("REPORT.md")).unwrap();
    let v = p.etapas();
    assert_eq!(motivos(&v, 5)[0], "unreadable", "{v:#}");
    assert!(textos(&v, 5).contains("REPORT.md"), "{v:#}");
    std::fs::rename(p.b.dir.join("REPORT.md"), c("REPORT.md")).unwrap();
    // La carpeta entera por un enlace a fuera.
    std::fs::rename(c("brief"), p.b.dir.join("encargo_fuera")).unwrap();
    symlink(p.b.dir.join("encargo_fuera"), c("brief")).unwrap();
    mira("brief");
}

#[test]
fn no_se_pide_ni_se_acepta_un_vale_sobre_ficheros_que_faltan() {
    let p = Proyecto::acabado("etapas-faltan");
    for (rel, numero) in [
        ("datasheets/servo.json", 1),
        ("project.3mf", 1),
        ("parts/muslo.step", 2),
    ] {
        let antes = p.leer(rel);
        std::fs::remove_file(p.carpeta.join(rel)).unwrap();
        let v = p.etapas();
        assert!(
            motivos(&v, numero).contains(&"missing_file".into()),
            "{rel}: {v:#}"
        );
        assert!(textos(&v, numero).contains(rel), "{rel}: {v:#}");
        assert!(
            etapa(&v, numero).get("line_to_add").is_none(),
            "{rel}: {v:#}"
        );
        assert_eq!(toca(&v), (numero, "agent"), "{rel}");
        p.escribir(rel, &antes);
        assert_eq!(hechas(&p.etapas()), [1, 2, 3, 4, 5], "{rel}");
    }
    // Antes de que haya conjunto, los que nombra la página.
    std::fs::remove_file(p.carpeta.join("assembly.json")).unwrap();
    std::fs::remove_file(p.carpeta.join("datasheets/servo.json")).unwrap();
    let v = p.etapas();
    assert!(motivos(&v, 1).contains(&"missing_file".into()), "{v:#}");
    assert!(textos(&v, 1).contains("datasheets/servo.json"), "{v:#}");
    // Y sin ningún 3MF, aunque nadie lo nombre: no hay con qué laminar.
    std::fs::remove_file(p.carpeta.join("project.3mf")).unwrap();
    p.cambiar("PROJECT.md", "`project.3mf`", "el de siempre");
    p.escribir(
        "datasheets/servo.json",
        "{\"format\": \"talos-datasheet/1\"}\n",
    );
    let v = p.etapas();
    assert!(motivos(&v, 1).contains(&"no_3mf".into()), "{v:#}");
    // En otra carpeta también vale, si la página dice cuál es: lo cubre el vale.
    p.escribir("laminador/mio.3mf", "3mf");
    p.cambiar("PROJECT.md", "el de siempre", "`laminador/mio.3mf`");
    let v = p.etapas();
    assert_eq!(motivos(&v, 1), ["sign_off_of_another_version"], "{v:#}");
    let cubre = etapa(&v, 1)["files"].as_array().unwrap();
    assert!(cubre.contains(&json!("laminador/mio.3mf")), "{v:#}");
}

#[test]
fn lo_que_se_lee_del_encargo_tiene_un_tope_y_se_dice() {
    let p = Proyecto::acabado("etapas-tope");
    p.escribir("brief/a.txt", "goes_in");
    std::fs::File::create(p.carpeta.join("brief/video.mp4"))
        .unwrap()
        .set_len(3 << 30)
        .unwrap();
    let antes = std::time::Instant::now();
    let v = p.etapas();
    assert!(
        antes.elapsed() < std::time::Duration::from_secs(20),
        "{:?}",
        antes.elapsed()
    );
    assert_eq!(motivos(&v, 1)[0], "unreadable", "{v:#}");
    let t = textos(&v, 1);
    assert!(
        t.contains("brief/video.mp4") && t.contains("3072 MiB") && t.contains("256 MiB"),
        "{t}"
    );
    assert!(!t.contains("a.txt"), "{t}");
    std::fs::remove_file(p.carpeta.join("brief/video.mp4")).unwrap();
    assert_eq!(motivos(&p.etapas(), 1), ["sign_off_of_another_version"]);
    // Y en número de ficheros.
    for i in 0..1001 {
        p.escribir(&format!("brief/muchas/{i:04}.png"), "x");
    }
    let v = p.etapas();
    assert_eq!(motivos(&v, 1)[0], "unreadable", "{}", textos(&v, 1));
    assert!(textos(&v, 1).contains("1000 files"), "{}", textos(&v, 1));
}

#[test]
fn una_pagina_que_no_se_lee_no_es_un_proyecto_sin_pagina() {
    let p = Proyecto::con_pagina("etapas-pagina-mala");
    p.con_todos_los_recibos();
    let buena = p.leer("PROJECT.md");
    let ruta = p.carpeta.join("PROJECT.md");
    let mira = |dice: &str| {
        let v = p.etapas();
        assert_eq!(v["page"], "PROJECT.md", "{dice}");
        for n in [1, 2, 5] {
            assert_eq!(motivos(&v, n), ["page_not_read"], "{dice}: {v:#}");
        }
        assert!(textos(&v, 1).contains(dice), "{dice}: {}", textos(&v, 1));
        assert_eq!((hechas(&v), toca(&v)), (vec![3, 4], (1, "agent")), "{dice}");
    };
    // En Latin-1 («Ã±» en un byte).
    let latin1: Vec<u8> = buena
        .chars()
        .map(|c| u8::try_from(c as u32).unwrap_or(b'?'))
        .collect();
    std::fs::write(&ruta, latin1).unwrap();
    mira("UTF-8");
    std::fs::write(&ruta, buena.clone() + &"relleno ".repeat(140_000)).unwrap();
    mira("1 MiB");
    std::fs::rename(&ruta, p.b.dir.join("PROJECT.md")).unwrap();
    std::os::unix::fs::symlink(p.b.dir.join("PROJECT.md"), &ruta).unwrap();
    mira("link");
    std::fs::remove_file(&ruta).unwrap();
    std::fs::create_dir(&ruta).unwrap();
    mira("regular file");
}

#[test]
fn solo_lee_y_no_crea_la_carpeta_de_estado() {
    let p = Proyecto::con_pagina("etapas-solo-lee");
    p.con_todos_los_recibos();
    let antes = (foto(&p.carpeta), foto(&p.b.estado));
    p.etapas();
    assert_eq!((foto(&p.carpeta), foto(&p.b.estado)), antes);
    // Sin carpeta de estado, los recibos no se pueden contrastar: nada hecho, y no se crea.
    std::fs::remove_dir_all(&p.b.estado).unwrap();
    let v = p.etapas();
    assert_eq!(v["state_folder"], Value::Null);
    assert_eq!(hechas(&v), Vec::<i64>::new());
    assert!(
        pendientes(&v, 4).values().all(|m| m == "not_checked"),
        "{v:#}"
    );
    assert!(!p.b.estado.exists());
}

#[test]
fn el_uso_mal_puesto_se_dice_y_etapas_es_un_nombre_reservado() {
    let p = Proyecto::sin_pagina("etapas-uso");
    for args in [
        vec!["stages"],
        vec!["stages", "no/existe"],
        vec!["stages", ".", "otra"],
    ] {
        let s = p.b.talos(&args);
        assert_eq!(
            (s.codigo, &s.json["code"]),
            (3, &json!("incorrect_usage")),
            "{args:?}"
        );
    }
    assert!(talos_contrato::declaracion::NOMBRES_RESERVADOS.contains(&"stages"));
}

#[test]
fn la_pagina_de_la_plantilla_cabe_en_60_lineas_y_una_mas_larga_se_avisa() {
    let p = Proyecto::con_pagina("etapas-larga");
    let t = p.leer("PROJECT.md");
    assert!(t.lines().count() <= 60, "{}", t.lines().count());
    p.escribir("PROJECT.md", &(t + &"- otra cosa probada\n".repeat(40)));
    let v = p.etapas();
    assert_eq!(v["warnings"][0]["code"], "page_too_long", "{v:#}");
}

#[test]
fn la_plantilla_en_la_carpeta_no_cambia_lo_que_sirve_la_ventana() {
    use talos_ventana::{carpeta::Carpeta, conjuntos, proyecto::Proyecto as DeLaVentana};
    let p = Proyecto::sin_pagina("etapas-ventana");
    p.con_todos_los_recibos();
    let sirve = || {
        let v = DeLaVentana::new(
            Carpeta::abrir(&p.carpeta).unwrap(),
            Some(Carpeta::abrir(&p.b.estado).unwrap()),
            vec![],
        );
        let entero = conjuntos::uno(&v, "assembly").unwrap().valor;
        (
            conjuntos::lista(&v).unwrap(),
            conjuntos::recibos_de(&v, "assembly").unwrap(),
            entero,
        )
    };
    let antes = sirve();
    copiar(&raiz_repo().join("skill/template"), &p.carpeta);
    assert!(p.carpeta.join("PROJECT.md").is_file() && p.carpeta.join("stages").is_dir());
    assert_eq!(sirve(), antes);
}

/// D-120: lo que cambió quien pidió un recibo, con su valor y el de serie, en un aviso por recibo y solo cuando lo hay.
#[test]
fn lo_que_no_es_de_serie_se_dice_en_un_aviso_por_recibo_y_solo_cuando_lo_hay() {
    let p = Proyecto::con_pagina("yardstick");
    let movidos = |v: &Value| -> Vec<String> {
        let avisos = v["warnings"].as_array().unwrap().iter();
        avisos
            .filter(|a| a["code"] == "non_default")
            .map(|a| a["text"].as_str().unwrap().to_string())
            .collect()
    };
    p.con_todos_los_recibos();
    let v = p.etapas();
    assert_eq!(movidos(&v), Vec::<String>::new());
    // Ni una frase fija que sale siempre y nadie lee.
    assert!(
        !v["not_checked"].to_string().contains("min_margin"),
        "{v:#}"
    );

    // Un `prints` con ajustes cambiados, una regla relajada y su fichero de aceptados.
    p.escribir("reglas.json", "{}");
    p.escribir("accepted.json", "{}");
    let relajada = "REGLAS CAMBIADAS: min_gap 0,4 → 0,35 mm (a mano; relajada y aceptada)";
    p.recibo_con(
        "muslo.prints.json",
        "prints",
        "to_review",
        vec![
            p.entrada("part", "parts/muslo.step"),
            p.entrada("project", "project.3mf"),
            p.entrada("rules", "reglas.json"),
            p.entrada("accepted", "accepted.json"),
        ],
        |r| {
            r["data"] = json!({
                "slicing": { "overrides": { "wall_loops": { "new": "3", "project": "2" } } },
                "gate": { "changed_rules": [relajada] }
            })
        },
    );
    // Detrás, `simula` con otro margen y el paso de serie dicho a mano; `aguanta`, con una tabla propia y otro coeficiente.
    let toque = |de: Value| {
        move |r: &mut Value| {
            for (k, x) in de.as_object().unwrap() {
                r["thresholds"][k] = json!({ "value": x, "unit": "x", "origin": "request" });
            }
        }
    };
    let cargas = p.entrada("loads", "loads/assembly.json");
    let sha = cargas["sha256"].clone();
    p.recibo_con(
        "assembly.simulate.json",
        "simulate",
        "passes",
        p.con_las_piezas(p.entradas_del_conjunto("assembly"), &["measure_receipt"]),
        |r| {
            toque(json!({ "min_margin": 1.5, "step_deg": 5.0 }))(r);
            r["data"] = json!({ "loads": { "path": "output/loads.json", "sha256": sha } });
        },
    );
    p.escribir("materials.json", "{\"format\": \"talos-materials/1\"}");
    let mut entradas = p.con_las_piezas(
        p.entradas_del_conjunto("assembly"),
        &["measure_receipt", "print_receipt"],
    );
    entradas.extend([
        cargas,
        p.entrada("simulate_receipt", "receipts/assembly.simulate.json"),
        p.entrada("materials", "materials.json"),
    ]);
    p.recibo_con(
        "assembly.holds.json",
        "holds",
        "to_review",
        entradas,
        toque(json!({ "min_safety_factor": 0.1 })),
    );
    let avisos = movidos(&p.etapas());
    assert_eq!(avisos.len(), 3, "{avisos:#?}");
    for (recibo, dice) in [
        (
            "receipts/muslo.prints.json",
            vec![
                "`overrides` wall_loops: 3 (the project's, 2)",
                "`rules` reglas.json (default, those of the command): REGLAS CAMBIADAS: min_gap 0,4 → 0,35 mm",
                "`accepted` accepted.json (default, none)",
            ],
        ),
        (
            "receipts/assembly.simulate.json",
            vec!["`min_margin` 1.5 (default, 2)"],
        ),
        (
            "receipts/assembly.holds.json",
            vec![
                "`min_safety_factor` 0.1 (default, 1)",
                "`materials` materials.json (default, that of the command: PLA and PETG",
            ],
        ),
    ] {
        let texto = avisos
            .iter()
            .find(|t| t.starts_with(recibo))
            .unwrap_or_else(|| panic!("no warning about {recibo}: {avisos:#?}"));
        for x in dice {
            assert!(texto.contains(x), "{texto:?} does not say {x:?}");
        }
        assert!(!texto.contains("step_deg"), "{texto}");
    }
    // Un recibo que no cuenta no da aviso: ya tiene su motivo.
    p.cambiar("assembly.json", "muslo", "muslo_b");
    assert!(
        movidos(&p.etapas())
            .iter()
            .all(|t| t.starts_with("receipts/muslo")),
        "{:#?}",
        movidos(&p.etapas())
    );
}

/// `talos stages . | head`: whoever reads closes before the end. No panic, and the same code as when it is read whole.
#[test]
fn whoever_reads_can_leave_before_the_end() {
    let p = Proyecto::con_pagina("closed-pipe");
    let folder = p.carpeta.to_str().unwrap();
    let whole = p.b.talos(&["stages", folder]);
    let (reader, writer) = std::io::pipe().unwrap();
    drop(reader);
    let out =
        p.b.orden(&["stages", folder])
            .stdout(writer)
            .stderr(std::process::Stdio::piped())
            .output()
            .unwrap();
    let said = String::from_utf8_lossy(&out.stderr);
    assert_eq!(said, whole.stderr, "it says nothing about the closed pipe");
    assert_eq!(out.status.code(), Some(whole.codigo), "{said}");
}

/// Any other failure to write is not kept quiet: here, a full disk.
#[test]
fn an_answer_that_cannot_be_written_is_said() {
    let p = Proyecto::con_pagina("full-disk");
    let full = std::fs::OpenOptions::new()
        .write(true)
        .open("/dev/full")
        .unwrap();
    let out =
        p.b.orden(&["stages", p.carpeta.to_str().unwrap()])
            .stdout(full)
            .stderr(std::process::Stdio::piped())
            .output()
            .unwrap();
    let said = String::from_utf8_lossy(&out.stderr);
    assert!(said.contains("the answer could not be written"), "{said}");
    assert!(!out.status.success());
}
