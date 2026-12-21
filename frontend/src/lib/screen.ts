// The screen a person is on, for the Assistant panel, and the form it may fill
// (CRADLE-DECISIONS.md #99–#102, docs/guides/VIRTUAL-EMPLOYEES-FRONTEND.md →
// "The Assistant panel").
//
// A page publishes what it shows with useScreenDescription; the form open on it
// registers with useFillableForm. Both write into the registry <ScreenProvider>
// holds — the current screen only, no history. Nothing is sent anywhere until the
// person sends the panel a message: the model is called only when a person asks.

import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState,
  useSyncExternalStore } from "react";
import { apiRequest } from "./api";
import { useAuth } from "../store/auth";
import type { FillEvent, MenuItem, ScreenDescription, ScreenForm, ScreenRecord, ScreenValue,
  UndoneFill } from "../types/screen";

/** The tint on a field the assistant filled, until the person changes it. */
export const FILLED_CLASS = "bg-[var(--ds-fill)]";

/** What a page says about itself. */
export interface ScreenPage {
  page: string;
  record?: ScreenRecord;
  menu?: MenuItem[];
  seat?: string;
}

/** The form a page has open, as the registry reaches it. */
export interface OpenForm {
  id: string;
  title: string;
  /** Its fields as rendered now, with their labels and values. */
  describe: () => ScreenForm;
  apply: (fill: FillEvent) => void;
  /** Undo a fill: null once undone, else why it was refused. */
  undo: (fillId: string) => Promise<unknown>;
}

export interface ScreenRegistry {
  /** The description to send with a message; null when no page published one. */
  describe: () => ScreenDescription | null;
  publishPage: (page: ScreenPage | null) => void;
  /** Register the open form; returns the unregister function. */
  registerForm: (form: OpenForm) => () => void;
  openForm: () => OpenForm | null;
  /** Hand a fill to the form it is for; false when that form is no longer open. */
  applyFill: (fill: FillEvent) => boolean;
  subscribe: (listener: () => void) => () => void;
  version: () => number;
}

