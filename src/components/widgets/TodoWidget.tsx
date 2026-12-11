import { useState, useMemo, useEffect, useRef } from "react";
import {
  Plus,
  Trash2,
  Check,
  CalendarClock,
  ListChecks,
  ChevronLeft,
  ChevronRight,
  Pencil,
  RotateCcw,
} from "lucide-react";
import type { TodoItem, TodoPriority } from "../../types";
import { sortTodos } from "../../hooks/useTodos";

interface TodoInput {
  text: string;
  priority: TodoPriority;
  due: number | null;
  hasTime: boolean;
}

interface TodoWidgetProps {
  todos: TodoItem[];
  onAdd: (input: TodoInput) => void;
  onUpdate: (id: string, patch: Partial<TodoItem>) => void;
  onToggle: (id: string) => void;
  onRemove: (id: string) => void;
  onClearDone: (ids: string[]) => void;
  /** Dipanggil saat form tambah/ubah dibuka/ditutup (untuk menahan auto-tutup notch) */
  onFormOpenChange?: (open: boolean) => void;
}

type Filter = "all" | "active" | "done";

const DRAFT_KEY = "windows_island_todo_draft";
const DEFAULT_REMIND_HOUR = 8;

const PRIORITY_LABEL: Record<TodoPriority, string> = {
  high: "Tinggi",
  medium: "Sedang",
  low: "Rendah",
};
const PRIORITY_ORDER: TodoPriority[] = ["low", "medium", "high"];
const QUICK_DATES: Array<{ label: string; offset: number | null }> = [
  { label: "Tanpa tenggat", offset: null },
  { label: "Hari ini", offset: 0 },
  { label: "Besok", offset: 1 },
  { label: "Pekan depan", offset: 7 },
];

const startOfDay = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate());
const pad2 = (n: number) => String(n).padStart(2, "0");

function dayOffsetOf(ts: number): number {
  return Math.round((startOfDay(new Date(ts)).getTime() - startOfDay(new Date()).getTime()) / 86400000);
}

function dateFromOffset(offset: number): Date {
  const base = startOfDay(new Date());
  base.setDate(base.getDate() + offset);
  return base;
}

function formatDateLabel(offset: number): string {
  return dateFromOffset(offset).toLocaleDateString("id-ID", {
    weekday: "short",
    day: "numeric",
    month: "short",
  });
}

function formatDue(todo: TodoItem): string {
  if (todo.due === null) return "";
  const d = new Date(todo.due);
  const diff = dayOffsetOf(todo.due);
  const dayLabel =
    diff === 0
      ? "Hari ini"
      : diff === 1
      ? "Besok"
      : diff === -1
      ? "Kemarin"
      : d.toLocaleDateString("id-ID", { day: "numeric", month: "short" });
  return todo.hasTime ? `${dayLabel} ${pad2(d.getHours())}:${pad2(d.getMinutes())}` : dayLabel;
}

interface Draft {
  open: boolean;
  editingId: string | null;
  text: string;
  priority: TodoPriority;
  offset: number | null;
  hasTime: boolean;
  hour: number;
  minute: number;
}

function defaultTime(): { hour: number; minute: number } {
  const d = new Date(Date.now() + 3600000);
  return { hour: d.getHours(), minute: 0 };
}

function emptyDraft(): Draft {
  const t = defaultTime();
  return {
    open: false,
    editingId: null,
    text: "",
    priority: "medium",
    offset: null,
    hasTime: false,
    hour: t.hour,
    minute: t.minute,
  };
}

function loadDraft(): Draft {
  try {
    const raw = localStorage.getItem(DRAFT_KEY);
    if (!raw) return emptyDraft();
    return { ...emptyDraft(), ...JSON.parse(raw) };
  } catch {
    return emptyDraft();
  }
}

