// The screen a person is on, as the Assistant panel sends it with a message, and
// what the Screen Assistant sends back to fill a form (CRADLE-DECISIONS.md #99–#102).
// Mirrors backend/agent/screens/description.py: the current screen only, and only
// what it renders for this person.

export type ScreenValue = string | number | boolean | null;

/** The record the screen shows, if one. */
export interface ScreenRecord {
  type: string;
  id: string;
  title?: string;
}

/** One field of the open form, as rendered. */
export interface ScreenField {
  name: string;
  label?: string;
  value: ScreenValue;
  /** The person typed it; a fill keeps it unless they ask. */
  typed_by_person?: boolean;
}

export interface ScreenForm {
  id: string;
  title?: string;
  fields: ScreenField[];
}

/** A screen the person can open — the only places help links to. */
export interface MenuItem {
  label: string;
  path: string;
}

/** The screen, as the panel sends it to `POST /api/agui/screen` in `context` `cradle.screen`. */
export interface ScreenDescription {
  page: string;
  record?: ScreenRecord;
  form?: ScreenForm;
  /** The seat the person acts in, as the screen names it. */
  seat?: string;
  menu?: MenuItem[];
}

/** One filled field: its value and where the assistant took it from. */
export interface FilledValue {
  value: ScreenValue;
  source: string;
}

/** A fill: the arguments of the Screen Assistant's `fill_form` tool call on the chat stream. */
export interface FillEvent {
  fill_id: string;
  form_id: string;
  fields: Record<string, FilledValue>;
}

/** `POST /api/screen/fills/{id}/undo`. */
export interface UndoneFill {
  fill_id: string;
  undone_at: string;
}
