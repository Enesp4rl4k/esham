import type { Checklist as ChecklistData } from "@/lib/stock-page";

/** "Finansal sağlamlık kontrol listesi": her madde ✓/✗/– simgesi + yazılı durum (renk tek sinyal değil). */
export function ChecklistView({ data }: { data: ChecklistData }) {
  return (
    <>
      <p className="score">
        <b>{data.passed} / {data.measured}</b> ölçülebilen madde sağlandı
        {data.unmeasured > 0 && <span className="mt-note"> · {data.unmeasured} madde ölçülemedi veya uygulanamaz</span>}
      </p>
      <ul className="chk">
        {data.items.map((c) => (
          <li key={c.title} className={c.ok === null ? "na" : c.ok ? "ok" : "no"}>
            <span className="ico" aria-hidden="true">{c.ok === null ? "–" : c.ok ? "✓" : "✗"}</span>
            <div>
              <b>{c.title}</b>
              <small>{c.label === "uygulanamaz" ? c.detail : c.detail}</small>
            </div>
            <em>{c.label}</em>
          </li>
        ))}
      </ul>
    </>
  );
}
