import { useState, useEffect, useCallback, useMemo, useRef } from "react";
import type { TodoItem, TodoPriority } from "../types";

const STORAGE_KEY = "windows_island_todos";

function load(): TodoItem[] {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    return parsed.filter(
      (t) => t && typeof t.id === "string" && typeof t.text === "string"
    ) as TodoItem[];
  } catch {
    return [];
  }
}

const PRIORITY_RANK: Record<TodoPriority, number> = { high: 0, medium: 1, low: 2 };

export function sortTodos(items: TodoItem[]): TodoItem[] {
  return [...items].sort((a, b) => {
    if (a.done !== b.done) return a.done ? 1 : -1;
    const ad = a.due ?? Number.POSITIVE_INFINITY;
    const bd = b.due ?? Number.POSITIVE_INFINITY;
    if (!a.done && ad !== bd) return ad - bd;
    if (PRIORITY_RANK[a.priority] !== PRIORITY_RANK[b.priority]) {
      return PRIORITY_RANK[a.priority] - PRIORITY_RANK[b.priority];
    }
    return b.createdAt - a.createdAt;
  });
}

interface AddInput {
  text: string;
  priority: TodoPriority;
  due: number | null;
  hasTime?: boolean;
}

/**
 * State To-Do (localStorage) + pengingat tenggat.
 * onRemind dipanggil SEKALI per tugas saat tenggat tiba.
 */
export function useTodos(onRemind?: (todo: TodoItem, overdueMs: number) => void) {
  const [todos, setTodos] = useState<TodoItem[]>(load);
  const remindRef = useRef(onRemind);
  remindRef.current = onRemind;

  useEffect(() => {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(todos));
    } catch {}
  }, [todos]);

  const add = useCallback((input: AddInput) => {
    const text = input.text.trim();
    if (!text) return;
    setTodos((prev) => [
      {
        id: `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
        text,
        done: false,
        priority: input.priority,
        due: input.due,
        hasTime: input.hasTime ?? false,
        createdAt: Date.now(),
        reminded: false,
      },
      ...prev,
    ]);
  }, []);

  const update = useCallback((id: string, patch: Partial<TodoItem>) => {
    setTodos((prev) =>
      prev.map((t) => {
        if (t.id !== id) return t;
        const next = { ...t, ...patch };
        // Jika tenggat diubah, izinkan pengingat baru
        if (patch.due !== undefined && patch.due !== t.due) next.reminded = false;
        return next;
      })
    );
  }, []);

  const toggle = useCallback((id: string) => {
    setTodos((prev) => prev.map((t) => (t.id === id ? { ...t, done: !t.done } : t)));
  }, []);

  const remove = useCallback((id: string) => {
    setTodos((prev) => prev.filter((t) => t.id !== id));
  }, []);

  const clearDone = useCallback(() => {
    setTodos((prev) => prev.filter((t) => !t.done));
  }, []);

  // Pengingat: cek tiap 15 detik; tiap tugas hanya diingatkan sekali.
  useEffect(() => {
    const check = () => {
      const now = Date.now();
      const due = todos.filter((t) => !t.done && t.due !== null && !t.reminded && t.due <= now);
      if (due.length === 0) return;
      const ids = new Set(due.map((t) => t.id));
      setTodos((prev) => prev.map((t) => (ids.has(t.id) ? { ...t, reminded: true } : t)));
      due.forEach((t) => remindRef.current?.(t, now - (t.due as number)));
    };
    check();
    const timer = setInterval(check, 15000);
    return () => clearInterval(timer);
  }, [todos]);

  const activeCount = useMemo(() => todos.filter((t) => !t.done).length, [todos]);
  const overdueCount = useMemo(() => {
    const now = Date.now();
    return todos.filter((t) => !t.done && t.due !== null && (t.due as number) <= now).length;
  }, [todos]);

  return { todos, add, update, toggle, remove, clearDone, activeCount, overdueCount };
}
