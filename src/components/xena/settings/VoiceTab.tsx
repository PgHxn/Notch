import { useEffect, useState } from "react";
import type { Send, TtsVoices, VoiceModels, VoicePayload } from "./types";
import VoiceOutSection from "./VoiceOutSection";
import VoiceprintSection from "./VoiceprintSection";

interface Props {
  voice: VoicePayload | null;
  models: VoiceModels | null;
  ttsVoices: TtsVoices | null;
  send: Send;
  connected: boolean;
  error: { context: string; message: string } | null;
}

const DEFAULT_COMBO = "Ctrl+Alt+Space";
const MODEL_INFO: Record<string, string> = {
  tiny: "tiny · ±75 MB · tercepat, kurang akurat",
  base: "base · ±150 MB · seimbang (disarankan)",
  small: "small · ±480 MB · paling akurat, lebih lambat",
};
const STATE_LABEL: Record<string, string> = {
  idle: "Belum dimuat",
  downloading: "Mengunduh model…",
  loading: "Memuat model…",
  ready: "Siap",
  error: "Gagal",
};

/** Ubah tekanan tombol jadi kombinasi seperti "Ctrl+Alt+Space". null = belum lengkap atau tidak didukung. */
function comboFromEvent(e: KeyboardEvent): string | null {
  const mods = [e.ctrlKey && "Ctrl", e.altKey && "Alt", e.shiftKey && "Shift", e.metaKey && "Win"].filter(Boolean) as string[];
  let key: string | null = null;
  if (e.code.startsWith("Key")) key = e.code.slice(3);
  else if (e.code.startsWith("Digit")) key = e.code.slice(5);
  else if (/^F\d{1,2}$/.test(e.code)) key = e.code;
  else if (e.code === "Space") key = "Space";
  if (!key || mods.length === 0) return null;
  return [...mods, key].join("+");
}

