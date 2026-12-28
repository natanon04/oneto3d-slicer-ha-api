"""STEP -> binary STL in millimetres. Run as its own process:

    python -m slicer_service.convert.step input.step output.stl

OpenCASCADE is only installed in the converter image, so nothing else imports this.
"""

from __future__ import annotations

import sys
from pathlib import Path

EXIT_NOT_STEP = 10
EXIT_NO_FACES = 11

# Surface deviation in mm / radians. Changing these changes the priced weight.
LINEAR_DEFLECTION_MM = 0.02
ANGULAR_DEFLECTION_RAD = 0.1

# Must not start with "solid ": readers would take the file for ASCII STL.
STL_HEADER = b"Oneto3D converted from STEP".ljust(80, b" ")


def looks_like_step(head: bytes) -> bool:
    return head.removeprefix(b"\xef\xbb\xbf").lstrip().startswith(b"ISO-10303-21")


def clean_stl(path: Path) -> int:
    """Set our header and drop triangles that collapse at 1 micron. Returns what is left."""
    import numpy as np

    record = np.dtype([("normal", "<f4", 3), ("vertex", "<f4", (3, 3)), ("attribute", "<u2")])
    triangles = np.frombuffer(path.read_bytes(), dtype=record, offset=84)
    grid = np.round(triangles["vertex"].astype("f8") * 1000).astype("i8")
    a, b, c = grid[:, 0], grid[:, 1], grid[:, 2]
    keep = (a != b).any(axis=1) & (b != c).any(axis=1) & (a != c).any(axis=1)
    triangles = triangles[keep]
    with path.open("wb") as out:
        out.write(STL_HEADER)
        out.write(len(triangles).to_bytes(4, "little"))
        out.write(triangles.tobytes())
    return len(triangles)


def convert(source: Path, target: Path) -> int:
    with source.open("rb") as handle:
        if not looks_like_step(handle.read(1024)):
            return EXIT_NOT_STEP

    from OCP.BRepMesh import BRepMesh_IncrementalMesh
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.STEPControl import STEPControl_Reader
    from OCP.StlAPI import StlAPI_Writer

    # The reader converts the unit declared in the file to millimetres.
    reader = STEPControl_Reader()
    if reader.ReadFile(str(source)) != IFSelect_RetDone:
        return EXIT_NOT_STEP
    if reader.TransferRoots() == 0:
        return EXIT_NO_FACES
    shape = reader.OneShape()
    if shape.IsNull():
        return EXIT_NO_FACES
    BRepMesh_IncrementalMesh(shape, LINEAR_DEFLECTION_MM, False, ANGULAR_DEFLECTION_RAD, True)
    writer = StlAPI_Writer()
    writer.ASCIIMode = False
    if not writer.Write(shape, str(target)) or not target.is_file() or target.stat().st_size <= 84:
        return EXIT_NO_FACES
    return 0 if clean_stl(target) else EXIT_NO_FACES


if __name__ == "__main__":
    raise SystemExit(convert(Path(sys.argv[1]), Path(sys.argv[2])))
