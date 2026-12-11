import type { ReactNode } from "react";
import type { PermissionAction, PermissionsPayload, Send } from "./types";

interface Props {
  permissions: PermissionsPayload | null;
  send: Send;
  connected: boolean;
}

function Row({ action, children }: { action: PermissionAction; children: ReactNode }) {
  return (
    <li>
      <div className="xena-set-item-main">
        <span>{action.title}</span>
        <small className="xena-perm-id">{action.id}</small>
      </div>
      {children}
    </li>
  );
}

// Tab Izin: aksi apa yang boleh Xena lakukan sendiri, dan mana yang harus ditanyakan dulu.
export default function PermissionsTab({ permissions, send, connected }: Props) {
  if (!permissions) {
    return (
      <div className="xena-set-empty">
        {connected ? "Memuat daftar izin…" : "Server Xena belum jalan. Jalankan dulu, lalu daftar izin akan terisi."}
      </div>
    );
  }

  const byTier = (tier: number) => permissions.actions.filter((a) => a.tier === tier);
  const auto = byTier(1);
  const ask = byTier(2);
  const always = byTier(3);
  const anyAlways = ask.some((a) => a.always);

  return (
    <div className="xena-set-tab">
      <section className="xena-set-section">
        <header>
          <h2>Berjalan otomatis</h2>
          <p>Hanya membaca informasi. Xena menjalankannya tanpa bertanya.</p>
        </header>
        <ul className="xena-set-list">
          {auto.map((a) => (
            <Row key={a.id} action={a}>
              <span className="xena-chip ok">Otomatis</span>
            </Row>
          ))}
        </ul>
      </section>

      <section className="xena-set-section">
        <header>
          <h2>Meminta izin dulu</h2>
          <p>
            Xena menampilkan Kartu Izin di notch tiap kali. Aktifkan &quot;Selalu izinkan&quot; untuk aksi yang
            kamu percaya supaya tidak ditanya lagi.
          </p>
        </header>
        <ul className="xena-set-list">
          {ask.map((a) => (
            <Row key={a.id} action={a}>
              <label className="xena-set-check">
                <input
                  type="checkbox"
                  checked={a.always}
                  disabled={!connected}
                  onChange={(e) => send({ type: "permission_set", id: a.id, always: e.target.checked })}
                />
                Selalu izinkan
              </label>
            </Row>
          ))}
        </ul>
        <div className="xena-set-actions">
          <button
            type="button"
            className="xena-set-btn danger"
            disabled={!connected || !anyAlways}
            onClick={() => send({ type: "permissions_clear" })}
          >
            Cabut semua &quot;Selalu izinkan&quot;
          </button>
        </div>
      </section>

      {always.length > 0 && (
        <section className="xena-set-section">
          <header>
            <h2>Selalu tanya</h2>
            <p>Aksi berisiko. Izin diminta tiap kali dan tidak bisa dijadikan &quot;Selalu izinkan&quot;.</p>
          </header>
          <ul className="xena-set-list">
            {always.map((a) => (
              <Row key={a.id} action={a}>
                <span className="xena-chip bad">Tiap kali</span>
              </Row>
            ))}
          </ul>
        </section>
      )}

      <p className="xena-set-note">
        Pengaman: jika Xena baru saja membaca notifikasi, daftar tugas, atau judul lagu, &quot;Selalu izinkan&quot;
        diabaikan dan kamu tetap ditanya. Dengan begitu teks dari luar tidak bisa menyuruh Xena melakukan sesuatu
        diam-diam.
      </p>
    </div>
  );
}
