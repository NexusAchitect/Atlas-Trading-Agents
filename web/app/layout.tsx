import type { Metadata } from "next";
import "./globals.css";
export const metadata: Metadata = {
  title: "Atlas Trading | Simulation workspace",
  description:
    "Reconstructed foundation. Fictitious capital and explicit deterministic risk controls.",
};
export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="pt-BR">
      <body>{children}</body>
    </html>
  );
}
