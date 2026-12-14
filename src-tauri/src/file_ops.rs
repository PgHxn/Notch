use std::fs;
use std::io::Write;
use std::path::{Path, PathBuf};
use serde::{Deserialize, Serialize};

#[cfg(target_os = "windows")]
use std::os::windows::process::CommandExt;

#[cfg(target_os = "windows")]
const CREATE_NO_WINDOW: u32 = 0x08000000;

#[derive(Serialize, Deserialize, Debug, Clone)]
pub struct FileInfo {
    pub path: String,
    pub name: String,
    pub size_bytes: u64,
    pub size_formatted: String,
    pub extension: String,
    pub is_image: bool,
    pub file_category: String,
    pub available_targets: Vec<String>,
}

#[derive(Serialize, Deserialize, Debug, Clone)]
pub struct ProcessResult {
    pub success: bool,
    pub input_path: String,
    pub output_path: String,
    pub output_name: String,
    pub original_size_bytes: u64,
    pub new_size_bytes: u64,
    pub original_size_formatted: String,
    pub new_size_formatted: String,
    pub saved_percent: f64,
    pub message: String,
}

pub fn format_bytes(bytes: u64) -> String {
    if bytes < 1024 {
        format!("{} B", bytes)
    } else if bytes < 1024 * 1024 {
        format!("{:.1} KB", bytes as f64 / 1024.0)
    } else {
        format!("{:.2} MB", bytes as f64 / (1024.0 * 1024.0))
    }
}

fn classify_extension(ext: &str) -> (&'static str, Vec<String>) {
    match ext {
        "jpg" | "jpeg" => (
            "image",
            vec!["webp".into(), "png".into(), "pdf".into()],
        ),
        "png" => (
            "image",
            vec!["webp".into(), "jpg".into(), "pdf".into()],
        ),
        "webp" => (
            "image",
            vec!["jpg".into(), "png".into(), "pdf".into()],
        ),
        "bmp" | "ico" => (
            "image",
            vec!["png".into(), "jpg".into(), "webp".into(), "pdf".into()],
        ),
        "docx" => (
            "word",
            vec!["pdf".into(), "txt".into(), "rtf".into()],
        ),
        "doc" | "rtf" | "odt" => (
            "word",
            vec!["pdf".into(), "docx".into(), "txt".into()],
        ),
        "xlsx" => (
            "excel",
            vec!["pdf".into(), "csv".into()],
        ),
        "xls" | "ods" => (
            "excel",
            vec!["pdf".into(), "xlsx".into(), "csv".into()],
        ),
        "csv" => (
            "excel",
            vec!["xlsx".into(), "pdf".into()],
        ),
        "pptx" => (
            "powerpoint",
            vec!["pdf".into()],
        ),
        "ppt" | "odp" => (
            "powerpoint",
            vec!["pdf".into(), "pptx".into()],
        ),
        "pdf" => (
            "pdf",
            vec!["docx".into(), "txt".into()],
        ),
        "txt" | "md" | "log" | "html" | "htm" => (
            "text",
            vec!["pdf".into(), "docx".into()],
        ),
        _ => ("other", vec![]),
    }
}

pub fn get_file_info(file_path: &str) -> Result<FileInfo, String> {
    let p = Path::new(file_path);
    if !p.exists() {
        return Err(format!("File tidak ditemukan: {}", file_path));
    }

    let meta = fs::metadata(p).map_err(|e| e.to_string())?;
    let size_bytes = meta.len();
    let name = p
        .file_name()
        .and_then(|n| n.to_str())
        .unwrap_or("Unknown")
        .to_string();

    let ext = p
        .extension()
        .and_then(|e| e.to_str())
        .unwrap_or("")
        .to_lowercase();

    let (category, targets) = classify_extension(&ext);
    let is_image = category == "image";

    Ok(FileInfo {
        path: file_path.to_string(),
        name,
        size_bytes,
        size_formatted: format_bytes(size_bytes),
        extension: ext.to_uppercase(),
        is_image,
        file_category: category.to_string(),
        available_targets: targets,
    })
}

