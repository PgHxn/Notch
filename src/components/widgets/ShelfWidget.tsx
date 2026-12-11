import { useState, useEffect, useRef } from "react";
import { invoke } from "@tauri-apps/api/core";
import {
  Folder,
  FolderOpen,
  RefreshCw,
  ExternalLink,
  Plus,
  X,
  UploadCloud,
  FileImage,
  FileText,
  FileSpreadsheet,
  Presentation,
  FileType,
  File,
  CircleCheck,
  ChevronRight,
  FileArchive,
  Loader2,
} from "lucide-react";
import {
  COMMANDS,
  type FileCategory,
  type ProcessedFileInfo,
  type FileProcessResult,
} from "../../types";

interface ShelfWidgetProps {
  externalDroppedPaths?: string[];
  onClearDroppedPaths?: () => void;
  isDraggingOver?: boolean;
}

interface ProcessHistoryItem {
  id: string;
  name: string;
  type: "compres" | "convert";
  originalSize: string;
  newSize: string;
  savedPercent?: number;
  outputPath: string;
  time: string;
}

const TARGET_META: Record<string, { label: string; hint: string }> = {
  pdf: { label: "PDF", hint: "Dokumen PDF" },
  docx: { label: "DOCX", hint: "Word" },
  xlsx: { label: "XLSX", hint: "Excel" },
  pptx: { label: "PPTX", hint: "PowerPoint" },
  csv: { label: "CSV", hint: "Tabel CSV" },
  txt: { label: "TXT", hint: "Teks Polos" },
  rtf: { label: "RTF", hint: "Rich Text" },
  webp: { label: "WEBP", hint: "Ringan Web" },
  jpg: { label: "JPG", hint: "Foto Standar" },
  png: { label: "PNG", hint: "Lossless" },
};

const CATEGORY_LABEL: Record<FileCategory, string> = {
  image: "Gambar",
  word: "Word",
  excel: "Excel",
  powerpoint: "PowerPoint",
  pdf: "PDF",
  text: "Teks",
  other: "File",
};

function renderFileCategoryIcon(category: FileCategory, size = 18) {
  switch (category) {
    case "image":
      return <FileImage size={size} />;
    case "word":
    case "text":
      return <FileText size={size} />;
    case "excel":
      return <FileSpreadsheet size={size} />;
    case "powerpoint":
      return <Presentation size={size} />;
    case "pdf":
      return <FileType size={size} />;
    default:
      return <File size={size} />;
  }
}

function inferFallbackCategory(filename: string, mimeType: string): {
  category: FileCategory;
  targets: string[];
  isImage: boolean;
} {
  const ext = filename.split(".").pop()?.toLowerCase() || "";
  if (mimeType.startsWith("image/") || /^(jpg|jpeg|png|webp|bmp|ico)$/.test(ext)) {
    const imgTargets = ["webp", "jpg", "png", "pdf"].filter((t) =>
      ext === "jpeg" ? t !== "jpg" : t !== ext
    );
    return { category: "image", targets: imgTargets, isImage: true };
  }
  if (/^(docx|doc|rtf|odt)$/.test(ext)) {
    const targets = ext === "docx" ? ["pdf", "txt", "rtf"] : ["pdf", "docx", "txt"];
    return { category: "word", targets, isImage: false };
  }
  if (/^(xlsx|xls|csv|ods)$/.test(ext)) {
    const targets =
      ext === "xlsx" ? ["pdf", "csv"] : ext === "csv" ? ["xlsx", "pdf"] : ["pdf", "xlsx", "csv"];
    return { category: "excel", targets, isImage: false };
  }
  if (/^(pptx|ppt|odp)$/.test(ext)) {
    const targets = ext === "pptx" ? ["pdf"] : ["pdf", "pptx"];
    return { category: "powerpoint", targets, isImage: false };
  }
  if (ext === "pdf") {
    return { category: "pdf", targets: ["docx", "txt"], isImage: false };
  }
  if (/^(txt|md|log|html|htm)$/.test(ext)) {
    return { category: "text", targets: ["pdf", "docx"], isImage: false };
  }
  return { category: "other", targets: [], isImage: false };
}

let cachedNotchRoot = "D:\\Notch";

