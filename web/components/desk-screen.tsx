"use client";

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ReactNode, useState } from "react";
import { DeskRoute } from "../lib/workspace-page";
import { AuthenticatedShell } from "./authenticated-shell";
import { Card } from "./ui";

export function DeskScreen({
  route,
  title,
  lede,
  children,
}: {
  route: DeskRoute;
  title: string;
  lede: string;
  children: ReactNode;
}) {
  const [client] = useState(
    () => new QueryClient({ defaultOptions: { queries: { retry: false } } }),
  );
  return (
    <QueryClientProvider client={client}>
      <AuthenticatedShell
        page="overview"
        route={route}
        title={title}
        lede={lede}
      >
        <div className="desk">
          <Card>
            <div className="card-body">{children}</div>
          </Card>
        </div>
      </AuthenticatedShell>
    </QueryClientProvider>
  );
}
