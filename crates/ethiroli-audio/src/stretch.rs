//! Pitch-preserving WSOLA (Waveform Similarity Overlap-Add) time-stretcher.

use std::f32::consts::PI;

/// Time-stretch mono audio by `speed` (`0.25..4.0`, where `> 1.0` is faster/shorter).
pub struct WsolaStretcher {
    hop: usize,
    frame: usize,
    tol: usize,
    window: Vec<f32>,
}

impl WsolaStretcher {
    pub fn new(sample_rate: u32) -> Self {
        let hop = ((sample_rate as usize) * 16 / 1000).max(64); // 16 ms
        let frame = hop * 2; // 32 ms
        let tol = ((sample_rate as usize) * 10 / 1000).max(32); // 10 ms search tolerance
        let window = (0..frame)
            .map(|i| 0.5 * (1.0 - (2.0 * PI * i as f32 / frame as f32).cos()))
            .collect();
        Self { hop, frame, tol, window }
    }

    pub fn process(&self, input: &[f32], speed: f32) -> Vec<f32> {
        let speed = speed.clamp(0.25, 4.0);
        if (speed - 1.0).abs() < 1e-3 || input.len() < self.frame + self.tol {
            return input.to_vec();
        }

        let in_hop = (self.hop as f32 * speed).round().max(1.0) as usize;
        let est_out = ((input.len() as f32) / speed).ceil() as usize + self.frame;
        let mut out = vec![0.0_f32; est_out];
        let mut norm = vec![0.0_f32; est_out];

        // Seed first frame at offset 0
        for i in 0..self.frame {
            out[i] += input[i] * self.window[i];
            norm[i] += self.window[i];
        }

        let mut in_pos = in_hop;
        let mut out_pos = self.hop;

        while in_pos + self.frame <= input.len() && out_pos + self.frame <= out.len() {
            let best_offset = self.best_match(input, in_pos, &out[out_pos..out_pos + self.hop]);
            let src_start = best_offset.min(input.len() - self.frame);

            for i in 0..self.frame {
                out[out_pos + i] += input[src_start + i] * self.window[i];
                norm[out_pos + i] += self.window[i];
            }

            in_pos = src_start + in_hop;
            out_pos += self.hop;
        }

        let final_len = (out_pos + self.hop).min(out.len());
        out.truncate(final_len);
        for (s, &n) in out.iter_mut().zip(norm.iter()) {
            if n > 1e-4 {
                *s /= n;
            }
        }
        out
    }

    fn best_match(&self, input: &[f32], center: usize, target: &[f32]) -> usize {
        let lo = center.saturating_sub(self.tol);
        let hi = (center + self.tol).min(input.len().saturating_sub(self.frame));
        if lo >= hi {
            return center.min(input.len().saturating_sub(self.frame));
        }

        let mut best_idx = center.clamp(lo, hi);
        let mut best_score = f32::NEG_INFINITY;

        // Coarse search (step 2, subsampled dot product)
        let mut idx = lo;
        while idx <= hi {
            let score = ncc(&input[idx..idx + target.len()], target, 4);
            if score > best_score {
                best_score = score;
                best_idx = idx;
            }
            idx += 2;
        }

        // Fine search around coarse winner
        let fine_lo = best_idx.saturating_sub(2).max(lo);
        let fine_hi = (best_idx + 2).min(hi);
        for f_idx in fine_lo..=fine_hi {
            let score = ncc(&input[f_idx..f_idx + target.len()], target, 1);
            if score > best_score {
                best_score = score;
                best_idx = f_idx;
            }
        }
        best_idx
    }
}

fn ncc(a: &[f32], b: &[f32], step: usize) -> f32 {
    let mut dot = 0.0_f32;
    let mut na = 0.0_f32;
    let mut nb = 0.0_f32;
    for i in (0..a.len().min(b.len())).step_by(step) {
        dot += a[i] * b[i];
        na += a[i] * a[i];
        nb += b[i] * b[i];
    }
    let denom = (na * nb).sqrt();
    if denom <= 1e-9 { 0.0 } else { dot / denom }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn wsola_scales_duration_and_bypasses_unit_speed() {
        let sr = 24_000;
        let sine: Vec<f32> = (0..sr)
            .map(|i| 0.4 * (2.0 * PI * 220.0 * i as f32 / sr as f32).sin())
            .collect();
        let stretcher = WsolaStretcher::new(sr);

        let bypass = stretcher.process(&sine, 1.0);
        assert_eq!(bypass.len(), sine.len());

        let fast = stretcher.process(&sine, 1.5);
        assert!(fast.len() < sine.len() * 3 / 4);

        let slow = stretcher.process(&sine, 0.75);
        assert!(slow.len() > sine.len() * 11 / 10);
    }
}
