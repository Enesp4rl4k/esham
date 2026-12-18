import tempfile
from datetime import datetime
from pathlib import Path

from ..config import get_logger, settings
from ..formatting import TR_TZ
from ..publishing.social import SocialPublisher
from ..sources.heatmap import generate_heatmap

log = get_logger(__name__)

def run_heatmap(publish_social: bool = True) -> bool:
    """Isı haritasını oluşturur ve Twitter/X'te yayınlar."""
    log.info("=== BIST30 Isı Haritası (Heatmap) başlatılıyor ===")
    
    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tf:
        out_path = Path(tf.name)
        
    try:
        success = generate_heatmap(out_path)
        if not success:
            log.warning("Isı haritası üretilemedi, iptal.")
            return False

        if publish_social:
            text = (
                f"🔥 BIST30 Isı Haritası ({datetime.now(TR_TZ):%d.%m.%Y %H:%M} TSİ itibarıyla)\n\n"
                "Kutucuk boyutu işlem hacmini, renkler önceki kapanışa göre değişimi gösteriyor; "
                "kaynak verisi ~15 dk gecikmelidir, seans kapalıysa son işlem anıdır.\n\n"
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
