import "./globals.css";

export const metadata = {
  title: "Tread // Market Terminal",
  description: "Crypto market terminal powered by ClickHouse data.",
};

export default function RootLayout({ children }) {
  return (
    <html lang="th">
      <body>{children}</body>
    </html>
  );
}
