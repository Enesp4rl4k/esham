import { SITE_URL } from "@/lib/config";
import type { Metadata } from "next";
import Link from "next/link";
import { Inter, Outfit } from "next/font/google";
import "./globals.css";
import { CATEGORIES, type CategorySlug } from "@/lib/content";
import { MobileMenu } from "@/components/MobileMenu";
import { DesktopNav } from "@/components/DesktopNav";
import { SearchCommandPalette } from "@/components/SearchCommandPalette";
import { loadUniverse } from "@/lib/stocks";
import { jsonLdScript } from "@/lib/json-ld";
import { ThemeToggle } from "@/components/ThemeToggle";
import { WatchlistDrawer } from "@/components/WatchlistDrawer";
import { FOOTER_TAGLINE, HOME_TITLE, SOCIAL_TITLE, promiseDescription } from "@/lib/site-copy";

const inter = Inter({
  variable: "--font-inter",
  subsets: ["latin", "latin-ext"],
  display: "swap",
});

const outfit = Outfit({
  variable: "--font-outfit",
  subsets: ["latin", "latin-ext"],
  display: "swap",
});

const CF_ANALYTICS_TOKEN = process.env.NEXT_PUBLIC_CF_ANALYTICS_TOKEN;
const GSC_VERIFICATION = process.env.NEXT_PUBLIC_GSC_VERIFICATION;

export function generateMetadata(): Metadata {
  const description = promiseDescription(loadUniverse()?.count);
  return {
    metadataBase: new URL(`${SITE_URL}`),
    ...(GSC_VERIFICATION ? { verification: { google: GSC_VERIFICATION } } : {}),
    title: {
      default: HOME_TITLE,
      template: "%s | Esham",
    },
    description,
    keywords: [
      "BIST hisseleri",
      "Borsa İstanbul",
      "hisse oranları",
      "F/K",
      "PD/DD",
      "KAP bildirimleri",
      "TEFAS fonları",
      "temettü takvimi",
      "pay geri alımları",
    ],
    authors: [{ name: "Esham", url: `${SITE_URL}` }],
    creator: "Esham",
    publisher: "Esham",
    formatDetection: {
      email: false,
      address: false,
      telephone: false,
    },
    // Kanonik adres burada TANIMLANMAZ: her sayfa kendi adresini bildirir (ana sayfa dahil).
    // Kök düzende sabit "/" bırakmak, kendi kanoniği olmayan her sayfayı ana sayfanın kopyası gösterir.
    alternates: {
      types: { "application/rss+xml": "/feed.xml" },
    },
    openGraph: {
      title: SOCIAL_TITLE,
      description,
      siteName: "Esham",
      locale: "tr_TR",
      type: "website",
      images: [
        {
          url: "/cards/default-bist.png",
          width: 1200,
          height: 630,
          alt: "Esham — Her hisseyi rakamlarla anla",
        },
      ],
    },
    twitter: {
      card: "summary_large_image",
      title: SOCIAL_TITLE,
      description,
      images: ["/cards/default-bist.png"],
      creator: "@eshamcomtr",
    },
    robots: {
      index: true,
      follow: true,
      googleBot: {
        index: true,
        follow: true,
        "max-video-preview": -1,
        "max-image-preview": "large",
        "max-snippet": -1,
      },
    },
    category: "finance",
  };
}

