//! A method-4 encoder that chooses every token afresh, for replacements that no longer fit
//! their stream when only the original matches are retained.
use crate::recompress::{LONGEST_LITERAL, Piece, pack};
use crate::{Result, decompress, header_value};

/// The farthest a back reference reaches.
const LONGEST_DISTANCE: usize = 2047;
/// The most bytes one back reference copies.
const LONGEST_MATCH: usize = 15;
/// Candidate positions compared per byte before the search gives up.
const SEARCH_STEPS: usize = 1024;

/// Encode `replacement` as a new method-4 stream with the header of `source`.
///
/// The parse minimizes the encoded size over literal runs and back references. Like every
/// stock stream, no back reference overlaps the bytes it produces (its length never exceeds
/// its distance), and every token lies inside one 0x4000-byte page.
pub fn encode(source: &[u8], replacement: &[u8]) -> Result<Vec<u8>> {
    let (_, original) = decompress(source)?;
    header_value(
        0,
        "replacement size",
        replacement.len() as u64,
        original.unpacked_size.into(),
    )?;
    pack(source, &parse(replacement), replacement)
}

/// For each position, the longest earlier non-overlapping copy of the bytes there and its
/// distance, found through hash chains of three-byte prefixes.
fn longest_matches(data: &[u8]) -> Vec<(usize, usize)> {
    let mut found = vec![(0, 0); data.len()];
    let mut head = vec![usize::MAX; 1 << 16];
    let mut previous = vec![usize::MAX; data.len()];
    for at in 0..data.len().saturating_sub(2) {
        let hash = (u32::from(data[at]).wrapping_mul(2_654_435_761)
            ^ (u32::from(data[at + 1]) << 8)
            ^ u32::from(data[at + 2]).wrapping_mul(40_503)) as usize
            & 0xffff;
        let mut candidate = head[hash];
        let mut steps = 0;
        let mut best = (0, 0);
        while candidate != usize::MAX && at - candidate <= LONGEST_DISTANCE && steps < SEARCH_STEPS
        {
            let distance = at - candidate;
            let cap = LONGEST_MATCH.min(distance).min(data.len() - at);
            let length = (0..cap)
                .take_while(|&n| data[candidate + n] == data[at + n])
                .count();
            if length > best.0 {
                best = (length, distance);
                if length == LONGEST_MATCH {
                    break;
                }
            }
            candidate = previous[candidate];
            steps += 1;
        }
        previous[at] = head[hash];
        head[hash] = at;
        found[at] = best;
    }
    found
}

/// The pieces of the smallest encoding, by dynamic programming from the end.
fn parse(data: &[u8]) -> Vec<Piece> {
    let n = data.len();
    let matches = longest_matches(data);
    let mut cost = vec![0usize; n + 1];
    let mut choice = vec![(0, None); n + 1];
    for at in (0..n).rev() {
        let mut best = (usize::MAX, 0, None);
        for count in 1..=LONGEST_LITERAL.min(n - at) {
            let total = 1 + count + cost[at + count];
            if total < best.0 {
                best = (total, count, None);
            }
        }
        // Any shorter copy at the same distance produces the same bytes.
        let (length, distance) = matches[at];
        for count in 3..=length {
            let total = 2 + cost[at + count];
            if total < best.0 {
                best = (total, count, Some(distance));
            }
        }
        cost[at] = best.0;
        choice[at] = (best.1, best.2);
    }
    let mut pieces = Vec::new();
    let mut at = 0;
    while at < n {
        let (count, distance) = choice[at];
        pieces.push(Piece {
            start: at,
            count,
            distance,
        });
        at += count;
    }
    pieces
}
