//! `talos etapas <proyecto>` (D-096): el estado de las cinco etapas de un proyecto, calculado con sus ficheros y sus
//! recibos. Proyecto sintético con la plantilla de verdad (`skill/plantilla/`) y recibos con la forma de los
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
    leer_json(&raiz_repo().join(format!("contracts/ordenes/{orden}.json")))["version"]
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
    /// Sin `PROYECTO.md`: la ficha, el 3MF, dos piezas y el conjunto. Sin recibos.
    fn sin_pagina(nombre: &str) -> Proyecto {
        let b = Banco::nuevo(nombre);
        let p = Proyecto {
            carpeta: b.dir.join("proyecto"),
            b,
            trabajos: std::cell::Cell::new(0),
        };
        std::fs::create_dir_all(p.b.estado.join("trabajos")).unwrap();
        p.escribir("fichas/servo.json", "{\"formato\": \"talos-ficha/1\"}\n");
        p.escribir("proyecto.3mf", "3mf de prueba");
        p.escribir("piezas/muslo.step", "ISO-10303-21; muslo\n");
        p.escribir("piezas/tibia.step", "ISO-10303-21; tibia\n");
        p.conjunto("conjunto", &["muslo", "tibia"]);
        p
    }

    /// Con la plantilla copiada y el encargo relleno.
    fn con_pagina(nombre: &str) -> Proyecto {
        let p = Proyecto::sin_pagina(nombre);
        copiar(&raiz_repo().join("skill/plantilla"), &p.carpeta);
        let texto = p
            .leer("PROYECTO.md")
            .replace("fichas/<rellenar: ficha>.json", "fichas/servo.json");
        let (encargo, resto) = texto.split_once("\n## Vales\n").unwrap();
        let mut relleno = String::new();
        let mut queda = encargo;
        while let Some((antes, despues)) = queda.split_once("<rellenar: ") {
            relleno += antes;
            let (_, sigue) = despues.split_once('>').unwrap();
            relleno += "dato";
            queda = sigue;
        }
        relleno += queda;
        p.escribir("PROYECTO.md", &format!("{relleno}\n## Vales\n{resto}"));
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
            .map(|p| json!({ "id": p, "solido": format!("piezas/{p}.step"), "colocacion": { "posicion_mm": [0, 0, 0] } }))
            .collect();
        let c = json!({
            "formato": "talos-conjunto/1", "nombre": id, "piezas": piezas, "juntas": [], "uniones": [], "montaje": [],
            "componentes": [{ "id": "servo", "ficha": "fichas/servo.json", "colocacion": { "posicion_mm": [0, 0, 0] } }]
        });
        self.escribir(
            &format!("{id}.json"),
            &serde_json::to_string_pretty(&c).unwrap(),
        );
    }

    fn entrada(&self, papel: &str, rel: &str) -> Value {
        let b = std::fs::read(self.carpeta.join(rel)).unwrap();
        json!({ "papel": papel, "ruta": rel, "sha256": talos_contrato::sha256_hex(&b), "bytes": b.len() })
    }

    /// Un recibo con la forma de los reales, en `recibos/<nombre>` y, igual, publicado en la carpeta de estado.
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
            "formato": "talos-recibo/1", "orden": orden, "version_orden": version(orden), "id_trabajo": id,
            "veredicto": veredicto, "codigo": format!("{orden}_{veredicto}"), "completo": true,
            "mensaje": format!("Recibo de prueba de {orden}."),
            "alcance": { "medido_sobre": "esta prueba", "no_cubre": ["nada de esto es real"] },
            "contexto": { "carpeta_base": self.carpeta, "ruta_detalle": self.b.carpeta_trabajo(&id),
                          "generado": format!("2026-12-19T10:{:02}:{:02}.000+01:00", n / 60, n % 60),
                          "segundos": 1.0, "segundos_en_cola": 0.0 },
            "datos": {}, "entradas": entradas, "umbrales": {},
            "herramientas": [{ "nombre": "talos_trabajadores", "version": "0.1.0" }]
        });
        if matches!(veredicto, "no_evaluable" | "rechazado") {
            r["que_si_funcionaria"] = json!("otra cosa");
        }
        toque(&mut r);
        validar_recibo(&r);
        let texto = serde_json::to_string_pretty(&r).unwrap() + "\n";
        self.escribir(&format!("recibos/{nombre}"), &texto);
        let t = self.b.carpeta_trabajo(&id);
        std::fs::create_dir_all(&t).unwrap();
        std::fs::write(t.join("recibo.json"), texto).unwrap();
    }

    fn recibos_de_pieza(&self, pieza: &str) {
        self.recibos_del_solido(pieza, &format!("piezas/{pieza}.step"));
    }

    fn recibos_del_solido(&self, pieza: &str, solido: &str) {
        self.recibo(
            &format!("{pieza}.se_imprime.json"),
            "se_imprime",
            "a_mirar",
            vec![
                self.entrada("pieza", solido),
                self.entrada("proyecto", "proyecto.3mf"),
            ],
        );
        self.recibo(
            &format!("{pieza}.medir.json"),
            "medir",
            "pasa",
            vec![
                self.entrada("solido", solido),
                self.entrada("impresion", &format!("recibos/{pieza}.se_imprime.json")),
            ],
        );
    }

    /// El conjunto, los sólidos que nombra y la ficha.
    fn entradas_del_conjunto(&self, id: &str) -> Vec<Value> {
        let rel = format!("{id}.json");
        let c: Value = serde_json::from_str(&self.leer(&rel)).unwrap();
        let mut entradas = vec![self.entrada("conjunto", &rel)];
        for p in c["piezas"].as_array().unwrap() {
            entradas.push(self.entrada("solido", p["solido"].as_str().unwrap()));
        }
        entradas.push(self.entrada("ficha", "fichas/servo.json"));
        entradas
    }

    fn recibos_del_conjunto(&self, id: &str) {
        self.recibo(
            &format!("{id}.encaja.json"),
            "encaja",
            "a_mirar",
            self.entradas_del_conjunto(id),
        );
        self.simula(id, "el peso");
        self.aguanta(id);
    }

    /// Más los recibos de la etapa 3 que se le pasan a `simula` (`medida`) y a `aguanta` (y `impresion`), si están.
    fn con_las_piezas(&self, mut entradas: Vec<Value>, papeles: &[&str]) -> Vec<Value> {
        for papel in papeles {
            let orden = if *papel == "medida" {
                "medir"
            } else {
                "se_imprime"
            };
            for pieza in ["muslo", "tibia"] {
                let rel = format!("recibos/{pieza}.{orden}.json");
                if self.carpeta.join(&rel).is_file() {
                    entradas.push(self.entrada(papel, &rel));
                }
            }
        }
        entradas
    }

    /// El recibo de `simula` de un conjunto y el fichero de cargas que deja, ya copiado a la carpeta del proyecto.
    fn simula(&self, id: &str, cargas: &str) {
        let rel = format!("cargas/{id}.json");
        self.escribir(
            &rel,
            &json!({ "formato": "talos-cargas/1", "conjunto": id, "casos": [cargas] }).to_string(),
        );
        let sha = self.entrada("cargas", &rel)["sha256"].clone();
        self.recibo_con(
            &format!("{id}.simula.json"),
            "simula",
            "a_mirar",
            self.con_las_piezas(self.entradas_del_conjunto(id), &["medida"]),
            |r| r["datos"] = json!({ "cargas": { "ruta": "salida/cargas.json", "sha256": sha } }),
        );
    }

    /// El recibo de `aguanta` de un conjunto con el fichero de cargas y el recibo de `simula` que hay en la carpeta.
    fn aguanta(&self, id: &str) {
        self.aguanta_con(id, &format!("recibos/{id}.simula.json"));
    }

    fn aguanta_con(&self, id: &str, simulacion: &str) {
        let mut entradas =
            self.con_las_piezas(self.entradas_del_conjunto(id), &["medida", "impresion"]);
        entradas.push(self.entrada("cargas", &format!("cargas/{id}.json")));
        entradas.push(self.entrada("simulacion", simulacion));
        self.recibo(
            &format!("{id}.aguanta.json"),
            "aguanta",
            "a_mirar",
            entradas,
        );
    }

    fn con_todos_los_recibos(&self) {
        self.recibos_de_pieza("muslo");
        self.recibos_de_pieza("tibia");
        self.recibos_del_conjunto("conjunto");
    }

    /// Con las cinco etapas hechas.
    fn acabado(nombre: &str) -> Proyecto {
        let p = Proyecto::con_pagina(nombre);
        p.con_todos_los_recibos();
        p.escribir("INFORME.md", "# Informe\n");
        for n in [1, 2, 5] {
            p.dar_vale(n);
        }
        assert_eq!(hechas(&p.etapas()), [1, 2, 3, 4, 5]);
        p
    }

    /// Lo que contesta `talos etapas`, comprobado contra su esquema.
    fn etapas(&self) -> Value {
        let s = self.b.talos(&["etapas", self.carpeta.to_str().unwrap()]);
        assert_eq!(s.codigo, 0, "{}", s.json);
        s.json
    }

    /// Hace lo que haría la persona: pega en «Vales» la línea que da `talos etapas`, con su nombre y la fecha.
    fn dar_vale(&self, numero: i64) {
        let v = self.etapas();
        let linea = etapa(&v, numero)["apunta"]
            .as_str()
            .unwrap_or_else(|| panic!("no line to write down: {v:#}"))
            .replace("<quién>", "Ale")
            .replace("<AAAA-MM-DD>", "2026-12-19");
        let t = self.leer("PROYECTO.md");
        let nuevas: Vec<String> = t
            .lines()
            .map(|l| match l.starts_with(&format!("- {numero} ")) {
                true => linea.clone(),
                false => l.to_string(),
            })
            .collect();
        self.escribir("PROYECTO.md", &(nuevas.join("\n") + "\n"));
    }
}

