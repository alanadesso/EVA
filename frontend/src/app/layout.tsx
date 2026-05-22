import type { Metadata } from "next";
import { Space_Grotesk, Inter } from "next/font/google";
import "./globals.css";
import { AnalyticsProvider } from "@/components/AnalyticsProvider";

// Bold variable display font for headings; clean neutral body font.
const display = Space_Grotesk({
  variable: "--font-display-src",
  subsets: ["latin"],
  display: "swap",
});

const body = Inter({
  variable: "--font-body-src",
  subsets: ["latin"],
  display: "swap",
});

export const metadata: Metadata = {
  title: "EVA — Lugano events, narrowed to your taste",
  description:
    "EVA aggregates real events across Lugano, ranks them to your taste, and lets you build a personal agenda.",
};

export default function RootLayout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  // The locale layout sets <html lang>; this root only wires fonts + the body.
  // Font CSS variables are applied here so they cascade to every locale tree.
  return (
    <html lang="en" className={`${display.variable} ${body.variable}`}>
      <body className="min-h-full">
        <AnalyticsProvider>{children}</AnalyticsProvider>
      </body>
    </html>
  );
}
