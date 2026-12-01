"""Pacotes malformados (mesmo com hashes corretos) são recusados com PackageError, nunca com falha interna."""

import hashlib
import io
import json
import zipfile
from collections.abc import Callable
from typing import Any

import pytest

from gotcha.qtypes.package import PackageError, export_package, read_package
from gotcha.storage.db import Database
from gotcha.storage.library import Library
from tests import qfactory as f


@pytest.fixture(scope="module")
def good_package(tmp_path_factory: pytest.TempPathFactory) -> bytes:
    lib = Library(Database(tmp_path_factory.mktemp("pkg") / "p.db"))
    exam = lib.create_exam("E")
    lib.add_question(f.make("multiple_choice", exam_id=exam))
    return export_package(lib, exam)


def rebuild(package: bytes, edit: Callable[[str, bytes], bytes | None]) -> bytes:
    """Reescreve o pacote aplicando `edit` e recalcula o manifesto (passa na verificação de hash)."""
    with zipfile.ZipFile(io.BytesIO(package)) as z:
        files = {i.filename: z.read(i) for i in z.infolist() if i.filename != "manifest.json"}
        manifest: dict[str, Any] = json.loads(z.read("manifest.json"))
    new = {n: d for n, b in files.items() if (d := edit(n, b)) is not None}
    manifest["files"] = {n: hashlib.sha256(d).hexdigest() for n, d in new.items()}
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("manifest.json", json.dumps(manifest))
        for n, d in new.items():
            z.writestr(n, d)
    return out.getvalue()


MUTATIONS: dict[str, Callable[[str, bytes], bytes | None]] = {
    "indice de recursos nao e lista": lambda n, b: b'{"a": 1}' if n == "assets/index.json" else b,
    "entrada de recurso sem caminho": lambda n, b: b'[{"id": "x"}]' if n == "assets/index.json" else b,
    "exam.json com ordem invalida": lambda n, b: b'{"order": 5}' if n == "exam.json" else b,
    "exam.json nao e objeto": lambda n, b: b"[1]" if n == "exam.json" else b,
    "questao com json invalido": lambda n, b: b"{nao e json" if n.startswith("questions/") else b,
    "questao nao e objeto": lambda n, b: b"[]" if n.startswith("questions/") else b,
    "questao sem tipo": lambda n, b: b'{"number": 1}' if n.startswith("questions/") else b,
    "sem questoes": lambda n, b: None if n.startswith("questions/") else b,
    "indice ausente": lambda n, b: None if n == "assets/index.json" else b,
}


@pytest.mark.parametrize("name", MUTATIONS)
def test_malformed_content_is_a_package_error_or_a_clean_read(good_package: bytes, name: str) -> None:
    broken = rebuild(good_package, MUTATIONS[name])
    try:
        content = read_package(broken)
    except PackageError:
        return  # recusa limpa
    assert content is not None  # ou leitura válida (ex.: pacote sem questões)