export default function TodoWidget({
  todos,
  onAdd,
  onUpdate,
  onToggle,
  onRemove,
  onClearDone,
  onFormOpenChange,
}: TodoWidgetProps) {
  const [filter, setFilter] = useState<Filter>("all");
  const [draft, setDraft] = useState<Draft>(loadDraft);
  const [toast, setToast] = useState<{ message: string; onUndo: () => void } | null>(null);
  const [nameError, setNameError] = useState<string | null>(null);
  const [dueDateError, setDueDateError] = useState<string | null>(null);
  const nameRef = useRef<HTMLInputElement>(null);
  const notifyRef = useRef(onFormOpenChange);
  notifyRef.current = onFormOpenChange;
  const firstFocusableRef = useRef<HTMLButtonElement>(null);
  const lastFocusableRef = useRef<HTMLButtonElement>(null);

  // Simpan draft sementara selama form terbuka; bersihkan saat ditutup.
  useEffect(() => {
    try {
      if (draft.open) localStorage.setItem(DRAFT_KEY, JSON.stringify(draft));
      else localStorage.removeItem(DRAFT_KEY);
    } catch {}
  }, [draft]);

  // Tahan auto-tutup notch selama form terbuka.
  useEffect(() => {
    notifyRef.current?.(draft.open);
  }, [draft.open]);
  useEffect(() => () => notifyRef.current?.(false), []);

  useEffect(() => {
    if (draft.open) nameRef.current?.focus();
  }, [draft.open]);

  const sorted = useMemo(() => sortTodos(todos), [todos]);
  const visible = useMemo(
    () => sorted.filter((t) => (filter === "all" ? true : filter === "active" ? !t.done : t.done)),
    [sorted, filter]
  );
  const activeCount = todos.filter((t) => !t.done).length;
  const doneCount = todos.length - activeCount;
  const now = Date.now();

  const patch = (p: Partial<Draft>) => setDraft((d) => ({ ...d, ...p }));

  const openNew = () => setDraft({ ...emptyDraft(), open: true });

  const openEdit = (t: TodoItem) => {
    const time = t.due !== null ? new Date(t.due) : null;
    const base = defaultTime();
    setDraft({
      open: true,
      editingId: t.id,
      text: t.text,
      priority: t.priority,
      offset: t.due !== null ? dayOffsetOf(t.due) : null,
      hasTime: Boolean(t.hasTime && time),
      hour: t.hasTime && time ? time.getHours() : base.hour,
      minute: t.hasTime && time ? time.getMinutes() : base.minute,
    });
  };

  const close = () => {
    setDraft(emptyDraft());
    setNameError(null);
    setDueDateError(null);
    // Restore focus to "+ Tambah" button after form closes
    setTimeout(() => firstFocusableRef.current?.focus(), 0);
  };

  const save = () => {
    const text = draft.text.trim();
    if (!text) {
      setNameError("Nama tugas tidak boleh kosong");
      nameRef.current?.focus();
      return;
    }
    setNameError(null);

    let due: number | null = null;
    if (draft.offset !== null) {
      const d = dateFromOffset(draft.offset);
      if (draft.hasTime) d.setHours(draft.hour, draft.minute, 0, 0);
      else d.setHours(DEFAULT_REMIND_HOUR, 0, 0, 0);
      due = d.getTime();
      // Warn if due date is in the past
      if (due < Date.now()) {
        setDueDateError("Tenggat sudah lewat");
        // Still allow saving but warn
      } else {
        setDueDateError(null);
      }
    } else {
      setDueDateError(null);
    }
    const hasTime = due !== null && draft.hasTime;
    if (draft.editingId) {
      onUpdate(draft.editingId, { text, priority: draft.priority, due, hasTime });
    } else {
      onAdd({ text, priority: draft.priority, due, hasTime });
    }
    close();
  };

  // Focus trap for form modal
  useEffect(() => {
    if (!draft.open) return;
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key !== "Tab") return;
      const focusableElements = [
        firstFocusableRef.current,
        lastFocusableRef.current,
      ].filter(Boolean) as HTMLElement[];
      if (focusableElements.length < 2) return;

      const [first, last] = focusableElements;
      if (e.shiftKey) {
        if (document.activeElement === first) {
          e.preventDefault();
          last.focus();
        }
      } else {
        if (document.activeElement === last) {
          e.preventDefault();
          first.focus();
        }
      }
    };
    document.addEventListener("keydown", handleKeyDown);
    return () => document.removeEventListener("keydown", handleKeyDown);
  }, [draft.open]);

  // ── FORM TAMBAH / UBAH ──
  if (draft.open) {
    const minOffset = Math.min(0, draft.offset ?? 0);
    const stop = (e: React.KeyboardEvent) => e.stopPropagation();
    return (
      <div
        className="oneui-todo-root oneui-todo-form"
        onClick={(e) => e.stopPropagation()}
        onKeyDown={(e) => {
          e.stopPropagation();
          if (e.key === "Escape") close();
        }}
      >
        <div className="oneui-todo-form-head">
          <button type="button" className="oneui-todo-back" onClick={close} aria-label="Kembali ke daftar tugas">
            <ChevronLeft size={14} />
            <span>Batal</span>
          </button>
          <span className="oneui-todo-form-title">
            {draft.editingId ? "Ubah tugas" : "Tugas baru"}
          </span>
          <button
            type="button"
            className="oneui-todo-save"
            onClick={save}
            disabled={!draft.text.trim()}
          >
            Simpan
          </button>
        </div>

        <input
          ref={nameRef}
          className="oneui-todo-name"
          type="text"
          value={draft.text}
          placeholder="Nama tugas"
          maxLength={120}
          onChange={(e) => { patch({ text: e.target.value }); setNameError(null); }}
          onKeyDown={(e) => {
            stop(e);
            if (e.key === "Enter") save();
          }}
          aria-invalid={nameError ? "true" : "false"}
          aria-describedby={nameError ? "name-error" : undefined}
        />
        {nameError && <span id="name-error" className="oneui-todo-error">{nameError}</span>}

        <div className="oneui-todo-field">
          <span className="oneui-todo-field-label">Prioritas</span>
          <div className="oneui-todo-chips" role="radiogroup" aria-label="Prioritas tugas">
            {PRIORITY_ORDER.map((p) => (
              <button
                key={p}
                type="button"
                role="radio"
                aria-checked={draft.priority === p}
                className={`oneui-todo-chip prio-${p} ${draft.priority === p ? "active" : ""}`}
                onClick={() => patch({ priority: p })}
              >
                <span className="oneui-todo-dot" />
                {PRIORITY_LABEL[p]}
              </button>
            ))}
          </div>
        </div>

        <div className="oneui-todo-field">
          <span className="oneui-todo-field-label">Tenggat</span>
          <div className="oneui-todo-chips" role="radiogroup" aria-label="Tenggat tugas">
            {QUICK_DATES.map((q) => (
              <button
                key={q.label}
                type="button"
                role="radio"
                aria-checked={draft.offset === q.offset}
                className={`oneui-todo-chip ${draft.offset === q.offset ? "active" : ""}`}
                onClick={() => patch({ offset: q.offset, hasTime: q.offset === null ? false : draft.hasTime })}
              >
                {q.label}
              </button>
            ))}
          </div>
        </div>

        {draft.offset !== null && (
          <div className="oneui-todo-when">
            <div className="oneui-todo-stepper" aria-label="Tanggal">
              <button
                type="button"
                disabled={draft.offset <= minOffset}
                onClick={() => patch({ offset: (draft.offset as number) - 1 })}
                aria-label="Hari sebelumnya"
              >
                <ChevronLeft size={13} />
              </button>
              <span className="oneui-todo-stepper-value wide">{formatDateLabel(draft.offset)}</span>
              <button
                type="button"
                onClick={() => patch({ offset: (draft.offset as number) + 1 })}
                aria-label="Hari berikutnya"
              >
                <ChevronRight size={13} />
              </button>
            </div>

            <button
              type="button"
              role="switch"
              aria-checked={draft.hasTime}
              className={`oneui-todo-switch ${draft.hasTime ? "on" : ""}`}
              onClick={() => patch({ hasTime: !draft.hasTime })}
            >
              <span className="oneui-todo-switch-track">
                <span className="oneui-todo-switch-thumb" />
              </span>
              <span>Tambah jam</span>
            </button>

            {draft.hasTime && (
              <div className="oneui-todo-time">
                <div className="oneui-todo-stepper" aria-label="Jam">
                  <button
                    type="button"
                    onClick={() => patch({ hour: (draft.hour + 23) % 24 })}
                    aria-label="Kurangi jam"
                  >
                    <ChevronLeft size={12} />
                  </button>
                  <span className="oneui-todo-stepper-value">{pad2(draft.hour)}</span>
                  <button
                    type="button"
                    onClick={() => patch({ hour: (draft.hour + 1) % 24 })}
                    aria-label="Tambah jam"
                  >
                    <ChevronRight size={12} />
                  </button>
                </div>
                <span className="oneui-todo-colon">:</span>
                <div className="oneui-todo-stepper" aria-label="Menit">
                  <button
                    type="button"
                    onClick={() => patch({ minute: (draft.minute + 55) % 60 })}
                    aria-label="Kurangi menit"
                  >
                    <ChevronLeft size={12} />
                  </button>
                  <span className="oneui-todo-stepper-value">{pad2(draft.minute)}</span>
                  <button
                    type="button"
                    onClick={() => patch({ minute: (draft.minute + 5) % 60 })}
                    aria-label="Tambah menit"
                  >
                    <ChevronRight size={12} />
                  </button>
                </div>
              </div>
            )}
          </div>
        )}
        {dueDateError && <span className="oneui-todo-error">{dueDateError}</span>}
      </div>
    );
  }

  // ── DAFTAR TUGAS ──
  return (
    <div className="oneui-todo-root" onClick={(e) => e.stopPropagation()}>
      <div className="oneui-todo-top">
        <div className="oneui-todo-seg" role="radiogroup" aria-label="Filter tugas">
          {(["all", "active", "done"] as Filter[]).map((f) => (
            <button
              key={f}
              type="button"
              role="radio"
              aria-checked={filter === f ? true : false}
              className={`oneui-todo-seg-btn ${filter === f ? "active" : ""}`}
              onClick={() => setFilter(f)}
            >
              {f === "all" ? "Semua" : f === "active" ? "Aktif" : "Selesai"}
            </button>
          ))}
        </div>
        <button
          ref={firstFocusableRef}
          type="button"
          className="oneui-todo-new"
          onClick={openNew}
        >
          <Plus size={13} />
          <span>Tambah</span>
        </button>
      </div>

      <div className="oneui-todo-list">
        {visible.length === 0 ? (
          <div className="oneui-todo-empty">
            <ListChecks size={20} />
            <span>
              {todos.length === 0
                ? "Belum ada tugas"
                : filter === "done"
                ? "Belum ada tugas selesai"
                : "Semua tugas beres"}
            </span>
          </div>
        ) : (
          visible.map((t) => {
            const overdue = !t.done && t.due !== null && t.due <= now;
            return (
              <div
                key={t.id}
                className={`oneui-todo-item prio-${t.priority} ${t.done ? "is-done" : ""} ${
                  overdue ? "is-overdue" : ""
                }`}
              >
                <button
                  type="button"
                  className="oneui-todo-check"
                  onClick={() => onToggle(t.id)}
                  aria-label={t.done ? "Tandai belum selesai" : "Tandai selesai"}
                  aria-pressed={t.done}
                >
                  {t.done && <Check size={11} strokeWidth={3} />}
                </button>

                <div className="oneui-todo-body" onDoubleClick={() => openEdit(t)}>
                  <span className="oneui-todo-text" title={t.text}>
                    {t.text}
                  </span>
                  <span className="oneui-todo-meta">
                    <span className={`oneui-todo-dot prio-${t.priority}`} />
                    {PRIORITY_LABEL[t.priority]}
                    {t.due !== null && (
                      <>
                        <CalendarClock size={10} />
                        {formatDue(t)}
                        {overdue ? " (lewat)" : ""}
                      </>
                    )}
                  </span>
                </div>

                <button
                  type="button"
                  className="oneui-todo-icon-btn"
                  onClick={() => openEdit(t)}
                  title="Ubah tugas"
                  aria-label="Ubah tugas"
                >
                  <Pencil size={12} />
                </button>
                <button
                  type="button"
                  className="oneui-todo-icon-btn danger"
                  onClick={() => {
                    const deletedItem = t;
                    onRemove(t.id);
                    setToast({
                      message: "Tugas dihapus",
                      onUndo: () => {
                        onAdd({ text: deletedItem.text, priority: deletedItem.priority, due: deletedItem.due, hasTime: Boolean(deletedItem.hasTime) });
                        setToast(null);
                      },
                    });
                    setTimeout(() => setToast(null), 4000);
                  }}
                  title="Hapus tugas"
                  aria-label="Hapus tugas"
                >
                  <Trash2 size={12} />
                </button>
              </div>
            );
          })
        )}
      </div>

      <div className="oneui-todo-footer">
        <span>{activeCount} tugas tersisa</span>
        {doneCount > 0 && (
          <button
            ref={lastFocusableRef}
            type="button"
            className="oneui-todo-clear"
            onClick={() => {
              const doneItems = todos.filter((t) => t.done);
              const doneIds = doneItems.map((t) => t.id);
              onClearDone(doneIds);
              setToast({
                message: `${doneCount} tugas selesai dihapus`,
                onUndo: () => {
                  doneItems.forEach((item) => onAdd({ text: item.text, priority: item.priority, due: item.due, hasTime: Boolean(item.hasTime) }));
                  setToast(null);
                },
              });
              setTimeout(() => setToast(null), 4000);
            }}
          >
            Hapus yang selesai
          </button>
        )}
      </div>
      {toast && (
        <div className="oneui-todo-toast" role="alert" aria-live="polite">
          <span>{toast.message}</span>
          <button
            type="button"
            className="oneui-todo-toast-undo"
            onClick={toast.onUndo}
          >
            <RotateCcw size={10} />
            Batalkan
          </button>
        </div>
      )}
    </div>
  );
}
