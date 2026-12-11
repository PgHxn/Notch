import { useCallback, useEffect, useMemo, useReducer, useState } from "react";
import { useXena, type XenaStatus } from "../../hooks/useXena";
import IslandCore from "../Island/IslandCore";
import type { XenaSlot } from "../Island/xenaSlot";
import XenaHudBar from "./XenaHudBar";
import XenaOrbButton from "./XenaOrbButton";
import XenaPanel from "./XenaPanel";
import { actionFromServer, initialUi, xenaReducer, type ApprovalDecision } from "./xenaState";
import "../../styles/xena.css";

declare global {
  interface Window {
    /** Alat uji manual (konsol DevTools). Dihapus saat izin sungguhan hidup di Step 4. */
    __xenaSim?: Record<string, (...args: never[]) => void>;
  }
}

// Pembungkus build Full: memegang state Xena dan menyambungkannya ke IslandCore lewat slot.
export default function XenaShell() {
  const [ui, dispatch] = useReducer(xenaReducer, initialUi);
  const [inputFocused, setInputFocused] = useState(false);

  const { status: connStatus, send } = useXena(
    useCallback((msg: Record<string, unknown>) => {
      const action = actionFromServer(msg);
      if (action) dispatch(action);
    }, [])
  );

  const approval = ui.approval;
  const status: XenaStatus = approval ? "awaiting_approval" : ui.override ?? connStatus;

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

  // Simulasi untuk verifikasi Step 2 (konsol DevTools): __xenaSim.approval2() dst.
  useEffect(() => {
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
      clear: () => dispatch({ type: "reset" }),
    };
    window.__xenaSim = sim as unknown as Window["__xenaSim"];
    return () => {
      delete window.__xenaSim;
    };
  }, []);

  const hudActive =
    !approval && (status === "listening" || status === "thinking" || status === "speaking");

  const slot: XenaSlot = useMemo(
    () => ({
      panelTab: "xena",
      renderOrb: ({ open, onToggle }) => <XenaOrbButton status={status} open={open} onToggle={onToggle} />,
      renderPanel: () => (
        <XenaPanel
          status={status}
          messages={ui.messages}
          approval={approval}
          onSend={handleSend}
          onDecision={handleDecision}
          onFocusChange={setInputFocused}
        />
      ),
      hud: hudActive ? <XenaHudBar status={status} transcript={ui.transcript} /> : null,
      lock: Boolean(approval) || inputFocused,
      wantsOpen: Boolean(approval),
    }),
    [status, ui.messages, ui.transcript, approval, hudActive, inputFocused, handleSend, handleDecision]
  );

  return <IslandCore ext={slot} />;
}
