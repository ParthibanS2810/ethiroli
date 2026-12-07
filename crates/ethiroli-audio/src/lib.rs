//! Native audio DSP, WAV I/O, linear resampling, dB metering, and WSOLA time-stretching.

pub mod stretch;

use std::path::Path;

use hound::{SampleFormat, WavReader, WavSpec, WavWriter};
use thiserror::Error;

pub use stretch::WsolaStretcher;

#[derive(Debug, Error)]
pub enum AudioError {
    #[error("WAV I/O error: {0}")]
    Wav(#[from] hound::Error),
    #[error("empty audio stream")]
    Empty,
}

#[derive(Debug, Clone)]
pub struct MonoAudio {
    pub sample_rate: u32,
    pub samples: Vec<f32>,
}

/// Read any PCM or IEEE-float WAV file and downmix to mono `f32` in `[-1.0, 1.0]`.
pub fn read_wav_mono(path: &Path) -> Result<MonoAudio, AudioError> {
    let mut reader = WavReader::open(path)?;
    let spec = reader.spec();
    let channels = spec.channels.max(1) as usize;

    let raw: Vec<f32> = match spec.sample_format {
        SampleFormat::Float => reader.samples::<f32>().collect::<Result<Vec<_>, _>>()?,
        SampleFormat::Int => {
            let max_val = ((1_i64 << (spec.bits_per_sample - 1)) - 1).max(1) as f32;
            reader
                .samples::<i32>()
                .map(|s| s.map(|v| (v as f32 / max_val).clamp(-1.0, 1.0)))
                .collect::<Result<Vec<_>, _>>()?
        }
    };

    if raw.is_empty() {
        return Err(AudioError::Empty);
    }

    let mono: Vec<f32> = if channels == 1 {
        raw
    } else {
        raw.chunks_exact(channels)
            .map(|frame| frame.iter().sum::<f32>() / channels as f32)
            .collect()
    };

    Ok(MonoAudio {
        sample_rate: spec.sample_rate,
        samples: mono,
    })
}

/// Write mono `f32` samples as 16-bit PCM WAV.
pub fn write_wav_mono_16(path: &Path, sample_rate: u32, samples: &[f32]) -> Result<(), AudioError> {
    let spec = WavSpec {
        channels: 1,
        sample_rate,
        bits_per_sample: 16,
        sample_format: SampleFormat::Int,
    };
    let mut writer = WavWriter::create(path, spec)?;
    for &s in samples {
        let clamped = (s.clamp(-1.0, 1.0) * i16::MAX as f32).round() as i16;
        writer.write_sample(clamped)?;
    }
    writer.finalize()?;
    Ok(())
}

/// Resample mono audio using linear interpolation.
pub fn resample_linear(samples: &[f32], from_sr: u32, to_sr: u32) -> Vec<f32> {
    if from_sr == to_sr || samples.is_empty() {
        return samples.to_vec();
    }
    let ratio = from_sr as f64 / to_sr as f64;
    let out_len = ((samples.len() as f64) / ratio).round().max(1.0) as usize;
    let mut out = Vec::with_capacity(out_len);
    for i in 0..out_len {
        let pos = i as f64 * ratio;
        let idx = pos.floor() as usize;
        let frac = (pos - idx as f64) as f32;
        let a = samples[idx.min(samples.len() - 1)];
        let b = samples[(idx + 1).min(samples.len() - 1)];
        out.push(a + (b - a) * frac);
    }
    out
}

/// Compute (peak_dbfs, rms_dbfs) for a mono buffer.
pub fn measure_levels_db(samples: &[f32]) -> (f32, f32) {
    if samples.is_empty() {
        return (-120.0, -120.0);
    }
    let mut peak = 0.0_f32;
    let mut sum_sq = 0.0_f64;
    for &s in samples {
        let a = s.abs();
        if a > peak {
            peak = a;
        }
        sum_sq += (s as f64) * (s as f64);
    }
    let rms = (sum_sq / samples.len() as f64).sqrt() as f32;
    let to_db = |v: f32| if v <= 1e-6 { -120.0 } else { 20.0 * v.log10() };
    (to_db(peak), to_db(rms))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn wav_roundtrip_and_levels() {
        let tmp = std::env::temp_dir().join("ethiroli_audio_test.wav");
        let sr = 16_000;
        let sine: Vec<f32> = (0..sr)
            .map(|i| 0.5 * (2.0 * std::f32::consts::PI * 440.0 * i as f32 / sr as f32).sin())
            .collect();
        write_wav_mono_16(&tmp, sr, &sine).unwrap();
        let loaded = read_wav_mono(&tmp).unwrap();
        let _ = std::fs::remove_file(&tmp);

        assert_eq!(loaded.sample_rate, sr);
        assert_eq!(loaded.samples.len(), sine.len());
        let (peak_db, rms_db) = measure_levels_db(&loaded.samples);
        assert!((peak_db - (-6.02)).abs() < 0.2);
        assert!((rms_db - (-9.03)).abs() < 0.2);
    }

    #[test]
    fn resample_changes_length_proportionally() {
        let input = vec![0.25_f32; 16_000];
        let out = resample_linear(&input, 16_000, 44_100);
        assert_eq!(out.len(), 44_100);
    }
}
