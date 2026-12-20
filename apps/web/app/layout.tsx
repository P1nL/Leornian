import type { Metadata, Viewport } from "next";
import { Geist, Lora } from "next/font/google";
import "./globals.css";
import "@/leornian/fonts.css";
import "@/leornian/expansion-motion.css";
import "@/leornian/entry-spacing.css";
import "@/features/ui-layout/classic/classic.css";
import "@/features/ui-layout/modern/modern.css";
import { SettingsDrawerHost } from "@/leornian/SettingsDrawerHost";
import ThemeScript from "@/components/ThemeScript";
import { MaterialNoticeBridge } from "@/leornian/Programming";
import ToastViewport from "@/components/common/ToastViewport";
import MotionProvider from "@/components/common/MotionProvider";
import SettingsReturnTracker from "@/components/settings/SettingsReturnTracker";
import { WorkspaceNavigation } from "@/components/workspaces/WorkspaceNavigation";
import { AppShellProvider } from "@/context/AppShellContext";
import { I18nClientBridge } from "@/i18n/I18nClientBridge";

const reasoningFont = Geist({
  subsets: ["latin"],
  display: "swap",
  variable: "--font-reasoning-sans",
});

const fontSerif = Lora({
  subsets: ["latin"],
  display: "swap",
  variable: "--font-reader-serif",
});

export const viewport: Viewport = { interactiveWidget: "resizes-content" };

export const metadata: Metadata = {
  title: "Leornian",
  description: "Local workspace for chat, study, and notes",
  icons: {
    icon: [
      { url: "/brand/leornian-owl-favicon-16.png", sizes: "16x16", type: "image/png" },
      { url: "/brand/leornian-owl-favicon-32.png", sizes: "32x32", type: "image/png" },
    ],
    apple: "/brand/leornian-owl-apple-touch-icon.png",
  },
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html
      lang="en"
      suppressHydrationWarning
      data-scroll-behavior="smooth"
      className={`${reasoningFont.variable} ${fontSerif.variable}`}
    >
      <head>
        <link rel="preload" as="image" type="image/webp" href="/brand/leornian-owl-welcome.webp" crossOrigin="anonymous" />
        <link rel="preload" as="image" type="image/svg+xml" href="/brand/leornian-wordmark.svg" crossOrigin="anonymous" />
        <ThemeScript />
      </head>
      <body
        className="font-sans bg-[var(--background)] text-[var(--foreground)]"
        suppressHydrationWarning
      >
        <AppShellProvider>
          <SettingsReturnTracker />
          <WorkspaceNavigation />
          <MotionProvider>
            <I18nClientBridge><SettingsDrawerHost>{children}</SettingsDrawerHost></I18nClientBridge>
          </MotionProvider>
          <ToastViewport />
          <MaterialNoticeBridge />
        </AppShellProvider>
      </body>
    </html>
  );
}
