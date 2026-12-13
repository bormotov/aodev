# Rust development

- Everything runs from the repository root: `cargo build`, `cargo test --workspace`, `cargo xtask ...`.
- The root `Cargo.toml` is a virtual workspace. Members: `rs/crates/*` and `rs/xtask`.
  `edition`, `rust-version`, `publish` and lints are defined once in `[workspace.package]` and
  `[workspace.lints]`; crates inherit them (`edition.workspace = true`, `[lints] workspace = true`).
- Shared dependency versions go in `[workspace.dependencies]`; crates use `dep.workspace = true`.
- The toolchain is pinned in `rust-toolchain.toml` (currently `stable`; pin a concrete version when
  work starts in earnest).
- Quality gates: `cargo fmt --all --check` and
  `cargo clippy --workspace --all-targets -- -D warnings`. `unsafe_code` is forbidden workspace-wide.
- Optional tools, installed per developer with `cargo install --locked`: `cargo-nextest` (faster test
  runner; doctests still need `cargo test --doc`), `cargo-deny` (licences, advisories, duplicate
  versions; run `cargo deny init` to create `deny.toml`), `bacon` or `cargo-watch`.
- Crate dependency direction mirrors Python: `server` -> `core`, `inference`, `store`; the rest -> `core`;
  `core` depends on no other crate here and on no web/DB/inference SDK.
- The cluster implements the same `api/openapi.yaml` and must pass the same `api/conformance/` suite.
  Do not port Python internals 1:1; port behaviour as defined by the contract and specs.
- API types on the Rust side should be generated from the contract, not hand-written.
- Build one component with `cargo build -p aodev-server --release`.
