import type { ReactNode } from "react";
import type { TodoItem, TodoPriority } from "../../types";

/**
 * Akses ke state milik IslandCore yang tidak bisa dijangkau dari luar (mis. daftar Tugas yang
 * hidup di hook React). Diisi IslandCore lewat `bindHost`.
 */
export interface IslandHost {
  todos: {
    list: () => TodoItem[];
    add: (input: { text: string; priority: TodoPriority; due: number | null; hasTime: boolean }) => void;
    setDone: (id: string, done: boolean) => void;
  };
}

/**
 * Titik sambung UI Xena ke IslandCore. Hanya tipe (dihapus saat build), jadi build Lite
 * tidak membawa apa pun. Build Full mengirim objek ini lewat prop `ext`.
 */
export interface XenaSlot {
  /** Kunci ukuran jendela & data-tab saat panel terbuka (dikenali Rust). */
  panelTab: string;
  /** Tombol Orb di header, di luar deretan tab. */
  renderOrb: (p: { open: boolean; onToggle: () => void }) => ReactNode;
  /** Tombol nyala/mati di panel Kontrol. `toggle` mengembalikan teks pemberitahuan. null = belum diketahui. */
  power: { on: boolean; label: string; title: string; icon: ReactNode; toggle: () => Promise<string> } | null;
  /** Panel Xena; menggantikan konten tab saat Orb aktif. */
  renderPanel: (p: { onClose: () => void }) => ReactNode;
  /** HUD ringkas di Now Bar (poni tertutup). null = tidak tampil. */
  hud: ReactNode | null;
  /** true = tahan auto-collapse (menunggu izin atau sedang mengetik). */
  lock: boolean;
  /** true = ada Kartu Izin: poni dipaksa terbuka di panel Xena. */
  wantsOpen: boolean;
  /** IslandCore memberi akses ke state-nya saat terpasang dan `null` saat dilepas. */
  bindHost: (host: IslandHost | null) => void;
}