fn etapa(v: &Value, numero: i64) -> &Value {
    v["etapas"]
        .as_array()
        .unwrap()
        .iter()
        .find(|e| e["numero"] == numero)
        .unwrap_or_else(|| panic!("without stage {numero}: {v:#}"))
}

/// Los números de las etapas hechas.
fn hechas(v: &Value) -> Vec<i64> {
    v["etapas"]
        .as_array()
        .unwrap()
        .iter()
        .filter(|e| e["estado"] == "hecha")
        .map(|e| e["numero"].as_i64().unwrap())
        .collect()
}

fn motivos(v: &Value, numero: i64) -> Vec<String> {
    etapa(v, numero)["motivos"]
        .as_array()
        .unwrap()
        .iter()
        .map(|m| m["codigo"].as_str().unwrap().to_string())
        .collect()
}

/// (orden sobre → código del motivo) de las comprobaciones sin hacer de una etapa de recibos.
fn pendientes(v: &Value, numero: i64) -> BTreeMap<String, String> {
    etapa(v, numero)["comprobaciones"]
        .as_array()
        .unwrap()
        .iter()
        .filter(|c| c["hecha"] == false)
        .map(|c| {
            (
                format!(
                    "{} {}",
                    c["orden"].as_str().unwrap(),
                    c["sobre"].as_str().unwrap()
                ),
                c["motivo"]["codigo"].as_str().unwrap().to_string(),
            )
        })
        .collect()
}

fn toca(v: &Value) -> (i64, &str) {
    (
        v["toca"]["etapa"].as_i64().unwrap_or(0),
        v["toca"]["quien"].as_str().unwrap_or("nadie"),
    )
}

