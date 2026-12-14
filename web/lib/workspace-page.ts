export const WORKSPACE_PAGES = [
  "overview",
  "agents",
  "strategies",
  "orders",
  "profile",
  "brokers",
  "risk",
  "security",
  "audit",
] as const;

export const DESK_LINKS = [
  ["/mercado", "Mercado"],
  ["/laboratorio", "Laboratório"],
  ["/memoria", "Memória"],
  ["/aprovacao", "Aprovação"],
  ["/operacao", "Operação"],
] as const;

export type DeskRoute = (typeof DESK_LINKS)[number][0];

export type WorkspacePage = (typeof WORKSPACE_PAGES)[number];

export function isWorkspacePage(
  value: string | undefined,
): value is WorkspacePage {
  return (
    value !== undefined &&
    (WORKSPACE_PAGES as readonly string[]).includes(value)
  );
}
