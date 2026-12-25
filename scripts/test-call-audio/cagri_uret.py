#!/usr/bin/env python3
"""CallLens dışı test kaydı üretici — edge-tts + ffmpeg (ücretsiz).

Kullanım:
  cd scripts/test-call-audio
  python3 -m venv .venv && source .venv/bin/activate
  pip install -r requirements.txt
  python cagri_uret.py              # 3 dosya
  python cagri_uret.py --only cagri_1_kargo

Çıktı: output/*.wav (8 kHz mono, telefon bandı filtresi — yükleme testi için uygun format).
"""

from __future__ import annotations

import argparse
import asyncio
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import edge_tts
from imageio_ffmpeg import get_ffmpeg_exe
from pydub import AudioSegment

from senaryolar import TUM_SENARYOLAR, Line

SES = {
    "temsilci": "tr-TR-EmelNeural",
    "musteri": "tr-TR-AhmetNeural",
}

REPLIK_ARASI_MS = 600
SCRIPT_DIR = Path(__file__).resolve().parent
DEFAULT_OUT = SCRIPT_DIR / "output"


def _ffmpeg_yolu() -> str:
    sistem = shutil.which("ffmpeg")
    if sistem:
        return sistem
    paket = get_ffmpeg_exe()
    if paket and Path(paket).is_file():
        return paket
    raise RuntimeError(
        "ffmpeg bulunamadı. Homebrew ile kurun (brew install ffmpeg) veya "
        "imageio-ffmpeg paketinin yüklü olduğundan emin olun."
    )


class CagriSesUretici:
    """İki konuşmacılı Türkçe diyalogdan WAV üretir; CallLens backend'ine bağlı değildir."""

    def __init__(
        self,
        *,
        replik_arasi_ms: int = REPLIK_ARASI_MS,
        temsilci_ses: str = SES["temsilci"],
        musteri_ses: str = SES["musteri"],
    ) -> None:
        self.replik_arasi_ms = replik_arasi_ms
        self.sesler = {"temsilci": temsilci_ses, "musteri": musteri_ses}

    @staticmethod
    def _mp3_wav_cevir(ffmpeg: str, kaynak: Path, hedef: Path) -> None:
        subprocess.run(
            [ffmpeg, "-y", "-loglevel", "error", "-i", str(kaynak), str(hedef)],
            check=True,
        )

    async def wav_uret(self, dosya_yolu: Path, diyalog: list[Line], *, ffmpeg: str) -> float:
        dosya_yolu = dosya_yolu.resolve()
        dosya_yolu.parent.mkdir(parents=True, exist_ok=True)

        birlesik = AudioSegment.empty()
        with tempfile.TemporaryDirectory(prefix="cagri_tts_") as tmp:
            tmp_path = Path(tmp)
            for i, (rol, metin) in enumerate(diyalog):
                parca_mp3 = tmp_path / f"replik_{i:03d}.mp3"
                communicate = edge_tts.Communicate(metin, self.sesler[rol])
                await communicate.save(str(parca_mp3))
                parca_wav = tmp_path / f"replik_{i:03d}.wav"
                self._mp3_wav_cevir(ffmpeg, parca_mp3, parca_wav)
                parca = AudioSegment.from_wav(parca_wav)
                birlesik += parca + AudioSegment.silent(duration=self.replik_arasi_ms)

            ham_wav = tmp_path / "ham.wav"
            birlesik.export(ham_wav, format="wav")

            subprocess.run(
                [
                    ffmpeg,
                    "-y",
                    "-loglevel",
                    "error",
                    "-i",
                    str(ham_wav),
                    "-ar",
                    "8000",
                    "-ac",
                    "1",
                    "-af",
                    "highpass=f=300,lowpass=f=3400",
                    str(dosya_yolu),
                ],
                check=True,
            )

        sure_sn = len(birlesik) / 1000.0
        return sure_sn

    async def tumunu_uret(
        self,
        senaryolar: dict[str, list[Line]],
        out_dir: Path,
        *,
        ffmpeg: str,
    ) -> list[tuple[str, Path, float]]:
        sonuclar: list[tuple[str, Path, float]] = []
        for ad, diyalog in senaryolar.items():
            hedef = out_dir / f"{ad}.wav"
            sure = await self.wav_uret(hedef, diyalog, ffmpeg=ffmpeg)
            sonuclar.append((ad, hedef, sure))
            print(f"  {ad}.wav — yaklaşık {sure / 60:.1f} dk konuşma+aralar ({sure:.0f} sn)")
        return sonuclar


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Türkçe test çağrı kaydı üret (edge-tts).")
    parser.add_argument(
        "--only",
        action="append",
        dest="only",
        metavar="ANAHTAR",
        help=f"Yalnızca seçilen senaryo(lar): {', '.join(TUM_SENARYOLAR)}",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=DEFAULT_OUT,
        help=f"Çıktı klasörü (varsayılan: {DEFAULT_OUT})",
    )
    return parser.parse_args()


async def _main() -> int:
    args = _parse_args()
    if args.only:
        bilinmeyen = set(args.only) - set(TUM_SENARYOLAR)
        if bilinmeyen:
            print("Bilinmeyen senaryo:", ", ".join(sorted(bilinmeyen)), file=sys.stderr)
            print("Geçerli anahtarlar:", ", ".join(TUM_SENARYOLAR), file=sys.stderr)
            return 2
        secilen = {k: TUM_SENARYOLAR[k] for k in args.only}
    else:
        secilen = TUM_SENARYOLAR

    ffmpeg = _ffmpeg_yolu()

    uretici = CagriSesUretici()
    print(f"{len(secilen)} kayıt üretiliyor → {args.out.resolve()}")
    await uretici.tumunu_uret(secilen, args.out, ffmpeg=ffmpeg)
    print("Tamam.")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(_main()))