#[test]
fn un_proyecto_entero_se_cierra_etapa_a_etapa_y_solo_con_vales_y_recibos() {
    let p = Proyecto::con_pagina("etapas-entero");
    let v = p.etapas();
    assert_eq!(hechas(&v), Vec::<i64>::new(), "{v:#}");
    assert_eq!(motivos(&v, 1), ["sin_vale"]);
    assert_eq!(toca(&v), (1, "persona"));
    p.dar_vale(1);
    let v = p.etapas();
    assert_eq!((hechas(&v), toca(&v)), (vec![1], (2, "persona")), "{v:#}");
    assert_eq!(etapa(&v, 1)["vale"]["quien"], "Ale");
    p.dar_vale(2);
    let v = p.etapas();
    assert_eq!((hechas(&v), toca(&v)), (vec![1, 2], (3, "agente")), "{v:#}");
    assert_eq!(pendientes(&v, 3).len(), 4);
    assert!(
        pendientes(&v, 3).values().all(|m| m == "sin_recibo"),
        "{v:#}"
    );
    p.recibos_de_pieza("muslo");
    p.recibos_de_pieza("tibia");
    let v = p.etapas();
    assert_eq!(
        (hechas(&v), toca(&v)),
        (vec![1, 2, 3], (4, "agente")),
        "{v:#}"
    );
    p.recibos_del_conjunto("conjunto");
    let v = p.etapas();
    assert_eq!(
        (hechas(&v), toca(&v)),
        (vec![1, 2, 3, 4], (5, "agente")),
        "{v:#}"
    );
    assert_eq!(motivos(&v, 5), ["sin_informe", "sin_vale"]);
    p.escribir("INFORME.md", "# Informe\n");
    assert_eq!(toca(&p.etapas()), (5, "persona"));
    p.dar_vale(5);
    let v = p.etapas();
    assert_eq!(hechas(&v), [1, 2, 3, 4, 5], "{v:#}");
    assert_eq!(v["toca"], Value::Null);
    assert_eq!(v["avisos"], json!([]), "{v:#}");
    // Lo que no puede saber lo dice siempre, también con todo hecho.
    assert!(
        v["no_comprobado"][0]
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
    p.escribir("INFORME.md", "# Informe\n");
    p.dar_vale(5);
    assert_eq!(hechas(&p.etapas()), [1, 2, 3, 4, 5]);
    // (fichero, qué cambia, etapas que siguen hechas, la que toca)
    let casos: [(&str, &str, &str, Vec<i64>, i64); 8] = [
        ("piezas/muslo.step", "muslo", "muslo v2", vec![1], 3),
        (
            "fichas/servo.json",
            "talos-ficha/1",
            "talos-ficha/1 ",
            vec![2, 3],
            1,
        ),
        // `aguanta` usó ese laminado: tampoco sigue hecha la 4.
        ("proyecto.3mf", "3mf", "otro 3mf", vec![2], 1),
        (
            "conjunto.json",
            "\"nombre\": \"conjunto\"",
            "\"nombre\": \"otro\"",
            vec![1, 2, 3],
            4,
        ),
        (
            "PROYECTO.md",
            "## Goal\n",
            "## Goal\nAlso, ",
            vec![2, 3, 4],
            1,
        ),
        ("PROYECTO.md", "nothing yet", "v1", vec![1, 2, 3, 4, 5], 0),
        (
            "INFORME.md",
            "Informe",
            "Informe final",
            vec![1, 2, 3, 4],
            5,
        ),
        (
            "recibos/tibia.medir.json",
            "\"completo\": true",
            "\"completo\":  true",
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
    p.cambiar("piezas/muslo.step", "muslo", "muslo v2");
    let v = p.etapas();
    assert_eq!(motivos(&v, 2), ["vale_de_otra_version"]);
    assert_eq!(
        pendientes(&v, 3),
        BTreeMap::from([
            ("medir piezas/muslo.step".into(), "caducado".into()),
            ("se_imprime piezas/muslo.step".into(), "caducado".into()),
        ])
    );
    p.recibos_de_pieza("muslo");
    p.recibos_del_conjunto("conjunto");
    let v = p.etapas();
    assert_eq!((hechas(&v), toca(&v)), (vec![1, 3, 4], (2, "persona")));
}

#[test]
fn un_recibo_que_no_vale_no_cierra_su_comprobacion() {
    let p = Proyecto::con_pagina("etapas-recibos");
    let solido = || vec![p.entrada("solido", "piezas/muslo.step")];
    let clave = "medir piezas/muslo.step";
    let mira = |que: &str| {
        let v = p.etapas();
        assert_eq!(
            pendientes(&v, 3).get(clave).map(String::as_str),
            Some(que),
            "{v:#}"
        );
        let c = etapa(&v, 3)["comprobaciones"]
            .as_array()
            .unwrap()
            .iter()
            .find(|c| c["orden"] == "medir" && c["sobre"] == "piezas/muslo.step")
            .unwrap()
            .clone();
        assert_eq!(c["recibo"], "recibos/muslo.medir.json", "{c}");
        c
    };
    for veredicto in ["falla", "no_evaluable", "rechazado"] {
        p.recibo("muslo.medir.json", "medir", veredicto, solido());
        let c = mira(veredicto);
        assert_eq!(c["veredicto"], veredicto);
        let texto = c["motivo"]["texto"].as_str().unwrap();
        assert!(texto.contains("Recibo de prueba de medir."), "{texto}");
        std::fs::remove_file(p.carpeta.join("recibos/muslo.medir.json")).unwrap();
    }
    // De otra versión de la orden.
    p.recibo_con("muslo.medir.json", "medir", "pasa", solido(), |r| {
        r["version_orden"] = json!("0.0.1")
    });
    mira("version_anterior");
    // Un «pasa» tocado a mano en la carpeta del proyecto: no es el que publicó la orden.
    p.recibo("muslo.medir.json", "medir", "falla", solido());
    p.cambiar("recibos/muslo.medir.json", "\"falla\"", "\"pasa\"");
    mira("sin_contrastar");
    // Uno inventado, de un trabajo que no está en la carpeta de estado.
    p.recibo("muslo.medir.json", "medir", "pasa", solido());
    let id = serde_json::from_str::<Value>(&p.leer("recibos/muslo.medir.json")).unwrap()
        ["id_trabajo"]
        .as_str()
        .unwrap()
        .to_string();
    assert!(!pendientes(&p.etapas(), 3).contains_key(clave));
    std::fs::remove_dir_all(p.b.carpeta_trabajo(&id)).unwrap();
    mira("sin_contrastar");
    // Sin ninguna entrada no se puede decir que esté al día: ni siquiera se casa con la pieza.
    p.recibo("muslo.medir.json", "medir", "pasa", vec![]);
    assert_eq!(pendientes(&p.etapas(), 3)[clave], "sin_recibo");
}

#[test]
fn un_a_mirar_a_medias_o_una_medida_sin_masa_no_cierran_su_comprobacion() {
    let p = Proyecto::con_pagina("etapas-a-medias");
    p.recibos_de_pieza("muslo");
    p.recibos_de_pieza("tibia");
    assert_eq!(hechas(&p.etapas()), [3]);
    let pieza = || {
        vec![
            p.entrada("pieza", "piezas/muslo.step"),
            p.entrada("proyecto", "proyecto.3mf"),
        ]
    };
    // «a mirar» de una entrada que no se miró entera.
    p.recibo_con(
        "muslo.se_imprime.json",
        "se_imprime",
        "a_mirar",
        pieza(),
        |r| r["completo"] = json!(false),
    );
    let v = p.etapas();
    assert_eq!(hechas(&v), Vec::<i64>::new(), "{v:#}");
    assert_eq!(
        pendientes(&v, 3)["se_imprime piezas/muslo.step"],
        "incompleto"
    );
    p.recibos_de_pieza("muslo");
    assert_eq!(hechas(&p.etapas()), [3]);
    // `medir` sin el laminado: geometría sin masa, que es lo que la etapa tiene que dar.
    p.recibo_con(
        "muslo.medir.json",
        "medir",
        "a_mirar",
        vec![p.entrada("solido", "piezas/muslo.step")],
        |r| r["codigo"] = json!("medido_sin_masa"),
    );
    let v = p.etapas();
    assert_eq!(
        pendientes(&v, 3),
        BTreeMap::from([("medir piezas/muslo.step".into(), "sin_masa".into())]),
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
        "historial/muslo.se_imprime.json",
        "se_imprime",
        "falla",
        vec![p.entrada("pieza", "piezas/muslo.step")],
    );
    let v = p.etapas();
    assert_eq!(
        pendientes(&v, 3),
        BTreeMap::from([("se_imprime piezas/muslo.step".into(), "no_coinciden".into())])
    );
    let texto = v.to_string();
    assert!(
        texto.contains("recibos/historial/muslo.se_imprime.json: falla")
            && texto.contains("recibos/muslo.se_imprime.json: a_mirar"),
        "{v:#}"
    );
}

#[test]
fn aguanta_con_las_cargas_de_otra_simula_no_cierra_la_4() {
    let p = Proyecto::acabado("etapas-cargas");
    let clave = "aguanta conjunto.json";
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
            texto.contains("recibos/conjunto.simula.json")
                && texto.contains("cargas/conjunto.json"),
            "{caso}: {v:#}"
        );
    };
    // Las cargas tocadas a mano y `aguanta` repetida con ellas: el recibo está publicado y al día, y no vale.
    p.cambiar("cargas/conjunto.json", "el peso", "la tercera parte");
    p.aguanta("conjunto");
    mira("cargas_de_otra_simula", "tocadas a mano");
    // Las de la `simula` que cuenta sí cierran.
    p.simula("conjunto", "el peso");
    p.aguanta("conjunto");
    assert_eq!(hechas(&p.etapas()), [1, 2, 3, 4]);
    // Otra `simula` (a otra tensión) guardada después, con las cargas de la de antes en `aguanta`.
    let de_antes = p.leer("cargas/conjunto.json");
    p.simula("conjunto", "el peso a 5 V");
    p.escribir("cargas/conjunto.json", &de_antes);
    p.aguanta("conjunto");
    mira("cargas_de_otra_simula", "de otra simula");
    // Un recibo de simula que no dice qué cargas publicó: no se sabe, así que tampoco.
    p.recibo(
        "conjunto.simula.json",
        "simula",
        "a_mirar",
        p.entradas_del_conjunto("conjunto"),
    );
    p.aguanta("conjunto");
    mira("cargas_de_otra_simula", "sin decirlas");
}

/// `aguanta` apoyada en un recibo de `simula` que no cuenta, aunque las cargas sean las buenas (D-143).
#[test]
fn aguanta_hecha_con_un_recibo_de_simula_que_no_cuenta_no_cierra_la_4() {
    let p = Proyecto::acabado("etapas-simulacion");
    let falso = p
        .leer("recibos/conjunto.simula.json")
        .replace("Recibo de prueba", "Con margen de sobra");
    p.escribir("args/simula.json", &falso);
    p.aguanta_con("conjunto", "args/simula.json");
    let v = p.etapas();
    assert_eq!(hechas(&v), [1, 2, 3], "{v:#}");
    assert_eq!(
        pendientes(&v, 4),
        BTreeMap::from([(
            "aguanta conjunto.json".into(),
            "recibo_que_no_cuenta".into()
        )]),
        "{v:#}"
    );
    assert!(v.to_string().contains("args/simula.json"), "{v:#}");
    p.aguanta("conjunto");
    assert_eq!(hechas(&p.etapas()), [1, 2, 3, 4]);
}

#[test]
fn una_orden_del_conjunto_hecha_con_un_recibo_que_no_cuenta_en_la_3_no_cierra_la_4() {
    let p = Proyecto::acabado("etapas-recibo-ajeno");
    // Un recibo de `aguanta` hecho con uno de laminado escrito a mano, de cuando las órdenes no lo cotejaban (D-065).
    let falso = p
        .leer("recibos/muslo.se_imprime.json")
        .replace("Recibo de prueba", "Relleno al 100 %");
    p.escribir("args/muslo_macizo.json", &falso);
    let mut entradas = p.con_las_piezas(p.entradas_del_conjunto("conjunto"), &["medida"]);
    entradas.push(p.entrada("impresion", "args/muslo_macizo.json"));
    entradas.push(p.entrada("impresion", "recibos/tibia.se_imprime.json"));
    entradas.push(p.entrada("cargas", "cargas/conjunto.json"));
    entradas.push(p.entrada("simulacion", "recibos/conjunto.simula.json"));
    p.recibo("conjunto.aguanta.json", "aguanta", "a_mirar", entradas);
    let v = p.etapas();
    assert_eq!(hechas(&v), [1, 2, 3], "{v:#}");
    assert_eq!(
        pendientes(&v, 4),
        BTreeMap::from([(
            "aguanta conjunto.json".into(),
            "recibo_que_no_cuenta".into()
        )])
    );
    let texto = v.to_string();
    assert!(
        texto.contains("args/muslo_macizo.json") && !texto.contains("tibia.se_imprime.json:"),
        "{v:#}"
    );
    p.aguanta("conjunto");
    assert_eq!(hechas(&p.etapas()), [1, 2, 3, 4]);
    // Y en la etapa 3: la masa de `medir` sale de ese laminado.
    p.recibo(
        "muslo.medir.json",
        "medir",
        "pasa",
        vec![
            p.entrada("solido", "piezas/muslo.step"),
            p.entrada("impresion", "args/muslo_macizo.json"),
        ],
    );
    let v = p.etapas();
    assert_eq!(
        pendientes(&v, 3),
        BTreeMap::from([(
            "medir piezas/muslo.step".into(),
            "recibo_que_no_cuenta".into()
        )]),
        "{v:#}"
    );
}

#[test]
fn lo_que_talos_no_sabe_comprobar_se_dice_en_el_informe_y_no_lo_atasca() {
    for (caso, orden, veredicto, codigo, sin_comprobar) in [
        (
            "malla",
            "simula",
            "rechazado",
            "solido_ilegible",
            vec!["simula", "aguanta"],
        ),
        (
            "sin-juntas",
            "simula",
            "rechazado",
            "sin_juntas",
            vec!["simula", "aguanta"],
        ),
        (
            "motor-de-malla",
            "encaja",
            "no_evaluable",
            "malla_no_evaluable",
            vec!["encaja", "simula", "aguanta"],
        ),
    ] {
        let p = Proyecto::con_pagina(&format!("etapas-imposible-{caso}"));
        let con_malla = caso != "sin-juntas";
        if con_malla {
            p.escribir("piezas/tibia.stl", "solid tibia");
            p.cambiar("conjunto.json", "piezas/tibia.step", "piezas/tibia.stl");
            std::fs::remove_file(p.carpeta.join("piezas/tibia.step")).unwrap();
            p.recibos_del_solido("tibia", "piezas/tibia.stl");
        } else {
            p.recibos_de_pieza("tibia");
        }
        p.recibos_de_pieza("muslo");
        p.dar_vale(1);
        p.dar_vale(2);
        let rechazo = |orden: &str, veredicto: &str, codigo: &str| {
            p.recibo_con(
                &format!("conjunto.{orden}.json"),
                orden,
                veredicto,
                p.entradas_del_conjunto("conjunto"),
                |r| r["codigo"] = json!(codigo),
            )
        };
        if orden == "encaja" {
            rechazo("simula", "rechazado", "solido_ilegible");
        } else {
            // Sin `encaja` no hay nada que contar todavía: eso sí se sabe comprobar.
            rechazo(orden, veredicto, codigo);
            let v = p.etapas();
            assert_eq!(toca(&v), (4, "agente"), "{caso}: {v:#}");
            assert_eq!(pendientes(&v, 4)["encaja conjunto.json"], "sin_recibo");
            p.recibo(
                "conjunto.encaja.json",
                "encaja",
                "a_mirar",
                p.entradas_del_conjunto("conjunto"),
            );
        }
        rechazo(orden, veredicto, codigo);
        // La 4 no está hecha, y lo que toca es el informe.
        let v = p.etapas();
        assert_eq!(
            (hechas(&v), toca(&v)),
            (vec![1, 2, 3], (5, "agente")),
            "{caso}: {v:#}"
        );
        let esperadas: BTreeMap<String, String> = sin_comprobar
            .iter()
            .map(|o| (format!("{o} conjunto.json"), "no_se_puede_comprobar".into()))
            .collect();
        assert_eq!(pendientes(&v, 4), esperadas, "{caso}: {v:#}");
        // Un informe que lo calla no se puede aprobar.
        p.escribir("INFORME.md", "# Informe\n\nTodo bien.\n");
        let v = p.etapas();
        assert_eq!(motivos(&v, 5), ["sin_decir", "sin_vale"], "{caso}: {v:#}");
        assert!(etapa(&v, 5).get("apunta").is_none(), "{caso}");
        let lineas: Vec<String> = sin_comprobar
            .iter()
            .map(|o| format!("- Sin comprobar: {o} sobre conjunto.json"))
            .collect();
        for l in &lineas {
            assert!(textos(&v, 5).contains(l.as_str()), "{caso}: {v:#}");
        }
        p.escribir(
            "INFORME.md",
            &format!(
                "# Informe\n\n{}: TALOS no puede.\n",
                lineas.join(": porque sí.\n")
            ),
        );
        assert_eq!(toca(&p.etapas()), (5, "persona"), "{caso}");
        p.dar_vale(5);
        let v = p.etapas();
        assert_eq!(hechas(&v), [1, 2, 3, 5], "{caso}: {v:#}");
        assert_eq!(v["toca"], Value::Null, "{caso}");
    }
    // El mismo rechazo con todo en STEP es un fichero roto: hay que arreglarlo.
    let p = Proyecto::acabado("etapas-imposible-no");
    p.recibo_con(
        "conjunto.simula.json",
        "simula",
        "rechazado",
        p.entradas_del_conjunto("conjunto"),
        |r| r["codigo"] = json!("solido_ilegible"),
    );
    let v = p.etapas();
    assert_eq!(pendientes(&v, 4)["simula conjunto.json"], "rechazado");
    assert_eq!(toca(&v), (4, "agente"), "{v:#}");
    assert_eq!(motivos(&v, 5)[0], "etapas_antes", "{v:#}");
}

#[test]
fn un_conjunto_que_no_cuenta_por_su_sitio_su_extension_o_su_formato_se_avisa() {
    let p = Proyecto::acabado("etapas-conjunto-callado");
    // Lo que no es un conjunto no se avisa: los argumentos de una orden, una ficha, unas cargas, otro JSON.
    p.escribir(
        "args/muslo.se_imprime.json",
        "{\"piezas\": [\"piezas/muslo.step\"], \"proyecto\": \"proyecto.3mf\"}",
    );
    p.escribir("notas.json", "{\"piezas\": 3, \"juntas\": []}");
    p.escribir("cad/roto.json", "{");
    assert_eq!(p.etapas()["avisos"], json!([]));
    p.conjunto("de_pie", &["muslo", "tibia"]);
    let entero = p.leer("de_pie.json");
    std::fs::remove_file(p.carpeta.join("de_pie.json")).unwrap();
    let sin_formato = entero.replace("\"formato\": \"talos-conjunto/1\",", "");
    let otro = entero.replace("talos-conjunto/1", "talos-conjunto/2");
    assert!(sin_formato != entero && otro != entero);
    for (rel, texto, dice) in [
        ("conjuntos/de_pie.json", &entero, "project root"),
        ("conjuntos/2026/v2/de_pie.json", &entero, "project root"),
        ("de_pie.JSON", &entero, ".json"),
        ("de_pie.json", &sin_formato, "talos-conjunto/1"),
        ("de_pie.json", &otro, "talos-conjunto/2"),
    ] {
        p.escribir(rel, texto);
        let v = p.etapas();
        let avisos = v["avisos"].as_array().unwrap();
        assert_eq!(avisos.len(), 1, "{rel}: {v:#}");
        assert_eq!(avisos[0]["codigo"], "conjunto_que_no_cuenta", "{rel}");
        let t = avisos[0]["texto"].as_str().unwrap();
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
    assert_eq!(v["avisos"].as_array().unwrap().len(), 1, "{v:#}");
    let t = v["avisos"][0]["texto"].as_str().unwrap();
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
            "aguanta de_pie.json",
            "encaja de_pie.json",
            "simula de_pie.json"
        ]
    );
    p.recibos_del_conjunto("de_pie");
    assert_eq!(hechas(&p.etapas()), [3, 4]);
    // Un sólido que ningún conjunto usa no se cuenta, pero se dice.
    p.escribir("piezas/suelta.step", "ISO-10303-21; suelta\n");
    let v = p.etapas();
    assert_eq!(hechas(&v), [3, 4]);
    assert_eq!(v["avisos"][0]["codigo"], "pieza_suelta", "{v:#}");
    // Sin conjunto todavía, las piezas son las de piezas/.
    for c in ["conjunto.json", "de_pie.json"] {
        std::fs::remove_file(p.carpeta.join(c)).unwrap();
    }
    let v = p.etapas();
    assert_eq!(hechas(&v), Vec::<i64>::new());
    assert_eq!(
        pendientes(&v, 3).into_keys().collect::<Vec<_>>(),
        ["medir piezas/suelta.step", "se_imprime piezas/suelta.step"]
    );
    assert_eq!(motivos(&v, 4), ["sin_conjunto"]);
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
            (vec![1, 2, 3], (4, "agente")),
            "{nombre}: {v:#}"
        );
        assert_eq!(motivos(&v, 4), ["conjunto_sin_leer"], "{nombre}");
        assert!(
            etapa(&v, 4)["motivos"][0]["texto"]
                .as_str()
                .unwrap()
                .contains(nombre),
            "{v:#}"
        );
        assert_eq!(motivos(&v, 5), ["etapas_antes"], "{nombre}");
        std::fs::remove_file(p.carpeta.join(nombre)).unwrap();
    }
    // Una pieza que ningún otro conjunto nombra puede ser suya: no se da por suelta.
    p.escribir("piezas/pie.step", "ISO-10303-21; pie\n");
    p.escribir("conjunto_pie.json", cortado);
    let v = p.etapas();
    assert_eq!(hechas(&v), [1], "{v:#}");
    assert_eq!(motivos(&v, 3), ["conjunto_sin_leer"], "{v:#}");
    // Los ocultos (la copia de un editor, un «._» de macOS) no son de nadie: se dicen y no frenan.
    std::fs::remove_file(p.carpeta.join("conjunto_pie.json")).unwrap();
    std::fs::remove_file(p.carpeta.join("piezas/pie.step")).unwrap();
    p.escribir("._conjunto.json", "\u{0}basura");
    let v = p.etapas();
    assert_eq!(hechas(&v), [1, 2, 3, 4, 5], "{v:#}");
    assert_eq!(v["avisos"][0]["codigo"], "json_ilegible", "{v:#}");
}

