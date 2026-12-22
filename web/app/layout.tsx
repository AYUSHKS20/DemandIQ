import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "DemandIQ | Demand forecasting and inventory intelligence",
  description: "Retail demand analytics built on the M5 Walmart dataset.",
};

// Runs before first paint so the saved or system theme never flashes.
const themeScript = `try{var t=localStorage.getItem("theme")}catch(e){}
document.documentElement.dataset.theme=t==="dark"||t==="light"?t:matchMedia("(prefers-color-scheme: dark)").matches?"dark":"light"`;

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: themeScript }} />
      </head>
      <body>{children}</body>
    </html>
  );
}
