import { IBM_Plex_Sans } from "next/font/google";

import "./globals.css";

const ibmPlexSans = IBM_Plex_Sans({
  subsets: ["cyrillic", "latin"],
  variable: "--font-ibm-plex-sans",
  display: "swap",
});

export const metadata = {
  title: "Dead Air",
  description: "Проверка на връзката с API на Dead Air.",
};

export default function RootLayout({ children }) {
  return (
    <html lang="bg" className={ibmPlexSans.variable}>
      <body className="font-sans antialiased">{children}</body>
    </html>
  );
}