#[test]
fn un_proyecto_sin_pagina_dice_lo_que_hay_en_los_recibos_y_no_pide_vales() {
    let p = Proyecto::sin_pagina("etapas-sin-pagina");
    let v = p.etapas();
    assert_eq!(v["pagina"], Value::Null);
    assert_eq!(toca(&v), (3, "agente"));
    for n in [1, 2, 5] {
        assert_eq!(motivos(&v, n), ["sin_pagina"], "{v:#}");
        assert!(etapa(&v, n).get("apunta").is_none());
    }
    p.con_todos_los_recibos();
    let v = p.etapas();
    assert_eq!((hechas(&v), &v["toca"]), (vec![3, 4], &Value::Null));
}

#[test]
fn una_plantilla_sin_rellenar_o_un_vale_mal_escrito_no_cierran_nada() {
    let p = Proyecto::sin_pagina("etapas-plantilla");
    copiar(&raiz_repo().join("skill/plantilla"), &p.carpeta);
    let v = p.etapas();
    assert_eq!(motivos(&v, 1), ["sin_rellenar", "sin_vale"], "{v:#}");
    assert_eq!(toca(&v), (1, "agente"));
    assert!(
        etapa(&v, 1).get("apunta").is_none(),
        "no approval is asked for on a half-written brief"
    );
    let p = Proyecto::con_pagina("etapas-vales");
    let huella = etapa(&p.etapas(), 1)["huella"]
        .as_str()
        .unwrap()
        .to_string();
    for (linea, motivo) in [
        ("- 1 Encargo: vale", "vale_ilegible"),
        ("- 1 Encargo: vale de Ale", "vale_ilegible"),
        (
            "- 1 Encargo: vale de Ale, ayer, huella HUELLA",
            "vale_ilegible",
        ),
        (
            "- 1 Encargo: vale de , 2026-12-19, huella HUELLA",
            "vale_ilegible",
        ),
        (
            "- 1 Encargo: vale de Ale, 2026-12-19, huella 000000000000",
            "vale_de_otra_version",
        ),
        (
            "- 1 Encargo: sin vale\n- 1 Encargo: vale de Ale, 2026-12-19, huella HUELLA",
            "vale_ilegible",
        ),
        ("", "sin_vale"),
    ] {
        let t = p.leer("PROYECTO.md");
        p.cambiar(
            "PROYECTO.md",
            "- 1 Encargo: sin vale",
            &linea.replace("HUELLA", &huella),
        );
        let v = p.etapas();
        assert_eq!(motivos(&v, 1), [motivo], "{linea:?}: {v:#}");
        p.escribir("PROYECTO.md", &t);
    }
    // Las etapas de recibos no llevan vale: si alguien lo escribe, no cuenta y se dice.
    p.cambiar(
        "PROYECTO.md",
        "- 5 Informe: sin vale",
        "- 3 Piezas: vale de Ale, 2026-12-19, huella 000000000000\n- 5 Informe: sin vale",
    );
    let v = p.etapas();
    assert_eq!(hechas(&v), Vec::<i64>::new());
    assert_eq!(v["avisos"][0]["codigo"], "vale_de_mas", "{v:#}");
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
        "{\"formato\": \"talos-ficha/1\"}\n",
    );
    p.cambiar(
        "conjunto.json",
        "fichas/servo.json",
        "otras/servo_gordo.json",
    );
    assert_eq!(motivos(&p.etapas(), 1), ["vale_de_otra_version"]);
    p.cambiar(
        "conjunto.json",
        "otras/servo_gordo.json",
        "fichas/servo.json",
    );
    assert_eq!(hechas(&p.etapas()), [1, 3, 4]);
    // Un recibo de laminado hecho con otro 3MF cuenta, y se avisa.
    p.escribir("pruebas/otro.3mf", "otro material");
    p.recibo(
        "muslo.se_imprime.json",
        "se_imprime",
        "a_mirar",
        vec![
            p.entrada("pieza", "piezas/muslo.step"),
            p.entrada("proyecto", "pruebas/otro.3mf"),
        ],
    );
    let v = p.etapas();
    assert_eq!(
        v["avisos"][0]["codigo"], "laminado_fuera_del_encargo",
        "{v:#}"
    );
}

