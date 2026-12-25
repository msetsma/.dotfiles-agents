//! Prints Argus history frames in `[from, to)` as JSON lines, oldest first.
//! Usage: argus-reader <copied history folder> <from ms> <to ms>
//! Point it at a copy: opening a folder may write index caches into it.
use std::io::{BufWriter, Write};
use std::path::PathBuf;

use argus_core::history;

/// Argus records a frame every 5 seconds, or every minute on compacted days.
const FRAME_MS: i64 = 5_000;
const THREADS: i64 = 6;
const HOUR_MS: i64 = 3_600_000;

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let [dir, from, to] = args.as_slice() else {
        return Err("usage: argus-reader <history folder> <from ms> <to ms>".into());
    };
    let dir = PathBuf::from(dir);
    let (from, to): (i64, i64) = (from.parse()?, to.parse()?);
    let (first, last) = history::range(&dir).ok_or("no readable history in this folder")?;
    let (from, to) = (from.max(first), to.min(last + 1));

    let mut out = BufWriter::new(std::io::stdout().lock());
    let mut printed = i64::MIN;
    let mut start = from;
    // One hour per thread, so memory stays flat over long ranges.
    while start < to {
        let hours: Vec<Vec<(i64, String)>> = std::thread::scope(|scope| {
            let workers: Vec<_> = (0..THREADS)
                .map(|n| (start + n * HOUR_MS, (start + (n + 1) * HOUR_MS).min(to)))
                .filter(|(a, b)| a < b)
                .map(|(a, b)| scope.spawn({ let dir = &dir; move || read(dir, a, b, from, to) }))
                .collect();
            workers.into_iter().map(|w| w.join().expect("reader thread")).collect()
        });
        for (ts, line) in hours.into_iter().flatten() {
            if ts > printed {
                printed = ts;
                writeln!(out, "{line}")?;
            }
        }
        start += THREADS * HOUR_MS;
    }
    Ok(())
}

fn read(dir: &std::path::Path, a: i64, b: i64, from: i64, to: i64) -> Vec<(i64, String)> {
    let mut frames: Vec<(i64, String)> = Vec::new();
    for at in (a..b).step_by(FRAME_MS as usize) {
        let Some(frame) = history::frame(dir, at) else { continue };
        let known = frames.last().is_some_and(|(ts, _)| *ts >= frame.ts);
        if !known && (from..to).contains(&frame.ts) {
            frames.push((frame.ts, serde_json::to_string(&frame).expect("frame is JSON")));
        }
    }
    frames
}
