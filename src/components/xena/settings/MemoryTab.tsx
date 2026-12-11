import { useEffect, useState } from "react";
import type { MemoryItem, MemoryPayload, Send } from "./types";

interface Props {
  memory: MemoryPayload | null;
  send: Send;
  connected: boolean;
  error: { context: string; message: string } | null;
}

const ORDER = ["fact", "style", "habit", "routine"];

function dateLabel(seconds: number): string {
  if (!seconds) return "";
  return new Date(seconds * 1000).toLocaleDateString("id-ID", { day: "numeric", month: "short", year: "numeric" });
}

// Kelola Memori: semua yang dicatat Xena tentang kamu. Lihat, ubah, dan hapus permanen.
export default function MemoryTab({ memory, send, connected, error }: Props) {
  const [editing, setEditing] = useState<{ id: number; text: string } | null>(null);
  const [confirm, setConfirm] = useState<string | null>(null);

  // Meninggalkan tab ini = semua ingatan sudah ditinjau, penanda "baru" dihapus.
  useEffect(() => () => send({ type: "memory_seen" }), [send]);

  const items = memory?.items ?? [];
  const labels = memory?.labels ?? {};
  const editError = error && error.context === "memory_update" ? error.message : null;
  const delError = error && error.context === "memory_delete" ? error.message : null;
  const ask = (key: string) => setConfirm(key);
  const sure = (key: string) => confirm === key;

  const row = (m: MemoryItem) => (
    <li key={m.id}>
      {editing?.id === m.id ? (
        <form
          className="xena-mem-edit"
          onSubmit={(e) => {
            e.preventDefault();
            send({ type: "memory_update", id: m.id, text: editing.text });
            setEditing(null);
          }}
        >
          <input value={editing.text} maxLength={200} autoFocus onChange={(e) => setEditing({ id: m.id, text: e.target.value })} />
          <button type="submit" className="xena-set-btn primary" disabled={!editing.text.trim()}>Simpan</button>
          <button type="button" className="xena-set-btn" onClick={() => setEditing(null)}>Batal</button>
        </form>
      ) : (
        <>
          <span className="xena-set-item-main">
            <strong className="xena-mem-text">{m.text}</strong>
            <small>{dateLabel(m.createdAt)}</small>
          </span>
          {m.isNew && <span className="xena-chip ok">baru</span>}
          <button type="button" className="xena-set-btn" disabled={!connected} onClick={() => setEditing({ id: m.id, text: m.text })}>
            Ubah
          </button>
          {sure(`i${m.id}`) ? (
            <button type="button" className="xena-set-btn danger" onClick={() => { send({ type: "memory_delete", id: m.id }); setConfirm(null); }}>
              Yakin hapus?
            </button>
          ) : (
            <button type="button" className="xena-set-btn" disabled={!connected} onClick={() => ask(`i${m.id}`)} onBlur={() => setConfirm(null)}>
              Hapus
            </button>
          )}
        </>
      )}
    </li>
  );

  return (
    <div className="xena-set-tab">
      <section className="xena-set-section">
        <header>
          <h2>Kelola Memori</h2>
          <p>
            Xena mencatat hal penting tentangmu dari obrolan secara otomatis, tanpa bertanya. Semuanya ada di sini: kamu bisa melihat,
            mengubah, dan menghapusnya. Penghapusan permanen, benar-benar dibuang dari berkas memory.db. Bisa juga lewat ucapan:
            &ldquo;lupakan itu&rdquo;, &ldquo;hapus yang tadi kamu catat&rdquo;, atau &ldquo;jangan ingat soal ini&rdquo;.
          </p>
        </header>

        <div className="xena-set-banner warn">
          Saat memakai otak Cloud (Gemini, Kenari, dan sejenisnya), potongan ingatan yang relevan ikut dikirim ke penyedia sebagai konteks.
          PIN, password, kunci API, dan nomor kartu disaring dan tidak pernah disimpan, tetapi penyaringnya berbasis pola sehingga tidak
          100% menangkap semuanya. Periksa daftar di bawah dan hapus yang tidak pantas.
        </div>
        <label className="xena-set-check">
          <input
            type="checkbox"
            checked={memory?.noCloud ?? false}
            disabled={!connected}
            onChange={(e) => send({ type: "settings_update", values: { no_memory_to_cloud: e.target.checked } })}
          />
          Jangan kirim memori ke Cloud (ingatan hanya dipakai bersama Ollama lokal)
        </label>
        {editError && <div className="xena-set-banner warn">{editError}</div>}
        {delError && <div className="xena-set-banner warn">{delError}</div>}
      </section>

      {items.length === 0 && (
        <section className="xena-set-section">
          <div className="xena-set-empty">Belum ada ingatan. Ngobrol saja dengan Xena; yang penting akan tercatat di sini.</div>
        </section>
      )}

      {ORDER.map((cat) => {
        const group = items.filter((m) => m.category === cat);
        if (group.length === 0) return null;
        return (
          <section className="xena-set-section" key={cat}>
            <div className="xena-mem-head">
              <h3>{labels[cat] ?? cat} <span className="xena-set-hint">({group.length})</span></h3>
              {sure(`c${cat}`) ? (
                <button type="button" className="xena-set-btn danger" onClick={() => { send({ type: "memory_delete_category", category: cat }); setConfirm(null); }}>
                  Yakin hapus {group.length} item?
                </button>
              ) : (
                <button type="button" className="xena-set-btn" disabled={!connected} onClick={() => ask(`c${cat}`)} onBlur={() => setConfirm(null)}>
                  Hapus kategori
                </button>
              )}
            </div>
            <ul className="xena-set-list">{group.map(row)}</ul>
          </section>
        );
      })}

      {items.length > 0 && (
        <section className="xena-set-section">
          <div className="xena-set-row">
            {sure("all") ? (
              <button type="button" className="xena-set-btn danger" onClick={() => { send({ type: "memory_delete_all" }); setConfirm(null); }}>
                Yakin hapus semua {items.length} ingatan?
              </button>
            ) : (
              <button type="button" className="xena-set-btn danger" disabled={!connected} onClick={() => ask("all")} onBlur={() => setConfirm(null)}>
                Hapus semua ingatan
              </button>
            )}
            <span className="xena-set-hint">{items.length} dari maksimal {memory?.maxItems} ingatan.</span>
          </div>
        </section>
      )}
    </div>
  );
}
