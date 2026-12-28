// SPDX-License-Identifier: BSD-2-Clause-Patent
//! Native host reference. Each record has a word, a feature bit, a length and an island body.
use sosetta_core::rules::{lower_sm8250, shared_helper_slice, LoweringKind};
use std::io::{self, Write};

fn main() -> io::Result<()> {
    let mut out = io::BufWriter::new(io::stdout().lock());
    let mut counts = [0usize; 4];
    let mut emit = |word: u32, bit: usize| -> io::Result<()> {
        let lowering = lower_sm8250(word).unwrap();
        let body = if let Some(l) = &lowering {
            assert_eq!(l.kind, LoweringKind::Island);
            assert_eq!(
                l.feature,
                if bit == 6 {
                    "FEAT_FRINTTS"
                } else {
                    "FEAT_FCMA"
                }
            );
            assert!(shared_helper_slice(word, l).unwrap().is_none());
            l.words().unwrap()
        } else {
            &[]
        };
        counts[(bit - 6) * 2 + usize::from(!body.is_empty())] += 1;
        let meta = body.len() as u32 | ((bit as u32) << 8);
        out.write_all(&word.to_le_bytes())?;
        out.write_all(&meta.to_le_bytes())?;
        for insn in body {
            out.write_all(&insn.to_le_bytes())?;
        }
        Ok(())
    };
    // Scalar and vector FRINT32Z/X and FRINT64Z/X with every register pair.
    for i in 0u32..8192 {
        let (d, wide, x) = ((i >> 10) & 1, (i >> 11) & 1, i >> 12);
        let ops = (d << 22) | (i & 1023);
        emit(0x1e28_4000 | ops | (x << 15) | (wide << 16), 6)?;
        for q in 0..2 {
            emit(0x0e21_e800 | ops | (x << 29) | (wide << 12) | (q << 30), 6)?;
        }
    }
    // Rd, Rn, Rm (including indexed M), size and Q. Include reserved combinations.
    for i in 0u32..(1 << 18) {
        let ops =
            (i & 1023) | (((i >> 10) & 31) << 16) | (((i >> 15) & 3) << 22) | ((i >> 17) << 30);
        for r in 0..2 {
            emit(0x2e00_e400 | ops | (r << 12), 7)?;
        }
        for r in 0..4 {
            emit(0x2e00_c400 | ops | (r << 11), 7)?;
            for h in 0..2 {
                for l in 0..2 {
                    emit(0x2f00_1000 | ops | (r << 13) | (h << 11) | (l << 21), 7)?;
                }
            }
        }
    }
    assert_eq!(counts, [4096, 20480, 3735552, 2031616]);
    out.flush()
}
