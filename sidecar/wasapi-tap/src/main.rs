use hound::{SampleFormat, WavSpec, WavWriter};
use serde::Serialize;
use std::env;
use std::path::PathBuf;
use std::time::{Duration, Instant};
use sysinfo::System;
use wasapi::{initialize_mta, AudioClient, Direction, SampleType, StreamMode, WaveFormat};

#[derive(Serialize)]
struct CaptureReport {
    ok: bool,
    process: String,
    pid: u32,
    sample_rate: u32,
    channels: u16,
    frames_written: usize,
    output: String,
}

fn parse_arg(args: &[String], flag: &str) -> Option<String> {
    args.windows(2).find(|w| w[0] == flag).map(|w| w[1].clone())
}

fn find_pid(process_name: &str) -> Option<u32> {
    let mut sys = System::new_all();
    sys.refresh_all();
    let target = process_name.to_lowercase();
    for (pid, proc_info) in sys.processes() {
        let name = proc_info.name().to_string_lossy().to_lowercase();
        if name == target || name.contains(&target) {
            return Some(pid.as_u32());
        }
    }
    None
}

fn main() {
    let args: Vec<String> = env::args().collect();
    if args.iter().any(|a| a == "--version") {
        println!("wasapi-tap 0.2.0");
        return;
    }
    if args.iter().any(|a| a == "--help" || a == "-h") {
        println!("Usage: wasapi-tap [--process NAME] [--duration SECS] [--output PATH]");
        return;
    }
    let known = ["--process", "--duration", "--output"];
    let mut i = 1usize;
    while i < args.len() {
        if known.contains(&args[i].as_str()) {
            i += 2;
        } else {
            eprintln!("Unknown flag: {} (expected --process, --duration, or --output)", args[i]);
            std::process::exit(64);
        }
    }

    let process_name = parse_arg(&args, "--process").unwrap_or_else(|| "Ableton Live 12 Suite.exe".to_string());
    let duration_s: f64 = parse_arg(&args, "--duration").and_then(|s| s.parse().ok()).unwrap_or(4.0);
    let output_path = PathBuf::from(parse_arg(&args, "--output").unwrap_or_else(|| "capture.wav".to_string()));

    let pid = match find_pid(&process_name) {
        Some(p) => p,
        None => {
            eprintln!("Process not running: {process_name}");
            std::process::exit(2);
        }
    };

    if let Err(err) = run_capture(pid, &process_name, duration_s, &output_path) {
        eprintln!("WASAPI capture error: {err}");
        std::process::exit(1);
    }
}

fn run_capture(pid: u32, process_name: &str, duration_s: f64, output_path: &PathBuf) -> Result<(), Box<dyn std::error::Error>> {
    let _ = initialize_mta();
    let sample_rate = 48_000u32;
    let channels = 2u16;
    let desired_format = WaveFormat::new(32, 32, &SampleType::Float, sample_rate as usize, channels as usize, None);
    let block_align = desired_format.get_blockalign() as usize;

    let mut audio_client = AudioClient::new_application_loopback_client(pid, true)?;
    let mode = StreamMode::PollingShared {
        autoconvert: true,
        buffer_duration_hns: 1_000_000,
    };
    audio_client.initialize_client(&desired_format, &Direction::Capture, &mode)?;
    let capture_client = audio_client.get_audiocaptureclient()?;

    if let Some(parent) = output_path.parent() {
        std::fs::create_dir_all(parent)?;
    }
    let spec = WavSpec {
        channels,
        sample_rate,
        bits_per_sample: 32,
        sample_format: SampleFormat::Float,
    };
    let mut writer = WavWriter::create(output_path, spec)?;

    audio_client.start_stream()?;
    let start = Instant::now();
    let deadline = Duration::from_secs_f64(duration_s.max(0.25));
    let mut frames_written = 0usize;
    let mut buf = std::collections::VecDeque::new();

    while start.elapsed() < deadline {
        std::thread::sleep(Duration::from_millis(10));
        if let Ok(_info) = capture_client.read_from_device_to_deque(&mut buf) {
            while buf.len() >= block_align {
                for _ in 0..channels {
                    let b = [
                        buf.pop_front().unwrap_or(0),
                        buf.pop_front().unwrap_or(0),
                        buf.pop_front().unwrap_or(0),
                        buf.pop_front().unwrap_or(0),
                    ];
                    writer.write_sample(f32::from_le_bytes(b))?;
                }
                frames_written += 1;
            }
        }
    }
    // Final drain before stopping the stream so tail audio is preserved.
    if let Ok(_info) = capture_client.read_from_device_to_deque(&mut buf) {
        while buf.len() >= block_align {
            for _ in 0..channels {
                let b = [
                    buf.pop_front().unwrap_or(0),
                    buf.pop_front().unwrap_or(0),
                    buf.pop_front().unwrap_or(0),
                    buf.pop_front().unwrap_or(0),
                ];
                writer.write_sample(f32::from_le_bytes(b))?;
            }
            frames_written += 1;
        }
    }

    audio_client.stop_stream()?;
    writer.finalize()?;

    let report = CaptureReport {
        ok: true,
        process: process_name.to_string(),
        pid,
        sample_rate,
        channels,
        frames_written,
        output: output_path.to_string_lossy().to_string(),
    };
    println!("{}", serde_json::to_string(&report)?);
    Ok(())
}