/// Dapatkan root folder Notch.
/// Prioritas: Jika Drive D:\ tersedia, gunakan D:\Notch.
/// Jika tidak ada Drive D:\, fallback otomatis ke C:\Notch.
pub fn get_notch_base_dir() -> PathBuf {
    if Path::new(r"D:\").exists() {
        PathBuf::from(r"D:\Notch")
    } else {
        PathBuf::from(r"C:\Notch")
    }
}

pub fn get_notch_dir(sub: &str) -> PathBuf {
    let base = get_notch_base_dir();
    if sub.is_empty() {
        base
    } else {
        base.join(sub)
    }
}

/// Nama yang belum dipakai: "foto.jpg", lalu "foto (2).jpg", dan seterusnya. Hasil lama tidak pernah ditimpa.
fn free_output_path(dir: &Path, stem: &str, ext: &str) -> (PathBuf, String) {
    let mut name = format!("{stem}.{ext}");
    let mut n = 2;
    while dir.join(&name).exists() {
        name = format!("{stem} ({n}).{ext}");
        n += 1;
    }
    (dir.join(&name), name)
}

fn build_process_result(
    input_path: &str,
    out_path: &Path,
    out_filename: String,
    original_size: u64,
    message: String,
) -> Result<ProcessResult, String> {
    let new_meta = fs::metadata(out_path)
        .map_err(|e| format!("File hasil tidak ditemukan: {}", e))?;
    let new_size = new_meta.len();

    let saved = if original_size > new_size && original_size > 0 {
        ((original_size - new_size) as f64 / original_size as f64) * 100.0
    } else {
        0.0
    };

    Ok(ProcessResult {
        success: true,
        input_path: input_path.to_string(),
        output_path: out_path.to_string_lossy().to_string(),
        output_name: out_filename,
        original_size_bytes: original_size,
        new_size_bytes: new_size,
        original_size_formatted: format_bytes(original_size),
        new_size_formatted: format_bytes(new_size),
        saved_percent: (saved * 10.0).round() / 10.0,
        message,
    })
}

pub fn compress_image(file_path: &str, quality: u8) -> Result<ProcessResult, String> {
    let input_p = Path::new(file_path);
    if !input_p.exists() {
        return Err("File input tidak ditemukan".to_string());
    }

    let orig_meta = fs::metadata(input_p).map_err(|e| e.to_string())?;
    let original_size = orig_meta.len();

    let dest_dir = get_notch_dir("compres");
    if !dest_dir.exists() {
        fs::create_dir_all(&dest_dir).map_err(|e| e.to_string())?;
    }

    let stem = input_p
        .file_stem()
        .and_then(|s| s.to_str())
        .unwrap_or("file");
    let ext = input_p
        .extension()
        .and_then(|s| s.to_str())
        .unwrap_or("jpg")
        .to_lowercase();

    // Isinya selalu JPEG kecuali WebP, jadi ekstensinya harus ikut (BMP/ICO/PNG jadi .jpg).
    let out_ext = if ext == "webp" || ext == "jpeg" { ext.as_str() } else { "jpg" };
    let (out_path, out_filename) = free_output_path(&dest_dir, &format!("{stem}_compressed"), out_ext);

    let img = image::open(input_p).map_err(|e| format!("Gagal membaca gambar: {}", e))?;

    let q = quality.clamp(10, 95);
    let mut out_file = fs::File::create(&out_path).map_err(|e| e.to_string())?;

    if ext == "webp" {
        img.write_to(&mut out_file, image::ImageFormat::WebP)
            .map_err(|e| format!("Gagal kompres WebP: {}", e))?;
    } else {
        let rgb_img = img.to_rgb8();
        let mut encoder = image::codecs::jpeg::JpegEncoder::new_with_quality(&mut out_file, q);
        encoder
            .encode_image(&rgb_img)
            .map_err(|e| format!("Gagal encode JPEG: {}", e))?;
    }

    let res = build_process_result(
        file_path,
        &out_path,
        out_filename,
        original_size,
        "Kompresi selesai".to_string(),
    )?;

    Ok(ProcessResult {
        message: format!("Hemat {:.1}% ukuran file", res.saved_percent),
        ..res
    })
}

