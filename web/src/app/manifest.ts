import type { MetadataRoute } from "next";
import { HOME_TITLE, promiseDescription } from "@/lib/site-copy";
import { loadUniverse } from "@/lib/stocks";

export const dynamic = "force-static";

export default function manifest(): MetadataRoute.Manifest {
  return {
    name: HOME_TITLE,
    short_name: "Esham",
    description: promiseDescription(loadUniverse()?.count),
    start_url: "/",
    display: "standalone",
    background_color: "#0a0a0a",
    theme_color: "#f59e0b",
    icons: [
      {
        src: "/favicon.ico",
        sizes: "any",
        type: "image/x-icon",
      },
    ],
  };
}
