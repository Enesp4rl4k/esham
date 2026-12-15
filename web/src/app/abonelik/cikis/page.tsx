import type { Metadata } from "next";
import { SITE_URL } from "@/lib/config";
import { UnsubscribeClient } from "./client";

export const metadata: Metadata = {
  title: "Bülten Aboneliğinden Çıkış",
  description:
    "Esham günlük bülten aboneliğinizi sonlandırın. İmzalı çıkış bağlantısı güvenli şekilde işleme alınır.",
  alternates: { canonical: `${SITE_URL}/abonelik/cikis` },
  robots: { index: false },
};

export default function UnsubscribePage() {
  return <UnsubscribeClient />;
}