/// Menulis gambar RGB ke file PDF 1.4 single-page murni di Rust (tanpa dependency eksternal)
fn write_image_as_pdf(img: &image::DynamicImage, out_path: &Path) -> Result<(), String> {
    let rgb = img.to_rgb8();
    let (px_w, px_h) = rgb.dimensions();

    let mut jpeg_bytes: Vec<u8> = Vec::new();
    {
        let mut encoder = image::codecs::jpeg::JpegEncoder::new_with_quality(&mut jpeg_bytes, 90);
        encoder
            .encode_image(&rgb)
            .map_err(|e| format!("Gagal encode JPEG untuk PDF: {}", e))?;
    }

    // Skala halaman proporsional agar nyaman dicetak / dibaca (maksimal sisi terpanjang 842pt / A4)
    let mut page_w = px_w as f64 * 0.75;
    let mut page_h = px_h as f64 * 0.75;
    let max_dim = page_w.max(page_h);
    if max_dim > 842.0 {
        let scale = 842.0 / max_dim;
        page_w *= scale;
        page_h *= scale;
    }

    let content_stream = format!(
        "q {:.2} 0 0 {:.2} 0 0 cm /Im0 Do Q\n",
        page_w, page_h
    );

    let mut pdf: Vec<u8> = Vec::with_capacity(jpeg_bytes.len() + 2048);
    let mut offsets: Vec<usize> = Vec::with_capacity(6);
    offsets.push(0); // obj 0 free

    pdf.extend_from_slice(b"%PDF-1.4\n%\xE2\xE3\xCF\xD3\n");

    // Obj 1: Catalog
    offsets.push(pdf.len());
    pdf.extend_from_slice(b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n");

    // Obj 2: Pages
    offsets.push(pdf.len());
    pdf.extend_from_slice(b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n");

    // Obj 3: Page
    offsets.push(pdf.len());
    let obj3 = format!(
        "3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {:.2} {:.2}] /Resources << /XObject << /Im0 4 0 R >> >> /Contents 5 0 R >>\nendobj\n",
        page_w, page_h
    );
    pdf.extend_from_slice(obj3.as_bytes());

    // Obj 4: Image XObject (DCTDecode JPEG)
    offsets.push(pdf.len());
    let obj4_header = format!(
        "4 0 obj\n<< /Type /XObject /Subtype /Image /Width {} /Height {} /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode /Length {} >>\nstream\n",
        px_w,
        px_h,
        jpeg_bytes.len()
    );
    pdf.extend_from_slice(obj4_header.as_bytes());
    pdf.extend_from_slice(&jpeg_bytes);
    pdf.extend_from_slice(b"\nendstream\nendobj\n");

    // Obj 5: Content Stream
    offsets.push(pdf.len());
    let obj5 = format!(
        "5 0 obj\n<< /Length {} >>\nstream\n{}endstream\nendobj\n",
        content_stream.len(),
        content_stream
    );
    pdf.extend_from_slice(obj5.as_bytes());

    // XRef table
    let xref_offset = pdf.len();
    pdf.extend_from_slice(format!("xref\n0 {}\n", offsets.len()).as_bytes());
    pdf.extend_from_slice(b"0000000000 65535 f \n");
    for off in offsets.iter().skip(1) {
        pdf.extend_from_slice(format!("{:010} 00000 n \n", off).as_bytes());
    }

    let trailer = format!(
        "trailer\n<< /Size {} /Root 1 0 R >>\nstartxref\n{}\n%%EOF\n",
        offsets.len(),
        xref_offset
    );
    pdf.extend_from_slice(trailer.as_bytes());

    let mut file = fs::File::create(out_path).map_err(|e| e.to_string())?;
    file.write_all(&pdf).map_err(|e| e.to_string())?;
    Ok(())
}

pub fn convert_image(file_path: &str, target_format: &str) -> Result<ProcessResult, String> {
    let input_p = Path::new(file_path);
    if !input_p.exists() {
        return Err("File input tidak ditemukan".to_string());
    }

    let orig_meta = fs::metadata(input_p).map_err(|e| e.to_string())?;
    let original_size = orig_meta.len();

    let dest_dir = get_notch_dir("convert");
    if !dest_dir.exists() {
        fs::create_dir_all(&dest_dir).map_err(|e| e.to_string())?;
    }

    let stem = input_p
        .file_stem()
        .and_then(|s| s.to_str())
        .unwrap_or("file");
    let target_ext = target_format.to_lowercase().trim().to_string();

    let (out_path, out_filename) = free_output_path(&dest_dir, stem, &target_ext);

    let img = image::open(input_p).map_err(|e| format!("Gagal membuka gambar: {}", e))?;

    match target_ext.as_str() {
        "webp" => {
            let mut out_file = fs::File::create(&out_path).map_err(|e| e.to_string())?;
            img.write_to(&mut out_file, image::ImageFormat::WebP)
                .map_err(|e| format!("Gagal konversi WebP: {}", e))?;
        }
        "png" => {
            let mut out_file = fs::File::create(&out_path).map_err(|e| e.to_string())?;
            img.write_to(&mut out_file, image::ImageFormat::Png)
                .map_err(|e| format!("Gagal konversi PNG: {}", e))?;
        }
        "jpg" | "jpeg" => {
            let mut out_file = fs::File::create(&out_path).map_err(|e| e.to_string())?;
            let rgb = img.to_rgb8();
            let mut encoder = image::codecs::jpeg::JpegEncoder::new_with_quality(&mut out_file, 88);
            encoder
                .encode_image(&rgb)
                .map_err(|e| format!("Gagal konversi JPEG: {}", e))?;
        }
        "pdf" => {
            write_image_as_pdf(&img, &out_path)?;
        }
        _ => return Err(format!("Format gambar tidak didukung: {}", target_ext)),
    }

    build_process_result(
        file_path,
        &out_path,
        out_filename,
        original_size,
        format!("Berhasil dikonversi ke {}", target_ext.to_uppercase()),
    )
}

#[cfg(target_os = "windows")]
fn run_powershell_converter(
    script: &str,
    in_path: &str,
    out_path: &str,
) -> Result<(), String> {
    let mut cmd = std::process::Command::new("powershell");
    cmd.args(["-NoProfile", "-NonInteractive", "-Command", script])
        .env("NI_IN", in_path)
        .env("NI_OUT", out_path)
        .creation_flags(CREATE_NO_WINDOW);

    let output = cmd
        .output()
        .map_err(|e| format!("Gagal menjalankan engine konversi: {}", e))?;

    if output.status.success() {
        Ok(())
    } else {
        let stderr = String::from_utf8_lossy(&output.stderr).trim().to_string();
        let stdout = String::from_utf8_lossy(&output.stdout).trim().to_string();
        let detail = if !stderr.is_empty() { stderr } else { stdout };
        Err(detail)
    }
}

#[cfg(target_os = "windows")]
fn try_libreoffice_fallback(
    in_path: &str,
    out_path: &Path,
    target_ext: &str,
) -> Result<(), String> {
    // LibreOffice memberi nama hasilnya sendiri: tampung di folder sementara supaya hasil lama tidak tertimpa.
    let stage = out_path.with_extension(format!("tmp{}", std::process::id()));
    fs::create_dir_all(&stage).map_err(|e| e.to_string())?;
    let result = run_libreoffice(in_path, &stage, target_ext).and_then(|()| {
        let made = fs::read_dir(&stage)
            .ok()
            .and_then(|mut files| files.next())
            .and_then(|file| file.ok())
            .ok_or("LibreOffice tidak menghasilkan file")?;
        fs::rename(made.path(), out_path).map_err(|e| e.to_string())
    });
    let _ = fs::remove_dir_all(&stage);
    result
}

#[cfg(target_os = "windows")]
fn run_libreoffice(in_path: &str, dest_dir: &Path, target_ext: &str) -> Result<(), String> {
    let mut cmd = std::process::Command::new("soffice");
    cmd.args([
        "--headless",
        "--convert-to",
        target_ext,
        "--outdir",
        &dest_dir.to_string_lossy(),
        in_path,
    ])
    .creation_flags(CREATE_NO_WINDOW);

    let output = cmd
        .output()
        .map_err(|_| "Microsoft Office maupun LibreOffice tidak ditemukan di PC ini".to_string())?;

    if output.status.success() {
        Ok(())
    } else {
        let err = String::from_utf8_lossy(&output.stderr).trim().to_string();
        Err(format!("Gagal konversi via LibreOffice: {}", err))
    }
}

/// Konversi dokumen (Word / Excel / PowerPoint / PDF / TXT / Gambar → PDF) secara lokal offline
pub fn convert_document(file_path: &str, target_format: &str) -> Result<ProcessResult, String> {
    let input_p = Path::new(file_path);
    if !input_p.exists() {
        return Err("File input tidak ditemukan".to_string());
    }

    let ext = input_p
        .extension()
        .and_then(|e| e.to_str())
        .unwrap_or("")
        .to_lowercase();
    let target_ext = target_format.to_lowercase().trim().to_string();

    // Jika input adalah gambar, arahkan ke konverter gambar (termasuk Image -> PDF native)
    let (category, _) = classify_extension(&ext);
    if category == "image" {
        return convert_image(file_path, &target_ext);
    }

    let orig_meta = fs::metadata(input_p).map_err(|e| e.to_string())?;
    let original_size = orig_meta.len();

    let dest_dir = get_notch_dir("convert");
    if !dest_dir.exists() {
        fs::create_dir_all(&dest_dir).map_err(|e| e.to_string())?;
    }

    let stem = input_p
        .file_stem()
        .and_then(|s| s.to_str())
        .unwrap_or("dokumen");
    let (out_path, out_filename) = free_output_path(&dest_dir, stem, &target_ext);

    let in_abs = fs::canonicalize(input_p)
        .unwrap_or_else(|_| input_p.to_path_buf());
    // Strip Windows extended path prefix \\?\ yang tidak disukai COM Office
    let in_str = in_abs
        .to_string_lossy()
        .trim_start_matches(r"\\?\")
        .to_string();
    let out_str = out_path.to_string_lossy().to_string();

    #[cfg(target_os = "windows")]
    {
        // AutomationSecurity = 3: makro di dokumen tidak pernah dijalankan saat konversi.
        let com_script: Option<String> = match (category, target_ext.as_str()) {
            // Word / PDF / Text -> PDF (17), DOCX (16), TXT (7 = Unicode), RTF (6)
            ("word" | "pdf" | "text", "pdf" | "docx" | "txt" | "rtf") => {
                let fmt_code = match target_ext.as_str() {
                    "pdf" => 17,
                    "docx" => 16,
                    "txt" => 7,
                    "rtf" => 6,
                    _ => 17,
                };
                let pdf_watcher = if category == "pdf" {
                    r#"
$regPath = 'HKCU:\Software\Microsoft\Office\16.0\Word\Options'
if (Test-Path $regPath) {
    try { Set-ItemProperty -Path $regPath -Name 'DisableConvertPdfWarning' -Value 1 -Type DWord -Force } catch {}
}
$watcher = Start-Job -ScriptBlock {
    Add-Type -AssemblyName UIAutomationClient
    for ($i = 0; $i -lt 40; $i++) {
        Start-Sleep -Milliseconds 250
        try {
            $root = [System.Windows.Automation.AutomationElement]::RootElement
            $cond = New-Object System.Windows.Automation.PropertyCondition([System.Windows.Automation.AutomationElement]::ClassNameProperty, 'NUIDialog')
            $dlg = $root.FindFirst([System.Windows.Automation.TreeScope]::Children, $cond)
            if ($dlg -ne $null -and $dlg.Current.Name -eq 'Microsoft Word') {
                $chkCond = New-Object System.Windows.Automation.PropertyCondition([System.Windows.Automation.AutomationElement]::ControlTypeProperty, [System.Windows.Automation.ControlType]::CheckBox)
                $chk = $dlg.FindFirst([System.Windows.Automation.TreeScope]::Descendants, $chkCond)
                if ($chk -ne $null) {
                    try { $chk.GetCurrentPattern([System.Windows.Automation.TogglePattern]::Pattern).Toggle() } catch {}
                }
                $okCond = New-Object System.Windows.Automation.PropertyCondition([System.Windows.Automation.AutomationElement]::NameProperty, 'OK')
                $okBtn = $dlg.FindFirst([System.Windows.Automation.TreeScope]::Descendants, $okCond)
                if ($okBtn -ne $null) {
                    $okBtn.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern).Invoke()
                    break
                }
            }
        } catch {}
    }
}
"#
                } else {
                    "$watcher = $null"
                };

                Some(format!(
                    r#"
$ErrorActionPreference = 'Stop'
$inFile = $env:NI_IN
$outFile = $env:NI_OUT
$word = $null
$doc = $null
{watcher}
try {{
    $word = New-Object -ComObject Word.Application
    $word.Visible = $false
    $word.DisplayAlerts = 0
    $word.AutomationSecurity = 3
    $doc = $word.Documents.Open($inFile, $false, $true, $false)
    $doc.SaveAs2([string]$outFile, [int]{fmt})
}} finally {{
    if ($watcher -ne $null) {{ try {{ Stop-Job $watcher -ErrorAction SilentlyContinue; Remove-Job $watcher -Force -ErrorAction SilentlyContinue }} catch {{}} }}
    if ($doc -ne $null) {{ try {{ $doc.Close($false) }} catch {{}} }}
    if ($word -ne $null) {{ try {{ $word.Quit() }} catch {{}} }}
}}
"#,
                    watcher = pdf_watcher,
                    fmt = fmt_code
                ))
            }

            // Excel / CSV -> PDF, XLSX (51), CSV (62 UTF-8 / fallback 6)
            ("excel", "pdf") => Some(
                r#"
$ErrorActionPreference = 'Stop'
$inFile = $env:NI_IN
$outFile = $env:NI_OUT
$excel = $null
$wb = $null
try {
    $excel = New-Object -ComObject Excel.Application
    $excel.Visible = $false
    $excel.DisplayAlerts = $false
    $excel.AutomationSecurity = 3
    $wb = $excel.Workbooks.Open($inFile, 0, $true)
    $wb.ExportAsFixedFormat(0, $outFile)
} finally {
    if ($wb -ne $null) { try { $wb.Close($false) } catch {} }
    if ($excel -ne $null) { try { $excel.Quit() } catch {} }
}
"#
                .to_string(),
            ),
            ("excel", "xlsx" | "csv") => {
                let fmt_code = if target_ext == "xlsx" { 51 } else { 62 };
                Some(format!(
                    r#"
$ErrorActionPreference = 'Stop'
$inFile = $env:NI_IN
$outFile = $env:NI_OUT
$excel = $null
$wb = $null
try {{
    $excel = New-Object -ComObject Excel.Application
    $excel.Visible = $false
    $excel.DisplayAlerts = $false
    $excel.AutomationSecurity = 3
    $wb = $excel.Workbooks.Open($inFile, 0, $true)
    try {{
        $wb.SaveAs($outFile, {fmt})
    }} catch {{
        if ({fmt} -eq 62) {{ $wb.SaveAs($outFile, 6) }} else {{ throw }}
    }}
}} finally {{
    if ($wb -ne $null) {{ try {{ $wb.Close($false) }} catch {{}} }}
    if ($excel -ne $null) {{ try {{ $excel.Quit() }} catch {{}} }}
}}
"#,
                    fmt = fmt_code
                ))
            }

            // PowerPoint -> PDF (32), PPTX (24)
            ("powerpoint", "pdf" | "pptx") => {
                let fmt_code = if target_ext == "pdf" { 32 } else { 24 };
                Some(format!(
                    r#"
$ErrorActionPreference = 'Stop'
$inFile = $env:NI_IN
$outFile = $env:NI_OUT
$ppt = $null
$pres = $null
try {{
    $ppt = New-Object -ComObject PowerPoint.Application
    $ppt.AutomationSecurity = 3
    $pres = $ppt.Presentations.Open($inFile, -1, 0, 0)
    $pres.SaveAs($outFile, {fmt})
}} finally {{
    if ($pres -ne $null) {{ try {{ $pres.Close() }} catch {{}} }}
    if ($ppt -ne $null) {{ try {{ $ppt.Quit() }} catch {{}} }}
}}
"#,
                    fmt = fmt_code
                ))
            }
            _ => None,
        };

        if let Some(script) = com_script {
            if let Err(com_err) = run_powershell_converter(&script, &in_str, &out_str) {
                // Coba fallback LibreOffice jika Microsoft Office tidak terpasang
                if try_libreoffice_fallback(&in_str, &out_path, &target_ext).is_err() {
                    let short_err = com_err.lines().next().unwrap_or(&com_err);
                    return Err(format!("Konversi gagal: {}", short_err));
                }
            }
        } else {
            return Err(format!(
                "Konversi dari .{} ke .{} belum didukung",
                ext, target_ext
            ));
        }
    }

    if !out_path.exists() {
        return Err("Proses selesai tetapi file hasil tidak terbentuk".to_string());
    }

    build_process_result(
        file_path,
        &out_path,
        out_filename,
        original_size,
        format!("Berhasil dikonversi ke {}", target_ext.to_uppercase()),
    )
}

pub fn open_folder_in_explorer(folder_path: &str) {
    let _ = std::process::Command::new("explorer")
        .arg(folder_path)
        .spawn();
}

pub fn open_file_item(file_path: &str) {
    let _ = std::process::Command::new("explorer")
        .arg(format!("/select,{}", file_path))
        .spawn();
}

pub fn pick_file_dialog() -> Option<String> {
    let script = r#"
        Add-Type -AssemblyName System.Windows.Forms
        $f = New-Object System.Windows.Forms.OpenFileDialog
        $f.Filter = 'Semua File Didukung|*.jpg;*.jpeg;*.png;*.webp;*.bmp;*.pdf;*.docx;*.doc;*.xlsx;*.xls;*.csv;*.pptx;*.ppt;*.txt;*.rtf|Dokumen (PDF, Word, Excel, PPT)|*.pdf;*.docx;*.doc;*.xlsx;*.xls;*.csv;*.pptx;*.ppt;*.txt;*.rtf|Gambar (JPG, PNG, WEBP, BMP)|*.jpg;*.jpeg;*.png;*.webp;*.bmp|Semua File (*.*)|*.*'
        $f.Title = 'Pilih Gambar atau Dokumen untuk Dikompres / Dikonversi'
        if ($f.ShowDialog() -eq [System.Windows.Forms.DialogResult]::OK) {
            Write-Output $f.FileName
        }
    "#;
    let mut cmd = std::process::Command::new("powershell");
    cmd.args(["-NoProfile", "-Command", script]);
    #[cfg(target_os = "windows")]
    cmd.creation_flags(CREATE_NO_WINDOW);

    let output = cmd.output().ok()?;
    let path = String::from_utf8_lossy(&output.stdout).trim().to_string();
    if path.is_empty() {
        None
    } else {
        Some(path)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn hasil_lama_tidak_ditimpa() {
        let dir = std::env::temp_dir().join(format!("notch-test-{}", std::process::id()));
        fs::create_dir_all(&dir).unwrap();
        assert_eq!(free_output_path(&dir, "foto", "jpg").1, "foto.jpg");
        fs::write(dir.join("foto.jpg"), b"1").unwrap();
        assert_eq!(free_output_path(&dir, "foto", "jpg").1, "foto (2).jpg");
        fs::write(dir.join("foto (2).jpg"), b"2").unwrap();
        assert_eq!(free_output_path(&dir, "foto", "jpg").1, "foto (3).jpg");
        fs::remove_dir_all(&dir).unwrap();
    }
}