// Pengaturan suara: tombol tahan-bicara, mikrofon, dan model pengenal suara (berjalan lokal).
export default function VoiceTab({ voice, models, ttsVoices, send, connected, error }: Props) {
  const [capturing, setCapturing] = useState(false);
  const [hint, setHint] = useState<string | null>(null);
  const updateError = error && error.context === "voice_update" ? error.message : null;

  useEffect(() => {
    if (!capturing) return;
    const onKey = (e: KeyboardEvent) => {
      e.preventDefault();
      if (e.code === "Escape") {
        setCapturing(false);
        setHint(null);
        return;
      }
      if (["ControlLeft", "ControlRight", "AltLeft", "AltRight", "ShiftLeft", "ShiftRight", "MetaLeft", "MetaRight"].includes(e.code)) return;
      const combo = comboFromEvent(e);
      if (!combo) {
        setHint("Pakai minimal satu tombol Ctrl/Alt/Shift/Win ditambah huruf, angka, F1–F12, atau Space.");
        return;
      }
      setCapturing(false);
      setHint(null);
      send({ type: "voice_update", values: { ptt_shortcut: combo } });
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [capturing, send]);

  if (!voice) return <div className="xena-set-empty">{connected ? "Memuat pengaturan suara…" : "Server Xena belum jalan."}</div>;

  const busy = voice.stt.state === "downloading" || voice.stt.state === "loading";
  const ready = voice.stt.state === "ready";

  return (
    <div className="xena-set-tab">
      {!voice.enabled && <div className="xena-set-banner warn">Fitur suara tidak aktif di server ini.</div>}

      <section className="xena-set-section">
        <header>
          <h2>Tombol Bicara (Push-to-Talk)</h2>
          <p>
            Tahan tombol ini sambil bicara, lepas untuk mengirim. Bisa juga dengan menahan ikon kucing di notch sekitar sepertiga detik.
            Kalau kamu bicara, Xena menjawab dengan suara dan teks.
          </p>
        </header>
        <div className="xena-set-row">
          <span className="xena-chip ok">{capturing ? "Tekan kombinasi baru… (Esc batal)" : voice.shortcut}</span>
          <button type="button" className="xena-set-btn" disabled={!connected || capturing} onClick={() => setCapturing(true)}>
            Ubah tombol
          </button>
          <button
            type="button"
            className="xena-set-btn"
            disabled={!connected || voice.shortcut === DEFAULT_COMBO}
            onClick={() => send({ type: "voice_update", values: { ptt_shortcut: DEFAULT_COMBO } })}
          >
            Bawaan
          </button>
        </div>
        {hint && <div className="xena-set-banner warn">{hint}</div>}
        {voice.pttError && <div className="xena-set-banner warn">{voice.pttError}</div>}
        {updateError && <div className="xena-set-banner warn">{updateError}</div>}
      </section>

      <VoiceOutSection
        voice={voice}
        models={models}
        send={send}
        connected={connected}
        ttsVoices={ttsVoices}
        keyError={error && error.context === "tts_key" ? error.message : null}
      />

      <section className="xena-set-section">
        <header>
          <h2>Mikrofon</h2>
        </header>
        <label className="xena-set-field">
          Perangkat masukan
          <select
            value={voice.mic ?? ""}
            disabled={!connected}
            onChange={(e) => send({ type: "voice_update", values: { mic_device: e.target.value || null } })}
          >
            <option value="">Bawaan Windows</option>
            {voice.devices.map((d) => (
              <option key={d} value={d}>{d}</option>
            ))}
            {voice.mic && !voice.devices.includes(voice.mic) && <option value={voice.mic}>{voice.mic} (tidak terdeteksi)</option>}
          </select>
        </label>
        <p className="xena-set-note">
          Kalau Xena bilang tidak mendengar apa pun, cek Pengaturan Windows › Privasi › Mikrofon dan izinkan aplikasi desktop memakai mikrofon.
        </p>
      </section>

      <VoiceprintSection voice={voice} send={send} connected={connected} />

      <section className="xena-set-section">
        <header>
          <h2>Pengenal Suara</h2>
          <p>Pilih tempat suaramu diubah jadi teks. Rekaman hanya ada di RAM dan tidak pernah ditulis ke disk.</p>
        </header>
        <label className="xena-set-check">
          <input type="radio" name="stt-engine" checked={voice.engine === "local"} disabled={!connected}
            onChange={() => send({ type: "voice_update", values: { stt_engine: "local" } })} />
          Lokal: privat, di laptop ini, tanpa internet (kurang akurat)
        </label>
        <label className="xena-set-check">
          <input type="radio" name="stt-engine" checked={voice.engine === "api"} disabled={!connected}
            onChange={() => send({ type: "voice_update", values: { stt_engine: "api" } })} />
          API: lebih akurat, memakai model suara milik provider yang kamu pilih (Kenari, Groq, dan sejenisnya); rekaman dikirim lewat internet
        </label>
        {voice.engine === "api" && (
          <>
            <div className="xena-set-banner warn">
              Dengan API, audio ucapanmu keluar dari laptop ke provider yang dipilih. Penyaring PIN dan password hanya bekerja pada teks, jadi
              jangan menyebut data rahasia dengan suara saat mode ini. Kalau provider gagal atau batasnya habis, Xena otomatis memakai pengenal lokal.
            </div>
            <label className="xena-set-field">
              Provider
              <select
                value={voice.apiProvider ?? ""}
                disabled={!connected}
                onChange={(e) => send({ type: "voice_update", values: { stt_provider_id: e.target.value || null, stt_api_model: "" } })}
              >
                <option value="">Pilih provider…</option>
                {voice.apiProviders.map((p) => (
                  <option key={p.id} value={p.id}>{p.name}</option>
                ))}
              </select>
            </label>
            {voice.apiProviders.length === 0 && (
              <p className="xena-set-note">
                Belum ada provider yang cocok. Tambahkan di tab Otak AI (Kenari, Groq, atau provider lain yang kompatibel OpenAI), lalu kembali ke sini.
              </p>
            )}
            <label className="xena-set-field">
              Model suara
              <input
                list="xena-stt-models"
                defaultValue={voice.apiModel}
                key={`${voice.apiProvider}-${voice.apiModel}`}
                placeholder={voice.apiDefaultModel || "mis. whisper-large-v3-turbo"}
                disabled={!connected || !voice.apiProvider}
                onBlur={(e) => {
                  const value = e.target.value.trim();
                  if (value !== voice.apiModel) send({ type: "voice_update", values: { stt_api_model: value } });
                }}
              />
              <datalist id="xena-stt-models">
                {(models && models.kind === "stt" && models.providerId === voice.apiProvider ? models.models : []).map((m) => (
                  <option key={m} value={m} />
                ))}
              </datalist>
            </label>
            <div className="xena-set-row">
              <button
                type="button"
                className="xena-set-btn"
                disabled={!connected || !voice.apiProvider}
                onClick={() => send({ type: "voice_api_models", provider_id: voice.apiProvider })}
              >
                Cari model
              </button>
              {models && models.kind === "stt" && models.providerId === voice.apiProvider && models.message && <span className="xena-set-hint">{models.message}</span>}
              {models && models.kind === "stt" && models.providerId === voice.apiProvider && !models.message && models.models.length > 0 && (
                <span className="xena-set-hint">
                  {models.models.length} model {models.filtered ? "suara" : "(semua; tidak ada yang tampak seperti model suara)"} ditemukan. Ketik untuk memilih.
                </span>
              )}
            </div>
            <div className="xena-set-row">
              <span className={`xena-chip ${voice.api.ready ? "ok" : "bad"}`}>
                {voice.api.ready ? `Siap: ${voice.api.provider}` : "Belum siap"}
              </span>
              {voice.api.cooldown && <span className="xena-chip">Dijeda: batas provider tercapai</span>}
              <span className="xena-set-hint">
                Terpakai hari ini: {Math.ceil(voice.api.usedSeconds / 60)} dari {Math.round(voice.api.limitSeconds / 60)} menit
              </span>
            </div>
            {voice.api.problem && <div className="xena-set-banner warn">{voice.api.problem}</div>}
            <label className="xena-set-field">
              Batas harian audio yang dikirim (menit)
              <input
                type="number"
                min={1}
                max={600}
                defaultValue={voice.apiDailyMinutes}
                key={voice.apiDailyMinutes}
                disabled={!connected}
                onBlur={(e) => {
                  const n = Number(e.target.value);
                  if (Number.isInteger(n) && n >= 1 && n <= 600 && n !== voice.apiDailyMinutes) {
                    send({ type: "voice_update", values: { api_daily_minutes: n } });
                  }
                }}
              />
            </label>
            <p className="xena-set-note">
              Penyedia biasanya menagih minimal 10 detik per permintaan, dan sebagian punya paket gratis dengan batas. Jangan menambahkan kartu
              pembayaran di akun provider kalau kamu ingin tetap gratis.
            </p>
          </>
        )}
        <h3>Model lokal {voice.engine === "api" ? "(cadangan)" : ""}</h3>
        <p className="xena-set-note">Diunduh sekali saat pertama dipakai.</p>
        <label className="xena-set-field">
          Model
          <select
            value={voice.sttModel}
            disabled={!connected || busy}
            onChange={(e) => send({ type: "voice_update", values: { stt_model: e.target.value } })}
          >
            {voice.sttModels.map((m) => (
              <option key={m} value={m}>{MODEL_INFO[m] ?? m}</option>
            ))}
          </select>
        </label>
        <div className="xena-set-row">
          <span className={`xena-chip ${ready ? "ok" : voice.stt.state === "error" ? "bad" : ""}`}>{STATE_LABEL[voice.stt.state] ?? voice.stt.state}</span>
          <span className="xena-set-hint">{voice.stt.downloaded ? "Model sudah ada di laptop." : "Model belum diunduh."}</span>
          <button type="button" className="xena-set-btn primary" disabled={!connected || busy || ready} onClick={() => send({ type: "voice_prepare" })}>
            {voice.stt.downloaded ? "Muat sekarang" : "Unduh dan siapkan"}
          </button>
        </div>
        {voice.stt.error && <div className="xena-set-banner warn">{voice.stt.error}</div>}
      </section>
    </div>
  );
}
