"""セーブの保存先(バックエンド)。中身は save.py が作る JSON 文字列(stage と equipment の2項目)だけ。

- FileStorage        : デスクトップ / ネイティブアプリ内ファイル(アトミック書き込み)
- LocalStorage       : ブラウザ(Pygbag/WASM)の window.localStorage
- MemoryStorage      : テスト用
auto_storage() が実行環境を見て自動選択する。localStorage が使えなければファイルにフォールバック。
"""
from __future__ import annotations
import os
import sys
from pathlib import Path

SAVE_KEY = "command_rpg_save_v1"
META_KEY = "command_rpg_meta_v1"   # ランをまたいで残るデータ(コイン)。タイトルへ戻ってもリセットしない


class MemoryStorage:
    def __init__(self, key: str = SAVE_KEY, data: dict | None = None):
        self.key = key
        self.data: dict[str, str] = {} if data is None else data   # 同じ dict を共有すれば別キーで同居できる

    def read(self) -> str | None:
        return self.data.get(self.key)

    def write(self, text: str) -> None:
        self.data[self.key] = text


class FileStorage:
    def __init__(self, path: Path):
        self.path = Path(path)

    def read(self) -> str | None:
        try:
            return self.path.read_text(encoding="utf-8")
        except (FileNotFoundError, OSError):
            return None

    def write(self, text: str) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, self.path)       # 途中で落ちてもセーブが壊れない


class LocalStorage:
    """window.localStorage(getItem/setItem を持つオブジェクト)をラップ。"""
    def __init__(self, local_storage, key: str = SAVE_KEY):
        self.ls, self.key = local_storage, key

    def read(self) -> str | None:
        v = self.ls.getItem(self.key)
        return None if v is None or str(v) in ("null", "undefined") else str(v)

    def write(self, text: str) -> None:
        self.ls.setItem(self.key, text)


def browser_local_storage():
    """Pygbag(emscripten)上なら platform.window.localStorage を返す。それ以外は None。"""
    if sys.platform != "emscripten":
        return None
    try:
        import platform as _pf             # Pygbag では platform.window が JS の window
        return _pf.window.localStorage
    except Exception:
        return None


def auto_storage(file_path: Path, key: str = SAVE_KEY):
    ls = browser_local_storage()
    if ls is not None:
        try:
            ls.getItem(key)                 # プライベートモード等で使えない場合は例外
            return LocalStorage(ls, key)
        except Exception:
            pass
    return FileStorage(file_path)


def meta_storage_for(save_storage, save_path: Path | None, default_file: Path):
    """コイン用の保存先。セーブと同じ種類のバックエンドで別キー/別ファイル。
    ブラウザ=localStorage(META_KEY) / デスクトップ=セーブの隣の meta.json / テスト(Memory)=同じdictの別キー。"""
    if isinstance(save_storage, MemoryStorage):
        return MemoryStorage(META_KEY, save_storage.data)
    if isinstance(save_storage, LocalStorage):
        return LocalStorage(save_storage.ls, META_KEY)
    if isinstance(save_storage, FileStorage):
        return FileStorage(save_storage.path.with_name("meta.json"))
    if save_path is not None:
        return FileStorage(Path(save_path).with_name("meta.json"))
    return auto_storage(default_file, META_KEY)
