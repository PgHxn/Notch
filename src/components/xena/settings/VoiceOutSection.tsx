import type { Send, TtsVoices, VendorName, VoiceModels, VoicePayload } from "./types";
import VendorVoicePanel from "./VendorVoicePanel";

interface Props {
  voice: VoicePayload;
  models: VoiceModels | null;
  send: Send;
  connected: boolean;
  ttsVoices: TtsVoices | null;
  keyError: string | null;
}

const VOICE_LABEL: Record<string, string> = {
  "id-ID-GadisNeural": "Gadis (wanita, bawaan)",
  "id-ID-ArdiNeural": "Ardi (pria)",
};

const VENDORS: VendorName[] = ["elevenlabs", "cartesia"];
const VENDOR_PREFIX = "vendor:";

// Suara balasan Xena: edge-tts (bawaan), API (provider, ElevenLabs, atau Cartesia), atau suara Windows offline.
export default function VoiceOutSection({ voice, models, send, connected, ttsVoices, keyError }: Props) {
  const t = voice.tts;
  const update = (values: Record<string, unknown>) => send({ type: "voice_update", values });
  const ttsModels = models && models.kind === "tts" && models.providerId === t.provider ? models : null;
  const vendor = VENDORS.find((name) => name === t.engine);
  const useApi = t.engine === "api" || vendor !== undefined;

  const pickService = (value: string) => {
    if (value.startsWith(VENDOR_PREFIX)) return update({ tts_engine: value.slice(VENDOR_PREFIX.length) });
    const id = value || null;
    update({ tts_engine: "api", tts_provider_id: id, ...(id !== t.provider && { tts_api_model: "" }) });
  };

  return (
    <section className="xena-set-section">
      <header>
        <h2>Suara Xena (balasan)</h2>
        <p>
          Kalau kamu bicara lewat tombol bicara, Xena menjawab dengan suara dan teks. Kalau kamu mengetik, jawabannya teks saja. Jawaban panjang
          cukup diringkas 1–2 kalimat yang dibacakan; lengkapnya tetap di panel. Tahan tombol bicara lagi untuk menghentikan bacaan.
        </p>
      </header>

      <label className="xena-set-check">
        <input type="checkbox" checked={t.muted} disabled={!connected} onChange={(e) => send({ type: "tts_mute", muted: e.target.checked })} />
        Bisukan suara (balasan hanya teks)
      </label>
      <label className="xena-set-check">
        <input type="checkbox" checked={t.readAll} disabled={!connected} onChange={(e) => update({ tts_read_all: e.target.checked })} />
        Bacakan jawaban panjang secara lengkap (bukan ringkasnya)
      </label>
      <p className="xena-set-note">Bisa juga lewat ucapan: &ldquo;bacakan semua&rdquo;, &ldquo;ringkas saja&rdquo;, atau &ldquo;stop&rdquo;.</p>

      <label className="xena-set-check">
        <input type="radio" name="tts-engine" checked={t.engine === "edge"} disabled={!connected} onChange={() => update({ tts_engine: "edge" })} />
        Bawaan (edge-tts): suara Indonesia yang natural, butuh internet, gratis
      </label>
      <label className="xena-set-check">
        <input type="radio" name="tts-engine" checked={useApi} disabled={!connected} onChange={() => update({ tts_engine: "api" })} />
        API: suara dari layanan pilihanmu (ElevenLabs, Cartesia, Kenari, dan sejenisnya); teks balasan dikirim ke layanan itu, biasanya berbayar
      </label>
      <label className="xena-set-check">
        <input type="radio" name="tts-engine" checked={t.engine === "offline"} disabled={!connected} onChange={() => update({ tts_engine: "offline" })} />
        Offline: suara Windows di laptop ini, tanpa internet
      </label>

      {t.engine !== "offline" && (
        <label className="xena-set-field">
          Suara bawaan (edge-tts)
          <select value={t.voice} disabled={!connected} onChange={(e) => update({ tts_voice: e.target.value })}>
            {t.voices.map((v) => (
              <option key={v} value={v}>{VOICE_LABEL[v] ?? v}</option>
            ))}
          </select>
        </label>
      )}

      {useApi && (
        <label className="xena-set-field">
          Layanan
          <select value={vendor ? VENDOR_PREFIX + vendor : t.provider ?? ""} disabled={!connected} onChange={(e) => pickService(e.target.value)}>
            <option value="">Pilih layanan…</option>
            {VENDORS.map((name) => (
              <option key={name} value={VENDOR_PREFIX + name}>{t.vendors[name]?.label ?? name}</option>
            ))}
            {voice.apiProviders.map((p) => (
              <option key={p.id} value={p.id}>{p.name}</option>
            ))}
          </select>
        </label>
      )}

      {vendor && (
        <VendorVoicePanel key={vendor} vendor={vendor} tts={t} voices={ttsVoices} send={send} connected={connected} error={keyError} />
      )}

      {t.engine === "api" && (
        <>
          <label className="xena-set-field">
            Model suara
            <input
              list="xena-tts-models"
              defaultValue={t.model}
              key={`${t.provider}-${t.model}`}
              placeholder={t.defaultModel || "mis. kokoro-tts"}
              disabled={!connected || !t.provider}
              onBlur={(e) => {
                const value = e.target.value.trim();
                if (value !== t.model) update({ tts_api_model: value });
              }}
            />
            <datalist id="xena-tts-models">
              {(ttsModels?.models ?? []).map((m) => (
                <option key={m} value={m} />
              ))}
            </datalist>
          </label>
          <label className="xena-set-field">
            Nama suara (sesuai dokumentasi provider; boleh kosong)
            <input
              defaultValue={t.apiVoice}
              key={`v-${t.apiVoice}`}
              disabled={!connected || !t.provider}
              onBlur={(e) => {
                const value = e.target.value.trim();
                if (value !== t.apiVoice) update({ tts_api_voice: value });
              }}
            />
          </label>
          <div className="xena-set-row">
            <button
              type="button"
              className="xena-set-btn"
              disabled={!connected || !t.provider}
              onClick={() => send({ type: "voice_api_models", provider_id: t.provider, kind: "tts" })}
            >
              Cari model
            </button>
            {ttsModels && ttsModels.message && <span className="xena-set-hint">{ttsModels.message}</span>}
            {ttsModels && !ttsModels.message && ttsModels.models.length > 0 && (
              <span className="xena-set-hint">
                {ttsModels.models.length} model {ttsModels.filtered ? "suara" : "(semua; tidak ada yang tampak seperti model suara)"} ditemukan. Ketik untuk memilih.
              </span>
            )}
          </div>
          <div className="xena-set-row">
            <span className={`xena-chip ${t.api.ready ? "ok" : "bad"}`}>{t.api.ready ? "Siap" : "Belum siap"}</span>
            {t.api.cooldown && <span className="xena-chip">Dijeda: saldo atau batas provider</span>}
            <span className="xena-set-hint">Terpakai hari ini: {t.api.usedChars} dari {t.api.limitChars} karakter</span>
          </div>
          {t.api.problem && <div className="xena-set-banner warn">{t.api.problem}</div>}
          <label className="xena-set-field">
            Batas harian teks yang dikirim (karakter)
            <input
              type="number"
              min={500}
              max={200000}
              defaultValue={t.dailyChars}
              key={t.dailyChars}
              disabled={!connected}
              onBlur={(e) => {
                const n = Number(e.target.value);
                if (Number.isInteger(n) && n >= 500 && n <= 200000 && n !== t.dailyChars) update({ tts_api_daily_chars: n });
              }}
            />
          </label>
          <p className="xena-set-note">
            Kalau provider gagal atau saldonya habis, Xena otomatis memakai suara bawaan. Jangan menambahkan kartu pembayaran di akun provider kalau
            ingin tetap gratis.
          </p>
        </>
      )}

      {t.engine === "offline" && (
        <div className={`xena-set-banner ${t.offline.voice ? "ok" : "warn"}`}>
          {!t.offline.checked
            ? "Memeriksa suara Windows berbahasa Indonesia…"
            : t.offline.voice
              ? `Suara offline: ${t.offline.voice}`
              : "Belum ada suara Windows berbahasa Indonesia di laptop ini, jadi mode offline belum bisa bicara. Tambahkan lewat Pengaturan Windows › Waktu & bahasa › Ucapan, atau pakai suara bawaan."}
        </div>
      )}

      <div className="xena-set-row">
        <button type="button" className="xena-set-btn primary" disabled={!connected} onClick={() => send({ type: "tts_test" })}>
          Coba suara
        </button>
        <span className="xena-set-hint">Xena mengucapkan satu kalimat contoh dengan pengaturan di atas.</span>
      </div>
      {t.engine !== "offline" && (
        <p className="xena-set-note">
          Saat internet putus, Xena otomatis mencoba suara Windows offline (bila ada suara Indonesia). Kalau tidak ada, jawaban tetap tampil sebagai teks.
        </p>
      )}
    </section>
  );
}
