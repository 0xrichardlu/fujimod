//! Byte edits to an update file's method-4 streams and the bytes between them.
use crate::{Error, decompress, encode, invert, recompress, reseal_update_sums, scan};

/// Replace `old` with `new` (the same length) at `at`.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ByteEdit {
    pub at: u64,
    pub old: Vec<u8>,
    pub new: Vec<u8>,
}

/// Everything to change in one update file. Offsets are into the decoded (inverted) file.
#[derive(Debug, Clone, Default)]
pub struct UpdatePatch {
    /// Edits by the address a stream is loaded at.
    pub loaded: Vec<ByteEdit>,
    /// Edits to bytes outside every stream, by file offset.
    pub raw: Vec<ByteEdit>,
    /// Whole decoded contents for the streams at these file offsets, applied before `loaded`.
    pub replacements: Vec<(u64, Vec<u8>)>,
    /// Load addresses for streams without an inner header, by file offset.
    pub load_addresses: Vec<(u64, u64)>,
}

/// How one changed stream was written back.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct PatchedStream {
    pub offset: u64,
    pub edits: usize,
    pub packed_before: u64,
    pub packed_after: u64,
    /// Bytes available up to the next stream or the end of the filler after the last one.
    pub room: u64,
    /// Whether retaining the original matches did not fit and every token was chosen afresh.
    pub reencoded: bool,
}

#[derive(Debug, thiserror::Error, PartialEq, Eq)]
pub enum PatchError {
    #[error(transparent)]
    Firmware(#[from] Error),
    #[error("edit at {at:#x}: old and new differ in length ({old} and {new} bytes)")]
    Length { at: u64, old: usize, new: usize },
    #[error("edit at {at:#x}: the bytes there are not the expected old bytes")]
    OldBytes { at: u64 },
    #[error("edit at {at:#x} lies in no stream with a known load address")]
    Unplaced { at: u64 },
    #[error("edit at {at:#x} falls in two streams")]
    Ambiguous { at: u64 },
    #[error("raw edit at {at:#x} overlaps the stream at {stream:#x}")]
    InsideStream { at: u64, stream: u64 },
    #[error("no stream at {offset:#x}")]
    NoStream { offset: u64 },
    #[error("replacement for the stream at {offset:#x} has {actual} bytes, expected {expected}")]
    ReplacementSize {
        offset: u64,
        actual: usize,
        expected: usize,
    },
    #[error("stream at {offset:#x} packs to {packed:#x} bytes, only {room:#x} available")]
    TooBig { offset: u64, packed: u64, room: u64 },
}

fn apply(bytes: &mut [u8], at: u64, offset: usize, edit: &ByteEdit) -> Result<(), PatchError> {
    if edit.old.len() != edit.new.len() {
        return Err(PatchError::Length {
            at,
            old: edit.old.len(),
            new: edit.new.len(),
        });
    }
    let end = offset + edit.old.len();
    if bytes.get(offset..end) != Some(&edit.old[..]) {
        return Err(PatchError::OldBytes { at });
    }
    bytes[offset..end].copy_from_slice(&edit.new);
    Ok(())
}

/// Apply `patch` to the update file `source` and reseal its sums.
///
/// Each changed stream is recompressed keeping its original matches; when that no longer
/// fits before the next stream, it is encoded afresh with [`encode`]. The bytes the shorter
/// stream frees are filled with the filler byte that precedes the next stream.
pub fn patch_update(
    source: &[u8],
    patch: &UpdatePatch,
) -> Result<(Vec<u8>, Vec<PatchedStream>), PatchError> {
    let streams = scan(source);
    let mut data = invert(source);
    let stream_end = |offset: usize, packed: u32| offset + packed as usize + 12;

    for edit in &patch.raw {
        let at = edit.at as usize;
        for stream in &streams {
            let end = stream_end(stream.offset, stream.compression.packed_size);
            if at < end && at + edit.old.len() > stream.offset {
                return Err(PatchError::InsideStream {
                    at: edit.at,
                    stream: stream.offset as u64,
                });
            }
        }
        apply(&mut data, edit.at, at, edit)?;
    }

    let named = patch.replacements.iter().map(|(offset, _)| *offset);
    for offset in named.chain(patch.load_addresses.iter().map(|(offset, _)| *offset)) {
        if !streams.iter().any(|stream| stream.offset as u64 == offset) {
            return Err(PatchError::NoStream { offset });
        }
    }

    let mut placed = vec![false; patch.loaded.len()];
    let mut report = Vec::new();
    for stream in &streams {
        let offset = stream.offset as u64;
        let mut decoded = stream.decoded.clone();
        let mut edits = 0;
        if let Some((_, replacement)) = patch.replacements.iter().find(|(at, _)| *at == offset) {
            if replacement.len() != decoded.len() {
                return Err(PatchError::ReplacementSize {
                    offset,
                    actual: replacement.len(),
                    expected: decoded.len(),
                });
            }
            edits += replacement
                .iter()
                .zip(&decoded)
                .filter(|(a, b)| a != b)
                .count();
            decoded.clone_from(replacement);
        }
        let base = stream
            .header
            .as_ref()
            .map(|header| header.base)
            .or_else(|| {
                patch
                    .load_addresses
                    .iter()
                    .find(|(at, _)| *at == offset)
                    .map(|&(_, base)| base)
            });
        if let Some(base) = base {
            let end = base + decoded.len() as u64;
            for (index, edit) in patch.loaded.iter().enumerate() {
                if edit.at < base || edit.at >= end {
                    continue;
                }
                if placed[index] {
                    return Err(PatchError::Ambiguous { at: edit.at });
                }
                placed[index] = true;
                apply(&mut decoded, edit.at, (edit.at - base) as usize, edit)?;
                edits += 1;
            }
        }
        if edits == 0 {
            continue;
        }
        let end = stream_end(stream.offset, stream.compression.packed_size);
        let next = streams
            .iter()
            .map(|other| other.offset)
            .filter(|&other| other > stream.offset)
            .min()
            .unwrap_or_else(|| {
                let fill = data[end];
                end + data[end..].iter().take_while(|&&byte| byte == fill).count()
            });
        let original = &data[stream.offset..end];
        let mut packed = recompress(original, &decoded)?;
        let reencoded = stream.offset + packed.len() > next;
        if reencoded {
            packed = encode(original, &decoded)?;
        }
        let room = (next - stream.offset) as u64;
        if packed.len() as u64 > room {
            return Err(PatchError::TooBig {
                offset,
                packed: packed.len() as u64,
                room,
            });
        }
        debug_assert_eq!(decompress(&packed)?.0, decoded);
        let fill = data[next - 1];
        let written = stream.offset + packed.len();
        data[stream.offset..written].copy_from_slice(&packed);
        data[written..end.max(written)].fill(fill);
        report.push(PatchedStream {
            offset,
            edits,
            packed_before: (end - stream.offset) as u64,
            packed_after: packed.len() as u64,
            room,
            reencoded,
        });
    }
    if let Some(index) = placed.iter().position(|&done| !done) {
        return Err(PatchError::Unplaced {
            at: patch.loaded[index].at,
        });
    }
    let mut output = invert(&data);
    reseal_update_sums(&mut output)?;
    Ok((output, report))
}
