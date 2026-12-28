"""Reduce a customer .3mf to bare meshes before Orca sees it.

Slicer projects (Bambu Studio, PrusaSlicer) embed a version stamp, print
settings and painting that Orca's CLI rejects or crashes on. A quote uses the
options chosen on the website, so only the geometry is needed: each printable
build item becomes one plain object with its transforms applied, in mm.
"""

from __future__ import annotations

import math
import zipfile
from array import array
from dataclasses import dataclass, field
from pathlib import Path
from xml.parsers import expat

CORE_NS = "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"
PRODUCTION_NS = "http://schemas.microsoft.com/3dmanufacturing/production/2015/06"
MODEL_REL_TYPE = "http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"

# A small zip can expand enormously, so cap what is actually read and written.
MAX_XML_BYTES = 1024 * 1024 * 1024
MAX_TRIANGLES = 10_000_000
MAX_COMPONENT_DEPTH = 16

_UNIT_MM = {
    "micron": 0.001,
    "millimeter": 1.0,
    "centimeter": 10.0,
    "inch": 25.4,
    "foot": 304.8,
    "meter": 1000.0,
}
_NON_PRINTING_TYPES = {"support", "other"}

Matrix = tuple[float, ...]
_IDENTITY: Matrix = (1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0)


class ThreeMfError(ValueError):
    """The .3mf cannot be turned into a printable mesh."""


@dataclass
class _Object:
    type: str = "model"
    vertices: array = field(default_factory=lambda: array("d"))
    triangles: array = field(default_factory=lambda: array("L"))
    # (model part, object id, transform)
    components: list[tuple[str, str, Matrix]] = field(default_factory=list)


@dataclass
class _Model:
    scale: float = 1.0
    objects: dict[str, _Object] = field(default_factory=dict)
    # (model part, object id, transform)
    items: list[tuple[str, str, Matrix]] = field(default_factory=list)


def _matrix(value: str | None, scale: float) -> Matrix:
    """Parse a transform, moving its translation to mm like the vertices."""
    if not value:
        return _IDENTITY
    numbers = tuple(float(part) for part in value.split())
    if len(numbers) != 12 or not all(math.isfinite(n) for n in numbers):
        raise ThreeMfError("invalid transform")
    return numbers[:9] + tuple(n * scale for n in numbers[9:])


def _multiply(a: Matrix, b: Matrix) -> Matrix:
    """Apply `a`, then `b` (3MF uses row vectors: v' = v * M)."""
    rows = []
    for r in range(4):
        x, y, z = a[r * 3 : r * 3 + 3]
        for c in range(3):
            rows.append(x * b[c] + y * b[3 + c] + z * b[6 + c] + (b[9 + c] if r == 3 else 0))
    return tuple(rows)


def _is_mirrored(m: Matrix) -> bool:
    return (
        m[0] * (m[4] * m[8] - m[5] * m[7])
        - m[1] * (m[3] * m[8] - m[5] * m[6])
        + m[2] * (m[3] * m[7] - m[4] * m[6])
    ) < 0


