//! Supervised child-process lifecycle and bounded NDJSON I/O for `ethiroli_engine`.

use std::collections::VecDeque;
use std::fs::{self, File, OpenOptions};
use std::io::{BufRead, BufReader, Read, Write};
use std::path::{Path, PathBuf};
use std::process::{Child, ChildStdin, Command, Stdio};
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
use std::sync::{Arc, Condvar, Mutex};
use std::time::{Duration, SystemTime, UNIX_EPOCH};

use ethiroli_protocol::{EngineMessage, EngineRequest, MAX_LINE_BYTES, parse_ndjson_line};
use serde_json::Value;
use thiserror::Error;

const STDERR_TAIL_LINES: usize = 200;
const SHUTDOWN_GRACE: Duration = Duration::from_millis(2500);
const MAX_KEPT_LOGS: usize = 5;

pub type EngineSink = Arc<dyn Fn(EngineMessage) + Send + Sync>;

#[derive(Debug, Error)]
pub enum SupervisorError {
    #[error("data directory is already locked by another Ethiroli instance")]
    AlreadyLocked,
    #[error("failed to spawn python engine: {0}")]
    Spawn(#[from] std::io::Error),
    #[error("engine stdin is closed")]
    Closed,
    #[error("serialization error: {0}")]
    Json(#[from] serde_json::Error),
}

#[derive(Debug, Clone)]
pub struct EngineLaunchConfig {
    pub python: PathBuf,
    pub engine_src: PathBuf,
    pub data_dir: PathBuf,
    pub runtime_toml: Option<PathBuf>,
}

/// Manages a single supervised `ethiroli_engine` child process.
pub struct EngineSupervisor {
    stdin: Mutex<Option<ChildStdin>>,
    child: Arc<Mutex<Option<Child>>>,
    exited: Arc<(Mutex<bool>, Condvar)>,
    shutting_down: AtomicBool,
    next_id: AtomicU64,
    _lock_file: File,
}

impl EngineSupervisor {
    /// Spawn `ethiroli_engine serve` and start bounded stdout/stderr reader threads.
    pub fn spawn(cfg: EngineLaunchConfig, sink: EngineSink) -> Result<Self, SupervisorError> {
        fs::create_dir_all(&cfg.data_dir)?;
        let logs_dir = cfg.data_dir.join("logs");
        fs::create_dir_all(&logs_dir)?;

        let lock_path = cfg.data_dir.join("engine.lock");
        let lock_file = OpenOptions::new()
            .create(true)
            .read(true)
            .write(true)
            .open(&lock_path)?;
        lock_file
            .try_lock()
            .map_err(|_| SupervisorError::AlreadyLocked)?;

        let mut cmd = Command::new(&cfg.python);
        cmd.arg("-m")
            .arg("ethiroli_engine")
            .arg("serve")
            .arg("--data-dir")
            .arg(&cfg.data_dir);
        if let Some(rt) = &cfg.runtime_toml {
            cmd.arg("--runtime").arg(rt);
        }

        cmd.env("PYTHONPATH", &cfg.engine_src)
            .env("PYTHONUNBUFFERED", "1")
            .env("PYTHONIOENCODING", "utf-8")
            .env("PYTHONUTF8", "1")
            .env(
                "PYTHONPYCACHEPREFIX",
                cfg.data_dir.join("cache").join("pycache"),
            )
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped());

        let mut child = cmd.spawn()?;
        let pid = child.id();
        let stdin = child.stdin.take();
        let stdout = child.stdout.take().expect("stdout piped");
        let stderr = child.stderr.take().expect("stderr piped");

        let log_path = rotate_engine_log(&logs_dir, pid);
        let stderr_tail = Arc::new(Mutex::new(VecDeque::with_capacity(STDERR_TAIL_LINES)));
        let tail_clone = Arc::clone(&stderr_tail);

        let stderr_handle = std::thread::Builder::new()
            .name("ethiroli-stderr".into())
            .spawn(move || {
                let mut log_file = OpenOptions::new()
                    .create(true)
                    .append(true)
                    .open(&log_path)
                    .ok();
                let reader = BufReader::new(stderr);
                for line in reader.lines().map_while(Result::ok) {
                    if let Some(f) = log_file.as_mut() {
                        let _ = writeln!(f, "{line}");
                    }
                    let mut guard = tail_clone.lock().unwrap();
                    if guard.len() >= STDERR_TAIL_LINES {
                        guard.pop_front();
                    }
                    guard.push_back(line);
                }
            })?;

        let exited = Arc::new((Mutex::new(false), Condvar::new()));
        let exited_clone = Arc::clone(&exited);
        let child_slot = Arc::new(Mutex::new(Some(child)));
        let child_for_thread = Arc::clone(&child_slot);

        std::thread::Builder::new()
            .name("ethiroli-stdout".into())
            .spawn(move || {
                read_stdout_bounded(stdout, &sink, &stderr_tail);
                let _ = stderr_handle.join();
                let code = child_for_thread
                    .lock()
                    .ok()
                    .and_then(|mut g| g.as_mut().and_then(|c| c.wait().ok()))
                    .and_then(|s| s.code());
                let tail: Vec<String> = stderr_tail.lock().unwrap().iter().cloned().collect();
                sink(EngineMessage::Exited {
                    code,
                    stderr_tail: tail,
                });
                let (lock, cv) = &*exited_clone;
                *lock.lock().unwrap() = true;
                cv.notify_all();
            })?;

        Ok(Self {
            stdin: Mutex::new(stdin),
            child: child_slot,
            exited,
            shutting_down: AtomicBool::new(false),
            next_id: AtomicU64::new(1),
            _lock_file: lock_file,
        })
    }

    pub fn reserve_id(&self) -> String {
        self.next_id.fetch_add(1, Ordering::Relaxed).to_string()
    }

    pub fn send_request(&self, id: &str, method: &str, params: Value) -> Result<(), SupervisorError> {
        let req = EngineRequest {
            id: id.to_owned(),
            method: method.to_owned(),
            params,
        };
        let mut line = serde_json::to_vec(&req)?;
        if line.len() + 1 > MAX_LINE_BYTES {
            return Err(SupervisorError::Closed);
        }
        line.push(b'\n');

        let mut guard = self.stdin.lock().unwrap();
        let stdin = guard.as_mut().ok_or(SupervisorError::Closed)?;
        stdin.write_all(&line)?;
        stdin.flush()?;
        Ok(())
    }

    pub fn request_shutdown(&self) {
        if self.shutting_down.swap(true, Ordering::AcqRel) {
            return;
        }
        let _ = self.send_request("0", "shutdown", Value::Null);
        let _ = self.stdin.lock().unwrap().take();
    }

    pub fn shutdown(&self) {
        self.request_shutdown();
        let (lock, cv) = &*self.exited;
        let guard = lock.lock().unwrap();
        if !*guard {
            let (guard, _) = cv.wait_timeout(guard, SHUTDOWN_GRACE).unwrap();
            if !*guard {
                if let Ok(mut c) = self.child.lock()
                    && let Some(proc) = c.as_mut()
                {
                    let _ = proc.kill();
                    let _ = proc.wait();
                }
            }
        }
    }
}

impl Drop for EngineSupervisor {
    fn drop(&mut self) {
        self.shutdown();
    }
}

fn rotate_engine_log(logs_dir: &Path, pid: u32) -> PathBuf {
    let ts = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap_or_default()
        .as_secs();
    if let Ok(entries) = fs::read_dir(logs_dir) {
        let mut logs: Vec<PathBuf> = entries
            .filter_map(Result::ok)
            .map(|e| e.path())
            .filter(|p| {
                p.file_name()
                    .and_then(|n| n.to_str())
                    .is_some_and(|n| n.starts_with("engine.") && n.ends_with(".log"))
            })
            .collect();
        logs.sort();
        while logs.len() >= MAX_KEPT_LOGS {
            let oldest = logs.remove(0);
            let _ = fs::remove_file(oldest);
        }
    }
    logs_dir.join(format!("engine.{ts}.{pid}.log"))
}

fn read_stdout_bounded<R: Read>(
    stdout: R,
    sink: &EngineSink,
    stderr_tail: &Arc<Mutex<VecDeque<String>>>,
) {
    let mut reader = BufReader::new(stdout);
    let mut buf = Vec::with_capacity(4096);
    loop {
        buf.clear();
        let mut oversized = false;
        loop {
            let available = match reader.fill_buf() {
                Ok(b) => b,
                Err(_) => return,
            };
            if available.is_empty() {
                if buf.is_empty() {
                    return;
                }
                break;
            }
            if let Some(pos) = available.iter().position(|&b| b == b'\n') {
                if !oversized && buf.len() + pos <= MAX_LINE_BYTES {
                    buf.extend_from_slice(&available[..pos]);
                } else {
                    oversized = true;
                }
                reader.consume(pos + 1);
                break;
            } else {
                if !oversized && buf.len() + available.len() <= MAX_LINE_BYTES {
                    buf.extend_from_slice(available);
                } else {
                    oversized = true;
                }
                let len = available.len();
                reader.consume(len);
            }
        }
        if oversized || buf.is_empty() {
            continue;
        }
        if let Ok(text) = std::str::from_utf8(&buf) {
            match parse_ndjson_line(text) {
                Ok(EngineMessage::Success { ref id, .. }) if id == "0" => {}
                Ok(msg) => sink(msg),
                Err(_) => {
                    let mut g = stderr_tail.lock().unwrap();
                    if g.len() >= STDERR_TAIL_LINES {
                        g.pop_front();
                    }
                    g.push_back(format!("[stdout] {text}"));
                }
            }
        }
    }
}
