import { useCallback, useEffect, useMemo, useReducer, useRef, useState } from "react";
import { invoke } from "@tauri-apps/api/core";
import { listen } from "@tauri-apps/api/event";
import { useXena, type XenaStatus } from "../../hooks/useXena";
import IslandCore from "../Island/IslandCore";
import type { IslandHost, XenaSlot } from "../Island/xenaSlot";
import { executeAction } from "./actionExecutor";
import XenaCat from "./XenaCat";
import XenaHudBar from "./XenaHudBar";
import XenaOrbButton from "./XenaOrbButton";
import XenaPanel from "./XenaPanel";
import { useXenaCore } from "./useXenaCore";
import { actionFromServer, initialUi, xenaReducer, type ApprovalDecision } from "./xenaState";
import "../../styles/xena.css";

const NOTICE_MS = 4000;

declare global {
  interface Window {
    /** Alat uji UI manual (konsol DevTools), hanya ada di mode dev. */
    __xenaSim?: Record<string, (...args: never[]) => void>;
  }
}

// Pembungkus build Full: memegang state Xena dan menyambungkannya ke IslandCore lewat slot.
export default function XenaShell() {
  const [ui, dispatch] = useReducer(xenaReducer, initialUi);
  const [inputFocused, setInputFocused] = useState(false);
  const hostRef = useRef<IslandHost | null>(null);
  const sendRef = useRef<(payload: object) => void>(() => {});
  const pttRegistered = useRef<string | null>(null);
  // Tombol kucing di panel Kontrol. null = belum dibaca, jadi belum menyambung.
  const [enabled, setEnabled] = useState<boolean | null>(null);
  useEffect(() => {
    invoke<boolean>("xena_get_enabled").then(setEnabled).catch(() => setEnabled(true));
  }, []);

  // Tombol tahan-bicara global (Rust): dipasang sesuai pengaturan dari server; hasilnya dilaporkan balik.
  const registerPtt = useCallback(async (combo: string) => {
    if (pttRegistered.current === combo) return;
    try {
      await invoke("xena_set_ptt", { combo });
      pttRegistered.current = combo;
      sendRef.current({ type: "ptt_status", ok: true });
    } catch (err) {
      sendRef.current({ type: "ptt_status", ok: false, error: String(err) });
    }
  }, []);

  // Xena Core meminta notch menjalankan aksi (fitur native Windows-Island); hasilnya dikirim balik.
  const runAction = useCallback(async (msg: Record<string, unknown>) => {
    if (typeof msg.id !== "string" || typeof msg.action !== "string") return;
    const result = await executeAction(msg.action, msg.args, { invoke, host: hostRef.current });
    sendRef.current(
      result.ok
        ? { type: "action_result", id: msg.id, ok: true, data: result.data }
        : { type: "action_result", id: msg.id, ok: false, error: result.error }
    );
  }, []);

  const { status: connStatus, send } = useXena(
    useCallback(
      (msg: Record<string, unknown>) => {
        if (msg.type === "action_request") {
          void runAction(msg);
          return;
        }
        if (msg.type === "voice") {
          if (typeof msg.shortcut === "string") void registerPtt(msg.shortcut);
          const tts = msg.tts as { muted?: unknown } | undefined;
          if (tts) dispatch({ type: "muted", muted: tts.muted === true });
          return;
        }
        const action = actionFromServer(msg);
        if (action) dispatch(action);
      },
      [runAction, registerPtt]
    ),
    "notch",
    enabled === true
  );
  sendRef.current = send;

  const bindHost = useCallback((host: IslandHost | null) => {
    hostRef.current = host;
  }, []);

  const approval = ui.approval;
  const status: XenaStatus = approval ? "awaiting_approval" : ui.override ?? connStatus;
  const connected = connStatus !== "offline";

  // Tersambung (atau tersambung ulang setelah server dimulai ulang): minta pengaturan suara untuk memasang tombol PTT.
  useEffect(() => {
    if (!connected) return;
    pttRegistered.current = null;
    send({ type: "voice_get" });
  }, [connected, send]);

  // Tombol PTT: ditahan = mulai merekam, dilepas = kirim.
  useEffect(() => {
    let off = false;
    let unlisten: (() => void) | undefined;
    listen<string>("xena-ptt", (e) => {
      if (e.payload === "pressed") sendRef.current({ type: "ptt_start" });
      else if (e.payload === "released") sendRef.current({ type: "ptt_stop" });
    })
      .then((fn) => {
        if (off) fn();
        else unlisten = fn;
      })
      .catch(() => {});
    return () => {
      off = true;
      unlisten?.();
    };
  }, []);

  const togglePower = useCallback(async () => {
    const next = !enabled;
    const ok = await invoke<boolean>("xena_set_enabled", { enabled: next }).catch(() => false);
    if (!ok) return "Xena tidak bisa diubah";
    if (!next) {
      dispatch({ type: "reset" });
      setInputFocused(false);
      pttRegistered.current = null;
    }
    setEnabled(next);
    return next ? "Xena dinyalakan" : "Xena dimatikan";
  }, [enabled]);

  const toggleMute = useCallback(() => send({ type: "tts_mute", muted: !ui.muted }), [send, ui.muted]);

  const holdStart = useCallback(() => sendRef.current({ type: "ptt_start" }), []);
  const holdEnd = useCallback(() => sendRef.current({ type: "ptt_stop" }), []);

  // Pemberitahuan di Now Bar hilang sendiri.
  const noticeId = ui.notice?.id;
  useEffect(() => {
    if (noticeId === undefined) return;
    const timer = window.setTimeout(() => dispatch({ type: "notice_clear", id: noticeId }), NOTICE_MS);
    return () => window.clearTimeout(timer);
  }, [noticeId]);

  const handleDecision = useCallback(
    (decision: ApprovalDecision) => {
      if (!approval) return;
      send({ type: "approval_response", id: approval.id, decision });
      dispatch({ type: "approval_done", id: approval.id });
    },
    [approval, send]
  );

  const handleSend = useCallback(
    (text: string) => {
      dispatch({ type: "message", role: "user", text });
      send({ type: "user_message", text });
    },
    [send]
  );

  const openSettings = useCallback(() => {
    invoke("open_xena_settings").catch((err) => console.warn("Gagal membuka pengaturan Xena:", err));
  }, []);

  const dismissSetup = useCallback(() => {
    send({ type: "settings_update", values: { onboarding_dismissed: true } });
  }, [send]);

  // Simulasi untuk verifikasi UI (konsol DevTools): __xenaSim.approval3() dst. Hanya mode dev;
  // build rilis tidak membawanya. Kartu simulasi tidak punya id di server, jadi tombolnya tidak berefek.
  useEffect(() => {
    if (!import.meta.env.DEV) return;
    const sim = {
      approval2: () =>
        dispatch({
          type: "approval",
          approval: { id: "sim-2", tier: 2, title: "Atur volume ke 30%", preview: "set_laptop_volume(30)" },
        }),
      approval3: () =>
        dispatch({
          type: "approval",
          approval: {
            id: "sim-3",
            tier: 3,
            title: "Jalankan perintah terminal",
            preview: "pnpm install",
            cwd: "D:\\Widget",
            danger: "Perintah ini mengubah file di komputer.",
          },
        }),
      status: (s: XenaStatus) => dispatch({ type: "override", status: s }),
      say: (text: string) => dispatch({ type: "transcript", text }),
      notice: (text: string) => dispatch({ type: "notice", text }),
      clear: () => dispatch({ type: "reset" }),
    };
    window.__xenaSim = sim as unknown as Window["__xenaSim"];
    return () => {
      delete window.__xenaSim;
    };
  }, []);

  // Versi pasangan: notch yang menyiapkan server. Selesai penyiapan pertama = buka panduan.
  const core = useXenaCore(openSettings);
  const needsCore = enabled === true && !connected && core.status.state !== "external" && core.status.state !== "running";

  const noBrain = connected && ui.brain.mode === "none";
  const hudActive = !approval && (status === "listening" || status === "thinking" || status === "speaking");

  const slot: XenaSlot = useMemo(() => {
    let hud = null;
    if (ui.notice && !approval) {
      hud = <XenaHudBar status="idle" transcript={ui.notice.text} quiet />;
    } else if (hudActive) {
      hud = <XenaHudBar status={status} transcript={ui.transcript} />;
    }
    return {
      panelTab: "xena",
      renderOrb: ({ open, onToggle }) =>
        enabled && (
          <XenaOrbButton
            status={status}
            open={open}
            noBrain={noBrain}
            onToggle={onToggle}
            onHoldStart={holdStart}
            onHoldEnd={holdEnd}
          />
        ),
      power:
        enabled === null
          ? null
          : {
              on: enabled,
              label: "Xena",
              title: enabled ? "Xena aktif (klik untuk mematikan sepenuhnya)" : "Xena mati (klik untuk menyalakan)",
              icon: <XenaCat status={enabled ? "idle" : "offline"} size={18} />,
              toggle: togglePower,
            },
      renderPanel: () => (
        <XenaPanel
          status={status}
          brain={ui.brain}
          messages={ui.messages}
          approval={approval}
          onSend={handleSend}
          onDecision={handleDecision}
          onFocusChange={setInputFocused}
          onOpenSettings={openSettings}
          onDismissSetup={dismissSetup}
          muted={ui.muted}
          onToggleMute={toggleMute}
          core={needsCore ? core.status : null}
          onSetupCore={core.setup}
        />
      ),
      hud,
      lock: Boolean(approval) || inputFocused,
      wantsOpen: Boolean(approval),
      bindHost,
    };
  }, [
    status, noBrain, ui.brain, ui.messages, ui.transcript, ui.notice, approval, hudActive,
    inputFocused, handleSend, handleDecision, openSettings, dismissSetup, bindHost, holdStart, holdEnd, ui.muted, toggleMute,
    needsCore, core.status, core.setup, enabled, togglePower,
  ]);

  return <IslandCore ext={slot} />;
}
