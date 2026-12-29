# run_game.py
from os import environ
environ.setdefault("SDL_AUDIODRIVER", "directsound")
import pygame
from .settings import TITLE, SCREENWIDTH, SCREENHEIGHT
from .game import Game


def run():

    # initialize game window
    pygame.init()
    pygame.mixer.init()
    pygame.display.set_caption(TITLE)
    screen = pygame.display.set_mode((SCREENWIDTH, SCREENHEIGHT), flags=pygame.SCALED, vsync=1)
    game = Game(screen)
    game.show_start_screen()
    while game.running:
        game.new()
        game.run()
        game.show_go_screen()

    pygame.quit()

