import { useState } from "react";
import type { ProjectsPayload, Send } from "./types";

interface Props {
  projects: ProjectsPayload | null;
  send: Send;
  connected: boolean;
  error: { context: string; message: string } | null;
}

// Folder proyek yang boleh disentuh Xena (baca, ubah, jalankan perintah). Di luar daftar ini Xena tidak bisa mengakses file.
export default function ProjectsTab({ projects, send, connected, error }: Props) {
  const [path, setPath] = useState("");
  const [confirm, setConfirm] = useState<string | null>(null);
  const list = projects?.projects ?? [];
  const addError = error && error.context === "project_add" ? error.message : null;

  const add = () => {
    if (!path.trim()) return;
    send({ type: "project_add", path });
    setPath("");
  };

  return (
    <div className="xena-set-tab">
      <section className="xena-set-section">
        <header>
          <h2>Folder Proyek</h2>
          <p>
            Xena hanya boleh membaca, mengubah, dan menjalankan perintah di folder yang kamu daftarkan di sini, tidak di tempat lain.
            Perintah terminal serta menulis, mengubah, dan menghapus file selalu meminta izinmu dulu. Nama proyek = nama foldernya.
          </p>
        </header>

        {list.length === 0 && <div className="xena-set-empty">Belum ada proyek. Tambahkan folder proyekmu di bawah.</div>}

        <ul className="xena-set-list">
          {list.map((p) => (
            <li key={p.path}>
              <span className="xena-set-item-main">
                <strong>{p.name}</strong>
                <small title={p.path}>{p.path}</small>
              </span>
              {!p.exists && <span className="xena-chip bad">Folder hilang</span>}
              {confirm === p.path ? (
                <button type="button" className="xena-set-btn danger" onClick={() => { send({ type: "project_remove", path: p.path }); setConfirm(null); }}>
                  Yakin lepas?
                </button>
              ) : (
                <button type="button" className="xena-set-btn" disabled={!connected} onClick={() => setConfirm(p.path)} onBlur={() => setConfirm(null)}>
                  Lepas
                </button>
              )}
            </li>
          ))}
        </ul>

        <form className="xena-set-form" onSubmit={(e) => { e.preventDefault(); add(); }}>
          <label>
            Alamat folder proyek
            <input value={path} placeholder="D:\Proyek\Widget" onChange={(e) => setPath(e.target.value)} />
          </label>
          {addError && <div className="xena-set-banner warn">{addError}</div>}
          <div className="xena-set-actions">
            <button type="submit" className="xena-set-btn primary" disabled={!connected || !path.trim()}>
              Tambah proyek
            </button>
          </div>
          <p className="xena-set-note">Melepas proyek hanya menghapusnya dari daftar ini. Foldernya tidak dihapus.</p>
        </form>
      </section>
    </div>
  );
}
