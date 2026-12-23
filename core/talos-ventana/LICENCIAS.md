# Licences of the `talos-ventana` libraries

What this crate uses directly. Each licence was read in the file that the published package ships (a copy from
`~/.cargo/registry/src/…/<package>-<version>/`), not only in the `license` field of its `Cargo.toml`. The versions of the
four new ones are pinned with `=` in `Cargo.toml`. All are MIT or «MIT OR Apache-2.0».

## New in the workspace with this crate

| Library | Version | Licence read (file) | What for |
|---|---|---|---|
| `httparse` | 1.10.1 | MIT OR Apache-2.0 (`LICENSE-MIT`, `LICENSE-APACHE`) | Reading the request line and the HTTP/1.1 headers, without allocating memory and with a cap on headers. |
| `signal-hook` | 0.4.6 (no default features; only `iterator`) | MIT OR Apache-2.0 (`LICENSE-MIT`, `LICENSE-APACHE`) | Receiving SIGTERM and SIGINT on a thread and exiting with 0. |
| `signal-hook-registry` | 1.4.8 | MIT OR Apache-2.0 (`LICENSE-MIT`, `LICENSE-APACHE`) | Brought in by `signal-hook`: registry of the handlers. |
| `errno` | 0.3.15 | MIT OR Apache-2.0 (`LICENSE-MIT`, `LICENSE-APACHE`) | Brought in by `signal-hook-registry`. |
| `getrandom` | 0.4.3 | MIT OR Apache-2.0 (`LICENSE-MIT`, `LICENSE-APACHE`) | The 32 random bytes of the key of each start (system generator). It was already in `Cargo.lock` (brought in by `ahash`, from `jsonschema`); now it is a direct dependency. |

## Already in the workspace

| Library | Version | Licence read (file) | What for |
|---|---|---|---|
| `serde` | 1.0.229 | MIT OR Apache-2.0 (`LICENSE-MIT`, `LICENSE-APACHE`) | Reading a JSON while rejecting repeated keys (the cross-check). |
| `serde_json` | 1.0.154 | MIT OR Apache-2.0 (`LICENSE-MIT`, `LICENSE-APACHE`) | Reading and writing the JSON files. |
| `sha2` | 0.10.9 | MIT OR Apache-2.0 (`LICENSE-MIT`, `LICENSE-APACHE`) | The sha256 fingerprints of files read in chunks. |
| `libc` | 0.2.191 | MIT OR Apache-2.0 (`LICENSE-MIT`, `LICENSE-APACHE`) | The `O_PATH`, `O_DIRECTORY` and `O_CLOEXEC` flags when opening the folders, and the SIGTERM and SIGINT numbers; `kill` in the tests. No `unsafe` in the crate (only in the tests, for `kill`). |
| `jsonschema` (tests only) | 0.63.2 | MIT (`LICENSE`) | Validating each real response against `contracts/ventana/*.schema.json`. |

And the repo's own crates: `talos-contrato` and `talos-nucleo` (opening beneath a folder, command catalogue, path and
fingerprint utilities).
