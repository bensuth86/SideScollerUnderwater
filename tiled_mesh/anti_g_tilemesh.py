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


def apply_jacobi_methodi(initial_mesh: np.ndarray, empty_mask, tolerance: float = 1.0):
    # ui,j​= 1/4​(ui+1,j​+ui−1,j​+ui,j+1​+ui,j−1​−h2ρi,j​)
    """
    WILL NOT BE USING THIS METHOD!
    Jacobi method on a 3D mesh (H, W, 2-component vector field).
    Only updates tiles where empty_mask == True.
    Solves:
        u_new = (u_left + u_right) / 2   for x-component
        u_new = (u_up   + u_down) / 2    for y-component
    """
    current_mesh = initial_mesh.copy()
    updated_mesh = initial_mesh.copy()

    h, w, vec = current_mesh.shape

    diff = np.inf  # initialize diffence between arr+1 and prior arr to positive infinity to ensure while loop executes at least once

    cnt = 0
    while diff > tolerance:
        cnt += 1

        # Iterate over the mesh interior, excluding boundary cells
        for j in range(1, h - 1):
            for i in range(1, w - 1):

                # Update empty tiles only
                if empty_mask[j, i]:
                    # Apply the Jacobi method along the x-axis (vel.x)
                    updated_mesh[j, i, 0] = (
                                                current_mesh[j, i - 1, 0]
                                                + current_mesh[j, i + 1, 0]
                                            ) / 2

                    # Apply the Jacobi method along the y-axis (vel.y)
                    updated_mesh[j, i, 1] = (
                                                current_mesh[j - 1, i, 1]
                                                + current_mesh[j + 1, i, 1]
                                            ) / 2
        # compute difference arr+1 - arr on empty tiles only
        diff_arr = updated_mesh[empty_mask] - current_mesh[empty_mask]
        diff = np.max(np.abs(diff_arr))

        current_mesh[:] = updated_mesh[:]  # update current_mesh for next iteration
        print_array(current_mesh)

    print(f"Jacobi converged after {cnt} iterations")
    return current_mesh


def get_vector_directions(current_mesh, empty_mask):

    """ WILL NOT BE USING THIS METHOD!
    Following Jacobi iteration- determine the direction of anti_g vector; [1, 0] = right, [-1, 0] = left, [0, 1] = down, [0, -1] = up"""
    h, w, vec = current_mesh.shape
    unit_vec_mesh = np.zeros((h, w, 2), dtype=int)
    for j in range(1, h - 1):
        for i in range(1, w - 1):
            # only update empty tiles
            if empty_mask[j, i]:
                # x component
                dx = current_mesh[j, i - 1][0] - current_mesh[j, i + 1][0]
                unit_vec_mesh[j, i][0] = np.sign(dx)
                # y component
                dy = current_mesh[j - 1, i][1] - current_mesh[j + 1, i][1]
                unit_vec_mesh[j, i][1] = np.sign(dy)

    return unit_vec_mesh


def generate_mesh(initial_mesh: np.ndarray, empty_mask):

    """ WILL NOT BE USING THIS METHOD!
    Apply Jacobi method along x or y axis across empty tiles (3D array element vector in form [x, y])
    Update until solution converges at max(arr+1 - arr) < tolerance """

    current_mesh = apply_jacobi_methodii(initial_mesh, empty_mask, tolerance=1.0)
    unit_vec_mesh = get_vector_directions(current_mesh, empty_mask)  # return corresponding mesh of unit vectors that determine direction (+/-1)

    # Multiply all elements in solved mesh (current_mesh) by corresponding unit direction vectors
    final_mesh = np.where(empty_mask[..., None], current_mesh * unit_vec_mesh, current_mesh)

    return final_mesh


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
