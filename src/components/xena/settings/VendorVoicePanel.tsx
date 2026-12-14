import { useState } from "react";
import type { Send, TtsInfo, TtsVoices, VendorName } from "./types";

interface Props {
  vendor: VendorName;
  tts: TtsInfo;
  voices: TtsVoices | null;
  send: Send;
  connected: boolean;
  error: string | null;
}

const FIELD: Record<VendorName, { voice: string; model: string }> = {
  elevenlabs: { voice: "tts_eleven_voice", model: "tts_eleven_model" },
  cartesia: { voice: "tts_cartesia_voice", model: "tts_cartesia_model" },
};

// Kunci, suara, dan model untuk ElevenLabs / Cartesia. Kunci yang sudah disimpan tidak pernah dikirim balik ke sini.
export default function VendorVoicePanel({ vendor, tts, voices, send, connected, error }: Props) {
  const [key, setKey] = useState("");
  const info = tts.vendors[vendor];
  if (!info) return null;

  const update = (field: string, value: string) => send({ type: "voice_update", values: { [field]: value } });
  const list = voices && voices.vendor === vendor ? voices : null;
  const saveKey = () => {
    if (!key.trim()) return;
    send({ type: "tts_key", vendor, api_key: key.trim() });
    setKey("");
  };

  return (
    <>
      <label className="xena-set-field">
        Kunci API {info.label}
        <input
          type="password"
          value={key}
          autoComplete="off"
          placeholder={info.hasKey ? "Tersimpan. Isi hanya untuk menggantinya." : "Tempel kunci di sini"}
          disabled={!connected}
          onChange={(e) => setKey(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && saveKey()}
        />
      </label>
      <div className="xena-set-row">
        <button type="button" className="xena-set-btn" disabled={!connected || !key.trim()} onClick={saveKey}>
          Simpan kunci
        </button>
        {info.hasKey && (
          <button type="button" className="xena-set-btn danger" disabled={!connected} onClick={() => send({ type: "tts_key", vendor, clear: true })}>
            Hapus kunci
          </button>
        )}
        <span className="xena-set-hint">Disimpan di Credential Manager Windows.</span>
      </div>
      {error && <div className="xena-set-banner warn">{error}</div>}

      <div className="xena-set-row">
        <button type="button" className="xena-set-btn" disabled={!connected || !info.hasKey} onClick={() => send({ type: "tts_voices", vendor })}>
          Cari suara
        </button>
        {list && <span className="xena-set-hint">{list.message ?? `${list.voices.length} suara ditemukan.`}</span>}
      </div>
      {list && list.voices.length > 0 && (
        <label className="xena-set-field">
          Pilih suara
          <select value={info.voice} disabled={!connected} onChange={(e) => update(FIELD[vendor].voice, e.target.value)}>
            <option value="">Pilih…</option>
            {list.voices.map((v) => (
              <option key={v.id} value={v.id}>{v.name}</option>
            ))}
          </select>
        </label>
      )}
      <label className="xena-set-field">
        ID suara
        <input
          defaultValue={info.voice}
          key={info.voice}
          disabled={!connected}
          placeholder="Pilih lewat Cari suara, atau tempel ID"
          onBlur={(e) => {
            const value = e.target.value.trim();
            if (value !== info.voice) update(FIELD[vendor].voice, value);
          }}
        />
      </label>
      <label className="xena-set-field">
        Model
        <select value={info.model} disabled={!connected} onChange={(e) => update(FIELD[vendor].model, e.target.value)}>
          {info.models.map((m) => (
            <option key={m} value={m}>{m}</option>
          ))}
        </select>
      </label>

      <div className="xena-set-row">
        <span className={`xena-chip ${info.problem ? "bad" : "ok"}`}>{info.problem ? "Belum siap" : "Siap"}</span>
        {info.cooldown && <span className="xena-chip">Dijeda: kredit atau batas layanan</span>}
        <span className="xena-set-hint">Terpakai hari ini: {tts.usedChars} dari {tts.dailyChars} karakter</span>
      </div>
      {info.problem && <div className="xena-set-banner warn">{info.problem}</div>}
      <label className="xena-set-field">
        Batas harian teks yang dikirim (karakter)
        <input
          type="number"
          min={500}
          max={200000}
          defaultValue={tts.dailyChars}
          key={tts.dailyChars}
          disabled={!connected}
          onBlur={(e) => {
            const n = Number(e.target.value);
            if (Number.isInteger(n) && n >= 500 && n <= 200000 && n !== tts.dailyChars) send({ type: "voice_update", values: { tts_api_daily_chars: n } });
          }}
        />
      </label>
      <p className="xena-set-note">
        Teks balasan Xena dikirim ke {info.label}. Kalau gagal atau kreditnya habis, Xena otomatis memakai suara bawaan.
      </p>
    </>
  );
}
