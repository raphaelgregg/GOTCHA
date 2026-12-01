"""Arquivos enviados são não confiáveis: a análise de imagens e de pacotes roda no subprocesso."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from gotcha.api.app import create_app
from gotcha.qtypes.assets import analyze as real_analyze  # referência obtida antes de qualquer bloqueio
from tests import imgs
from tests import qfactory as f
from tests.html_fixture import card, page


@pytest.fixture()
def isolated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    app = create_app(tmp_path / "data", sandbox=True)
    # Se o processo principal tentar analisar o arquivo, o teste falha: só o subprocesso pode fazer isso.
    import gotcha.qtypes.assets as assets_module
    import gotcha.storage.library as library_module

    def forbidden(*_: object, **__: object) -> None:
        raise AssertionError("análise de arquivo não confiável no processo principal")

    monkeypatch.setattr(library_module, "analyze", forbidden)
    monkeypatch.setattr(assets_module, "analyze", forbidden, raising=True)
    return TestClient(app, base_url="http://127.0.0.1:8765", headers={"X-GOTCHA": "1"})


def test_asset_upload_is_analyzed_in_the_subprocess(isolated: TestClient) -> None:
    r = isolated.post("/api/assets", files={"file": ("a.png", imgs.png(30, 10))})
    assert r.status_code == 200 and (r.json()["width"], r.json()["height"]) == (30, 10)


def test_invalid_upload_is_refused_cleanly(isolated: TestClient) -> None:
    r = isolated.post("/api/assets", files={"file": ("x.png", b"nao e imagem")})
    assert r.status_code == 400 and "Tipo de recurso" in r.json()["detail"]


def test_package_import_is_read_in_the_subprocess(isolated: TestClient, tmp_path: Path) -> None:
    from gotcha.qtypes.package import export_package
    from gotcha.storage.db import Database
    from gotcha.storage.library import Library

    src = Library(Database(tmp_path / "src.db"))
    png = imgs.png()
    sha = src.put_asset(png, info=real_analyze(png))
    exam = src.create_exam("Origem")
    src.add_question(f.make("hot_area", exam_id=exam, image={"type": "image", "asset": sha, "alt": "x"}))
    package = export_package(src, exam)

    r = isolated.post("/api/import", files=[("files", ("p.gotcha", package))]).json()["results"][0]
    assert r["ok"] and r["format"] == "gotcha" and r["count"] == 1


def test_tampered_package_error_is_readable(isolated: TestClient) -> None:
    import io
    import json
    import zipfile

    buf = io.BytesIO()
    manifest = {"format": "gotcha", "format_version": 1, "files": {"questions/x.json": "0" * 64}}
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("manifest.json", json.dumps(manifest))
        z.writestr("questions/x.json", "{}")
    files = [("files", ("p.gotcha", buf.getvalue()))]
    r = isolated.post("/api/import", files=files).json()["results"][0]
    assert not r["ok"] and r["error"].startswith("Falha de integridade")


def test_html_zip_images_are_analyzed_in_the_subprocess(isolated: TestClient) -> None:
    import io
    import zipfile

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("p.html", page(card(1, stem="Arraste", answer_img="r.png")))
        z.writestr("r.png", imgs.png())
    r = isolated.post("/api/import", files=[("files", ("p.zip", buf.getvalue()))]).json()["results"][0]
    assert r["ok"]
    batch = isolated.get(f"/api/batches/{r['batch_id']}").json()
    assert batch["questions"][0]["images"][0]["sha"]
