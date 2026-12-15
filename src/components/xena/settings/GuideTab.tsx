import type { ReactNode } from "react";
import type { MemoryPayload, ProjectsPayload, SettingsPayload, VoicePayload } from "./types";

export type GuideTarget = "brain" | "voice" | "projects" | "memory" | "permissions";

interface Props {
  connected: boolean;
  settings: SettingsPayload | null;
  voice: VoicePayload | null;
  projects: ProjectsPayload | null;
  memory: MemoryPayload | null;
  open: (tab: GuideTarget) => void;
}

interface Step {
  title: string;
  /** null = hanya bacaan, tidak ada yang perlu disiapkan. */
  done: boolean | null;
  optional?: boolean;
  body: ReactNode;
  target?: GuideTarget;
}

function brainReady(s: SettingsPayload | null): boolean {
  if (!s) return false;
  if (s.active_id === "ollama") return s.ollama.detected && s.ollama.models.length > 0;
  return s.providers.some((p) => p.has_key || !p.needs_key) || (s.ollama.detected && s.ollama.models.length > 0);
}

function voiceReady(v: VoicePayload | null): boolean {
  if (!v || !v.enabled) return false;
  return v.engine === "api" ? v.api.ready : v.stt.downloaded;
}

// Panduan langkah demi langkah. Tanda centang mengikuti keadaan pengaturan saat ini.
export default function GuideTab({ connected, settings, voice, projects, memory, open }: Props) {
  const shortcut = voice?.shortcut ?? "Ctrl+Alt+Space";

  const steps: Step[] = [
    {
      title: "Server Xena tersambung",
      done: connected,
      body: (
        <p>
          Tulisan di kiri bawah harus &ldquo;Terhubung&rdquo;. Pertama kali, buka panel Xena di notch lalu klik <strong>Siapkan Xena</strong> (butuh
          internet). Setelah itu server menyala otomatis bersama notch, termasuk saat laptop dinyalakan. Tombol kucing di tab Kontrol mematikan atau menyalakan Xena sepenuhnya. Kalau &ldquo;Terputus&rdquo;, tutup lalu buka
          lagi aplikasinya.
        </p>
      ),
    },
    {
      title: "Sambungkan Otak AI",
      done: brainReady(settings),
      target: "brain",
      body: (
        <ol>
          <li>Ambil API key dari salah satu layanan: Google Gemini (aistudio.google.com), Groq (console.groq.com), atau Kenari (kenari.id).</li>
          <li>Buka tab Otak AI, pilih layanannya, tempel kuncinya, lalu simpan.</li>
          <li>Pilih model. Supaya Xena bisa melihat layar, pilih model yang bisa membaca gambar.</li>
          <li>Ingin tanpa internet? Pasang Ollama; petunjuknya ada di tab Otak AI.</li>
        </ol>
      ),
    },
    {
      title: "Atur suara (bicara dengan Xena)",
      done: voiceReady(voice),
      target: "voice",
      body: (
        <ol>
          <li>Tahan <strong>{shortcut}</strong> atau tahan ikon kucing di notch, bicara, lalu lepas.</li>
          <li>Pilih pengenal suara: <em>API</em> lebih akurat (rekaman dikirim ke provider), <em>Lokal</em> lebih privat (unduh modelnya sekali).</li>
          <li>Pilih suara balasan, lalu klik Coba suara.</li>
          <li>Saat Xena berbicara, kamu bisa bilang &ldquo;stop&rdquo;, &ldquo;bacakan semua&rdquo;, atau &ldquo;ringkas saja&rdquo;.</li>
        </ol>
      ),
    },
    {
      title: "Daftarkan suaramu (Hanya Suaraku)",
      done: Boolean(voice?.voiceprint?.enrolled && voice.voiceprint.enabled),
      optional: true,
      target: "voice",
      body: (
        <ol>
          <li>Di tab Suara, bagian Hanya Suaraku, klik Rekam, baca kalimatnya, lalu klik Selesai.</li>
          <li>Ulangi minimal 3 kali di ruangan tenang, lalu klik Simpan.</li>
          <li>Setelah aktif, suara orang lain atau TV di tombol bicara diabaikan. Ini penyaring, bukan pengaman.</li>
        </ol>
      ),
    },
    {
      title: "Daftarkan folder proyek",
      done: Boolean(projects && projects.projects.length > 0),
      optional: true,
      target: "projects",
      body: <p>Xena hanya boleh membaca dan mengubah file di dalam folder yang kamu daftarkan di tab Proyek.</p>,
    },
    {
      title: "Yang bisa kamu minta",
      done: null,
      body: (
        <ul>
          <li>Obrolan biasa dan sapaan: &ldquo;hai Xena&rdquo;, &ldquo;jam berapa?&rdquo;</li>
          <li>Kontrol laptop: &ldquo;kecilkan volume jadi 30&rdquo;, &ldquo;putar lagu berikutnya&rdquo;, &ldquo;tambah tugas beli susu&rdquo;.</li>
          <li>Proyek: &ldquo;buka proyek &lt;nama&gt;&rdquo;, &ldquo;cari file &lt;nama&gt; di proyek&rdquo;.</li>
          <li>Lihat layar: &ldquo;lihat layarku&rdquo; atau &ldquo;baca error di layar ini&rdquo;.</li>
        </ul>
      ),
    },
    {
      title: "Izin dan privasi",
      done: null,
      target: "permissions",
      body: (
        <ul>
          <li>Sebelum mengubah sesuatu, Xena menampilkan Kartu Izin: Izinkan Sekali, Selalu Izinkan, atau Tolak. Aksi berisiko selalu bertanya.</li>
          <li>Ke provider AI terkirim: pesanmu, ingatan yang relevan (bisa dimatikan di tab Memori), dan cuplikan layar kalau kamu memintanya.</li>
          <li>
            PIN, password, kunci API, dan nomor kartu disaring sebelum dikirim. Penyaring ini tidak sempurna, jadi tutup data rahasia sebelum
            menyuruh Xena melihat layar, dan jangan menyebutnya lewat suara.
          </li>
          <li>API key disimpan di Credential Manager Windows, voiceprint hanya di laptop ini.</li>
        </ul>
      ),
    },
    {
      title: "Ingatan Xena",
      done: null,
      target: "memory",
      body: (
        <p>
          Xena mencatat hal penting dari obrolan{memory ? ` (sekarang ${memory.items.length} ingatan)` : ""}. Bilang &ldquo;lupakan yang tadi&rdquo;
          atau &ldquo;jangan ingat ini&rdquo;, atau hapus lewat tab Memori.
        </p>
      ),
    },
    {
      title: "Kalau bermasalah",
      done: null,
      body: (
        <ul>
          <li>Xena tidak mendengar: Pengaturan Windows › Privasi › Mikrofon, izinkan aplikasi desktop; lalu cek perangkat di tab Suara.</li>
          <li>&ldquo;Saldo tidak cukup&rdquo; atau batas tercapai: isi saldo, pilih model lain, atau tunggu beberapa menit.</li>
          <li>Tidak bersuara: cek tombol speaker di panel Xena. Ketikan memang hanya dijawab teks.</li>
          <li>Sering ditolak saat bicara: pilih tingkat Longgar atau daftar ulang suaramu.</li>
          <li>&ldquo;lihat layarku&rdquo; dijawab ngawur atau ditolak: ganti ke model yang bisa membaca gambar.</li>
        </ul>
      ),
    },
  ];

  const required = steps.filter((s) => s.done !== null && !s.optional);
  const finished = required.filter((s) => s.done).length;

  return (
    <div className="xena-set-tab">
      <div className={`xena-set-banner ${finished === required.length ? "ok" : "warn"}`}>
        {finished === required.length ? "Langkah utama sudah beres." : `${finished} dari ${required.length} langkah utama sudah beres.`}
      </div>
      {steps.map((step) => (
        <section className="xena-set-section xena-guide-step" key={step.title}>
          <div className="xena-set-row">
            {step.done !== null && (
              <span className={`xena-guide-mark${step.done ? " done" : ""}`} aria-label={step.done ? "Sudah beres" : "Belum"}>
                {step.done ? "✓" : ""}
              </span>
            )}
            <h2>{step.title}</h2>
            {step.optional && <span className="xena-chip">Opsional</span>}
          </div>
          {step.body}
          {step.target && (
            <div className="xena-set-row">
              <button type="button" className="xena-set-btn" onClick={() => open(step.target!)}>
                Buka tab ini
              </button>
            </div>
          )}
        </section>
      ))}
    </div>
  );
}