export function createScreenRegistry(): ScreenRegistry {
  let page: ScreenPage | null = null;
  let form: OpenForm | null = null;
  let version = 0;
  const listeners = new Set<() => void>();
  const changed = (): void => {
    version += 1;
    listeners.forEach((listener) => listener());
  };
  return {
    describe: () => {
      if (page === null) return null;
      return form ? { ...page, form: form.describe() } : { ...page };
    },
    publishPage: (next) => {
      page = next;
      changed();
    },
    registerForm: (next) => {
      form = next;
      changed();
      return () => {
        if (form === next) {
          form = null;
          changed();
        }
      };
    },
    openForm: () => form,
    applyFill: (fill) => {
      if (form === null || form.id !== fill.form_id) return false;
      form.apply(fill);
      return true;
    },
    subscribe: (listener) => {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
    version: () => version,
  };
}

export const ScreenContext = createContext<ScreenRegistry | null>(null);

/** The registry from <ScreenProvider>; throws outside one. */
export function useScreen(): ScreenRegistry {
  const registry = useContext(ScreenContext);
  if (registry === null) throw new Error("useScreen needs a <ScreenProvider> above it");
  return registry;
}

/** The open form, re-read whenever a page or form changes — for the panel. */
export function useOpenForm(): OpenForm | null {
  const registry = useScreen();
  useSyncExternalStore(registry.subscribe, registry.version);
  return registry.openForm();
}

/**
 * Publish what this page shows — its path, the record, the person's menu, the
 * seat they act in. Only what the page renders for this person: the menu lists
 * only screens they can open, the only places help may link to.
 */
export function useScreenDescription(page: ScreenPage): void {
  const registry = useScreen();
  const key = JSON.stringify(page);
  useEffect(() => {
    registry.publishPage(JSON.parse(key) as ScreenPage);
    return () => registry.publishPage(null);
  }, [registry, key]);
}

export function undoFillRequest(token: string | null, fillId: string): Promise<UndoneFill> {
  return apiRequest<UndoneFill>(`/api/screen/fills/${encodeURIComponent(fillId)}/undo`,
    { method: "POST" }, token);
}

/** A field the form renders: only those — a field the person may not see is never listed. */
export interface FillableField {
  name: string;
  label?: string;
}

export interface FillableForm {
  values: Record<string, ScreenValue>;
  /** The person's own change: the field becomes theirs, no longer filled. */
  setValue: (name: string, value: ScreenValue) => void;
  /** Filled fields still holding what the assistant put there: name → where it came from. */
  filledFields: Record<string, string>;
  isFilled: (name: string) => boolean;
  /** The latest fill — send it with the save, which reports it (`record_submit`). */
  fillId: string | null;
  /** Put back what the latest fill replaced, once the server has recorded the undo. */
  undoFill: () => Promise<void>;
  /** Why the last undo was refused, for `<Refusal>`; null otherwise. */
  undoError: unknown;
}

/**
 * Make the open form fillable by the Screen Assistant. `formId` is the form's
 * declared id (`agent/screens/` on the backend); `fields` are the fields this
 * screen renders for this person.
 */
export function useFillableForm(formId: string, fields: FillableField[],
  options: { title?: string; initial?: Record<string, ScreenValue> } = {}): FillableForm {
  const registry = useScreen();
  const token = useAuth((s) => s.token);
  const [values, setValues] = useState<Record<string, ScreenValue>>(options.initial ?? {});
  const [typed, setTyped] = useState<ReadonlySet<string>>(new Set());
  const [filledFields, setFilled] = useState<Record<string, string>>({});
  const [fillId, setFillId] = useState<string | null>(null);
  const [undoError, setUndoError] = useState<unknown>(null);
  const before = useRef<Record<string, ScreenValue>>({});
  const now = useRef({ values, typed, fillId, token, fields });
  now.current = { values, typed, fillId, token, fields };

  const apply = useCallback((fill: FillEvent): void => {
    const shown = new Set(now.current.fields.map((f) => f.name));
    const names = Object.keys(fill.fields).filter((name) => shown.has(name));
    before.current = Object.fromEntries(
      names.map((name) => [name, now.current.values[name] ?? null]));
    setValues((prev) => ({ ...prev, ...Object.fromEntries(
      names.map((name) => [name, fill.fields[name].value])) }));
    setFilled((prev) => ({ ...prev, ...Object.fromEntries(
      names.map((name) => [name, fill.fields[name].source])) }));
    setTyped((prev) => new Set([...prev].filter((name) => !names.includes(name))));
    setFillId(fill.fill_id);
    setUndoError(null);
  }, []);

  const undo = useCallback(async (id: string): Promise<unknown> => {
    try {
      await undoFillRequest(now.current.token, id);
    } catch (err) {
      setUndoError(err);
      return err;
    }
    const restored = before.current;
    setValues((prev) => ({ ...prev, ...restored }));
    setFilled((prev) => Object.fromEntries(
      Object.entries(prev).filter(([name]) => !(name in restored))));
    setFillId(null);
    setUndoError(null);
    before.current = {};
    return null;
  }, []);

  const title = options.title ?? formId;
  useEffect(() => registry.registerForm({
    id: formId,
    title,
    describe: () => ({
      id: formId,
      title,
      fields: now.current.fields.map((f) => ({
        name: f.name,
        ...(f.label ? { label: f.label } : {}),
        value: now.current.values[f.name] ?? null,
        typed_by_person: now.current.typed.has(f.name),
      })),
    }),
    apply,
    undo,
  }), [registry, formId, title, apply, undo]);

  const setValue = useCallback((name: string, value: ScreenValue): void => {
    setValues((prev) => ({ ...prev, [name]: value }));
    setTyped((prev) => new Set(prev).add(name));
    setFilled((prev) => {
      if (!(name in prev)) return prev;
      const rest = { ...prev };
      delete rest[name];
      return rest;
    });
  }, []);

  const undoFill = useCallback(async (): Promise<void> => {
    if (now.current.fillId) await undo(now.current.fillId);
  }, [undo]);

  return useMemo(() => ({
    values, setValue, filledFields, isFilled: (name: string) => name in filledFields,
    fillId, undoFill, undoError,
  }), [values, setValue, filledFields, fillId, undoFill, undoError]);
}
