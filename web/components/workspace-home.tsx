"use client";

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useState } from "react";
import { Page } from "../hooks/use-atlas-queries";
import { isWorkspacePage } from "../lib/workspace-page";
import { Workspace } from "./workspace";

export function WorkspaceHome({ initialPage }: { initialPage?: string }) {
  const [client] = useState(
    () => new QueryClient({ defaultOptions: { queries: { retry: false } } }),
  );
  const page: Page = isWorkspacePage(initialPage) ? initialPage : "overview";
  return (
    <QueryClientProvider client={client}>
      <Workspace initialPage={page} />
    </QueryClientProvider>
  );
}
