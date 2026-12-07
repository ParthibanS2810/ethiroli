"use client";

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Activity,
  AudioWaveform,
  BookOpen,
  Clapperboard,
  Cpu,
  Globe,
  Mic,
  Mic2,
  Play,
  Plus,
  RefreshCw,
  Settings,
  ShieldCheck,
  SlidersHorizontal,
  Sparkles,
  Square,
  Trash2,
  Upload,
  Volume2,
  Zap,
} from "lucide-react";
import { EthiroliLogo } from "@/components/EthiroliLogo";
import { TiltCard } from "@/components/TiltCard";
import { EngineHealth, EthiroliClient, ModelStatusItem, VoiceItem } from "@/lib/api";
import { STUDIO_LANGUAGES } from "@/lib/languages";

type TabId = "speak" | "voices" | "train" | "redub" | "book" | "settings";

const SAMPLE_SCRIPTS: Record<string, string> = {
  ta: "வணக்கம்! இது எதிரொலி — உங்கள் கணினியிலேயே இயங்கும் முழுமையான குரல் தளம்.",
  hi: "नमस्ते! यह एतिरोली है — आपका स्थानीय और सुरक्षित वॉइस स्टूडियो।",
  te: "నమస్కారం! ఇది ఎతిరోలి — మీ కంప్యూటర్‌లోనే నడిచే స్థానిక వాయిస్ స్టూడియో.",
  en: "Welcome to Ethiroli — your sovereign, 100% local voice cloning and dubbing studio.",
};

const TIER_BADGE: Record<ModelStatusItem["license_tier"], { label: string; cls: string }> = {
  permissive: {
    label: "Permissive",
    cls: "bg-emerald-500/15 text-emerald-300 border-emerald-400/30",
  },
  non_commercial: {
    label: "NC Research",
    cls: "bg-amber-500/15 text-amber-300 border-amber-400/30",
  },
  copyleft: {
    label: "GPL-3.0",
    cls: "bg-sky-500/15 text-sky-300 border-sky-400/30",
  },
};

