from pygame import sprite, Vector2 as vec
from loggers import log_sprite_groups
import logging

logger = logging.getLogger(__name__)


class ObjectPool(sprite.Group):
    """A reusable object pool for mobile sprite management (e.g., missiles, enemies, map obstacles)."""

    refill_threshold = 3  # Number of objects below which we attempt refill

    def __init__(self, game, sprite_class, refill_threshold=3, max_size=None):
        """
        Create an object pool.

        :param game: The main game object with access to sprite groups and layers.
        :param sprite_class: The class of sprite to instantiate and manage.
        :param refill_threshold: The minimum size before triggering refill.
        :param max_size: Optional cap on total pool size (including active + held).
        """

        super().__init__()
        self.game = game
        self.sprite_class = sprite_class
        self.refill_threshold = refill_threshold
        self.max_size = max_size

        # self.map_layer = sprite_class.map_layer
        self.refkey = sprite_class.refkey

    def populate(self, count):

        for i in range(count):
            self.add_new_sprite(i)

    def add_new_sprite(self, i):
        """Create and add a new sprite to the pool."""
        if self.max_size is None or len(self) < self.max_size:
            sprite = self.sprite_class(self.game, 0, 0)
            sprite.ID = f"'{self.sprite_class.refkey}'#{i+1}"
            self.add(sprite)

    def borrow_object(self, x, y):
        """
        Borrow an object from the pool.
        Repositions and activates the object on the map.
        """
        self.refill_if_needed()

        # Borrow one obj from pool
        # TODO Setup sprite method, activate, for mobs
        sprite_obj = self.sprites()[-1]  # 'pop' from sprite group
        sprite_obj.activate(x, y)
        self.remove(sprite_obj)  # remove from pool
        # logger.info(f"[pool {sprite_obj} borrowed from {self} pool")

    def rtrn_object(self, sprite_obj):
        """ Return a used object to pool and reset its state """
        sprite_obj.switch_reel(sprite_obj.default_reel)  # Reset sprite animation to default

        self.add(sprite_obj)
        # remove from active layers
        self.game.map.layers[sprite_obj.map_layer][sprite_obj.gridref].remove(sprite_obj)
        self.game.hold_sprites.remove(sprite_obj)

        # --- Debug ---
        log_sprite_groups(sprite_obj, self)

        # logger.info(f"[pool {sprite_obj} returned to {self.refkey} pool")

    def refill_if_needed(self):
        """ If pool is empty or close too create new sprite_objects last resort"""
        if len(self) < self.refill_threshold:
            high_ID = max([(''.join(x for x in sprite.ID if x.isdigit()))for sprite in self.sprites()])  # return max sprite ID
            self.add_new_sprite(int(high_ID) + 1)
            logger.info(f"{self} pool beloew threshold. Additional {self.sprite_class} instance ")

    def current_size(self):
        """Return the number of available objects in the pool."""
        return len(self)

    def clear_pool(self):
        """Completely empty the pool."""
        self.empty()
