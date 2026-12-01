import type { Metadata, Viewport } from "next";
import "./globals.css";
import { AuthProvider } from "@/components/AuthProvider";
import { FuelProvider } from "@/components/FuelProvider";
import { AppHeader } from "@/components/layout/AppHeader";
import { BottomNav } from "@/components/layout/BottomNav";
import { AddStationFab } from "@/components/layout/AddStationFab";

export const metadata: Metadata = {
  title: "Addis Fuel Tracker",
  description: "Live crowd-sourced benzine and nafta availability in Addis Ababa.",
  manifest: "/manifest.json",
};

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  themeColor: "#0F2C59",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body className="bg-[#FAF8FF] text-[#131B2E] font-sans antialiased min-h-screen flex flex-col">
        <AuthProvider>
          <FuelProvider>
            <AppHeader />
            <main className="flex-1 flex flex-col w-full max-w-2xl mx-auto pt-[118px] pb-24">
              {children}
            </main>
            <AddStationFab />
            <BottomNav />
          </FuelProvider>
        </AuthProvider>
      </body>
    </html>
  );
}