/// El texto de los motivos de una etapa, junto.
fn textos(v: &Value, numero: i64) -> String {
    let m = etapa(v, numero)["motivos"].as_array().unwrap();
    m.iter()
        .map(|m| m["texto"].as_str().unwrap())
        .collect::<Vec<_>>()
        .join("\n")
}

#[test]
fn el_vale_del_encargo_cubre_las_subcarpetas() {
    let p = Proyecto::acabado("etapas-subcarpetas");
    for rel in ["encargo/fotos/ref.png", "fichas/medidas/servo.csv"] {
        p.escribir(rel, "la primera");
        let v = p.etapas();
        assert_eq!(motivos(&v, 1), ["vale_de_otra_version"], "{rel}: {v:#}");
        p.dar_vale(1);
        let v = p.etapas();
        assert!(hechas(&v).contains(&1), "{rel}: {v:#}");
        let cubre = etapa(&v, 1)["ficheros"].as_array().unwrap();
        assert!(cubre.contains(&json!(rel)), "{v:#}");
        p.escribir(rel, "la segunda");
        assert_eq!(motivos(&p.etapas(), 1), ["vale_de_otra_version"], "{rel}");
        std::fs::remove_file(p.carpeta.join(rel)).unwrap();
        assert_eq!(motivos(&p.etapas(), 1), ["vale_de_otra_version"], "{rel}");
        p.dar_vale(1);
    }
    // Un enlace que queda dentro del proyecto se lee: cubre lo que hay detrás.
    p.escribir("cad/plano.svg", "v1");
    std::os::unix::fs::symlink("../cad/plano.svg", p.carpeta.join("encargo/plano.svg")).unwrap();
    p.dar_vale(1);
    p.escribir("cad/plano.svg", "v2");
    assert_eq!(motivos(&p.etapas(), 1), ["vale_de_otra_version"]);
}

