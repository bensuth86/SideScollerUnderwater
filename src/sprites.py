import pygame
import logging
from math import pi, sqrt, sin, cos
from random import choice, randrange, uniform
from itertools import chain

from .settings import TARGET_FPS
from .pickup_config import PICKUP_CATGRY
from .helpers import normalise, rect_to_vectors, sign, interval_trigger, vec_intersect, vec_rotate, clamp
from .visual_effects import SmokeParticle
from loggers import log_valid_grid, log_spiral_data

vec = pygame.Vector2  # 2D vector - x = vec.x  y = vec.y
logger = logging.getLogger(__name__)


class StaticSprite(pygame.sprite.Sprite):
    """Static, inanimate sprites includes props, platforms, pickups.  Parent class for all sprites. No update method
    Contains position, grid reference, and map-layer registration"""

    def __init__(self, game, x, y, w, h):
        super().__init__()
        self.game = game
        self.pos = vec(x, y)

        self.rect = pygame.Rect(x, y, w, h)
        self.rect.topleft = (self.pos.x, self.pos.y)
        self.hitrect = self.rect.copy()

        self.map_layer = self.__class__.map_layer
        self.draw_layer = 1  # draw_order
        self.priority = True  # used to deprioritize FX when FPS is low
        self.active = False  # active = True/ False - Borrow/ return to object Pool

    def get_map_tile(self):
        """ Return tile index position where sprite rect.center located"""
        tile_x = int(self.hitrect.centerx // self.game.map.tilesize)
        tile_y = int(self.hitrect.centery // self.game.map.tilesize)
        return tile_x, tile_y

    def get_gridref(self):
        """Return the grid reference (e.g., 'A1') where this sprite currently resides."""
        grid_x = int(self.hitrect.centerx // self.game.map.gridwidth)
        grid_y = int(self.hitrect.centery // self.game.map.gridheight)
        gridref = f"{self.game.map.x_coords[grid_x]}{self.game.map.y_coords[grid_y]}"
        log_valid_grid(gridref, self, self.game.map.grid_coords)
        return gridref

    def get_adjacent_grids(self):
        """ Return list of current and adjacent gridrefs e.g. if sprite in grid B1 this will return ['A0', 'A1', 'A2', 'B0', 'B1', 'B2', 'C0', 'C1', 'C2'] """

        grid_x = int(self.hitrect.centerx // self.game.map.gridwidth)
        grid_y = int(self.hitrect.centery // self.game.map.gridheight)

        x_min = max(grid_x - 1, 0)
        x_max = min(grid_x + 1, len(self.game.map.x_coords) - 1)
        y_min = max(grid_y - 1, 0)
        y_max = min(grid_y + 1, len(self.game.map.y_coords) - 1)

        self.adjacent_grids = [
            f"{self.game.map.x_coords[i]}{self.game.map.y_coords[j]}"
            for i in range(x_min, x_max + 1)
            for j in range(y_min, y_max + 1)
        ]

        # For logging
        for gridref in self.adjacent_grids:
            log_valid_grid(gridref, self, self.game.map.grid_coords)

    def add_to_map_layer(self):

        self.gridref = self.get_gridref()
        self.game.map.layers[self.map_layer][self.gridref].add(self)  # add sprite to new grid


class Platform(StaticSprite):
    """Wall sprite; player, mobs can't pass through.  Data read from TiledTile Layers within map tmx file.  Individual platform sprites
    have no image- only used for collision detection, anti-g"""

    map_layer = 'platforms'

    def __init__(self, game, x, y, w, h):
        """Generates a single platform tile."""
        super().__init__(game, x, y, w, h)
        self.rect_sides = rect_to_vectors(self.hitrect)  # store rect sides as list of position vectors for vector intersect
        self.add_to_map_layer()


class Pickup(StaticSprite):
    """Data read from Object Layers within map tmx file:  apply_pickup method calls lamda function corresponding to pickup cat"""

    map_layer = 'pickups'
    _layer = 1

    def __init__(self, game, x, y, w, h, image, pickup_cat):

        super().__init__(game, x, y, w, h)
        self.image = image
        self.pickup_cat = pickup_cat
        self.add_to_map_layer()
        pass

    def apply_pickup(self):

        effect_func = PICKUP_CATGRY.get(self.pickup_cat)
        logger.info(f"[INFO] Player picked up '{self.pickup_cat}'")

        if effect_func:
            effect_func(self.game.player)
            self.kill()  # Remove from all sprite groups
        else:
            logger.warning(f"[WARNING] Unknown pickup category: '{self.pickup_cat}'")

    def draw(self):

        self.game.screen.blit(self.image, self.game.camera.apply(self))


class Mobile_sprite(StaticSprite):
    """Mobile sprites are animated and/ or have velocity.  Data read from Object Layers within map tmx file.
    Self.pos is placed at rect.center rather than topleft for rotating sprites.  Update called each game loop"""
    damage_alpha = [i for i in range(0, 255, 55)]  # setup sequence of alpha channel (transparency) values to iterate through upon receiving damage

    # damage alpha chain from 0 to 255 in steps of 55

    def __init__(self, game, x, y):

        pygame.sprite.Sprite.__init__(self)
        self.game = game

        # Base image and reference (for rotation and flipping)
        refkey = self.__class__.refkey
        self.ref_image = game.images['mobile_sprites'][refkey][0]  # default sprite image
        self.image = self.ref_image.copy()
        self.rect = self.image.get_rect()
        self.rect.center = ((x + self.rect.width / 2), (y + self.rect.height / 2))

        # Position uses center for rotating sprites
        self.spawn_pos = vec(self.rect.centerx, self.rect.centery)  # set when sprite borrowed from object pool
        self.pos = vec(self.rect.centerx, self.rect.centery)  # updated each loop

        # Hitbox setup
        self.HRoffset = 0  # hitrect offset from sprite centre coords
        self.direction = vec(1, 0)  # direction of travel, facing
        self.radius = 0.75 * ((self.rect.width + self.rect.height) / 4)
        self.rect_rtn = 0  # rotation angle in degrees

        self.vel = vec(0, 0)
        self.transfer = False
        self.damaged = False
        self.active = False

        # Animation
        self.refresh_rate = 0.2  # seconds per frame
        # self.actionvar = "idle"
        self.default_reel = ("mobile_sprites", refkey)  # (dictionary, animation reel)
        self.current_reel = ("mobile_sprites", refkey)  # (dictionary, animation reel)
        self.new_reel = ("mobile_sprites", refkey)  # (dictionary, animation reel)
        self.timer = 0.0
        self.current_frame_index = 0
        self.setup_hitrect()

    def setup_hitrect(self):
        """ hitrect square centred about self.rect.center.  Default hitrect set to square that 'best fits' sprite image rect. Used for all game mechanics e.g. sprite collisions. """
        avg = 0.5 * (self.rect.width + self.rect.height)
        size = int((avg / 2) + 1) * 2  # round up to nearest even int
        self.hitrect = pygame.Rect(0, 0, size, size)
        self.hitrect.center = self.pos + (normalise(self.direction) * self.HRoffset)

    def activate(self, new_x, new_y):
        """ Called when sprite borrowed from object pool. """
        self.spawn_pos = vec(new_x, new_y)  # initial sprite position saved
        self.pos = vec(new_x, new_y)  # variable sprite position
        self.hitrect.center = self.pos + (normalise(self.direction) * self.HRoffset)
        self.active = True  # Setting to False triggers return to Object Pool
        self.add_to_map_layer()

    def apply_mesh_vector(self, mesh_type):
        """ Get mesh vector for current tile position, convert to velecity vector and apply"""
        tile_x, tile_y = self.get_map_tile()
        mesh_ele = self.game.mesh_arrays[mesh_type]['test'][tile_y][tile_x]  # return numpy elemwnt for current tile
        anti_g_vec = vec(mesh_ele[0], mesh_ele[1])
        self.vel += anti_g_vec / self.__class__.mass

    def crossed_grid_boundary(self):
        """ If sprite has moved to a new grid flag sprite for update in main game update"""
        new_ref = self.get_gridref()
        if new_ref != getattr(self, "gridref", None):
            self.transfer = True
            self.next_grid = new_ref
            log_valid_grid(new_ref, self, self.game.map.grid_coords)  # logging fnc
            return True
        return False

    def collide_sprites(self, test_rect, map_layer):
        """ Return list of collided sprites for current & adj grids within specified maplayer"""

        hits = []
        for grid_ref in self.adjacent_grids:
            for sprite in self.game.map.layers[map_layer][grid_ref]:
                if test_rect.colliderect(sprite.hitrect):
                    hits.append(sprite)

        return hits

    def continuous_collision_detection(self, axis, map_layer, test_rect, move_by):
        """
        Prevent fast sprites skipping through e.g. walls- by checking if sprites path intersetcs a wall, not just its end position
        Parameters:
            axis (int): 0 for X-axis, 1 for Y-axis
            map_layer (str): The layer to check collisions against.

        Returns:
            tuple or None: The clipped line segment if collision occurs, else None.
        """
        future_rect = test_rect.move(move_by[0], move_by[1])  # hitrect position after next update call
        for grid_ref in self.adjacent_grids:
            for sprite in self.game.map.layers[map_layer][grid_ref]:
                clipped = sprite.rect.clipline(test_rect.center, future_rect.center)
                if clipped:
                    entry = clipped[0][axis]
                    displacement = self.hitrect.center[axis] - entry
                    # Adjust position and hitrect to prevent tunneling
                    self.pos[axis] -= displacement
                    self.hitrect[axis] -= displacement

                    return clipped

    def discrete_collision_detection(self, axis, map_layer):
        """
        Resolve collisions between this sprite and platforms along a given axis.

        Returns:
            list: Collided platform sprites, or an empty list.
        """
        hits = self.collide_sprites(self.hitrect, map_layer)
        if hits:
            # ---return direction of travel +1 or -1 along axis:  left = -1, right = 1, up = -1, down = 1 --- #
            platform = hits[0]
            d = sign(platform.rect.center[axis] - self.hitrect.center[axis])

            # ---get overlap between test_rect and platform.rect along axis ---
            overlap = 0.5 * d * (self.hitrect.size[axis] + platform.rect.size[axis]) - (platform.rect.center[axis] - self.hitrect.center[axis])

            # ---adjust position, hitrect so no longer colliding along current axis --- #
            self.pos[axis] -= overlap  # reset position so no longer colliding
            self.hitrect[axis] -= overlap

            return hits

    def switch_reel(self, new_reel):
        """Updates the active animation state (e.g., from jumping to falling) when `new_reel` changes.

        :param new_reel: A tuple of `(category_key, animation_key)` used to look up the
            list of animation frames in the nested `self.game.images` dictionary.
        :type new_reel: tuple[str, str]
        """
        if self.current_reel != new_reel:
            self.current_reel = new_reel
            self.timer = 0  # set timer at start of animation.  Resets to zero when switching to other animation
            self.current_frame_index = 0  # first animation slide

    def rotate_about_centre(self, angle):
        """Rotates the reference sprite around its center in 5-degree increments.
        Update spriterect after sprite image rotated
        param; angle: Target rotation angle in degrees
        :return: A tuple containing the rotated surface and its re-centered rect- [pygame.Surface, pygame.Rect].
        """
        angle = (angle // 5) * 5  # round angle so rotates in increments of 5 degrees
        surf = pygame.transform.rotate(self.ref_image, angle)  # rotate image
        # offset = centre + (origin - centre).rotate(-angle)  # rotate image around a pivot point. e.g. centre of screen
        new_rect = surf.get_rect(center=self.pos)  # replace self.pos with offset if rotating about a pivot
        return surf, new_rect

    def transform_image(self):
        """Flip image about y axis if sprite is upside down, then rotate image about rect.center"""
        angle = vec(self.direction.x, self.direction.y).angle_to(vec(1, 0))  # angle sprite in direction of velocity

        if angle < - 90 or angle > 90:
            self.ref_image = pygame.transform.flip(self.ref_image, False, True)  # flip image

        self.image, self.rect = self.rotate_about_centre(angle)

    def animate(self, slides):
        """Update current animation frame """
        """Switches to next animation slide (image) depending on increment rate .
        :param slides: Ordered list of surfaces/images- list[pygame.Surface1, pygame.Surface2 ...].
        """

        self.current_frame_index = int((self.timer // self.refresh_rate) % len(slides))  # must be before self.timer updated for check_anim_end to work
        self.ref_image = slides[self.current_frame_index]  # get slide
        self.timer += self.game.dt  # increment timer
        # self.image.fill(RED)

    def check_anim_end(self):
        """ check if animation will end & return to 1st frame on next game loop"""
        animation_slides = self.game.images[self.current_reel[0]][self.current_reel[1]]
        if int((self.timer // self.refresh_rate) % len(animation_slides)) < self.current_frame_index:
            return True

    def damage_effect(self):
        """Applies a temporary red flash effect to the sprite when damaged.
        When `self.damaged` is True, this method steps through the `self.damage_alpha` iterator each frame to multiply
         the sprite's surface with a red tint at increasing alpha levels. Once the iterator is exhausted, it resets the
        damage state and reinitializes the alpha sequence for future hits.
        """
        if self.damaged:
            try:
                alpha = next(self.damage_alpha)
                self.image.fill((255, 0, 0, alpha), special_flags=pygame.BLEND_RGBA_MULT)
            except StopIteration:
                self.damaged = False
                self.damage_alpha = iter(range(0, 255, 55))  # reset for next hit

    def draw(self):
        """ Extract animation slides (list of images) where current reel is tuple of(category_key, animation_key
            Call animate method to switch slides incrementally
            Call transform image method which rotates. flips sprite image
            call damage_effect method
            Offset sprite image according to game camera position)
        """
        animation_slides = self.game.images[self.current_reel[0]][self.current_reel[1]]
        self.animate(animation_slides)
        self.transform_image()
        self.damage_effect()
        offset_x, offset_y = self.game.camera.apply(self)
        self.game.screen.blit(self.image, (int(offset_x), int(offset_y)))


class Missile(Mobile_sprite):
    """ Parent class for harpoons, torpedos ..."""
    _layer = 3

    def __init__(self, game, x, y):

        super().__init__(game, x, y)

        self.current_animation = self.game.images['mobile_sprites'][self.__class__.refkey]
        self.HRoffset = self.rect.width * self.__class__.HRoff_pct  # offset from rect.center so hitrect positioned at front of missile
        self.setup_hitrect()

    def setup_hitrect(self):
        """ Define a smaller rectangular hitbox positioned at the missile's front"""
        HRheight = self.rect.height * 0.75
        HRwidth = HRheight
        self.hitrect = pygame.Rect(self.rect.centerx, self.rect.centery, HRwidth, HRheight)
        self.hitrect.center = self.pos + (normalise(self.direction) * self.HRoffset)  # offset hitrect from centre

    def activate(self, x, y):
        """ On player.shoot() borrow missile sprite from pool, set position offset from player, direction and add to weapons map_layer"""
        self.active = True
        self.direction = self.game.player.aim_direction

        # set position such that hitrect located at player_rect center
        self.spawn_pos = vec(x, y)
        self.pos = vec(x, y)
        self.hitrect.center = self.pos
        self.pos = self.pos - (self.HRoffset * normalise(self.direction))

        # self.rect_rtn = player.rect_rtn
        self.add_to_map_layer()
        self.get_adjacent_grids()

        # ---- Collision test on activation ---------------------------------------
        move_by = self.direction * self.game.map.tilesize

        clipped = False
        # test both CCD passes; clipped if any is True
        if self.continuous_collision_detection(0, 'platforms', self.hitrect, move_by):
            clipped = True

        if self.continuous_collision_detection(1, 'platforms', self.hitrect, move_by):
            clipped = True

        # ---- If safe, push missile out + start flight -----------------------------
        if not clipped:
            self.pos += 2 * self.game.map.tilesize * self.direction
            self.vel = self.direction * self.__class__.runspeed


class Harpoon(Missile):
    map_layer = 'weapons'
    refkey = 'harpoon'
    runspeed = 40
    HRoff_pct = 0.3  # offset from rect.center (as % of rect.width) - so hitrect positioned at front of missile

    def __init__(self, game, x, y):
        super().__init__(game, x, y)

    def handle_platform_collision(self, axis, ):

        if self.continuous_collision_detection(axis, 'platforms', self.hitrect, self.vel):
            self.vel = vec(0, 0)
            self.add(self.game.hold_sprites)
            self.remove(self.game.map.layers[self.map_layer][self.gridref])
            return True

    def collide_enemy(self):

        hits = self.collide_sprites(self.hitrect, 'enemies')
        if hits:
            hits[0].take_damage(10)
            self.remove(self.game.map.layers[self.map_layer][self.gridref])
            # self.game.objectpools[self.refkey].rtrn_object(self)
            self.active = False
            choice(self.game.ambient_sounds['mob_hit']).play()

    def collide_mines(self):

        hits = self.collide_sprites(self.hitrect, 'obstacles')  # mine collision 'kill' sprite -return to object pool
        if hits:
            if hits[0].refkey == 'mine':
                # self.game.objectpools[self.refkey].rtrn_object(self)
                self.active = False

    def update(self):

        self.get_adjacent_grids()

        # collisions
        self.collide_enemy()
        self.collide_mines()


class Torpedo(Missile):
    map_layer = 'weapons'
    refkey = 'torpedo'
    runspeed = 20
    HRoff_pct = 0.2  # offset from rect.center (as % of rect.width) - so hitrect positioned at front of missile

    def __init__(self, game, x, y):

        super().__init__(game, x, y)
        self.affect_rad = 4 * game.map.tilesize  # radius for area of affect.  Countdown timer activated if player within affect_rad
        self.damage_constant = (0.5 * self.affect_rad) ** 3 / 2  # constant for damage to sprites within affect_rad inversely proportional to distance squared
        self.refresh_rate = 0.1  # rate animation changes slide (0.5 - changes twice per second)

        # Smoke trail control
        self.smoke_timer = 0
        self.smoke_interval = 100  # milliseconds between smoke puffs

    def handle_platform_collision(self, axis):
        """Explode on impact with platforms."""

        if self.continuous_collision_detection(axis, 'platforms', self.hitrect, self.vel):
            self.vel = vec(0, -2)  # explosion rises
            self.explode()

            # self.add(self.game.hold_sprites)
            # self.remove(self.game.map.layers[self.map_layer][self.gridref])
            return True

    def collide_enemy(self):
        """Direct hit instantly destroys target."""
        # TODO Replace direction collision with proximity to mob triggering explosion
        hits = self.collide_sprites(self.hitrect, "enemies")
        if hits:
            target = hits[0]
            target.vel += self.vel * 3 / 16  # transfer momentum to enemy
            target.hitpoints = 0
            self.vel *= 0.5
            return True

    def collide_mine(self):
        """Trigger mine explosions on contact."""
        for hit in self.collide_sprites(self.hitrect, "obstacles"):
            if hit.refkey == "mine":
                hit.countdown = 0
                hit.armed = True
                hit.vel = self.vel * 0.0625  # transfer momentum to the mine
                self.vel *= 0.25
                return True

    def inflict_damage(self, layer_key, v_const):
        """Apply explosion force and damage to nearby sprites"""
        for ref in self.adjacent_grids:
            for sprite in self.game.map.layers[layer_key][ref]:
                # TODO Fix sprite going through walls due to explosion
                # TODO set max vel for sprite as affect of explosion
                displacement = vec(sprite.hitrect.center) - vec(self.hitrect.center)
                damage = self.damage_constant / displacement.length() ** 2  # TODO Fix: float division by zero
                sprite.vel = normalise(displacement) * (v_const / displacement.length())  # explosion veloctity in opposite direction to displacement.  Speed proportional to 1/ distance
                sprite.vel += self.direction * -5  # Add velocity constant to increase minimum explosion affect
                sprite.take_damage(damage)

    def explode(self):
        """On explosion, call inflict_damage method on nearby sprites, trigger explosion animation and sound"""
        self.inflict_damage('players', 800)  # inflict damage on sprites within radius
        self.inflict_damage('enemies', 1300)

        # update animation reel to explosion animation
        self.new_reel = ("effects", "explosion")
        self.switch_reel(self.new_reel)  # change self.actionvar to new action
        choice(self.game.ambient_sounds['torpedo_explode']).play()
        self.add(self.game.hold_sprites)
        self.remove(self.game.map.layers['weapons'][self.gridref])

    def update(self):

        self.get_adjacent_grids()

        if any([self.collide_mine(), self.collide_enemy()]):
            self.explode()


class Mine(Mobile_sprite):
    _layer = 3
    map_layer = 'obstacles'
    refkey = 'mine'

    """ damage_constant formula is fixed- DO NOT ALTER.  Only dependent on affect_rad"""

    def __init__(self, game, x, y):

        super().__init__(game, x, y)

        self.affect_rad = 9 * game.map.tilesize  # radius for area of affect.  Countdown timer activated if player within affect_rad
        self.damage_constant = (0.5 * self.affect_rad) ** 3 / 2  # constant for damage to sprites within affect_rad inversely proportional to distance squared

        self.armed = False
        self.countdown = 3  # countdown timer seconds

        self.current_animation = self.game.images['mobile_sprites'][self.refkey]
        self.refresh_rate = 0.1  # rate animation changes slide (0.5 - changes twice per second)

        self.setup_hitrect()

    def setup_hitrect(self):
        """Configure hitbox centered on the mine sprite."""
        size = int(self.rect.height * 0.6)
        self.hitrect = pygame.Rect(0, 0, size, size)
        self.hitrect.center = self.pos

    def handle_platform_collision(self, axis):

        hits = self.collide_sprites(self.hitrect, 'platforms')
        if hits:
            self.explode()

    def trigger(self, delay=3.0):
        """Activate the mine with a countdown timer."""
        if not self.armed:
            self.armed = True
            self.countdown = delay

    def explode(self):
        """Detonate mine — inflict area damage, chain react other mines, and play effects."""
        self.inflict_damage("players", 0)
        self.inflict_damage("enemies", 3000)
        self.chain_react_mines()

        # Remove from map, move to hold group, trigger explosion animation
        self.remove(self.game.map.layers[self.map_layer][self.gridref])
        self.add(self.game.hold_sprites)
        self.new_reel = ("effects", "explosion")
        self.switch_reel(self.new_reel)

        choice(self.game.ambient_sounds["mine_explode"]).play()

    def inflict_damage(self, layer_key, velocity_constant):
        """Apply explosion damage to sprites within radius in the specified map layer."""
        for ref in self.adjacent_grids:
            for sprite in self.game.map.layers[layer_key][ref]:
                displacement = vec(sprite.hitrect.center) - vec(self.hitrect.center)
                distance = displacement.length() or 1  # prevent div by zero

                damage = self.damage_constant / (distance ** 2)
                sprite.vel = normalise(displacement) * (velocity_constant / distance)
                sprite.take_damage(damage)

    def chain_react_mines(self):
        """Trigger nearby mines to begin countdown based on distance."""
        for ref in self.adjacent_grids:
            for sprite in self.game.map.layers[self.map_layer][ref]:
                if sprite is not self and getattr(sprite, "refkey", None) == "mine":
                    displacement = vec(sprite.hitrect.center) - vec(self.hitrect.center)
                    distance_tiles = displacement.length() / self.game.map.tilesize
                    sprite.armed = False  # override if mine is already armed
                    sprite.trigger(delay=0.02 * distance_tiles)  # countdown proportional to gap between mines

    def update(self):
        """Update mine state — activate, countdown, and explode."""
        self.get_adjacent_grids()

        if self.armed:
            self.countdown -= self.game.dt
            if self.countdown <= 0:
                self.explode()


class Player(Mobile_sprite):
    _layer = 2
    map_layer = 'players'
    refkey = 'player_idle'

    runspeed = 8
    hitpoints = 100
    stamina = 100
    rate_of_fire = 0.4  # rate at which player shoots (seconds)
    weapons = ['harpoon', 'torpedo']

    def __init__(self, game, x, y):

        super().__init__(game, x, y)
        self.add_to_map_layer()

        # Core attributes
        self.score = 0
        self.hitpoints = Player.hitpoints
        self.stamina = Player.stamina

        # Control system
        self.control_scheme = {"axial": self.axial_movement,
                               "rotational": self.rotational_movement}
        self.current_scheme = "axial"

        # Weapon system
        self.aim_direction = vec(self.direction.x, self.direction.y)
        self.current_weapon = "harpoon"
        self.weaponstate = {"harpoon": True, "torpedo": True, "plasmagun": False}  # Toggle weapons inventory
        self.ammo = {"harpoon": 200, "torpedo": 500, "plasmagun": 50}
        self.last_shot = 0

        # Animation
        self.actionvar = "player_idle"
        self.new_reel = ("mobile_sprites", "player_idle")
        self.current_animation = game.images['mobile_sprites'][self.actionvar]
        self.refresh_rate = 0.15  # rate animation changes slide (0.5 - changes twice per second)

        # State
        self.active = True
        self.dead = False
        self.damaged = False

    def clamp_hitpoints(self):

        self.hitpoints = clamp(self.hitpoints, 0, Player.hitpoints)
        self.stamina = clamp(self.stamina, 0, Player.stamina)

    def toggle_controls(self):
        """Toggle between movement control modes."""
        # TODO lock mouse controls for rotational movement
        modes = list(self.control_scheme.keys())
        next_mode = (modes.index(self.current_scheme) + 1) % len(modes)
        self.current_scheme = modes[next_mode]
        logger.info(f"[INFO] Control scheme switched to '{self.current_scheme}'")

    def get_mouse_rotation(self):  #
        """ Handle mouse movement with sensitivity and inversion: sensitivity range set betweeen 0.1 - 2 for current setup"""
        mouse = self.game.controls["mouse"]["settings"]
        sensitivity = mouse.get("sensitivity", 2.0)
        invert_y = mouse.get("invert_y", False)

        pygame.mouse.set_visible(False)
        dx, dy = pygame.mouse.get_rel()  # get the amount of mouse movement (x, y)
        scrollH = clamp(dx / 10 * sensitivity, -15, 15)
        if invert_y:
            dy = -dy
        return scrollH, dy  # return horizontal mouse movement

    def axial_movement(self, keys):

        """Movement in 8 directions controlled with keys only"""
        """8-directional movement (WASD style)."""
        move = self.game.controls["keyboard"]["movement"]
        dash_key = self.game.controls["keyboard"]["actions"]["dash"]

        unit_vel = vec(0, 0)
        vertical = [keys[move["forward"]], keys[move["backward"]]]
        horizontal = [keys[move["left"]], keys[move["right"]]]

        self.new_reel = ("mobile_sprites", "player_idle")
        if sum(vertical) == 1:
            unit_vel += vertical[0] * vec(0, -1)  # up
            unit_vel += vertical[1] * vec(0, 1)  # down
            self.new_reel = ("mobile_sprites", "player_swimming")

        if sum(horizontal) == 1:
            unit_vel += horizontal[0] * vec(-1, 0)  # left
            unit_vel += horizontal[1] * vec(1, 0)  # right
            self.new_reel = ("mobile_sprites", "player_swimming")

        self.vel = normalise(unit_vel) * Player.runspeed
        self.direction = normalise(unit_vel) if unit_vel else self.direction

        if keys[dash_key]:
            self.dash()
        else:
            self.increment_stamina(1)

    def rotational_movement(self, keys):

        """Mouse-aimed movement with rotation."""
        move = self.game.controls["keyboard"]["movement"]
        dash_key = self.game.controls["keyboard"]["actions"]["dash"]
        runspeed = 0
        self.vel = vec(0, 0)
        # TODO: Option to invert mouse y axis
        self.new_reel = ("mobile_sprites", "player_swimming")

        scrollH, _ = self.get_mouse_rotation()
        self.direction = self.direction.rotate(scrollH)

        if keys[move["left"]]:
            runspeed = 0.5 * Player.runspeed
            self.vel += vec(self.direction.y, -self.direction.x)

        elif keys[move["right"]]:
            runspeed = 0.5 * Player.runspeed
            self.vel += vec(-self.direction.y, self.direction.x)

        if keys[move["forward"]]:
            runspeed = Player.runspeed
            self.vel += self.direction

        elif keys[move["backward"]]:
            runspeed = 0.5 * Player.runspeed
            self.vel += -self.direction

        if self.vel:
            self.vel = normalise(self.vel) * runspeed
            self.new_reel = ("mobile_sprites", "player_swimming")
        else:
            self.new_reel = ("mobile_sprites", "player_idle")

        if keys[dash_key]:
            self.dash()
        else:
            self.increment_stamina(1)

    def dash(self):

        if self.stamina > 0:
            self.vel *= 1.5
            # self.stamina -= interval_trigger(self.game.elapsed_time, 0.2, self.game.dt) * 5
            self.increment_stamina(-5)
            self.new_reel = ("mobile_sprites", "player_rush")

    def increment_stamina(self, factor=-1):
        """Recover stamina at fixed rate."""
        self.stamina += interval_trigger(self.game.elapsed_time, 0.2, self.game.dt) * factor

    def handle_platform_collision(self, axis):

        self.discrete_collision_detection(axis, 'platforms')

    def choose_weapon_numpad(self, index):

        index = max(0, min(index, len(self.weapons)))

        weaponkey = self.weapons[index - 1]
        if self.weaponstate[weaponkey]:  # if player carrying selected weapon key
            self.current_weapon = weaponkey

    def choose_weapon_mousewheel(self, event):

        current_index = self.weapons.index(self.current_weapon)
        if event.button == 4:
            current_index -= 1
        elif event.button == 5:
            current_index += 1

        current_index %= len(self.weapons)  # loop weaponslist
        weaponkey = self.weapons[current_index]
        if self.weaponstate[weaponkey]:  # if player carrying selected weapon
            self.current_weapon = weaponkey

    def aim_weapon(self):

        scrollH, _ = self.get_mouse_rotation()
        self.aim_direction = self.aim_direction.rotate(scrollH)
        self.direction = self.aim_direction.copy()
        return self.aim_direction

    def shoot(self, keys):
        shoot_key = self.game.controls["keyboard"]["actions"]["shoot"]
        if pygame.mouse.get_pressed()[0] or keys[shoot_key]:
            if self.game.elapsed_time - self.last_shot > Player.rate_of_fire:
                self.last_shot = self.game.elapsed_time * 1

                if self.ammo[self.current_weapon] > 0:
                    #  TODO: vary missile velocity marginally
                    self.game.objectpools[self.current_weapon].borrow_object(self.pos.x, self.pos.y)
                    # missile.activate(self)

                    self.ammo[self.current_weapon] -= 1
                    choice(self.game.ambient_sounds[self.current_weapon]).play()
                else:
                    choice(self.game.ambient_sounds['gun_reload']).play()

    def collide_enemy(self):

        hits = self.collide_sprites(self.hitrect, 'enemies')
        for hit in hits:
            self.hitpoints -= interval_trigger(self.game.elapsed_time, 0.2, self.game.dt) * hit.mob_damage  # hitpoints deducted every 0.2 seconds

    def collide_mine(self):

        for ref in self.adjacent_grids:

            for sprite in self.game.map.layers['obstacles'][ref]:
                if sprite.refkey == 'mine':
                    displacement = vec(sprite.pos) - vec(self.pos)
                    if displacement.length() < sprite.affect_rad:
                        sprite.trigger()  # player within affect_rad activates mine countdown timer

    def collide_pick_up(self):
        # TODO Object pool for pickups
        hits = self.collide_sprites(self.hitrect, 'pickups')
        if hits:
            hits[0].apply_pickup()

    def take_damage(self, points_lost):

        self.hitpoints -= points_lost
        if points_lost > 20:
            self.damaged = True
            self.damage_alpha = chain(self.__class__.damage_alpha * 8)  # cycle through colour gradients twice

    def death(self):

        if self.hitpoints == 0:
            self.dead = True

    def update(self):

        self.get_adjacent_grids()  # return list of current and adjacent gridrefs

        # Player controls
        keys = pygame.key.get_pressed()

        if not self.damaged:
            self.control_scheme.get(self.current_scheme)(keys)  # movement control scheme
            self.aim_weapon()
            self.shoot(keys)

        else:
            self.new_reel = ("mobile_sprites", "player_hurt")
            if self.continuous_collision_detection(0, 'platforms', self.hitrect, self.vel):
                self.vel.x = 0
            # if no collision detected for hitrect check collision for sprite rect where player is adjacent to the wall
            if self.continuous_collision_detection(1, 'platforms', self.hitrect, self.vel):
                self.vel.y = 0

        # check sprite collisions
        self.collide_pick_up()
        self.collide_mine()
        self.collide_enemy()

        self.clamp_hitpoints()
        self.death()

        self.switch_reel(self.new_reel)  # change self.actionvar to new action
        # self.current_animation = self.game.mobile_sprite_images[self.actionvar]
        # print(self.pos)


class Enemy(Mobile_sprite):
    _layer = 2
    num_of_mobs = 0
    mob_damage = 2  # deducted from player health (damage inflicted)
    antiGrav = 0.4  # constant of accn which repels mobs away from each other within avoid_rad
    hitpoints = 10
    deathanimation = 'enemydeath'

    # Enemy States
    PASSIVE = 0
    AGGRESSIVE = 1

    def __init__(self, game, x, y):

        super().__init__(game, x, y)
        self.spawn_pos = vec(x, y)

        # self.current_animation = game.images['mobile_sprites'][self.refkey]
        self.refresh_rate = 0.2  # rate animation changes slide (0.5 - changes twice per second)

        self.interval = randrange(1000, 2000) / 1000  # set interval for each mob instance between 1-2 seconds; find new target (on_patrol), increase/ decrease target buffer for less predictable mob movement

        # initialise target position and target_vector
        self.target_buffer = 2 * self.game.map.tilesize  # buffer zone which Mobs target rather than a single point
        self.target = vec(self.pos.x, self.pos.y)
        self.target_vec = self.pos - self.target

        # Set modes
        self.modes = {
            "passive": True,
            "chase_sprite": False,
            "attack": False
        }

        # # Control variables
        # self.chasing_sprite = False  # mob is currently chasing other sprite

        Enemy.num_of_mobs += 1

    def avoid_mobs(self):
        """ Prevent clumping by applying repulsion force between enemies"""
        for ref in self.adjacent_grids:
            for mob in self.game.map.layers['enemies'][ref]:  # loop through mobs in current grid
                if mob != self:  # exclude self
                    displacement = mob.pos - self.pos
                    anti_g = -displacement * (Enemy.antiGrav * 4 / displacement.length()) ** 2
                    self.vel += anti_g

    def handle_platform_collision(self, axis):
        """Simple elastic bounce response for wall collisions"""
        hits = super().discrete_collision_detection(axis, 'platforms')
        if hits:
            self.vel[axis] *= -1 / 2  # bounce off walls

    def get_random_target(self):
        """ Choose a random target within territory radius- territory_rad measured from mob starting position"""
        step = self.territory_rad / 4
        targetx = randrange(int(self.spawn_pos.x - self.territory_rad), int(self.spawn_pos.x + self.territory_rad), step)
        targety = randrange(int(self.spawn_pos.y - 0.5 * self.territory_rad, ), int(self.spawn_pos.y + 0.5 * self.territory_rad), step)

        # Limit target to within map extents
        targetx = clamp(targetx, self.game.map.gridwidth, self.game.map.width - self.game.map.gridwidth)
        targety = clamp(targety, self.game.map.gridheight, self.game.map.height - self.game.map.gridheight)

        target = vec(targetx, targety)
        return target

    def path_intersects_platform(self, target):
        """ Check if platform is between current position and target vect"""
        # TODO if target behind platform set new target to be in direction of current vel
        for ref in self.adjacent_grids:
            for ptf in self.game.map.layers['platforms'][ref]:
                for side in ptf.rect_sides:
                    if vec_intersect(self.pos, target, side[0], side[1]):
                        return True
        return False

    def on_patrol(self):
        """ Swim towards random points (targets) on screen when not chasing player, other mobs etc"""
        # get new random target if interval triggered or mob has reached its current target
        switch_target = (
            self.target_vec.length_squared() < self.hitrect.width ** 2
            or interval_trigger(self.timer, self.interval, self.game.dt)
        )

        if switch_target:
            target = self.get_random_target()
            return target
        else:
            return self.target  # return target from previous iteration

    def set_sprite_target(self, target_sprite):
        """ Select between chasing target_sprite(player) if line of site is clear, or moving between random points within mob territory"""

        if (target_sprite.pos - self.pos).length_squared() < self.target_player_rad ** 2:  # if within chase player radius
            if self.path_intersects_platform(target_sprite.pos):  # if line of sight to player blocked by platform
                self.spawn_pos = vec(self.pos.x, self.pos.y)  # set new start position
                self.set_mode(self.modes, "passive")
            else:  # if line of sight clear
                self.set_mode(self.modes, "chase_sprite")
        else:
            # if chasing sprite on previous iteration
            if self.modes["chase_sprite"]:
                self.spawn_pos = vec(self.pos.x, self.pos.y)  # set new start position
            self.set_mode(self.modes, "passive")

        # if chasing sprite
        if self.modes["chase_sprite"]:
            target = target_sprite.pos
        # if passive mode
        elif self.modes["passive"]:
            target = self.on_patrol()

        return target

    def get_target_vector(self):
        """Update target vector."""

        new_target_vec = self.target - self.pos
        self.target_vec = new_target_vec or self.target_vec  # if new_target_vec is zero return previous target_vec

    def take_damage(self, points_lost):

        self.hitpoints -= points_lost
        self.damaged = True  # for damage effect visualisation
        self.damage_alpha = chain(self.__class__.damage_alpha * 2)  # cycle through colour gradients twice

    def death(self):
        """Mob moved to hold_sprites group, then back to mob pool"""

        if self.hitpoints <= 0:
            choice(self.game.ambient_sounds['mob_death']).play()
            self.direction = vec(1, 0)
            self.new_reel = ("effects", self.__class__.deathanimation)
            self.remove(self.game.map.layers['enemies'][self.gridref])
            self.add(self.game.hold_sprites)

    def set_mode(self, modes: dict, active_mode: str) -> dict:
        """ Set active_mode True and other modes to False"""
        for mode in modes:
            modes[mode] = (mode == active_mode)
        return modes

    def update(self):
        """All mob sprites updated in Enemy Parent Class"""
        self.get_adjacent_grids()

        # --- --- #
        target_sprite = self.game.player
        target = self.set_sprite_target(target_sprite)

        self.target = target  # commit target (point vector)

        self.get_target_vector()  # get resultant target vector from mob to player
        self.chase_target()  # Each enemy child class has unique chase_target method
        self.apply_mesh_vector('anti_g')  # add anti_g velocity components to current self.vel
        # self.avoid_mobs()
        self.death()
        self.switch_reel(self.new_reel)  # change self.actionvar to new action


class Daddyfish(Enemy):
    map_layer = 'enemies'
    refkey = 'daddyfish'
    hitpoints = 100
    max_speed = 6
    mass = 10

    deathanimation = 'enemydeath4x4'

    def __init__(self, game, x, y):

        super().__init__(game, x, y)

        self.accn = 0.3  # acceleration
        self.vel = vec(1, 0)
        self.territory_rad = 5 * self.game.map.gridwidth

        # Passive swimming

        # Chase player
        self.target_player_rad = 1.5 * self.game.map.gridwidth  # if greater than 2x gridwidth path_intersect_platform will not detect platforms in line of site

    def setup_hitrect(self):

        scale = 0.8

        size = (self.rect.width * scale,
                self.rect.height * scale)

        self.hitrect = pygame.Rect((0, 0), size)
        self.hitrect.center = self.pos + (normalise(self.direction) * self.HRoffset)

    def chase_target(self):
        """Get acceleration vector directed to target.  Drag coefficient minimises velocity to Daddyfish.maxspeed"""

        if self.modes["passive"]:
            self.max_speed = self.__class__.max_speed
        elif self.modes["chase_sprite"]:
            self.max_speed = self.__class__.max_speed * 2

        drag = self.accn / self.__class__.max_speed  # increases with vel until maxspeed reached
        acc_vec = normalise(self.target_vec) * self.accn
        if self.apply_target_buffer():
            self.vel += acc_vec - drag * self.vel

        self.direction = normalise(self.vel)

    def apply_target_buffer(self):
        """ Return True if mob outside target buffer"""
        if self.target_vec.length_squared() > self.target_buffer ** 2:
            return True


class Dartfish(Enemy):
    map_layer = 'enemies'
    refkey = 'dartfish'

    hitpoints = 10
    mass = 20

    initial_vel = vec(4, 0)
    min_speed = 4
    max_speed = 12

    # Spiral trajectory parameters- follows log spiral path

    dtheta = pi / 60  # angle increment subtended every iteration
    # For vector rotate fnc
    dtheta_sin = sin(dtheta)
    dtheta_cosine = cos(dtheta)

    Q = 1.02  # geometric progression; Q>1 spiral outwards (exponential), Q<1 spiral inwards (logarithmic): outward by default- set between {1.01 -1.05

    def __init__(self, game, x, y):

        super().__init__(game, x, y)
        self.hitpoints = Dartfish.hitpoints
        self.vel = Dartfish.initial_vel
        self.maxspeed = self.__class__.max_speed
        self.territory_rad = 2 * self.game.map.gridwidth
        self.rot_direction = 1  # sprite will spiral clockwise by default: -1 = anticlockwise

        # Chase player if within given rad
        self.target_player_rad = 1.5 * game.map.gridwidth

        # For log_runtime_data
        self._last_spiral_log_time = 0.0

    def get_rot_direction(self):
        """ Choose turning direction- anticlockwise (-1), clockwise (1)
         based on current velocity vs target vector.  Mob will turn towards target
         then close in on the target buffer following a triangular wave pattern
         within buffer diamter"""

        unit_target_vec = normalise(self.target_vec)
        unit_vel = normalise(self.vel)
        mag_t = sqrt(self.target_vec.length() ** 2 + self.target_buffer ** 2)  # return magnitude for vector_sum of target_vec and perpendicular target radius vec
        cross_sign = unit_target_vec.cross(unit_vel * mag_t)  # cross product of unit target vector and scaled current vel

        if cross_sign > self.target_buffer:  # if greater than target_buffer radius, turn anticlockwise
            # print('Anticlockwise')
            return -1
        if cross_sign < -self.target_buffer:  # if less than -ve target_buffer radius, turn clockwise
            # print('Clockwise')
            return 1
        return self.rot_direction  # if cross_sign == 0 stick to current rotation direction

    def change_trajectory(self):
        """Switch between outward (accelerating) spiral if angle between self.vel & self.targetvec < 60deg,
         / inward (decelerating) spiral if angle > 150deg"""
        dotprod = self.vel.dot(self.target_vec)  # dot product between self.vel and target vec

        dot_bound_lower = 0.5 * self.vel.length() * self.target_vec.length()  # dot product equal to 1/2 |v||T| at 60deg
        dot_bound_upper = -0.5 * self.vel.length() * self.target_vec.length()  # dot product equal to √3/2 |v||T| at 150deg
        # print(self.target_vec.length())
        if dotprod > dot_bound_lower:  # outward spiral
            # print(get_angle(self.vel, self.target_vec))
            self.Q = self.__class__.Q
            self.dtheta = self.__class__.dtheta

        elif dotprod < dot_bound_upper:  # inward spiral
            # print(get_angle(self.vel, self.target_vec))
            self.Q = (1 * self.__class__.Q) ** -1  # increase geo_prog and invert for a tighter inward spiral turn
            # self.dtheta = self.__class__.dtheta * 2 / 3  # decrease dtheta for a tighter turn
            self.dtheta = self.__class__.dtheta

    def get_spiral_param(self):
        """ Adjust class parameters with varying FPS so trajectories account for time-steps """
        actual_fps = clamp(self.game.fps, 20, 120)  # get actual fps limited to 20 FPS minimum, 120 FPS max
        # self.dtheta = self.dtheta * TARGET_FPS / actual_fps
        self.Q = self.Q * TARGET_FPS / actual_fps
        # self.spiral_b = log(self.Qrot) / (2 * pi)
        # self.geo_prog = e ** (self.spiral_b * self.dtheta)

    def spiral_turn(self):
        """ Time- step independent spiral steering: rot_direction determines clockwise or anticlockwise turn"""

        # find new velocity vector from velocity on previous iteration

        new_vel = vec_rotate(self.vel, self.__class__.dtheta_sin, self.__class__.dtheta_cosine, self.rot_direction)  # rotate current velocity vector
        new_vel *= self.Q  # resize by geo_progression
        self.vel = new_vel  # update velocity

        # clamp speed
        speed = self.vel.length()
        if speed > self.max_speed:
            self.vel *= self.max_speed / speed
        elif speed < self.min_speed:
            self.vel *= self.min_speed / speed

        # For log_runtime_data
        # log_spiral_data(
        #     self,
        #     self.dtheta,
        #     self.Q,
        #     self.vel.length()
        # )

    def chase_target(self):
        """ High level steps to close in on target following spiral trajectory """

        self.rot_direction = self.get_rot_direction()
        self.change_trajectory()
        # self.get_spiral_param()
        self.spiral_turn()
        self.direction = normalise(self.vel)


class Spinefish(Dartfish):
    # TODO: Modified chase target function or inheret from Daddyfish class
    map_layer = 'enemies'
    refkey = 'spinefish'
    hitpoints = 20
    vel = vec(4, 0)  # initial velocity
    min_speed = 4
    max_speed = 8

    def __init__(self, game, x, y):
        super().__init__(game, x, y)

        self.vel = Spinefish.vel
        self.hitpoints = 20


class HumanMob(Enemy):

    _layer = 2  # draw order
    map_layer = 'enemies'
    refkey = 'humanmob'

    runspeed = 4
    hitpoints = 5

    mass = 20

    def __init__(self, game, x, y):

        super().__init__(game, x, y)
        self.accn = 0.3  # acceleration
        self.vel = vec(0, 0)
        self.territory_rad = 5 * self.game.map.gridwidth
        self.target_player_rad = 0.05 * self.game.map.gridwidth
        self.travel_direction = 1  # switch between -1, 1 to move in opposite direction

    def handle_platform_collision(self, axis):

        self.discrete_collision_detection(axis, 'platforms')

    def on_patrol(self):

        switch_target = (
            (self.target - self.pos).length_squared() < self.hitrect.width ** 2)

        if switch_target:
            self.travel_direction *= -1

        targetx = self.spawn_pos.x  # patrol along y - axis
        targety = self.spawn_pos.y + (self.travel_direction * 0.2 * self.territory_rad)
        # Limit target to within map extents
        targetx = clamp(targetx, self.game.map.gridwidth, self.game.map.width - self.game.map.gridwidth)
        targety = clamp(targety, self.game.map.gridheight, self.game.map.height - self.game.map.gridheight)
        target = vec(targetx, targety)

        return target

    def chase_target(self):
        # self.new_reel = ("mobile_sprites", "humanmob_swimming")
        self.vel = self.runspeed * self.target_vec.normalize()
        self.direction = normalise(self.vel)

    def aim_weapon(self):
        self.new_reel = ("mobile_sprites", "human_mob")

    def shoot(self):
        pass