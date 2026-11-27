import "./globals.css";

export const metadata = {
  title: "Fine Print — The People’s Firewall",
  description: "Compare an advertised promise with the terms of the offer.",
};

export default function RootLayout({ children }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