#[test]
fn lo_que_no_se_puede_leer_del_encargo_se_dice_y_no_se_da_por_bueno() {
    use std::os::unix::fs::{symlink, PermissionsExt};
    let p = Proyecto::acabado("etapas-no-se-lee");
    p.escribir("encargo/foto.png", "foto");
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
            motivos(&v, 1).contains(&"no_se_lee".into()),
            "{nombre}: {v:#}"
        );
        assert!(textos(&v, 1).contains(nombre), "{nombre}: {v:#}");
        assert!(etapa(&v, 1).get("apunta").is_none(), "{nombre}: {v:#}");
        assert_eq!(toca(&v), (1, "agente"), "{nombre}");
        assert!(!hechas(&v).contains(&5), "{nombre}: {v:#}");
    };
    // Enlaces a fuera: a un fichero y a una carpeta.
    symlink(&fuera, c("encargo/plano.txt")).unwrap();
    mira("encargo/plano.txt");
    std::fs::remove_file(c("encargo/plano.txt")).unwrap();
    symlink(p.b.dir.join("carpeta_fuera"), c("encargo/mas")).unwrap();
    mira("encargo/mas");
    std::fs::remove_file(c("encargo/mas")).unwrap();
    // Algo que no es un fichero.
    let fifo = std::ffi::CString::new(c("encargo/tubo").to_str().unwrap()).unwrap();
    // SAFETY: una ruta terminada en nulo, de una carpeta de esta prueba.
    assert_eq!(unsafe { libc::mkfifo(fifo.as_ptr(), 0o600) }, 0);
    mira("encargo/tubo");
    std::fs::remove_file(c("encargo/tubo")).unwrap();
    assert_eq!(hechas(&p.etapas()), [1, 2, 3, 4, 5]);
    // Sin permiso, un fichero y una carpeta (a root no le falta ninguno).
    // SAFETY: `geteuid` no toca nada.
    if unsafe { libc::geteuid() } != 0 {
        let permiso = |rel: &str, modo: u32| {
            std::fs::set_permissions(c(rel), std::fs::Permissions::from_mode(modo)).unwrap()
        };
        permiso("encargo/foto.png", 0o000);
        mira("encargo/foto.png");
        permiso("encargo/foto.png", 0o644);
        std::fs::create_dir_all(c("encargo/cerrada")).unwrap();
        permiso("encargo/cerrada", 0o000);
        mira("encargo/cerrada");
        permiso("encargo/cerrada", 0o755);
    }
    assert_eq!(hechas(&p.etapas()), [1, 2, 3, 4, 5]);
    // El informe por un enlace a fuera está, pero no se lee: no es que falte.
    std::fs::rename(c("INFORME.md"), p.b.dir.join("INFORME.md")).unwrap();
    symlink(p.b.dir.join("INFORME.md"), c("INFORME.md")).unwrap();
    let v = p.etapas();
    assert_eq!(motivos(&v, 5)[0], "no_se_lee", "{v:#}");
    assert!(textos(&v, 5).contains("INFORME.md"), "{v:#}");
    std::fs::rename(p.b.dir.join("INFORME.md"), c("INFORME.md")).unwrap();
    // La carpeta entera por un enlace a fuera.
    std::fs::rename(c("encargo"), p.b.dir.join("encargo_fuera")).unwrap();
    symlink(p.b.dir.join("encargo_fuera"), c("encargo")).unwrap();
    mira("encargo");
}

