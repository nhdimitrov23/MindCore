import "./globals.css";

export const metadata = {
  title: "LiberHack",
  description: "LiberHack development foundation",
};

export default function RootLayout({ children }) {
  return (
    <html lang="en">
      <body className="bg-stone-100 font-sans text-stone-950">{children}</body>
    </html>
  );
}
