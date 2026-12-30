"""Model bir parçayı çeviremeyip özgün dilde bıraktıysa arayüz bunu söyler.

translate_book bu koşuda kitap klasörüne özgün dilde kalan parçaların
kaydını yazar (``yerel_kurtarma.OZGUN_KALAN_RAPORU_ADI``). Arayüzün koşucusu
yalnız BU koşuda yazılmış kaydı okur; sonuç ekranı gerçek sayıyla bir uyarı
satırı ve dosyanın yerini gösterir. Kayıt yoksa, eskiyse, okunamıyorsa ya da
kalan parça yoksa uyarı gösterilmez (sayı uydurulmaz).
"""
from __future__ import annotations

import json
import time

from latex_pipeline.yerel_kurtarma import OZGUN_KALAN_RAPORU_ADI

# Arayüz testi altyapısı (yalnız test yardımcıları içe aktarılır).
from tests.test_fix_U_20260929 import (  # noqa: F401
    EN_TEXT, _epub, _finished, _fresh, _pdf, _run_app, _slot, _stale, _texts, env,
)


def _rapor(*kismi: bool) -> str:
    parcalar = [{"neden": "kaynak dilde kaldı", "kismi": k,
                 "kaynak": f"Synthetic sentence number {i} stays here."}
                for i, k in enumerate(kismi)]
    return json.dumps({"toplam": len(parcalar), "nedenler": {}, "parcalar": parcalar,
                       "kurtarilan": {}, "tespit": {}}, ensure_ascii=False)


class TestKosucuSayisi:
    def test_yalniz_bu_kosunun_kaydi_sayilir(self, tmp_path):
        from ui import runner
        out = tmp_path / "kitap"
        out.mkdir()
        path = out / OZGUN_KALAN_RAPORU_ADI
        path.write_text(_rapor(False, True, False), encoding="utf-8")
        now = time.time()
        assert runner.kept_source_counts(out, now - 60) == (3, 1)
        _stale(path)
        assert runner.kept_source_counts(out, now - 60) == (0, 0)     # önceki koşunun
        path.write_text("bozuk", encoding="utf-8")
        assert runner.kept_source_counts(out, now - 60) == (0, 0)     # sayı uydurulmaz
        path.unlink()
        assert runner.kept_source_counts(out, now - 60) == (0, 0)

    def test_sonradan_cevrilen_parca_sayilmaz(self, tmp_path):
        from ui import runner
        out = tmp_path / "kitap"
        (out / "source").mkdir(parents=True)
        kalan = "The pressure in the synthetic chamber remains constant during the whole test."
        onarilan = "The second synthetic paragraph was translated by a later repair step."
        parcalar = [{"neden": "kaynak dilde kaldı", "kismi": False, "kaynak": kalan},
                    {"neden": "kaynak dilde kaldı", "kismi": False, "kaynak": onarilan},
                    {"neden": "yer tutucu kaybı", "kismi": True, "kaynak": onarilan},
                    {"neden": "kaynak dilde kaldı", "kismi": False, "kaynak": "Short note."}]
        (out / OZGUN_KALAN_RAPORU_ADI).write_text(
            json.dumps({"parcalar": parcalar}, ensure_ascii=False), encoding="utf-8")
        now = time.time()
        assert runner.kept_source_counts(out, now - 60) == (4, 1)     # gövde yok: kayıt aynen
        body = out / "source" / "translated_body.tex"
        body.write_text("Birinci paragraf çevrildi.\n\n" + kalan.replace(" remains", "\nremains")
                        + "\n\nİkinci paragraf sonradan çevrildi.\n", encoding="utf-8")
        assert runner.kept_source_counts(out, now - 60) == (3, 1)     # kısa ve kısmi parça durur
        _stale(body)
        assert runner.kept_source_counts(out, now - 60) == (4, 1)     # eski gövde kanıt değil

    def test_model_outputs_alani(self, tmp_path, monkeypatch):
        from ui import runner
        monkeypatch.setattr(runner, "PROJECT_ROOT", tmp_path)
        book = tmp_path / "Sentetik.epub"
        book.write_bytes(b"x")
        out = runner.tex_files(book, None).output_dir
        out.mkdir(parents=True)
        (out / OZGUN_KALAN_RAPORU_ADI).write_text(_rapor(False, False), encoding="utf-8")
        fields = runner.model_outputs(book, None, time.time() - 60)
        assert fields["ozgun_kalan"] == 2
        assert fields["ozgun_kalan_kismi"] == 0


class TestSonucEkrani:
    def _model_run(self, env, code: int):
        from ui import runner
        book = _epub(env.tmp, EN_TEXT * 40, "Model Kitap.epub")
        slug = runner.book_slug(book)
        out = env.root / "output" / slug
        _pdf(out / "compiled", f"{slug}_TR.pdf")
        env.store["_job"] = _slot(book, _finished("translate", code))
        return out

    def test_bu_kosunun_kaydi_uyari_verir(self, env):
        from ui import branding
        out = self._model_run(env, 0)
        _fresh(out / OZGUN_KALAN_RAPORU_ADI, _rapor(False))
        texts = _texts(_run_app())
        assert texts["success"][0].startswith("PDF hazır")
        beklenen = branding.KEPT_SOURCE_MESSAGE.format(count=1)
        assert beklenen in texts["warning"], texts["warning"]
        assert "1 parça çevrilemedi ve özgün dilde kaldı" in beklenen
        assert str(out / OZGUN_KALAN_RAPORU_ADI) in texts["caption"]

    def test_kismi_parcalar_ayrica_soylenir(self, env):
        from ui import branding
        out = self._model_run(env, 0)
        _fresh(out / OZGUN_KALAN_RAPORU_ADI, _rapor(False, True, True))
        warnings = _texts(_run_app())["warning"]
        beklenen = branding.KEPT_SOURCE_PARTIAL_MESSAGE.format(count=3, partial=2)
        assert beklenen in warnings, warnings

    def test_bos_eski_ya_da_bozuk_kayit_uyari_vermez(self, env):
        out = self._model_run(env, 0)
        path = _fresh(out / OZGUN_KALAN_RAPORU_ADI, _rapor())
        assert not any("özgün dilde kaldı" in w for w in _texts(_run_app())["warning"])
        path.write_text(_rapor(False), encoding="utf-8")
        _stale(path)
        assert not any("özgün dilde kaldı" in w for w in _texts(_run_app())["warning"])
        path.write_text("{bozuk", encoding="utf-8")
        assert not any("özgün dilde kaldı" in w for w in _texts(_run_app())["warning"])
