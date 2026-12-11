// Flag build-time: true hanya pada build Full (`vite --mode full`, lihat .env.full).
// Build Lite tidak mendefinisikannya, jadi nilainya false dan semua kode
// di belakang flag ini dibuang oleh bundler.
export const XENO_ENABLED = import.meta.env.VITE_XENO_ENABLED === "true";