class _Package:
    def __init__(self, archive: zipfile.ZipFile) -> None:
        self._archive = archive
        self._names = {name.lstrip("/").lower(): name for name in archive.namelist()}
        self._bytes_left = MAX_XML_BYTES
        self._triangles_left = MAX_TRIANGLES
        self._models: dict[str, _Model] = {}

    def has(self, part: str) -> bool:
        return part.lstrip("/").lower() in self._names

    def parse_xml(self, part: str, start, *, namespaces: bool = False) -> None:
        name = self._names.get(part.lstrip("/").lower())
        if name is None:
            raise ThreeMfError(f"missing part {part}")
        parser = expat.ParserCreate(namespace_separator="|" if namespaces else None)
        parser.StartElementHandler = start

        def _reject_doctype(*_args) -> None:
            # 3MF forbids DTDs; they only serve entity-expansion attacks here.
            raise ThreeMfError("DTD is not allowed")

        parser.StartDoctypeDeclHandler = _reject_doctype
        with self._archive.open(name) as stream:
            while chunk := stream.read(1024 * 1024):
                self._bytes_left -= len(chunk)
                if self._bytes_left < 0:
                    raise ThreeMfError("model is too large")
                parser.Parse(chunk, False)
        parser.Parse(b"", True)

    def root_part(self) -> str:
        targets: list[str] = []

        def start(tag: str, attrs: dict[str, str]) -> None:
            if tag.endswith("Relationship") and attrs.get("Type") == MODEL_REL_TYPE:
                targets.append(attrs.get("Target", ""))

        if self.has("_rels/.rels"):
            self.parse_xml("_rels/.rels", start)
        return targets[0] if targets else "3D/3dmodel.model"

    def model(self, part: str) -> _Model:
        key = part.lstrip("/").lower()
        if key not in self._models:
            self._models[key] = self._read_model(part)
        return self._models[key]

    def _read_model(self, part: str) -> _Model:
        model = _Model()
        current = _Object()
        path_attr = f"{PRODUCTION_NS}|path"

        def start(tag: str, attrs: dict[str, str]) -> None:
            nonlocal current
            namespace, _, name = tag.rpartition("|")
            if namespace != CORE_NS:
                return
            if name == "vertex":
                current.vertices.extend(float(attrs[axis]) * model.scale for axis in "xyz")
            elif name == "triangle":
                self._triangles_left -= 1
                if self._triangles_left < 0:
                    raise ThreeMfError("model has too many triangles")
                current.triangles.extend((int(attrs["v1"]), int(attrs["v2"]), int(attrs["v3"])))
            elif name == "object":
                current = model.objects[attrs["id"]] = _Object(type=attrs.get("type", "model"))
            elif name == "component":
                current.components.append(
                    (attrs.get(path_attr, part), attrs["objectid"], _matrix(attrs.get("transform"), model.scale))
                )
            elif name == "item":
                if attrs.get("printable", "1") not in {"0", "false"}:
                    model.items.append(
                        (attrs.get(path_attr, part), attrs["objectid"], _matrix(attrs.get("transform"), model.scale))
                    )
            elif name == "model":
                unit = attrs.get("unit", "millimeter")
                if unit not in _UNIT_MM:
                    raise ThreeMfError(f"unknown unit {unit}")
                model.scale = _UNIT_MM[unit]

        self.parse_xml(part, start, namespaces=True)
        return model


def _bambu_skipped_parts(package: _Package) -> set[tuple[str, str]]:
    """(object id, part id) of modifiers, support blockers and negative parts."""
    skipped: set[tuple[str, str]] = set()
    current = ""

    def start(tag: str, attrs: dict[str, str]) -> None:
        nonlocal current
        if tag == "object":
            current = attrs.get("id", "")
        elif tag == "part" and attrs.get("subtype", "normal_part") != "normal_part":
            skipped.add((current, attrs.get("id", "")))

    if package.has("Metadata/model_settings.config"):
        package.parse_xml("Metadata/model_settings.config", start)
    return skipped


def _prusa_skipped_triangles(package: _Package) -> dict[str, list[tuple[int, int]]]:
    """Prusa keeps every volume in one mesh and marks them by triangle range."""
    skipped: dict[str, list[tuple[int, int]]] = {}
    current = ""
    volume = (0, -1)

    def start(tag: str, attrs: dict[str, str]) -> None:
        nonlocal current, volume
        if tag == "object":
            current = attrs.get("id", "")
        elif tag == "volume":
            volume = (int(attrs.get("firstid", 0)), int(attrs.get("lastid", -1)))
        elif tag == "metadata" and attrs.get("type") == "volume":
            key, value = attrs.get("key"), attrs.get("value")
            if (key == "volume_type" and value != "ModelPart") or (key == "modifier" and value == "1"):
                skipped.setdefault(current, []).append(volume)

    if package.has("Metadata/Slic3r_PE_model.config"):
        package.parse_xml("Metadata/Slic3r_PE_model.config", start)
    return skipped


def _collect(
    package: _Package,
    part: str,
    object_id: str,
    matrix: Matrix,
    skipped_parts: set[tuple[str, str]],
    skipped_triangles: dict[str, list[tuple[int, int]]],
    depth: int = 0,
) -> list[tuple[_Object, Matrix, list[tuple[int, int]]]]:
    if depth > MAX_COMPONENT_DEPTH:
        raise ThreeMfError("components are nested too deeply")
    model = package.model(part)
    obj = model.objects.get(object_id)
    if obj is None:
        raise ThreeMfError(f"missing object {object_id}")
    if obj.type in _NON_PRINTING_TYPES:
        return []
    meshes = []
    if obj.triangles:
        meshes.append((obj, matrix, skipped_triangles.get(object_id, [])))
    for child_part, child_id, child_matrix in obj.components:
        if (object_id, child_id) not in skipped_parts:
            meshes += _collect(
                package,
                child_part,
                child_id,
                _multiply(child_matrix, matrix),
                skipped_parts,
                skipped_triangles,
                depth + 1,
            )
    return meshes