#[test]
fn no_se_pide_ni_se_acepta_un_vale_sobre_ficheros_que_faltan() {
    let p = Proyecto::acabado("etapas-faltan");
    for (rel, numero) in [
        ("fichas/servo.json", 1),
        ("proyecto.3mf", 1),
        ("piezas/muslo.step", 2),
    ] {
        let antes = p.leer(rel);
        std::fs::remove_file(p.carpeta.join(rel)).unwrap();
        let v = p.etapas();
        assert!(
            motivos(&v, numero).contains(&"falta_fichero".into()),
            "{rel}: {v:#}"
        );
        assert!(textos(&v, numero).contains(rel), "{rel}: {v:#}");
        assert!(etapa(&v, numero).get("apunta").is_none(), "{rel}: {v:#}");
        assert_eq!(toca(&v), (numero, "agente"), "{rel}");
        p.escribir(rel, &antes);
        assert_eq!(hechas(&p.etapas()), [1, 2, 3, 4, 5], "{rel}");
    }
    // Antes de que haya conjunto, los que nombra la página.
    std::fs::remove_file(p.carpeta.join("conjunto.json")).unwrap();
    std::fs::remove_file(p.carpeta.join("fichas/servo.json")).unwrap();
    let v = p.etapas();
    assert!(motivos(&v, 1).contains(&"falta_fichero".into()), "{v:#}");
    assert!(textos(&v, 1).contains("fichas/servo.json"), "{v:#}");
    // Y sin ningún 3MF, aunque nadie lo nombre: no hay con qué laminar.
    std::fs::remove_file(p.carpeta.join("proyecto.3mf")).unwrap();
    p.cambiar("PROYECTO.md", "`proyecto.3mf`", "el de siempre");
    p.escribir("fichas/servo.json", "{\"formato\": \"talos-ficha/1\"}\n");
    let v = p.etapas();
    assert!(motivos(&v, 1).contains(&"sin_3mf".into()), "{v:#}");
    // En otra carpeta también vale, si la página dice cuál es: lo cubre el vale.
    p.escribir("laminador/mio.3mf", "3mf");
    p.cambiar("PROYECTO.md", "el de siempre", "`laminador/mio.3mf`");
    let v = p.etapas();
    assert_eq!(motivos(&v, 1), ["vale_de_otra_version"], "{v:#}");
    let cubre = etapa(&v, 1)["ficheros"].as_array().unwrap();
    assert!(cubre.contains(&json!("laminador/mio.3mf")), "{v:#}");
}

#[test]
fn lo_que_se_lee_del_encargo_tiene_un_tope_y_se_dice() {
    let p = Proyecto::acabado("etapas-tope");
    p.escribir("encargo/a.txt", "cabe");
    std::fs::File::create(p.carpeta.join("encargo/video.mp4"))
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
    assert_eq!(motivos(&v, 1)[0], "no_se_lee", "{v:#}");
    let t = textos(&v, 1);
    assert!(
        t.contains("encargo/video.mp4") && t.contains("3072 MiB") && t.contains("256 MiB"),
        "{t}"
    );
    assert!(!t.contains("a.txt"), "{t}");
    std::fs::remove_file(p.carpeta.join("encargo/video.mp4")).unwrap();
    assert_eq!(motivos(&p.etapas(), 1), ["vale_de_otra_version"]);
    // Y en número de ficheros.
    for i in 0..1001 {
        p.escribir(&format!("encargo/muchas/{i:04}.png"), "x");
    }
    let v = p.etapas();
    assert_eq!(motivos(&v, 1)[0], "no_se_lee", "{}", textos(&v, 1));
    assert!(textos(&v, 1).contains("1000 files"), "{}", textos(&v, 1));
}

