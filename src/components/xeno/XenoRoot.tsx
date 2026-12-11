// Pintu masuk tunggal UI Xeno. Hanya di-import secara dinamis dari App.tsx
// saat XENO_ENABLED === true. Komponen Xeno lain dipasang dari sini.
export default function XenoRoot() {
  return <div data-xeno-root hidden />;
}