export default function EthiroliStudioPage() {
  const [tab, setTab] = useState<TabId>("speak");
  const [apiUrl, setApiUrl] = useState("http://127.0.0.1:8765");
  const [token, setToken] = useState("");
  const [health, setHealth] = useState<EngineHealth | null>(null);
  const [connErr, setConnErr] = useState<string | null>(null);

  const [voices, setVoices] = useState<VoiceItem[]>([]);
  const [selectedVoice, setSelectedVoice] = useState("");
  const [lang, setLang] = useState("ta");
  const [model, setModel] = useState("omnivoice");
  const [script, setScript] = useState(SAMPLE_SCRIPTS.ta);
  const [expressiveness, setExpressiveness] = useState(0.8);
  const [speed, setSpeed] = useState(1.0);
  const [generating, setGenerating] = useState(false);
  const [audioUrl, setAudioUrl] = useState<string | null>(null);
  const [statusNote, setStatusNote] = useState<string | null>(null);

  const [newVoiceName, setNewVoiceName] = useState("");
  const [newVoiceLang, setNewVoiceLang] = useState("ta");
  const [cloneTranscript, setCloneTranscript] = useState("");
  const [recordingMic, setRecordingMic] = useState(false);
  const [uploadingRef, setUploadingRef] = useState(false);
  const recorderRef = useRef<MediaRecorder | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const [trainEpochs, setTrainEpochs] = useState(100);
  const [trainStatus, setTrainStatus] = useState<string>("idle");
  const [redubPath, setRedubPath] = useState("");
  const [redubSourceLang, setRedubSourceLang] = useState("en");
  const [redubTargetLang, setRedubTargetLang] = useState("ta");
  const [redubStatus, setRedubStatus] = useState("idle");
  const [bookTitle, setBookTitle] = useState("My Tamil Audiobook");
  const [bookText, setBookText] = useState("# Chapter 1\nவணக்கம்! இது முதல் அத்தியாயம்.");
  const [bookChapters, setBookChapters] = useState<{ title: string; text: string }[]>([]);

  const client = useMemo(() => new EthiroliClient(apiUrl, token), [apiUrl, token]);

  const refresh = useCallback(async () => {
    try {
      const h = await client.health();
      setHealth(h);
      setConnErr(null);
      const v = await client.rpc<{ voices: VoiceItem[] }>("voices.list");
      setVoices(v.voices);
      if (v.voices.length > 0 && !selectedVoice) {
        setSelectedVoice(v.voices[0].id);
      }
    } catch (e) {
      setConnErr(e instanceof Error ? e.message : "Engine offline");
    }
  }, [client, selectedVoice]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  useEffect(() => {
    if (!health) return;
    const unsub = client.subscribeEvents((ev, payload) => {
      if (ev === "tts.done" && payload && typeof payload === "object") {
        const data = (payload as { data?: { path?: string; model?: string } }).data;
        if (data?.path) {
          setAudioUrl(`${apiUrl}/files?path=${encodeURIComponent(data.path)}`);
          setStatusNote(`Audio ready (${data.model ?? "ethiroli"}).`);
          setGenerating(false);
        }
      } else if (ev === "job.error" && payload && typeof payload === "object") {
        const data = (payload as { data?: { message?: string } }).data;
        setStatusNote(data?.message ?? "Job failed");
        setGenerating(false);
      }
    });
    return unsub;
  }, [apiUrl, client, health]);

  const handleGenerate = async () => {
    if (!selectedVoice) {
      setStatusNote("Create or select a voice in the Voices tab first.");
      return;
    }
    setGenerating(true);
    setStatusNote("Synthesizing speech locally...");
    try {
      const res = await client.rpc<{ job: string; chunks: number; model: string }>("tts.generate", {
        voice: selectedVoice,
        text: script,
        lang,
        model,
        expressiveness,
        duration_factor: 1 / speed,
      });
      setStatusNote(`Job ${res.job} queued (${res.chunks} chunks on ${res.model}).`);
    } catch (e) {
      setStatusNote(e instanceof Error ? e.message : "Synthesis failed");
    } finally {
      setGenerating(false);
    }
  };

  const handleCreateVoice = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newVoiceName.trim()) return;
    try {
      const created = await client.rpc<VoiceItem>("voices.create", {
        name: newVoiceName.trim(),
        lang: newVoiceLang,
      });
      setNewVoiceName("");
      setSelectedVoice(created.id);
      await refresh();
      setStatusNote(`Created voice profile "${created.name}".`);
    } catch (err) {
      setStatusNote(err instanceof Error ? err.message : "Failed to create voice");
    }
  };

  const handleDeleteVoice = async (id: string) => {
    try {
      await client.rpc("voices.delete", { id });
      if (selectedVoice === id) setSelectedVoice("");
      await refresh();
    } catch (err) {
      setStatusNote(err instanceof Error ? err.message : "Failed to delete voice");
    }
  };

  const attachReferenceBlob = async (voiceId: string, blob: Blob, filename: string) => {
    if (!voiceId) {
      setStatusNote("Select or create a voice profile first.");
      return;
    }
    setUploadingRef(true);
    setStatusNote(`Uploading & analyzing reference clip for "${voiceId}"...`);
    try {
      const up = await client.uploadFile(blob, filename);
      const res = await client.rpc<{
        metrics?: { duration_s: number; snr_db: number; verdict: string } | null;
      }>("voices.set_reference", {
        voice: voiceId,
        path: up.path,
        reference_text: cloneTranscript.trim() || undefined,
      });
      await refresh();
      const m = res.metrics;
      setStatusNote(
        m
          ? `Voice "${voiceId}" ready for cloning (${m.duration_s}s, SNR ${m.snr_db} dB, verdict: ${m.verdict}).`
          : `Reference audio attached to "${voiceId}".`
      );
    } catch (err) {
      setStatusNote(err instanceof Error ? err.message : "Failed to attach reference audio");
    } finally {
      setUploadingRef(false);
    }
  };

  const toggleMicRecording = async () => {
    if (recordingMic) {
      recorderRef.current?.stop();
      setRecordingMic(false);
      return;
    }
    if (!selectedVoice) {
      setStatusNote("Create or select a voice profile below before recording.");
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const rec = new MediaRecorder(stream);
      chunksRef.current = [];
      rec.ondataavailable = (e) => {
        if (e.data.size > 0) chunksRef.current.push(e.data);
      };
      rec.onstop = () => {
        stream.getTracks().forEach((t) => t.stop());
        const blob = new Blob(chunksRef.current, { type: rec.mimeType || "audio/webm" });
        void attachReferenceBlob(selectedVoice, blob, "mic-recording.webm");
      };
      recorderRef.current = rec;
      rec.start();
      setRecordingMic(true);
      setStatusNote("Recording from microphone... speak clearly for 5-15 seconds, then click Stop.");
    } catch (err) {
      setStatusNote(err instanceof Error ? err.message : "Microphone access denied");
    }
  };

  const navItems: { id: TabId; label: string; icon: React.ReactNode }[] = [
    { id: "speak", label: "Speak", icon: <AudioWaveform className="h-4 w-4" /> },
    { id: "voices", label: "Voices", icon: <Mic2 className="h-4 w-4" /> },
    { id: "train", label: "Train", icon: <Zap className="h-4 w-4" /> },
    { id: "redub", label: "Redub", icon: <Clapperboard className="h-4 w-4" /> },
    { id: "book", label: "Book", icon: <BookOpen className="h-4 w-4" /> },
    { id: "settings", label: "Settings", icon: <Settings className="h-4 w-4" /> },
  ];

  const models: ModelStatusItem[] = health?.engine.models ?? [
    {
      name: "omnivoice",
      label: "OmniVoice",
      status: "offline",
      license_tier: "non_commercial",
      license_name: "CC BY-NC 4.0 + Boson Higgs Audio 2",
      supports_design: true,
      languages: ["ta", "hi", "te", "ml", "kn", "en"],
    },
    {
      name: "voxcpm",
      label: "VoxCPM2",
      status: "offline",
      license_tier: "permissive",
      license_name: "Apache-2.0",
      supports_design: true,
      languages: ["en", "hi", "zh", "ja", "es", "fr"],
    },
    {
      name: "chatterbox",
      label: "Chatterbox Multilingual",
      status: "offline",
      license_tier: "permissive",
      license_name: "MIT",
      supports_design: false,
      languages: ["en", "hi", "es", "fr", "de", "ja"],
    },
  ];

  return (
    <div className="mx-auto flex min-h-screen max-w-7xl flex-col gap-6 px-4 py-6 sm:px-6 lg:px-8">
      {/* Top Glass Header */}
      <header className="glass-panel flex flex-wrap items-center justify-between gap-4 rounded-3xl px-5 py-3.5">
        <div className="flex items-center gap-3.5">
          <EthiroliLogo size={42} />
          <div>
            <div className="flex items-center gap-2">
              <h1 className="text-lg font-semibold tracking-tight text-white">Ethiroli</h1>
              <span className="rounded-full border border-white/15 bg-white/5 px-2.5 py-0.5 text-xs font-medium text-sky-300">
                எதிரொலி
              </span>
            </div>
            <p className="text-xs text-slate-400">Sovereign Local Voice &amp; Dubbing Studio</p>
          </div>
        </div>

        <nav className="flex flex-wrap items-center gap-1.5" aria-label="Studio Sections">
          {navItems.map((item) => {
            const active = tab === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => setTab(item.id)}
                className={`flex items-center gap-2 rounded-2xl px-4 py-2 text-sm font-medium transition-all ${
                  active
                    ? "clay-pill text-white ring-1 ring-sky-400/40"
                    : "text-slate-400 hover:bg-white/5 hover:text-slate-100"
                }`}
              >
                {item.icon}
                <span>{item.label}</span>
              </button>
            );
          })}
        </nav>

        <div className="flex items-center gap-2.5">
          <div
            className={`flex items-center gap-2 rounded-full border px-3 py-1.5 text-xs font-medium ${
              health
                ? "border-emerald-400/30 bg-emerald-500/10 text-emerald-300"
                : "border-rose-400/30 bg-rose-500/10 text-rose-300"
            }`}
          >
            <Activity className="h-3.5 w-3.5" />
            <span>{health ? `${health.engine.device.backend.toUpperCase()} Ready` : "Engine Offline"}</span>
          </div>
          <button
            type="button"
            onClick={() => void refresh()}
            title="Refresh Engine Status"
            className="clay-pill rounded-full p-2 text-slate-300 hover:text-white"
          >
            <RefreshCw className="h-4 w-4" />
          </button>
        </div>
      </header>

      {(connErr || statusNote) && (
        <div className="glass-panel flex items-center justify-between rounded-2xl px-4 py-2.5 text-xs text-slate-300">
          <span>{statusNote ?? connErr}</span>
          <button
            type="button"
            onClick={() => {
              setStatusNote(null);
              setConnErr(null);
            }}
            className="text-slate-400 hover:text-white"
          >
            Dismiss
          </button>
        </div>
      )}

      {/* Speak Studio Bento */}
      {tab === "speak" && (
        <main className="grid grid-cols-1 gap-5 lg:grid-cols-12">
          <TiltCard className="p-6 lg:col-span-8" maxTilt={2.5}>
            <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-2">
                <Sparkles className="h-4 w-4 text-orange-400" />
                <h2 className="text-sm font-semibold uppercase tracking-wider text-slate-200">
                  Speech Script
                </h2>
              </div>
              <div className="flex flex-wrap gap-1.5">
                {(["ta", "hi", "te", "en"] as const).map((code) => (
                  <button
                    key={code}
                    type="button"
                    onClick={() => {
                      setLang(code);
                      setScript(SAMPLE_SCRIPTS[code]);
                      if (code === "ta" || code === "te") setModel("omnivoice");
                    }}
                    className="clay-pill rounded-xl px-2.5 py-1 text-xs font-medium text-slate-300"
                  >
                    {code.toUpperCase()} Sample
                  </button>
                ))}
              </div>
            </div>

            <textarea
              value={script}
              onChange={(e) => setScript(e.target.value)}
              rows={8}
              placeholder="Enter Tamil, Hindi, Telugu, or English text to synthesize locally..."
              className="w-full resize-none rounded-2xl border border-white/10 bg-slate-950/60 p-4 text-base leading-relaxed text-slate-100 placeholder-slate-500 outline-none focus:border-sky-400/50"
            />

            {audioUrl && (
              <div className="mt-4 rounded-2xl border border-sky-400/25 bg-slate-950/75 p-3.5">
                <div className="mb-2 flex items-center justify-between text-xs text-sky-300">
                  <span>Synthesized Audio Preview</span>
                  <a
                    href={audioUrl}
                    download="ethiroli-output.wav"
                    className="underline hover:text-white"
                  >
                    Download WAV
                  </a>
                </div>
                <audio controls autoPlay crossOrigin="anonymous" src={audioUrl} className="w-full" />
              </div>
            )}

            <div className="mt-5 flex flex-wrap items-center justify-between gap-4">
              <div className="flex items-center gap-3 text-xs text-slate-400">
                <Volume2 className="h-4 w-4 text-sky-400" />
                <span>{script.trim().length} characters</span>
                <span>•</span>
                <span>100% Offline Inference</span>
              </div>

              <div className="flex items-center gap-2.5">
                <button
                  type="button"
                  onClick={() => void client.rpc("tts.cancel")}
                  className="clay-pill flex items-center gap-2 rounded-2xl px-4 py-2.5 text-sm font-medium text-slate-300"
                >
                  <Square className="h-3.5 w-3.5" />
                  <span>Stop</span>
                </button>
                <button
                  type="button"
                  disabled={generating || !script.trim()}
                  onClick={() => void handleGenerate()}
                  className="clay-cta flex items-center gap-2 rounded-2xl px-6 py-2.5 text-sm font-semibold text-white disabled:opacity-50"
                >
                  <Play className="h-4 w-4 fill-current" />
                  <span>{generating ? "Synthesizing..." : "Generate Speech"}</span>
                </button>
              </div>
            </div>
          </TiltCard>

          <div className="flex flex-col gap-5 lg:col-span-4">
            <TiltCard className="p-5" maxTilt={4}>
              <div className="mb-3 flex items-center gap-2">
                <SlidersHorizontal className="h-4 w-4 text-sky-400" />
                <h2 className="text-sm font-semibold uppercase tracking-wider text-slate-200">
                  Voice &amp; Language
                </h2>
              </div>

              <div className="space-y-4">
                <label className="block text-xs text-slate-400">
                  Voice Profile
                  <select
                    value={selectedVoice}
                    onChange={(e) => setSelectedVoice(e.target.value)}
                    className="mt-1.5 w-full rounded-xl border border-white/10 bg-slate-950/75 px-3 py-2.5 text-sm text-white outline-none focus:border-sky-400/50"
                  >
                    {voices.length === 0 && <option value="">No voices yet (create in Voices)</option>}
                    {voices.map((v) => (
                      <option key={v.id} value={v.id}>
                        {v.name} ({v.lang.toUpperCase()}
                        {v.age_group ? ` • ${v.age_group}` : ""}
                        {v.age ? `, ${v.age}` : ""})
                      </option>
                    ))}
                  </select>
                </label>

                <label className="block text-xs text-slate-400">
                  Target Language
                  <select
                    value={lang}
                    onChange={(e) => setLang(e.target.value)}
                    className="mt-1.5 w-full rounded-xl border border-white/10 bg-slate-950/75 px-3 py-2.5 text-sm text-white outline-none focus:border-sky-400/50"
                  >
                    {STUDIO_LANGUAGES.map((l) => (
                      <option key={l.code} value={l.code}>
                        {l.name} — {l.native}
                      </option>
                    ))}
                  </select>
                </label>

                <label className="block text-xs text-slate-400">
                  Synthesis Model
                  <select
                    value={model}
                    onChange={(e) => setModel(e.target.value)}
                    className="mt-1.5 w-full rounded-xl border border-white/10 bg-slate-950/75 px-3 py-2.5 text-sm text-white outline-none focus:border-sky-400/50"
                  >
                    {models.map((m) => (
                      <option key={m.name} value={m.name}>
                        {m.label} ({m.license_name})
                      </option>
                    ))}
                  </select>
                </label>
              </div>
            </TiltCard>

            <TiltCard className="p-5" maxTilt={4}>
              <div className="mb-3 flex items-center gap-2">
                <Cpu className="h-4 w-4 text-rose-400" />
                <h2 className="text-sm font-semibold uppercase tracking-wider text-slate-200">
                  Prosody Controls
                </h2>
              </div>
              <div className="space-y-4">
                <div>
                  <div className="mb-1 flex justify-between text-xs text-slate-300">
                    <span>Expressiveness</span>
                    <span>{expressiveness.toFixed(2)}</span>
                  </div>
                  <input
                    type="range"
                    min={0.2}
                    max={1.4}
                    step={0.05}
                    value={expressiveness}
                    onChange={(e) => setExpressiveness(Number(e.target.value))}
                    className="w-full accent-rose-500"
                  />
                </div>
                <div>
                  <div className="mb-1 flex justify-between text-xs text-slate-300">
                    <span>Pace</span>
                    <span>{speed.toFixed(2)}x</span>
                  </div>
                  <input
                    type="range"
                    min={0.75}
                    max={1.35}
                    step={0.05}
                    value={speed}
                    onChange={(e) => setSpeed(Number(e.target.value))}
                    className="w-full accent-sky-400"
                  />
                </div>
              </div>
            </TiltCard>
          </div>
        </main>
      )}

      {/* Voices Bento */}
      {tab === "voices" && (
        <main className="grid grid-cols-1 gap-5 lg:grid-cols-12">
          <TiltCard className="p-6 lg:col-span-5" maxTilt={3}>
            <h2 className="mb-4 flex items-center gap-2 text-sm font-semibold uppercase tracking-wider text-slate-200">
              <Plus className="h-4 w-4 text-orange-400" />
              Create &amp; Clone Your Voice
            </h2>
            <form onSubmit={(e) => void handleCreateVoice(e)} className="space-y-4">
              <label className="block text-xs text-slate-400">
                Voice Name
                <input
                  type="text"
                  value={newVoiceName}
                  onChange={(e) => setNewVoiceName(e.target.value)}
                  placeholder="e.g. Spidy Tamil"
                  className="mt-1.5 w-full rounded-xl border border-white/10 bg-slate-950/75 px-3 py-2.5 text-sm text-white outline-none focus:border-sky-400/50"
                />
              </label>
              <label className="block text-xs text-slate-400">
                Primary Language
                <select
                  value={newVoiceLang}
                  onChange={(e) => setNewVoiceLang(e.target.value)}
                  className="mt-1.5 w-full rounded-xl border border-white/10 bg-slate-950/75 px-3 py-2.5 text-sm text-white outline-none"
                >
                  {STUDIO_LANGUAGES.map((l) => (
                    <option key={l.code} value={l.code}>
                      {l.name} — {l.native}
                    </option>
                  ))}
                </select>
              </label>
              <button type="submit" className="clay-cta w-full rounded-2xl py-2.5 text-sm font-semibold text-white">
                Create Voice Profile
              </button>
            </form>

            <div className="mt-6 border-t border-white/10 pt-5">
              <h3 className="mb-3 text-xs font-semibold uppercase tracking-wider text-sky-300">
                Attach Reference Audio (Zero-Shot Cloning)
              </h3>
              <div className="space-y-3">
                <label className="block text-xs text-slate-400">
                  Target Voice to Clone Into
                  <select
                    value={selectedVoice}
                    onChange={(e) => setSelectedVoice(e.target.value)}
                    className="mt-1 w-full rounded-xl border border-white/10 bg-slate-950/75 px-3 py-2 text-sm text-white outline-none"
                  >
                    {voices.length === 0 && <option value="">Create a voice profile above</option>}
                    {voices.map((v) => (
                      <option key={v.id} value={v.id}>
                        {v.name} ({v.lang.toUpperCase()})
                      </option>
                    ))}
                  </select>
                </label>
                <label className="block text-xs text-slate-400">
                  What is spoken in the clip? (optional, improves accuracy)
                  <input
                    type="text"
                    value={cloneTranscript}
                    onChange={(e) => setCloneTranscript(e.target.value)}
                    placeholder="Exact words spoken in your 5-15s clip..."
                    className="mt-1 w-full rounded-xl border border-white/10 bg-slate-950/75 px-3 py-2 text-xs text-white outline-none"
                  />
                </label>
                <div className="grid grid-cols-2 gap-2.5">
                  <button
                    type="button"
                    disabled={uploadingRef}
                    onClick={() => void toggleMicRecording()}
                    className={`clay-pill flex items-center justify-center gap-2 rounded-2xl px-3 py-2.5 text-xs font-semibold ${
                      recordingMic ? "text-rose-300 ring-1 ring-rose-400/50" : "text-white"
                    }`}
                  >
                    {recordingMic ? <Square className="h-3.5 w-3.5 fill-current" /> : <Mic className="h-3.5 w-3.5 text-orange-400" />}
                    <span>{recordingMic ? "Stop & Save" : "Record Mic"}</span>
                  </button>
                  <label className="clay-pill flex cursor-pointer items-center justify-center gap-2 rounded-2xl px-3 py-2.5 text-xs font-semibold text-white">
                    <Upload className="h-3.5 w-3.5 text-sky-400" />
                    <span>{uploadingRef ? "Uploading..." : "Upload Audio"}</span>
                    <input
                      type="file"
                      accept="audio/*,.wav,.mp3,.m4a,.ogg,.flac,.webm"
                      className="hidden"
                      onChange={(e) => {
                        const file = e.target.files?.[0];
                        if (file) {
                          void attachReferenceBlob(selectedVoice, file, file.name);
                          e.target.value = "";
                        }
                      }}
                    />
                  </label>
                </div>
              </div>
            </div>
          </TiltCard>

          <TiltCard className="p-6 lg:col-span-7" maxTilt={2.5}>
            <h2 className="mb-4 flex items-center gap-2 text-sm font-semibold uppercase tracking-wider text-slate-200">
              <Mic2 className="h-4 w-4 text-sky-400" />
              Local Voice Library ({voices.length})
            </h2>
            <div className="space-y-2.5">
              {voices.length === 0 ? (
                <p className="rounded-2xl border border-dashed border-white/10 p-6 text-center text-sm text-slate-400">
                  No local voices yet. Create your first voice profile to begin cloning or synthesis.
                </p>
              ) : (
                voices.map((v) => (
                  <div
                    key={v.id}
                    className="flex items-center justify-between rounded-2xl border border-white/10 bg-slate-950/50 px-4 py-3"
                  >
                    <div>
                      <div className="flex items-center gap-2 font-medium text-white">
                        <span>{v.name}</span>
                        {v.sample && (
                          <span className="rounded-full border border-sky-400/30 bg-sky-500/10 px-2 py-0.5 text-[10px] text-sky-300">
                            Sample
                          </span>
                        )}
                      </div>
                      <div className="text-xs text-slate-400">
                        {v.lang.toUpperCase()}
                        {v.age_group ? ` • ${v.age_group}` : ""}
                        {v.gender ? ` ${v.gender}` : ""}
                        {v.age ? ` (${v.age} yrs)` : ""}
                        {" • "}
                        {v.has_reference ? "Reference Ready" : "Needs Reference Clip"}
                      </div>
                      {v.description && (
                        <div className="mt-0.5 text-xs text-slate-500">{v.description}</div>
                      )}
                    </div>
                    <button
                      type="button"
                      onClick={() => void handleDeleteVoice(v.id)}
                      className="rounded-xl p-2 text-slate-400 hover:bg-rose-500/15 hover:text-rose-300"
                      title="Delete voice"
                    >
                      <Trash2 className="h-4 w-4" />
                    </button>
                  </div>
                ))
              )}
            </div>
          </TiltCard>
        </main>
      )}

      {/* Train & Convert Bento */}
      {tab === "train" && (
        <main className="grid grid-cols-1 gap-5 lg:grid-cols-12">
          <TiltCard className="p-6 lg:col-span-6" maxTilt={3}>
            <h2 className="mb-4 flex items-center gap-2 text-sm font-semibold uppercase tracking-wider text-slate-200">
              <Zap className="h-4 w-4 text-orange-400" />
              RVC Voice Model Training (Applio)
            </h2>
            <div className="space-y-4">
              <label className="block text-xs text-slate-400">
                Target Voice Profile
                <select
                  value={selectedVoice}
                  onChange={(e) => setSelectedVoice(e.target.value)}
                  className="mt-1.5 w-full rounded-xl border border-white/10 bg-slate-950/75 px-3 py-2.5 text-sm text-white outline-none"
                >
                  {voices.length === 0 && <option value="">No voices yet (create in Voices)</option>}
                  {voices.map((v) => (
                    <option key={v.id} value={v.id}>
                      {v.name} ({v.lang})
                    </option>
                  ))}
                </select>
              </label>
              <div>
                <div className="mb-1 flex justify-between text-xs text-slate-300">
                  <span>Training Epochs</span>
                  <span>{trainEpochs} epochs</span>
                </div>
                <input
                  type="range"
                  min={25}
                  max={500}
                  step={25}
                  value={trainEpochs}
                  onChange={(e) => setTrainEpochs(Number(e.target.value))}
                  className="w-full accent-orange-400"
                />
              </div>
              <div className="flex flex-wrap gap-2.5">
                <button
                  type="button"
                  disabled={!selectedVoice}
                  onClick={async () => {
                    try {
                      const res = await client.rpc<{ job: string; batch_size: number }>("train.start", {
                        voice: selectedVoice,
                        epochs: trainEpochs,
                      });
                      setTrainStatus(`Running ${res.job} (batch ${res.batch_size})`);
                    } catch (err) {
                      setStatusNote(err instanceof Error ? err.message : "Train start failed");
                    }
                  }}
                  className="clay-cta rounded-2xl px-5 py-2.5 text-sm font-semibold text-white disabled:opacity-50"
                >
                  Start Training
                </button>
                <button
                  type="button"
                  onClick={async () => {
                    await client.rpc("train.pause");
                    setTrainStatus("Paused");
                  }}
                  className="clay-pill rounded-2xl px-4 py-2.5 text-sm text-slate-200"
                >
                  Pause
                </button>
                <button
                  type="button"
                  onClick={async () => {
                    await client.rpc("train.cancel");
                    setTrainStatus("Cancelled");
                  }}
                  className="clay-pill rounded-2xl px-4 py-2.5 text-sm text-rose-300"
                >
                  Cancel
                </button>
              </div>
            </div>
          </TiltCard>

          <TiltCard className="p-6 lg:col-span-6" maxTilt={2.5}>
            <h2 className="mb-3 flex items-center gap-2 text-sm font-semibold uppercase tracking-wider text-slate-200">
              <Activity className="h-4 w-4 text-sky-400" />
              Pipeline &amp; Checkpoint Guard
            </h2>
            <p className="text-sm text-slate-300">
              Training runs in an isolated Python 3.12 Applio worker. TTS workers automatically release GPU
              VRAM before preprocessing begins, and checkpoints are verified via safe pickletools opcode
              scanning before loading.
            </p>
            <div className="mt-4 rounded-2xl border border-white/10 bg-slate-950/60 px-4 py-3 text-xs text-slate-300">
              Status: <span className="font-semibold text-sky-300">{trainStatus}</span>
            </div>
          </TiltCard>
        </main>
      )}

      {/* Redub Studio Bento */}
      {tab === "redub" && (
        <main className="grid grid-cols-1 gap-5 lg:grid-cols-12">
          <TiltCard className="p-6 lg:col-span-7" maxTilt={2.5}>
            <h2 className="mb-4 flex items-center gap-2 text-sm font-semibold uppercase tracking-wider text-slate-200">
              <Clapperboard className="h-4 w-4 text-orange-400" />
              Video &amp; Audio Redub Pipeline
            </h2>
            <div className="space-y-4">
              <label className="block text-xs text-slate-400">
                Local Media File Path
                <input
                  type="text"
                  value={redubPath}
                  onChange={(e) => setRedubPath(e.target.value)}
                  placeholder="/path/to/video.mp4 or audio.wav"
                  className="mt-1.5 w-full rounded-xl border border-white/10 bg-slate-950/75 px-3 py-2.5 text-sm text-white outline-none"
                />
              </label>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <label className="block text-xs text-slate-400">
                  Source Language
                  <select
                    value={redubSourceLang}
                    onChange={(e) => setRedubSourceLang(e.target.value)}
                    className="mt-1.5 w-full rounded-xl border border-white/10 bg-slate-950/75 px-3 py-2.5 text-sm text-white outline-none"
                  >
                    {STUDIO_LANGUAGES.map((l) => (
                      <option key={l.code} value={l.code}>
                        {l.name} — {l.native}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="block text-xs text-slate-400">
                  Target Dub Language
                  <select
                    value={redubTargetLang}
                    onChange={(e) => setRedubTargetLang(e.target.value)}
                    className="mt-1.5 w-full rounded-xl border border-white/10 bg-slate-950/75 px-3 py-2.5 text-sm text-white outline-none"
                  >
                    {STUDIO_LANGUAGES.map((l) => (
                      <option key={l.code} value={l.code}>
                        {l.name} — {l.native}
                      </option>
                    ))}
                  </select>
                </label>
              </div>
              <div className="flex flex-wrap gap-2.5">
                <button
                  type="button"
                  onClick={async () => {
                    try {
                      const res = await client.rpc<{ job: string; target_nllb: string }>("redub.dub", {
                        path: redubPath,
                        source_lang: redubSourceLang,
                        target_lang: redubTargetLang,
                      });
                      setRedubStatus(`Queued ${res.job} (${res.target_nllb})`);
                    } catch (err) {
                      setStatusNote(err instanceof Error ? err.message : "Redub failed");
                    }
                  }}
                  className="clay-cta rounded-2xl px-5 py-2.5 text-sm font-semibold text-white"
                >
                  Start Redub
                </button>
                <button
                  type="button"
                  onClick={async () => {
                    await client.rpc("redub.cancel");
                    setRedubStatus("Cancelled");
                  }}
                  className="clay-pill rounded-2xl px-4 py-2.5 text-sm text-rose-300"
                >
                  Cancel
                </button>
              </div>
            </div>
          </TiltCard>

          <TiltCard className="p-6 lg:col-span-5" maxTilt={3}>
            <h2 className="mb-3 flex items-center gap-2 text-sm font-semibold uppercase tracking-wider text-slate-200">
              <Activity className="h-4 w-4 text-sky-400" />
              BS.1770 Mix &amp; Subtitles
            </h2>
            <p className="text-sm text-slate-300">
              Combines Whisper large-v3-turbo ASR, NLLB-200 translation, Demucs stem separation,
              adaptive background ducking, -1 dBFS limiting, and ASS/SRT subtitle muxing.
            </p>
            <div className="mt-4 rounded-2xl border border-white/10 bg-slate-950/60 px-4 py-3 text-xs text-slate-300">
              Pipeline: <span className="font-semibold text-sky-300">{redubStatus}</span>
            </div>
          </TiltCard>
        </main>
      )}

      {/* Book Studio Bento */}
      {tab === "book" && (
        <main className="grid grid-cols-1 gap-5 lg:grid-cols-12">
          <TiltCard className="p-6 lg:col-span-7" maxTilt={2.5}>
            <h2 className="mb-4 flex items-center gap-2 text-sm font-semibold uppercase tracking-wider text-slate-200">
              <BookOpen className="h-4 w-4 text-sky-400" />
              Audiobook &amp; Multi-Speaker Casting
            </h2>
            <div className="space-y-4">
              <label className="block text-xs text-slate-400">
                Book Title
                <input
                  type="text"
                  value={bookTitle}
                  onChange={(e) => setBookTitle(e.target.value)}
                  className="mt-1.5 w-full rounded-xl border border-white/10 bg-slate-950/75 px-3 py-2.5 text-sm text-white outline-none"
                />
              </label>
              <textarea
                value={bookText}
                onChange={(e) => setBookText(e.target.value)}
                rows={6}
                className="w-full resize-none rounded-2xl border border-white/10 bg-slate-950/60 p-4 text-sm text-slate-100 outline-none focus:border-sky-400/50"
              />
              <div className="flex flex-wrap gap-2.5">
                <button
                  type="button"
                  onClick={async () => {
                    try {
                      const res = await client.rpc<{ chapters: { title: string; text: string }[] }>(
                        "text.import",
                        { title: bookTitle, text: bookText }
                      );
                      setBookChapters(res.chapters);
                      setStatusNote(`Parsed ${res.chapters.length} chapter(s).`);
                    } catch (err) {
                      setStatusNote(err instanceof Error ? err.message : "Book import failed");
                    }
                  }}
                  className="clay-pill rounded-2xl px-4 py-2.5 text-sm font-medium text-white"
                >
                  Parse Chapters
                </button>
                <button
                  type="button"
                  onClick={async () => {
                    try {
                      const res = await client.rpc<{ job: string }>("book.start", {
                        id: bookTitle.toLowerCase().replace(/[^a-z0-9]+/g, "-") || "book-1",
                      });
                      setStatusNote(`Audiobook synthesis started (${res.job}).`);
                    } catch (err) {
                      setStatusNote(err instanceof Error ? err.message : "Book start failed");
                    }
                  }}
                  className="clay-cta rounded-2xl px-5 py-2.5 text-sm font-semibold text-white"
                >
                  Synthesize Audiobook
                </button>
              </div>
            </div>
          </TiltCard>

          <TiltCard className="p-6 lg:col-span-5" maxTilt={3}>
            <h2 className="mb-3 flex items-center gap-2 text-sm font-semibold uppercase tracking-wider text-slate-200">
              <AudioWaveform className="h-4 w-4 text-orange-400" />
              Detected Chapters ({bookChapters.length})
            </h2>
            <div className="space-y-2">
              {bookChapters.length === 0 ? (
                <p className="rounded-2xl border border-dashed border-white/10 p-5 text-center text-xs text-slate-400">
                  Click &ldquo;Parse Chapters&rdquo; to split your manuscript or EPUB into chapters.
                </p>
              ) : (
                bookChapters.map((c, idx) => (
                  <div
                    key={`${c.title}-${idx}`}
                    className="rounded-2xl border border-white/10 bg-slate-950/50 px-3.5 py-2.5 text-xs"
                  >
                    <div className="font-semibold text-white">{c.title}</div>
                    <div className="text-slate-400">{c.text.split(/\s+/).length} words</div>
                  </div>
                ))
              )}
            </div>
          </TiltCard>
        </main>
      )}

      {/* Settings & Model License Matrix */}
      {tab === "settings" && (
        <main className="grid grid-cols-1 gap-5 lg:grid-cols-12">
          <TiltCard className="p-6 lg:col-span-5" maxTilt={3}>
            <h2 className="mb-4 flex items-center gap-2 text-sm font-semibold uppercase tracking-wider text-slate-200">
              <Globe className="h-4 w-4 text-sky-400" />
              Local Engine Connection
            </h2>
            <div className="space-y-4">
              <label className="block text-xs text-slate-400">
                API Endpoint
                <input
                  type="url"
                  value={apiUrl}
                  onChange={(e) => setApiUrl(e.target.value)}
                  className="mt-1.5 w-full rounded-xl border border-white/10 bg-slate-950/75 px-3 py-2.5 text-sm text-white outline-none"
                />
              </label>
              <label className="block text-xs text-slate-400">
                Bearer Token (optional on loopback)
                <input
                  type="password"
                  value={token}
                  onChange={(e) => setToken(e.target.value)}
                  placeholder="Paste token from data/api/token"
                  className="mt-1.5 w-full rounded-xl border border-white/10 bg-slate-950/75 px-3 py-2.5 text-sm text-white outline-none"
                />
              </label>
              <button
                type="button"
                onClick={() => void refresh()}
                className="clay-pill w-full rounded-2xl py-2.5 text-sm font-medium text-white"
              >
                Test Connection
              </button>
            </div>
          </TiltCard>

          <TiltCard className="p-6 lg:col-span-7" maxTilt={2.5}>
            <h2 className="mb-4 flex items-center gap-2 text-sm font-semibold uppercase tracking-wider text-slate-200">
              <ShieldCheck className="h-4 w-4 text-emerald-400" />
              Model Packs &amp; Sovereignty Licenses
            </h2>
            <div className="space-y-3">
              {models.map((m) => {
                const badge = TIER_BADGE[m.license_tier];
                return (
                  <div
                    key={m.name}
                    className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-white/10 bg-slate-950/50 px-4 py-3"
                  >
                    <div>
                      <div className="font-medium text-white">{m.label}</div>
                      <div className="text-xs text-slate-400">{m.license_name}</div>
                    </div>
                    <div className="flex items-center gap-2">
                      <span className={`rounded-full border px-2.5 py-0.5 text-xs font-medium ${badge.cls}`}>
                        {badge.label}
                      </span>
                      <span className="rounded-full border border-white/10 bg-white/5 px-2.5 py-0.5 text-xs text-slate-300">
                        {m.status}
                      </span>
                    </div>
                  </div>
                );
              })}
            </div>
          </TiltCard>
        </main>
      )}
    </div>
  );
}
