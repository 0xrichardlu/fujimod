//! Apply byte edits to an update file and reseal its sums.
//!
//! ```text
//! fujimod-firmware-patch --input IN.DAT --output OUT.DAT
//!     [--edits EDITS.json]...              {"emu_edits": [{address, old, new}], "raw_edits": [{offset, old, new}]}
//!     [--replace-stream OFFSET=DECODED]... whole decoded contents of the stream at a file offset
//!     [--load-address OFFSET=ADDRESS]...   load address of a stream without an inner header
//! ```
//!
//! Numbers are hexadecimal with or without `0x`; `old` and `new` are hexadecimal bytes.
use std::path::PathBuf;
use std::process::ExitCode;

use fujimod_firmware::{ByteEdit, UpdatePatch, patch_update, sha256, update_sums};
use serde_json::Value;

type Failure = Box<dyn std::error::Error>;

fn number(text: &str) -> Result<u64, Failure> {
    Ok(u64::from_str_radix(text.trim_start_matches("0x"), 16)
        .map_err(|error| format!("bad number {text:?}: {error}"))?)
}

fn bytes(text: &str) -> Result<Vec<u8>, Failure> {
    if !text.len().is_multiple_of(2) {
        return Err(format!("odd-length hexadecimal {text:?}").into());
    }
    (0..text.len())
        .step_by(2)
        .map(|at| {
            u8::from_str_radix(&text[at..at + 2], 16)
                .map_err(|error| format!("bad hexadecimal: {error}").into())
        })
        .collect()
}

fn edits(list: Option<&Value>, key: &str) -> Result<Vec<ByteEdit>, Failure> {
    let Some(list) = list else {
        return Ok(Vec::new());
    };
    let list = list.as_array().ok_or("edit list is not an array")?;
    list.iter()
        .map(|edit| {
            let field = |name: &str| {
                edit.get(name)
                    .ok_or_else(|| format!("edit without {name}: {edit}"))
            };
            Ok(ByteEdit {
                at: field(key)?
                    .as_u64()
                    .ok_or_else(|| format!("{key} is not a number: {edit}"))?,
                old: bytes(field("old")?.as_str().ok_or("old is not a string")?)?,
                new: bytes(field("new")?.as_str().ok_or("new is not a string")?)?,
            })
        })
        .collect()
}

fn pair(text: &str) -> Result<(&str, &str), Failure> {
    Ok(text
        .split_once('=')
        .ok_or_else(|| format!("expected OFFSET=VALUE, got {text:?}"))?)
}

fn run() -> Result<(), Failure> {
    let mut input = None;
    let mut output = None;
    let mut patch = UpdatePatch::default();
    let mut arguments = std::env::args().skip(1);
    while let Some(flag) = arguments.next() {
        let value = arguments
            .next()
            .ok_or_else(|| format!("{flag} needs a value"))?;
        match flag.as_str() {
            "--input" => input = Some(PathBuf::from(value)),
            "--output" => output = Some(PathBuf::from(value)),
            "--edits" => {
                let file: Value = serde_json::from_slice(&std::fs::read(&value)?)?;
                patch
                    .loaded
                    .extend(edits(file.get("emu_edits"), "address")?);
                patch.raw.extend(edits(file.get("raw_edits"), "offset")?);
            }
            "--replace-stream" => {
                let (offset, path) = pair(&value)?;
                patch
                    .replacements
                    .push((number(offset)?, std::fs::read(path)?));
            }
            "--load-address" => {
                let (offset, address) = pair(&value)?;
                patch
                    .load_addresses
                    .push((number(offset)?, number(address)?));
            }
            _ => return Err(format!("unknown flag {flag}").into()),
        }
    }
    let input = input.ok_or("--input is required")?;
    let output = output.ok_or("--output is required")?;
    let source = std::fs::read(&input)?;
    let (patched, streams) = patch_update(&source, &patch)?;
    for stream in streams {
        println!(
            "stream {:#x}: {} edits, packed {:#x} -> {:#x} of {:#x}{}",
            stream.offset,
            stream.edits,
            stream.packed_before,
            stream.packed_after,
            stream.room,
            if stream.reencoded {
                " (encoded afresh)"
            } else {
                ""
            },
        );
    }
    for sum in update_sums(&patched)? {
        if !sum.matches() {
            return Err(format!("sum {} does not match after resealing", sum.name).into());
        }
    }
    std::fs::write(&output, &patched)?;
    println!("wrote {} sha256 {}", output.display(), sha256(&patched));
    Ok(())
}

fn main() -> ExitCode {
    match run() {
        Ok(()) => ExitCode::SUCCESS,
        Err(error) => {
            eprintln!("fujimod-firmware-patch: {error}");
            ExitCode::FAILURE
        }
    }
}
