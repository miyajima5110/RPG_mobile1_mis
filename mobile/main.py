"""Pygbag のエントリポイント(スマホのブラウザで動く WebAssembly 版)。
ローカル確認: python mobile/main.py (pygameウィンドウ。タッチ専用なのでタッチ対応端末/エミュレーションで操作)"""
import asyncio
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if not (HERE / "game").exists():                 # リポジトリから直接実行する場合
    sys.path.insert(0, str(HERE.parent))
import pygame

pygame.init()
screen = pygame.display.set_mode((540, 960))     # 9:16。ブラウザでは画面に合わせて拡縮される
pygame.display.set_caption("TOON TWEAK")
from app import MobileGame


async def main():
    game = MobileGame()
    clock = pygame.time.Clock()
    while True:
        dt = min(clock.tick(60) / 1000.0, 0.1)
        for e in pygame.event.get():
            if e.type == pygame.QUIT:
                return
            game.handle(e)
        game.update(dt)
        game.draw(screen)
        pygame.display.flip()
        await asyncio.sleep(0)                   # Pygbag(ブラウザ)には必須


asyncio.run(main())
