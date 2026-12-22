"""
Mesh generation utilities for Anti-G fields based on TMX tile maps.

This module:
    • Loads TMX tile data
    • Builds an initial velocity mesh from tile layers
    • Applies a Jacobi relaxation method to propagate velocity through empty tiles
    • Computes unit direction vectors
    • Exports and visualises the final mesh

Author: <The Hand>
"""

import pytmx
import numpy as np
import copy
from pytmx import TiledTileLayer
from pathlib import Path
from math import sqrt as sqrt
from tiled_mesh.heat_map import visualise_mesh


def load_map():
    """Hardcoded loader for a test TMX file."""
    maps_path = Path(
        r"C:\Users\ben_s\Documents\Python_Scripts\PROJECTS\SideScrollerUnderwater\assets\maps"
    )
    map_file = maps_path / "test.tmx"
    return map_file


def load_initial_mesh(map_file):
    """ Creates initial velocity mesh from TMX tiles.
    # Platform tiles are assigned a fixed anti_g velocity vector: platform_grav
     TiledTileLayer GID's"""

    tmxdata = pytmx.TiledMap(map_file)
    # --- Setup initial mesh --- #

    # empty mesh: height x width x vector(2)
    initial_mesh = np.zeros((tmxdata.height, tmxdata.width), dtype=int)
    source_strength = 5  # source density for each platform tile

    for layer in tmxdata.layers:
        if isinstance(layer, TiledTileLayer):  # Only process tile layers
            if layer.name == 'Platforms':
                platform_mask = np.array(layer.data) != 0  # Create a boolean mask where platform tiles exist (gid != 0)
                initial_mesh[platform_mask] = source_strength  # assign source density to platform tile

    empty_mask = initial_mesh == 0  # True identifies empty tiles; False identifies platform tiles.

    return initial_mesh, empty_mask


def generate_repulsion_field(initial_mesh, empty_mask):
    """Calculate the resultant inverse-square repulsion field."""

    height, width = initial_mesh.shape

    # Identify the coordinates of all platform sources.
    platform_y, platform_x = np.where(~empty_mask)

    # Generate coordinates for every mesh tile.
    grid_y, grid_x = np.indices((height, width))

    # Initialise resultant vector field: [x component, y component].
    field = np.zeros((height, width, 2), dtype=float)

    # Calculate the contribution from every platform source.
    for px, py in zip(platform_x, platform_y):

        # Read the scalar source strength of this platform.
        source_strength = initial_mesh[py, px]

        # Calculate displacement from platform to every mesh tile.
        dx = grid_x - px
        dy = grid_y - py

        # Calculate squared distance from the platform.
        distance_sq = dx**2 + dy**2

        # Calculate distance cubed for inverse-square vector weighting.
        denominator = distance_sq**1.5

        # Add horizontal repulsion contribution.
        field[..., 0] += source_strength * dx / denominator

        # Add vertical repulsion contribution.
        field[..., 1] += source_strength * dy / denominator

    # Platform tiles do not require resultant vectors.
    field[~empty_mask] = 0.0

    # Round all float to nearest integer
    field = np.rint(field).astype(int)

    return field


def export_array(map_file, anti_g_mesh):
    """
    Save mesh as .npy with filename based on TMX map name.
    """
    map_file = Path(map_file)

    # Use the TMX file name without extension
    map_name = map_file.stem

    # Build directory and filename
    output_dir = Path(
        r"C:\Users\ben_s\Documents\Python_Scripts\PROJECTS\SideScrollerUnderwater\assets\mesh_files"
    )

    output_dir.mkdir(parents=True, exist_ok=True)

    # Full path to saved file
    save_path = output_dir / f"{map_name}_anti_g.npy"

    # Save array
    np.save(save_path, anti_g_mesh)

    print(f"Saved mesh to: {save_path}")


def print_array(arr):
    """Pretty-print 2D or 3D array row by row."""

    for row in arr:
        print(" ".join(str(cell) for cell in row))
    print('\n')


def main():
    map_file = load_map()
    initial_mesh, empty_mask = load_initial_mesh(map_file)
    anti_g_mesh = generate_repulsion_field(initial_mesh, empty_mask)
    print_array(anti_g_mesh)
    export_array(map_file, anti_g_mesh)
    visualise_mesh(anti_g_mesh, title="Anti_g Mesh Field")


if __name__ == "__main__":
    main()