const navItems: { href: string; label: string }[] = [
  { href: "/", label: "Ana Sayfa" },
  { href: "/tarim-emtia", label: "Tarımsal Emtia & TÜRİB" },
  ...(Object.keys(CATEGORIES) as CategorySlug[]).map((slug) => ({
    href: `/kategori/${slug}`,
    label: CATEGORIES[slug].label,
  })),
  { href: "/halka-arz-takvimi", label: "Halka Arz Takvimi" },
  { href: "/arsiv", label: "Arşiv" },
];

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html
      lang="tr"
      className={`${inter.variable} ${outfit.variable} antialiased`}
      suppressHydrationWarning
    >
      <head>
        <script
          dangerouslySetInnerHTML={{
            __html: `try{var t=localStorage.getItem("esham-theme");if(t!=="light"&&t!=="dark")t=matchMedia("(prefers-color-scheme: light)").matches?"light":"dark";document.documentElement.dataset.theme=t}catch(e){document.documentElement.dataset.theme="dark"}`,
          }}
        />
        <script
          type="application/ld+json"
          dangerouslySetInnerHTML={{
            __html: jsonLdScript({
              "@context": "https://schema.org",
              "@graph": [
                {
                  "@type": "Organization",
                  "@id": `${SITE_URL}/#organization`,
                  "name": "Esham",
                  "url": `${SITE_URL}`,
                  "logo": {
                    "@type": "ImageObject",
                    "url": `${SITE_URL}/cards/default-bist.png`,
                    "width": 1200,
                    "height": 630
                  },
                  "description": promiseDescription(loadUniverse()?.count)
                },
                {
                  "@type": "WebSite",
                  "@id": `${SITE_URL}/#website`,
                  "url": `${SITE_URL}`,
                  "name": "Esham",
                  "publisher": { "@id": `${SITE_URL}/#organization` },
                  "potentialAction": {
                    "@type": "SearchAction",
                    "target": `${SITE_URL}/arama?q={search_term_string}`,
                    "query-input": "required name=search_term_string"
                  }
                }
              ]
            }),
          }}
        />
      </head>
      <body
        className="min-h-screen flex flex-col font-sans"
        style={{ background: "var(--background)", color: "var(--text-primary)" }}
      >
        <a
          href="#icerik"
          className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-[200] focus:px-3 focus:py-2 focus:rounded-lg focus:bg-zinc-900 focus:text-white focus:border focus:border-amber-500"
        >
          Ana içeriğe geç
        </a>
        {/* ── Header ──────────────────────────────────────────── */}
        <header
          className="sticky top-0 z-50 w-full backdrop-blur-md"
          style={{ borderBottom: "1px solid var(--border)", background: "var(--header-bg)" }}
        >
          <div className="container mx-auto px-6 h-14 flex items-center justify-between">
            {/* Wordmark */}
            <div className="flex items-center shrink-0 mr-4">
              <Link
                href="/"
                className="font-display font-bold text-lg tracking-tight flex items-center"
                style={{ color: "var(--text-primary)" }}
              >
                <span style={{ color: "var(--accent)" }}>Es</span>ham
              </Link>
            </div>

            <DesktopNav />

            <div className="flex items-center gap-2">
              <SearchCommandPalette stocks={loadUniverse()?.stocks.map((s) => ({ ticker: s.ticker, name: s.name, sector: s.sector })) ?? []} />
              <WatchlistDrawer />
              <ThemeToggle />
              <MobileMenu />
            </div>
          </div>
        </header>

        {CF_ANALYTICS_TOKEN ? (
          <script
            defer
            src="https://static.cloudflareinsights.com/beacon.min.js"
            data-cf-beacon={JSON.stringify({ token: CF_ANALYTICS_TOKEN })}
          />
        ) : null}

        {/* ── Main ─────────────────────────────────────────────── */}
        <main id="icerik" className="flex-1 w-full">{children}</main>

        {/* ── Footer ───────────────────────────────────────────── */}
        <footer
          className="mt-24"
          style={{ borderTop: "1px solid var(--border)" }}
        >
          {/* Kategori linkleri */}
          <div
            className="border-b py-8"
            style={{ borderColor: "var(--border)" }}
          >
            <div className="container mx-auto px-6">
              <div className="flex flex-wrap gap-x-8 gap-y-3">
                <span
                  className="text-xs font-bold tracking-[0.15em] uppercase self-center mr-2"
                  style={{ color: "var(--text-muted)" }}
                >
                  Piyasalar & Veri
                </span>
                <Link
                  href="/tarim-emtia"
                  className="text-sm font-semibold transition-opacity hover:opacity-70"
                  style={{ color: "var(--accent)" }}
                >
                  Tarımsal Emtia (TÜRİB)
                </Link>
                {(Object.keys(CATEGORIES) as CategorySlug[]).map((slug) => (
                  <Link
                    key={slug}
                    href={`/kategori/${slug}`}
                    className="text-sm transition-opacity hover:opacity-70"
                    style={{ color: "var(--text-secondary)" }}
                  >
                    {CATEGORIES[slug].label}
                  </Link>
                ))}
                <Link
                  href="/halka-arz-takvimi"
                  className="text-sm transition-opacity hover:opacity-70"
                  style={{ color: "var(--text-secondary)" }}
                >
                  Halka Arz Takvimi
                </Link>
                <Link
                  href="/arsiv"
                  className="text-sm transition-opacity hover:opacity-70"
                  style={{ color: "var(--text-secondary)" }}
                >
                  Arşiv
                </Link>
                <Link
                  href="/yontem"
                  className="text-sm transition-opacity hover:opacity-70"
                  style={{ color: "var(--text-secondary)" }}
                >
                  Yöntem ve Kaynaklar
                </Link>
                <Link
                  href="/gizlilik"
                  className="text-sm transition-opacity hover:opacity-70"
                  style={{ color: "var(--text-secondary)" }}
                >
                  Gizlilik ve KVKK
                </Link>
                <Link
                  href="/kullanim-sartlari"
                  className="text-sm transition-opacity hover:opacity-70"
                  style={{ color: "var(--text-secondary)" }}
                >
                  Kullanım Şartları
                </Link>
                <Link
                  href="/iletisim"
                  className="text-sm transition-opacity hover:opacity-70"
                  style={{ color: "var(--text-secondary)" }}
                >
                  İletişim
                </Link>
              </div>
            </div>
          </div>

          {/* Alt satır */}
          <div className="py-6">
            <div className="container mx-auto px-6 flex flex-col sm:flex-row items-center justify-between gap-3">
              <p className="text-xs" style={{ color: "var(--text-muted)" }}>
                © {new Date().getFullYear()}{" "}
                <span style={{ color: "var(--accent)" }} className="font-semibold">Esham</span>.
                {" "}Buradaki içerikler yatırım tavsiyesi değildir.
              </p>
              <p className="text-xs max-w-md text-center sm:text-left" style={{ color: "var(--text-muted)" }}>{FOOTER_TAGLINE}</p>

              <div className="flex items-center gap-6">
                <Link
                  href="/feed.xml"
                  className="text-xs transition-opacity hover:opacity-70"
                  style={{ color: "var(--text-muted)" }}
                >
                  RSS
                </Link>
                <Link
                  href="/sitemap.xml"
                  className="text-xs transition-opacity hover:opacity-70"
                  style={{ color: "var(--text-muted)" }}
                >
                  Sitemap
                </Link>
              </div>
            </div>
          </div>
        </footer>
      </body>
    </html>
  );
}