def _write_mesh(out, object_id: int, meshes) -> int:
    out.write(f'<object id="{object_id}" type="model"><mesh><vertices>\n'.encode())
    for obj, m, _ in meshes:
        v = obj.vertices
        lines = []
        for i in range(0, len(v), 3):
            x, y, z = v[i], v[i + 1], v[i + 2]
            point = (
                x * m[0] + y * m[3] + z * m[6] + m[9],
                x * m[1] + y * m[4] + z * m[7] + m[10],
                x * m[2] + y * m[5] + z * m[8] + m[11],
            )
            if not all(map(math.isfinite, point)):
                raise ThreeMfError("invalid vertex")
            lines.append('<vertex x="%.9g" y="%.9g" z="%.9g"/>\n' % point)
            if len(lines) == 10_000:
                out.write("".join(lines).encode())
                lines.clear()
        out.write("".join(lines).encode())
    out.write(b"</vertices><triangles>\n")

    offset = 0
    written = 0
    for obj, m, ranges in meshes:
        t = obj.triangles
        count = len(obj.vertices) // 3
        mirrored = _is_mirrored(m)
        lines = []
        for index in range(len(t) // 3):
            if any(first <= index <= last for first, last in ranges):
                continue
            a, b, c = t[index * 3 : index * 3 + 3]
            if max(a, b, c) >= count:
                raise ThreeMfError("triangle refers to a missing vertex")
            if mirrored:  # keep the surface facing outwards
                b, c = c, b
            lines.append(f'<triangle v1="{a + offset}" v2="{b + offset}" v3="{c + offset}"/>\n')
            written += 1
            if len(lines) == 10_000:
                out.write("".join(lines).encode())
                lines.clear()
        out.write("".join(lines).encode())
        offset += count
    out.write(b"</triangles></mesh></object>\n")
    return written


def strip_to_mesh(source: Path, target: Path) -> int:
    """Write the printable geometry of `source` to `target`; return its object count."""
    try:
        with zipfile.ZipFile(source) as archive:
            package = _Package(archive)
            root = package.root_part()
            model = package.model(root)
            skipped_parts = _bambu_skipped_parts(package)
            skipped_triangles = _prusa_skipped_triangles(package)
            items = []
            total = 0
            for part, object_id, matrix in model.items:
                meshes = _collect(
                    package, part, object_id, matrix, skipped_parts, skipped_triangles
                )
                if not meshes:
                    continue
                # Copies reuse one mesh in the source but are written out in full.
                total += sum(len(mesh[0].triangles) // 3 for mesh in meshes)
                if total > MAX_TRIANGLES:
                    raise ThreeMfError("model has too many triangles")
                items.append(meshes)
            if not items:
                raise ThreeMfError("no printable objects")
            _write_package(target, items)
            return len(items)
    except ThreeMfError:
        raise
    except (
        zipfile.BadZipFile,
        expat.ExpatError,
        KeyError,
        ValueError,
        OverflowError,
        NotImplementedError,  # unsupported zip compression
        RuntimeError,  # encrypted zip
        EOFError,
    ) as exc:
        raise ThreeMfError(f"unreadable 3mf: {exc}") from exc


def _write_package(target: Path, items) -> None:
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as archive:
        archive.writestr(
            "[Content_Types].xml",
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>'
            "</Types>",
        )
        archive.writestr(
            "_rels/.rels",
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            f'<Relationship Target="/3D/3dmodel.model" Id="rel-1" Type="{MODEL_REL_TYPE}"/>'
            "</Relationships>",
        )
        with archive.open("3D/3dmodel.model", "w", force_zip64=True) as out:
            out.write(
                f'<?xml version="1.0" encoding="UTF-8"?>\n<model unit="millimeter" xmlns="{CORE_NS}"><resources>\n'.encode()
            )
            for object_id, meshes in enumerate(items, start=1):
                if not _write_mesh(out, object_id, meshes):
                    raise ThreeMfError("no printable triangles")
            out.write(b"</resources><build>\n")
            for object_id in range(1, len(items) + 1):
                out.write(f'<item objectid="{object_id}"/>\n'.encode())
            out.write(b"</build></model>\n")
