import { useState } from "react";
import type { Send, VoicePayload } from "./types";

interface Props {
  voice: VoicePayload;
  send: Send;
  connected: boolean;
}

const SENTENCES = [
  "Halo Xena, tolong kecilkan volume laptopku.",
  "Buka proyek yang sedang aku kerjakan.",
  "Bagaimana cuaca hari ini dan apa jadwalku?",
  "Putar musik yang tenang sambil aku bekerja.",
  "Ingatkan aku untuk istirahat satu jam lagi.",
];

const STRICTNESS_LABEL: Record<string, string> = {
  longgar: "Longgar · jarang menolak kamu, lebih mudah ditiru",
  normal: "Normal (disarankan)",
  ketat: "Ketat · lebih aman, kadang menolak kamu",
};

// Voiceprint: tombol bicara hanya menerima suara pemilik. Pendaftaran dan hapus dilakukan di sini.
export default function VoiceprintSection({ voice, send, connected }: Props) {
  const [confirmDelete, setConfirmDelete] = useState(false);
  const v = voice.voiceprint;
  if (!v) return null;

  const action = (name: string) => send({ type: "voiceprint", action: name });
  const busy = v.model.state === "downloading" || v.model.state === "loading";
  const full = v.pending >= v.maxSamples;
  const sentence = SENTENCES[v.pending % SENTENCES.length];

  return (
    <section className="xena-set-section">
      <header>
        <h2>Hanya Suaraku (Voiceprint)</h2>
        <p>
          Xena mengenali suaramu, jadi suara orang lain atau TV di tombol bicara diabaikan. Yang disimpan hanya angka ciri suara di laptop ini,
          bukan rekamannya, dan tidak pernah dikirim ke mana pun. Ini penyaring kenyamanan, bukan pengaman: rekaman suaramu bisa saja lolos.
        </p>
      </header>

      <div className="xena-set-row">
        <span className={`xena-chip ${v.enrolled ? "ok" : ""}`}>{v.enrolled ? "Suaramu sudah terdaftar" : "Belum terdaftar"}</span>
        <span className="xena-set-hint">
          {v.model.downloaded ? "Model sudah ada di laptop." : "Model (±26 MB) diunduh sekali."}
        </span>
        {v.model.state !== "ready" && (
          <button type="button" className="xena-set-btn" disabled={!connected || busy} onClick={() => action("prepare")}>
            {busy ? "Menyiapkan…" : v.model.downloaded ? "Muat model" : "Unduh model"}
          </button>
        )}
      </div>
      {v.model.error && <div className="xena-set-banner warn">{v.model.error}</div>}

      <label className="xena-set-check">
        <input
          type="checkbox"
          checked={v.enabled}
          disabled={!connected || !v.enrolled}
          onChange={(e) => send({ type: "voice_update", values: { voiceprint_enabled: e.target.checked } })}
        />
        Tombol bicara hanya menerima suaraku
      </label>
      {v.enabled && !v.enrolled && (
        <div className="xena-set-banner warn">Data suara tidak ditemukan, jadi semua suara diterima. Daftar ulang di bawah.</div>
      )}

      <label className="xena-set-field">
        Tingkat ketelitian
        <select
          value={v.strictness}
          disabled={!connected}
          onChange={(e) => send({ type: "voice_update", values: { voiceprint_strictness: e.target.value } })}
        >
          {Object.entries(STRICTNESS_LABEL).map(([key, label]) => (
            <option key={key} value={key}>{label}</option>
          ))}
        </select>
      </label>

      <h3>{v.enrolled ? "Daftar ulang" : "Daftarkan suaramu"}</h3>
      <p className="xena-set-note">
        Rekam minimal {v.minSamples} kalimat (boleh sampai {v.maxSamples}) di ruangan tenang dengan mikrofon yang biasa kamu pakai. Klik Rekam,
        baca kalimatnya, lalu klik Selesai.
      </p>
      {!full && <div className="xena-set-banner ok">Kalimat {v.pending + 1}: &ldquo;{sentence}&rdquo;</div>}
      <div className="xena-set-row">
        {v.recording ? (
          <>
            <button type="button" className="xena-set-btn primary" disabled={!connected} onClick={() => action("record_stop")}>
              Selesai
            </button>
            <button type="button" className="xena-set-btn" disabled={!connected} onClick={() => action("record_cancel")}>
              Batal
            </button>
            <span className="xena-chip bad">Merekam…</span>
          </>
        ) : (
          <>
            <button type="button" className="xena-set-btn primary" disabled={!connected || full} onClick={() => action("record_start")}>
              Rekam
            </button>
            <button type="button" className="xena-set-btn" disabled={!connected || v.pending < v.minSamples} onClick={() => action("save")}>
              Simpan
            </button>
            <button type="button" className="xena-set-btn" disabled={!connected || v.pending === 0} onClick={() => action("reset")}>
              Ulang dari awal
            </button>
            <span className="xena-set-hint">{v.pending} sampel</span>
          </>
        )}
      </div>
      {v.message && <p className="xena-set-note">{v.message}</p>}

      {v.enrolled && (
        <>
          {v.lastScore !== null && v.threshold !== null && (
            <p className="xena-set-note">
              Percobaan terakhir: skor {v.lastScore.toFixed(2)}, batas {v.threshold.toFixed(2)}, {v.lastOk ? "diterima" : "ditolak"}.
            </p>
          )}
          <div className="xena-set-row">
            {confirmDelete ? (
              <button type="button" className="xena-set-btn danger" onBlur={() => setConfirmDelete(false)}
                onClick={() => { action("delete"); setConfirmDelete(false); }}>
                Yakin hapus voiceprint?
              </button>
            ) : (
              <button type="button" className="xena-set-btn danger" disabled={!connected || v.recording} onClick={() => setConfirmDelete(true)}>
                Hapus voiceprint permanen
              </button>
            )}
          </div>
        </>
      )}
    </section>
  );
}