#[test]
fn una_pagina_que_no_se_lee_no_es_un_proyecto_sin_pagina() {
    let p = Proyecto::con_pagina("etapas-pagina-mala");
    p.con_todos_los_recibos();
    let buena = p.leer("PROYECTO.md");
    let ruta = p.carpeta.join("PROYECTO.md");
    let mira = |dice: &str| {
        let v = p.etapas();
        assert_eq!(v["pagina"], "PROYECTO.md", "{dice}");
        for n in [1, 2, 5] {
            assert_eq!(motivos(&v, n), ["pagina_sin_leer"], "{dice}: {v:#}");
        }
        assert!(textos(&v, 1).contains(dice), "{dice}: {}", textos(&v, 1));
        assert_eq!(
            (hechas(&v), toca(&v)),
            (vec![3, 4], (1, "agente")),
            "{dice}"
        );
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
    std::fs::rename(&ruta, p.b.dir.join("PROYECTO.md")).unwrap();
    std::os::unix::fs::symlink(p.b.dir.join("PROYECTO.md"), &ruta).unwrap();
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
    assert_eq!(v["carpeta_estado"], Value::Null);
    assert_eq!(hechas(&v), Vec::<i64>::new());
    assert!(
        pendientes(&v, 4).values().all(|m| m == "sin_contrastar"),
        "{v:#}"
    );
    assert!(!p.b.estado.exists());
}

#[test]
fn el_uso_mal_puesto_se_dice_y_etapas_es_un_nombre_reservado() {
    let p = Proyecto::sin_pagina("etapas-uso");
    for args in [
        vec!["etapas"],
        vec!["etapas", "no/existe"],
        vec!["etapas", ".", "otra"],
    ] {
        let s = p.b.talos(&args);
        assert_eq!(
            (s.codigo, &s.json["codigo"]),
            (3, &json!("uso_incorrecto")),
            "{args:?}"
        );
    }
    assert!(talos_contrato::declaracion::NOMBRES_RESERVADOS.contains(&"etapas"));
}

#[test]
fn la_pagina_de_la_plantilla_cabe_en_60_lineas_y_una_mas_larga_se_avisa() {
    let p = Proyecto::con_pagina("etapas-larga");
    let t = p.leer("PROYECTO.md");
    assert!(t.lines().count() <= 60, "{}", t.lines().count());
    p.escribir("PROYECTO.md", &(t + &"- otra cosa probada\n".repeat(40)));
    let v = p.etapas();
    assert_eq!(v["avisos"][0]["codigo"], "pagina_larga", "{v:#}");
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
        let entero = conjuntos::uno(&v, "conjunto").unwrap().valor;
        (
            conjuntos::lista(&v).unwrap(),
            conjuntos::recibos_de(&v, "conjunto").unwrap(),
            entero,
        )
    };
    let antes = sirve();
    copiar(&raiz_repo().join("skill/plantilla"), &p.carpeta);
    assert!(p.carpeta.join("PROYECTO.md").is_file() && p.carpeta.join("etapas").is_dir());
    assert_eq!(sirve(), antes);
}

/// D-120: lo que cambió quien pidió un recibo, con su valor y el de serie, en un aviso por recibo y solo cuando lo hay.
#[test]
fn lo_que_no_es_de_serie_se_dice_en_un_aviso_por_recibo_y_solo_cuando_lo_hay() {
    let p = Proyecto::con_pagina("vara");
    let movidos = |v: &Value| -> Vec<String> {
        let avisos = v["avisos"].as_array().unwrap().iter();
        avisos
            .filter(|a| a["codigo"] == "no_de_serie")
            .map(|a| a["texto"].as_str().unwrap().to_string())
            .collect()
    };
    p.con_todos_los_recibos();
    let v = p.etapas();
    assert_eq!(movidos(&v), Vec::<String>::new());
    // Ni una frase fija que sale siempre y nadie lee.
    assert!(
        !v["no_comprobado"].to_string().contains("margen_minimo"),
        "{v:#}"
    );

    // Un `se_imprime` con ajustes cambiados, una regla relajada y su fichero de aceptados.
    p.escribir("reglas.json", "{}");
    p.escribir("aceptados.json", "{}");
    let relajada = "REGLAS CAMBIADAS: hueco_min 0,4 → 0,35 mm (a mano; relajada y aceptada)";
    p.recibo_con(
        "muslo.se_imprime.json",
        "se_imprime",
        "a_mirar",
        vec![
            p.entrada("pieza", "piezas/muslo.step"),
            p.entrada("proyecto", "proyecto.3mf"),
            p.entrada("reglas", "reglas.json"),
            p.entrada("aceptados", "aceptados.json"),
        ],
        |r| {
            r["datos"] = json!({
                "laminado": { "cambios": { "wall_loops": { "nuevo": "3", "proyecto": "2" } } },
                "puerta": { "reglas_cambiadas": [relajada] }
            })
        },
    );
    // Detrás, `simula` con otro margen y el paso de serie dicho a mano; `aguanta`, con una tabla propia y otro coeficiente.
    let toque = |de: Value| {
        move |r: &mut Value| {
            for (k, x) in de.as_object().unwrap() {
                r["umbrales"][k] = json!({ "valor": x, "unidad": "x", "origen": "peticion" });
            }
        }
    };
    let cargas = p.entrada("cargas", "cargas/conjunto.json");
    let sha = cargas["sha256"].clone();
    p.recibo_con(
        "conjunto.simula.json",
        "simula",
        "pasa",
        p.con_las_piezas(p.entradas_del_conjunto("conjunto"), &["medida"]),
        |r| {
            toque(json!({ "margen_minimo": 1.5, "paso_grados": 5.0 }))(r);
            r["datos"] = json!({ "cargas": { "ruta": "salida/cargas.json", "sha256": sha } });
        },
    );
    p.escribir("materiales.json", "{\"formato\": \"talos-materiales/1\"}");
    let mut entradas = p.con_las_piezas(
        p.entradas_del_conjunto("conjunto"),
        &["medida", "impresion"],
    );
    entradas.extend([
        cargas,
        p.entrada("simulacion", "recibos/conjunto.simula.json"),
        p.entrada("materiales", "materiales.json"),
    ]);
    p.recibo_con(
        "conjunto.aguanta.json",
        "aguanta",
        "a_mirar",
        entradas,
        toque(json!({ "coeficiente_min": 0.1 })),
    );
    let avisos = movidos(&p.etapas());
    assert_eq!(avisos.len(), 3, "{avisos:#?}");
    for (recibo, dice) in [
        (
            "recibos/muslo.se_imprime.json",
            vec![
                "`cambios` wall_loops: 3 (the project's, 2)",
                "`reglas` reglas.json (default, those of the command): REGLAS CAMBIADAS: hueco_min 0,4 → 0,35 mm",
                "`aceptados` aceptados.json (default, none)",
            ],
        ),
        (
            "recibos/conjunto.simula.json",
            vec!["`margen_minimo` 1.5 (default, 2)"],
        ),
        (
            "recibos/conjunto.aguanta.json",
            vec![
                "`coeficiente_min` 0.1 (default, 1)",
                "`materiales` materiales.json (default, that of the command: PLA and PETG",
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
        assert!(!texto.contains("paso_grados"), "{texto}");
    }
    // Un recibo que no cuenta no da aviso: ya tiene su motivo.
    p.cambiar("conjunto.json", "muslo", "muslo_b");
    assert!(
        movidos(&p.etapas())
            .iter()
            .all(|t| t.starts_with("recibos/muslo")),
        "{:#?}",
        movidos(&p.etapas())
    );
}
