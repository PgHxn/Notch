import { useEffect, useRef, useState } from "react";
import { invoke } from "@tauri-apps/api/core";
import type { PresetInfo, ProviderInfo, Send, SettingsPayload, TestResult } from "./types";

interface Props {
  settings: SettingsPayload;
  send: Send;
  testResult: TestResult | null;
  savedTick: number;
  error: { context: string; message: string } | null;
  freedNote: string | null;
  connected: boolean;
}

interface Draft {
  id?: string;
  preset: string | null;
  kind: string;
  name: string;
  base_url: string;
  model: string;
  needs_key: boolean;
  apiKey: string;
  hasKey: boolean;
  keyUrl: string | null;
  note: string | null;
}

const OLLAMA_ID = "ollama";
const GB = 1024 ** 3;

function openUrl(url: string) {
  invoke("open_external_url", { url }).catch(() => {});
}

function draftFromPreset(p: PresetInfo): Draft {
  return {
    preset: p.preset,
    kind: p.kind,
    name: p.name,
    base_url: p.base_url,
    model: p.default_model,
    needs_key: p.needs_key,
    apiKey: "",
    hasKey: false,
    keyUrl: p.key_url,
    note: p.note,
  };
}

function draftFromProvider(p: ProviderInfo, presets: PresetInfo[]): Draft {
  const preset = presets.find((x) => x.preset === p.preset);
  return {
    id: p.id,
    preset: p.preset,
    kind: p.kind,
    name: p.name,
    base_url: p.base_url,
    model: p.model,
    needs_key: p.needs_key,
    apiKey: "",
    hasKey: p.has_key,
    keyUrl: preset?.key_url ?? null,
    note: preset?.note ?? null,
  };
}

function providerPayload(d: Draft) {
  return {
    id: d.id,
    kind: d.kind,
    name: d.name,
    base_url: d.base_url,
    model: d.model,
    needs_key: d.needs_key,
    preset: d.preset,
  };
}

