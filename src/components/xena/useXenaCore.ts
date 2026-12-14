import { useCallback, useEffect, useRef, useState } from "react";
import { invoke } from "@tauri-apps/api/core";
import { listen } from "@tauri-apps/api/event";

export interface CoreStatus {
  state: "external" | "missing" | "setting_up" | "starting" | "running" | "error";
  step: number;
  total: number;
  message: string;
}

const EXTERNAL: CoreStatus = { state: "external", step: 0, total: 0, message: "" };

/** Status server Xena yang dikelola notch (versi pasangan). `onFirstReady` dipanggil setelah penyiapan pertama selesai. */
export function useXenaCore(onFirstReady: () => void) {
  const [status, setStatus] = useState<CoreStatus>(EXTERNAL);
  const settingUp = useRef(false);
  const ready = useRef(onFirstReady);
  ready.current = onFirstReady;

  useEffect(() => {
    let off = false;
    let unlisten: (() => void) | undefined;
    const apply = (next: CoreStatus) => {
      if (next.state === "setting_up") settingUp.current = true;
      if (next.state === "running" && settingUp.current) {
        settingUp.current = false;
        ready.current();
      }
      setStatus(next);
    };
    listen<CoreStatus>("xena-core", (e) => apply(e.payload))
      .then((fn) => {
        if (off) fn();
        else unlisten = fn;
        return invoke<CoreStatus>("xena_core_status").then(apply);
      })
      .catch(() => {});
    return () => {
      off = true;
      unlisten?.();
    };
  }, []);

  const setup = useCallback(() => {
    invoke("xena_core_setup").catch((err) => setStatus({ ...EXTERNAL, state: "error", message: String(err) }));
  }, []);

  return { status, setup };
}
