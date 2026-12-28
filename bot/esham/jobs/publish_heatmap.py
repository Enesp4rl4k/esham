import tempfile
from datetime import datetime
from pathlib import Path

from ..config import get_logger, settings
from ..formatting import TR_TZ, to_tr
from ..market_text import heatmap_time_label
from ..publishing.social import SocialPublisher
from ..sources.heatmap import generate_heatmap

log = get_logger(__name__)

def run_heatmap(publish_social: bool = True, now: datetime | None = None) -> bool:
    """Isı haritasını oluşturur ve Twitter/X'te yayınlar."""
    log.info("=== BIST30 Isı Haritası (Heatmap) başlatılıyor ===")
    
    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tf:
        out_path = Path(tf.name)
        
    try:
        data = generate_heatmap(out_path)
        if data is None:
            log.warning("Isı haritası yok (veri ya da seans yok); hiçbir yerde yayınlanmadı.")
            return False

        if publish_social:
            # "Güncel" yalnız bütün veri koşu gününün seansına aitse denir; geç koşuda yalnız veri zamanı yazılır.
            today = to_tr(now or datetime.now(TR_TZ)).date()
            current = data.first is not None and to_tr(data.first).date() == today
            text = (
                f"🔥 {'Güncel ' if current else ''}BIST30 ısı haritası · {heatmap_time_label(data.first, data.last)}\n\n"
                "Para nereye akıyor? Kutucuk boyutu işlem hacmini, renkler ise önceki kapanışa göre değişimi "
                "gösteriyor.\n\n"
                "#Borsa #BIST100 #Hisse #Piyasa"
            )
            SocialPublisher().broadcast(text, image_path=out_path)
            
        log.info("=== Isı Haritası (Heatmap) başarıyla yayınlandı ===")
        return True
    finally:
        if out_path.exists():
            try:
                out_path.unlink()
            except OSError:
                pass
