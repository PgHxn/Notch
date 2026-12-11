import { getCurrentWebviewWindow } from "@tauri-apps/api/webviewWindow";
import XenaSettingsWindow from "./settings/XenaSettingsWindow";
import XenaShell from "./XenaShell";

const SETTINGS_LABEL = "xena-settings";

function currentLabel(): string {
  try {
    return getCurrentWebviewWindow().label;
  } catch {
    return "main"; // dibuka di browser biasa
  }
}

// Titik masuk build Full: jendela utama = notch, jendela "xena-settings" = Pengaturan Xena.
export default function XenaEntry() {
  return currentLabel() === SETTINGS_LABEL ? <XenaSettingsWindow /> : <XenaShell />;
}