export default function ProvidersTab({ settings, send, testResult, savedTick, error, freedNote, connected }: Props) {
  const [draft, setDraft] = useState<Draft | null>(null);
  const [models, setModels] = useState<string[]>([]);
  const [pendingTest, setPendingTest] = useState<string | null>(null);
  const [testMsg, setTestMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [confirmDelete, setConfirmDelete] = useState<string | null>(null);
  const draftRef = useRef(draft);
  draftRef.current = draft;

  // Ganti model langsung dari daftar provider: pakai kunci yang sudah tersimpan, tanpa tambah provider lagi.
  const [pick, setPick] = useState<{ id: string; requestId: string; models: string[] | null; message: string | null } | null>(null);

  useEffect(() => {
    if (!pick || pick.models !== null || !testResult || testResult.request_id !== pick.requestId) return;
    setPick({ ...pick, models: testResult.ok ? testResult.models : [], message: testResult.ok ? null : testResult.message });
  }, [testResult, pick]);

  const togglePick = (p: ProviderInfo) => {
    if (pick?.id === p.id) {
      setPick(null);
      return;
    }
    const requestId = `pick-${Math.random().toString(36).slice(2, 10)}`;
    setPick({ id: p.id, requestId, models: null, message: null });
    send({
      type: "provider_test",
      request_id: requestId,
      provider: { id: p.id, kind: p.kind, name: p.name, base_url: p.base_url, model: p.model, needs_key: p.needs_key, preset: p.preset },
    });
  };

  const chooseModel = (p: ProviderInfo, model: string) => {
    send({
      type: "provider_save",
      provider: { id: p.id, kind: p.kind, name: p.name, base_url: p.base_url, model, needs_key: p.needs_key, preset: p.preset },
    });
    setPick(null);
  };

  // Simpan berhasil -> tutup formulir.
  const firstTick = useRef(savedTick);
  useEffect(() => {
    if (savedTick !== firstTick.current) {
      setDraft(null);
      setModels([]);
      setTestMsg(null);
    }
  }, [savedTick]);

  // Hasil Tes Koneksi.
  useEffect(() => {
    if (!testResult || testResult.request_id !== pendingTest) return;
    setPendingTest(null);
    setModels(testResult.models);
    setTestMsg({ ok: testResult.ok, text: testResult.message });
    const d = draftRef.current;
    if (d && testResult.ok && !d.model && testResult.models.length > 0) {
      setDraft({ ...d, model: testResult.models[0] });
    }
  }, [testResult, pendingTest]);

  const patch = (values: Partial<Draft>) => setDraft((d) => (d ? { ...d, ...values } : d));

  const startNew = (presetId: string) => {
    const preset = settings.presets.find((p) => p.preset === presetId);
    if (!preset) return;
    setDraft(draftFromPreset(preset));
    setModels([]);
    setTestMsg(null);
  };

  const runTest = () => {
    if (!draft) return;
    const id = Math.random().toString(36).slice(2, 10);
    setPendingTest(id);
    setTestMsg(null);
    send({
      type: "provider_test",
      request_id: id,
      provider: providerPayload(draft),
      api_key: draft.apiKey || undefined,
    });
  };

  const save = () => {
    if (!draft) return;
    send({ type: "provider_save", provider: providerPayload(draft), api_key: draft.apiKey || undefined });
  };

  const ollama = settings.ollama;
  const installed = ollama.models.map((m) => m.name);
  const modelOptions = installed.includes(settings.ollama_model) ? installed : [settings.ollama_model, ...installed];
  const formError = error && error.context === "provider_save" ? error.message : null;
  const canSave = !!draft && draft.name.trim() !== "" && draft.base_url.trim() !== "" && (!draft.needs_key || draft.apiKey !== "" || draft.hasKey);

  return (
    <div className="xena-set-tab">
      {!connected && <div className="xena-set-banner warn">Server Xena belum jalan. Jalankan dulu, lalu pengaturan akan terisi.</div>}

      <section className="xena-set-section">
        <header>
          <h2>Provider Cloud</h2>
          <p>Tempel API key milikmu sendiri. Kunci disimpan di Windows Credential Manager, tidak di file biasa.</p>
        </header>

        {settings.providers.length === 0 && !draft && <div className="xena-set-empty">Belum ada provider.</div>}

        <ul className="xena-set-list">
          {settings.providers.map((p) => (
            <li key={p.id} className={settings.active_id === p.id ? "is-active" : ""}>
              <label className="xena-set-radio">
                <input
                  type="radio"
                  name="active-brain"
                  checked={settings.active_id === p.id}
                  disabled={p.needs_key && !p.has_key}
                  onChange={() => send({ type: "provider_select", id: p.id })}
                />
                <span className="xena-set-item-main">
                  <strong>{p.name}</strong>
                  <small>{p.model || "model belum dipilih"}</small>
                </span>
              </label>
              <span className={`xena-chip ${p.needs_key && !p.has_key ? "bad" : "ok"}`}>
                {p.needs_key ? (p.has_key ? "Kunci tersimpan" : "Kunci kosong") : "Tanpa kunci"}
              </span>
              <button type="button" className="xena-set-btn" disabled={!connected || (p.needs_key && !p.has_key)} onClick={() => togglePick(p)}>
                Ganti model
              </button>
              <button type="button" className="xena-set-btn" onClick={() => { setDraft(draftFromProvider(p, settings.presets)); setModels([]); setTestMsg(null); }}>
                Ubah
              </button>
              {confirmDelete === p.id ? (
                <button type="button" className="xena-set-btn danger" onClick={() => { send({ type: "provider_delete", id: p.id }); setConfirmDelete(null); }}>
                  Yakin hapus?
                </button>
              ) : (
                <button type="button" className="xena-set-btn" onClick={() => setConfirmDelete(p.id)} onBlur={() => setConfirmDelete(null)}>
                  Hapus
                </button>
              )}
              {pick?.id === p.id && (
                <div className="xena-model-pick">
                  {pick.models === null && <span className="xena-set-hint">Memuat daftar model…</span>}
                  {pick.message && <span className="xena-set-hint">{pick.message}</span>}
                  {pick.models && pick.models.length === 0 && !pick.message && <span className="xena-set-hint">Provider ini tidak mengirim daftar model. Pakai tombol Ubah.</span>}
                  {pick.models?.map((m) => (
                    <button key={m} type="button" className={`xena-model-opt${m === p.model ? " is-current" : ""}`} onClick={() => chooseModel(p, m)}>
                      {m}
                    </button>
                  ))}
                </div>
              )}
            </li>
          ))}
        </ul>

        {!draft && (
          <div className="xena-set-add">
            <label htmlFor="xena-add-preset">Tambah provider</label>
            <select id="xena-add-preset" value="" onChange={(e) => e.target.value && startNew(e.target.value)}>
              <option value="">Pilih…</option>
              {settings.presets.map((p) => (
                <option key={p.preset} value={p.preset}>{p.name}</option>
              ))}
            </select>
          </div>
        )}

        {draft && (
          <form className="xena-set-form" onSubmit={(e) => { e.preventDefault(); if (canSave) save(); }}>
            <h3>{draft.id ? `Ubah ${draft.name}` : `Provider baru: ${draft.name}`}</h3>
            {draft.note && <p className="xena-set-note">{draft.note}</p>}

            <label>
              Nama
              <input value={draft.name} maxLength={40} onChange={(e) => patch({ name: e.target.value })} />
            </label>
            <label>
              Alamat API
              <input
                value={draft.base_url}
                disabled={draft.kind === "gemini"}
                placeholder="https://…/v1"
                onChange={(e) => patch({ base_url: e.target.value })}
              />
            </label>
            <label>
              Kunci API
              <input
                type="password"
                autoComplete="off"
                value={draft.apiKey}
                placeholder={draft.hasKey ? "•••••• tersimpan (kosongkan untuk mempertahankan)" : draft.needs_key ? "Tempel kunci di sini" : "Opsional"}
                onChange={(e) => patch({ apiKey: e.target.value })}
              />
              {draft.keyUrl && (
                <button type="button" className="xena-link" onClick={() => openUrl(draft.keyUrl!)}>
                  Dapatkan kunci
                </button>
              )}
            </label>
            <label>
              Model
              <input list="xena-models" value={draft.model} placeholder="Jalankan Tes Koneksi untuk melihat daftar" onChange={(e) => patch({ model: e.target.value })} />
              <datalist id="xena-models">
                {models.map((m) => <option key={m} value={m} />)}
              </datalist>
            </label>

            {testMsg && <div className={`xena-set-banner ${testMsg.ok ? "ok" : "warn"}`}>{testMsg.text}</div>}
            {formError && <div className="xena-set-banner warn">{formError}</div>}

            <div className="xena-set-actions">
              <button type="button" className="xena-set-btn" disabled={!connected || pendingTest !== null || (draft.needs_key && !draft.apiKey && !draft.hasKey)} onClick={runTest}>
                {pendingTest ? "Menguji…" : "Tes Koneksi"}
              </button>
              <button type="submit" className="xena-set-btn primary" disabled={!connected || !canSave}>
                Simpan
              </button>
              <button type="button" className="xena-set-btn" onClick={() => { setDraft(null); setTestMsg(null); }}>
                Batal
              </button>
            </div>
          </form>
        )}
      </section>

      <section className="xena-set-section">
        <header>
          <h2>Mode Offline (Ollama)</h2>
          <p>Berjalan di laptop ini tanpa internet. Ollama dan modelnya tidak ikut di installer Xena.</p>
        </header>

        <div className="xena-set-row">
          <span className={`xena-chip ${ollama.detected ? "ok" : "bad"}`}>{ollama.detected ? "Terdeteksi" : "Tidak terdeteksi"}</span>
          <button type="button" className="xena-set-btn" disabled={!connected} onClick={() => send({ type: "ollama_detect" })}>
            Segarkan
          </button>
          <button type="button" className="xena-set-btn" disabled={!connected || !ollama.detected} onClick={() => send({ type: "ram_free" })}>
            Bebaskan RAM
          </button>
          {freedNote && <span className="xena-set-hint">{freedNote}</span>}
        </div>

        {ollama.detected ? (
          <>
            <label className="xena-set-field">
              Model offline
              <select value={settings.ollama_model} onChange={(e) => send({ type: "settings_update", values: { ollama_model: e.target.value } })}>
                {modelOptions.map((name) => {
                  const m = ollama.models.find((x) => x.name === name);
                  return (
                    <option key={name} value={name}>
                      {name}{m ? ` · ${(m.size / GB).toFixed(1)} GB` : " (belum terpasang)"}{ollama.loaded.includes(name) ? " · di RAM" : ""}
                    </option>
                  );
                })}
              </select>
            </label>
            {!installed.includes(settings.ollama_model) && (
              <div className="xena-set-guide">
                <p>
                  Model <code>{settings.ollama_model}</code> belum diunduh. Buka menu Start, ketik <strong>PowerShell</strong>,
                  tekan Enter. Di jendela yang muncul, ketik atau tempel perintah ini lalu tekan Enter:{" "}
                  <code>ollama pull {settings.ollama_model}</code>
                </p>
                <p>
                  Tunggu sampai muncul tulisan <em>success</em> (butuh internet, ukurannya beberapa GB), lalu klik <em>Segarkan</em> di
                  sini.
                </p>
              </div>
            )}
            <label className="xena-set-check">
              <input
                type="radio"
                name="active-brain"
                checked={settings.active_id === OLLAMA_ID}
                onChange={() => send({ type: "provider_select", id: OLLAMA_ID })}
              />
              Jadikan Ollama sebagai otak utama
            </label>
          </>
        ) : (
          <div className="xena-set-guide">
            <p>Ollama belum terdeteksi di 127.0.0.1:11434. Untuk memakai mode offline ada 3 langkah, cukup sekali:</p>
            <ol>
              <li>
                <strong>Pasang Ollama.</strong> Buka{" "}
                <button type="button" className="xena-link" onClick={() => openUrl("https://ollama.com/download")}>ollama.com/download</button>,
                unduh installer Windows (OllamaSetup.exe), jalankan, lalu klik Install. Setelah selesai, Ollama jalan sendiri di
                latar belakang (ikonnya ada di dekat jam).
              </li>
              <li>
                <strong>Unduh modelnya.</strong> Memasang Ollama saja belum cukup, modelnya diunduh terpisah (butuh internet, ukurannya
                beberapa GB). Buka menu Start, ketik <strong>PowerShell</strong>, tekan Enter. Di jendela yang muncul, ketik atau
                tempel perintah ini lalu tekan Enter: <code>ollama pull {settings.ollama_model}</code>. Tunggu sampai muncul tulisan{" "}
                <em>success</em>.
              </li>
              <li>
                <strong>Klik Segarkan</strong> di sini.
              </li>
            </ol>
          </div>
        )}

        <label className="xena-set-check">
          <input
            type="checkbox"
            checked={settings.fallback_to_ollama}
            onChange={(e) => send({ type: "settings_update", values: { fallback_to_ollama: e.target.checked } })}
          />
          Pakai Ollama otomatis saat internet putus
        </label>
      </section>
    </div>
  );
}
