//! What goes wrong is in the short receipt. For every list that a declaration of `contracts/commands/` shortens, a row
//! that fails for each of the reasons there are stays whole, and the ones that pass go out. The names are written by hand:
//! if a declaration, or the words of a verdict, changed on one side only, a failure would go out as one more that passes.

use std::collections::BTreeSet;

use serde_json::{json, Value};
use talos_contrato::corto::en_corto;
use talos_contrato::declaracion::{Catalogo, Orden};

const NOT_A_PASS: [&str; 4] = ["to_review", "fails", "not_evaluable", "rejected"];

/// (command, list, a row that passes, rows that do not).
fn lists() -> Vec<(&'static str, &'static str, Value, Vec<Value>)> {
    let screw = json!({ "connection": "t1", "clamped": true, "aligned": true, "holes": [{ "goes_through": true }],
        "length": { "goes_in": true }, "thread": null });
    let with = |changes: Value| {
        let mut row = screw.clone();
        row.as_object_mut()
            .unwrap()
            .extend(changes.as_object().unwrap().clone());
        row
    };
    vec![
        (
            "fits",
            "connections",
            screw.clone(),
            vec![
                with(json!({ "clamped": false })),
                with(json!({ "clamped": null })),
                with(json!({ "aligned": false })),
                with(json!({ "holes": [{ "goes_through": true }, { "goes_through": false }] })),
                with(json!({ "length": { "goes_in": false } })),
                with(json!({ "thread": { "goes_in": false } })),
            ],
        ),
        (
            "fits",
            "assembly_steps",
            json!({ "step": "p1", "free": true }),
            vec![json!({ "step": "p2", "free": false })],
        ),
        (
            "holds",
            "connections",
            json!({ "connection": "t1", "demand": 4, "safety_factor": 3 }),
            vec![
                json!({ "connection": "t2", "demand": 4, "safety_factor": 1.9 }),
                json!({ "connection": "t3", "demand": 4, "safety_factor": null }),
                json!({ "connection": "t4", "demand": 4, "safety_factor": 3, "not_calculated": "why" }),
                json!({ "connection": "t5", "demand": 0, "not_calculated": "why" }),
            ],
        ),
        (
            "holds",
            "sections",
            json!({ "part": "a", "safety_factor": 3 }),
            vec![
                json!({ "part": "b", "safety_factor": 1.9 }),
                json!({ "part": "c", "safety_factor": null }),
            ],
        ),
        (
            "holds",
            "cases",
            json!({ "id": "c1" }),
            vec![json!({ "type": "hold" })],
        ),
        (
            "simulate",
            "masses",
            json!({ "id": "a", "mass_g": 12.5 }),
            vec![json!({ "id": "b", "mass_g": null }), json!({ "id": "c" })],
        ),
    ]
}

/// Long enough for the short receipt to gain something by leaving it out.
fn long(mut row: Value, n: usize) -> Value {
    row["note"] = json!(format!("{n} {}", "x".repeat(300)));
    row
}

/// Of the version of the declaration: with another one nothing is shortened, and these tests would look at nothing.
fn receipt(command: &Orden, data: Value) -> Value {
    let d = &command.declaracion;
    json!({
        "format": "talos-receipt/1", "command": d.nombre, "command_version": d.version, "job_id": "a".repeat(64),
        "verdict": "fails", "code": "x", "message": "x", "complete": true, "inputs": [], "tools": [],
        "thresholds": { "min_safety_factor": { "value": 2, "origin": "proposal" } },
        "scope": { "measured_on": "nothing", "does_not_cover": [] }, "context": { "seconds": 1 }, "data": data
    })
}

fn at(path: &str, value: Value) -> Value {
    path.rsplit('.').fold(value, |v, k| json!({ k: v }))
}

#[test]
fn a_row_that_does_not_pass_stays_in_the_short_receipt_of_every_command() {
    let catalogue = Catalogo::cargar(None).unwrap();
    for (command, list, passes, mut wrong) in lists() {
        // Whatever its fields say, a verdict that is not a pass anywhere inside keeps the row.
        for verdict in NOT_A_PASS {
            let mut row = passes.clone();
            row["detail"] = json!([{ "level": verdict }]);
            wrong.push(row);
        }
        for bad in wrong {
            let good: Vec<Value> = (0..3).map(|n| long(passes.clone(), n)).collect();
            let bad = long(bad, 9);
            let rows = [&good[..], std::slice::from_ref(&bad)].concat();
            let declared = catalogue.buscar(command).unwrap();
            let short = en_corto(
                &receipt(declared, at(list, json!(rows))),
                Some(declared),
                json!({}),
            );
            let left = &short["data"][list];
            assert_eq!(left["rows"], json!([bad]), "{command}, {list}");
            assert_eq!((&left["to_detail"], &left["total"]), (&json!(3), &json!(4)));
        }
    }
}

#[test]
fn a_part_that_is_left_out_stays_if_something_inside_does_not_pass() {
    let mut looked = 0;
    for command in Catalogo::cargar(None).unwrap().ordenes() {
        let declared = serde_json::to_value(&command.declaracion).unwrap();
        for path in declared["short"]["to_detail"]
            .as_array()
            .into_iter()
            .flatten()
        {
            let path = path.as_str().unwrap();
            let left_of = |verdict: &str| {
                let part = json!([long(json!({ "level": verdict }), 0)]);
                let short = en_corto(
                    &receipt(command, at(path, part.clone())),
                    Some(command),
                    json!({}),
                );
                let left = path.split('.').fold(&short["data"], |v, k| &v[k]);
                (left.clone(), part)
            };
            let name = &command.declaracion.nombre;
            assert_eq!(
                left_of("passes").0,
                Value::Null,
                "{name}, {path}: it is not left out"
            );
            for verdict in NOT_A_PASS {
                let (left, part) = left_of(verdict);
                assert_eq!(left, part, "{name}, {path}");
                looked += 1;
            }
        }
    }
    assert!(looked > 0);
}

/// A list that a declaration begins to shorten has to have its rows here.
#[test]
fn every_list_that_is_shortened_is_looked_at() {
    let mut declared = BTreeSet::new();
    for command in Catalogo::cargar(None).unwrap().ordenes() {
        let d = serde_json::to_value(&command.declaracion).unwrap();
        for list in d["short"]["rows"].as_object().into_iter().flatten() {
            declared.insert((command.declaracion.nombre.clone(), list.0.clone()));
        }
    }
    let here: BTreeSet<_> = lists()
        .iter()
        .map(|(c, l, ..)| (c.to_string(), l.to_string()))
        .collect();
    assert_eq!(declared, here);
}
