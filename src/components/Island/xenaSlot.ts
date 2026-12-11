import type { ReactNode } from "react";

/**
 * Titik sambung UI Xena ke IslandCore. Hanya tipe (dihapus saat build), jadi build Lite
 * tidak membawa apa pun. Build Full mengirim objek ini lewat prop `xena`.
 */
export interface XenaSlot {
  /** Kunci ukuran jendela & data-tab saat panel terbuka (dikenali Rust). */
  panelTab: string;
  /** Tombol Orb di header, di luar deretan tab. */
  renderOrb: (p: { open: boolean; onToggle: () => void }) => ReactNode;
  /** Panel Xena; menggantikan konten tab saat Orb aktif. */
  renderPanel: (p: { onClose: () => void }) => ReactNode;
  /** HUD ringkas di Now Bar (poni tertutup). null = tidak tampil. */
  hud: ReactNode | null;
  /** true = tahan auto-collapse (menunggu izin atau sedang mengetik). */
  lock: boolean;
  /** true = ada Kartu Izin: poni dipaksa terbuka di panel Xena. */
  wantsOpen: boolean;
}
