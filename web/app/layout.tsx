import type { Metadata } from "next";
import { Wix_Madefor_Display, Wix_Madefor_Text } from "next/font/google";
import "./globals.css";

const wixDisplay = Wix_Madefor_Display({
  subsets: ["latin"],
  weight: ["500"],
  variable: "--font-wix-display",
  display: "swap",
  preload: false,
});

const wixText = Wix_Madefor_Text({
  subsets: ["latin"],
  weight: ["400", "500"],
  variable: "--font-wix-text",
  display: "swap",
  preload: false,
});

export const metadata: Metadata = {
  title: "Atlas Trading | Simulation workspace",
  description:
    "Reconstructed foundation. Fictitious capital and explicit deterministic risk controls.",
};
export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <html
      lang="pt-BR"
      className={`${wixText.variable} ${wixDisplay.variable}`}
    >
      <body>{children}</body>
    </html>
  );
}