export default function ShelfWidget({
  externalDroppedPaths,
  onClearDroppedPaths,
  isDraggingOver = false,
}: ShelfWidgetProps) {
  const [activeFile, setActiveFile] = useState<ProcessedFileInfo | null>(null);
  const [selectedQuality, setSelectedQuality] = useState<number>(75);
  const [isProcessing, setIsProcessing] = useState<boolean>(false);
  const [processingLabel, setProcessingLabel] = useState<string>("");
  const [lastResult, setLastResult] = useState<FileProcessResult | null>(null);
  const [history, setHistory] = useState<ProcessHistoryItem[]>([]);
  const [toastMessage, setToastMessage] = useState<string | null>(null);
  const [isLocalDragOver, setIsLocalDragOver] = useState<boolean>(false);
  const [notchRoot, setNotchRoot] = useState<string>(cachedNotchRoot);
  const fileInputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    let cancelled = false;
    const t = setTimeout(() => {
      invoke<string>(COMMANDS.GET_NOTCH_ROOT_PATH)
        .then((path) => {
          if (!cancelled && path) {
            cachedNotchRoot = path;
            setNotchRoot(path);
          }
        })
        .catch(() => {});
    }, 240);
    return () => {
      cancelled = true;
      clearTimeout(t);
    };
  }, []);

  const showToast = (msg: string) => {
    setToastMessage(msg);
    setTimeout(() => setToastMessage(null), 3200);
  };

  // Baca info file dari path lokal Windows
  const loadFileFromPath = async (filePath: string) => {
    try {
      const info = await invoke<ProcessedFileInfo>(COMMANDS.GET_FILE_INFO, { path: filePath });
      if (info) {
        setActiveFile(info);
        setLastResult(null);
      }
    } catch (err: any) {
      showToast(`Gagal membaca file: ${err?.toString() || "Error"}`);
    }
  };

  // Tangani path yang didrop dari Tauri global listener
  useEffect(() => {
    if (externalDroppedPaths && externalDroppedPaths.length > 0) {
      const firstPath = externalDroppedPaths[0];
      loadFileFromPath(firstPath);
      onClearDroppedPaths?.();
    }
  }, [externalDroppedPaths, onClearDroppedPaths]);

  // Buka folder D:\Notch di Windows Explorer
  const handleOpenFolder = (sub?: string) => {
    invoke(COMMANDS.OPEN_NOTCH_FOLDER, { folder: sub || null }).catch(() => {});
  };

  // Pilih file dengan native Windows OpenFileDialog
  const handleSelectFile = async () => {
    try {
      const pickedPath = await invoke<string | null>(COMMANDS.PICK_FILE);
      if (pickedPath) {
        loadFileFromPath(pickedPath);
        return;
      }
    } catch {
      fileInputRef.current?.click();
    }
  };

  // Pilih file manual dari fallback input browser
  const handleFileInputChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    if (e.target.files && e.target.files.length > 0) {
      const f = e.target.files[0];
      const nativePath = (f as any).path || (f as any).webkitRelativePath || "";
      if (nativePath) {
        loadFileFromPath(nativePath);
      } else {
        const inferred = inferFallbackCategory(f.name, f.type);
        setActiveFile({
          path: f.name,
          name: f.name,
          size_bytes: f.size,
          size_formatted: `${(f.size / (1024 * 1024)).toFixed(2)} MB`,
          extension: f.name.split(".").pop()?.toUpperCase() || "",
          is_image: inferred.isImage,
          file_category: inferred.category,
          available_targets: inferred.targets,
        });
        setLastResult(null);
      }
    }
    e.target.value = "";
  };

  const pushHistory = (res: FileProcessResult, type: "compres" | "convert") => {
    const now = new Date();
    const timeStr = `${String(now.getHours()).padStart(2, "0")}:${String(
      now.getMinutes()
    ).padStart(2, "0")}`;
    setHistory((prev) => [
      {
        id: `${Date.now()}`,
        name: res.output_name,
        type,
        originalSize: res.original_size_formatted,
        newSize: res.new_size_formatted,
        savedPercent: type === "compres" ? res.saved_percent : undefined,
        outputPath: res.output_path,
        time: timeStr,
      },
      ...prev.slice(0, 4),
    ]);
  };

  // Proses Kompres Gambar ke D:\Notch\compres
  const handleCompress = async () => {
    if (!activeFile || !activeFile.is_image) {
      showToast("Fitur kompresi hanya untuk file gambar");
      return;
    }
    setIsProcessing(true);
    setProcessingLabel("Mengompres gambar...");
    try {
      const res = await invoke<FileProcessResult>(COMMANDS.COMPRESS_IMAGE, {
        path: activeFile.path,
        quality: selectedQuality,
      });
      setLastResult(res);
      pushHistory(res, "compres");
      showToast(`Tersimpan di ${notchRoot}\\compres`);
    } catch (err: any) {
      showToast(`Gagal kompres: ${err?.toString() || "Error"}`);
    } finally {
      setIsProcessing(false);
      setProcessingLabel("");
    }
  };

  // Proses Konversi Gambar atau Dokumen ke D:\Notch\convert
  const handleConvert = async (targetFormat: string) => {
    if (!activeFile) return;
    setIsProcessing(true);
    setProcessingLabel(`Mengonversi ke ${targetFormat.toUpperCase()}...`);
    try {
      const command = activeFile.is_image ? COMMANDS.CONVERT_IMAGE : COMMANDS.CONVERT_DOCUMENT;
      const res = await invoke<FileProcessResult>(command, {
        path: activeFile.path,
        targetFormat,
      });
      setLastResult(res);
      pushHistory(res, "convert");
      showToast(`Konversi ke ${targetFormat.toUpperCase()} selesai`);
    } catch (err: any) {
      showToast(`Gagal konversi: ${err?.toString() || "Error"}`);
    } finally {
      setIsProcessing(false);
      setProcessingLabel("");
    }
  };

  // Tampilkan file hasil di Windows Explorer
  const handleShowInFolder = (outputPath: string) => {
    invoke(COMMANDS.SHOW_ITEM_IN_FOLDER, { path: outputPath }).catch(() => {});
  };

  const handleDragOver = (e: React.DragEvent) => {
    e.preventDefault();
    e.stopPropagation();
    setIsLocalDragOver(true);
  };

  const handleDragLeave = (e: React.DragEvent) => {
    e.preventDefault();
    e.stopPropagation();
    setIsLocalDragOver(false);
  };

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault();
    e.stopPropagation();
    setIsLocalDragOver(false);
    if (e.dataTransfer.files && e.dataTransfer.files.length > 0) {
      const f = e.dataTransfer.files[0];
      const nativePath = (f as any).path || "";
      if (nativePath) {
        loadFileFromPath(nativePath);
      } else {
        showToast("Gunakan drag-drop file langsung dari Explorer atau klik tombol pilih");
      }
    }
  };

  const isDragActive = isDraggingOver || isLocalDragOver;
  const category: FileCategory = activeFile?.file_category || "other";
  const targets = activeFile?.available_targets || [];

  return (
    <div
      className="poni-shelf-module"
      onDragOver={handleDragOver}
      onDragLeave={handleDragLeave}
      onDrop={handleDrop}
    >
      {/* Hidden File Input Fallback */}
      <input
        ref={fileInputRef}
        type="file"
        accept="image/*,.pdf,.docx,.doc,.xlsx,.xls,.csv,.pptx,.ppt,.txt,.rtf"
        style={{ display: "none" }}
        onChange={handleFileInputChange}
      />

      {/* ── Header Bar: One UI 9 Folder Pills & Destination ── */}
      <div className="poni-shelf-topbar">
        <div className="poni-shelf-folder-chips">
          <button
            className="poni-shelf-chip-btn compres"
            onClick={() => handleOpenFolder("compres")}
            title={`Buka folder ${notchRoot}\\compres`}
          >
            <Folder size={11} />
            <span>compres</span>
          </button>
          <button
            className="poni-shelf-chip-btn convert"
            onClick={() => handleOpenFolder("convert")}
            title={`Buka folder ${notchRoot}\\convert`}
          >
            <RefreshCw size={11} />
            <span>convert</span>
          </button>
        </div>

        <button
          className="poni-shelf-root-btn"
          onClick={() => handleOpenFolder()}
          title={`Buka folder ${notchRoot}`}
        >
          <FolderOpen size={11} />
          <span>{notchRoot}</span>
        </button>
      </div>

      {/* ── Main Content Area ── */}
      <div className="poni-shelf-body">
        {!activeFile ? (
          /* ── State 1: Empty Drop Zone (One UI 9 Quick Share Card) ── */
          <div
            className={`poni-shelf-dropzone ${isDragActive ? "drag-active" : ""}`}
            onClick={handleSelectFile}
          >
            <div className="poni-dropzone-icon">
              <UploadCloud size={22} />
            </div>
            <div className="poni-dropzone-text">
              <span className="poni-dropzone-title">
                {isDragActive ? "Lepaskan file sekarang" : "Tarik Gambar atau Dokumen ke sini"}
              </span>
              <span className="poni-dropzone-sub">
                Word, Excel, PPT, PDF, JPG, PNG, WEBP (klik untuk memilih)
              </span>
            </div>
          </div>
        ) : (
          /* ── State 2: File Loaded — Adaptive Image / Document Workspace ── */
          <div className="poni-shelf-active-workspace">
            {/* Info Kartu File Aktif */}
            <div className="poni-shelf-active-file">
              <div className={`poni-active-thumb cat-${category}`}>
                {renderFileCategoryIcon(category, 17)}
              </div>
              <div className="poni-active-meta">
                <span className="poni-active-name" title={activeFile.name}>
                  {activeFile.name}
                </span>
                <div className="poni-active-tags">
                  <span className={`poni-active-badge cat-${category}`}>
                    {activeFile.extension || "FILE"}
                  </span>
                  <span className="poni-active-cat">{CATEGORY_LABEL[category]}</span>
                  <span className="poni-active-size">{activeFile.size_formatted}</span>
                </div>
              </div>
              <button
                className="poni-active-remove"
                onClick={() => {
                  setActiveFile(null);
                  setLastResult(null);
                }}
                disabled={isProcessing}
                title="Pilih file lain"
              >
                <X size={12} />
              </button>
            </div>

            {/* Status Pemrosesan / Hasil / Panel Aksi */}
            {isProcessing ? (
              <div className="poni-shelf-processing-card">
                <Loader2 size={16} className="oneui-spin" />
                <div className="poni-processing-text">
                  <span className="poni-processing-title">
                    {processingLabel || "Memproses file..."}
                  </span>
                  <span className="poni-processing-sub">
                    Konversi lokal offline tanpa upload ke internet
                  </span>
                </div>
              </div>
            ) : lastResult ? (
              <div className="poni-shelf-result-card">
                <div className="poni-result-badge-row">
                  <span className="poni-result-success-tag">
                    <CircleCheck size={12} /> Selesai
                  </span>
                  <span className="poni-result-name" title={lastResult.output_name}>
                    {lastResult.output_name}
                  </span>
                </div>
                <div className="poni-result-stats-row">
                  <span className="poni-result-sizes">
                    {lastResult.original_size_formatted}
                    <ChevronRight size={11} />
                    <strong>{lastResult.new_size_formatted}</strong>
                  </span>
                  <span className="poni-result-saved">
                    {lastResult.saved_percent > 0
                      ? `Hemat ${lastResult.saved_percent}%`
                      : lastResult.message}
                  </span>
                </div>
                <div className="poni-result-actions">
                  <button
                    className="poni-result-btn open"
                    onClick={() => handleShowInFolder(lastResult.output_path)}
                  >
                    <ExternalLink size={11} />
                    <span>Tampilkan di Explorer</span>
                  </button>
                  <button
                    className="poni-result-btn new-file"
                    onClick={() => {
                      setActiveFile(null);
                      setLastResult(null);
                    }}
                  >
                    <Plus size={11} />
                    <span>File Lain</span>
                  </button>
                </div>
              </div>
            ) : activeFile.is_image ? (
              /* ── Panel Khusus Gambar: Kompres + Konversi (termasuk PDF) ── */
              <div className="poni-shelf-actions-grid">
                <div className="poni-action-box">
                  <div className="poni-action-box-header">
                    <span className="poni-action-box-title">
                      <FileArchive size={11} /> Kompres
                    </span>
                    <span className="poni-action-box-hint">{selectedQuality}%</span>
                  </div>
                  <div className="poni-quality-pills">
                    {[
                      { label: "Kecil", q: 55 },
                      { label: "Seimbang", q: 75 },
                      { label: "Tinggi", q: 90 },
                    ].map((opt) => (
                      <button
                        key={opt.q}
                        className={`poni-q-pill ${selectedQuality === opt.q ? "active" : ""}`}
                        onClick={() => setSelectedQuality(opt.q)}
                      >
                        {opt.label}
                      </button>
                    ))}
                  </div>
                  <button
                    className="poni-action-exec-btn primary"
                    onClick={handleCompress}
                    disabled={isProcessing}
                  >
                    Kompres ke compres
                  </button>
                </div>

                <div className="poni-action-box">
                  <div className="poni-action-box-header">
                    <span className="poni-action-box-title">
                      <RefreshCw size={11} /> Konversi
                    </span>
                    <span className="poni-action-box-hint">Offline</span>
                  </div>
                  <div className="poni-convert-btns">
                    {targets.map((fmt) => (
                      <button
                        key={fmt}
                        className={`poni-fmt-btn ${fmt === "pdf" ? "pdf-accent" : ""}`}
                        onClick={() => handleConvert(fmt)}
                        disabled={isProcessing}
                      >
                        {fmt.toUpperCase()}
                      </button>
                    ))}
                  </div>
                  <span className="poni-convert-note">
                    Simpan ke {notchRoot}\convert
                  </span>
                </div>
              </div>
            ) : targets.length > 0 ? (
              /* ── Panel Khusus Dokumen Non-Gambar (Word / Excel / PPT / PDF / TXT) ── */
              <div className="poni-doc-convert-card">
                <div className="poni-doc-convert-header">
                  <span className="poni-action-box-title">
                    <RefreshCw size={11} /> Konversi Dokumen
                  </span>
                  <span className="poni-action-box-hint">Offline · {notchRoot}\convert</span>
                </div>
                <div className="poni-doc-targets-grid">
                  {targets.map((fmt) => {
                    const meta = TARGET_META[fmt] || {
                      label: fmt.toUpperCase(),
                      hint: "Konversi",
                    };
                    return (
                      <button
                        key={fmt}
                        className={`poni-doc-target-btn fmt-${fmt}`}
                        onClick={() => handleConvert(fmt)}
                        disabled={isProcessing}
                      >
                        <span className="poni-doc-target-ext">{meta.label}</span>
                        <span className="poni-doc-target-hint">{meta.hint}</span>
                      </button>
                    );
                  })}
                </div>
              </div>
            ) : (
              /* ── Format Belum Didukung ── */
              <div className="poni-unsupported-card">
                <span>
                  Format <strong>.{activeFile.extension || "?"}</strong> belum didukung untuk konversi.
                  Gunakan Word, Excel, PPT, PDF, TXT, atau Gambar.
                </span>
                <button
                  className="poni-result-btn new-file"
                  onClick={() => {
                    setActiveFile(null);
                    setLastResult(null);
                  }}
                >
                  Pilih File Lain
                </button>
              </div>
            )}
          </div>
        )}

        {/* ── Riwayat Terbaru (jika ada dan belum aktif file) ── */}
        {!activeFile && history.length > 0 && (
          <div className="poni-shelf-history-section">
            <span className="poni-history-label">Terakhir Diproses</span>
            <div className="poni-history-list">
              {history.slice(0, 2).map((item) => (
                <div key={item.id} className="poni-history-item">
                  <span className={`poni-history-badge ${item.type}`}>
                    {item.type === "compres" ? "CMP" : "CNV"}
                  </span>
                  <span className="poni-history-name" title={item.name}>
                    {item.name}
                  </span>
                  <span className="poni-history-size">{item.newSize}</span>
                  <button
                    className="poni-history-open-btn"
                    onClick={() => handleShowInFolder(item.outputPath)}
                    title="Tampilkan di Explorer"
                  >
                    <ExternalLink size={11} />
                  </button>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>

      {/* Toast Feedback */}
      {toastMessage && <div className="poni-shelf-toast">{toastMessage}</div>}
    </div>
  );
}
